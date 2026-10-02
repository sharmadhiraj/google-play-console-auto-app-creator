import json
import tempfile
import unittest
from pathlib import Path

from app_publishing.play import build as play_build
from app_publishing.play.console import release
from app_publishing.core.project import find_flutter_project


def make_project(root):
    root.mkdir(parents=True, exist_ok=True)
    (root / "pubspec.yaml").write_text("name: demo\n")
    (root / "android/app").mkdir(parents=True)
    (root / "android/app/build.gradle").write_text('android { defaultConfig { applicationId "np.com.x.demo" } }\n')
    return find_flutter_project(root)


def write_build(root, runs, signer="AA:BB", content=b"aab-bytes", record_sha=None):
    aab = root / play_build.AAB_RELATIVE_PATH
    aab.parent.mkdir(parents=True, exist_ok=True)
    aab.write_bytes(content)
    record = runs / "np.com.x.demo" / "build.json"
    record.parent.mkdir(parents=True)
    record.write_text(json.dumps({"sha256": record_sha or play_build.sha256_file(aab), "signer_sha1": signer}))


GOOD_STATE = {"app_created": True, "keystore_sha1": "AA:BB"}


class PreconditionsTest(unittest.TestCase):
    def problems(self, state, **build_kwargs):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "app"
            runs = Path(tmp) / "runs"
            project = make_project(root)
            if build_kwargs is not None and build_kwargs != {"skip": True}:
                write_build(root, runs, **build_kwargs)
            return release.check_release_preconditions(project, state, "np.com.x.demo", runs_dir=runs)

    def test_safe_when_everything_matches(self):
        self.assertEqual(self.problems(GOOD_STATE), [])

    def test_app_must_exist(self):
        self.assertTrue(any("not created" in p for p in self.problems({**GOOD_STATE, "app_created": False})))

    def test_key_must_be_generated_by_the_tool(self):
        self.assertTrue(any("no key was generated" in p for p in self.problems({"app_created": True})))

    def test_wrong_signer_is_refused(self):
        self.assertTrue(any("not signed with the key generated" in p for p in self.problems(GOOD_STATE, signer="CC:DD")))

    def test_modified_aab_is_refused(self):
        self.assertTrue(any("differs from the verified build" in p for p in self.problems(GOOD_STATE, record_sha="0" * 64)))

    def test_missing_build_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(Path(tmp) / "app")
            problems = release.check_release_preconditions(project, GOOD_STATE, "np.com.x.demo", runs_dir=Path(tmp) / "runs")
        self.assertTrue(any("no verified build" in p for p in problems))


class NotesTest(unittest.TestCase):
    def test_markup_wraps_notes_in_language_tags(self):
        self.assertEqual(release.release_notes_markup("  Initial release.  "), "<en-US>\nInitial release.\n</en-US>")


if __name__ == "__main__":
    unittest.main()
