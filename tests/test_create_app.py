import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app_publishing.play import metadata as play_metadata
from app_publishing.play.console import create_app
from app_publishing.play.console import session
from app_publishing.play.console import state
from app_publishing.core.project import find_flutter_project
from tests.test_gradle import CANONICAL_GROOVY
from tests.test_metadata import valid_metadata


def make_project(root, package="com.example.car_specs_hub"):
    (root / "pubspec.yaml").write_text("name: demo\n")
    (root / "android/app").mkdir(parents=True)
    (root / "android/app/build.gradle").write_text(CANONICAL_GROOVY.replace("com.example.app", package))
    return find_flutter_project(root)


class PackageTest(unittest.TestCase):
    def test_valid_and_invalid_names(self):
        for good in ("com.example.car_specs_hub", "com.example.app1", "a.b"):
            self.assertTrue(create_app.valid_package(good), good)
        for bad in ("noDots", "com.Bad-Name.app", "com..app", "1com.app", "com.app.", "com.1app", ""):
            self.assertFalse(create_app.valid_package(bad), bad)


class AvailabilityTest(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(create_app.parse_availability("x\ncheck_circle\nPackage name available\ny"), "available")
        self.assertEqual(create_app.parse_availability("This package name is already in use. Use a different package name."), "taken")
        self.assertEqual(create_app.parse_availability("nothing relevant"), "unknown")


class ProtectionTest(unittest.TestCase):
    def test_states(self):
        on = "Free Paid You'll get automatic protection An installer check will be added Turn off"
        off = "Free Paid You've turned off automatic protection Automatic protection helps Turn on"
        self.assertEqual(create_app.parse_protection_state(on), "on")
        self.assertEqual(create_app.parse_protection_state(off), "off")
        self.assertEqual(create_app.parse_protection_state("Free Paid"), "missing")

    def test_missing_option_raises(self):
        page = mock.Mock()
        page.evaluate.return_value = "Free Paid"
        with self.assertRaises(session.ConsoleError):
            create_app.ensure_automatic_protection(page, lambda m: None)

    def test_already_on_does_not_click(self):
        page = mock.Mock()
        page.evaluate.return_value = "You'll get automatic protection"
        create_app.ensure_automatic_protection(page, lambda m: None)
        page.get_by_text.assert_not_called()

    def test_off_is_turned_on(self):
        page = mock.Mock()
        page.evaluate.side_effect = ["You've turned off automatic protection", "You'll get automatic protection"]
        create_app.ensure_automatic_protection(page, lambda m: None)
        page.get_by_text.assert_called_once_with("Turn on", exact=True)


class DescribeTest(unittest.TestCase):
    plan = create_app.CreateAppPlan(app_name="Car Specs", package="np.com.x.car", app_type="app")

    def test_describe_states_permanent_choices(self):
        text = create_app.describe(self.plan)
        self.assertIn("permanent", text)
        self.assertIn("np.com.x.car", text)
        self.assertIn("automatic protection on", text)
        self.assertIn("can never become paid", text)


class BuildPlanTest(unittest.TestCase):
    def test_plan_from_approved_metadata_and_gradle(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(Path(tmp))
            with mock.patch.object(play_metadata, "require_approved", return_value=valid_metadata()):
                plan = create_app.build_plan(project)
            self.assertEqual(plan.app_name, "Car Specs: Compare Cars")
            self.assertEqual(plan.package, "com.example.car_specs_hub")
            self.assertEqual(plan.app_type, "app")

    def test_unapproved_metadata_blocks(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(Path(tmp))
            with mock.patch.object(play_metadata, "require_approved", side_effect=ValueError("not approved (state: draft)")):
                with self.assertRaises(session.ConsoleError):
                    create_app.build_plan(project)

    def test_invalid_application_id_blocks(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(Path(tmp), package="nodots")
            with mock.patch.object(play_metadata, "require_approved", return_value=valid_metadata()):
                with self.assertRaises(session.ConsoleError):
                    create_app.build_plan(project)


class StateTest(unittest.TestCase):
    def test_update_merges(self):
        with tempfile.TemporaryDirectory() as tmp:
            runs = Path(tmp)
            self.assertEqual(state.load_state("a.b", runs), {})
            state.update_state("a.b", {"app_created": True}, runs)
            state.update_state("a.b", {"app_id": "9"}, runs)
            self.assertEqual(state.load_state("a.b", runs), {"app_created": True, "app_id": "9"})


if __name__ == "__main__":
    unittest.main()
