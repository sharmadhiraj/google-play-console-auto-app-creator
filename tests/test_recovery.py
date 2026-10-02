import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app_publishing.play import doctor, pipeline
from app_publishing.play.console import chrome, session
from app_publishing.play.pipeline import DONE, PENDING, Phase, Run, Step


class PlaywrightLikeTimeout(Exception):
    pass


PlaywrightLikeTimeout.__name__ = "TimeoutError"


def step(key, run):
    return Step(key, key, lambda project, state, package: Phase(key, key, PENDING, "d", "a"), run)


def make_run():
    return Run(project=mock.Mock(), config={}, package="np.com.x.demo", log=lambda message: None)


class IsTransientTest(unittest.TestCase):
    def test_browser_and_network_hiccups_are_transient(self):
        self.assertTrue(pipeline.is_transient(PlaywrightLikeTimeout("Timeout 30000ms exceeded")))
        self.assertTrue(pipeline.is_transient(chrome.ChromeError("debug port did not open")))
        self.assertTrue(pipeline.is_transient(Exception("Protocol error (Browser.setDownloadBehavior)")))
        self.assertTrue(pipeline.is_transient(Exception("Target page, context or browser has been closed")))

    def test_our_own_guards_are_never_transient(self):
        self.assertFalse(pipeline.is_transient(session.ConsoleError("Timeout: package taken")))
        self.assertFalse(pipeline.is_transient(ValueError("bad answer")))


class RunWithRecoveryTest(unittest.TestCase):
    def test_a_transient_failure_is_retried_once_after_resetting_chrome(self):
        calls, resets = [], []

        def flaky(run):
            calls.append(1)
            if len(calls) == 1:
                raise PlaywrightLikeTimeout("Timeout 30000ms exceeded")

        pipeline.run_with_recovery(step("listing", flaky), make_run(), reset_browser=lambda: resets.append(1))
        self.assertEqual((len(calls), len(resets)), (2, 1))

    def test_a_second_transient_failure_is_reported_with_evidence(self):
        def always(run):
            raise PlaywrightLikeTimeout("Timeout 30000ms exceeded")

        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(pipeline.paths, "RUNS_DIR", Path(tmp)):
            shots = Path(tmp) / "np.com.x.demo" / "console" / "listing"
            shots.mkdir(parents=True)
            (shots / "03_error.png").write_bytes(b"x")
            with self.assertRaises(pipeline.PipelineError) as raised:
                pipeline.run_with_recovery(step("listing", always), make_run(), reset_browser=lambda: None)
            record = (Path(tmp) / "np.com.x.demo" / "last_failure.json").read_text()
        self.assertIn("03_error.png", str(raised.exception))
        self.assertIn('"phase": "listing"', record)

    def test_logic_errors_are_not_retried(self):
        calls = []

        def broken(run):
            calls.append(1)
            raise session.ConsoleError("Package taken")

        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(pipeline.paths, "RUNS_DIR", Path(tmp)):
            with self.assertRaises(pipeline.PipelineError):
                pipeline.run_with_recovery(step("app", broken), make_run(), reset_browser=lambda: None)
        self.assertEqual(len(calls), 1)

    def test_signing_and_build_are_never_retried(self):
        for key in ("signing", "build"):
            calls = []

            def flaky(run):
                calls.append(1)
                raise PlaywrightLikeTimeout("Timeout")

            with tempfile.TemporaryDirectory() as tmp, mock.patch.object(pipeline.paths, "RUNS_DIR", Path(tmp)):
                with self.assertRaises(pipeline.PipelineError):
                    pipeline.run_with_recovery(step(key, flaky), make_run(), reset_browser=lambda: None)
            self.assertEqual(len(calls), 1, key)


class EnvironmentGateTest(unittest.TestCase):
    def test_run_stops_before_any_phase_when_the_environment_is_broken(self):
        ran = []
        steps = [step("a", lambda run: ran.append("a"))]
        broken = [doctor.Check("JDK 17+", False, "none found", "install a JDK")]
        with mock.patch.object(pipeline.doctor, "run_checks", return_value=broken):
            with self.assertRaises(pipeline.PipelineError) as raised:
                pipeline.run_pipeline(make_run(), steps=steps)
        self.assertEqual(ran, [])
        self.assertIn("doctor --fix", str(raised.exception))


class DoctorTest(unittest.TestCase):
    def test_render_and_failures(self):
        checks = [doctor.Check("flutter", True, "/bin/flutter"), doctor.Check("JDK 17+", False, "none found", "install a JDK")]
        self.assertEqual([c.name for c in doctor.failures(checks)], ["JDK 17+"])
        text = doctor.render(checks)
        self.assertIn("[ok  ] flutter", text)
        self.assertIn("[FAIL] JDK 17+", text)
        self.assertIn("-> install a JDK", text)

    def test_fix_only_installs_the_browser_tooling(self):
        checks = [doctor.Check("JDK 17+", False, "x", "h"), doctor.Check("browser tooling (.venv + Playwright)", False, "missing", "h", fixable=True)]
        runner = mock.Mock()
        attempted = doctor.fix(checks, runner=runner)
        self.assertEqual(attempted, ["browser tooling (.venv + Playwright)"])
        runner.assert_called_once()

    def test_config_check_flags_missing_keys(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text('{"key_size": 2048}')
            with mock.patch.object(doctor.paths, "CONFIG_PATH", path):
                result = doctor.check_config()
        self.assertFalse(result.ok)
        self.assertIn("store_contact", result.detail)


if __name__ == "__main__":
    unittest.main()
