import re
from dataclasses import dataclass

from app_publishing.core import gradle
from app_publishing.play import metadata as play_metadata
from app_publishing.core.project import FlutterProject
from app_publishing.play.console import session
from app_publishing.play.console.common import console_session, goto, wait_ready
from app_publishing.play.console.state import load_state, update_state

PACKAGE_PATTERN = re.compile(r"^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)+$")
AVAILABLE_TEXT = "Package name available"
TAKEN_TEXT = "already in use"
PROTECTION_ON_TEXT = "You'll get automatic protection"
PROTECTION_OFF_TEXT = "turned off automatic protection"
LANGUAGE_CODE = "en-US"
DECLARATION_PHRASES = ("Confirm app meets the Developer Program Policies", "Accept US export laws")
CREATE_TIMEOUT_MS = 60000


@dataclass(frozen=True)
class CreateAppPlan:
    app_name: str
    package: str
    app_type: str
    language: str = LANGUAGE_CODE
    pricing: str = "Free"


def valid_package(package):
    return bool(PACKAGE_PATTERN.match(package))


def parse_availability(page_text):
    if AVAILABLE_TEXT in page_text:
        return "available"
    if TAKEN_TEXT in page_text:
        return "taken"
    return "unknown"


def parse_protection_state(page_text):
    if PROTECTION_ON_TEXT in page_text:
        return "on"
    if PROTECTION_OFF_TEXT in page_text:
        return "off"
    return "missing"


def ensure_automatic_protection(page, log):
    state = parse_protection_state(page.evaluate("() => document.body.innerText"))
    if state == "off":
        page.get_by_text("Turn on", exact=True).click()
        page.wait_for_function("t => document.body.innerText.includes(t)", arg=PROTECTION_ON_TEXT, timeout=10000)
        state = parse_protection_state(page.evaluate("() => document.body.innerText"))
    if state != "on":
        raise session.ConsoleError(
            "Could not confirm 'automatic protection' is on (option missing, Console form changed?)"
        )
    log("Automatic protection: on")


def build_plan(project: FlutterProject):
    try:
        metadata = play_metadata.require_approved(project)
    except FileNotFoundError as error:
        raise session.ConsoleError(f"{error.args[0]} missing, run `app-publishing play facts` and /play-metadata") from error
    except ValueError as error:
        raise session.ConsoleError(str(error)) from error
    package = gradle.read_application_id(project.gradle_file.read_text())
    if not valid_package(package):
        raise session.ConsoleError(f"applicationId {package!r} is not a valid Play package name")
    return CreateAppPlan(app_name=metadata["title"], package=package, app_type=metadata["type"])


def describe(plan):
    return (
        f"  App name : {plan.app_name}\n"
        f"  Package  : {plan.package}   (permanent once created)\n"
        f"  Language : {plan.language}\n"
        f"  Type     : {plan.app_type}\n"
        f"  Pricing  : {plan.pricing}   (a free app can never become paid)\n"
        f"  Protect  : automatic protection on (installer check added to the app's code)\n"
        f"  Declares : {DECLARATION_PHRASES[0]}; {DECLARATION_PHRASES[1]}"
    )


def create_url(developer_id):
    return f"https://play.google.com/console/u/0/developers/{developer_id}/create-new-app"


def choose_radio(page, label):
    radio = page.get_by_role("radio", name=label, exact=True)
    radio.check(force=True)
    if not radio.is_checked():
        raise session.ConsoleError(f"Could not select the {label!r} option")


def declaration_checkboxes(page):
    texts = page.evaluate(
        """() => [...document.querySelectorAll('input[type=checkbox]')].map(c => {
            let n = c;
            for (let i = 0; i < 6 && n && n.innerText.trim().length < 30; i++) n = n.parentElement;
            return n ? n.innerText.trim() : '';
        })"""
    )
    boxes = page.locator("input[type=checkbox]")
    found = []
    for phrase in DECLARATION_PHRASES:
        index = next((i for i, text in enumerate(texts) if text.startswith(phrase)), None)
        if index is None:
            raise session.ConsoleError(f"Declaration checkbox not found: {phrase!r} (Console form changed?)")
        found.append(boxes.nth(index))
    return found


