import re
import secrets
import shutil
import string
import subprocess
from dataclasses import dataclass

ALPHABET = string.ascii_letters + string.digits


class KeystoreError(Exception):
    pass


@dataclass(frozen=True)
class Fingerprints:
    sha1: str
    sha256: str


def generate_password(length):
    return "".join(secrets.choice(ALPHABET) for _ in range(length))


def alias_from_application_id(application_id):
    last = application_id.rsplit(".", 1)[-1]
    alias = re.sub(r"[^a-z0-9]+", "-", last.lower()).strip("-")
    if not alias:
        raise KeystoreError(f"Cannot derive alias from applicationId {application_id!r}")
    return alias


def require_keytool():
    if not shutil.which("keytool"):
        raise KeystoreError("keytool not found on PATH (install a JDK)")


def generate_keystore(path, alias, password, owner, key_size, validity_days):
    require_keytool()
    result = subprocess.run(
        [
            "keytool", "-genkeypair",
            "-keystore", str(path),
            "-storetype", "PKCS12",
            "-alias", alias,
            "-keyalg", "RSA",
            "-keysize", str(key_size),
            "-validity", str(validity_days),
            "-storepass", password,
            "-keypass", password,
            "-dname", owner,
        ],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise KeystoreError(f"keytool failed: {result.stderr.strip() or result.stdout.strip()}")


def read_fingerprints(path, password):
    result = subprocess.run(
        ["keytool", "-list", "-v", "-keystore", str(path), "-storepass", password],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise KeystoreError(f"keytool -list failed: {result.stderr.strip() or result.stdout.strip()}")
    sha1 = re.search(r"SHA1:\s*([0-9A-F:]+)", result.stdout)
    sha256 = re.search(r"SHA256:\s*([0-9A-F:]+)", result.stdout)
    if not sha1 or not sha256:
        raise KeystoreError("Could not read fingerprints from keytool output")
    return Fingerprints(sha1=sha1.group(1), sha256=sha256.group(1))


def render_properties(store_file, password, alias):
    return (
        f"RELEASE_STORE_FILE={store_file}\n"
        f"RELEASE_STORE_PASSWORD={password}\n"
        f"RELEASE_KEY_ALIAS={alias}\n"
    )


def parse_properties(text):
    props = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        props[key.strip()] = value.strip()
    return props
