"""Model catalogs, defaults and checks belong to the selected runtime."""

from concurrent.futures import Future, ThreadPoolExecutor
import asyncio
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import app
from backend_versions import _installed_robert_version
import estimator_runtime as runtime


class Catalog:
    def __init__(self, default, exclusive):
        self.sklearn_version = "test-" + default
        self.models = {"Regression": {"Ridge": [["alpha", "", default]], exclusive: []},
                       "Classification": {"LogisticRegression": [["C", "", default]]}}
        self.validated = []

    def validate(self, problem, rows):
        self.validated.append((problem, rows))
        if ["alpha", "version_specific"] in [list(row) for row in rows] and self.sklearn_version == "test-1.0":
            raise ValueError("Invalid hyperparameters for Ridge: not supported by this runtime")

    def close(self):
        pass


class VersionedEstimatorTests(unittest.TestCase):
    def setUp(self):
        self.catalogs = {"2.2.0": Catalog("1.0", "OlderEstimator"),
                         "2.2.3": Catalog("2.0", "NewerEstimator")}
        self.ready = patch.object(app.ESTIMATOR_RUNTIMES, "ready", side_effect=self.catalogs.__getitem__)
        self.ready.start()
        self.addCleanup(self.ready.stop)
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.data = self.root / "database.csv"
        self.data.write_text("Name,y,x\n" + "".join(f"sample_{n},{n * .7},{n}\n" for n in range(80)))

    def test_selected_versions_supply_their_own_models_defaults_and_constraints(self):
        with patch.object(runtime, "local_catalog", side_effect=AssertionError("web runtime used")):
            for version, unique in (("2.2.0", "OlderEstimator"), ("2.2.3", "NewerEstimator")):
                names = app._estimator_names("Regression", version)
                self.assertIn(unique, names)
                self.assertEqual(len(names), 2)
                rows = app._constructor_parameter_rows("Ridge", "Regression", version)
                rows[0][1] = "version_specific"
                if version == "2.2.0":
                    with self.assertRaisesRegex(ValueError, "not supported"):
                        app._picker_params_dataframe("Ridge", rows, "Regression", version)
                else:
                    app._picker_params_dataframe("Ridge", rows, "Regression", version)
        self.assertTrue(all(catalog.validated for catalog in self.catalogs.values()))

    def test_a_table_from_another_version_is_rejected_even_for_the_same_model(self):
        rows = app._constructor_parameter_rows("Ridge", "Regression", "2.2.0")
        with self.assertRaisesRegex(ValueError, "does not match"):
            app._picker_params_dataframe("Ridge", rows, "Regression", "2.2.3")

    def test_upload_and_execution_preflight_use_the_selected_version(self):
        params = self.root / "parameters.csv"
        params.write_text("param,value\nmodel,Ridge\nalpha,version_specific\n")
        for version, expected in (("2.2.0", False), ("2.2.3", True)):
            status, button = app.validate_training_selection(
                str(self.data), "y", "Name", None, "Regression", app.MODEL_SOURCE_CSV,
                True, True, True, str(params), checkml_version=version,
            )
            self.assertEqual(button.constructor_args["interactive"], expected, status)
        rows = app._constructor_parameter_rows("Ridge", "Regression", "2.2.0")
        rows[0][1] = "version_specific"
        with patch.object(app.subprocess, "Popen") as process, patch.object(app.BACKENDS, "prepare") as prepare:
            output = list(app.run_evaluate(str(self.data), "y", "Name", None, "Regression", True,
                                          True, True, app.MODEL_SOURCE_PICKER, "Ridge", rows,
                                          None, None, "2.2.0"))
            self.assertIn("not supported by this runtime", str(output))
            process.assert_not_called()
            prepare.assert_not_called()

    def test_loading_and_a_stale_schema_marker_never_pass_input_validation(self):
        rows = app._constructor_parameter_rows("Ridge", "Regression", "2.2.3")
        selection = ["y", "Name", None, "Regression", app.MODEL_SOURCE_PICKER,
                     True, True, True, "Ridge", {"data": rows}, "2.2.3", ""]
        for key in ("", '["2.2.0","Regression","Ridge"]'):
            selection[-1] = key
            self.assertFalse(app.validate_training_snapshot("pending", str(self.data), None, selection)["valid"])
        selection[-1] = '["2.2.3","Regression","Ridge"]'
        self.assertTrue(app.validate_training_snapshot("ready", str(self.data), None, selection)["valid"])

    def test_metadata_preserves_only_overrides_from_the_same_runtime_and_model(self):
        def prepared(version):
            future = Future()
            future.set_result(self.catalogs[version])
            return future
        selection = {"request": "current", "version": "2.2.3", "problem": "Regression",
                     "source": app.MODEL_SOURCE_PICKER, "model": "Ridge", "table": {"data": [["alpha", ".5", "2.0"]]},
                     "appliedKey": '["2.2.0","Regression","Ridge"]'}
        with patch.object(app.ESTIMATOR_RUNTIMES, "prepare", side_effect=prepared):
            result = app.load_model_settings(selection)
            self.assertEqual(result["rows"], [["alpha", "", "2.0"]])
            self.assertIn("2.2.3", result["message"])
            self.assertIn("test-2.0", result["message"])
            selection["appliedKey"] = result["key"]
            self.assertEqual(app.load_model_settings(selection)["rows"][0][1], ".5")

    def test_catalog_failure_has_a_visible_message_and_no_fallback_defaults(self):
        future = Future()
        future.set_exception(RuntimeError("installation failed"))
        with patch.object(app.ESTIMATOR_RUNTIMES, "prepare", return_value=future):
            result = app.load_model_settings({"request": "failed", "source": app.MODEL_SOURCE_PICKER,
                                              "version": "2.2.3", "problem": "Regression"})
        self.assertTrue(result["error"])
        self.assertNotIn("rows", result)
        self.assertNotIn("key", result)
        self.assertIn("disabled", result["message"])

    def test_scope_requests_do_not_preprocess_mutable_dropdown_choices(self):
        result = app.dataset_scope_result("scope", str(self.data), {
            "request": "scope", "selection": ["y", "Name", None, "Regression"],
        })
        self.assertEqual(result["request"], "scope")
        self.assertEqual(len(result["controls"]), 6)
        self.assertIn("80 datapoints", result["controls"][4])
        for checkbox in result["controls"][1::2]:
            self.assertFalse(checkbox["value"])
        # A request invalidated by Clear does no CSV work and cannot republish
        # confirmation panels belonging to the previous upload.
        with patch.object(app, "_read_csv", side_effect=AssertionError("obsolete CSV read")):
            self.assertEqual(app.dataset_scope_result("cleared", str(self.data), {
                "request": "scope", "selection": ["y", "Name", None, "Regression"],
            }), {"request": None})


