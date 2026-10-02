import subprocess
import tempfile
import unittest
from pathlib import Path

from app_publishing.core.project import find_flutter_project, git_ignored, ignore_key_files

KEY_FILES = ["android/app/key.jks", "android/keystore.properties", "android/keystore-archive/x/key.jks"]


class IgnoreKeyFilesTest(unittest.TestCase):
    def test_keys_become_ignored_and_rule_is_added_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init", "-q", str(root)], check=True)
            (root / "pubspec.yaml").write_text("name: demo\n")
            (root / "android").mkdir()
            project = find_flutter_project(root)
            self.assertEqual(git_ignored(project, KEY_FILES), [])
            ignore_key_files(project, KEY_FILES)
            ignore_key_files(project, KEY_FILES)
            self.assertEqual(git_ignored(project, KEY_FILES), KEY_FILES)
            self.assertEqual((root / "android/.gitignore").read_text().count("Signing keys: never commit"), 1)


if __name__ == "__main__":
    unittest.main()
