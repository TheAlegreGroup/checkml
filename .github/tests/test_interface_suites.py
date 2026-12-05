"""Protect the original browser coverage and the required PR aggregation gate."""

from collections import Counter
import ast
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import interface_suites as suites


class InterfaceSuiteTests(unittest.TestCase):
    def test_ui_and_evaluation_filters_cover_every_test_class_in_the_original_suite(self):
        tree = ast.parse((suites.ROOT / ".github/interface_tests/test_web_interface.py").read_text(encoding="utf-8"))
        classes = {
            node.name for node in tree.body if isinstance(node, ast.ClassDef)
            and any(isinstance(method, ast.FunctionDef) and method.name.startswith("test_") for method in node.body)
        }
        self.assertEqual(classes, {"InterfaceTests", "EvaluationTests"}, "Assign new test classes to a parallel group")

    def test_matrix_keeps_all_original_suites_once_and_installs_the_needed_browsers(self):
        expected = {
            ("chromium", ("--ui-only",)),
            ("chromium", ("--test", "*EvaluationTests.*")),
            ("chromium", ("--cancellation-only",)),
            ("chromium", ("--results-only",)),
            *((browser, ("--compatibility-only",)) for browser in ("chromium", "firefox", "webkit")),
            ("chromium", ("--performance-only",)),
            ("chromium", ("--accessibility-only",)),
        }
        assigned = [name for row in suites.matrix()["include"] for name in suites.GROUPS[row["group"]]]
        actual = [(suites.SUITES[name][0], tuple(suites.SUITES[name][1])) for name in assigned]
        self.assertEqual(Counter(actual), Counter(expected))
        for row in suites.matrix()["include"]:
            required = {suites.SUITES[name][0] for name in suites.GROUPS[row["group"]]}
            self.assertEqual(set(row["browsers"].split()), required)

    def test_failure_does_not_skip_the_next_suite_or_pass_the_group(self):
        with patch.object(suites.subprocess, "run", side_effect=[
            subprocess.CompletedProcess([], 1), subprocess.CompletedProcess([], 0),
        ]) as run:
            self.assertEqual(suites.run_group("inputs-and-accessibility", Path("artifacts")), 1)
        self.assertEqual(run.call_count, 2)
        self.assertIn("--ui-only", run.call_args_list[0].args[0])
        self.assertIn("--accessibility-only", run.call_args_list[1].args[0])
        self.assertNotEqual(run.call_args_list[0].args[0][-1], run.call_args_list[1].args[0][-1])

    def test_missing_duplicate_or_unknown_suite_is_rejected(self):
        for groups in ({}, {"one": tuple(suites.SUITES) + ("inputs",)}, {"one": ("unknown",)}):
            with self.subTest(groups=groups), patch.object(suites, "GROUPS", groups):
                with self.assertRaises(ValueError):
                    suites.matrix()

    def test_aggregate_requires_success_and_rejects_missing_skipped_or_cancelled_jobs(self):
        successful = {name: {"result": "success"} for name in ("validate", "cancellation", "interface-suites")}
        self.assertEqual(suites.require_success(successful), 0)
        for name in successful:
            for result in ("failure", "skipped", "cancelled", None):
                with self.subTest(name=name, result=result):
                    needs = {key: dict(value) for key, value in successful.items()}
                    needs[name]["result"] = result
                    self.assertEqual(suites.require_success(needs), 1)
            self.assertEqual(suites.require_success({key: value for key, value in successful.items() if key != name}), 1)
