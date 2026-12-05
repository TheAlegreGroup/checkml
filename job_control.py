"""Session-scoped cancellation for CheckML's owned evaluation processes."""

from __future__ import annotations

import subprocess
import threading
from concurrent.futures import Future
from pathlib import Path
from typing import TypeVar

import psutil

T = TypeVar("T")


class EvaluationCancelled(Exception):
    """The user stopped this evaluation; this is not an application failure."""


def terminate_process_tree(process: subprocess.Popen, timeout: float = 2.0) -> None:
    """Terminate an owned worker and its descendants, then reap the worker."""
    if process.poll() is not None:
        return
    try:
        parent = psutil.Process(process.pid)
        children = parent.children(recursive=True)
    except psutil.NoSuchProcess:
        process.wait(timeout=timeout)
        return
    # Capture descendants before terminating their parent, including grandchildren.
    processes = [*reversed(children), parent]
    for owned in processes:
        try:
            owned.terminate()
        except psutil.NoSuchProcess:
            pass
    _, alive = psutil.wait_procs(processes, timeout=timeout)
    for owned in alive:
        try:
            owned.kill()
        except psutil.NoSuchProcess:
            pass
    _, alive = psutil.wait_procs(alive, timeout=timeout)
    process.wait(timeout=timeout)
    for owned in alive:
        try:
            if owned.is_running() and owned.status() != psutil.STATUS_ZOMBIE:
                raise RuntimeError("An evaluation worker could not be stopped.")
        except psutil.NoSuchProcess:
            pass


class EvaluationJob:
    def __init__(self) -> None:
        self.cancelled = threading.Event()
        self.log_path: Path | None = None
        self._process: subprocess.Popen | None = None
        self._process_lock = threading.Lock()

    def check_cancelled(self) -> None:
        if self.cancelled.is_set():
            raise EvaluationCancelled()

    def attach(self, process: subprocess.Popen) -> None:
        with self._process_lock:
            self._process = process
            if self.cancelled.is_set():
                terminate_process_tree(process)
                raise EvaluationCancelled()

    def terminate(self) -> None:
        with self._process_lock:
            if self._process is not None:
                terminate_process_tree(self._process)

    def cancel(self) -> None:
        self.cancelled.set()
        self.terminate()

    def wait_for_shared_preparation(self, prepared: Future[T]) -> T:
        """Stop waiting promptly without aborting an installation other users share."""
        self.check_cancelled()
        while True:
            self.check_cancelled()
            try:
                value = prepared.result(timeout=.1)
            except TimeoutError:
                if prepared.done():
                    return prepared.result()
                continue
            self.check_cancelled()
            return value


class EvaluationJobs:
    def __init__(self) -> None:
        self._jobs: dict[str, EvaluationJob] = {}
        self._lock = threading.Lock()

    def start(self, session: str) -> EvaluationJob:
        with self._lock:
            if session in self._jobs:
                raise RuntimeError("An evaluation is already running in this session.")
            job = EvaluationJob()
            self._jobs[session] = job
            return job

    def get(self, session: str) -> EvaluationJob | None:
        with self._lock:
            return self._jobs.get(session)

    def finish(self, session: str, job: EvaluationJob) -> None:
        with self._lock:
            if self._jobs.get(session) is job:
                del self._jobs[session]
