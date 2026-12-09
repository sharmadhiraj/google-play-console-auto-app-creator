import json
import plistlib
import re
import xml.etree.ElementTree as ET

from app_publishing.core import gradle
from app_publishing.play import preflight as play_preflight
from app_publishing.core.pubspec import parse_pubspec, split_version
from app_publishing.core.project import FlutterProject
from app_publishing.core import paths

ANDROID_NS = "{http://schemas.android.com/apk/res/android}"
ADMOB_META = "com.google.android.gms.ads.APPLICATION_ID"
README_EXCERPT_CHARS = 1500
MAX_SCREENS = 60

DEPENDENCY_SIGNALS = {
    "google_mobile_ads": "ads",
    "in_app_purchase": "purchases",
    "purchases_flutter": "purchases",
    "geolocator": "location",
    "location": "location",
    "camera": "camera",
    "image_picker": "camera_or_photos",
    "mobile_scanner": "camera",
    "google_sign_in": "account_sign_in",
    "sign_in_with_apple": "account_sign_in",
    "firebase_auth": "account_sign_in",
    "firebase_analytics": "analytics",
    "firebase_crashlytics": "crash_reporting",
    "firebase_messaging": "push_notifications",
    "flutter_local_notifications": "notifications",
    "http": "network",
    "dio": "network",
    "sqflite": "local_database",
    "hive": "local_database",
    "isar": "local_database",
    "shared_preferences": "local_storage",
    "webview_flutter": "webview",
    "url_launcher": "opens_external_links",
    "share_plus": "sharing",
    "permission_handler": "runtime_permissions",
}


def read_xml_attrs(path):
    return ET.parse(path).getroot() if path.exists() else None


def resolve_android_label(project, label):
    if not label or not label.startswith("@string/"):
        return label
    strings = project.app_dir / "src/main/res/values/strings.xml"
    root = read_xml_attrs(strings)
    if root is None:
        return None
    key = label.split("/", 1)[1]
    for item in root.findall("string"):
        if item.get("name") == key:
            return item.text
    return None


def read_manifest(project):
    manifest = read_xml_attrs(project.app_dir / "src/main/AndroidManifest.xml")
    if manifest is None:
        return {"label": None, "permissions": [], "features": [], "admob_app_id": None}
    application = manifest.find("application")
    label = application.get(ANDROID_NS + "label") if application is not None else None
    admob = None
    if application is not None:
        for meta in application.findall("meta-data"):
            if meta.get(ANDROID_NS + "name") == ADMOB_META:
                admob = meta.get(ANDROID_NS + "value")
    return {
        "label": resolve_android_label(project, label),
        "permissions": sorted(p.get(ANDROID_NS + "name") for p in manifest.findall("uses-permission")),
        "features": sorted(f.get(ANDROID_NS + "name") for f in manifest.findall("uses-feature")),
        "admob_app_id": admob,
    }


def read_ios_name(project):
    plist_path = project.root / "ios/Runner/Info.plist"
    if not plist_path.exists():
        return None
    with open(plist_path, "rb") as f:
        info = plistlib.load(f)
    for key in ("CFBundleDisplayName", "CFBundleName"):
        value = info.get(key)
        if value and not value.startswith("$("):
            return value
    return None


def read_sdk_values(gradle_text):
    def value_of(key):
        match = re.search(r"\b%s\s*=?\s*([^\s\n]+)" % key, gradle_text)
        if not match or match.group(1).startswith("flutter."):
            return None
        return match.group(1)
    return {
        "min_sdk": value_of("minSdkVersion") or value_of("minSdk"),
        "target_sdk": value_of("targetSdkVersion") or value_of("targetSdk"),
    }


def humanize(stem):
    return " ".join(word.capitalize() for word in stem.split("_") if word)


SCREEN_DIR_NAMES = {"screens", "screen", "pages", "page", "views", "features"}
SCREEN_SUFFIX = re.compile(r"_(screen|page|view)$")


