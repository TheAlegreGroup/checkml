"""Undefined metrics cannot earn points, produce tiers, or win rankings."""

import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from robert import generate_utils
from checkml import report_utils
from robert import utils
from robert._internal._errors import RobertError
from robert._internal.checkml_results import build
from robert._internal.checkml_score import checkml_score_tier
from checkml.report import report


@pytest.mark.parametrize('value', [np.nan, np.inf, -np.inf, None])
@pytest.mark.parametrize('scorer', [
    lambda x: report_utils.score_rmse_mcc('reg', x),
    lambda x: report_utils.score_rmse_mcc('clas', x),
    report_utils.calc_penalty_r2, report_utils.calc_penalty_crossing,
    report_utils.calc_spearman_score, report_utils.spearman_ratio_penalty,
    report_utils.score_mcc_difference, report_utils.half_spearman_penalty,
])
def test_nonfinite_inputs_remain_unavailable(value, scorer):
    assert np.isnan(scorer(value))
    assert checkml_score_tier(value) == 'UNKNOWN'


def _logs(kind, bad='nan', suffix='No PFI'):
    marker = '(No PFI)' if suffix == 'No PFI' else 'with PFI filter'
    metrics = (f'R2 = {bad}, MAE = 1, RMSE = 1' if kind == 'reg'
               else f'Accur. = .9, F1 score = .9, MCC = {bad}')
    good = 'R2 = .9, MAE = 1, RMSE = 1' if kind == 'reg' else 'Accur. = .9, F1 score = .9, MCC = .8'
    return {'VERIFY': [], 'PREDICT': [
        f'------- {marker} -------\n', '   - Model: MVL\n',
        '   o  Summary of results MVL_No_PFI:\n',
        '      -  Points CV (train+valid.):Test = 16:4\n',
        '      -  Proportion CV (train+valid.):Test = 80:20\n',
        '      -  Number of descriptors = 2\n',
        '      -  Proportion (train+valid.) points:descriptors = 16:2\n',
        f'      -  10x 5-fold CV : {metrics}\n',
        f'      -  Test : {good}\n',
        '      -  Average SD in test set = .1\n' if kind == 'reg' else f'      -  Train fit (in-fold) : {good}\n',
        '      -  y range of dataset (train+valid.) = 0 to 10, total 10\n',
        f'      -  Train fit (in-fold) : {good}\n',
        '      -  Average SD in train+validation (out-of-fold) = .1\n',
        '      -  RMSE coefficient of variation (10 repeats) = 10\n' if kind == 'reg' else
        '      -  MCC coefficient of variation (10 repeats) = 10\n',
    ]}


@pytest.mark.parametrize('kind', ['reg', 'clas'])
@pytest.mark.parametrize('bad', ['nan', 'inf', '-inf'])
@pytest.mark.parametrize('suffix', ['No PFI', 'PFI'])
def test_actual_dat_metrics_propagate_unavailable_to_results_and_json(kind, bad, suffix):
    scores = report_utils.calc_score(_logs(kind, bad, suffix), suffix, kind, {})
    assert scores[f'score_available_{suffix}'] is False
    assert scores[f'score_unavailable_reason_{suffix}'] == 'nonfinite_metrics'
    assert 'r2_cv' in scores[f'unavailable_metrics_{suffix}']
    assert scores[f'interp_score_{suffix}'] is None
    result = build(scores, {}, suffix, kind)
    assert not result.score_available
    assert result.score_interpolation is None
    assert result.subscores.cv is None
    payload = json.dumps(result.to_dict(), allow_nan=False)
    assert json.loads(payload)['raw']['r2_cv'] is None


