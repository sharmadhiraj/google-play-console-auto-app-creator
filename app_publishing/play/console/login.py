from app_publishing.play.console import chrome
from app_publishing.play.console import session
from app_publishing.core import paths

DEFAULT_TIMEOUT_SECONDS = 600
SETTLE_SECONDS = 25
LOGIN_HOST = "accounts.google.com"
SCREENSHOT_DIR = paths.RUNS_DIR / "_console" / "login"


def developer_url(developer_id):
    return f"https://play.google.com/console/u/0/developers/{developer_id}/app-list"


def open_console_page(context, saved=None):
    """Go straight to the saved developer account when we know it: a fresh Chrome would land on the account picker."""
    page = context.pages[0] if context.pages else context.new_page()
    page.goto(developer_url(saved["developer_id"]) if saved else chrome.CONSOLE_URL)
    return page


def wait_for_existing_login(urls, page, settle_seconds=SETTLE_SECONDS, poll_ms=500):
    """Poll for the developer page URL, but give up early on the Google sign-in page."""
    waited = 0
    while True:
        current = urls()
        found = session.find_login(current)
        if found:
            return found
        if any(LOGIN_HOST in url for url in current) or waited >= settle_seconds * 1000:
            return None
        page.wait_for_timeout(poll_ms)
        waited += poll_ms


def chrome_on_login_page():
    """True when the automation Chrome shows a Google sign-in or verification page (never launches Chrome)."""
    try:
        sync_playwright = session.import_playwright()
        with sync_playwright() as playwright:
            browser = playwright.chromium.connect_over_cdp(chrome.debug_endpoint())
            found = any(LOGIN_HOST in page.url for context in browser.contexts for page in context.pages)
            browser.close()
            return found
    except Exception:
        return False


def wait_for_manual_login(log, timeout_seconds=DEFAULT_TIMEOUT_SECONDS):
    log("Google is asking you to sign in or verify (2-Step Verification). Finish it in the Chrome window.")
    log(f"Waiting up to {timeout_seconds // 60} minutes...")
    sync_playwright = session.import_playwright()
    with sync_playwright() as playwright:
        browser = playwright.chromium.connect_over_cdp(chrome.debug_endpoint())
        context = browser.contexts[0]
        result = session.wait_for_login(lambda: [p.url for p in context.pages], timeout_seconds)
        browser.close()
    session.save_state(result)
    log("Signed in, continuing.")
    return result


def run_login(check_only=False, timeout_seconds=DEFAULT_TIMEOUT_SECONDS, log=lambda message: print(message, flush=True)):
    sync_playwright = session.import_playwright()
    launched = chrome.ensure_chrome()
    log("Started Chrome with the app-publishing profile." if launched else "Attached to the running app-publishing Chrome.")

    with sync_playwright() as playwright:
        browser = playwright.chromium.connect_over_cdp(chrome.debug_endpoint())
        context = browser.contexts[0]
        page = open_console_page(context, session.load_state())
        page.wait_for_load_state("domcontentloaded")

        def urls():
            return [p.url for p in context.pages]

        already = wait_for_existing_login(urls, page)

        if already:
            result = already
            log("Already logged in to Play Console.")
        elif check_only:
            raise session.ConsoleError("Not logged in. Run `app-publishing play console login` and log in.")
        else:
            log("Log in to Play Console in the Chrome window that just opened (choose your developer account if asked).")
            log(f"Waiting up to {timeout_seconds // 60} minutes...")
            result = session.wait_for_login(urls, timeout_seconds)

        page = next((p for p in context.pages if p.url == result.url), page)
        page.wait_for_load_state("domcontentloaded")
        SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)
        shot = SCREENSHOT_DIR / "01_dashboard.png"
        page.screenshot(path=str(shot))
        title = page.title()
        browser.close()

    state_path = session.save_state(result)
    log(f"Developer account ID: {result.developer_id}")
    log(f"Page title          : {title}")
    log(f"Screenshot          : {shot}")
    log(f"Saved session info  : {state_path}")
    return result
