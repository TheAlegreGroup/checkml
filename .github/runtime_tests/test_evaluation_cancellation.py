"""Exercise the real evaluation generator against controlled OS worker trees."""

import json
from concurrent.futures import Future
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import psutil

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import app
from job_control import EvaluationJobs, terminate_process_tree


class EvaluationCancellationTests(unittest.TestCase):
    def test_log_download_sharing_collisions_retry_then_preserve_a_separate_snapshot(self):
        path = self.root / "CheckML_log_test_sharing.txt"
        self.addCleanup(path.unlink, missing_ok=True)
        write = Path.write_text
        attempts = 0
        def temporarily_locked(target, *args, **kwargs):
            nonlocal attempts
            if target == path:
                attempts += 1
                if attempts < 3:
                    raise PermissionError("Simulated sharing collision")
            return write(target, *args, **kwargs)
        with patch.object(Path, "write_text", temporarily_locked), patch.object(app.time, "sleep"):
            self.assertEqual(app._save_evaluation_log(path, "complete log"), path)
        self.assertEqual(path.read_text(encoding="utf-8"), "complete log")
        def still_locked(target, *args, **kwargs):
            if target == path:
                raise PermissionError("Simulated persistent sharing collision")
            return write(target, *args, **kwargs)
        with patch.object(Path, "write_text", still_locked), patch.object(app.time, "sleep"):
            snapshot = app._save_evaluation_log(path, "stopped log")
        self.addCleanup(snapshot.unlink, missing_ok=True)
        self.assertNotEqual(snapshot, path)
        self.assertEqual(snapshot.read_text(encoding="utf-8"), "stopped log")

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="checkml-job-test-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        jobs, reports = self.root / "jobs", self.root / "reports"
        jobs.mkdir()
        reports.mkdir()
        self.source = self.root / "database.csv"
        self.source.write_text("Name,Target_values,x1\n" + "".join(f"sample_{n},{n * 1.2},{n}\n" for n in range(80)), encoding="utf-8")
        self.request = app.gr.Request(session_hash="cancellation-test")
        self.processes = []
        backend = SimpleNamespace(ready=True, id="2.2.3", label="CheckML 2.2.3", builtin=True, python_executable=sys.executable,
                                  requirement="robert==2.2.3", describe=lambda: "CheckML 2.2.3")
        self.backend = backend
        self.manager = SimpleNamespace(get=lambda _: backend, ensure=lambda *_: backend)
        def prepare(version, log):
            result = Future()
            def run():
                try:
                    result.set_result(self.manager.ensure(version, log))
                except Exception as exc:
                    result.set_exception(exc)
            threading.Thread(target=run, daemon=True).start()
            return result
        self.manager.prepare = prepare
        for name, value in [("JOB_ROOT", jobs), ("REPORT_ROOT", reports), ("BACKENDS", self.manager),
                            ("EVALUATION_JOBS", EvaluationJobs()), ("TIMEOUT_SECONDS", 60),
                            ("subprocess", SimpleNamespace(Popen=self.start_worker, PIPE=subprocess.PIPE, STDOUT=subprocess.STDOUT))]:
            patcher = patch.object(app, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(self.stop_workers)

    def start_worker(self, _command, **kwargs):
        metadata = Path(kwargs["cwd"]) / "worker-pids.json"
        process = subprocess.Popen([sys.executable, "-u", str(ROOT / ".github/job_tests/worker_tree.py"), str(metadata)], **kwargs)
        self.processes.append((process, metadata))
        return process

    def stop_workers(self):
        for process, _ in self.processes:
            terminate_process_tree(process)

    def run_job(self, result_state=None):
        generator = app.run_evaluate(str(self.source), "Target_values", "Name", None, "Regression", False,
                                True, True, app.MODEL_SOURCE_DEFAULT, None, None, None, None,
                                "2.2.3", request=self.request, result_state=result_state)
        cleared = next(generator)
        self.assertIn("Checking evaluation inputs", cleared[0])
        self.assertIsNone(cleared[3])
        self.assertIsNone(cleared[4])
        return generator

    def wait_worker(self):
        process, metadata = self.processes[-1]
        deadline = time.monotonic() + 10
        while not metadata.is_file() and time.monotonic() < deadline:
            time.sleep(.02)
        return process, json.loads(metadata.read_text())

    def assert_no_workers(self, process, pids):
        self.assertIsNotNone(process.poll())
        for pid in pids.values():
            try:
                owned = psutil.Process(pid)
                self.assertFalse(owned.is_running() and owned.status() != psutil.STATUS_ZOMBIE)
            except psutil.NoSuchProcess:
                pass

    def test_stop_running_evaluation_and_restart_without_orphan_workers(self):
        for _ in range(2):
            generator = self.run_job()
            self.assertIn("evaluating", next(generator)[0])
            process, pids = self.wait_worker()
            output, failures = [], []
            def consume():
                try:
                    output.extend(generator)
                except Exception as exc:
                    failures.append(exc)
            consumer = threading.Thread(target=consume, daemon=True)
            consumer.start()
            started = time.monotonic()
            stopped = app.stop_evaluation(self.request)
            consumer.join(timeout=10)
            self.assertFalse(consumer.is_alive())
            self.assertLess(time.monotonic() - started, 8)
            self.assertEqual(failures, [])
            self.assertIn("stopped by the user", stopped[0])
            self.assertIn("stopped by the user", output[-1][0])
            self.assertNotIn("ERROR", output[-1][2])
            self.assertIn("Evaluation stopped", output[-1][14])
            self.assertEqual(len(output[-1]), 18)
            self.assertIsNone(app.EVALUATION_JOBS.get(self.request.session_hash))
            self.assert_no_workers(process, pids)

    def test_timeout_stops_worker_tree_and_cleans_registry(self):
        app.TIMEOUT_SECONDS = .3
        generator = self.run_job()
        next(generator)
        process, pids = self.wait_worker()
        result = list(generator)[-1]
        self.assertIn("timed out", result[0])
        self.assertIsNone(app.EVALUATION_JOBS.get(self.request.session_hash))
        self.assert_no_workers(process, pids)

    def test_stop_during_version_preparation_never_starts_evaluation(self):
        self.backend.ready = False
        preparing, release, completed = threading.Event(), threading.Event(), threading.Event()
        self.addCleanup(release.set)
        def ensure(*_):
            preparing.set()
            release.wait(timeout=10)
            completed.set()
            return self.backend
        self.manager.ensure = ensure
        generator = self.run_job()
        preparation = next(generator)
        self.assertIn("Preparing", preparation[0])
        self.assertIn('data-progress-state="preparing"', preparation[14])
        self.assertIn('aria-valuenow="1"', preparation[14])
        result = []
        consumer = threading.Thread(target=lambda: result.extend(generator), daemon=True)
        consumer.start()
        self.assertTrue(preparing.wait(timeout=5))
        app.stop_evaluation(self.request)
        consumer.join(timeout=3)
        self.assertFalse(consumer.is_alive())
        self.assertEqual(self.processes, [])
        self.assertIn("stopped by the user", result[-1][0])
        self.assertIsNone(app.EVALUATION_JOBS.get(self.request.session_hash))
        release.set()
        self.assertTrue(completed.wait(timeout=5))

    def test_unconfirmed_problem_type_reports_input_failure_instead_of_checking_forever(self):
        with patch.object(app, "_problem_type_warning", return_value="Confirm the problem type."):
            generator = self.run_job()
            rejected = list(generator)[-1]
        self.assertIn("Confirm the problem type", rejected[0])
        self.assertIn('data-progress-state="input_error"', rejected[14])
        self.assertEqual(self.processes, [])

    def test_closing_generator_cleans_up_its_worker_tree(self):
        generator = self.run_job()
        next(generator)
        process, pids = self.wait_worker()
        generator.close()
        self.assert_no_workers(process, pids)
        self.assertIsNone(app.EVALUATION_JOBS.get(self.request.session_hash))

    def test_changing_inputs_stops_the_worker_and_suppresses_its_late_output(self):
        view = app.EvaluationResultsState()
        generator = self.run_job(view)
        running = next(generator)
        process, pids = self.wait_worker()
        output = []
        consumer = threading.Thread(target=lambda: output.extend(generator), daemon=True)
        consumer.start()
        cleared = app.reset_evaluation_results(view, self.request)
        consumer.join(timeout=10)
        self.assertFalse(consumer.is_alive())
        self.assertIn("Inputs changed", cleared[0])
        self.assertEqual(output, [])
        self.assertIsNone(cleared[3])
        self.assertIsNone(cleared[4])
        self.assertEqual(cleared[11], {})
        self.assertIsNone(cleared[15])
        self.assertEqual(app.poll_live_log(running[15], view), (app.gr.skip(), app.gr.skip()))
        self.assertIsNone(app.EVALUATION_JOBS.get(self.request.session_hash))
        self.assert_no_workers(process, pids)

    def test_successful_worker_exports_the_evaluated_input_snapshot(self):
        self.backend.id = "2.2.0"
        self.backend.describe = lambda: "CheckML 2.2.0"
        params = self.root / "parameters.csv"
        params.write_text("param,value\nmodel,Ridge\nalpha,1\n")
        processes = []

        def finish_worker(_command, **kwargs):
            process = subprocess.Popen([sys.executable, "-u", "-c", "print('REPORT')"], **kwargs)
            processes.append(process)
            self.addCleanup(terminate_process_tree, process)
            return process

        for source, model, table, filename, expected_model in [
            (app.MODEL_SOURCE_DEFAULT, None, None, None, "MVL (multivariate linear)"),
            (app.MODEL_SOURCE_PICKER, "Ridge", app._constructor_parameter_rows("Ridge", "Regression", "2.2.0"), None, "Ridge"),
            (app.MODEL_SOURCE_CSV, None, None, str(params), "Ridge"),
        ]:
            with self.subTest(source=source), patch.object(app.subprocess, "Popen", finish_worker), patch.object(app.PREVIEW_ASSETS, "pdf_pages") as preview:
                result = list(app.run_evaluate(str(self.source), "Target_values", "Name", None, "Regression", False,
                                             True, True, source, model, table, filename, None,
                                             "2.2.0", request=self.request))[-1]
                self.assertIsNotNone(result[4], result[0])
                self.assertIsNone(result[3])
                self.assertIn("Evaluation incomplete", result[0])
                self.assertIn("PDF report missing", result[17])
                self.assertNotIn("<strong>Results ready</strong>", result[17])
                self.assertIn('data-progress-state="error"', result[14])
                self.assertIn('aria-valuenow="2"', result[14])
                preview.assert_not_called()
                with zipfile.ZipFile(result[4]) as bundle:
                    metadata = json.loads(bundle.read("CheckML_evaluation.json"))
                self.assertEqual(metadata["dataset_filename"], self.source.name)
                self.assertEqual(metadata["target_column"], "Target_values")
                self.assertEqual(metadata["model"], expected_model)
                self.assertEqual(metadata["problem_type"], "Regression")
                self.assertEqual(metadata["checkml_version"], "2.2.0")
                self.assertEqual(metadata["entry_count"], 80)
                self.assertEqual(metadata["descriptor_count"], 1)
                self.assertTrue(metadata["started_at_utc"].endswith("Z"))
                self.assertIn('aria-label="Evaluation details"', result[17])
                self.assertIn(self.source.name, result[17])
                self.assertIn(expected_model, result[17])
                self.assertIsNone(app.EVALUATION_JOBS.get(self.request.session_hash))
        self.assertTrue(all(process.poll() == 0 for process in processes))