def fill_form(page, plan, shots, log):
    page.get_by_role("textbox", name=re.compile(r"^App name")).fill(plan.app_name)
    page.get_by_role("textbox", name=re.compile(r"package name", re.I)).fill(plan.package)
    page.get_by_role("button", name="Check availability").click()
    page.wait_for_function(
        "([a, t]) => document.body.innerText.includes(a) || document.body.innerText.includes(t)",
        arg=[AVAILABLE_TEXT, TAKEN_TEXT],
        timeout=20000,
    )
    availability = parse_availability(page.evaluate("() => document.body.innerText"))
    shots.take(page, f"availability_{availability}")
    if availability != "available":
        raise session.ConsoleError(
            f"Package {plan.package} is {availability} in Play Console. Change applicationId and retry."
        )
    log(f"Package {plan.package}: available")

    if LANGUAGE_CODE not in page.get_by_role("button", name=re.compile("Default language")).inner_text():
        raise session.ConsoleError(f"Default language is not {LANGUAGE_CODE}, change it manually")
    choose_radio(page, "Game" if plan.app_type == "game" else "App")
    choose_radio(page, plan.pricing)
    ensure_automatic_protection(page, log)
    shots.take(page, "form_filled")


def submit_form(page, plan, shots, log):
    for checkbox in declaration_checkboxes(page):
        checkbox.check(force=True)
        if not checkbox.is_checked():
            raise session.ConsoleError("Could not tick a declaration checkbox")
    shots.take(page, "declarations_ticked")
    create = page.get_by_role("button", name="Create app")
    if not create.is_enabled():
        raise session.ConsoleError("Create app button is still disabled")
    create.click()
    page.wait_for_url(re.compile(r"/developers/\d+/app/\d+"), timeout=CREATE_TIMEOUT_MS)
    match = re.search(r"/app/(\d+)", page.url)
    wait_ready(page)
    shots.take(page, "created")
    return match.group(1), page.url


def pick_app_link(hrefs):
    for href in hrefs:
        match = re.search(r"/developers/\d+/app/(\d+)", href)
        if match:
            return match.group(1), href
    return None


def find_existing_app(page, developer_id, plan):
    goto(page, f"https://play.google.com/console/u/0/developers/{developer_id}/app-list")
    wait_ready(page)
    search = page.get_by_role("textbox").or_(page.locator("input[type=text]:visible")).first
    search.fill(plan.package)
    page.wait_for_function(
        "() => /1 - 1 of 1|No apps found|No results/.test(document.body.innerText)",
        timeout=15000,
    )
    hrefs = page.evaluate("() => [...document.querySelectorAll('a[href*=\"/app/\"]')].map(a => a.href)")
    return pick_app_link(hrefs)


def run_create_app(project: FlutterProject, preview=False, log=lambda message: print(message, flush=True)):
    plan = build_plan(project)
    state = load_state(plan.package)
    if state.get("app_created"):
        log(f"Already created: {plan.package} (Console app ID {state['app_id']}). Nothing to do.")
        return state

    log("Create app plan:")
    log(describe(plan))
    with console_session(plan.package, "create-app", require_app=False) as ctx:
        page = ctx.page
        goto(page, create_url(ctx.login["developer_id"]))
        wait_ready(page)
        if session.parse_developer_id(page.url) != ctx.login["developer_id"]:
            raise session.ConsoleError("Not logged in to the saved developer account. Run `app-publishing play console login`.")
        try:
            fill_form(page, plan, ctx.shots, log)
        except session.ConsoleError:
            existing = find_existing_app(page, ctx.login["developer_id"], plan)
            if not existing:
                raise
            log("Package already exists in this account (an earlier attempt created it): adopting it.")
            app_id, url = existing
            return update_state(plan.package, {"app_created": True, "app_id": app_id, "app_name": plan.app_name, "console_url": url})

        if preview:
            log("Preview only: form filled, nothing submitted, declarations NOT ticked.")
            return None

        log("Metadata is approved. Ticking declarations and creating the app...")
        app_id, url = submit_form(page, plan, ctx.shots, log)

    result = update_state(plan.package, {"app_created": True, "app_id": app_id, "app_name": plan.app_name, "console_url": url})
    log(f"Created. Console app ID: {app_id}")
    log(f"URL: {url}")
    return result
