import re
from dataclasses import dataclass

from app_publishing.play import metadata as play_metadata
from app_publishing.core.project import FlutterProject
from app_publishing.play.console import assets
from app_publishing.play.console import session
from app_publishing.play.console.common import console_session, goto, wait_ready
from app_publishing.play.console.state import update_state

SAVE_TIMEOUT_MS = 30000


@dataclass(frozen=True)
class ListingPlan:
    package: str
    app_name: str
    short_description: str
    full_description: str
    app_type: str
    category: str
    email: str
    website: str
    phone: str


def build_plan(project: FlutterProject, config):
    from app_publishing.play.console import create_app

    create_plan = create_app.build_plan(project)
    metadata = play_metadata.require_approved(project)
    if metadata["type"] != "app":
        raise session.ConsoleError("Game listings are not supported yet")
    contact = config.get("store_contact") or {}
    if not contact.get("email"):
        raise session.ConsoleError("config.json store_contact.email is required")
    return ListingPlan(
        package=create_plan.package,
        app_name=metadata["title"],
        short_description=metadata["short_description"],
        full_description=metadata["full_description"],
        app_type=metadata["type"],
        category=metadata["category"],
        email=contact["email"],
        website=contact.get("website", ""),
        phone=contact.get("phone", ""),
    )


def click_save(page):
    save = page.get_by_role("button", name="Save", exact=True).last
    save.wait_for(state="visible", timeout=SAVE_TIMEOUT_MS)
    if not save.is_enabled():
        return False
    save.click()
    return True


def wait_saved(page):
    page.wait_for_function(
        "() => ![...document.querySelectorAll('button')].some(b => b.innerText.trim() === 'Save' && !b.disabled && b.getBoundingClientRect().height > 0)",
        timeout=SAVE_TIMEOUT_MS,
    )


DIALOG_OPEN_JS = "() => !document.querySelector('.pane.modal.visible')"


def wait_dialog_closed(page, grace_ms=6000):
    from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

    try:
        page.wait_for_function(DIALOG_OPEN_JS, timeout=grace_ms)
        return
    except PlaywrightTimeoutError:
        pass
    page.keyboard.press("Escape")
    try:
        page.wait_for_function(DIALOG_OPEN_JS, timeout=grace_ms)
        return
    except PlaywrightTimeoutError:
        pass
    page.locator(".pane.modal.visible").last.get_by_role("button", name=re.compile("^(Close|Cancel)$")).first.click()
    page.wait_for_function(DIALOG_OPEN_JS, timeout=SAVE_TIMEOUT_MS)


def open_dialog(page, edit_index, title):
    page.get_by_role("button", name="Edit").nth(edit_index).click()
    modal = page.locator(".pane.modal").filter(has_text=title).last
    modal.get_by_text(title, exact=True).first.wait_for(state="visible", timeout=10000)
    return modal


def dialog_input(modal, label):
    return modal.locator(f"[role=group][aria-label='{label}'] input")


def open_category_dropdown(page, current_value):
    page.locator(".pane.modal").get_by_text(current_value, exact=True).click(timeout=8000)


def set_category(page, plan, shots, log):
    current = page.locator("[debug-id=category-value]").inner_text().strip()
    if current == plan.category:
        log(f"Category already {plan.category}")
        return
    modal = open_dialog(page, 0, "App category")
    if "App" not in modal.inner_text():
        raise session.ConsoleError("App category dialog does not show 'App' as the type")
    open_category_dropdown(page, current)
    page.locator("[role=option], material-select-item").filter(has_text=re.compile(f"^\\s*{re.escape(plan.category)}\\s*$")).first.click()
    shots.take(page, "category_selected")
    if not click_save(page):
        raise session.ConsoleError("Category Save button is disabled after selecting a category")
    page.wait_for_function("c => document.querySelector('[debug-id=category-value]')?.innerText.trim() === c", arg=plan.category, timeout=SAVE_TIMEOUT_MS)
    wait_dialog_closed(page)
    log(f"Category set: {plan.category}")


def set_contact(page, plan, shots, log):
    text = page.evaluate("() => document.body.innerText")
    if plan.email in text and (not plan.website or plan.website in text):
        log("Contact details already set")
        return
    modal = open_dialog(page, 1, "Store listing contact details")
    dialog_input(modal, "Email address").fill(plan.email)
    if plan.phone:
        dialog_input(modal, "Phone number").fill(plan.phone)
    if plan.website:
        dialog_input(modal, "Website").fill(plan.website)
    shots.take(page, "contact_filled")
    if not click_save(page):
        raise session.ConsoleError("Contact Save button is disabled after filling the form")
    wait_saved(page)
    wait_dialog_closed(page)
    log(f"Contact details set: {plan.email}" + (f", {plan.website}" if plan.website else ""))


