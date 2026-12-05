"""Cancel real child/grandchild processes on Windows and Linux."""

import json
from concurrent.futures import Future
from pathlib import Path
import queue
import subprocess
import sys
import threading
import time
import unittest

import psutil

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from job_control import EvaluationCancelled, EvaluationJob, EvaluationJobs, terminate_process_tree


class JobControlTests(unittest.TestCase):
    def worker(self):
        process = subprocess.Popen(
            [sys.executable, "-u", str(Path(__file__).with_name("worker_tree.py"))],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, start_new_session=True,
        )
        self.addCleanup(process.stdout.close)
        self.addCleanup(terminate_process_tree, process)
        lines = queue.Queue()
        threading.Thread(target=lambda: lines.put(process.stdout.readline()), daemon=True).start()
        payload = json.loads(lines.get(timeout=15))
        return process, payload

    def assert_stopped(self, process, pids):
        self.assertIsNotNone(process.poll())
        for pid in pids.values():
            try:
                alive = psutil.Process(pid)
                self.assertFalse(alive.is_running() and alive.status() != psutil.STATUS_ZOMBIE, f"Worker {pid} survived cancellation")
            except psutil.NoSuchProcess:
                pass

    def test_cancel_stops_parent_child_and_grandchild(self):
        process, pids = self.worker()
        job = EvaluationJob()
        job.attach(process)
        job.cancel()
        self.assert_stopped(process, pids)
        with self.assertRaises(EvaluationCancelled):
            job.check_cancelled()

    def test_cancel_before_process_attachment_cannot_leak_worker(self):
        job = EvaluationJob()
        job.cancel()
        process, pids = self.worker()
        with self.assertRaises(EvaluationCancelled):
            job.attach(process)
        self.assert_stopped(process, pids)

    def test_termination_is_safe_to_repeat_after_worker_exits(self):
        process, pids = self.worker()
        terminate_process_tree(process)
        terminate_process_tree(process)
        self.assert_stopped(process, pids)

    def test_worker_that_ignores_graceful_termination_is_killed(self):
        code = (
            "import signal,time; signal.signal(signal.SIGTERM,signal.SIG_IGN); "
            "print('ready',flush=True); time.sleep(120)"
        )
        process = subprocess.Popen([sys.executable, "-u", "-c", code], stdout=subprocess.PIPE, text=True, start_new_session=True)
        self.addCleanup(process.stdout.close)
        self.addCleanup(terminate_process_tree, process)
        ready = queue.Queue()
        threading.Thread(target=lambda: ready.put(process.stdout.readline()), daemon=True).start()
        self.assertEqual(ready.get(timeout=10).strip(), "ready")
        terminate_process_tree(process, timeout=.2)
        self.assertIsNotNone(process.poll())

    def test_cancellation_only_stops_the_owning_session(self):
        jobs = EvaluationJobs()
        process_a, pids_a = self.worker()
        process_b, _ = self.worker()
        a, b = jobs.start("a"), jobs.start("b")
        a.attach(process_a)
        b.attach(process_b)
        jobs.get("a").cancel()
        self.assert_stopped(process_a, pids_a)
        self.assertIsNone(process_b.poll())
        self.assertFalse(b.cancelled.is_set())
        jobs.finish("a", a)
        replacement = jobs.start("a")
        jobs.finish("a", a)
        self.assertIs(jobs.get("a"), replacement)

    def test_duplicate_active_session_is_rejected(self):
        jobs = EvaluationJobs()
        jobs.start("session")
        with self.assertRaisesRegex(RuntimeError, "already running"):
            jobs.start("session")

    def test_preparation_can_be_cancelled_without_aborting_shared_installation(self):
        job = EvaluationJob()
        preparing, release, completed = threading.Event(), threading.Event(), threading.Event()
        self.addCleanup(release.set)
        outcome = queue.Queue()
        prepared = Future()

        def prepare():
            preparing.set()
            release.wait(timeout=10)
            completed.set()
            prepared.set_result("ready")

        def wait():
            try:
                outcome.put(job.wait_for_shared_preparation(prepared))
            except EvaluationCancelled:
                outcome.put("cancelled")

        thread = threading.Thread(target=wait, daemon=True)
        threading.Thread(target=prepare, daemon=True).start()
        thread.start()
        self.assertTrue(preparing.wait(timeout=5))
        started = time.monotonic()
        job.cancel()
        self.assertEqual(outcome.get(timeout=2), "cancelled")
        self.assertLess(time.monotonic() - started, 1)
        self.assertFalse(completed.is_set())
        release.set()
        self.assertTrue(completed.wait(timeout=5))
        thread.join(timeout=5)

    def test_preparation_result_and_errors_are_preserved(self):
        job = EvaluationJob()
        prepared = Future()
        prepared.set_result("ready")
        self.assertEqual(job.wait_for_shared_preparation(prepared), "ready")
        failed = Future()
        failed.set_exception(ValueError("installation failed"))
        with self.assertRaisesRegex(ValueError, "installation failed"):
            job.wait_for_shared_preparation(failed)


if __name__ == "__main__":
    unittest.main()
