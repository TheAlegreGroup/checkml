"""Read and validate estimator settings in the selected scientific runtime.

The probe runs this module with that runtime's Python. Only JSON and bounded
literal parameter values cross the boundary; no estimator is fitted or loaded
from an uploaded pickle. A cached process avoids importing sklearn on each edit.
"""

from __future__ import annotations

import atexit
from concurrent.futures import Future
from functools import lru_cache
import inspect
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import time

from input_security import validate_parameter_rows


INCOMPATIBLE_REGRESSORS = {
    "CCA", "IsotonicRegression", "MultiOutputRegressor", "MultiTaskElasticNet",
    "MultiTaskElasticNetCV", "MultiTaskLasso", "MultiTaskLassoCV", "PLSCanonical",
    "RegressorChain", "StackingRegressor", "VotingRegressor",
}
INCOMPATIBLE_CLASSIFIERS = {
    "ClassifierChain", "FixedThresholdClassifier", "MultiOutputClassifier",
    "OneVsOneClassifier", "OneVsRestClassifier", "OutputCodeClassifier",
    "SelfTrainingClassifier", "StackingClassifier", "TunedThresholdClassifierCV",
    "VotingClassifier",
}
_DISCOVERY_LOCK = threading.RLock()


@lru_cache(maxsize=2)
def estimators(problem_type: str) -> list[tuple[str, type]]:
    with _DISCOVERY_LOCK:
        from sklearn.utils import all_estimators

        if problem_type not in {"Regression", "Classification"}:
            raise ValueError("Select a valid problem type.")
        classification = problem_type == "Classification"
        excluded = INCOMPATIBLE_CLASSIFIERS if classification else INCOMPATIBLE_REGRESSORS
        return sorted(pair for pair in all_estimators(
            type_filter="classifier" if classification else "regressor"
        ) if pair[0] not in excluded)


def parameter_rows(model_class: type) -> list[list[str]]:
    return [
        [name, "", "(required)" if parameter.default is inspect.Parameter.empty
         else repr(parameter.default)]
        for name, parameter in inspect.signature(model_class.__init__).parameters.items()
        if name != "self" and parameter.kind not in {
            inspect.Parameter.VAR_POSITIONAL, inspect.Parameter.VAR_KEYWORD,
        }
    ]


def validate_parameters(problem_type: str, rows: list) -> None:
    parameters = validate_parameter_rows(rows)
    model = parameters.pop("model")
    model_class = dict(estimators(problem_type)).get(model)
    if model_class is None:
        raise ValueError("Choose a compatible scikit-learn estimator for the selected problem type.")
    unknown = set(parameters) - {row[0] for row in parameter_rows(model_class)}
    if unknown:
        raise ValueError("Unknown hyperparameter(s) for " + model + ": " + ", ".join(sorted(unknown)))
    try:
        estimator = model_class(**parameters)
        estimator._validate_params()
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid hyperparameters for {model}: {exc}") from exc


class LocalCatalog:
    """The selected release uses the web interpreter itself."""

    def __init__(self) -> None:
        import sklearn
        self.sklearn_version = sklearn.__version__
        self.models = {
            problem: {name: parameter_rows(cls) for name, cls in estimators(problem)}
            for problem in ("Regression", "Classification")
        }

    def validate(self, problem: str, rows: list) -> None:
        validate_parameters(problem, rows)

    def close(self) -> None:
        pass


@lru_cache(maxsize=1)
def local_catalog() -> LocalCatalog:
    with _DISCOVERY_LOCK:
        return LocalCatalog()


