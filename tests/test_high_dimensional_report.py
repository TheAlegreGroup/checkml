"""High-dimensional evaluation keeps valid scores and explains unavailable leverage."""

import json
import re
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pymupdf
import pytest

from checkml import checkml
from checkml._front_matter import FrontMatter
from checkml._full_report import from_report
from checkml import report_utils
from checkml.report import report
from robert._internal.checkml_results import build
from test_full_report import example, assert_inside
from test_nonfinite_scores import _complete_regression_logs


def highdim_logs(*, unavailable=True, train_rmse=2.1e-14, cv_rmse=1.):
    logs = _complete_regression_logs()
    logs['PREDICT'] = [line.replace('16:4', '24:6').replace('16:2', '24:200')
                      .replace('Number of descriptors = 2', 'Number of descriptors = 200')
                      for line in logs['PREDICT']]
    for i, line in enumerate(logs['PREDICT']):
        if 'Train fit (in-fold)' in line:
            logs['PREDICT'][i] = f'      -  Train fit (in-fold) : R2 = 1, MAE = 0, RMSE = {train_rmse}\n'
        elif '10x 5-fold CV : R2' in line:
            logs['PREDICT'][i] = f'      -  10x 5-fold CV : R2 = .9, MAE = 1, RMSE = {cv_rmse}\n'
        elif unavailable and 'Applicability domain (leverage)' in line:
            logs['PREDICT'][i] = '      -  Applicability domain (leverage) : N/A (rank-saturated reference design)\n'
    return logs


def warning_data(scores):
    owner = report.__new__(report)
    owner.args = SimpleNamespace(csv_name='input.csv', error_type='rmse')
    owner.report_model_name = 'MVL'
    owner.model_suffix = ''
    warnings = {f'{key}_No PFI': value for key, value in dict(
        severe_warnings=[], moderate_warnings=[], y_dist_info='', pearson_info='', max_sd=0,
    ).items()}
    owner.analyze_warnings(scores, 'No PFI', warnings, 'reg')
    return owner, warnings


def test_unavailable_leverage_only_blocks_its_component_and_boundary_parent():
    available = report_utils.calc_score(highdim_logs(unavailable=False), 'No PFI', 'reg', {})
    scores = report_utils.calc_score(highdim_logs(), 'No PFI', 'reg', {})
    assert scores['near_zero_training_gap_No PFI']
    assert scores['train_val_gap_score_No PFI'] == 0.
    assert scores['interp_score_No PFI'] == available['interp_score_No PFI']
    assert scores['interp_score_No PFI'] is not None
    assert scores['extrap_score_No PFI'] is None
    assert np.isnan(scores['applicability_domain_score_No PFI'])
    for side in ('high', 'low'):
        assert scores[f'boundary_{side}_score_No PFI'] == available[f'boundary_{side}_score_No PFI']
    _, warnings = warning_data(scores)
    result = build(scores, warnings, 'No PFI', 'reg')
    assert result.score_interpolation_available
    assert not result.score_boundary_available
    assert result.subscores.leverage is None
    assert result.subscores.train_val_gap == 0.
    json.dumps(result.to_dict(), allow_nan=False)


def test_ratios_use_unrounded_errors_and_two_negligible_errors_do_not_flag_overfitting():
    scores = report_utils.calc_score(highdim_logs(train_rmse=.0001, cv_rmse=.00013), 'No PFI', 'reg', {})
    assert scores['factor_trainfit_No PFI'] == pytest.approx(1.3)
    assert scores['train_val_gap_score_No PFI'] == pytest.approx(1.8)
    assert not scores['near_zero_training_gap_No PFI']
    scores = report_utils.calc_score(highdim_logs(train_rmse=1e-14, cv_rmse=2e-14), 'No PFI', 'reg', {})
    assert scores['train_val_gap_score_No PFI'] == 2.
    assert not scores['near_zero_training_gap_No PFI']
    _, warnings = warning_data(scores)
    assert 'Overfitting observed between train and validation (Section B.4)' not in warnings['severe_warnings_No PFI']


