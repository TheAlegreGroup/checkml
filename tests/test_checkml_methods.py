"""Word methods preserve results and distinguish selection history from evaluation."""

import csv
import json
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
        "raw": {"r2_cv": .81, "r2_test": .78},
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
    assert [heading.split('. ', 1)[0] for heading in headings] == [
        '1', '2', '3', '4', '5', '6', '7']
    feature_start = text.index("1. Feature generation and selection")
    tuning_start = text.index("2. Model hyperparameter tuning")
    availability_start = text.index("5. Dataset and report availability")
    methods_start = text.index("6. Evaluation methods")
    results_start = text.index("7. Evaluation results")
    assert feature_start < tuning_start < availability_start < methods_start < results_start
    assert tuning_start < text.index('CV-Test Split Diagnostic') < text.index('Warnings —') < availability_start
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
    assert "Interpolation (1-6): Recorded status: Pass. CV RMSE difference vs. full-data CV: 5.9%." in text
    assert "Extrapolation to higher y values (1): Recorded status: Unclear. CV RMSE difference vs. full-data CV: 20.0%." in text
    assert "Extrapolation to lower y values (2): Recorded status: Warning. CV RMSE difference vs. full-data CV: unbounded." in text
    assert "Descriptor-space extrapolation (3): Recorded status: N/A. CV RMSE difference vs. full-data CV: N/A." in text
    assert 'Q² (CV) | 0.81' in text and 'R² (CV)' not in text
    assert 'R² (test) | 0.78' in text
    assert "Final descriptors: x1, x2" in text
    assert "CV repetitions | 10" in text and "Random seed | 7" in text
    assert "Recorded ROBERT curation" not in text
    assert "5. Dataset and report availability" in text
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
    recorded_headings = [p for p in document.paragraphs if p.style.name == 'Heading 1'
                         and p.text.endswith('— recorded automatically')]
    assert len(recorded_headings) == 1
    for heading in recorded_headings:
        assert heading.runs[-1].text == '— recorded automatically'
        assert heading.runs[-1].font.highlight_color == WD_COLOR_INDEX.YELLOW
    mixed_suffix = '\u2014 recorded automatically, authors complete when needed'
    mixed_headings = [p for p in document.paragraphs if p.style.name == 'Heading 1'
                      and p.text.endswith(mixed_suffix)]
    assert [p.text for p in mixed_headings] == [
        '3. CV-Test Split Diagnostic \u2014 comparison with full-data CV ' + mixed_suffix,
        '4. Warnings ' + mixed_suffix,
        '6. Evaluation methods ' + mixed_suffix,
    ]
    for heading in mixed_headings:
        assert heading.runs[-1].text == mixed_suffix
        assert heading.runs[-1].font.highlight_color == WD_COLOR_INDEX.YELLOW
    for index, paragraph in enumerate(document.paragraphs):
        if paragraph.style.name == 'List Bullet':
            prompt = document.paragraphs[index + 1]
            assert '[COMPLETE: state whether you have examined this warning' in prompt.text
            assert 'intended use of your model' in prompt.text
        if 'Recorded status:' in paragraph.text:
            assert paragraph.runs[0].bold
            if 'Unclear' in paragraph.text or 'Warning' in paragraph.text:
                prompt = document.paragraphs[index + 1]
                assert '[COMPLETE: state whether you intend to use the sub-scores' in prompt.text
                assert 'individually assessed each' in prompt.text
            if 'status: Pass.' in paragraph.text:
                assert 'reliable according to this diagnostic' in paragraph.text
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
    diagnostics = [p for p in Document(path).paragraphs if 'Recorded status:' in p.text]
    assert len(diagnostics) == (1 if kind == 'clas' else 4)
    assert all('Recorded status: N/A.' in p.text for p in diagnostics)
    assert ('MCC difference' in text) == (kind == 'clas')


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
    assert "Initial feature pool: [COMPLETE:" in text
    assert text.index('Initial feature pool: [COMPLETE:') < text.index('Recorded ROBERT curation:')
    assert 'Final feature selection: [COMPLETE:' not in text
    assert 'Data used for feature selection: [COMPLETE:' not in text
    assert "10-times repeated 5-fold cross-validation (10×5-fold CV)" in text
    assert "distinct from CheckML's subsequent evaluation CV" in text
    assert '1. Feature generation and selection — recorded automatically' in text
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
    assert '2. Model hyperparameter tuning — authors complete' in text


@pytest.mark.parametrize('status', ['Pass', 'Passed', 'Unclear', 'Warning'])
def test_current_diagnostic_labels_preserve_recorded_status_and_difference(tmp_path, status):
    text = contents(write_methods_report(tmp_path / 'result.pdf', result={
        'cv_test': [{'check': 'Interpolation (1-6)', 'status': status, 'difference_pct': 23.4}]}))
    assert f'Interpolation (1-6): Recorded status: {status}. CV RMSE difference vs. full-data CV: 23.4%.' in text
    assert ('corresponding sub-scores are reliable' in text) == (status in ('Pass', 'Passed'))
    assert ('individually assessed each of these sub-scores' in text) == (status in ('Unclear', 'Warning'))