class RemoteCatalog:
    """One serialized, bounded JSON channel to a release's Python process."""

    def __init__(self, backend) -> None:
        self._lock = threading.Lock()
        self._responses: queue.Queue = queue.Queue()
        clean_env = os.environ.copy()
        clean_env.pop("PYTHONHOME", None)
        clean_env.pop("PYTHONPATH", None)
        clean_env["PYTHONUTF8"] = "1"
        self._process = subprocess.Popen(
            [str(backend.python_executable), "-u", str(Path(__file__).resolve()), "--probe", backend.id],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, encoding="utf-8", env=clean_env,
        )

        def read() -> None:
            try:
                for line in self._process.stdout:
                    self._responses.put(json.loads(line))
            except (OSError, ValueError):
                pass
            finally:
                self._responses.put(None)

        threading.Thread(target=read, name=f"checkml-models-{backend.id}", daemon=True).start()
        try:
            payload = self._receive(60)
            self.sklearn_version = payload["sklearn_version"]
            self.models = payload["models"]
        except BaseException:
            self.close()
            raise

    def _receive(self, timeout: float) -> dict:
        try:
            response = self._responses.get(timeout=timeout)
        except queue.Empty:
            self.close()
            raise ValueError("The selected runtime did not respond. Select the version again to retry.") from None
        if response is None:
            raise ValueError("The selected runtime's model service stopped. Select the version again to retry.")
        if response.get("error"):
            raise ValueError(response["error"])
        return response

    def validate(self, problem: str, rows: list) -> None:
        # Parsing also happens in the probe, but reject oversized/executable
        # input before writing anything to the child process.
        validate_parameter_rows(rows)
        with self._lock:
            try:
                self._process.stdin.write(json.dumps({"problem": problem, "rows": rows}) + "\n")
                self._process.stdin.flush()
            except (OSError, ValueError):
                raise ValueError("The selected runtime's model service is unavailable. Select the version again to retry.") from None
            self._receive(15)

    @property
    def alive(self) -> bool:
        return self._process.poll() is None

    def close(self) -> None:
        if self._process.poll() is None:
            self._process.kill()
        self._process.wait(timeout=5)
        for stream in (self._process.stdin, self._process.stdout):
            if stream:
                stream.close()


class EstimatorRuntimes:
    def __init__(self, backends) -> None:
        self.backends = backends
        self._lock = threading.Lock()
        self._futures: dict[str, Future] = {}
        self._failed_at: dict[str, float] = {}
        atexit.register(self.close)

    def prepare(self, version: str) -> Future:
        backend = self.backends.get(version)
        with self._lock:
            previous = self._futures.get(backend.id)
            if previous is not None:
                if not previous.done():
                    return previous
                if previous.exception() is not None:
                    if time.monotonic() - self._failed_at.get(backend.id, 0) < 120:
                        return previous
                else:
                    catalog = previous.result()
                    if not isinstance(catalog, RemoteCatalog) or catalog.alive:
                        return previous
                    catalog.close()
            future: Future = Future()
            self._futures[backend.id] = future

            def load() -> None:
                try:
                    prepared = self.backends.prepare(backend.id).result()
                    future.set_result(local_catalog() if prepared.builtin else RemoteCatalog(prepared))
                except Exception as exc:
                    self._failed_at[backend.id] = time.monotonic()
                    future.set_exception(exc)

            threading.Thread(target=load, name=f"checkml-catalog-{backend.id}", daemon=True).start()
            return future

    def ready(self, version: str):
        backend = self.backends.get(version)
        # Native validation is cheap once discovery is cached, and also supports
        # direct API calls before a browser has requested the picker.
        if backend.builtin:
            return local_catalog()
        future = self._futures.get(backend.id)
        if future is None or not future.done():
            raise ValueError(f"Model settings for {backend.label} are loading. Wait for the model options to finish loading.")
        try:
            catalog = future.result()
        except Exception as exc:
            raise ValueError(f"Model settings for {backend.label} are unavailable. Select another version or try again later.") from exc
        if isinstance(catalog, RemoteCatalog) and not catalog.alive:
            raise ValueError("The selected runtime's model service stopped. Select the version again to retry.")
        return catalog

    def close(self) -> None:
        with self._lock:
            for future in self._futures.values():
                if future.done() and future.exception() is None:
                    future.result().close()


def _probe(expected_version: str) -> None:
    try:
        from backend_versions import _installed_robert_version
        if _installed_robert_version() != expected_version:
            raise ValueError("The installed CheckML runtime does not match the selected release.")
        catalog = LocalCatalog()
        print(json.dumps({"sklearn_version": catalog.sklearn_version, "models": catalog.models}), flush=True)
    except Exception as exc:
        print(json.dumps({"error": str(exc)}), flush=True)
        return
    for line in sys.stdin:
        try:
            if len(line) > 2_000_000:
                raise ValueError("Hyperparameter request exceeds the size limit.")
            request = json.loads(line)
            catalog.validate(request["problem"], request["rows"])
            response = {"valid": True}
        except Exception as exc:
            response = {"error": str(exc)}
        print(json.dumps(response), flush=True)


if __name__ == "__main__" and len(sys.argv) == 3 and sys.argv[1] == "--probe":
    _probe(sys.argv[2])
