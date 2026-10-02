import struct
import tempfile
import unittest
import zlib
from pathlib import Path

from app_publishing.play import preflight as play_preflight
from app_publishing.core import png
from app_publishing.core.project import find_flutter_project


def chunk(kind, data):
    body = kind + data
    return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))


def write_png(path, width, height, color_type=2, bit_depth=8):
    path.parent.mkdir(parents=True, exist_ok=True)
    header = struct.pack(">IIBBBBB", width, height, bit_depth, color_type, 0, 0, 0)
    path.write_bytes(png.PNG_SIGNATURE + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(b"")) + chunk(b"IEND", b""))


def make_project(root, phone_count=2, tablet_count=0):
    (root / "pubspec.yaml").write_text("name: demo\n")
    (root / "android").mkdir()
    write_png(root / play_preflight.ICON_PATH, 512, 512)
    write_png(root / play_preflight.FEATURE_GRAPHIC_PATH, 1024, 500)
    for i in range(phone_count):
        write_png(root / play_preflight.PHONE_DIR / f"{i:02d}.png", 1080, 1920)
    for i in range(tablet_count):
        write_png(root / play_preflight.TABLET_DIR / f"{i:02d}.png", 1600, 2560)
    return find_flutter_project(root)


class PreflightTest(unittest.TestCase):
    def run_in_temp(self, mutate=None, **kwargs):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            project = make_project(root, **kwargs)
            if mutate:
                mutate(root)
            return play_preflight.run_preflight(project)

    def test_valid_project_passes_without_tablet(self):
        report = self.run_in_temp()
        self.assertTrue(report.passed, report.errors)

    def test_valid_project_with_tablet(self):
        self.assertTrue(self.run_in_temp(tablet_count=3).passed)

    def test_missing_icon(self):
        report = self.run_in_temp(lambda r: (r / play_preflight.ICON_PATH).unlink())
        self.assertIn("android/play_store_icon.png: missing", report.errors)

    def test_wrong_feature_graphic_size(self):
        report = self.run_in_temp(lambda r: write_png(r / play_preflight.FEATURE_GRAPHIC_PATH, 1000, 500))
        self.assertTrue(any("1000x500, expected 1024x500" in e for e in report.errors))

    def test_too_few_phone_screenshots(self):
        report = self.run_in_temp(phone_count=1)
        self.assertTrue(any("1 files, need 2 to 8" in e for e in report.errors))

    def test_too_many_phone_screenshots(self):
        report = self.run_in_temp(phone_count=9)
        self.assertTrue(any("9 files, need 2 to 8" in e for e in report.errors))

    def test_no_phone_screenshots(self):
        report = self.run_in_temp(phone_count=0)
        self.assertTrue(any("no PNG files found" in e for e in report.errors))

    def test_wrong_tablet_size_is_error_when_present(self):
        def mutate(root):
            write_png(root / play_preflight.TABLET_DIR / "00.png", 1200, 1920)
        report = self.run_in_temp(mutate, tablet_count=2)
        self.assertTrue(any("1200x1920" in e for e in report.errors))

    def test_not_a_png(self):
        report = self.run_in_temp(lambda r: (r / play_preflight.ICON_PATH).write_bytes(b"jpeg data"))
        self.assertTrue(any("not a PNG file" in e for e in report.errors))

    def test_16_bit_and_alpha_are_accepted(self):
        def mutate(root):
            write_png(root / play_preflight.FEATURE_GRAPHIC_PATH, 1024, 500, color_type=6, bit_depth=16)
        report = self.run_in_temp(mutate)
        self.assertTrue(report.passed)
        self.assertEqual(report.warnings, [])

    def test_reports_all_errors_not_just_first(self):
        def mutate(root):
            (root / play_preflight.ICON_PATH).unlink()
            (root / play_preflight.FEATURE_GRAPHIC_PATH).unlink()
        report = self.run_in_temp(mutate)
        self.assertEqual(len(report.errors), 2)


class AssetLocationTest(unittest.TestCase):
    def make_custom_project(self, root):
        (root / "pubspec.yaml").write_text("name: demo\n")
        (root / "android").mkdir()
        write_png(root / "art/icon.png", 512, 512)
        write_png(root / "art/banner.png", 1024, 500)
        write_png(root / "art/shots/a.png", 1080, 1920)
        write_png(root / "art/shots/b.png", 1080, 1920)
        write_png(root / "build/ignored.png", 512, 512)
        return find_flutter_project(root)

    def test_defaults_when_nothing_configured(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = self.make_custom_project(Path(tmp))
            self.assertEqual(play_preflight.resolve_assets(project).icon, play_preflight.ICON_PATH)

    def test_saved_locations_are_used_and_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = self.make_custom_project(Path(tmp))
            play_preflight.save_assets(project, icon="art/icon.png", feature_graphic="art/banner.png", phone_screenshots="art/shots", tablet_screenshots=None)
            report = play_preflight.run_preflight(project)
            self.assertTrue(report.passed, report.errors)

    def test_save_merges_with_existing_settings(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = self.make_custom_project(Path(tmp))
            play_preflight.save_assets(project, icon="art/icon.png")
            play_preflight.save_assets(project, phone_screenshots="art/shots")
            locations = play_preflight.resolve_assets(project)
            self.assertEqual((locations.icon, locations.phone_dir), ("art/icon.png", "art/shots"))

    def test_find_candidates_matches_sizes_and_skips_build_folders(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = self.make_custom_project(Path(tmp))
            found = play_preflight.find_candidates(project)
            self.assertEqual(found["icon"], ["art/icon.png"])
            self.assertEqual(found["phone_screenshots"], ["art/shots/a.png", "art/shots/b.png"])
            self.assertEqual(found["tablet_screenshots"], [])


if __name__ == "__main__":
    unittest.main()
