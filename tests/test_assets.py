import tempfile
import unittest
from pathlib import Path

from app_publishing.play.console import assets
from app_publishing.play.console import session
from tests.test_preflight import make_project

DESCRIPTIONS = [
    "Add assets Your app icon must be a PNG or JPEG, up to 1 MB, 512 px by 512 px",
    "Add assets Your feature graphic must be a PNG or JPEG, up to 15 MB, and 1,024 px by 500 px",
    "Add assets Upload 2-8 phone screenshots. Screenshots must be PNG or JPEG",
    "Add assets Upload up to eight 7-inch tablet screenshots. Screenshots must be PNG",
    "Add assets Upload up to eight 10-inch tablet screenshots. Screenshots must be PNG",
    "Add assets Upload 4-8 screenshots. Screenshots must be PNG or JPEG",
]


class SlotIndexTest(unittest.TestCase):
    def test_finds_slot_by_description(self):
        self.assertEqual(assets.slot_index(DESCRIPTIONS, "app icon"), 0)
        self.assertEqual(assets.slot_index(DESCRIPTIONS, "feature graphic"), 1)
        self.assertEqual(assets.slot_index(DESCRIPTIONS, "phone screenshots"), 2)
        self.assertEqual(assets.slot_index(DESCRIPTIONS, "10-inch tablet"), 4)

    def test_missing_or_ambiguous_slot_raises(self):
        with self.assertRaises(session.ConsoleError):
            assets.slot_index(DESCRIPTIONS, "watch screenshots")
        with self.assertRaises(session.ConsoleError):
            assets.slot_index(DESCRIPTIONS, "screenshots")


class CollectSlotsTest(unittest.TestCase):
    def test_slots_follow_project_standard(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(Path(tmp), phone_count=3, tablet_count=2)
            slots = {s.key: s for s in assets.collect_slots(project)}
            self.assertEqual(list(slots), ["icon", "feature_graphic", "phone", "tablet_7", "tablet_10"])
            self.assertEqual([p.name for p in slots["phone"].files], ["00.png", "01.png", "02.png"])
            self.assertTrue(slots["icon"].required and slots["tablet_10"].required and slots["tablet_10"].reuse_of == "tablet_7")

    def test_tablet_slot_omitted_when_no_tablet_shots(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(Path(tmp))
            self.assertEqual([s.key for s in assets.collect_slots(project)], ["icon", "feature_graphic", "phone"])

    def test_fingerprint_changes_with_content_and_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp) / "a.png", Path(tmp) / "b.png"
            a.write_bytes(b"1"); b.write_bytes(b"2")
            first = assets.slot_fingerprint((a, b))
            self.assertEqual(first, assets.slot_fingerprint((a, b)))
            self.assertNotEqual(first, assets.slot_fingerprint((b, a)))
            a.write_bytes(b"changed")
            self.assertNotEqual(first, assets.slot_fingerprint((a, b)))


if __name__ == "__main__":
    unittest.main()
