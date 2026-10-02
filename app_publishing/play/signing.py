import json
import re
import shutil
import tempfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional

from app_publishing.core import gradle, paths
from app_publishing.core import keystore
from app_publishing.play.console.state import load_state, update_state
from app_publishing.core.project import FlutterProject, ProjectError, ignore_key_files, unignore_key_files

KEYSTORE_FILE_NAME = "key.jks"


@dataclass(frozen=True)
class KeystoreResult:
    alias: str
    application_id: str
    keystore_file: Path
    properties_file: Path
    gradle_file: Path
    fingerprints: keystore.Fingerprints
    archive_dir: Optional[Path]


DEFAULT_CONFIG = {
    "certificate_owner": "CN=App Developer",
    "key_size": 2048,
    "validity_days": 10000,
    "password_length": 24,
}


def load_config(path=None):
    path = Path(path or paths.CONFIG_PATH)
    user_config = json.loads(path.read_text()) if path.exists() else {}
    return {**DEFAULT_CONFIG, **user_config}


def existing_key_files(project, gradle_text):
    """Files that make up the app's current signing setup, to be archived."""
    files = []
    properties_candidates = [project.properties_file, project.android_dir / "key.properties"]
    for props_file in properties_candidates:
        if not props_file.exists():
            continue
        files.append(props_file)
        props = keystore.parse_properties(props_file.read_text())
        store_name = props.get("RELEASE_STORE_FILE") or props.get("storeFile")
        if store_name:
            candidate = (project.app_dir / store_name).resolve()
            if candidate.exists():
                files.append(candidate)
    if project.keystore_file.exists() and project.keystore_file.resolve() not in [f.resolve() for f in files]:
        files.append(project.keystore_file)
    return files


def has_existing_signing(gradle_text, key_files):
    if key_files:
        return True
    return bool(re.search(r"keystoreProperties|signingConfigs\s*\{[^}]*release", gradle_text))


def archive_existing(project, gradle_text, key_files, timestamp):
    archive_dir = project.archive_root / timestamp
    archive_dir.mkdir(parents=True)
    (archive_dir / project.gradle_file.name).write_text(gradle_text)
    for path in key_files:
        target = archive_dir / path.name
        if target.exists():
            target = archive_dir / f"{path.parent.name}_{path.name}"
        shutil.move(str(path), str(target))
    return archive_dir


def setup_keystore(project: FlutterProject, config, now=None):
    now = now or datetime.now()
    gradle_file = project.gradle_file
    gradle_text = gradle_file.read_text()
    dialect = gradle.detect_dialect(gradle_file.name)

    application_id = gradle.read_application_id(gradle_text)
    alias = keystore.alias_from_application_id(application_id)
    if load_state(application_id).get("release_uploaded"):
        raise ProjectError(
            f"{application_id} already has a release uploaded to Play: replacing its signing key would break updates. Refusing."
        )

    patched = gradle.patch_signing(gradle_text, dialect)
    if gradle.patch_signing(patched, dialect) != patched:
        raise gradle.GradlePatchError("Patched Gradle file is not stable on re-patch, refusing to write")

    key_files = [
        f"android/app/{KEYSTORE_FILE_NAME}",
        "android/keystore.properties",
        "android/keystore-archive/placeholder/key.jks",
        "android/keystore-archive/placeholder/key.properties",
        "android/keystore-archive/placeholder/old.keystore",
    ]
    if config.get("commit_signing_keys"):
        still_ignored = unignore_key_files(project, key_files)
        if still_ignored:
            raise ProjectError(
                "git still ignores files that must be committed: " + ", ".join(still_ignored)
                + ". A .gitignore outside android/ (or a global one) is responsible."
            )
    else:
        ignore_key_files(project, key_files)

    password = keystore.generate_password(config["password_length"])
    with tempfile.TemporaryDirectory() as tmp:
        new_key = Path(tmp) / KEYSTORE_FILE_NAME
        keystore.generate_keystore(
            new_key,
            alias,
            password,
            config["certificate_owner"],
            config["key_size"],
            config["validity_days"],
        )
        fingerprints = keystore.read_fingerprints(new_key, password)

        key_files = existing_key_files(project, gradle_text)
        archive_dir = None
        if has_existing_signing(gradle_text, key_files):
            archive_dir = archive_existing(project, gradle_text, key_files, now.strftime("%Y%m%d-%H%M%S"))

        shutil.move(str(new_key), str(project.keystore_file))

    project.properties_file.write_text(keystore.render_properties(KEYSTORE_FILE_NAME, password, alias))
    gradle_file.write_text(patched)
    update_state(application_id, {"keystore_sha1": fingerprints.sha1})

    return KeystoreResult(
        alias=alias,
        application_id=application_id,
        keystore_file=project.keystore_file,
        properties_file=project.properties_file,
        gradle_file=gradle_file,
        fingerprints=fingerprints,
        archive_dir=archive_dir,
    )
