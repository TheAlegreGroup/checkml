"""Chemistry metadata must not change the descriptor matrix or its row mapping."""

import ast

import pandas as pd
import pytest

from checkml._workflow import checkml, smiles_columns


@pytest.mark.parametrize("columns", [
    ["SMILES"], ["Smiles"], ["SMILES_reactant", "smiles_product", "sMiLeS_2"],
])
def test_smiles_columns_match_only_the_supported_format(tmp_path, columns):
    path = tmp_path / "chemistry.csv"
    pd.DataFrame(columns=["Name", "target", "x", *columns, "SMILES_", "not_SMILES_x"]).to_csv(path, index=False)
    assert smiles_columns(path) == columns


@pytest.mark.parametrize("with_partition", [False, True])
def test_preparation_preserves_smiles_and_excludes_them_from_the_model(tmp_path, monkeypatch, with_partition):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(checkml, "_run_workflow", lambda self, kwargs: None)
    data = pd.DataFrame({
        "Name": [f"molecule_{i}" for i in range(40)],
        "target": [i * .17 for i in range(40)],
        "x": [i * .3 + (i % 3) for i in range(40)],
        "Smiles": ["CCO"] * 40,
        "SMILES_reactant": ["CCN"] * 40,
        # Optional metadata need not be complete to evaluate numeric inputs.
        "smiles_product": [float("nan"), *(["CC=O"] * 39)],
    })
    if with_partition:
        data["Set"] = ["Training"] * 32 + ["Test"] * 8
    path = tmp_path / "chemistry.csv"
    data.to_csv(path, index=False)
    run = checkml(csv_name=str(path), names="Name", y="target", ml_workers=1)
    folder = tmp_path / "GENERATE" / "Best_model" / "No_PFI"
    parameters = pd.read_csv(folder / "MVL.csv").iloc[0]
    assert ast.literal_eval(parameters["X_descriptors"]) == ["x"]
    saved = pd.read_csv(folder / "MVL_db.csv").set_index("Name")
    pd.testing.assert_frame_equal(saved[data.columns.drop("Name")].sort_index().drop(columns=["Set"], errors="ignore"),
                                  data.set_index("Name").sort_index().drop(columns=["Set"], errors="ignore"))
    assert {"Name", "Smiles", "SMILES_reactant", "smiles_product"} <= set(run.args.ignore)
    if with_partition:
        assert "Set" in run.args.ignore
        assert set(saved.index[saved.Set.eq("Test")]) == set(data.Name.iloc[32:])


def test_smiles_headers_do_not_replace_required_name_and_target_roles(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(checkml, "_run_workflow", lambda self, kwargs: None)
    path = tmp_path / "roles.csv"
    pd.DataFrame({"Name": [f"row_{i}" for i in range(40)],
                  "SMILES_target": [i * .17 for i in range(40)],
                  "x": range(40), "Smiles": "CCO"}).to_csv(path, index=False)
    checkml(csv_name=str(path), names="Name", y="SMILES_target", ml_workers=1)
    folder = tmp_path / "GENERATE" / "Best_model" / "No_PFI"
    assert ast.literal_eval(pd.read_csv(folder / "MVL.csv").iloc[0]["X_descriptors"]) == ["x"]
