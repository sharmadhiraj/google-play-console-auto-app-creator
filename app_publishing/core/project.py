import subprocess
from dataclasses import dataclass
from pathlib import Path


class ProjectError(Exception):
    pass


@dataclass(frozen=True)
class FlutterProject:
    root: Path

    @property
    def android_dir(self):
        return self.root / "android"

    @property
    def app_dir(self):
        return self.android_dir / "app"

    @property
    def gradle_file(self):
        for name in ("build.gradle", "build.gradle.kts"):
            candidate = self.app_dir / name
            if candidate.exists():
                return candidate
        raise ProjectError(f"No android/app/build.gradle(.kts) in {self.root}")

    @property
    def keystore_file(self):
        return self.app_dir / "key.jks"

    @property
    def properties_file(self):
        return self.android_dir / "keystore.properties"

    @property
    def archive_root(self):
        return self.android_dir / "keystore-archive"


def find_flutter_project(start):
    current = Path(start).resolve()
    for candidate in (current, *current.parents):
        if (candidate / "pubspec.yaml").exists():
            if not (candidate / "android").is_dir():
                raise ProjectError(f"{candidate} has pubspec.yaml but no android/ folder")
            return FlutterProject(root=candidate)
    raise ProjectError(f"No Flutter project (pubspec.yaml) found from {current}")


def git_ignored(project, relative_paths):
    """Return the subset of relative_paths that git ignores. Empty if not a git repo."""
    inside = subprocess.run(
        ["git", "-C", str(project.root), "rev-parse", "--is-inside-work-tree"],
        capture_output=True,
        text=True,
    )
    if inside.returncode != 0:
        return []
    ignored = []
    for rel in relative_paths:
        check = subprocess.run(
            ["git", "-C", str(project.root), "check-ignore", "-q", rel],
            capture_output=True,
        )
        if check.returncode == 0:
            ignored.append(rel)
    return ignored


GITIGNORE_MARKER = "# Signing keys are committed on purpose (private repo)"
GITIGNORE_BLOCK = f"""{GITIGNORE_MARKER}
!/app/key.jks
!/keystore.properties
!/keystore-archive/
!/keystore-archive/**
"""


IGNORE_MARKER = "# Signing keys: never commit"
IGNORE_BLOCK = f"""{IGNORE_MARKER}
/app/key.jks
/keystore.properties
/keystore-archive/
"""


def ignore_key_files(project, relative_paths):
    """Append ignore rules to android/.gitignore for any key file git would track, so keys are never committed by accident."""
    if len(git_ignored(project, relative_paths)) == len(relative_paths):
        return
    gitignore = project.android_dir / ".gitignore"
    existing = gitignore.read_text() if gitignore.exists() else ""
    if IGNORE_MARKER not in existing:
        separator = "" if existing.endswith("\n") or not existing else "\n"
        gitignore.write_text(existing + separator + "\n" + IGNORE_BLOCK)


def unignore_key_files(project, relative_paths):
    """Append negation rules to android/.gitignore, then return whatever is still ignored."""
    ignored = git_ignored(project, relative_paths)
    if not ignored:
        return []
    gitignore = project.android_dir / ".gitignore"
    existing = gitignore.read_text() if gitignore.exists() else ""
    if GITIGNORE_MARKER not in existing:
        separator = "" if existing.endswith("\n") or not existing else "\n"
        gitignore.write_text(existing + separator + "\n" + GITIGNORE_BLOCK)
    return git_ignored(project, relative_paths)
