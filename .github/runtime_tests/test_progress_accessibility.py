"""Accessible workflow values describe actual stages, independently of heartbeats."""

from html.parser import HTMLParser
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import app


class ProgressMarkup(HTMLParser):
    def __init__(self, source):
        super().__init__()
        self.elements = []
        self.feed(source)

    def handle_starttag(self, tag, attrs):
        self.elements.append(dict(attrs))

    def role(self, name):
        return [attrs for attrs in self.elements if attrs.get("role") == name]

    @property
    def root(self):
        return next(attrs for attrs in self.elements if attrs.get("class") == "workflow-progress")


class ProgressAccessibilityTests(unittest.TestCase):
    def test_all_phases_expose_completed_stages_and_meaningful_status(self):
        cases = [
            ("idle", [], 0, "Waiting to start", None),
            ("checking", [], 0, "Checking evaluation inputs", 0),
            ("preparing", [], 1, "Preparing the selected CheckML version", None),
            ("running", ["CHECKML"], 1, "Evaluating the model", 1),
            ("running", ["REPORT"], 2, "Generating the report", 2),
            ("finalizing", ["bounded tail without a stage marker"], 2, "Preparing the evaluation results", 2),
            ("success", ["REPORT"], 3, "Results are ready", None),
            ("input_error", [], 0, "Input check failed", None),
            ("error", ["CHECKML"], 1, "failed during CheckML", None),
            ("error", ["REPORT"], 2, "failed during the report", None),
            ("stopped", [], 0, "Evaluation stopped", None),
            ("stopped", ["CHECKML"], 1, "Evaluation stopped", None),
            ("stopped", ["REPORT"], 2, "Evaluation stopped", None),
        ]
        for state, log, completed, message, active in cases:
            with self.subTest(state=state, log=log):
                markup = ProgressMarkup(app._workflow_progress_html(log, state))
                bar, = markup.role("progressbar")
                self.assertEqual(bar["aria-label"], "Evaluation progress")
                self.assertEqual((bar["aria-valuemin"], bar["aria-valuemax"], bar["aria-valuenow"]),
                                 ("0", "3", str(completed)))
                self.assertIn(message, bar["aria-valuetext"])
                self.assertIn(f"{completed} of 3 stages completed", bar["aria-valuetext"])
                self.assertEqual(markup.root["data-progress-message"], bar["aria-valuetext"])
                self.assertEqual(markup.role("list")[0]["aria-label"], "Evaluation stages")
                stages = markup.role("listitem")
                self.assertEqual(len(stages), 3)
                self.assertEqual([index for index, stage in enumerate(stages) if stage.get("aria-current") == "step"],
                                 [] if active is None else [active])
                icons = [attrs for attrs in markup.elements if attrs.get("class") == "workflow-step-icon"]
                self.assertTrue(all(icon.get("aria-hidden") == "true" for icon in icons))
                if state == "stopped" and log:
                    self.assertTrue(stages[completed]["aria-label"].endswith(": stopped"))

    def test_heartbeat_changes_do_not_change_the_announcement_identity(self):
        with tempfile.TemporaryDirectory(prefix="checkml-progress-") as temporary:
            root = Path(temporary)
            path = root / "job" / "CheckML_log.txt"
            path.parent.mkdir()
            path.write_text("CHECKML\n", encoding="utf-8")
            with patch.object(app, "JOB_ROOT", root), patch.object(app.time, "time", return_value=100):
                app._write_live_status(path, "running")
                first = app._live_log_snapshot({"path": str(path)})[1]
            with patch.object(app, "JOB_ROOT", root), patch.object(app.time, "time", return_value=110):
                second = app._live_log_snapshot({"path": str(path)})[1]
            self.assertNotEqual(first, second, "The visible heartbeat should still refresh")
            for key in ("data-progress-key", "data-progress-message"):
                self.assertEqual(ProgressMarkup(first).root[key], ProgressMarkup(second).root[key])

    def test_finalizing_does_not_depend_on_a_stage_marker_in_the_bounded_log_tail(self):
        with tempfile.TemporaryDirectory(prefix="checkml-progress-") as temporary:
            root = Path(temporary)
            path = root / "job" / "CheckML_log.txt"
            path.parent.mkdir()
            path.write_text("Collecting output files\n", encoding="utf-8")
            with patch.object(app, "JOB_ROOT", root):
                app._write_live_status(path, "finalizing")
                _, source, active = app._live_log_snapshot({"path": str(path)})
            self.assertTrue(active)
            markup = ProgressMarkup(source)
            self.assertEqual(markup.root["data-progress-state"], "finalizing")
            self.assertEqual(markup.role("progressbar")[0]["aria-valuenow"], "2")


if __name__ == "__main__":
    unittest.main()
