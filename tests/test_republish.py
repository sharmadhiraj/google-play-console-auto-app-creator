import json
import tempfile
import unittest
from pathlib import Path

from app_publishing.play import build, pipeline, preflight
from app_publishing.play.console import assets, send


class SortedScreenshotsTest(unittest.TestCase):
    def test_numeric_prefix_then_names(self):
        with tempfile.TemporaryDirectory() as folder:
            for name in ["10_c.png", "2_b.png", "01_a.png", "zeta.png"]:
                (Path(folder) / name).write_bytes(b"")
            names = [p.name for p in preflight.sorted_screenshots(Path(folder))]
        self.assertEqual(names, ["01_a.png", "2_b.png", "10_c.png", "zeta.png"])

    def test_missing_folder_is_empty(self):
        self.assertEqual(preflight.sorted_screenshots(Path("/no/such/folder")), [])


class PinnedVersionsTest(unittest.TestCase):
    def test_flutter_values_pass(self):
        text = "versionCode flutter.versionCode\nversionName = flutter.versionName\n"
        self.assertEqual(build.pinned_versions(text), [])

    def test_hardcoded_values_are_reported(self):
        self.assertEqual(len(build.pinned_versions('versionCode 2\nversionName "1.0.1"\n')), 2)


class ReleaseQueuedTest(unittest.TestCase):
    TEXT = "Release\n3 (1.2.0)  Start full rollout\n"

    def test_without_build_any_queued_row_counts(self):
        self.assertTrue(send.release_queued(self.TEXT))

    def test_row_must_match_the_build(self):
        self.assertTrue(send.release_queued(self.TEXT, "3"))
        self.assertFalse(send.release_queued(self.TEXT, "2"))


class NewerBuildPendingTest(unittest.TestCase):
    def pending(self, state, recorded_build):
        with tempfile.TemporaryDirectory() as folder:
            runs = Path(folder)
            (runs / "com.x").mkdir()
            (runs / "com.x" / "build.json").write_text(json.dumps({"build": recorded_build}))
            return pipeline.newer_build_pending(state, "com.x", runs)

    def test_newer_build_than_uploaded(self):
        self.assertTrue(self.pending({"release_uploaded": True, "release_build": "1"}, "2"))

    def test_same_build_or_already_sent(self):
        self.assertFalse(self.pending({"release_uploaded": True, "release_build": "2"}, "2"))
        self.assertFalse(self.pending({"release_uploaded": True, "release_sent": True, "release_build": "1"}, "2"))


class FirstMisplacedTest(unittest.TestCase):
    def test_in_order_and_out_of_order(self):
        self.assertIsNone(assets.first_misplaced(["a", "b"], ["a", "b"]))
        self.assertEqual(assets.first_misplaced(["b", "a"], ["a", "b"]), 0)
        self.assertEqual(assets.first_misplaced(["a"], ["a", "b"]), 1)
