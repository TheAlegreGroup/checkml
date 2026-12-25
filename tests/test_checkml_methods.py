"""Word methods preserve results and distinguish selection history from evaluation."""

import csv
from pathlib import Path

from docx import Document
import pytest

from checkml.methods_report import (
    find_curation, load_evaluation_artifacts, record_curation, write_methods_report,
)


def contents(path):
    document = Document(path)
    return "\n".join([paragraph.text for paragraph in document.paragraphs] +
                     [" | ".join(cell.text for cell in row.cells)
                      for table in document.tables for row in table.rows])


def save_csv(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def test_word_report_contains_disclosure_and_exact_recorded_results(tmp_path):
    pdf = tmp_path / "CheckML_report.pdf"
    result = {
        "model_type": "reg", "model": "MVL", "robert_version": "2.3.0",
        "score_interpolation": 8.8, "score_boundary": 6.7,
        "subscores": {"cv": 1.8, "flawed": -2, "leverage": 1.3},
        "cv_test": [
            {"check": "Interpolation", "status": "Pass", "difference_pct": 5.9},
            {"check": "Extrapol. high y values", "status": "Unclear", "difference_pct": 20.0},
            {"check": "Extrapol. low y values", "status": "Warning", "difference_pct": None},
            {"check": "Extrapol. descriptor-space", "status": "N/A", "difference_pct": None},
        ],
        "warnings": {"severe": ["Exact severe warning"],
                     "moderate": ["Exact moderate warning one", "Exact moderate warning two"]},
    }
    destination = write_methods_report(pdf, result=result,
        metadata={"entry_count": 37, "cv_count": 29, "test_count": 8},
        parameters={"y": "Target", "names": "Name", "X_descriptors": "['x1', 'x2']",
                    "seed": "7", "kfold": "5", "repeat_kfolds": "10", "split": "EVEN"})
    assert destination == tmp_path / "CheckML_report_methods.docx"
    text = contents(destination)
    headings = [p.text for p in Document(destination).paragraphs if p.style.name == 'Heading 1']
    assert [heading.split('. ', 1)[0] for heading in headings] == ['1', '2', '3', '4', '5']
    feature_start = text.index("1. Feature generation and selection")
    tuning_start = text.index("2. Model hyperparameter tuning")
    availability_start = text.index("3. Dataset and report availability")
    methods_start = text.index("4. Evaluation methods")
    results_start = text.index("5. Evaluation results")
    assert feature_start < tuning_start < availability_start < methods_start < results_start
    assert "Data used for feature selection:" in text[feature_start:tuning_start]
    assert "hyperparameter search:" not in text[feature_start:tuning_start]
    assert "Model choice and hyperparameter search:" in text[tuning_start:availability_start]
    assert "Data used for hyperparameter tuning:" in text[tuning_start:availability_start]
    assert "if no tuning, write 'Not applicable'" in text[tuning_start:availability_start]
    assert "Independent evidence (test set):" not in text
    assert ("Initial feature pool: [COMPLETE: source/software used to generate the descriptors "
            "and its version, generation settings, and initial number of features]") in text
    assert "Interpretation and leakage limitation." not in text
    assert "Repartitioning the same dataset does not undo earlier leakage" not in text
    assert "Interpolation | 8.8 / 10.0" in text
    assert "Boundary robustness (extrapolation) | 6.7 / 10.0" in text
    assert "CV predictions | 1.8 | 2.0" in text
    assert "Model vs flawed models (penalty) | -2.0 | 0.0" in text
    assert "Exact severe warning" in text
    assert "Severe warnings (1)" in text and "Moderate warnings (2)" in text
    assert [p.text for p in Document(destination).paragraphs if p.style.name == 'List Bullet'] == [
        'Exact severe warning', 'Exact moderate warning one', 'Exact moderate warning two']
    assert "CV-Test Split Diagnostic" in text
    assert "Interpolation | Pass | 5.9%" in text
    assert "Extrapol. high y values | Unclear | 20.0%" in text
    assert "Extrapol. low y values | Warning | unbounded" in text
    assert "Extrapol. descriptor-space | N/A | N/A" in text
    assert "Final descriptors: x1, x2" in text
    assert "CV repetitions | 10" in text and "Random seed | 7" in text
    assert "Recorded ROBERT curation" not in text
    assert "3. Dataset and report availability" in text
    assert "where the exact CSV used in CheckML is stored" in text
    assert "where the resulting PDF report is stored" in text
    assert "submission portal" not in text
    assert text.count("provide an ESI file name") == 2
    document = Document(destination)
    from docx.enum.text import WD_COLOR_INDEX
    author_headings = [p for p in document.paragraphs if p.style.name == 'Heading 1'
                       and p.text.endswith('— authors complete')]
    assert len(author_headings) == 3
    for heading in author_headings:
        assert heading.runs[-1].text == '— authors complete'
        assert heading.runs[-1].font.highlight_color == WD_COLOR_INDEX.YELLOW
    placeholders = [p for p in document.paragraphs if '[COMPLETE:' in p.text]
    assert len(placeholders) > 1
    for paragraph in placeholders:
        highlighted = [run.text for run in paragraph.runs
                       if run.font.highlight_color == WD_COLOR_INDEX.YELLOW]
        assert highlighted == ['COMPLETE:']
    for name in ('Normal', 'Title', 'Heading 1', 'Heading 2', 'Heading 3'):
        assert str(document.styles[name].font.color.rgb) == '000000'
    for table in document.tables:
        assert table.style.name == 'Table Grid'
        spacer = table._tbl.getnext()
        assert spacer.tag.endswith('}p') and not ''.join(spacer.itertext()).strip()


@pytest.mark.parametrize("kind", ["reg", "clas"])
def test_unavailable_scores_are_not_zero_and_classification_has_no_boundary_table(tmp_path, kind):
    path = write_methods_report(tmp_path / "result.pdf", result={
        "model_type": kind, "score_interpolation": None, "score_boundary": None,
        "score_unavailable_reason": "user_set", "subscores": {"cv": 1.4},
    })
    text = contents(path)
    assert "Interpolation | N/A / 10.0" in text
    assert "Score availability limitation: user_set" in text
    assert ("Boundary robustness / extrapolation subscores" in text) == (kind == "reg")
    assert ("Not applicable (classification)" in text) == (kind == "clas")
    assert "No severe warnings recorded." in text and "No moderate warnings recorded." in text
    diagnostic = next(table for table in Document(path).tables
                      if len(table.columns) == 3 and 'difference vs. full-data CV' in table.cell(0, 2).text)
    assert len(diagnostic.rows) == (2 if kind == 'clas' else 5)


def test_curation_provenance_matches_selected_data_and_refuses_changed_artifacts(tmp_path):
    folder = tmp_path / "CURATE"
    source = folder / "data_CURATE.csv"
    rows = [{"Name": "a", "y": "1", "x": "2", "unused": "4", "Set": "Training"},
            {"Name": "b", "y": "3", "x": "4", "unused": "6", "Set": "Test"}]
    save_csv(source, rows)
    record = record_curation(folder, version="2.3.0", initial_count=500,
        training_count=1, test_count=1, options={"rfecv_filter": True, "kfold": 5,
        "repeat_kfolds": 10, "RFECV/PFI stage triggered": True})
    evaluated = tmp_path / "final.csv"
    save_csv(evaluated, [{k: row[k] for k in ("Name", "y", "x")} for row in reversed(rows)])
    assert find_curation(evaluated, ["Name", "y", "x"], [folder]) == record
    path = write_methods_report(tmp_path / "result.pdf", metadata={"curation": record})
    text = contents(path)
    assert "ROBERT 2.3.0 processed an initial pool of 500" in text
    assert "Initial feature pool: [COMPLETE:" not in text
    assert "10-times repeated 5-fold cross-validation (10×5-fold CV)" in text
    assert "distinct from CheckML's subsequent evaluation CV" in text
    # A pandas round trip can change the last binary floating-point digit.
    final_rows = [{k: row[k] for k in ("Name", "y", "x")} for row in rows]
    final_rows[0]["x"] = "2.0000000000000004"
    save_csv(evaluated, final_rows)
    assert find_curation(evaluated, ["Name", "y", "x"], [folder]) == record
    final_rows[0]["x"] = "20"
    save_csv(evaluated, final_rows)
    assert find_curation(evaluated, ["Name", "y", "x"], [folder]) is None
    final_rows[0]["x"] = "2"
    save_csv(evaluated, final_rows)
    # A curation manifest alone is never treated as proof of matching history.
    rows[0]["x"] = "99"
    save_csv(source, rows)
    assert find_curation(evaluated, ["Name", "y", "x"], [folder]) is None


def test_evaluation_settings_and_partition_counts_come_from_saved_model_artifacts(tmp_path):
    folder = tmp_path / "GENERATE" / "Best_model" / "No_PFI"
    save_csv(folder / "MVL.csv", [{"model": "MVL", "names": "Name", "y": "y",
        "X_descriptors": "['x']", "kfold": "3", "repeat_kfolds": "2", "seed": "17"}])
    save_csv(folder / "MVL_db.csv", [{"Name": "a", "y": "1", "x": "2", "Set": "Training"},
                                     {"Name": "b", "y": "3", "x": "4", "Set": "Test"}])
    metadata, parameters = load_evaluation_artifacts(tmp_path)
    assert metadata == {"entry_count": 2, "cv_count": 1, "test_count": 1}
    assert parameters["kfold"] == "3" and parameters["seed"] == "17"
    text = contents(write_methods_report(tmp_path / "result.pdf", metadata=metadata, parameters=parameters))
    assert "CV folds | 3" in text and "CV repetitions | 2" in text


def test_methods_rollback_restores_previous_docx_and_removes_incomplete_new_files(tmp_path):
    from robert._internal._output import preserve_outputs
    old = tmp_path / 'CheckML_report_No_PFI_methods.docx'
    incomplete = tmp_path / 'CheckML_report_PFI_methods.docx'
    old.write_bytes(b'previous report')
    with pytest.raises(RuntimeError, match='incomplete'):
        with preserve_outputs(tmp_path):
            old.write_bytes(b'overwritten')
            incomplete.write_bytes(b'incomplete report')
            raise RuntimeError('incomplete')
    assert old.read_bytes() == b'previous report'
    assert not incomplete.exists()
