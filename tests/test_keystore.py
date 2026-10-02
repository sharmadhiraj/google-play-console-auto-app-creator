import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from app_publishing.core import keystore
from app_publishing.play import signing as play_keystore
from app_publishing.core.project import find_flutter_project
from tests.test_gradle import CANONICAL_GROOVY, DEBUG_TEMPLATE_GROOVY

CONFIG = play_keystore.DEFAULT_CONFIG


def make_project(root, gradle_text):
    (root / "pubspec.yaml").write_text("name: demo\n")
    (root / "android" / "app").mkdir(parents=True)
    (root / "android" / "app" / "build.gradle").write_text(gradle_text)
    return find_flutter_project(root)


class AliasTest(unittest.TestCase):
    def test_alias_from_application_id(self):
        self.assertEqual(keystore.alias_from_application_id("com.example.car_specs_hub"), "car-specs-hub")
        self.assertEqual(keystore.alias_from_application_id("com.example.MyApp"), "myapp")

    def test_password_length_and_charset(self):
        password = keystore.generate_password(24)
        self.assertEqual(len(password), 24)
        self.assertTrue(password.isalnum())


class SetupKeystoreTest(unittest.TestCase):
    def test_fresh_project_without_signing(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(Path(tmp), DEBUG_TEMPLATE_GROOVY)
            result = play_keystore.setup_keystore(project, CONFIG)
            self.assertIsNone(result.archive_dir)
            self.assertTrue(project.keystore_file.exists())
            props = keystore.parse_properties(project.properties_file.read_text())
            self.assertEqual(props["RELEASE_KEY_ALIAS"], "app")
            self.assertEqual(props["RELEASE_STORE_FILE"], "key.jks")
            self.assertEqual(len(props["RELEASE_STORE_PASSWORD"]), CONFIG["password_length"])
            self.assertIn("signingConfigs.release", project.gradle_file.read_text())

    def test_existing_key_is_archived_and_replaced(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(Path(tmp), CANONICAL_GROOVY)
            project.keystore_file.write_bytes(b"old-key")
            project.properties_file.write_text(
                "RELEASE_STORE_FILE=key.jks\nRELEASE_STORE_PASSWORD=old\nRELEASE_KEY_ALIAS=old\n"
            )
            result = play_keystore.setup_keystore(project, CONFIG, now=datetime(2026, 1, 2, 3, 4, 5))
            self.assertEqual(result.archive_dir.name, "20260102-030405")
            self.assertEqual((result.archive_dir / "key.jks").read_bytes(), b"old-key")
            self.assertIn("old", (result.archive_dir / "keystore.properties").read_text())
            self.assertIn("signingConfigs {", (result.archive_dir / "build.gradle").read_text())
            self.assertNotEqual(project.keystore_file.read_bytes(), b"old-key")
            props = keystore.parse_properties(project.properties_file.read_text())
            self.assertEqual(props["RELEASE_KEY_ALIAS"], "app")

    def test_fingerprints_present(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(Path(tmp), DEBUG_TEMPLATE_GROOVY)
            result = play_keystore.setup_keystore(project, CONFIG)
            self.assertEqual(result.fingerprints.sha1.count(":"), 19)
            self.assertEqual(result.fingerprints.sha256.count(":"), 31)


if __name__ == "__main__":
    unittest.main()