class ProbeTests(unittest.TestCase):
    def test_disconnect_does_not_cancel_preparation_shared_with_another_session(self):
        future = Future()

        async def disconnect():
            with patch.object(app.ESTIMATOR_RUNTIMES, "prepare", return_value=future):
                task = asyncio.create_task(app.load_model_settings_event({
                    "request": "cancelled", "version": "2.2.3", "source": app.MODEL_SOURCE_PICKER,
                }))
                await asyncio.sleep(0)
                task.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await task
                self.assertFalse(future.cancelled())
                future.set_result(Catalog("2.0", "NewerEstimator"))
                await asyncio.sleep(0)

        asyncio.run(disconnect())

    def test_real_probe_uses_its_python_and_survives_invalid_parameter_requests(self):
        backend = SimpleNamespace(id=_installed_robert_version(), python_executable=Path(sys.executable))
        probe = runtime.RemoteCatalog(backend)
        self.addCleanup(probe.close)
        from sklearn.linear_model import Ridge
        self.assertEqual(probe.models["Regression"]["Ridge"], runtime.parameter_rows(Ridge))
        process = probe._process.pid
        probe.validate("Regression", [["model", "Ridge"], ["alpha", ".5"]])
        with self.assertRaisesRegex(ValueError, "Invalid hyperparameters"):
            probe.validate("Regression", [["model", "Ridge"], ["alpha", "-1"]])
        probe.validate("Classification", [["model", "LogisticRegression"], ["C", "1"]])
        with self.assertRaisesRegex(ValueError, "compatible"):
            probe.validate("Classification", [["model", "Ridge"]])
        with self.assertRaises(ValueError):
            probe.validate("Regression", [["model", "Ridge"], ["alpha", "__import__('os').getcwd()"]])
        self.assertEqual(probe._process.pid, process)
        self.assertTrue(probe.alive)

    def test_a_mismatched_runtime_fails_closed(self):
        with self.assertRaisesRegex(ValueError, "does not match"):
            runtime.RemoteCatalog(SimpleNamespace(id="0.0.0", python_executable=Path(sys.executable)))

    def test_preparation_is_shared_and_failed_loads_do_not_loop_installation(self):
        installed = Future()
        backend = SimpleNamespace(id="2.2.3", label="CheckML 2.2.3", builtin=True)
        manager = runtime.EstimatorRuntimes(SimpleNamespace(get=lambda version: backend, prepare=lambda version: installed))
        self.addCleanup(manager.close)
        with ThreadPoolExecutor(max_workers=8) as pool:
            futures = list(pool.map(manager.prepare, [backend.id] * 16))
        self.assertTrue(all(future is futures[0] for future in futures))
        with self.assertRaisesRegex(ValueError, "loading"):
            # Use a non-native backend while preparation remains unfinished.
            backend.builtin = False
            manager.ready(backend.id)
        installed.set_exception(RuntimeError("offline"))
        with self.assertRaisesRegex(RuntimeError, "offline"):
            futures[0].result(timeout=5)
        self.assertIs(manager.prepare(backend.id), futures[0])
        with self.assertRaisesRegex(ValueError, "unavailable"):
            manager.ready(backend.id)


if __name__ == "__main__":
    unittest.main()
