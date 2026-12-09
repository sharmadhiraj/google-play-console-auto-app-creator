import hashlib
import json
import os
import re
import shutil
import subprocess
import zipfile
from dataclasses import dataclass
from pathlib import Path

from app_publishing.core import keystore
from app_publishing.play import facts as play_facts
from app_publishing.play import metadata as play_metadata
from app_publishing.play import preflight as play_preflight
from app_publishing.core.project import FlutterProject
from app_publishing.core import paths
from app_publishing.play.console.state import load_state

AAB_RELATIVE_PATH = "build/app/outputs/bundle/release/app-release.aab"
MIN_JDK = 17
AD_ID_PERMISSION = "com.google.android.gms.permission.AD_ID"
AAB_MANIFEST = "base/manifest/AndroidManifest.xml"


class BuildError(Exception):
    pass


@dataclass(frozen=True)
class BuildRecord:
    package: str
    version: str
    build: str
    aab: str
    size_bytes: int
    sha256: str
    signer_sha1: str


def jdk_major_version(java_home):
    java = Path(java_home) / "bin" / "java"
    if not java.exists():
        return None
    result = subprocess.run([str(java), "-version"], capture_output=True, text=True)
    match = re.search(r'version "(\d+)(?:\.(\d+))?', result.stderr + result.stdout)
    if not match:
        return None
    major = int(match.group(1))
    return int(match.group(2)) if major == 1 else major


def find_jdk_home(env=None):
    env = os.environ if env is None else env
    current = env.get("JAVA_HOME")
    if current and (jdk_major_version(current) or 0) >= MIN_JDK:
        return current
    result = subprocess.run(["/usr/libexec/java_home", "-v", f"{MIN_JDK}+"], capture_output=True, text=True)
    candidate = result.stdout.strip()
    if result.returncode == 0 and candidate and (jdk_major_version(candidate) or 0) >= MIN_JDK:
        return candidate
    return None


def signing_gate(project: FlutterProject):
    errors = []
    if not project.keystore_file.is_file():
        errors.append("android/app/key.jks missing, run `app-publishing play keystore`")
    if not project.properties_file.is_file():
        errors.append("android/keystore.properties missing, run `app-publishing play keystore`")
    gradle_text = project.gradle_file.read_text()
    if not re.search(r'signingConfigs\.release|getByName\(\s*"release"\s*\)', gradle_text):
        errors.append(f"{project.gradle_file.name} does not sign release builds with the release key")
    if errors:
        return errors, None
    props = keystore.parse_properties(project.properties_file.read_text())
    try:
        fingerprints = keystore.read_fingerprints(
            project.app_dir / props["RELEASE_STORE_FILE"], props["RELEASE_STORE_PASSWORD"]
        )
    except (KeyError, keystore.KeystoreError) as error:
        return [f"keystore does not open with keystore.properties: {error}"], None
    return [], fingerprints


def pinned_versions(gradle_text):
    """Gradle settings that hardcode a version, so the AAB ignores pubspec.yaml."""
    problems = []
    for key in ("versionCode", "versionName"):
        match = re.search(rf"^\s*{key}\s*=?\s*(.+?)\s*$", gradle_text, re.M)
        if match and "flutter." not in match.group(1):
            problems.append(f"{key} in build.gradle is {match.group(1)}, want flutter.{key}")
    return problems


def version_gate(project: FlutterProject):
    errors = [f"{problem}: the AAB would not carry the pubspec version" for problem in pinned_versions(project.gradle_file.read_text())]
    app = play_facts.collect_facts(project, {})["app"]
    state = load_state(app["package"])
    if state.get("release_uploaded") and state.get("release_build") == app["build"]:
        errors.append(f"build number {app['build']} is already uploaded to Play, bump `version` in pubspec.yaml first")
    return errors


