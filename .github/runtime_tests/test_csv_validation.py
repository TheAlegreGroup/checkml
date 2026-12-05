"""CSV failures must block the UI and backend without repairing user data."""

import csv
import io
import subprocess
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import app
from csv_validation import CV_FOLDS, SEED, TEST_FRACTION, header_issues, identifier_issues, protocol_issues


def frame(rows=80, *, classification=False):
    return pd.DataFrame({
        "Name": [f"sample_{n}" for n in range(rows)],
        "Target_values": [n % 2 if classification else n * .7 for n in range(rows)],
        "x1": [n + .1 for n in range(rows)],
    })


class CsvValidationTests(unittest.TestCase):
    def test_cold_classification_validation_and_estimator_discovery_are_safe_together(self):
        code = """
from concurrent.futures import ThreadPoolExecutor
import threading
import pandas as pd
from csv_validation import protocol_issues
from estimator_runtime import local_catalog
data = pd.DataFrame({'Name': [f'row_{i}' for i in range(80)], 'Target': [i % 2 for i in range(80)], 'x': range(80)})
start = threading.Barrier(8)
def request(index):
    start.wait(timeout=20)
    if index % 2:
        assert protocol_issues(data, 'Target', 'Name', 'Classification') == []
    else:
        catalog = local_catalog()
        assert 'LogisticRegression' in catalog.models['Classification']
        assert 'Ridge' in catalog.models['Regression']
with ThreadPoolExecutor(max_workers=8) as pool:
    list(pool.map(request, range(8)))
print('Concurrent cold-start requests passed')
"""
        result = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True,
                                text=True, encoding="utf-8", timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("Concurrent cold-start requests passed", result.stdout)

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="checkml-csv-test-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def read(self, text, encoding="utf-8-sig"):
        path = self.root / "database.csv"
        path.write_text(text, encoding=encoding, newline="")
        return app._read_csv(path)

    def issues(self, dataframe, problem="Regression"):
        return app._dataset_validation_issues(dataframe, "Target_values", "Name", None, problem)[1]

    def test_preflight_constants_match_the_published_backend(self):
        from robert.argument_parser import var_dict
        self.assertEqual(CV_FOLDS, var_dict["kfold"])
        self.assertEqual(SEED, var_dict["seed"])
        self.assertEqual(TEST_FRACTION, var_dict["test_set"])

    def test_original_duplicate_and_blank_headers_are_rejected(self):
        for header, message in [
            ("Name,Target_values,x1,x1", "Duplicate column headers"),
            ("Name,Target_values,x1, x1", "Duplicate column headers"),
            ("Name,Target_values,,x1", "blank column header"),
            (",,", "blank column header"),
            ("Name,Target_values,x1,Set,set", "more than one Set"),
            (" Name,Target_values,x1", "whitespace"),
        ]:
            with self.subTest(header=header):
                count = len(next(csv.reader([header])))
                with self.assertRaisesRegex(ValueError, message):
                    self.read(header + "\n" + ",".join("1" for _ in range(count)) + "\n")

    def test_direct_dataframes_cannot_bypass_duplicate_header_validation(self):
        data = frame()
        data.columns = ["Name", "Target_values", "Name"]
        self.assertIn("Duplicate", " ".join(self.issues(data)))

    def test_valid_delimiters_bom_quoting_and_multiline_fields_are_preserved(self):
        data = frame()
        data.loc[0, "Name"] = 'compound, "quoted"; tab\tline\nsecond'
        for delimiter in [",", ";", "\t", "|"]:
            with self.subTest(delimiter=delimiter):
                read = self.read(data.to_csv(index=False, sep=delimiter))
                pd.testing.assert_frame_equal(data, read)
                self.assertEqual(self.issues(read), [])
        pd.testing.assert_frame_equal(data, self.read("\n   \n" + data.to_csv(index=False)))

    def test_latin1_character_after_the_header_sample_is_supported(self):
        data = frame(3000)
        data["Name"] = [f"compound_{n}_with_a_long_name" for n in range(len(data))]
        data.loc[2999, "Name"] = "café"
        read = self.read(data.to_csv(index=False), encoding="latin-1")
        self.assertEqual(read.iloc[-1]["Name"], "café")

    def test_rows_with_implicit_index_fields_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "more fields"):
            self.read("Name,Target_values,x1\na,1,2,3\nb,2,3,4\n")

    def test_duplicate_and_ambiguous_ids_block_input_check(self):
        for identifiers in [["a", "a"], ["a", " a "], ["1", "01"], ["1", "1.0"], ["1", "1e0"]]:
            with self.subTest(identifiers=identifiers):
                data = frame()
                data.loc[:1, "Name"] = identifiers
                self.assertIn("ambiguous Name/ID", " ".join(self.issues(data)))
                self.assertEqual(list(data.loc[:1, "Name"]), identifiers)

    def test_missing_and_padded_ids_block_input_check(self):
        for identifier, expected in [(None, "missing value"), (" ", "missing value"), (" padded", "whitespace")]:
            with self.subTest(identifier=identifier):
                data = frame()
                data.loc[0, "Name"] = identifier
                self.assertIn(expected, " ".join(self.issues(data)))

    def test_unique_ids_do_not_drop_replicate_measurements(self):
        data = frame()
        data.loc[1, ["Target_values", "x1"]] = data.loc[0, ["Target_values", "x1"]]
        before = data.copy(deep=True)
        self.assertEqual(self.issues(data), [])
        self.assertEqual(identifier_issues(pd.Series(["A", "a", "10", "11"])), [])
        pd.testing.assert_frame_equal(data, before)

    def test_classification_needs_two_classes_and_enough_examples(self):
        for labels, expected in [([0] * 80, "at least two"), ([0] * 79 + [1], "insufficient data"),
                                 ([0] * 6 + [1] * 6, "training/CV partition")]:
            with self.subTest(expected=expected):
                data = frame(len(labels), classification=True)
                data["Target_values"] = labels
                self.assertIn(expected.lower(), " ".join(self.issues(data, "Classification")).lower())
        self.assertEqual(self.issues(frame(14, classification=True), "Classification"), [])

    def test_class_labels_and_infinite_targets_must_be_unambiguous(self):
        data = frame(classification=True)
        data["Target_values"] = ["active" if n % 2 else " inactive" for n in range(len(data))]
        self.assertIn("whitespace", " ".join(self.issues(data, "Classification")))
        data["Target_values"] = [float("inf") if n % 2 else 1 for n in range(len(data))]
        self.assertIn("infinite", " ".join(self.issues(data, "Classification")))

    def test_regression_needs_variable_target_and_enough_training_rows(self):
        self.assertIn("too few", " ".join(self.issues(frame(8))))
        self.assertEqual(self.issues(frame(9)), [])
        data = frame()
        data["Target_values"] = 1.
        self.assertIn("constant", " ".join(self.issues(data)))
        data.loc[79, "Target_values"] = 2.
        self.assertIn("automatic even split", " ".join(self.issues(data)))
        data["Target_values"] = [0] * 40 + [1] * 40
        self.assertEqual(self.issues(data), [])

    def test_unusable_manual_partitions_block_input_check(self):
        for labels, expected in [(["Test"] * 80, "non-Test"),
                                 (["Training"] * 4 + ["Test"] * 76, "non-Test"),
                                 (["Training"] * 79 + ["Test"], "two test rows")]:
            with self.subTest(expected=expected):
                data = frame()
                data["Set"] = labels
                self.assertIn(expected, " ".join(self.issues(data)))

    def test_classification_partitions_need_all_classes_with_enough_training_rows(self):
        data = frame(classification=True)
        data["Set"] = ["Training" if n % 2 else "Test" for n in range(len(data))]
        issues = " ".join(self.issues(data, "Classification"))
        self.assertIn("training/CV partition", issues)
        self.assertIn("test partition", issues)
        data["Set"] = ["Training"] * 64 + ["Test"] * 16
        self.assertEqual(self.issues(data, "Classification"), [])

    def test_partition_aliases_and_the_documented_no_test_fallback_are_valid(self):
        for column in ["Set", "set", "SET"]:
            data = frame()
            data[column] = ["Training"] * 64 + [" test "] * 16
            self.assertEqual(self.issues(data), [])
            data[column] = "Training"
            self.assertEqual(self.issues(data), [])

    def test_confirmations_and_direct_execution_cannot_override_invalid_csv(self):
        invalid = frame()
        invalid.loc[1, "Name"] = invalid.loc[0, "Name"]
        path = self.root / "invalid.csv"
        invalid.to_csv(path, index=False)
        status, button = app.validate_training_selection(str(path), "Target_values", "Name", None, "Regression",
                                                         app.MODEL_SOURCE_DEFAULT, True, True, True)
        self.assertIn('input-status-panel fail', status)
        self.assertNotIn('input-status-panel pass', status)
        self.assertFalse(button.interactive)
        jobs = self.root / "jobs"
        jobs.mkdir()
        with patch.object(app, "JOB_ROOT", jobs), patch.object(app.subprocess, "Popen") as launch, patch.object(app.BACKENDS, "get") as backend:
            result = list(app.run_evaluate(str(path), "Target_values", "Name", None, "Regression", True, True, True,
                                          app.MODEL_SOURCE_DEFAULT, None, None, None, None))[-1]
        self.assertIn("CSV failed the input checks", result[0])
        launch.assert_not_called()
        backend.assert_not_called()
        self.assertEqual(list(jobs.glob("job_*")), [])

    def test_rejected_csv_keeps_its_file_error_when_a_captured_request_has_empty_roles(self):
        path = self.root / "duplicate_headers.csv"
        path.write_text("Name,y,x,x\na,1,2,3\n", encoding="utf-8")
        for target, names in ((None, None), ("y", None), ("y", "y")):
            with self.subTest(target=target, names=names):
                result = app.validate_training_snapshot(
                    "late-upload-validation", str(path), None,
                    [target, names, None, "Regression", app.MODEL_SOURCE_DEFAULT,
                     False, False, False, None, [], app.BACKENDS.default_id, ""],
                )
                self.assertFalse(result["valid"])
                self.assertIn("Duplicate column headers", result["status"])
                self.assertNotIn("CSV is loaded", result["status"])

    def test_replacing_invalid_csv_with_corrected_data_restores_validation(self):
        data = frame()
        path = self.root / "corrected.csv"
        data.loc[1, "Name"] = data.loc[0, "Name"]
        data.to_csv(path, index=False)
        self.assertIn('input-status-panel fail', app.inspect_training_csv(str(path))[4])
        data.loc[1, "Name"] = "sample_1"
        data.to_csv(path, index=False)
        self.assertIn('input-status-panel pass', app.inspect_training_csv(str(path))[4])