@pytest.mark.parametrize('kind', ['reg', 'clas'])
def test_report_renders_unavailable_score_and_badges(tmp_path, monkeypatch, kind):
    monkeypatch.chdir(tmp_path)
    logs = _logs(kind)
    (tmp_path / 'PREDICT').mkdir()
    (tmp_path / 'PREDICT/PREDICT_data.dat').write_text(''.join(logs['PREDICT']))
    renderer = report.__new__(report)
    renderer.args = SimpleNamespace(path_icons=Path(report_utils.__file__).parent / 'report')
    renderer.model_suffix = ''
    renderer.spacing_PFI = ''
    html, panels, scores = renderer.print_score(logs, kind, 'No PFI', 'No_PFI')
    assert 'Score not available' in html
    assert 'nonfinite or undefined' in html
    assert 'Cumulative score' in panels and 'N/A' in panels
    assert 'aria-label="Score not available"' in panels
    assert 'score_gray_' not in html
    label, image = report_utils.score_badge_2(renderer, scores, 'No PFI', np.nan)
    assert 'N/A' in label and 'aria-label="Score not available"' in image


@pytest.mark.parametrize('bad', [np.nan, np.inf, -np.inf, None])
def test_nonfinite_axes_cannot_win_score_rankings(bad):
    renderer = report.__new__(report)
    candidates = [('bad', bad, 10., 0., 0.), ('valid', 5., 5., 1., 1.)]
    assert renderer._pick_best_model(candidates, 1, 2, 3)[0] == 'valid'
    assert renderer._pick_best_overall(candidates)[0] == 'valid'
    assert renderer._pick_best_model(candidates[:1], 1, 2, 3) is None
    # With no complete candidate, a valid boundary score can still select a
    # report. The unavailable interpolation axis never participates in ranking.
    assert renderer._pick_best_overall(candidates[:1])[0] == 'bad'
    assert renderer._pick_best_overall([('unavailable', bad, bad, 0., 0.)]) is None


@pytest.mark.parametrize('metric', ['rmse', 'mcc'])
@pytest.mark.parametrize('bad', [np.nan, np.inf, -np.inf])
def test_nonfinite_generation_results_cannot_win(tmp_path, metric, bad):
    folder = tmp_path / 'Raw_data/No_PFI'
    best = tmp_path / 'Best_model/No_PFI'
    folder.mkdir(parents=True)
    best.mkdir(parents=True)
    for model, value in [('bad', bad), ('valid', .5)]:
        pd.DataFrame([{'model': model, 'error_type': metric, f'combined_{metric}': value}]).to_csv(
            folder / f'{model}.csv', index=False)
        pd.DataFrame({'x': [1.], 'y': [1.]}).to_csv(folder / f'{model}_db.csv', index=False)
    generate_utils.detect_best(folder)
    assert sorted(p.name for p in best.glob('*.csv')) == ['valid.csv', 'valid_db.csv']


def test_zero_error_baselines_still_get_worst_degradation_without_hiding_scores():
    ratio = report_utils.safe_ratio(1., 0.)
    assert ratio == float('inf')
    assert report_utils.score_overfit(ratio) == 0.
    assert report_utils.calc_degrad_score(ratio) == 0.
    assert report_utils.part_50_penalty(ratio) == -2.
    assert report_utils.safe_ratio(0., 0.) == 0.
    assert report_utils._unavailable_metrics({'factor_trainfit_No PFI': ratio}, 'No PFI') == []


@pytest.mark.parametrize('bad_line,metric', [
    ('      -  Average SD in test set = nan\n', 'cv_sd_test'),
    ('      -  RMSE coefficient of variation (10 repeats) = nan\n', 'rmse_cv_pct'),
    ('      -  Applicability domain (leverage) : RMSE = inf, h* = .5\n', 'rmse_ad'),
])
def test_nonfinite_optional_lines_do_not_earn_points(bad_line, metric):
    logs = _logs('reg', bad='.9')
    prefix = bad_line.split(' = ')[0]
    if any(line.startswith(prefix) for line in logs['PREDICT']):
        logs['PREDICT'] = [bad_line if line.startswith(prefix) else line for line in logs['PREDICT']]
    else:
        logs['PREDICT'].append(bad_line)
    scores = report_utils.calc_score(logs, 'No PFI', 'reg', {})
    assert not scores['score_available_No PFI']
    assert metric in scores['unavailable_metrics_No PFI']


