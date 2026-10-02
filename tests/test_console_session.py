import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app_publishing.play.console import chrome
from app_publishing.play.console import session

DASHBOARD = "https://play.google.com/console/u/0/developers/4976123456789012345/app-list"


class ParseDeveloperIdTest(unittest.TestCase):
    def test_extracts_id(self):
        self.assertEqual(session.parse_developer_id(DASHBOARD), "4976123456789012345")

    def test_other_account_index(self):
        self.assertEqual(session.parse_developer_id("https://play.google.com/console/u/2/developers/123/app/9/main"), "123")

    def test_not_logged_in_urls(self):
        for url in ("https://accounts.google.com/signin", "https://play.google.com/console/about/", "", None):
            self.assertIsNone(session.parse_developer_id(url))

    def test_find_login_picks_first_matching_tab(self):
        result = session.find_login(["about:blank", DASHBOARD])
        self.assertEqual(result.developer_id, "4976123456789012345")
        self.assertIsNone(session.find_login(["about:blank"]))


class WaitForLoginTest(unittest.TestCase):
    def test_returns_when_login_appears(self):
        urls = iter([["https://accounts.google.com/x"], ["https://accounts.google.com/y"], [DASHBOARD]])
        waited = []
        result = session.wait_for_login(
            lambda: next(urls), 60, on_wait=waited.append, clock=mock.Mock(return_value=0), sleep=lambda s: None
        )
        self.assertEqual(result.developer_id, "4976123456789012345")
        self.assertEqual(len(waited), 1)

    def test_times_out(self):
        ticks = iter(range(0, 1000, 10))
        with self.assertRaises(session.ConsoleError):
            session.wait_for_login(lambda: ["about:blank"], 30, clock=lambda: next(ticks), sleep=lambda s: None)


class ExistingLoginTest(unittest.TestCase):
    def test_finds_login_once_the_redirect_lands(self):
        from app_publishing.play.console import login
        seen = iter([["https://play.google.com/console"], ["https://play.google.com/console"], [DASHBOARD]])
        page = mock.Mock()
        found = login.wait_for_existing_login(lambda: next(seen), page)
        self.assertEqual(found.developer_id, "4976123456789012345")
        self.assertEqual(page.wait_for_timeout.call_count, 2)

    def test_gives_up_immediately_on_the_sign_in_page(self):
        from app_publishing.play.console import login
        page = mock.Mock()
        self.assertIsNone(login.wait_for_existing_login(lambda: ["https://accounts.google.com/signin"], page))
        page.wait_for_timeout.assert_not_called()

    def test_gives_up_after_the_settle_time(self):
        from app_publishing.play.console import login
        page = mock.Mock()
        self.assertIsNone(login.wait_for_existing_login(lambda: ["about:blank"], page, settle_seconds=1, poll_ms=500))
        self.assertEqual(page.wait_for_timeout.call_count, 2)


class StateTest(unittest.TestCase):
    def test_save_and_load(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"APP_PUBLISHING_HOME": tmp}):
            self.assertIsNone(session.load_state())
            path = session.save_state(session.LoginResult("42", DASHBOARD))
            self.assertEqual(path, Path(tmp) / "console.json")
            self.assertEqual(session.load_state(), {"developer_id": "42"})


class CloseChromeSafetyTest(unittest.TestCase):
    def ps(self, profile):
        chrome_bin = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
        return "\n".join([
            f"101 {chrome_bin} --remote-debugging-port=9222 --user-data-dir={profile}/chrome-profile --no-first-run",
            f"102 {chrome_bin} --type=renderer --remote-debugging-port=9222 --user-data-dir={profile}/chrome-profile",
            f"201 {chrome_bin}",
            f"202 {chrome_bin} --profile-directory=Default",
            f"301 {chrome_bin} --remote-debugging-port=9222 --user-data-dir=/Users/x/other-profile",
            f"401 {chrome_bin} --user-data-dir={profile}/chrome-profile",
        ])

    def test_only_our_main_process_matches(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"APP_PUBLISHING_HOME": tmp}):
            self.assertEqual(chrome.automation_chrome_pids(9222, ps_output=self.ps(tmp)), [101])

    def test_users_everyday_chrome_never_matches(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"APP_PUBLISHING_HOME": tmp}):
            everyday = "201 /Applications/Google Chrome.app/Contents/MacOS/Google Chrome\n202 /Applications/Google Chrome.app/Contents/MacOS/Google Chrome --profile-directory=Profile 1"
            self.assertEqual(chrome.automation_chrome_pids(9222, ps_output=everyday), [])

    def test_close_sends_sigterm_only_to_matching_pids(self):
        with mock.patch.object(chrome, "automation_chrome_pids", return_value=[101]), \
                mock.patch.object(chrome, "debug_port_open", return_value=False), mock.patch("os.kill") as kill:
            self.assertTrue(chrome.close_automation_chrome())
        kill.assert_called_once_with(101, chrome.signal.SIGTERM)

    def test_close_does_nothing_when_no_automation_chrome(self):
        with mock.patch.object(chrome, "automation_chrome_pids", return_value=[]), mock.patch("os.kill") as kill:
            self.assertFalse(chrome.close_automation_chrome())
        kill.assert_not_called()


class ChromeTest(unittest.TestCase):
    def test_command_uses_dedicated_profile_and_port(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"APP_PUBLISHING_HOME": tmp}):
            command = chrome.chrome_command(port=9333)
            self.assertIn("--remote-debugging-port=9333", command)
            self.assertIn(f"--user-data-dir={Path(tmp) / 'chrome-profile'}", command)
            self.assertEqual(command[-1], chrome.CONSOLE_URL)

    def test_closed_port_is_reported_closed(self):
        self.assertFalse(chrome.debug_port_open(port=1))

    def test_ensure_chrome_reuses_running_instance(self):
        with mock.patch.object(chrome, "debug_port_open", return_value=True), \
                mock.patch.object(chrome, "ensure_a_tab") as tab, mock.patch("subprocess.Popen") as popen:
            self.assertFalse(chrome.ensure_chrome())
            popen.assert_not_called()
            tab.assert_called_once()

    def test_a_tab_is_opened_when_chrome_has_none(self):
        with mock.patch.object(chrome, "page_targets", return_value=[]), mock.patch("urllib.request.urlopen") as opened:
            chrome.ensure_a_tab()
        request = opened.call_args[0][0]
        self.assertEqual(request.get_method(), "PUT")
        self.assertTrue(request.full_url.endswith("/json/new?about:blank"))

    def test_no_tab_is_opened_when_one_exists(self):
        with mock.patch.object(chrome, "page_targets", return_value=[{"type": "page"}]), mock.patch("urllib.request.urlopen") as opened:
            chrome.ensure_a_tab()
        opened.assert_not_called()


if __name__ == "__main__":
    unittest.main()
