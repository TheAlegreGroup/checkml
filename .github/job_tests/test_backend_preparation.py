"""Concurrent users share version preparation, including after one cancels."""

import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from backend_versions import BackendManager


class BackendPreparationTests(unittest.TestCase):
    def test_waiters_share_one_preparation_and_errors_are_returned(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            registry = root / "versions.json"
            registry.write_text(json.dumps({"versions": [{"id": "2.2.3"}]}), encoding="utf-8")
            manager = BackendManager(registry, env_root=root / "envs")
            entered, release = threading.Event(), threading.Event()
            self.addCleanup(release.set)
            calls = []

            def ensure(version, log):
                calls.append(version)
                entered.set()
                release.wait(timeout=10)
                return manager.get(version)

            manager.ensure = ensure
            first = manager.prepare("2.2.3")
            self.assertTrue(entered.wait(timeout=5))
            for _ in range(20):
                self.assertIs(manager.prepare("2.2.3"), first)
            self.assertEqual(calls, ["2.2.3"])
            release.set()
            self.assertIs(first.result(timeout=5), manager.get("2.2.3"))

            def fail(*_):
                raise RuntimeError("installation failed")
            manager.ensure = fail
            with self.assertRaisesRegex(RuntimeError, "installation failed"):
                manager.prepare("2.2.3").result(timeout=5)
