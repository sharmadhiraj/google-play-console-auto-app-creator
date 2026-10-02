import json

from app_publishing.play import facts as play_facts
from app_publishing.core import paths


def state_path(package, runs_dir=None):
    return (runs_dir or paths.RUNS_DIR) / package / "play_state.json"


def load_state(package, runs_dir=None):
    path = state_path(package, runs_dir)
    return json.loads(path.read_text()) if path.is_file() else {}


def update_state(package, changes, runs_dir=None):
    path = state_path(package, runs_dir)
    state = load_state(package, runs_dir)
    state.update(changes)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n")
    return state
