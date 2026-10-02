import json
import os
import shutil
import signal
import subprocess
import time
import urllib.request
from pathlib import Path
from app_publishing.core import paths

CHROME_CANDIDATES = (
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/usr/bin/google-chrome",
    "/usr/bin/google-chrome-stable",
    "/opt/google/chrome/chrome",
)


def find_chrome():
    override = os.environ.get("CHROME_PATH")
    if override:
        return override
    for candidate in CHROME_CANDIDATES:
        if Path(candidate).exists():
            return candidate
    return shutil.which("google-chrome") or CHROME_CANDIDATES[0]


CHROME_BINARY = find_chrome()
DEBUG_PORT = 9222
CONSOLE_URL = "https://play.google.com/console"


class ChromeError(Exception):
    pass


def home_dir():
    return paths.home_dir()


def profile_dir():
    return home_dir() / "chrome-profile"


def debug_endpoint(port=DEBUG_PORT):
    return f"http://127.0.0.1:{port}"


def debug_port_open(port=DEBUG_PORT):
    try:
        with urllib.request.urlopen(f"{debug_endpoint(port)}/json/version", timeout=1) as response:
            return "Browser" in json.load(response)
    except (OSError, ValueError):
        return False


def chrome_command(port=DEBUG_PORT, url=CONSOLE_URL):
    return [
        CHROME_BINARY,
        f"--remote-debugging-port={port}",
        f"--user-data-dir={profile_dir()}",
        "--no-first-run",
        "--no-default-browser-check",
        url,
    ]


def page_targets(port=DEBUG_PORT):
    try:
        with urllib.request.urlopen(f"{debug_endpoint(port)}/json/list", timeout=2) as response:
            return [target for target in json.load(response) if target.get("type") == "page"]
    except (OSError, ValueError):
        return []


def ensure_a_tab(port=DEBUG_PORT):
    """Chrome refuses debugger attachments when it has no open tab, so keep one open."""
    if page_targets(port):
        return
    request = urllib.request.Request(f"{debug_endpoint(port)}/json/new?about:blank", method="PUT")
    try:
        urllib.request.urlopen(request, timeout=5).close()
    except OSError as error:
        raise ChromeError(f"Chrome has no open tab and a new one could not be opened: {error}") from error


def automation_chrome_pids(port=DEBUG_PORT, ps_output=None):
    """Main-process ids of the Chrome started by this tool: both our debug port AND our profile folder must match."""
    if ps_output is None:
        ps_output = subprocess.run(["ps", "-axo", "pid=,args="], capture_output=True, text=True).stdout
    port_flag = f"--remote-debugging-port={port}"
    profile_flag = f"--user-data-dir={profile_dir()}"
    pids = []
    for line in ps_output.splitlines():
        pid, _, args = line.strip().partition(" ")
        if pid.isdigit() and port_flag in args and profile_flag in args and " --type=" not in args:
            pids.append(int(pid))
    return pids


def close_automation_chrome(port=DEBUG_PORT, wait_seconds=10):
    """Quit only the Chrome this tool started. The user's everyday Chrome uses another profile and is never matched."""
    pids = automation_chrome_pids(port)
    if not pids:
        return False
    for pid in pids:
        os.kill(pid, signal.SIGTERM)
    deadline = time.monotonic() + wait_seconds
    while time.monotonic() < deadline:
        if not debug_port_open(port):
            return True
        time.sleep(0.3)
    return False


def ensure_chrome(port=DEBUG_PORT, wait_seconds=20):
    if debug_port_open(port):
        ensure_a_tab(port)
        return False
    if not Path(CHROME_BINARY).exists():
        raise ChromeError(f"Google Chrome not found at {CHROME_BINARY}")
    profile_dir().mkdir(parents=True, exist_ok=True)
    subprocess.Popen(chrome_command(port), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    deadline = time.monotonic() + wait_seconds
    while time.monotonic() < deadline:
        if debug_port_open(port):
            ensure_a_tab(port)
            return True
        time.sleep(0.5)
    raise ChromeError(
        f"Chrome started but the debug port {port} did not open. "
        "If another Chrome using this profile is already running, quit it and retry."
    )
