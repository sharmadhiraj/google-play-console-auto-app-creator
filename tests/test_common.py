import unittest
from unittest import mock

from app_publishing.play.console import common, session


class AppUrlTest(unittest.TestCase):
    def test_builds_console_urls(self):
        self.assertEqual(
            common.app_url({"developer_id": "7"}, "9", "tracks/production"),
            "https://play.google.com/console/u/0/developers/7/app/9/tracks/production",
        )


class ConsoleSessionGuardsTest(unittest.TestCase):
    def test_requires_a_created_app_by_default(self):
        with mock.patch.object(common, "load_state", return_value={}):
            with self.assertRaises(session.ConsoleError) as error:
                with common.console_session("np.com.x.a", "step"):
                    pass
        self.assertIn("create-app", str(error.exception))

    def test_requires_a_saved_login(self):
        with mock.patch.object(common, "load_state", return_value={"app_created": True, "app_id": "1"}), \
                mock.patch.object(session, "load_state", return_value=None):
            with self.assertRaises(session.ConsoleError) as error:
                with common.console_session("np.com.x.a", "step"):
                    pass
        self.assertIn("login", str(error.exception))

    def test_create_app_step_does_not_need_an_existing_app(self):
        with mock.patch.object(common, "load_state", return_value={}), \
                mock.patch.object(session, "load_state", return_value=None):
            with self.assertRaises(session.ConsoleError) as error:
                with common.console_session("np.com.x.a", "create-app", require_app=False):
                    pass
        self.assertIn("login", str(error.exception))


if __name__ == "__main__":
    unittest.main()