@pytest.mark.parametrize('variant', ['No_PFI', 'PFI'])
def test_generation_history_uses_saved_development_settings(tmp_path, variant):
    from types import SimpleNamespace
    from robert._internal._provenance import generation_record
    from robert._internal.argument_parser import set_options
    owner = SimpleNamespace(args=set_options(dict(model=['RF', 'MVL'], seed=17, kfold=3,
                                                 repeat_kfolds=2, init_points=4, n_iter=6)))
    generation = generation_record(owner, 'RF', {'y_train': range(29), 'y_test': range(8)})
    generation['evaluations'] = 10
    folder = tmp_path / 'GENERATE' / 'All_models' / variant / 'RF'
    parameters_path = folder / ('RF_PFI.csv' if variant == 'PFI' else 'RF.csv')
    save_csv(parameters_path, [{'model': 'RF', 'params': '{"max_depth": 7}', 'error_type': 'rmse',
                               'kfold': 5, 'repeat_kfolds': 10, 'seed': 0,
                               'generation': json.dumps(generation)}])
    metadata, parameters = load_evaluation_artifacts(tmp_path, parameters_path=parameters_path)
    text = contents(write_methods_report(tmp_path / 'RF.pdf', metadata=metadata, parameters=parameters))
    assert '2. Model hyperparameter tuning — recorded automatically' in text
    assert 'Bayesian optimization initialized by Latin hypercube sampling' in text
    assert 'RF, MVL' in text
    assert 'Initial Latin hypercube points (configured) | 4' in text
    assert 'Bayesian iterations (configured) | 6' in text
    assert 'Search evaluations (recorded) | 10' in text
    assert 'Search seed | 17' in text
    assert 'Development CV folds | 3' in text and 'Development CV repetitions | 2' in text
    assert 'CV folds | 5' in text and 'CV repetitions | 10' in text
    assert 'Training/CV entries used for tuning | 29' in text
    assert 'max_depth' in text and 'upper: 20' in text
    assert 'Recorded selected hyperparameters: {max_depth: 7}' in text
    assert 'Model choice and hyperparameter search: [COMPLETE:' not in text
    assert 'Model choice and hyperparameter search: Recorded ROBERT GENERATE:' in text
    assert 'Data used for hyperparameter tuning: The search used' in text
    assert 'Additional model selection or tuning' not in text
    for label in ('Model choice and hyperparameter search: ', 'Data used for hyperparameter tuning: '):
        paragraph = next(p for p in Document(tmp_path / 'RF_methods.docx').paragraphs if p.text.startswith(label))
        assert paragraph.runs[0].text == label and paragraph.runs[0].bold


@pytest.mark.parametrize('strategy,expected', [
    ('EVEN', 'EVEN response-distributed split'), ('STRATIFIED', 'STRATIFIED split'),
    ('USER_SET', 'a supplied Set column'), ('NO_HOLDOUT', 'no held-out test partition')])
def test_curate_fields_are_completed_and_identify_the_actual_partition(tmp_path, strategy, expected):
    curation = dict(robert_version='2.4.0', initial_descriptor_count=12,
                    training_count=80, test_count=20,
                    options=dict(split='EVEN', partition_strategy=strategy, seed=17, kfold=5,
                                 repeat_kfolds=10, corr_filter_x=True, thres_x=.7,
                                 rfecv_filter=True, error_type='rmse',
                                 **{'RFECV/PFI stage triggered': True}),
                    selection={'RF': dict(method='RFECV', descriptor_count=2, descriptor_limit=27)})
    path = write_methods_report(tmp_path / 'RF.pdf', metadata={'curation': curation},
                                parameters=dict(model='RF', X_descriptors="['x1', 'x2']"))
    document = Document(path)
    text = contents(path)
    assert expected in text
    assert 'recorded CURATE random seed was 17' in text
    assert 'Initial feature pool: [COMPLETE:' in text
    assert text.index('Initial feature pool:') < text.index('Final feature selection:')
    assert text.index('Final feature selection:') < text.index('Recorded ROBERT curation:')
    assert text.index('Recorded ROBERT curation:') < text.index('Data used for feature selection:')
    assert 'Final feature selection: [COMPLETE:' not in text
    assert 'Data used for feature selection: [COMPLETE:' not in text
    assert 'RFECV selected features using rmse scoring' in text
    assert 'final evaluated model used 2 descriptors: x1, x2' in text
    for label in ('Final feature selection: ', 'Data used for feature selection: '):
        paragraph = next(p for p in document.paragraphs if p.text.startswith(label))
        assert paragraph.runs[0].text == label and paragraph.runs[0].bold


