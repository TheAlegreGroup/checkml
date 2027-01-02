"""CHECKML's results object: the scores, sub-scores, CV-Test diagnostic and warnings of the PDF,
read in Python right after the run and saved as CHECKML/checkml_results.json."""

import json
import os
from dataclasses import fields
from pathlib import Path

import pandas as pd
import pytest

from robert._internal import checkml_results as CR
from checkml._workflow import checkml

path_main = os.getcwd()
path_tests = Path(__file__).resolve().parent

CV_TEST_CHECKS = ["Interpolation (1-6)", "Extrapolation to higher y values (1)",
                  "Extrapolation to lower y values (2)", "Descriptor-space extrapolation (3)"]
INTERPOLATION = [name for name, _ in CR.INTERPOLATION_SUBSCORES]
BOUNDARY = [name for name, _ in CR.BOUNDARY_SUBSCORES]


@pytest.fixture(scope="module")
def regression_run(tmp_path_factory):
    folder = tmp_path_factory.mktemp("checkml_reg")
    df = pd.concat([pd.read_csv(path_tests / f) for f in ("CheckML_train.csv", "CheckML_valid.csv")])
    df.drop(columns="Set").to_csv(folder / "data.csv", index=False)
    old = os.getcwd()
    os.chdir(folder)
    try:
        r = checkml(csv_name="data.csv", names="Name", y="Target_values")
        saved = json.loads(Path("CHECKML/checkml_results.json").read_text(encoding="utf-8"))
    finally:
        os.chdir(old)
    return r, saved, folder


def test_the_results_are_on_the_object_and_in_the_json(regression_run):
    r, saved, folder = regression_run
    main = saved["No PFI"]
    assert saved["schema_version"] == CR.SCHEMA_VERSION
    assert main["model_type"] == "reg" and main["model"] == "MVL" and main["robert_version"]
    assert r.score_interpolation == main["score_interpolation"]
    assert r.score_boundary == main["score_boundary"]
    for score in (r.score_interpolation, r.score_boundary):
        assert 0 <= score <= 10 and round(score, 1) == score
    assert r.subscores.flawed <= 0   # a penalty
    assert (folder / r.pdf).exists()   # relative to the run's folder (or absolute)


def test_every_stored_value_is_the_same_in_the_json(regression_run):
    """Every field of the results object (scores, sub-scores, CV-Test rows, warnings, the raw
    values REPORT computed) is written to the JSON unchanged."""
    r, saved, _ = regression_run
    for name, result in r.results.items():
        assert result.to_dict() == saved[name]
        stored = set(saved[name])
        assert stored == {f.name for f in fields(CR.CheckMLResults)}
        assert set(saved[name]["subscores"]) == {f.name for f in fields(CR.Subscores)}
        assert set(saved[name]["warnings"]) == {"severe", "moderate"}
        assert saved[name]["raw"]   # REPORT's values, without the suffix
        assert not any(k.endswith(("_No_PFI", "_PFI")) for k in saved[name]["raw"])


def test_the_four_cv_test_checks_are_stored(regression_run):
    """Interpolation, high y values, low y values and leverage (descriptor space), as in the
    PDF's CV-Test Split Diagnostic."""
    r, saved, _ = regression_run
    assert [row["check"] for row in r.cv_test] == CV_TEST_CHECKS
    assert [row["check"] for row in saved["No PFI"]["cv_test"]] == CV_TEST_CHECKS
    for row in r.cv_test:
        assert set(row) == {"check", "status", "difference_pct"}
        assert row["status"] in {"Pass", "Unclear", "Warning", "N/A"}
        assert (row["difference_pct"] is None) == (row["status"] == "N/A")


def test_the_interpolation_subscores_sum_to_the_interpolation_score(regression_run):
    r, saved, _ = regression_run
    s = r.subscores
    parts = [getattr(s, name) for name in INTERPOLATION]
    assert None not in parts
    for name in INTERPOLATION:
        assert name in saved["No PFI"]["subscores"]
    # the PDF's Section A: the six items added, never below 0
    assert max(sum(parts), 0) == pytest.approx(r.score_interpolation, abs=0.15)


