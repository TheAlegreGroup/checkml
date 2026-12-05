"""Automatic refresh belongs only to a current, active session's live log."""

from pathlib import Path
import sys
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import app


class LiveLogPollingTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="checkml-log-poll-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        patcher = patch.object(app, "JOB_ROOT", self.root)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.path = self.root / "job" / "CheckML_log.txt"
        self.path.parent.mkdir()
        self.path.write_text("CHECKML\nREPORT\n", encoding="utf-8")
        self.view = app.EvaluationResultsState()
        self.revision = self.view.begin()
        self.state = {"path": str(self.path), "revision": self.revision, "active": True}
        self.request = app.gr.Request(session_hash="log-poll-session")
        self.job = SimpleNamespace(log_path=self.path, cancelled=threading.Event())

    def test_timer_is_inactive_on_initial_page_load(self):
        timer = next(component for component in app.demo.config["components"] if component["type"] == "timer")
        self.assertFalse(timer["props"]["active"])

    def test_activity_checks_do_not_read_log_files_and_require_the_owning_active_job(self):
        with patch.object(app, "_read_live_log_tail") as read, patch.object(app.EVALUATION_JOBS, "get", return_value=self.job) as get:
            self.assertTrue(app.live_log_activity("current", self.state, self.view, self.request)["active"])
            get.assert_called_with("log-poll-session")
            read.assert_not_called()
            self.job.cancelled.set()
            self.assertFalse(app.live_log_activity("cancelled", self.state, self.view, self.request)["active"])

    def test_idle_finished_stale_or_other_session_jobs_cannot_start_the_timer(self):
        with patch.object(app.EVALUATION_JOBS, "get", return_value=self.job):
            for state in (None, {}, {**self.state, "active": False}, {**self.state, "revision": 0},
                          {**self.state, "path": str(self.root / "another-log.txt")}):
                with self.subTest(state=state):
                    self.assertFalse(app.live_log_activity("request", state, self.view, self.request)["active"])
            self.assertFalse(app.live_log_activity("request", self.state, self.view)["active"])
        with patch.object(app.EVALUATION_JOBS, "get", return_value=None):
            self.assertFalse(app.live_log_activity("request", self.state, self.view, self.request)["active"])

    def test_running_and_finalizing_logs_keep_polling_but_terminal_states_stop_it(self):
        with patch.object(app.EVALUATION_JOBS, "get", return_value=self.job):
            for status in ("running", "finalizing", "success", "error", "input_error", "stopped"):
                with self.subTest(status=status):
                    app._write_live_status(self.path, status)
                    result = app.poll_live_log_result("request", self.state, self.view, self.request)
                    self.assertEqual(result["active"], status in {"running", "finalizing"})
                    self.assertEqual(result["request"], "request")
                    self.assertIn("REPORT", result["console"])

    def test_manual_refresh_can_read_a_complete_log_without_starting_the_timer(self):
        app._write_live_status(self.path, "success")
        result = app.poll_live_log_result("manual", {**self.state, "active": False}, self.view, self.request)
        self.assertFalse(result["active"])
        self.assertIn("REPORT", result["console"])
        self.assertIn("Process completed", result["progress"])

    def test_state_invalidated_during_a_refresh_cannot_publish_output_or_activate_polling(self):
        def invalidate(_path):
            self.view.invalidate()
            return "obsolete log", ["REPORT"]
        with patch.object(app, "_read_live_log_tail", side_effect=invalidate):
            result = app.poll_live_log_result("old", self.state, self.view, self.request)
        self.assertEqual((result["console"], result["progress"]), (app.gr.skip(), app.gr.skip()))
        self.assertFalse(result["active"])

    def test_terminal_outputs_keep_the_log_available_but_mark_it_inactive(self):
        stopped = app._empty_evaluation_outputs(stopped=True, log_path=self.path, revision=self.revision)
        self.assertFalse(stopped[15]["active"])
        self.assertEqual(stopped[15]["path"], str(self.path))

    def test_validation_failure_cannot_enable_automatic_polling(self):
        with patch.object(app.BACKENDS, "get") as prepare:
            outputs = list(app.run_evaluate(
                None, None, None, None, "Regression", False, False, False,
                app.MODEL_SOURCE_DEFAULT, None, None, None, None,
                request=self.request, result_state=self.view,
            ))
            prepare.assert_not_called()
        for output in outputs:
            if output[15] is not None:
                self.assertFalse(output[15]["active"])


if __name__ == "__main__":
    unittest.main()
