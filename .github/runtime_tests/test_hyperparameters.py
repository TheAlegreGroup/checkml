"""Overrides fail before backend preparation; table metadata stays authoritative."""

from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import app
from estimator_runtime import estimators


class HyperparameterTests(unittest.TestCase):
    def setUp(self):
        self.version = next(version.id for version in app.BACKENDS.versions.values() if version.builtin)
        selected = patch.object(app.BACKENDS, "default_id", self.version)
        selected.start()
        self.addCleanup(selected.stop)
        temporary = tempfile.TemporaryDirectory(prefix="checkml-parameters-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.data = self.root / "database.csv"
        self.data.write_text("Name,y,x\n" + "".join(f"sample_{n},{n * .7},{n}\n" for n in range(80)))

    def table(self, model="Ridge", **overrides):
        rows = app._constructor_parameter_rows(model, "Regression")
        for row in rows:
            row[1] = overrides.get(row[0], "")
        return rows

    def test_only_override_column_is_editable_in_initial_table(self):
        initial = next(component for component in app.demo.config["components"]
                       if component["props"].get("elem_id") == "model-parameters-table")
        for props in (initial["props"],):
            self.assertEqual(props["static_columns"], [0, 2])
            self.assertEqual(props["row_count"][1], "fixed")
            self.assertEqual(list(props["column_count"]), [3, "fixed"])

    def test_blank_overrides_use_constructor_defaults_without_serializing_them(self):
        result = app._picker_params_dataframe("Ridge", self.table(), "Regression")
        self.assertEqual(result.to_dict("records"), [{"param": "model", "value": "Ridge"}])

    def test_simultaneous_regression_and_classification_checks_keep_a_complete_catalog(self):
        estimators.cache_clear()
        with ThreadPoolExecutor(max_workers=8) as pool:
            problems = ["Regression", "Classification"] * 8
            names = list(pool.map(app._estimator_names, problems))
        for problem, choices in zip(problems, names):
            self.assertIn("LogisticRegression" if problem == "Classification" else "Ridge", choices)

    def test_typed_overrides_are_validated_without_fitting(self):
        from sklearn.linear_model import Ridge
        with patch.object(Ridge, "fit", side_effect=AssertionError("must not fit")):
            table = self.table(alpha=".5", solver="'lsqr'", max_iter="100")
            result = app._picker_params_dataframe("Ridge", table, "Regression")
        self.assertEqual(dict(result.itertuples(index=False, name=None)),
                         {"model": "Ridge", "alpha": ".5", "solver": "'lsqr'", "max_iter": "100"})

    def test_changed_names_defaults_or_shape_and_stale_estimator_tables_are_rejected(self):
        original = self.table(alpha=".5")
        changed_name = deepcopy(original)
        changed_name[0][0] = "solver"
        changed_default = deepcopy(original)
        changed_default[0][2] = "99"
        for table in (changed_name, changed_default, original[:-1], original + [original[0]],
                      [row[:2] for row in original], None, [], self.table("Lasso")):
            with self.subTest(table=table), self.assertRaisesRegex(ValueError, "does not match"):
                app._picker_params_dataframe("Ridge", table, "Regression")

    def test_invalid_types_ranges_and_options_block_both_parameter_sources(self):
        for name, value in (("alpha", "-1"), ("alpha", "wrong"), ("max_iter", "0"), ("solver", "misspelled")):
            with self.subTest(name=name, value=value):
                with self.assertRaisesRegex(ValueError, "Invalid hyperparameters"):
                    app._picker_params_dataframe("Ridge", self.table(**{name: value}), "Regression")
                params = self.root / "parameters.csv"
                params.write_text(f"param,value\nmodel,Ridge\n{name},{value}\n")
                with self.assertRaisesRegex(ValueError, "Invalid hyperparameters"):
                    app._read_model_params_csv(str(params))

    def test_quoted_model_names_fail_before_backend_model_lookup(self):
        for name in ("'Ridge'", '"Ridge"', "'MVL'"):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "without quotes"):
                app._validate_model_params(pd.DataFrame([["model", name]], columns=["param", "value"]), "Regression")

    def test_validation_responses_keep_their_own_request_identity(self):
        args = [str(self.data), "y", "Name", None, "Regression", app.MODEL_SOURCE_PICKER,
                True, True, True, None, "Ridge"]
        failed = app.validate_training_request("older", *args, self.table(alpha="-1"))
        passed = app.validate_training_request("latest", *args, self.table(alpha=".5"))
        self.assertEqual((failed["request"], failed["valid"]), ("older", False))
        self.assertIn("alpha", failed["status"])
        self.assertEqual((passed["request"], passed["valid"]), ("latest", True))
        cleared = app.validate_training_request("cleared", None, *args[1:], self.table())
        self.assertIsNone(cleared["status"])
        self.assertFalse(cleared["valid"])

    def test_validation_runs_inside_a_real_gradio_event_context(self):
        # Gradio constructs component updates without their usual attributes
        # inside callbacks. Exercise that path as well as direct Python calls.
        from gradio.context import LocalContext
        token = LocalContext.in_event_listener.set(True)
        try:
            result = app.validate_training_request(
                "event", str(self.data), "y", "Name", None, "Regression", app.MODEL_SOURCE_PICKER,
                True, True, True, None, "Ridge", self.table(alpha=".5"),
            )
        finally:
            LocalContext.in_event_listener.reset(token)
        self.assertTrue(result["valid"])

    def test_client_snapshot_preserves_overrides_and_uses_server_file_inputs(self):
        selection = ["y", "Name", None, "Regression", app.MODEL_SOURCE_PICKER,
                     True, True, True, "Ridge", {"headers": ["Parameter", "Your value (optional)", "Default if blank"],
                                               "data": self.table(alpha=".5"), "metadata": None}]
        result = app.validate_training_snapshot("snapshot", str(self.data), None, selection)
        self.assertTrue(result["valid"])
        selection[-1]["data"] = self.table(alpha="-1")
        self.assertFalse(app.validate_training_snapshot("changed", str(self.data), None, selection)["valid"])

    def test_captured_selections_must_still_use_supported_problem_types_and_sources(self):
        for problem, source in (("unknown", app.MODEL_SOURCE_DEFAULT), ("Regression", "unknown"), ("Regression", None)):
            with self.subTest(problem=problem, source=source):
                result = app.validate_training_snapshot(
                    "invalid", str(self.data), None,
                    ["y", "Name", None, problem, source, True, True, True, "Ridge", self.table()],
                )
                self.assertFalse(result["valid"])
                self.assertIn("Select", result["status"])

    def test_bypassing_the_button_cannot_start_a_worker_with_invalid_overrides(self):
        with patch.object(app.BACKENDS, "prepare") as backend, patch.object(app.subprocess, "Popen") as process:
            output = list(app.run_evaluate(str(self.data), "y", "Name", None, "Regression", True,
                                          True, True, app.MODEL_SOURCE_PICKER, "Ridge",
                                          self.table(alpha="-1"), None, None, self.version))
            self.assertIn("Invalid hyperparameters", str(output))
            backend.assert_not_called()
            process.assert_not_called()


if __name__ == "__main__":
    unittest.main()