def test_the_boundary_subscores_sum_to_the_boundary_score(regression_run):
    r, _, _ = regression_run
    parts = [getattr(r.subscores, name) for name in BOUNDARY]
    assert None not in parts
    assert max(sum(parts), 0) == pytest.approx(r.score_boundary, abs=0.15)


def test_severe_and_moderate_warnings_are_stored(regression_run):
    r, saved, _ = regression_run
    for kind in ("severe", "moderate"):
        assert isinstance(getattr(r.warnings, kind), list)
        assert getattr(r.warnings, kind) == saved["No PFI"]["warnings"][kind]


def _built(pred_type="reg", **extra):
    """REPORT's dictionaries, made up, with every value build() reads."""
    suffix = "No_PFI"
    keys = [k for _, k in CR.INTERPOLATION_SUBSCORES + CR.BOUNDARY_SUBSCORES if k]
    keys += ["diff_scaled_rmse_score", "diff_mcc_score"]
    data = {f"{k}_{suffix}": 1.04 for k in keys}
    data.update({f"interp_score_{suffix}": 7.26, f"extrap_score_{suffix}": 5.04,
                 f"rmse_full_{suffix}": 1.0, f"mcc_full_{suffix}": 0.5,
                 f"full_cv_diff_cv_{suffix}": 10.0, f"full_cv_diff_high_{suffix}": 20.0,
                 f"full_cv_diff_low_{suffix}": 40.0, f"full_cv_diff_ad_{suffix}": float("nan")})
    data.update({f"{k}_{suffix}": v for k, v in extra.items()})
    warnings = {f"severe_warnings_{suffix}": ["Severe one"],
                f"moderate_warnings_{suffix}": ["Moderate one", "Moderate two"]}
    return CR.build(data, warnings, suffix, pred_type, model="MVL", pdf="x.pdf",
                    robert_version="2.2.3")


def test_build_keeps_moderate_warnings_and_every_field():
    r = _built()
    assert r.warnings.severe == ["Severe one"]
    assert r.warnings.moderate == ["Moderate one", "Moderate two"]
    assert r.score_interpolation == 7.3 and r.score_boundary == 5.0
    assert all(getattr(r.subscores, f.name) == 1.0 for f in fields(CR.Subscores))
    assert [(row["check"], row["status"], row["difference_pct"]) for row in r.cv_test] == [
        ("Interpolation (1-6)", "Pass", 10.0), ("Extrapolation to higher y values (1)", "Unclear", 20.0),
        ("Extrapolation to lower y values (2)", "Warning", 40.0), ("Descriptor-space extrapolation (3)", "N/A", None)]
    assert r.model == "MVL" and r.pdf == "x.pdf" and r.robert_version == "2.2.3"
    assert r.raw["interp_score"] == 7.26 and r.raw["full_cv_diff_ad"] is None   # NaN -> None
    json.dumps(r.to_dict())   # JSON-ready


def test_build_for_classification_has_no_boundary_score():
    r = _built("clas")
    assert r.score_boundary is None
    assert r.subscores.cv_vs_test == 1.0   # diff_mcc_score
    assert all(getattr(r.subscores, name) is None for name in BOUNDARY)
    assert [row["check"] for row in r.cv_test] == ["Interpolation (1-6)"]


def test_build_without_a_score():
    r = _built(score_available=False, score_unavailable_reason="user_set")
    assert r.score_available is False and r.score_unavailable_reason == "user_set"
    assert r.score_interpolation is None and r.score_boundary is None


def test_a_user_defined_split_keeps_scores_with_calibration_notice(tmp_path, monkeypatch):
    df = pd.concat([pd.read_csv(path_tests / f) for f in ("CheckML_train.csv", "CheckML_valid.csv")])
    df["Set"] = ["Test" if i % 5 == 0 else "Training" for i in range(len(df))]
    df.to_csv(tmp_path / "data.csv", index=False)
    monkeypatch.chdir(tmp_path)
    r = checkml(csv_name="data.csv", names="Name", y="Target_values")
    assert r.score_available is True
    assert r.score_interpolation is not None and r.score_boundary is not None
    assert r.results["No PFI"].score_unavailable_reason is None
    assert r.results["No PFI"].raw['user_defined_set'] is True
    assert r.results["No PFI"].raw['score_calibrated'] is False
