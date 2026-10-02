import hashlib
import json
import re
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from urllib.parse import quote

from app_publishing.play import facts as play_facts
from app_publishing.core.project import FlutterProject
from app_publishing.play.console import data_safety
from app_publishing.play.console import session
from app_publishing.play.console.common import app_url, console_session, goto, wait_ready
from app_publishing.play.console.state import load_state, update_state
from app_publishing.core import paths

DEFAULTS_PATH = paths.DEFAULTS_DIR / "forms.json"
SETTLE_TIMEOUT_MS = 20000
SAVE_GRACE_MS = 4000


@dataclass(frozen=True)
class FormsPlan:
    package: str
    privacy_policy_url: str
    contains_ads: bool
    app_access_restricted: bool
    uses_advertising_id: bool
    advertising_id_purposes: tuple
    government_app: bool
    financial_features: str
    health_features: str
    target_age_groups: tuple
    data_safety_profile: str


def load_defaults(path=DEFAULTS_PATH):
    return json.loads(Path(path).read_text())


def build_plan(project: FlutterProject, config, defaults):
    facts = play_facts.collect_facts(project, config)
    template = config.get("privacy_policy_url_template")
    if not template:
        raise session.ConsoleError("config.json privacy_policy_url_template is required")
    has_ads = "ads" in facts["signals"]
    return FormsPlan(
        package=facts["app"]["package"],
        privacy_policy_url=template.format(app_name=quote(facts["app"]["name"])),
        contains_ads=has_ads and defaults["ads"]["contains_ads_when_ads_signal"],
        app_access_restricted=defaults["app_access"]["any_part_restricted"],
        uses_advertising_id=has_ads and defaults["advertising_id"]["uses_when_ads_signal"],
        advertising_id_purposes=tuple(defaults["advertising_id"]["purposes"]) if has_ads else (),
        government_app=defaults["government_app"],
        financial_features=defaults["financial_features"],
        health_features=defaults["health_features"],
        target_age_groups=tuple(defaults["target_audience"]["age_groups"]),
        data_safety_profile="ads_device_id" if has_ads else "no_data",
    )


def plan_hash(plan):
    return hashlib.sha256(json.dumps(asdict(plan), sort_keys=True).encode()).hexdigest()


def describe(plan):
    yes = lambda value: "Yes" if value else "No"
    purposes = ", ".join(plan.advertising_id_purposes) or "none"
    return (
        f"  Privacy policy URL : {plan.privacy_policy_url}\n"
        f"  Contains ads       : {yes(plan.contains_ads)}\n"
        f"  Any part restricted: {yes(plan.app_access_restricted)}\n"
        f"  Uses advertising ID: {yes(plan.uses_advertising_id)} (purposes: {purposes})\n"
        f"  Government app     : {yes(plan.government_app)}\n"
        f"  Financial features : {plan.financial_features}\n"
        f"  Health features    : {plan.health_features}\n"
        f"  Target age groups  : {', '.join(plan.target_age_groups)}\n"
        f"  Data safety profile: {plan.data_safety_profile} ({len(data_safety.load_profile(plan.data_safety_profile))} answers)"
    )


def is_approved(plan, state):
    return state.get("forms_approved") == plan_hash(plan)


def approve(plan):
    update_state(plan.package, {"forms_approved": plan_hash(plan)})


def go(page, login, app_id, suffix):
    goto(page, app_url(login, app_id, f"app-content/{suffix}"))
    wait_ready(page)


def choose_radio(page, name):
    radio = page.get_by_role("radio", name=name)
    radio.first.wait_for(state="visible", timeout=15000)
    radio.first.check(force=True)
    if not radio.first.is_checked():
        raise session.ConsoleError(f"Could not select radio {name!r}")


CHECKED_STATE_JS = """text => {
    const label = [...document.querySelectorAll('*')].find(e => e.children.length === 0 && e.textContent.trim() === text);
    for (let node = label; node; node = node.parentElement) {
        const boxes = node.querySelectorAll('input[type=checkbox]');
        if (boxes.length === 1) return boxes[0].checked;
        if (boxes.length > 1) break;
    }
    return null;
}"""


def ensure_checked(page, text):
    """Tick the checkbox labelled `text` unless it is already ticked (a click would untick it)."""
    target = page.get_by_text(text, exact=True).first
    target.wait_for(state="visible", timeout=15000)
    if page.evaluate(CHECKED_STATE_JS, text) is True:
        return
    target.click(timeout=10000)


def click_option_text(page, text):
    page.get_by_text(text, exact=True).first.click(timeout=10000)


