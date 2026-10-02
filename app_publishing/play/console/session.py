import json
import re
import time
from dataclasses import dataclass

from app_publishing.play.console import chrome

DEVELOPER_URL = re.compile(r"play\.google\.com/console/u/\d+/developers/(\d+)")
LOGIN_HOSTS = ("accounts.google.com",)


class ConsoleError(Exception):
    pass


@dataclass(frozen=True)
class LoginResult:
    developer_id: str
    url: str


def parse_developer_id(url):
    match = DEVELOPER_URL.search(url or "")
    return match.group(1) if match else None


def find_login(urls):
    for url in urls:
        developer_id = parse_developer_id(url)
        if developer_id:
            return LoginResult(developer_id=developer_id, url=url)
    return None


def wait_for_login(get_urls, timeout_seconds, on_wait=None, poll_seconds=1.0, clock=time.monotonic, sleep=time.sleep):
    deadline = clock() + timeout_seconds
    announced = False
    while True:
        result = find_login(get_urls())
        if result:
            return result
        if clock() >= deadline:
            raise ConsoleError(f"Not logged in to Play Console within {timeout_seconds} seconds")
        if on_wait and not announced:
            on_wait(get_urls())
            announced = True
        sleep(poll_seconds)


def state_file():
    return chrome.home_dir() / "console.json"


def save_state(result: LoginResult):
    path = state_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"developer_id": result.developer_id}, indent=2) + "\n")
    return path


def load_state():
    path = state_file()
    return json.loads(path.read_text()) if path.is_file() else None


def import_playwright():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as error:
        raise ConsoleError(
            "Playwright is not installed. Run bin/setup in the app-publishing project."
        ) from error
    return sync_playwright