@pytest.mark.parametrize('kind', ['reg', 'clas'])
def test_all_unavailable_reports_have_no_overall_winner(tmp_path, monkeypatch, kind):
    monkeypatch.chdir(tmp_path)
    renderer = report.__new__(report)
    renderer.all_models_clas = kind == 'clas'
    renderer.model_scores = {'No PFI': {'RF': (None, None, .1, .2)}}
    pdf = tmp_path / 'CheckML_report_RF_No_PFI.pdf'
    pdf.write_bytes(b'preserve this report')
    renderer.organize_all_models_pdfs()
    assert not pdf.exists()
    assert (tmp_path / 'REPORT_models' / pdf.name).read_bytes() == b'preserve this report'
    assert 'unavailable' in renderer.best_models_text('No_PFI')


@pytest.mark.parametrize('kind,metric,model', [('reg', 'r2', 'MVL'), ('clas', 'mcc', 'LOGISTIC')])
def test_optimizer_rejects_an_undefined_objective_before_ranking(monkeypatch, kind, metric, model):
    data = {'y_train': [0, 1]*5, 'y_pred_train_all': [[0], [1]]*5}
    monkeypatch.setattr(utils, 'repeated_kfold_cv', lambda *args: data)
    monkeypatch.setattr(utils, 'get_prediction_results', lambda *args: (np.nan, np.nan, np.nan))
    monkeypatch.setattr(utils, 'sorted_kfold_cv', lambda *args, **kwargs: dict(data, r2_up_bottom=.5))
    monkeypatch.setattr(utils, 'classification_leverage_validation',
                        lambda *args: dict(data, classification_validation={'status': 'unavailable'}))
    parameters = dict(type=kind, error_type=metric, model=model, params={})
    owner = SimpleNamespace(args=SimpleNamespace(type=kind))
    with pytest.raises(RobertError, match='nonfinite.*candidate cannot be ranked'):
        utils.load_n_predict(owner, parameters, data, BO_opt=True)


def _complete_regression_logs():
    logs = _logs('reg', bad='.9')
    logs['PREDICT'] += [
        '      -  Sorted CV extremes (repeated) : Test RMSE Low = 1, Test RMSE High = 1\n',
        '      -  Real range extension (Low/High) : Low crossing = 1, High crossing = 1\n',
        '      -  Degradation baseline (remaining 80%) : CV RMSE of averaged OOF predictions, vs Low (top 80%) RMSE = 1, vs High (bottom 80%) RMSE = 1\n',
        '      -  y SD at low extreme : Measured = 1; Predicted = 1. Spread ratio = 1\n',
        '      -  y SD at high extreme : Measured = 1; Predicted = 1. Spread ratio = 1\n',
        '      -  y range at low extreme : Measured = 1; Predicted = 1. Range ratio = 1\n',
        '      -  y range at high extreme : Measured = 1; Predicted = 1. Range ratio = 1\n',
        '      -  Spearman rank (Low/High) : Low (internal) = .8, High (internal) = .8, global = .8\n',
        '      -  Applicability domain (leverage) : Test RMSE = 1, CV RMSE = 1, h* = .5\n',
    ]
    logs['VERIFY'] = [
        '------- (No PFI) -------\n',
        'Original RMSE (10x 5-fold CV) 1 + 15% & 30% threshold = 1.15 & 1.3\n',
        *['o test: PASSED, 60% difference.\n'] * 4,
        '- Sorted 5-fold CV : RMSE = [1, 1, 1, 1, 1]\n',
    ]
    return logs