def test_aqme_provenance_completes_initial_pool_and_records_the_actual_commands(tmp_path):
    from robert._internal._provenance import record_feature_generation, find_feature_generation
    csv = tmp_path / 'AQME-ROBERT_interpret_input.csv'
    csv.write_text('code_name,SMILES,target,HOMO\na,CO,1,-2\n')
    origin = record_feature_generation(csv, version='2.1.0', commands=[
        ['python', '-m', 'aqme', '--qdescp', '--input', 'AQME_indiv.csv', '--program', 'xtb', '--sample', '7']],
        workflow_command=['robert', '--aqme', '--csv_name', 'input.csv', '--y', 'target'],
        options={'descriptor_level': 'interpret'})
    assert find_feature_generation(csv) == origin
    curate_dir = tmp_path / 'CURATE'
    save_csv(curate_dir / 'input_CURATE.csv', [{'code_name': 'a', 'target': 1, 'HOMO': -2}])
    curation = record_curation(curate_dir, version='2.4.0', options={'split': 'EVEN'},
                              initial_count=12, training_count=80, test_count=20,
                              feature_generation=origin)
    text = contents(write_methods_report(tmp_path / 'result.pdf', metadata={'curation': curation}))
    assert 'Initial feature pool: AQME v2.1.0 was used to generate descriptors from SMILES' in text
    assert 'Initial feature pool: [COMPLETE:' not in text
    assert '--aqme --csv_name input.csv --y target' in text
    assert '--sample 7' in text and '--program xtb' in text
    assert text.index('Initial feature pool:') < text.index('Final feature selection:')
    assert text.index('Final feature selection:') < text.index('Recorded ROBERT curation:')
    assert text.index('Recorded ROBERT curation:') < text.index('Data used for feature selection:')
    csv.write_text(csv.read_text().replace('-2', '-20'))
    assert find_feature_generation(csv) is None


def test_legacy_generate_history_does_not_label_standalone_checkml_as_tuning(tmp_path):
    folder = tmp_path / 'GENERATE/Best_model/No_PFI'
    save_csv(folder / 'MVL.csv', [{'model': 'MVL', 'kfold': 3, 'repeat_kfolds': 2, 'seed': 17}])
    save_csv(folder / 'MVL_db.csv', [{'x': 1, 'Set': 'Training'}, {'x': 2, 'Set': 'Test'}])
    (tmp_path / 'GENERATE/GENERATE_data.dat').write_text('legacy GENERATE output')
    metadata, _ = load_evaluation_artifacts(tmp_path)
    assert metadata['generation']['training_count'] == 1
    (tmp_path / 'CHECKML').mkdir()
    (tmp_path / 'CHECKML/CHECKML_data.dat').write_text('standalone assessment')
    metadata, _ = load_evaluation_artifacts(tmp_path)
    assert 'generation' not in metadata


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


def test_full_workflow_emits_a_matching_methods_document_for_all_eight_pdfs(tmp_path, monkeypatch):
    import numpy as np
    import pandas as pd
    from robert.curate import curate
    from robert.generate import generate
    from robert.verify import verify
    from robert.predict import predict
    from checkml.report import report

    monkeypatch.chdir(tmp_path)
    rng = np.random.default_rng(42)
    x = rng.normal(size=(30, 3))
    frame = pd.DataFrame(x, columns=['x1', 'x2', 'x3'])
    frame['target'] = 3 * x[:, 0] + x[:, 1] + rng.normal(0, .1, len(x))
    frame['Name'] = [f'entry-{i}' for i in range(len(x))]
    frame.to_csv('input.csv', index=False)
    options = dict(csv_name='input.csv', y='target', names='Name', ignore=['Name'],
                   model=['RF', 'GB', 'NN', 'MVL'], auto_type=False,
                   kfold=3, repeat_kfolds=1, init_points=1, n_iter=0, pfi_epochs=1,
                   all_models=True, ml_workers=1, rfecv_filter=False, mvl_search=False,
                   mvl_candidates=False, screening_controls=False, nn_control=False)
    curate(**options)
    curated = next(Path('CURATE').glob('*_CURATE.csv'))
    options['csv_name'] = str(curated)
    generate(**options)
    verify(**options)
    predict(**options)
    report(**options)
    pdfs = sorted(Path('REPORT_models').glob('*.pdf'))
    assert len(pdfs) == 8
    assert len(list(Path('REPORT_models').glob('*_methods.docx'))) == 8
    for pdf in [*pdfs, *Path('.').glob('*.pdf')]:
        document = pdf.with_name(pdf.stem + '_methods.docx')
        assert document.is_file()
        text = contents(document)
        assert f'Companion PDF | {pdf.name}' in text
        assert '1. Feature generation and selection — recorded automatically' in text
        assert '2. Model hyperparameter tuning — recorded automatically' in text
        assert 'Initial feature pool: [COMPLETE:' in text
        assert 'Final feature selection: [COMPLETE:' not in text
        assert 'Data used for feature selection: [COMPLETE:' not in text
        assert 'EVEN response-distributed split' in text
        assert 'Additional model selection or tuning' not in text
        assert 'Development CV folds | 3' in text
        assert 'Search seed | 0' in text
        expected_model = pdf.stem.removeprefix('CheckML_report_').split('_')[0]
        assert f'The development search for {expected_model} used' in text
        if expected_model == 'MVL':
            assert 'fixed ordinary least squares (no hyperparameter tuning)' in text
        else:
            assert 'Bayesian optimization initialized by Latin hypercube sampling' in text