def set_listing_text(page, plan, shots, log):
    name_box = page.get_by_role("textbox", name="App name")
    short_box = page.get_by_role("textbox", name="Short description")
    full_box = page.get_by_role("textbox", name="Full description")
    for box in (name_box, short_box, full_box):
        box.wait_for(state="visible", timeout=20000)
    if name_box.input_value() != plan.app_name:
        name_box.fill(plan.app_name)
    short_box.fill(plan.short_description)
    full_box.fill(plan.full_description)
    shots.take(page, "listing_text_filled")
    save_listing(page, log)


BLOCKED_TEXT = "To save, fix errors"


def wait_draft_saved(page):
    page.wait_for_function(
        "() => ([...document.querySelectorAll('button')].some(b => b.innerText.trim() === 'Save as draft' && b.disabled)"
        " || document.body.innerText.includes('Your changes have been saved'))"
        " && !document.body.innerText.includes('Submitting...')",
        timeout=SAVE_TIMEOUT_MS,
    )


def save_listing(page, log):
    draft = page.get_by_role("button", name="Save as draft", exact=True)
    if not draft.is_enabled():
        log("Listing text already up to date")
        return
    if page.get_by_role("button", name="Save", exact=True).count() == 0:
        draft.click()
        wait_draft_saved(page)
        log("Listing saved as draft (the editor is a two step wizard with no plain Save)")
        return
    click_save(page)
    page.wait_for_timeout(1500)
    if BLOCKED_TEXT in page.evaluate("() => document.body.innerText"):
        draft.click()
        wait_draft_saved(page)
        log("Listing text saved as draft (full Save is blocked until graphic assets are uploaded)")
    else:
        wait_saved(page)
        log("Listing saved")


def verify_listing_text(page, plan):
    page.reload()
    wait_ready(page)
    expected = {
        "App name": plan.app_name,
        "Short description": plan.short_description,
        "Full description": plan.full_description,
    }
    for label, value in expected.items():
        box = page.get_by_role("textbox", name=label)
        box.wait_for(state="visible", timeout=20000)
        if box.input_value().replace("\r\n", "\n") != value:
            raise session.ConsoleError(f"{label} did not persist after saving")


def finish_wizard(page, shots, log):
    """Step 2 (Review) of the listing wizard: the listing only counts as complete after its Save."""
    next_button = page.get_by_role("button", name="Next", exact=True)
    if not next_button.count():
        log("Listing wizard already completed")
        return
    next_button.click()
    page.get_by_text("AI asset declaration").first.wait_for(state="visible", timeout=30000)
    page.get_by_text("Don't label assets", exact=True).first.click()
    shots.take(page, "review_step")
    save = page.get_by_role("button", name="Save", exact=True)
    save.wait_for(state="visible", timeout=SAVE_TIMEOUT_MS)
    if not save.is_enabled():
        raise session.ConsoleError("Listing Review step: Save is disabled")
    save.click()
    page.wait_for_function("() => !location.pathname.endsWith('/edit')", timeout=SAVE_TIMEOUT_MS)
    log("Listing wizard completed (AI asset declaration: Don't label assets)")


def run_listing(project: FlutterProject, config, log=lambda message: print(message, flush=True)):
    plan = build_plan(project, config)
    with console_session(plan.package, "listing") as ctx:
        page, shots = ctx.page, ctx.shots
        goto(page, ctx.url("store-settings"))
        wait_ready(page)
        set_category(page, plan, shots, log)
        set_contact(page, plan, shots, log)
        shots.take(page, "settings_done")

        goto(page, ctx.url("store-listings/default/edit"))
        wait_ready(page)
        set_listing_text(page, plan, shots, log)
        uploaded = assets.upload_assets(page, project, ctx.state, shots, log)
        save_listing(page, log)
        verify_listing_text(page, plan)
        assets.verify_uploaded(page, project)
        finish_wizard(page, shots, log)
        update_state(plan.package, {"listing_assets": uploaded})
        shots.take(page, "listing_saved")
    update_state(plan.package, {"listing_text_saved": True})
    log("Listing text, category and contact details are saved and verified.")
    log("Graphic assets uploaded (icon, feature graphic, phone and tablet screenshots where present).")
