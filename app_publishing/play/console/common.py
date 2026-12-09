from contextlib import contextmanager
from dataclasses import dataclass

from app_publishing.play.console import chrome, session
from app_publishing.play.console.shots import Shots
from app_publishing.play.console.state import load_state

VIEWPORT = {"width": 1280, "height": 1300}


# The "Please help us improve Play Console" survey iframe intercepts clicks near the bottom right.
HIDE_SURVEY_JS = """(() => {
    const hide = () => document.querySelectorAll("#google-hats-survey").forEach(el => el.remove());
    setInterval(hide, 300);
})()"""


def app_url(login, app_id, page_name):
    return f"https://play.google.com/console/u/0/developers/{login['developer_id']}/app/{app_id}/{page_name}"


def goto(page, url, wait_until="domcontentloaded", timeout=60000, attempts=2):
    """Console pages are sometimes slow: retry a timed-out navigation once before failing."""
    from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

    for attempt in range(attempts):
        try:
            page.goto(url, wait_until=wait_until, timeout=timeout)
            return
        except PlaywrightTimeoutError:
            if attempt == attempts - 1:
                raise


def wait_ready(page, min_chars=700, stable_polls=3, poll_ms=250, timeout_ms=25000):
    """Wait until the page's text is long enough and has stopped changing.

    Console polls forever, so 'networkidle' takes 5 to 13 seconds while the content is ready in about 2.
    """
    waited, last, steady = 0, -1, 0
    while waited < timeout_ms:
        size = page.evaluate("() => document.body.innerText.length")
        steady = steady + 1 if size == last and size >= min_chars else 0
        if steady >= stable_polls:
            return
        last = size
        page.wait_for_timeout(poll_ms)
        waited += poll_ms
    raise TimeoutError("The Console page never settled")


def goto_ready(page, url, **kwargs):
    goto(page, url)
    wait_ready(page, **kwargs)


@dataclass
class ConsoleContext:
    package: str
    page: object
    login: dict
    state: dict
    shots: Shots

    @property
    def app_id(self):
        return self.state.get("app_id")

    def url(self, page_name):
        return app_url(self.login, self.app_id, page_name)


@contextmanager
def console_session(package, step, require_app=True):
    """One logged-in Console tab with a fixed viewport, an error screenshot on failure, and clean-up."""
    state = load_state(package)
    if require_app and not state.get("app_created"):
        raise session.ConsoleError("App is not created yet. Run `app-publishing play console create-app` first.")
    login = session.load_state()
    if not login:
        raise session.ConsoleError("No saved login. Run `app-publishing play console login` first.")

    sync_playwright = session.import_playwright()
    chrome.ensure_chrome()
    shots = Shots(package, step)
    with sync_playwright() as playwright:
        browser = playwright.chromium.connect_over_cdp(chrome.debug_endpoint())
        page = browser.contexts[0].new_page()
        page.set_viewport_size(VIEWPORT)
        page.add_init_script(HIDE_SURVEY_JS)
        try:
            yield ConsoleContext(package=package, page=page, login=login, state=state, shots=shots)
        except Exception:
            try:
                shots.take(page, "error")
            except Exception:
                pass
            raise
        finally:
            page.close()
            browser.close()
