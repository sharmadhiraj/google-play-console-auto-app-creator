"""Environment checks that catch a missing tool in seconds instead of ten minutes into a run."""
import importlib.util
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from app_publishing.core import paths
from app_publishing.play import build as play_build
from app_publishing.play import signing
from app_publishing.play.console import chrome

MIN_PYTHON = (3, 9)


@dataclass(frozen=True)
class Check:
    name: str
    ok: bool
    detail: str
    hint: str = ""
    fixable: bool = False


def check_python():
    ok = sys.version_info >= MIN_PYTHON
    return Check("python", ok, sys.version.split()[0], f"needs Python {MIN_PYTHON[0]}.{MIN_PYTHON[1]}+")


def check_tool(name, hint):
    found = shutil.which(name)
    return Check(name, bool(found), found or "not on PATH", hint)


def check_jdk():
    home = play_build.find_jdk_home()
    return Check("JDK 17+", bool(home), home or "none found", "install a JDK 17 or newer, or set JAVA_HOME")


def check_chrome():
    ok = Path(chrome.CHROME_BINARY).exists()
    return Check("Google Chrome", ok, chrome.CHROME_BINARY if ok else "not installed", "install Google Chrome")


def check_playwright():
    ok = importlib.util.find_spec("playwright") is not None
    return Check("browser tooling (.venv + Playwright)", ok, "installed" if ok else "missing", "run bin/setup", fixable=True)


def check_config():
    hint = "copy config.example.json to config.json and fill in your email and privacy policy URL"
    try:
        config = signing.load_config()
    except (OSError, ValueError) as error:
        return Check("config.json", False, str(error), hint)
    missing = []
    if not (config.get("store_contact") or {}).get("email"):
        missing.append("store_contact.email")
    if not config.get("privacy_policy_url_template"):
        missing.append("privacy_policy_url_template")
    return Check("config.json", not missing, "ok" if not missing else f"missing: {', '.join(missing)}", hint)


def run_checks():
    return [
        check_python(),
        check_config(),
        check_tool("flutter", "install Flutter and add it to PATH"),
        check_tool("keytool", "install a JDK (keytool ships with it)"),
        check_tool("jarsigner", "install a JDK (jarsigner ships with it)"),
        check_jdk(),
        check_chrome(),
        check_playwright(),
    ]


def render(checks):
    lines = []
    for item in checks:
        mark = "ok  " if item.ok else "FAIL"
        lines.append(f"  [{mark}] {item.name:<38} {item.detail}" + ("" if item.ok else f"   -> {item.hint}"))
    return "\n".join(lines)


def failures(checks):
    return [item for item in checks if not item.ok]


def fix(checks, runner=subprocess.run):
    """Apply the safe automatic fixes (only the browser tooling). Returns the names it attempted."""
    attempted = []
    for item in failures(checks):
        if item.fixable and "browser tooling" in item.name:
            runner([str(paths.ROOT / "bin" / "setup")], check=False)
            attempted.append(item.name)
    return attempted