def advance_to_save(page, step_hook=None):
    for _ in range(6):
        if step_hook:
            step_hook(page)
        save = page.get_by_role("button", name="Save", exact=True)
        if save.count() and save.last.is_visible():
            return
        step = page.get_by_role("button", name="Next", exact=True)
        if step.count() and step.first.is_visible() and step.first.is_enabled():
            step.first.click()
            page.wait_for_timeout(1500)
        else:
            page.wait_for_timeout(1000)


def save_and_settle(page, shots, tag, step_hook=None):
    advance_to_save(page, step_hook)
    if not page.get_by_role("button", name="Save", exact=True).count():
        following = page.get_by_role("button", name="Next", exact=True)
        if following.count() and not following.first.is_enabled():
            return False
        raise session.ConsoleError("Neither a Save button nor a disabled Next (already answered) was found")
    save = page.get_by_role("button", name="Save", exact=True).last
    save.wait_for(state="visible", timeout=15000)
    if not save.is_enabled():
        return False
    shots.take(page, f"{tag}_before_save")
    save.click()
    page.wait_for_function(
        """() => {
            const save = [...document.querySelectorAll('button')].find(b => b.innerText.trim() === 'Save');
            return !save || save.disabled || location.pathname.endsWith('/overview');
        }""",
        timeout=SETTLE_TIMEOUT_MS,
    )
    page.wait_for_timeout(SAVE_GRACE_MS)
    shots.take(page, f"{tag}_saved")
    return True


def do_privacy_policy(page, plan, shots):
    box = page.get_by_role("textbox", name="Privacy policy URL")
    box.wait_for(state="visible", timeout=15000)
    if box.input_value() != plan.privacy_policy_url:
        box.fill(plan.privacy_policy_url)


def do_ads(page, plan, shots):
    choose_radio(page, "Yes, my app contains ads" if plan.contains_ads else "No, my app does not contain ads")


def do_app_access(page, plan, shots):
    choose_radio(page, re.compile(r"^Yes\b") if plan.app_access_restricted else re.compile(r"^No\b"))


def do_advertising_id(page, plan, shots):
    choose_radio(page, "Yes" if plan.uses_advertising_id else "No")
    for purpose in plan.advertising_id_purposes:
        ensure_checked(page, purpose)


def do_government(page, plan, shots):
    choose_radio(page, "Yes" if plan.government_app else "No")


def do_financial(page, plan, shots):
    if plan.financial_features != "none":
        raise session.ConsoleError("Only 'none' is supported for financial features")
    ensure_checked(page, "My app doesn't provide any financial features")


def do_target_audience(page, plan, shots):
    if any(group in ("5 and under", "6-8", "9-12") for group in plan.target_age_groups):
        raise session.ConsoleError("Targeting children needs extra wizard steps that are not automated")
    for group in plan.target_age_groups:
        ensure_checked(page, group)
    page.wait_for_timeout(500)


def export_data_safety(page, target):
    with page.expect_download(timeout=30000) as download:
        page.get_by_role("button", name="Export to CSV").click()
    download.value.save_as(str(target))
    return target


def do_data_safety(page, plan, shots):
    workdir = Path(tempfile.mkdtemp(prefix="data-safety-"))
    template = export_data_safety(page, workdir / "template.csv")
    filled = workdir / "answers.csv"
    data_safety.render_csv(template, data_safety.load_profile(plan.data_safety_profile), filled)
    page.get_by_role("button", name="Import from CSV").click()
    upload = page.get_by_role("button", name=re.compile(r"Upload$"))
    upload.wait_for(state="visible", timeout=10000)
    with page.expect_file_chooser(timeout=10000) as chooser:
        upload.click()
    chooser.value.set_files(str(filled))
    shots.take(page, "data_safety_csv_chosen")
    page.get_by_role("button", name="Import", exact=True).click()
    page.get_by_text("Import from CSV?", exact=True).wait_for(state="visible", timeout=10000)
    page.get_by_role("button", name="Import", exact=True).last.click()
    page.get_by_text("Import from CSV?", exact=True).wait_for(state="hidden", timeout=SETTLE_TIMEOUT_MS)
    page.wait_for_function("() => !document.querySelector('.pane.modal.visible')", timeout=SETTLE_TIMEOUT_MS)
    page.wait_for_timeout(1500)
    shots.take(page, "data_safety_imported")


OUTSIDE_ACCOUNTS_QUESTION = "Can users login to your app"


def answer_outside_accounts(page):
    question = page.get_by_text(OUTSIDE_ACCOUNTS_QUESTION)
    if not question.count():
        return
    no_radio = question.first.locator("xpath=(ancestor-or-self::*[.//input[@type='radio']][1]//input[@type='radio'])[2]")
    no_radio.check(force=True)
    if not no_radio.is_checked():
        raise session.ConsoleError("Could not answer the outside-accounts question")


