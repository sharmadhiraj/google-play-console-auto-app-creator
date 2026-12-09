import json
import re
from dataclasses import dataclass, field

from app_publishing.core import paths, png
from app_publishing.core.project import FlutterProject

MB = 1024 * 1024

ICON_PATH = "android/play_store_icon.png"
FEATURE_GRAPHIC_PATH = "android/feature_graphic.png"
PHONE_DIR = ".maestro/screenshots/store_final/android-phone"
TABLET_DIR = ".maestro/screenshots/store_final/android-tablet"

APP_SETTINGS_FILE = ".app-publishing.json"
ASSET_KEYS = ("icon", "feature_graphic", "phone_screenshots", "tablet_screenshots")
SKIP_DIRS = {".git", ".dart_tool", "build", "Pods", "node_modules", ".gradle", ".idea", "runs"}

ICON_SIZE = (512, 512)
FEATURE_GRAPHIC_SIZE = (1024, 500)
PHONE_SIZE = (1080, 1920)
TABLET_SIZE = (1600, 2560)
SCREENSHOT_MIN, SCREENSHOT_MAX = 2, 8

ICON_MAX_BYTES = 1 * MB
FEATURE_GRAPHIC_MAX_BYTES = 15 * MB
SCREENSHOT_MAX_BYTES = 8 * MB


@dataclass(frozen=True)
class AssetPaths:
    icon: str = ICON_PATH
    feature_graphic: str = FEATURE_GRAPHIC_PATH
    phone_dir: str = PHONE_DIR
    tablet_dir: str = TABLET_DIR


def read_json(path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


def resolve_assets(project):
    """Asset locations: <app>/.app-publishing.json, then config.json, then the built-in defaults.
    Paths are relative to the app folder, or absolute."""
    configured = {}
    for source in (read_json(paths.CONFIG_PATH), read_json(project.root / APP_SETTINGS_FILE)):
        configured.update(source.get("assets") or {})
    return AssetPaths(
        icon=configured.get("icon", ICON_PATH),
        feature_graphic=configured.get("feature_graphic", FEATURE_GRAPHIC_PATH),
        phone_dir=configured.get("phone_screenshots", PHONE_DIR),
        tablet_dir=configured.get("tablet_screenshots", TABLET_DIR),
    )


def save_assets(project, **locations):
    """Merge the given asset locations (keys of ASSET_KEYS) into <app>/.app-publishing.json."""
    target = project.root / APP_SETTINGS_FILE
    settings = read_json(target)
    settings.setdefault("assets", {}).update({k: v for k, v in locations.items() if v})
    target.write_text(json.dumps(settings, indent=2) + "\n")
    return target


def find_candidates(project):
    """PNG files in the app whose size matches an asset slot, so the user can confirm instead of typing paths."""
    wanted = {"icon": ICON_SIZE, "feature_graphic": FEATURE_GRAPHIC_SIZE, "phone_screenshots": PHONE_SIZE, "tablet_screenshots": TABLET_SIZE}
    found = {key: [] for key in wanted}
    for file in sorted(project.root.rglob("*.png")):
        relative = file.relative_to(project.root)
        if SKIP_DIRS & set(relative.parts):
            continue
        try:
            info = png.read_png_info(file)
        except (png.PngError, OSError):
            continue
        for key, size in wanted.items():
            if (info.width, info.height) == size:
                found[key].append(str(relative))
    return found


@dataclass
class PreflightReport:
    errors: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    ok: list = field(default_factory=list)

    @property
    def passed(self):
        return not self.errors


def check_image(root, rel_path, expected_size, max_bytes, report):
    path = root / rel_path
    if not path.is_file():
        report.errors.append(f"{rel_path}: missing")
        return False
    problems = []
    try:
        info = png.read_png_info(path)
    except png.PngError as error:
        report.errors.append(f"{rel_path}: {error}")
        return False
    if (info.width, info.height) != expected_size:
        problems.append(f"is {info.width}x{info.height}, expected {expected_size[0]}x{expected_size[1]}")
    size = path.stat().st_size
    if size > max_bytes:
        problems.append(f"is {size / MB:.1f} MB, max {max_bytes / MB:.0f} MB")
    for problem in problems:
        report.errors.append(f"{rel_path}: {problem}")
    if not problems:
        report.ok.append(f"{rel_path}: {info.width}x{info.height}, {size / 1024:.0f} KB")
    return not problems


def screenshot_sort_key(path):
    match = re.match(r"(\d+)", path.name)
    return (0, int(match.group(1)), path.name) if match else (1, 0, path.name)


def sorted_screenshots(directory):
    if not directory.is_dir():
        return []
    return sorted(directory.glob("*.png"), key=screenshot_sort_key)


def check_screenshots(root, rel_dir, expected_size, report, required):
    directory = root / rel_dir
    files = sorted_screenshots(directory)
    if not files:
        if required:
            report.errors.append(f"{rel_dir}: no PNG files found, need {SCREENSHOT_MIN} to {SCREENSHOT_MAX}")
        else:
            report.ok.append(f"{rel_dir}: none (optional)")
        return
    if not SCREENSHOT_MIN <= len(files) <= SCREENSHOT_MAX:
        report.errors.append(f"{rel_dir}: {len(files)} files, need {SCREENSHOT_MIN} to {SCREENSHOT_MAX}")
    for file in files:
        check_image(root, str(file), expected_size, SCREENSHOT_MAX_BYTES, report)


def run_preflight(project: FlutterProject):
    root = project.root
    report = PreflightReport()
    assets = resolve_assets(project)
    check_image(root, assets.icon, ICON_SIZE, ICON_MAX_BYTES, report)
    check_image(root, assets.feature_graphic, FEATURE_GRAPHIC_SIZE, FEATURE_GRAPHIC_MAX_BYTES, report)
    check_screenshots(root, assets.phone_dir, PHONE_SIZE, report, required=True)
    check_screenshots(root, assets.tablet_dir, TABLET_SIZE, report, required=False)
    return report
