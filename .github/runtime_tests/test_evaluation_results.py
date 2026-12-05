"""Results and log refreshes must belong to the current session/configuration."""

from copy import deepcopy
from pathlib import Path
import sys
import threading
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import app
from evaluation_state import EvaluationResultsState


class EvaluationResultsTests(unittest.TestCase):
    def run_job(self, view):
        return app.run_evaluate(None, None, None, None, "Regression", False, False, False,
                                app.MODEL_SOURCE_DEFAULT, None, None, None, None,
                                result_state=view)

    def test_new_run_clears_all_old_results_before_input_checks_or_preparation(self):
        with patch.object(app.BACKENDS, "get") as prepare:
            generator = self.run_job(EvaluationResultsState())
            cleared = next(generator)
            self.assertEqual(len(cleared), 18)
            self.assertIn("Checking evaluation inputs", cleared[0])
            self.assertIn('data-progress-state="checking"', cleared[14])
            self.assertNotIn("Results ready", cleared[1])
            self.assertEqual(cleared[2], "")
            self.assertIsNone(cleared[3])
            self.assertIsNone(cleared[4])
            self.assertEqual(cleared[5], [])
            self.assertNotIn("/gradio_api/file=", cleared[6])
            self.assertEqual(cleared[7].choices, [])
            for figure in cleared[8:11]:
                self.assertEqual(len(figure.data), 0)
            self.assertEqual(cleared[11], {})
            self.assertIsNone(cleared[13])
            self.assertIsNone(cleared[15])
            self.assertEqual(cleared[16:], ("", ""))
            prepare.assert_not_called()
            failed = list(generator)[-1]
            self.assertIn("could not be started", failed[0])
            self.assertIsNone(failed[3])
            self.assertIsNone(failed[4])

    def test_late_success_from_an_obsolete_run_is_not_published(self):
        view = EvaluationResultsState()
        waiting, release, closed = threading.Event(), threading.Event(), threading.Event()
        self.addCleanup(release.set)

        def delayed_evaluation(*args, **kwargs):
            try:
                waiting.set()
                release.wait(timeout=10)
                output = list(app._empty_evaluation_outputs())
                output[0] = "old success"
                output[3] = ["old-report.pdf"]
                output[4] = "old-results.zip"
                output[16] = "diagnosis"
                yield tuple(output)
            finally:
                closed.set()

        with patch.object(app, "_evaluate_model", delayed_evaluation):
            generator = self.run_job(view)
            next(generator)
            outputs = []
            consumer = threading.Thread(target=lambda: outputs.extend(generator), daemon=True)
            consumer.start()
            self.assertTrue(waiting.wait(timeout=5))
            view.invalidate()
            release.set()
            consumer.join(timeout=5)
            self.assertFalse(consumer.is_alive())
            self.assertEqual(outputs, [])
            self.assertTrue(closed.is_set())

    def test_inputs_changed_before_validation_prevent_backend_startup(self):
        view = EvaluationResultsState()
        with patch.object(app, "_evaluate_model") as evaluate:
            generator = self.run_job(view)
            next(generator)
            view.invalidate()
            self.assertEqual(list(generator), [])
            evaluate.return_value.__iter__.assert_not_called()
            evaluate.return_value.close.assert_called_once()

    def test_old_log_refresh_cannot_restore_previous_progress(self):
        view = EvaluationResultsState()
        old_revision = view.begin()
        view.invalidate()
        with patch.object(app, "_read_live_log_tail") as read:
            result = app.poll_live_log({"path": str(app.JOB_ROOT / "old-log.txt"), "revision": old_revision}, view)
            self.assertEqual(result, (app.gr.skip(), app.gr.skip()))
            read.assert_not_called()

    def test_old_prediction_table_selection_cannot_restore_cleared_plots(self):
        view = EvaluationResultsState()
        old_revision = view.begin()
        view.invalidate()
        with patch.object(app, "_plot_prediction_source") as render:
            plots = app._reset_interactive_plots("old model", {"tables": {}, "_revision": old_revision}, view)
            self.assertEqual(plots, tuple(app.gr.skip() for _ in range(4)))
            render.assert_not_called()

    def test_input_change_while_plots_render_discards_that_render(self):
        view = EvaluationResultsState()
        revision = view.begin()

        def invalidate_while_rendering(*args):
            view.invalidate()
            return app._empty_interactive_figure()

        with patch.object(app, "_plot_prediction_source", invalidate_while_rendering):
            plots = app._reset_interactive_plots(None, {"tables": {}, "_revision": revision}, view)
            self.assertEqual(plots, tuple(app.gr.skip() for _ in range(4)))

    def test_inputs_changed_while_log_is_read_also_discards_that_refresh(self):
        view = EvaluationResultsState()
        revision = view.begin()

        def invalidate_while_reading(_path):
            view.invalidate()
            return "old output", ["REPORT"]

        with patch.object(app, "_read_live_log_tail", invalidate_while_reading):
            result = app.poll_live_log({"path": str(app.JOB_ROOT / "old-log.txt"), "revision": revision}, view)
            self.assertEqual(result, (app.gr.skip(), app.gr.skip()))

    def test_sessions_have_independent_state_and_a_new_run_can_publish(self):
        initial = EvaluationResultsState()
        first, second = deepcopy(initial), deepcopy(initial)
        first_revision, second_revision = first.begin(), second.begin()
        first.invalidate()
        self.assertFalse(first.is_current(first_revision))
        self.assertTrue(second.is_current(second_revision))

        def completed(*args, **kwargs):
            yield app._empty_evaluation_outputs("new result")

        with patch.object(app, "_evaluate_model", completed):
            self.assertEqual(list(self.run_job(first))[-1][0], "new result")
        self.assertTrue(second.is_current(second_revision))

    def test_stop_clears_reports_even_if_the_evaluation_is_only_queued(self):
        stopped = app.stop_evaluation(app.gr.Request(session_hash="queued-results-test"), EvaluationResultsState())
        self.assertIn("queued evaluation has been cancelled", stopped[0])
        self.assertEqual(len(stopped), 18)
        self.assertIsNone(stopped[3])
        self.assertIsNone(stopped[4])
        self.assertEqual(stopped[11], {})
        self.assertIsNone(stopped[15])