@pytest.mark.parametrize('bad', ['nan', 'inf', '-inf'])
@pytest.mark.parametrize('needle,old,new,affected', [
    ('10x 5-fold CV :', 'R2 = .9', 'R2 = {bad}', {'interp_score'}),
    ('Average SD in test set', '= .1', '= {bad}', {'interp_score'}),
    ('y SD at low extreme', 'ratio = 1', 'ratio = {bad}', {'boundary_low_score', 'extrap_score'}),
    ('Sorted CV extremes', 'High = 1', 'High = {bad}', {'boundary_high_score', 'extrap_score'}),
    ('Applicability domain', 'Test RMSE = 1', 'Test RMSE = {bad}', {'applicability_domain_score', 'extrap_score'}),
    ('Degradation baseline', 'vs Low (top 80%) RMSE = 1', 'vs Low (top 80%) RMSE = {bad}', {'boundary_low_score', 'extrap_score'}),
])
def test_unavailable_metrics_only_propagate_to_dependent_scores(needle, old, new, affected, bad):
    logs = _complete_regression_logs()
    baseline = report_utils.calc_score(logs, 'No PFI', 'reg', {})
    logs['PREDICT'] = [line.replace(old, new.format(bad=bad)) if needle in line else line
                       for line in logs['PREDICT']]
    scores = report_utils.calc_score(logs, 'No PFI', 'reg', {})
    for key in ('interp_score', 'extrap_score', 'boundary_high_score', 'boundary_low_score', 'applicability_domain_score'):
        value = scores[f'{key}_No PFI']
        if key in affected:
            assert value is None or not np.isfinite(value)
        else:
            assert value == baseline[f'{key}_No PFI']
    result = build(scores, {}, 'No PFI', 'reg')
    assert (result.score_interpolation is None) == ('interp_score' in affected)
    assert (result.score_boundary is None) == ('extrap_score' in affected)
    assert result.score_interpolation_available == ('interp_score' not in affected)
    assert result.score_boundary_available == ('extrap_score' not in affected)
    assert result.subscores.cv == baseline['cv_score_combined_No PFI'] or 'interp_score' in affected
    json.dumps(result.to_dict(), allow_nan=False)
    renderer = report.__new__(report)
    renderer.args = SimpleNamespace(path_icons=Path(report_utils.__file__).parent / 'report')
    markup = renderer.boundary_score_sections(scores, 'No PFI')
    component_markup = markup.split('<div data-score-area="boundary"', 1)[0]
    assert component_markup.count('N/A') == len(affected - {'interp_score', 'extrap_score'})
    # An unrelated missing metric never grays a valid Section B component.
    label, image = report_utils.score_badge_2(renderer, scores, 'No PFI', 2.)
    assert label == '2.0 / 2' and 'gray' not in image


@pytest.mark.parametrize('axis,values', [('interpolation', (6., None)), ('boundary', (None, 6.))])
def test_partial_report_is_copied_using_its_available_axis(tmp_path, monkeypatch, capsys, axis, values):
    monkeypatch.chdir(tmp_path)
    renderer = report.__new__(report)
    renderer.all_models_clas = False
    renderer.model_scores = {'No PFI': {'RF': (*values, .1, .2), 'MVL': (None, None, .1, .2)}}
    for model in ('RF', 'MVL'):
        (tmp_path / f'CheckML_report_{model}_No_PFI.pdf').write_bytes(model.encode())
        (tmp_path / f'CheckML_report_{model}_No_PFI_methods.docx').write_bytes(f'{model} methods'.encode())
    renderer.organize_all_models_pdfs()
    assert (tmp_path / 'CheckML_report_RF_No_PFI.pdf').read_bytes() == b'RF'
    assert not (tmp_path / 'CheckML_report_MVL_No_PFI.pdf').exists()
    assert (tmp_path / 'CheckML_report_RF_No_PFI_methods.docx').read_bytes() == b'RF methods'
    assert not (tmp_path / 'CheckML_report_MVL_No_PFI_methods.docx').exists()
    assert (tmp_path / 'REPORT_models/CheckML_report_MVL_No_PFI_methods.docx').read_bytes() == b'MVL methods'
    assert 'N/A' in renderer.best_models_text('No_PFI')
    assert f'available {axis}' in capsys.readouterr().out


def test_two_independent_failures_preserve_other_boundary_regions():
    logs = _complete_regression_logs()
    logs['PREDICT'] = [line.replace('R2 = .9', 'R2 = nan') if '10x 5-fold CV :' in line else
                       line.replace('Test RMSE = 1', 'Test RMSE = inf') if 'Applicability domain' in line else line
                       for line in logs['PREDICT']]
    scores = report_utils.calc_score(logs, 'No PFI', 'reg', {})
    assert scores['interp_score_No PFI'] is None
    assert scores['extrap_score_No PFI'] is None
    assert scores['boundary_high_score_No PFI'] == 4.
    assert scores['boundary_low_score_No PFI'] == 4.
    assert scores['test_score_combined_No PFI'] == 2.


