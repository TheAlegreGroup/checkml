"""Check notebook/CLI orchestration independently of the scientific calculations."""

import importlib.util
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest


@pytest.fixture
def workflow(monkeypatch, tmp_path):
    """Load the real entry points with lightweight calculation stand-ins."""
    import robert._internal.reproducibility

    # Runtime controls have their own real-library tests; this fixture isolates dispatch.
    monkeypatch.setattr(robert._internal.reproducibility, "reproducible", lambda function: function)
    calls = []
    root = Path(__file__).resolve().parents[1]
    monkeypatch.chdir(tmp_path)

    def add_module(name, **attributes):
        module = ModuleType(name)
        module.__dict__.update(attributes)
        monkeypatch.setitem(sys.modules, name, module)
        return module

    add_module("pandas")
    utils = add_module("robert.utils")
    for name in (
        "load_variables", "finish_print", "load_database", "prepare_sets",
        "check_clas_problem", "resolve_sklearn_estimator", "model_adjust_params",
        "_csv_row_numbers_txt", "serialize_model_params", "parse_param_value",
        "command_line_args", "missing_inputs",
    ):
        setattr(utils, name, lambda *args, **kwargs: None)
    add_module("robert.generate_utils", set_sets=lambda *args: None)

    def stage(name):
        def run(**kwargs):
            snapshot = dict(kwargs)
            snapshot["ignore"] = list(kwargs["ignore"])
            calls.append((name, snapshot))
        return run

    for name in ("curate", "generate", "verify", "predict", "aqme"):
        add_module(f"robert.{name}", **{name: stage(name)})
    add_module("checkml.report", report=stage("report"))

    def load(name, filename):
        import robert
        folder = Path(robert.__file__).parent if name.startswith("robert.") else root / "src" / "checkml"
        spec = importlib.util.spec_from_file_location(name, folder / filename)
        module = importlib.util.module_from_spec(spec)
        monkeypatch.setitem(sys.modules, name, module)
        spec.loader.exec_module(module)
        return module

    checkml_module = load("checkml._workflow", "_workflow.py")

    def prepare(self, **kwargs):
        calls.append(("prepare", dict(kwargs)))
        # Simulate normalized input names and metadata exclusions from preparation.
        self.args = SimpleNamespace(
            csv_name="example.csv", names="Name", y="Target_values",
            type=kwargs.get("type", "reg"), ignore=["Name", "smiles"],
            destination=Path("CHECKML"), log=object(),
        )
        kwargs.get("ignore", []).append("Name")

    monkeypatch.setattr(checkml_module.checkml, "_prepare", prepare)
    return SimpleNamespace(checkml=checkml_module.checkml, calls=calls, load=load, prepare=prepare)


@pytest.mark.parametrize("model_source", [None, "model_params", "model_obj", "model_file"])
@pytest.mark.parametrize("problem_type", ["reg", "clas"])
def test_one_notebook_call_runs_analyses_and_report(workflow, monkeypatch, model_source, problem_type):
    notebook_argv = ["ipykernel_launcher", "-f", "kernel.json"]
    monkeypatch.setattr(sys, "argv", notebook_argv)
    ignored = []
    kwargs = dict(csv_name="example", names="Name", y="Target_values", type=problem_type,
                  ignore=ignored, seed=7, repeat_kfolds=3, debug_report=True)
    if model_source:
        kwargs[model_source] = object() if model_source == "model_obj" else "model_input"

    workflow.checkml(**kwargs)

    assert [name for name, _ in workflow.calls] == ["prepare", "curate", "verify", "predict", "report"]
    for name, options in workflow.calls[1:]:
        assert options["checkml"] is True
        assert options["csv_name"] == "example.csv"
        assert options["names"] == "Name" and options["y"] == "Target_values"
        assert options["type"] == problem_type
        assert options["seed"] == 7 and options["repeat_kfolds"] == 3
        assert options["debug_report"] is True
        assert options["ignore"] == (["Name", "smiles"] if name == "curate" else ["Name", "smiles", "Set"])
        assert "log" not in options and "destination" not in options
        if model_source:
            assert options[model_source] is kwargs[model_source]
    assert ignored == []
    assert sys.argv is notebook_argv


@pytest.mark.parametrize("entry_point", ["module", "console", "shortcut"])
def test_cli_uses_the_same_workflow_once(workflow, monkeypatch, entry_point):
    from robert._internal.argument_parser import set_options
    args = set_options(dict(checkml=True, csv_name="example.csv", names="Name", y="Target_values",
                            ignore=[], model_params="rf_params.csv"))
    cli = workflow.load("robert.robert", "robert.py")
    monkeypatch.setattr(cli, "command_line_args", lambda *unused: args)

    if entry_point == "module":
        cli.main()
    elif entry_point == "console":
        assert cli.cli() == 0
    else:
        from robert.gui_easyrob.checkml_launcher import main

        main(["--csv_name", "example.csv", "--names", "Name", "--y", "Target_values",
              "--model_params", "rf_params.csv"])

    assert [name for name, _ in workflow.calls] == ["prepare", "curate", "verify", "predict", "report"]
    for _, options in workflow.calls:
        assert options["command_line"] is True
        assert options["model_params"] == "rf_params.csv"


def test_invalid_input_stops_before_downstream_analyses(workflow, monkeypatch):
    def reject_input(self, **kwargs):
        raise ValueError("Invalid dataset")

    monkeypatch.setattr(workflow.checkml, "_prepare", reject_input)
    with pytest.raises(ValueError, match="Invalid dataset"):
        workflow.checkml(csv_name="invalid.csv")
    assert workflow.calls == []



def test_python_csv_test_is_forwarded_to_all_evaluation_stages(workflow):
    workflow.checkml(csv_name='example.csv', csv_test='new_data.csv', names='Name', y='Target_values')
    assert [name for name, _ in workflow.calls] == ['prepare', 'curate', 'verify', 'predict', 'report']
    for _, options in workflow.calls:
        assert options['csv_test'] == 'new_data.csv'
