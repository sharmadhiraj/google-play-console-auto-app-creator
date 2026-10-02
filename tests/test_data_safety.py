import csv
import tempfile
import unittest
from pathlib import Path

from app_publishing.play.console import data_safety as ds

HEADER = ["Question ID (machine readable)", "Response ID (machine readable)", "Response value", "Answer requirement", "Human-friendly question label"]
ROWS = [
    ["Q_COLLECTS", "", "", "REQUIRED", "collects?"],
    ["Q_TYPES", "PSL_DEVICE_ID", "", "MULTIPLE_CHOICE", "ids"],
    ["Q_TYPES", "PSL_OTHER", "", "MULTIPLE_CHOICE", "other"],
]


def write(path, rows):
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(HEADER)
        w.writerows(rows)


class RenderTest(unittest.TestCase):
    def test_fills_only_profile_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            template, out = Path(tmp) / "t.csv", Path(tmp) / "o.csv"
            write(template, ROWS)
            profile = [("Q_COLLECTS", "", "true"), ("Q_TYPES", "PSL_DEVICE_ID", "true")]
            self.assertEqual(ds.render_csv(template, profile, out), 2)
            self.assertEqual(ds.filled_rows(out), [("Q_COLLECTS", "", "true"), ("Q_TYPES", "PSL_DEVICE_ID", "true")])
            ok, _, _ = ds.matches_profile(out, profile)
            self.assertTrue(ok)

    def test_unknown_row_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            template = Path(tmp) / "t.csv"
            write(template, ROWS)
            with self.assertRaises(ds.DataSafetyError):
                ds.render_csv(template, [("Q_NOPE", "", "true")], Path(tmp) / "o.csv")

    def test_mismatch_is_detected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "x.csv"
            write(path, [["Q_COLLECTS", "", "false", "REQUIRED", ""]])
            ok, _, actual = ds.matches_profile(path, [("Q_COLLECTS", "", "true")])
            self.assertFalse(ok)
            self.assertEqual(actual, [("Q_COLLECTS", "", "false")])


class ProfilesTest(unittest.TestCase):
    def test_ads_profile_matches_live_apps(self):
        rows = ds.load_profile("ads_device_id")
        self.assertIn(("PSL_DATA_COLLECTION_COLLECTS_PERSONAL_DATA", "", "true"), rows)
        self.assertIn(("PSL_DATA_USAGE_RESPONSES:PSL_DEVICE_ID:DATA_USAGE_COLLECTION_PURPOSE", "PSL_ADVERTISING", "true"), rows)
        self.assertNotIn("PSL_APPROX_LOCATION", " ".join(q for q, _, _ in rows))

    def test_no_data_profile(self):
        self.assertEqual(ds.load_profile("no_data"), [("PSL_DATA_COLLECTION_COLLECTS_PERSONAL_DATA", "", "false")])

    def test_unknown_profile(self):
        with self.assertRaises(ds.DataSafetyError):
            ds.load_profile("nope")


if __name__ == "__main__":
    unittest.main()
