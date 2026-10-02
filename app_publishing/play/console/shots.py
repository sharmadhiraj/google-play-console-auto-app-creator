
from app_publishing.play import facts as play_facts
from app_publishing.core import paths


class Shots:
    def __init__(self, package, step, runs_dir=None):
        self.directory = (runs_dir or paths.RUNS_DIR) / package / "console" / step
        self.directory.mkdir(parents=True, exist_ok=True)
        self.count = len(list(self.directory.glob("*.png")))

    def take(self, page, name):
        self.count += 1
        path = self.directory / f"{self.count:02d}_{name}.png"
        page.screenshot(path=str(path))
        return path
