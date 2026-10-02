import tempfile
import unittest
from unittest import mock
from pathlib import Path

from app_publishing.play.console import forms
from app_publishing.play.console import session
from tests.test_facts import make_project

CONFIG = {"privacy_policy_url_template": "https://example.com/p.php?app={app_name}", "admob_publisher_id": "x"}


def defaults(**overrides):
    base = forms.load_defaults()
    base.update(overrides)
    return base


class PlanTest(unittest.TestCase):
    def plan(self, defaults_value=None, config=CONFIG):
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(Path(tmp))
            return forms.build_plan(project, config, defaults_value or defaults())

    def test_ad_supported_app_defaults(self):
        plan = self.plan()
        self.assertTrue(plan.contains_ads)
        self.assertTrue(plan.uses_advertising_id)
        self.assertEqual(plan.advertising_id_purposes, ("Advertising or marketing",))
        self.assertFalse(plan.app_access_restricted)
        self.assertFalse(plan.government_app)
        self.assertEqual((plan.financial_features, plan.health_features), ("none", "none"))

    def test_privacy_url_uses_encoded_short_app_name(self):
        self.assertEqual(self.plan().privacy_policy_url, "https://example.com/p.php?app=Demo%20App")

    def test_default_target_audience_is_teens_and_adults(self):
        self.assertEqual(self.plan().target_age_groups, ("13-15", "16-17", "18 and over"))

    def test_answer_key_depends_only_on_its_own_answers(self):
        base = self.plan()
        other = self.plan(defaults(government_app=True))
        self.assertNotEqual(forms.answer_key(base, "government"), forms.answer_key(other, "government"))
        self.assertEqual(forms.answer_key(base, "ads"), forms.answer_key(other, "ads"))
        self.assertEqual(set(forms.ANSWER_FIELDS), set(forms.DECLARATIONS))

    def test_template_is_required(self):
        with self.assertRaises(session.ConsoleError):
            self.plan(config={})


class EnsureCheckedTest(unittest.TestCase):
    def page(self, checked):
        page = mock.Mock()
        page.evaluate.return_value = checked
        return page

    def test_does_not_click_an_already_ticked_box(self):
        page = self.page(True)
        forms.ensure_checked(page, "13-15")
        page.get_by_text.return_value.first.click.assert_not_called()

    def test_clicks_an_unticked_box(self):
        page = self.page(False)
        forms.ensure_checked(page, "13-15")
        page.get_by_text.return_value.first.click.assert_called_once()

    def test_clicks_when_state_is_unknown(self):
        page = self.page(None)
        forms.ensure_checked(page, "13-15")
        page.get_by_text.return_value.first.click.assert_called_once()


class ApprovalTest(unittest.TestCase):
    def test_hash_changes_with_answers(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(Path(tmp))
            a = forms.build_plan(project, CONFIG, defaults())
            b = forms.build_plan(project, CONFIG, defaults(government_app=True))
            self.assertNotEqual(forms.plan_hash(a), forms.plan_hash(b))
            self.assertEqual(forms.plan_hash(a), forms.plan_hash(forms.build_plan(project, CONFIG, defaults())))

    def test_is_approved_matches_hash_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            plan = forms.build_plan(make_project(Path(tmp)), CONFIG, defaults())
            self.assertFalse(forms.is_approved(plan, {}))
            self.assertFalse(forms.is_approved(plan, {"forms_approved": "stale"}))
            self.assertTrue(forms.is_approved(plan, {"forms_approved": forms.plan_hash(plan)}))

    def test_describe_lists_every_answer(self):
        with tempfile.TemporaryDirectory() as tmp:
            text = forms.describe(forms.build_plan(make_project(Path(tmp)), CONFIG, defaults()))
        for needle in ("Privacy policy URL", "Contains ads", "Uses advertising ID", "Government", "Financial", "Health"):
            self.assertIn(needle, text)


if __name__ == "__main__":
    unittest.main()
