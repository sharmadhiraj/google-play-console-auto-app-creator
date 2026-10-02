import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONFIG_PATH = ROOT / "config.json"
DEFAULTS_DIR = ROOT / "defaults"
RUNS_DIR = Path(os.environ.get("APP_PUBLISHING_RUNS_DIR") or ROOT / "runs")


def home_dir():
    return Path(os.environ.get("APP_PUBLISHING_HOME") or Path.home() / ".app-publishing")