def check_ad_id(project: FlutterProject, aab: Path):
    """No ads signal means the forms declare no advertising ID: an AAB that still carries AD_ID is blocked at send."""
    if "ads" in play_facts.collect_facts(project, {})["signals"]:
        return
    with zipfile.ZipFile(aab) as bundle:
        declared = AD_ID_PERMISSION.encode() in bundle.read(AAB_MANIFEST)
    if declared:
        raise BuildError(
            f"the app has no ads but the AAB declares {AD_ID_PERMISSION}, so Play rejects the advertising ID declaration. "
            f'Add <uses-permission android:name="{AD_ID_PERMISSION}" tools:node="remove"/> to '
            "android/app/src/main/AndroidManifest.xml (with xmlns:tools on <manifest>) and rebuild"
        )


def check_gates(project: FlutterProject):
    """Returns (errors, expected_signer_fingerprints). Empty errors means safe to build."""
    errors, fingerprints = signing_gate(project)
    preflight = play_preflight.run_preflight(project)
    errors += [f"preflight: {e}" for e in preflight.errors]
    errors += version_gate(project)
    try:
        play_metadata.require_approved(project)
    except FileNotFoundError as error:
        errors.append(f"metadata: {Path(error.args[0]).name} missing, run `app-publishing play facts` and /play-metadata")
    except ValueError as error:
        errors.append(f"metadata: {error}")
    return errors, fingerprints


def run_flutter_build(project: FlutterProject, jdk_home):
    flutter = shutil.which("flutter")
    if not flutter:
        raise BuildError("flutter not found on PATH")
    env = dict(os.environ)
    if jdk_home:
        env["JAVA_HOME"] = jdk_home
    cleaned = subprocess.run([flutter, "clean"], cwd=project.root, env=env)
    if cleaned.returncode != 0:
        raise BuildError(f"flutter clean failed (exit {cleaned.returncode})")
    result = subprocess.run([flutter, "build", "appbundle", "--release"], cwd=project.root, env=env)
    if result.returncode != 0:
        raise BuildError(f"flutter build appbundle failed (exit {result.returncode})")


def aab_signer_sha1(aab_path):
    result = subprocess.run(
        ["keytool", "-printcert", "-jarfile", str(aab_path)], capture_output=True, text=True
    )
    match = re.search(r"SHA1:\s*([0-9A-F:]+)", result.stdout)
    if result.returncode != 0 or not match:
        raise BuildError(f"AAB is not signed or unreadable: {(result.stderr or result.stdout).strip()}")
    return match.group(1)


def verify_aab(aab_path, expected_sha1):
    signer = aab_signer_sha1(aab_path)
    if signer != expected_sha1:
        raise BuildError(f"AAB is signed with {signer}, expected the release key {expected_sha1}")
    return signer


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build_record(project: FlutterProject, expected_sha1):
    aab = project.root / AAB_RELATIVE_PATH
    if not aab.is_file():
        raise BuildError(f"Expected AAB not found at {AAB_RELATIVE_PATH}")
    signer = verify_aab(aab, expected_sha1)
    facts = play_facts.collect_facts(project, {})
    return BuildRecord(
        package=facts["app"]["package"],
        version=facts["app"]["version"],
        build=facts["app"]["build"],
        aab=AAB_RELATIVE_PATH,
        size_bytes=aab.stat().st_size,
        sha256=sha256_file(aab),
        signer_sha1=signer,
    )


def write_build_record(record, runs_dir=paths.RUNS_DIR):
    target = runs_dir / record.package / "build.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(record.__dict__, indent=2) + "\n")
    return target


def remove_stale_aab(project: FlutterProject):
    aab = project.root / AAB_RELATIVE_PATH
    if aab.exists():
        aab.unlink()


def build(project: FlutterProject, runs_dir=paths.RUNS_DIR):
    errors, fingerprints = check_gates(project)
    if errors:
        raise BuildError("Not ready to build:\n  " + "\n  ".join(errors))
    jdk_home = find_jdk_home()
    if jdk_home is None:
        raise BuildError(f"No JDK {MIN_JDK}+ found, install one or set JAVA_HOME")
    remove_stale_aab(project)
    run_flutter_build(project, jdk_home)
    check_ad_id(project, project.root / AAB_RELATIVE_PATH)
    record = build_record(project, fingerprints.sha1)
    return record, write_build_record(record, runs_dir)
