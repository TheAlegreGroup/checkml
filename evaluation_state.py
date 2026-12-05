"""Per-session ownership of visible evaluation results and live log updates."""

from __future__ import annotations

import threading


class EvaluationResultsState:
    """An old evaluation may publish only while its input revision is current."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._revision = 0
        self._has_run = False

    def __deepcopy__(self, memo):
        # Gradio copies the initial State for each new browser session. Give
        # each session its own lock/counter, with no global registry to retain.
        copied = type(self)()
        memo[id(self)] = copied
        return copied

    def begin(self) -> int:
        with self._lock:
            self._revision += 1
            self._has_run = True
            return self._revision

    def invalidate(self) -> tuple[int, bool]:
        with self._lock:
            self._revision += 1
            return self._revision, self._has_run

    def is_current(self, revision: int | None) -> bool:
        with self._lock:
            return revision == self._revision
