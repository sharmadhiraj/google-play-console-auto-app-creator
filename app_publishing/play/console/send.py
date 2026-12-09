import re

from app_publishing.play.console import release
from app_publishing.play.console import session
from app_publishing.play.console.common import console_session, goto, wait_ready
from app_publishing.play.console.state import update_state

NOT_SUBMITTED = "Changes not yet submitted for review"
RELEASE_QUEUED = "Start full rollout"
SEND_BUTTON = re.compile(r"^(Send|Submit)\b.*\bfor review$", re.I)
PREREQUISITES = (
    ("release_uploaded", "No uploaded release yet. Run `app-publishing play console release` first."),
    ("content_rating_done", "The content rating is not done. Run `app-publishing play console content-rating` first."),
    ("countries_targeted", "No countries are targeted. Run `app-publishing play console countries` first."),
)


def release_queued(text, build=""):
    if not build:
        return RELEASE_QUEUED in text
    return re.search(rf"(?m)^{re.escape(str(build))} \([^)\n]*\)\s+{RELEASE_QUEUED}", text) is not None


def overview_text(page):
    return page.evaluate("() => document.body.innerText")


def save_release_preview(ctx, log):
    page = ctx.page
    release.open_release_form(page, ctx.login, ctx.app_id, "production")
    page.wait_for_timeout(4000)
    page.get_by_role("button", name="Next", exact=True).click()
    page.get_by_text("Ready to release").first.wait_for(state="visible", timeout=60000)
    ctx.shots.take(page, "preview")
    page.get_by_role("button", name="Save", exact=True).click()
    page.wait_for_timeout(8000)
    ctx.shots.take(page, "preview_saved")
    log("Release confirmed and saved in Publishing overview.")


def open_publishing_overview(ctx):
    goto(ctx.page, ctx.url("publishing"))
    wait_ready(ctx.page)


def wait_until_enabled(button, sleep_ms, attempts=120, interval_ms=500):
    for _ in range(attempts):
        if button.is_enabled():
            return True
        sleep_ms(interval_ms)
    return button.is_enabled()


def click_send(ctx, log):
    page = ctx.page
    send = page.get_by_role("button", name=SEND_BUTTON).first
    send.wait_for(state="visible", timeout=30000)
    if not wait_until_enabled(send, page.wait_for_timeout):
        reason = overview_text(page)
        start = reason.find("To send changes for review")
        raise session.ConsoleError(
            "The send/submit button is disabled: " + (reason[start:start + 200].replace("\n", " ") if start >= 0 else "required steps remain")
        )
    log(f"Clicking: {send.inner_text().strip()}")
    send.click()
    page.wait_for_timeout(3000)
    ctx.shots.take(page, "confirm_dialog")
    confirm = page.get_by_role("button", name=SEND_BUTTON)
    if confirm.count() > 1:
        confirm.last.click()
    page.wait_for_timeout(8000)
    ctx.shots.take(page, "sent")
    log("Sent to Google for review.")


def sent_for_review(page):
    text = overview_text(page)
    return NOT_SUBMITTED not in text or "in review" in text.lower()


def run_send(package, log=lambda message: print(message, flush=True)):
    with console_session(package, "send") as ctx:
        for key, message in PREREQUISITES:
            if not ctx.state.get(key):
                raise session.ConsoleError(message)
        open_publishing_overview(ctx)
        if sent_for_review(ctx.page):
            log("Nothing waiting to be sent: the changes are already submitted or in review.")
        else:
            if not release_queued(overview_text(ctx.page), ctx.state.get("release_build", "")):
                save_release_preview(ctx, log)
                open_publishing_overview(ctx)
            else:
                log("Release already confirmed in Publishing overview.")
            click_send(ctx, log)
            open_publishing_overview(ctx)
            if not sent_for_review(ctx.page):
                raise session.ConsoleError("Console still lists changes as not submitted after sending")
            ctx.shots.take(ctx.page, "verified")
    return update_state(package, {"release_sent": True})