def verify_data_safety(page, plan, login, app_id, shots):
    go(page, login, app_id, "data-privacy-security")
    workdir = Path(tempfile.mkdtemp(prefix="data-safety-verify-"))
    exported = export_data_safety(page, workdir / "saved.csv")
    ok, expected, actual = data_safety.matches_profile(exported, data_safety.load_profile(plan.data_safety_profile))
    if not ok:
        raise session.ConsoleError(
            f"Data safety in Console differs from profile {plan.data_safety_profile!r}: "
            f"missing {sorted(set(expected) - set(actual))[:3]}, extra {sorted(set(actual) - set(expected))[:3]}"
        )


def do_health(page, plan, shots):
    if plan.health_features != "none":
        raise session.ConsoleError("Only 'none' is supported for health features")
    ensure_checked(page, "My app does not have any health features")


def verify_health(page, plan, login, app_id, shots):
    go(page, login, app_id, "health")
    page.get_by_text("My app does not have any health features", exact=True).first.wait_for(state="visible", timeout=15000)
    if page.evaluate(CHECKED_STATE_JS, "My app does not have any health features") is not True:
        raise session.ConsoleError("Health declaration did not persist after Save")


DECLARATIONS = {
    "privacy_policy": ("privacy-policy", do_privacy_policy),
    "ads": ("ads-declaration", do_ads),
    "app_access": ("testing-credentials", do_app_access),
    "advertising_id": ("ad-id-declaration", do_advertising_id),
    "government": ("government-apps", do_government),
    "financial": ("finance", do_financial),
    "health": ("health", do_health),
    "target_audience": ("target-audience-content", do_target_audience),
    "data_safety": ("data-privacy-security", do_data_safety),
}

VERIFIERS = {"data_safety": verify_data_safety, "health": verify_health}
STEP_HOOKS = {"data_safety": answer_outside_accounts}

ANSWER_FIELDS = {
    "privacy_policy": ("privacy_policy_url",),
    "ads": ("contains_ads",),
    "app_access": ("app_access_restricted",),
    "advertising_id": ("uses_advertising_id", "advertising_id_purposes"),
    "government": ("government_app",),
    "financial": ("financial_features",),
    "health": ("health_features",),
    "target_audience": ("target_age_groups",),
    "data_safety": ("data_safety_profile",),
}


def answer_key(plan, name):
    values = {field: getattr(plan, field) for field in ANSWER_FIELDS[name]}
    return hashlib.sha256(json.dumps(values, sort_keys=True, default=list).encode()).hexdigest()[:12]


def remaining_declarations(page, login, app_id):
    go(page, login, app_id, "overview")
    match = re.search(r"Need attention \((\d+)\)", page.evaluate("() => document.body.innerText"))
    return int(match.group(1)) if match else 0


def run_forms(project: FlutterProject, config, only=None, do_approve=False, log=lambda m: print(m, flush=True)):
    plan = build_plan(project, config, load_defaults())
    state = load_state(plan.package)
    if not state.get("app_created"):
        raise session.ConsoleError("App is not created yet. Run `app-publishing play console create-app` first.")
    log("Policy declarations:")
    log(describe(plan))
    if do_approve:
        approve(plan)
        state = load_state(plan.package)
        log("Approved these answers.")
    if not is_approved(plan, state):
        raise session.ConsoleError("These answers are not approved yet. Review them above, then re-run with --approve.")

    names = [only] if only else list(DECLARATIONS)
    unknown = [n for n in names if n not in DECLARATIONS]
    if unknown:
        raise session.ConsoleError(f"Unknown declaration {unknown[0]!r}. Choose from: {', '.join(DECLARATIONS)}")

    done = dict(state.get("declarations") or {})
    with console_session(plan.package, "forms") as ctx:
        page, shots, login, app_id = ctx.page, ctx.shots, ctx.login, ctx.app_id
        for name in names:
            suffix, action = DECLARATIONS[name]
            key = answer_key(plan, name)
            if done.get(name) == key:
                log(f"{name}: already done")
                continue
            go(page, login, app_id, suffix)
            action(page, plan, shots)
            saved = save_and_settle(page, shots, name, STEP_HOOKS.get(name))
            if name in VERIFIERS:
                VERIFIERS[name](page, plan, login, app_id, shots)
            done[name] = key
            update_state(plan.package, {"declarations": done})
            log(f"{name}: {'saved' if saved else 'already up to date'}")
        log(f"Declarations still needing attention in Console: {remaining_declarations(page, login, app_id)}")
