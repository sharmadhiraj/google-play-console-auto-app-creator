import json
import tempfile
import unittest
from pathlib import Path

from app_publishing.play import metadata as pm

FULL = (
    "Car Specs puts detailed vehicle specifications in one place. Browse cars by brand, search for a model, "
    "and open a version to see its engine, dimensions and performance figures.\n\n"
    "What you can do:\n"
    "- Browse cars by brand and model\n"
    "- Search for a specific car quickly\n"
    "- Compare two cars side by side\n"
    "- Save favourites and revisit recently viewed cars\n"
    "- Explore electric and hybrid models\n\n"
    "Whether you are shopping for a new car or just curious, Car Specs keeps the numbers clear and easy to read. "
    "Specifications are provided for information only and may vary by market."
)

FACTS = {"app": {"name": "Car Specs"}, "signals": ["ads"], "screens": ["Home"], "screenshot_captions": [], "readme_excerpt": None}


def valid_metadata(**overrides):
    metadata = {
        "type": "app",
        "category": "Auto & Vehicles",
        "title": "Car Specs: Compare Cars",
        "short_description": "Browse, search and compare detailed car specifications by brand and model.",
        "full_description": FULL,
    }
    metadata.update(overrides)
    return metadata


class CheckMetadataTest(unittest.TestCase):
    def errors(self, **overrides):
        return pm.check_metadata(valid_metadata(**overrides), FACTS).errors

    def test_valid_passes(self):
        report = pm.check_metadata(valid_metadata(), FACTS)
        self.assertTrue(report.passed, report.errors)

    def test_title_too_long(self):
        self.assertTrue(any("title: 31" in e for e in self.errors(title="A" * 3 + " " + "b" * 27)))

    def test_short_too_long(self):
        self.assertTrue(any("short_description" in e and "max 80" in e for e in self.errors(short_description="word " * 20)))

    def test_full_too_short(self):
        self.assertTrue(any("full_description" in e and "min" in e for e in self.errors(full_description="Too short.")))

    def test_promotional_words_in_title_and_short(self):
        self.assertTrue(any("title" in e and "promotional" in e for e in self.errors(title="Car Specs: Best App")))
        self.assertTrue(any("short_description" in e and "free" in e for e in self.errors(short_description="A free app to browse and compare detailed car specifications.")))

    def test_promotional_words_allowed_in_full_description(self):
        full = FULL + "\nThe app is free to use."
        self.assertFalse(any("full_description" in e and "promotional" in e for e in self.errors(full_description=full)))

    def test_store_names_and_emoji(self):
        self.assertTrue(any("store or platform" in e for e in self.errors(full_description=FULL + " Get it on Google Play.")))
        self.assertTrue(any("emoji" in e for e in self.errors(title="Car Specs \U0001F697")))

    def test_all_caps_title(self):
        self.assertTrue(any("ALL CAPS" in e for e in self.errors(title="CAR Specs Explorer")))

    def test_all_caps_allowed_when_part_of_app_name(self):
        facts = {**FACTS, "app": {"name": "NEC License Exam"}}
        errors = pm.check_metadata(valid_metadata(title="NEC License Exam: Prep Guide"), facts).errors
        self.assertFalse(any("ALL CAPS" in e for e in errors))
        errors = pm.check_metadata(valid_metadata(title="NEC License FREE Guide"), facts).errors
        self.assertTrue(any("ALL CAPS" in e for e in errors))

    def test_html_and_markdown_rejected(self):
        self.assertTrue(any("HTML" in e for e in self.errors(full_description=FULL + "\n<b>bold</b>")))
        self.assertTrue(any("Markdown" in e for e in self.errors(full_description="## Heading\n" + FULL)))

    def test_bad_category_and_type(self):
        self.assertTrue(any("category" in e for e in self.errors(category="Cars")))
        self.assertTrue(any("type" in e for e in self.errors(type="widget")))
        self.assertEqual(self.errors(type="game", category="Trivia"), [])

    def test_missing_field(self):
        metadata = valid_metadata()
        del metadata["title"]
        self.assertIn("title: missing or empty", pm.check_metadata(metadata, FACTS).errors)

    def test_keyword_stuffing_is_warning_only(self):
        report = pm.check_metadata(valid_metadata(full_description=FULL + "\n" + "specs " * 10), FACTS)
        self.assertTrue(report.passed)
        self.assertTrue(any("keyword stuffing" in w for w in report.warnings))

    def test_title_without_app_name_warns(self):
        report = pm.check_metadata(valid_metadata(title="Compare Vehicles"), FACTS)
        self.assertTrue(any("app name" in w for w in report.warnings))


class ApprovalTest(unittest.TestCase):
    def approve(self, metadata, facts=FACTS):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "metadata.json"
            path.write_text(json.dumps(metadata))
            report, approved = pm.approve(path, facts)
            return report, approved

    def test_valid_metadata_is_approved_and_stamped(self):
        report, approved = self.approve(valid_metadata())
        self.assertTrue(report.passed)
        self.assertEqual(pm.approval_state(approved, FACTS), "approved")

    def test_invalid_metadata_is_not_approved(self):
        report, approved = self.approve(valid_metadata(title="Best Car Specs"))
        self.assertFalse(report.passed)
        self.assertIsNone(approved)

    def test_states(self):
        _, approved = self.approve(valid_metadata())
        self.assertEqual(pm.approval_state(valid_metadata(), FACTS), "draft")
        self.assertEqual(pm.approval_state({**approved, "title": "Car Specs Plus"}, FACTS), "edited")
        changed = {**FACTS, "screens": ["Home", "Search"]}
        self.assertEqual(pm.approval_state(approved, changed), "stale")

    def test_asset_only_facts_changes_do_not_make_it_stale(self):
        _, approved = self.approve(valid_metadata())
        changed = {**FACTS, "assets": {"icon": True}, "warnings": ["x"]}
        self.assertEqual(pm.approval_state(approved, changed), "approved")


if __name__ == "__main__":
    unittest.main()
