"""Public uploads must fail closed before parsing or preparing a backend."""

import ast
import base64
import importlib.util
import json
from pathlib import Path
import pickle
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import app
import csv_validation
import input_security
from input_security import MB, PICKLED_PARAM_KEY, install_backend_parameter_guard, parse_literal


class InputSecurityTests(unittest.TestCase):
    def setUp(self):
        version = next(version.id for version in app.BACKENDS.versions.values() if version.builtin)
        selected = patch.object(app.BACKENDS, "default_id", version)
        selected.start()
        self.addCleanup(selected.stop)
        temporary = tempfile.TemporaryDirectory(prefix="checkml-security-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.data = self.root / "database.csv"
        self.data.write_text("Name,Target_values,x1\n" + "".join(f"sample_{n},{n * .7},{n}\n" for n in range(80)), encoding="utf-8")
        self.params = self.root / "parameters.csv"

    def parameters(self, rows):
        pd.DataFrame(rows, columns=["param", "value"]).to_csv(self.params, index=False)
        return app._read_model_params_csv(str(self.params))

    def test_dataset_size_is_checked_before_opening_or_parsing(self):
        with self.data.open("r+b") as stream:
            stream.truncate(app.MAX_UPLOAD_BYTES + 1)
        with patch.object(Path, "open", side_effect=AssertionError("must not open")), patch.object(pd, "read_csv") as reader:
            with self.assertRaisesRegex(ValueError, "limit is 20 MB"):
                app._read_csv(self.data)
            reader.assert_not_called()

    def test_hyperparameter_size_is_checked_before_parsing(self):
        self.params.write_bytes(b"param,value\nmodel,Ridge\n")
        with self.params.open("r+b") as stream:
            stream.truncate(MB + 1)
        with patch.object(pd, "read_csv") as reader:
            with self.assertRaisesRegex(ValueError, "limit is 1 MB"):
                app._read_model_params_csv(str(self.params))
            reader.assert_not_called()

    def test_size_boundary_uses_the_same_decimal_bytes_as_the_uploader(self):
        # A small custom limit exercises the exact boundary without a 20 MB
        # dataframe. A comment field keeps this a well-formed three-column CSV.
        self.data.write_text("Name,y,x\na,1,2\n", encoding="utf-8")
        limit = self.data.stat().st_size
        csv_validation.read_csv_checked(self.data, max_upload_mb=limit / MB)
        with self.data.open("a", encoding="utf-8") as stream:
            stream.write("\n")
        with self.assertRaisesRegex(ValueError, "limit"):
            csv_validation.read_csv_checked(self.data, max_upload_mb=limit / MB)
        with patch.object(app.demo, "queue") as queue:
            app.launch_app()
            self.assertEqual(queue.return_value.launch.call_args.kwargs["max_file_size"], app.MAX_UPLOAD_BYTES)
        self.assertEqual(app.MAX_UPLOAD_BYTES, 20 * MB)

    def test_row_column_record_and_cell_limits_fail_before_pandas(self):
        cases = [
            ("Name,y,x\n" + "a,1,2\n" * 10_001, "10,000 entries"),
            (",".join(f"col{n}" for n in range(305)) + "\n", "total columns"),
            ("Name,y,x\n" + "a" * 32_769 + ",1,2\n", "character limit"),
            ("Name,y,x\n\"" + ("a\n" * 66_000) + '\",1,2\n', "record exceeds"),
            ("Name,y,x\n" + "\n" * 129 + "a,1,2\n", "blank records"),
            ("Name,y,x\na,1\n", "fewer or more fields"),
        ]
        for text, message in cases:
            with self.subTest(message=message), patch.object(pd, "read_csv") as reader:
                self.data.write_text(text, encoding="utf-8")
                with self.assertRaisesRegex(ValueError, message):
                    app._read_csv(self.data, preview_only=True)
                reader.assert_not_called()

    def test_last_row_is_checked_even_for_a_preview(self):
        self.data.write_text("Name,y,x\n" + "".join(f"a{n},{n},1\n" for n in range(101)) + "=1+1,102,1\n")
        with self.assertRaisesRegex(ValueError, "formula"):
            app._read_csv(self.data, preview_only=True)

    def test_binary_or_disguised_files_are_rejected_before_pandas(self):
        for payload in [b"PK\x03\x04", b"%PDF-1.7", b"\x1f\x8b", b"MZ\x00\x90", b"Name,y,x\na,1,2\x00\n", b"Name,y,x\na\x1b,1,2\n"]:
            with self.subTest(payload=payload), patch.object(pd, "read_csv") as reader:
                self.data.write_bytes(payload)
                with self.assertRaisesRegex(ValueError, "binary|compressed"):
                    app._read_csv(self.data)
                reader.assert_not_called()
        self.data.write_text("MZ,y,x\na,1,2\n")
        self.assertIn("MZ", app._read_csv(self.data).columns)

    def test_formula_payloads_block_both_csv_inputs(self):
        for value in ["=1+1", "+SUM(1,2)", "-SUM(1,2)", "@SUM(1,2)", " \t=1+1", "\ufeff=1+1", "\uff1d1+1"]:
            with self.subTest(value=value):
                pd.DataFrame([[value, 1, 2]], columns=["Name", "y", "x"]).to_csv(self.data, index=False)
                with self.assertRaisesRegex(ValueError, "formula"):
                    app._read_csv(self.data)
                with self.assertRaisesRegex(ValueError, "formula"):
                    self.parameters([("model", "Ridge"), ("alpha", value)])

    def test_negative_numbers_and_chemical_strings_are_preserved(self):
        frame = pd.DataFrame({"Name": ["compound_a", "compound_b"], "y": [-1.25, 2.5e-8],
                              "x": [-2.7e-12, 4], "SMILES": ["C[C@H](O)[NH3+]", "[Na+].[Cl-]"]})
        frame.to_csv(self.data, index=False)
        pd.testing.assert_frame_equal(frame, app._read_csv(self.data))
        self.data.write_text("Name,y,x\na,-1,+2.3e-4\n")
        self.assertAlmostEqual(app._read_csv(self.data).loc[0, "x"], .00023)

    def test_parameter_csv_rejects_reserved_markers_duplicates_and_unknown_names(self):
        cases = [
            ([("model", "MVL"), ("ignored", repr({PICKLED_PARAM_KEY: "AA=="}))], "pickled"),
            ([("model", "Ridge"), ("alpha", repr({"nested": [{PICKLED_PARAM_KEY: "AA=="}]}))], "pickled"),
            ([("model", "Ridge"), ("model", "MVL")], "Duplicate"),
            ([("model", "Ridge"), ("alpha", "1"), ("alpha", "2")], "Duplicate"),
            ([("model", "MVL"), ("alpha", "1")], "does not accept"),
            ([("model", "Ridge"), ("misspelled", "1")], "Unknown"),
            ([("model", "NotAnEstimator")], "compatible"),
            ([("model", "Ridge"), ("alpha", "float('1')")], "function calls"),
            ([("model", "Ridge"), ("alpha", "1e309")], "finite"),
        ]
        for rows, message in cases:
            with self.subTest(rows=rows), self.assertRaisesRegex(ValueError, message):
                self.parameters(rows)

    def test_parameter_literals_are_bounded_and_support_real_constructor_values(self):
        for value, expected in [("-1", -1), ("None", None), ("TRUE", True), ("squared_error", "squared_error"),
                                ("{0: 1, 1: 3}", {0: 1, 1: 3}), ("(8, 4)", (8, 4))]:
            self.assertEqual(parse_literal(value), expected)
        for value in ["[" * 30 + "0" + "]" * 30, "[" + "0," * 2050 + "]", "x" * 8193,
                      r"{'\x5f\x5frobert_pickled_param__': 'AA=='}"]:
            with self.subTest(value=value[:50]), self.assertRaises(ValueError):
                parse_literal(value)
        result = self.parameters([("model", "MLPRegressor"), ("hidden_layer_sizes", "(8, 4)")])
        self.assertEqual(result.iloc[1]["value"], "(8, 4)")

    def test_editable_table_cannot_override_the_model_or_inject_serialized_values(self):
        for rows in [[["model", "MVL", ""]], [["alpha", repr({PICKLED_PARAM_KEY: "AA=="}), ""]], [["unknown", "1", ""]]]:
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                app._picker_params_dataframe("Ridge", rows, "Regression")
        table = app._constructor_parameter_rows("Ridge", "Regression")
        next(row for row in table if row[0] == "alpha")[1] = ".5"
        result = app._picker_params_dataframe("Ridge", table, "Regression")
        self.assertEqual(list(result["param"]), ["model", "alpha"])

    def test_invalid_parameters_never_prepare_or_start_a_worker_even_via_api(self):
        self.params.write_text("param,value\nmodel,Ridge\nmodel,MVL\n")
        with patch.object(app.BACKENDS, "get") as backend, patch.object(app.subprocess, "Popen") as process:
            output = list(app.run_evaluate(str(self.data), "Target_values", "Name", None, "Regression", True,
                                          True, True, app.MODEL_SOURCE_CSV, None, None, str(self.params), None, "2.2.3"))
            self.assertIn("Duplicate", str(output))
            backend.assert_not_called()
            process.assert_not_called()

    def test_parameter_errors_block_input_check_until_corrected(self):
        self.params.write_text("param,value\nmodel,Ridge\nmodel,MVL\n")
        args = [str(self.data), "Target_values", "Name", None, "Regression", app.MODEL_SOURCE_CSV, True, True, True, str(self.params)]
        version = next(version.id for version in app.BACKENDS.versions.values() if version.builtin)
        status, button = app.validate_training_selection(*args, checkml_version=version)
        self.assertIn("Duplicate", status)
        self.assertIn('input-status-panel fail', status)
        self.assertFalse(button.interactive)
        self.params.write_text("param,value\nmodel,Ridge\nalpha,1\n")
        status, button = app.validate_training_selection(*args, checkml_version=version)
        self.assertIn('input-status-panel pass', status)
        self.assertTrue(button.interactive)

    def backend_helpers(self):
        # Use the installed scientific serializer, without importing plotting/PDF
        # dependencies. The fixture never evaluates or unpickles arbitrary code.
        path = Path(importlib.util.find_spec("robert").origin).with_name("utils.py")
        names = {"_is_json_native", "_to_builtin", "serialize_model_params", "_restore_numeric_keys", "deserialize_model_params"}
        tree = ast.parse(path.read_text(encoding="utf-8"))
        functions = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in names]
        self.assertEqual({node.name for node in functions}, names)
        namespace = {"json": json, "ast": ast, "np": np, "_PICKLED_PARAM_KEY": PICKLED_PARAM_KEY}
        exec(compile(ast.Module(body=functions, type_ignores=[]), str(path), "exec"), namespace)
        return SimpleNamespace(**namespace)

    def test_safe_worker_restoration_preserves_backend_serialized_literals(self):
        backend = self.backend_helpers()
        values = {"class_weight": {0: 1, 1: 3}, "hidden_layer_sizes": (8, 4), "alpha": .5, "solver": "auto", "warm_start": False}
        serialized = backend.serialize_model_params(values)
        install_backend_parameter_guard(backend)
        self.assertEqual(backend.deserialize_model_params(serialized), values)
        self.assertEqual(backend.deserialize_model_params('{"class_weight": {"0": 1, "1": 3}}'), {"class_weight": {0: 1, 1: 3}})

    def test_safe_worker_rejects_global_references_without_resolving_them(self):
        backend = self.backend_helpers()
        install_backend_parameter_guard(backend)
        # A reference to the harmless built-in len proves that even built-in
        # globals are forbidden. No executable payload or side effect is used.
        payload = base64.b64encode(pickle.dumps(len)).decode("ascii")
        with self.assertRaisesRegex(ValueError, "Executable objects"):
            backend.deserialize_model_params(json.dumps({"anything": {PICKLED_PARAM_KEY: payload}}))
        # Extension opcodes may consult pickle's global extension cache without
        # find_class. Reject those and huge memo indices before object loading.
        for contents in [b"\x80\x04\x82\x01.", b"\x80\x04Nr\xff\xff\xff\xff.", b"\x80\x04NQ."]:
            with self.subTest(contents=contents), patch.object(input_security, "_LiteralUnpickler") as loader:
                encoded = base64.b64encode(contents).decode("ascii")
                with self.assertRaises(ValueError):
                    backend.deserialize_model_params({"anything": {PICKLED_PARAM_KEY: encoded}})
                loader.assert_not_called()
        recursive = []
        recursive.append(recursive)
        for value in [recursive, b"binary"]:
            payload = base64.b64encode(pickle.dumps(value)).decode("ascii")
            with self.assertRaises(ValueError):
                backend.deserialize_model_params(json.dumps({"anything": {PICKLED_PARAM_KEY: payload}}))

    def test_worker_guard_fails_closed_for_an_unsupported_release(self):
        with self.assertRaisesRegex(ValueError, "safe public"):
            install_backend_parameter_guard(SimpleNamespace())
