import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app_publishing.play import pipeline
from app_publishing.play.pipeline import DONE, PENDING, Phase, Run, Step


def make_step(key, states, run=None, human=""):
    """A step whose check returns the next value from `states` each time it is called."""
    values = list(states)

    def check(project, state, package):
        value = values.pop(0) if len(values) > 1 else values[0]
        return Phase(key, key, DONE if value else PENDING, "detail", "do it")

    return Step(key, key, check, run, human)


class RunnerHarness:
    def __init__(self):
        self.messages = []
        self.calls = []

    def run(self, steps, **kwargs):
        runner = Run(project=mock.Mock(), config={}, package="np.com.x.demo", log=self.messages.append)
        with mock.patch.object(Run, "state", new_callable=mock.PropertyMock, return_value={}), \
                mock.patch.object(pipeline, "record_timings"):
            return pipeline.run_pipeline(runner, steps=steps, check_environment=False, **kwargs)

    def action(self, name):
        return lambda run: self.calls.append(name)


class PipelineTest(unittest.TestCase):
    def setUp(self):
        self.h = RunnerHarness()

    def test_skips_done_and_runs_pending_then_rechecks(self):
        steps = [make_step("a", [True]), make_step("b", [False, True], self.h.action("b")), make_step("c", [False, True], self.h.action("c"))]
        result = self.h.run(steps)
        self.assertEqual(self.h.calls, ["b", "c"])
        self.assertEqual(result.skipped, ["a"])
        self.assertEqual(result.ran, ["b", "c"])
        self.assertEqual(result.code, pipeline.EXIT_OK)

    def test_stops_at_a_human_gate_and_runs_nothing_after_it(self):
        steps = [make_step("a", [False, True], self.h.action("a")), make_step("gate", [False], None, "Confirm metadata"), make_step("z", [False, True], self.h.action("z"))]
        result = self.h.run(steps)
        self.assertEqual(self.h.calls, ["a"])
        self.assertEqual((result.code, result.stopped_at, result.message), (pipeline.EXIT_NEEDS_HUMAN, "gate", "Confirm metadata"))

    def test_done_human_gate_is_passed_through(self):
        steps = [make_step("gate", [True], None, "Confirm"), make_step("z", [False, True], self.h.action("z"))]
        self.assertEqual(self.h.run(steps).code, pipeline.EXIT_OK)
        self.assertEqual(self.h.calls, ["z"])

    def test_a_step_that_does_not_become_done_is_an_error(self):
        steps = [make_step("a", [False, False], self.h.action("a"))]
        with self.assertRaises(pipeline.PipelineError):
            self.h.run(steps)

    def test_until_stops_after_that_phase(self):
        steps = [make_step("a", [False, True], self.h.action("a")), make_step("b", [False, True], self.h.action("b"))]
        self.h.run(steps, until="a")
        self.assertEqual(self.h.calls, ["a"])

    def test_unknown_until_is_rejected(self):
        with self.assertRaises(pipeline.PipelineError):
            self.h.run([make_step("a", [True])], until="nope")

    def test_dry_run_runs_nothing(self):
        steps = [make_step("a", [False], self.h.action("a"))]
        result = self.h.run(steps, dry_run=True)
        self.assertEqual(self.h.calls, [])
        self.assertEqual(result.ran, [])
        self.assertIn("would run", self.h.messages[0])

    def test_timings_are_recorded_per_phase(self):
        ticks = iter([0.0, 2.5])
        steps = [make_step("a", [False, True], self.h.action("a"))]
        result = self.h.run(steps, clock=lambda: next(ticks))
        self.assertEqual(result.timings, {"a": 2.5})


class RegistryTest(unittest.TestCase):
    def test_phase_order_and_uniqueness(self):
        keys = [s.key for s in pipeline.STEPS]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertEqual(keys[0], "assets")
        self.assertLess(keys.index("metadata"), keys.index("build"))
        self.assertLess(keys.index("content_rating"), keys.index("send"))
        self.assertLess(keys.index("countries"), keys.index("send"))

    def test_only_assets_and_metadata_need_a_human(self):
        self.assertEqual([s.key for s in pipeline.STEPS if s.run is None], ["assets", "metadata"])

    def test_render_marks_next_phase(self):
        phases = [Phase("a", "A", DONE, "ok", ""), Phase("b", "B", PENDING, "nope", "run b")]
        text = pipeline.render("np.com.x.demo", phases)
        self.assertIn("[x] A", text)
        self.assertIn("Next: B -> run b", text)


class RecordTimingsTest(unittest.TestCase):
    def test_keeps_the_last_twenty_runs(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(pipeline.paths, "RUNS_DIR", Path(tmp)):
            for i in range(25):
                pipeline.record_timings("np.com.x.demo", {"a": i})
            history = __import__("json").loads((Path(tmp) / "np.com.x.demo" / "timings.json").read_text())
        self.assertEqual(len(history), 20)
        self.assertEqual(history[-1]["seconds"], {"a": 24})


if __name__ == "__main__":
    unittest.main()
