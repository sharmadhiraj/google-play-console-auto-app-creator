import unittest

from app_publishing.play.console import create_app, send


class FakeButton:
    def __init__(self, enabled_after):
        self.calls = 0
        self.enabled_after = enabled_after

    def is_enabled(self):
        self.calls += 1
        return self.calls > self.enabled_after


class WaitUntilEnabledTest(unittest.TestCase):
    def test_returns_true_once_enabled(self):
        sleeps = []
        self.assertTrue(send.wait_until_enabled(FakeButton(3), sleeps.append))
        self.assertEqual(len(sleeps), 3)

    def test_gives_up_when_never_enabled(self):
        self.assertFalse(send.wait_until_enabled(FakeButton(10**6), lambda ms: None, attempts=5))


class PickAppLinkTest(unittest.TestCase):
    def test_picks_app_id_and_ignores_other_links(self):
        hrefs = [
            "https://play.google.com/console/u/0/developers/123/app-list",
            "https://play.google.com/console/u/0/developers/123/app/4973640391547222718/app-dashboard",
        ]
        self.assertEqual(create_app.pick_app_link(hrefs), ("4973640391547222718", hrefs[1]))

    def test_none_when_no_app_link(self):
        self.assertIsNone(create_app.pick_app_link(["https://x/developers/1/app-list"]))