def test_undefined_flawed_model_penalty_only_hides_its_interpolation_parent():
    logs = _complete_regression_logs()
    # Row 2 is the unscored constant baseline; row 3 is the scored y-shuffle test.
    logs['VERIFY'][3] = 'o test: PASSED, nan% difference.\n'
    scores = report_utils.calc_score(logs, 'No PFI', 'reg', {})
    assert scores['interp_score_No PFI'] is None
    assert scores['extrap_score_No PFI'] == 10.
    markup = report_utils.adv_flawed('No PFI', scores, '', 'reg')
    assert 'N/A' in markup
    assert 'nan / 0' not in markup


def test_unavailable_unscored_diagnostic_does_not_hide_scores():
    logs = _complete_regression_logs()
    logs['PREDICT'].append('      -  Full data 10x 5-fold CV : R2 = nan, MAE = 1, RMSE = 1\n')
    scores = report_utils.calc_score(logs, 'No PFI', 'reg', {})
    assert scores['score_available_No PFI']
    assert scores['interp_score_No PFI'] == 10.
    assert scores['extrap_score_No PFI'] == 10.
    assert 'r2_full' in scores['unavailable_metrics_No PFI']


def test_nonstandard_cv_keeps_scores_with_calibration_metadata():
    logs = _complete_regression_logs()
    logs['PREDICT'] = [line.replace('10x 5-fold CV', '1x 5-fold CV') for line in logs['PREDICT']]
    scores = report_utils.calc_score(logs, 'No PFI', 'reg', {})
    assert scores['score_protocol_available_No PFI']
    assert scores['score_calibrated_No PFI'] is False
    result = build(scores, {}, 'No PFI', 'reg')
    assert result.score_interpolation is not None and result.score_boundary is not None
    assert result.score_interpolation_available and result.score_boundary_available


@pytest.mark.parametrize('bad_axis', ['interpolation', 'boundary'])
def test_easyrob_preserves_the_valid_axis_from_actual_dat_logs(tmp_path, bad_axis):
    from robert.gui_easyrob.bot.workflow_results import _report_assessments_for_pair
    logs = _complete_regression_logs()
    if bad_axis == 'interpolation':
        logs['PREDICT'] = [line.replace('R2 = .9', 'R2 = nan') if '10x 5-fold CV :' in line else line
                           for line in logs['PREDICT']]
    else:
        logs['PREDICT'] = [line.replace('ratio = 1', 'ratio = inf') if 'y SD at low extreme' in line else line
                           for line in logs['PREDICT']]
    paths = {}
    for stage, lines in logs.items():
        paths[stage] = tmp_path / f'{stage}_RF_data.dat'
        paths[stage].write_text(''.join(lines))
    result, = _report_assessments_for_pair('RF', paths['PREDICT'], paths['VERIFY'])
    assert (result.interpolation_score is None) == (bad_axis == 'interpolation')
    assert (result.boundary_score is None) == (bad_axis == 'boundary')
    assert result.score_unavailable_reason == 'nonfinite_metrics'


def test_checkml_exposes_partial_availability_and_saves_matching_json(tmp_path, monkeypatch):
    from checkml._workflow import checkml
    monkeypatch.chdir(tmp_path)
    logs = _complete_regression_logs()
    logs['PREDICT'] = [line.replace('ratio = 1', 'ratio = inf') if 'y SD at low extreme' in line else line
                       for line in logs['PREDICT']]
    result = build(report_utils.calc_score(logs, 'No PFI', 'reg', {}), {}, 'No PFI', 'reg')
    owner = checkml.__new__(checkml)
    owner._keep_results({'RF': {'No PFI': result}})
    assert owner.score_interpolation_available and not owner.score_boundary_available
    assert owner.score_interpolation == 10. and owner.score_boundary is None
    saved = json.loads((tmp_path / 'CHECKML/checkml_results.json').read_text(encoding='utf-8'))
    assert saved['No PFI'] == result.to_dict()
