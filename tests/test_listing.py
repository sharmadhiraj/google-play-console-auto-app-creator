import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app_publishing.play import metadata as play_metadata
from app_publishing.play.console import common, listing
from app_publishing.play.console import session
from tests.test_create_app import make_project
from tests.test_metadata import valid_metadata

CONFIG = {"store_contact": {"email": "a@b.co", "website": "https://b.co", "phone": ""}}


class ListingPlanTest(unittest.TestCase):
    def plan(self, config=CONFIG, **metadata_overrides):
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(Path(tmp))
            with mock.patch.object(play_metadata, "require_approved", return_value=valid_metadata(**metadata_overrides)):
                return listing.build_plan(project, config)

    def test_plan_combines_metadata_and_contact(self):
        plan = self.plan()
        self.assertEqual(plan.package, "com.example.car_specs_hub")
        self.assertEqual(plan.category, "Auto & Vehicles")
        self.assertEqual(plan.email, "a@b.co")
        self.assertEqual(plan.website, "https://b.co")
        self.assertEqual(plan.app_name, "Car Specs: Compare Cars")

    def test_email_is_required(self):
        with self.assertRaises(session.ConsoleError):
            self.plan(config={"store_contact": {"email": ""}})
        with self.assertRaises(session.ConsoleError):
            self.plan(config={})

    def test_games_are_not_supported_yet(self):
        with self.assertRaises(session.ConsoleError):
            self.plan(type="game", category="Trivia")


class HelpersTest(unittest.TestCase):
    def test_app_url(self):
        url = common.app_url({"developer_id": "7"}, "9", "main-store-listing")
        self.assertEqual(url, "https://play.google.com/console/u/0/developers/7/app/9/main-store-listing")

    def test_dialog_input_selector(self):
        modal = mock.Mock()
        listing.dialog_input(modal, "Email address")
        modal.locator.assert_called_once_with("[role=group][aria-label='Email address'] input")


if __name__ == "__main__":
    unittest.main()
