import re

from app_publishing.play.console import forms
from app_publishing.play.console import session
from app_publishing.play.console.common import console_session
from app_publishing.play.console.state import update_state

CATEGORY = "All Other App Types"
SETTLE_TIMEOUT_MS = 20000
OVERVIEW = "content-rating-overview"


def is_completed(page):
    return "IARC certificate ID" in page.evaluate("() => document.body.innerText")


def answer_all_no(page):
    for _ in range(20):
        radios = page.get_by_role("radio", name="No", exact=True)
        todo = [
            i for i in range(radios.count())
            if radios.nth(i).is_visible() and radios.nth(i).get_attribute("aria-checked") != "true"
        ]
        if not todo:
            return
        radios.nth(todo[0]).evaluate("e => e.click()")
        page.wait_for_timeout(600)
    raise session.ConsoleError("Content rating questionnaire kept showing unanswered questions")


def fill_category_step(page, email, shots):
    start = page.get_by_text("Start questionnaire", exact=True)
    if start.count():
        start.first.click()
    else:
        page.get_by_role("button", name="Edit", exact=True).first.click()
    box = page.get_by_role("textbox").first
    box.wait_for(state="visible", timeout=15000)
    if box.input_value() != email:
        box.fill(email)
    page.get_by_role("radio", name=CATEGORY).check(force=True)
    terms = page.locator("input[type=checkbox]").first
    if not terms.is_checked():
        terms.check(force=True)
    shots.take(page, "category")
    page.get_by_role("button", name="Next", exact=True).click()


def fill_questionnaire_step(page, shots):
    page.get_by_text("Downloaded App", exact=True).first.wait_for(state="visible", timeout=15000)
    answer_all_no(page)
    shots.take(page, "answers")
    page.get_by_role("button", name="Save", exact=True).click()
    page.wait_for_function(
        "() => { const b = [...document.querySelectorAll('button')].find(x => x.innerText.trim() === 'Next'); return !!b && !b.disabled; }",
        timeout=SETTLE_TIMEOUT_MS,
    )
    page.get_by_role("button", name="Next", exact=True).click()
    page.wait_for_timeout(3500)
    shots.take(page, "summary")


def submit_summary(page, shots):
    final = page.get_by_role("button", name=re.compile(r"^(Submit|Save)$"))
    final.last.wait_for(state="visible", timeout=15000)
    final.last.click()
    page.wait_for_timeout(5000)
    shots.take(page, "submitted")


def run_content_rating(package, config, log=lambda message: print(message, flush=True)):
    email = (config.get("store_contact") or {}).get("email", "")
    if not email:
        raise session.ConsoleError("config.json store_contact.email is required for the content rating")
    with console_session(package, "content-rating") as ctx:
        page = ctx.page
        forms.go(page, ctx.login, ctx.app_id, OVERVIEW)
        if is_completed(page):
            log("Content rating already completed.")
        else:
            log(f"Submitting the questionnaire: {CATEGORY}, all nine questions No, contact {email}")
            fill_category_step(page, email, ctx.shots)
            fill_questionnaire_step(page, ctx.shots)
            submit_summary(page, ctx.shots)
            forms.go(page, ctx.login, ctx.app_id, OVERVIEW)
            if not is_completed(page):
                raise session.ConsoleError("Content rating is not shown as completed in Console after submitting")
            log("Content rating submitted and shown as completed.")
    return update_state(package, {"content_rating_done": True})
