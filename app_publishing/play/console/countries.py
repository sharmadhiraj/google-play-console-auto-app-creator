import re

from app_publishing.play.console import session
from app_publishing.play.console.common import console_session, goto, wait_ready
from app_publishing.play.console.state import update_state

SETTLE_TIMEOUT_MS = 30000
COUNT_PATTERN = re.compile(r"(\d+) countries / regions")


def count_targeted(page_text):
    match = COUNT_PATTERN.search(page_text)
    if match:
        return int(match.group(1))
    return sum(1 for line in page_text.splitlines() if line.strip() == "Targeted")


def targeted_count(page):
    return count_targeted(page.evaluate("() => document.body.innerText"))


def open_countries_tab(ctx):
    goto(ctx.page, ctx.url("tracks/production"))
    wait_ready(ctx.page)
    ctx.page.get_by_role("tab", name="Countries / regions").first.click(force=True)
    wait_ready(ctx.page)
    ctx.page.wait_for_function(
        "() => /Add countries \\/ regions|Edit countries \\/ regions|\\d+ countries \\/ regions/.test(document.body.innerText)",
        timeout=SETTLE_TIMEOUT_MS,
    )


def select_all_and_save(ctx):
    page = ctx.page
    add = page.get_by_role("button", name="Add countries / regions")
    if add.count():
        add.click()
    else:
        page.get_by_role("button", name="Edit countries / regions").click()
    header = page.get_by_role("checkbox", name="Select all rows")
    header.wait_for(state="visible", timeout=15000)
    header.check(force=True)
    if not header.is_checked():
        raise session.ConsoleError("Could not tick 'Select all rows' in the countries list")
    ctx.shots.take(page, "all_selected")
    save = page.get_by_role("button", name="Save", exact=True)
    page.wait_for_function(
        "() => [...document.querySelectorAll('button')].some(b => b.innerText.trim() === 'Save' && !b.disabled)",
        timeout=SETTLE_TIMEOUT_MS,
    )
    save.click()
    page.wait_for_function(
        "() => { const b = [...document.querySelectorAll('button')].find(x => x.innerText.trim() === 'Save'); return !b || b.disabled; }",
        timeout=SETTLE_TIMEOUT_MS,
    )
    page.wait_for_timeout(2500)


def run_countries(package, log=lambda message: print(message, flush=True)):
    with console_session(package, "countries") as ctx:
        open_countries_tab(ctx)
        if targeted_count(ctx.page) > 0:
            log(f"Production already targets {targeted_count(ctx.page)} countries / regions.")
        else:
            select_all_and_save(ctx)
            open_countries_tab(ctx)
            if targeted_count(ctx.page) == 0:
                raise session.ConsoleError("Production still shows 0 countries / regions after saving")
            ctx.shots.take(ctx.page, "saved")
            log(f"Production now targets {targeted_count(ctx.page)} countries / regions.")
        count = targeted_count(ctx.page)
    return update_state(package, {"countries_targeted": count})