def test_dimensionality_warning_routes_to_features_and_leverage_warning_to_boundary():
    scores = report_utils.calc_score(highdim_logs(), 'No PFI', 'reg', {})
    owner, warnings = warning_data(scores)
    assert 'More descriptors than training points (Section D)' in warnings['moderate_warnings_No PFI']
    assert 'Overfitting observed between train and validation (Section B.4)' in warnings['severe_warnings_No PFI']
    params = pd.DataFrame([dict(model='MVL', names='Name', y='target', X_descriptors='[]', params='{}')])
    markup = owner.print_summary_page('reg', scores, warnings, 'No PFI', params)
    interpolation = markup.split('Interpolation warnings</div>', 1)[1].split('</td>', 1)[0]
    boundary = markup.split('Boundary robustness warnings</div>', 1)[1].split('</td>', 1)[0]
    assert 'More descriptors than training points' in interpolation
    assert 'Leverage assessment unavailable' in boundary
    assert 'Leverage assessment unavailable' not in interpolation


def test_pdf_keeps_layout_and_explains_both_cases_in_existing_sections(example, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    first, details, _, _, _ = example
    logs = highdim_logs()
    scores = report_utils.calc_score(logs, 'No PFI', 'reg', {})
    _, warnings = warning_data(scores)
    first.update(cv_points=24, test_points=6, descriptors=200)
    first['interpolation']['score'] = scores['interp_score_No PFI']
    first['interpolation']['items'][2]['score'] = 0.
    first['boundary']['score'] = None
    first['boundary']['items'][2]['score'] = None
    details['groups'] = [dict(label='Interpolation', warnings=[
        dict(severity=severity, message=re.sub(r' \(Section [^)]+\)$', '', message),
             section=re.search(r'Section ([^)]+)', message)[1])
        for severity in ('Severe', 'Moderate')
        for message in warnings[f'{severity.lower()}_warnings_No PFI']
    ])]
    descriptors = [f'feature_{i:03d}' for i in range(200)]
    logs['PREDICT'] += ['o  Linear model equation (standardized descriptors)\n',
                       'y = 1 ' + ' '.join('+ 0.1*z(' + name + ')' for name in descriptors) + '\n',
                       'o  Linear model equation (original units of the descriptors)\n',
                       'y = 2 ' + ' '.join('+ 0.2*' + name for name in descriptors) + '\n']
    owner = SimpleNamespace(eval_only=True, matches_suffix=lambda *args: True, _filter_by_model=lambda paths: paths,
                            report_run_context=dict(command='checkml --csv_name input.csv --names Name --y target',
                                                    python='3.14', seconds=1, os='Windows'))
    params = pd.DataFrame([dict(model='MVL', y='target', names='Name', X_descriptors=repr(descriptors))])
    plan = from_report(FrontMatter(first, details), owner, scores, warnings, 'reg', 'No PFI', 'No_PFI', params, logs, {})
    assert 'More descriptors than training points' in plan.findings['notes']['D']['text']
    pdf = plan.render_full()
    (tmp_path / 'highdim-report.pdf').write_bytes(pdf)
    with pymupdf.open(stream=pdf, filetype='pdf') as document:
        text = '\n'.join(page.get_text() for page in document)
        assert not re.search(r'\b(?:inf|nan)\b', text, re.I)
        assert 'Training error is approximately zero' in document[2].get_text()
        assert 'rank-saturated' in document[3].get_text()
        assert 'N/A' in document[3].get_text()
        assert 'More descriptors than training points' in document[5].get_text()
        assert 'feature_199: standardized coefficient 0.1; original-unit coefficient 0.2' in text
        assert_inside(document)


def test_checkml_dat_contains_only_the_two_line_dimensionality_warning(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(checkml, '_run_workflow', lambda self, options: None)
    rng = np.random.default_rng(42)
    data = pd.DataFrame(rng.normal(size=(30, 200)), columns=[f'x{i}' for i in range(200)])
    data['Name'] = [f'row_{i}' for i in range(30)]
    data['target'] = rng.normal(size=30)
    data['Set'] = [None] * 24 + ['Test'] * 6
    data.to_csv('input.csv', index=False)
    checkml(csv_name='input.csv', names='Name', y='target', ml_workers=1)
    text = Path('CHECKML/CHECKML_data.dat').read_text(encoding='utf-8')
    warning = ('x WARNING! More descriptors than training points.\n'
               '   200 descriptors are supplied for 24 training/CV points.')
    assert warning in text
    assert text.count('More descriptors than training points') == 1
    assert 'coefficients are not uniquely' not in text