def collect_screens(project):
    lib = project.root / "lib"
    if not lib.is_dir():
        return []
    names = set()
    for directory in [lib, *lib.rglob("*")]:
        if not directory.is_dir() or directory.name not in SCREEN_DIR_NAMES:
            continue
        for child in directory.iterdir():
            if child.is_dir():
                names.add(humanize(child.name))
            elif child.suffix == ".dart":
                names.add(humanize(SCREEN_SUFFIX.sub("", child.stem)))
    for file in lib.rglob("*.dart"):
        if SCREEN_SUFFIX.search(file.stem):
            names.add(humanize(SCREEN_SUFFIX.sub("", file.stem)))
    return sorted(names)[:MAX_SCREENS]


def collect_captions(project):
    directory = project.root / play_preflight.resolve_assets(project).phone_dir
    if not directory.is_dir():
        return []
    return [humanize(re.sub(r"^\d+_", "", f.stem)) for f in play_preflight.sorted_screenshots(directory)]


def collect_locales(project):
    locales = set()
    for arb in project.root.glob("lib/**/*.arb"):
        match = re.search(r"_([a-z]{2}(?:_[A-Z]{2})?)$", arb.stem)
        if match:
            locales.add(match.group(1))
    return sorted(locales)


def read_readme_excerpt(project):
    readme = project.root / "README.md"
    if not readme.exists():
        return None
    text = readme.read_text(errors="ignore").strip()
    if not text or "A new Flutter project" in text:
        return None
    return text[:README_EXCERPT_CHARS]


def count_pngs(project, rel_dir):
    directory = project.root / rel_dir
    return len(list(directory.glob("*.png"))) if directory.is_dir() else 0


def build_warnings(facts, config):
    warnings = []
    expected = config.get("admob_publisher_id")
    admob = facts["android"]["admob_app_id"]
    if expected and admob and not admob.startswith(expected):
        warnings.append(f"AdMob app ID {admob} does not belong to publisher {expected}")
    if "ads" in facts["signals"] and not admob:
        warnings.append("Ads dependency present but no AdMob app ID in AndroidManifest.xml")
    if not facts["app"]["description"]:
        warnings.append("pubspec.yaml has no description")
    return warnings


def collect_facts(project: FlutterProject, config):
    pubspec = parse_pubspec((project.root / "pubspec.yaml").read_text())
    gradle_text = project.gradle_file.read_text()
    manifest = read_manifest(project)
    version_name, build = split_version(pubspec.version)
    ios_name = read_ios_name(project)
    name_candidates = {
        "android_label": manifest["label"],
        "ios_display_name": ios_name,
        "pubspec_name": humanize(pubspec.name),
    }
    app_name = manifest["label"] or ios_name or humanize(pubspec.name)
    signals = sorted({tag for dep, tag in DEPENDENCY_SIGNALS.items() if dep in pubspec.dependencies})

    assets = play_preflight.resolve_assets(project)
    facts = {
        "schema": 1,
        "app": {
            "name": app_name,
            "name_candidates": name_candidates,
            "package": gradle.read_application_id(gradle_text),
            "version": version_name,
            "build": build,
            "description": pubspec.description,
        },
        "android": {
            **read_sdk_values(gradle_text),
            "permissions": manifest["permissions"],
            "features": manifest["features"],
            "admob_app_id": manifest["admob_app_id"],
        },
        "dependencies": sorted(dep for dep in pubspec.dependencies if dep != "flutter"),
        "signals": signals,
        "screens": collect_screens(project),
        "screenshot_captions": collect_captions(project),
        "locales": collect_locales(project),
        "readme_excerpt": read_readme_excerpt(project),
        "assets": {
            "icon": (project.root / assets.icon).is_file(),
            "feature_graphic": (project.root / assets.feature_graphic).is_file(),
            "phone_screenshots": count_pngs(project, assets.phone_dir),
            "tablet_screenshots": count_pngs(project, assets.tablet_dir),
        },
    }
    facts["warnings"] = build_warnings(facts, config)
    return facts


def write_facts(facts, runs_dir=paths.RUNS_DIR):
    target = runs_dir / facts["app"]["package"] / "facts.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(facts, indent=2, ensure_ascii=False) + "\n")
    return target
