"""Freeze published 2.2.3 scores and compare real Python/CLI CheckML workflows.

Published references remain immutable. Audited policy/library transitions are
listed separately; see the fixture README for provenance and causal checks.
"""

import copy
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import json
import math
import os
from pathlib import Path
import re
import statistics
import subprocess
import sys

import pytest

from checkml._workflow import checkml
from checkml._split_protocol import CUSTOM_SEED_WARNING


ROOT = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).parent / 'fixtures/checkml_223'
MANIFEST = json.loads((FIXTURES / 'cases.json').read_text(encoding='utf-8'))
CASES = {case['id']: case for case in MANIFEST['cases']}


def _read_json(path):
    return json.loads(path.read_text(encoding='utf-8'))


def _assert_same(actual, expected, path='results'):
    """Strict schema/text/null checks; tolerate only floating point roundoff."""
    if isinstance(expected, dict):
        assert isinstance(actual, dict), path
        assert actual.keys() == expected.keys(), f'{path}: changed fields'
        for key in expected:
            _assert_same(actual[key], expected[key], f'{path}.{key}')
    elif isinstance(expected, list):
        assert isinstance(actual, list) and len(actual) == len(expected), path
        for index, value in enumerate(expected):
            _assert_same(actual[index], value, f'{path}[{index}]')
    elif isinstance(expected, float):
        assert isinstance(actual, (float, int)) and not isinstance(actual, bool), path
        assert math.isfinite(actual), path
        assert actual == pytest.approx(expected, rel=1e-8, abs=1e-9), path
    else:
        assert type(actual) is type(expected) and actual == expected, path


def _assessment(payload):
    """Exclude only PDF location, release label and presentation metadata."""
    payload = copy.deepcopy(payload)
    for variant, result in payload.items():
        if variant == 'schema_version':
            continue
        result.pop('pdf')
        result.pop('robert_version')
        # Full and scores modes have identical diagnostics, but only scores mode
        # records this presentation metadata. It is not a numerical result.
        result['raw'].pop('explanations_assessed', None)
    return payload


def _legacy_assessment(payload, case_id):
    """Adapt additive fields and the explicitly documented unscored diagnostics."""
    payload = _assessment(payload)
    for variant, result in payload.items():
        if variant == 'schema_version':
            continue
        raw = result['raw']
        # New availability flags are derived only from the frozen pip values.
        # This adds schema coverage without replacing any reference score.
        result['score_interpolation_available'] = (
            result['score_available'] and result['score_interpolation'] is not None)
        result['score_boundary_available'] = (
            result['score_available'] and result['model_type'] == 'reg' and result['score_boundary'] is not None)
        raw['score_protocol_available'] = raw['score_available']
        raw['flawed_metric'] = 'rmse' if result['model_type'] == 'reg' else 'mcc'
        # These fixtures explicitly request seed 17; it is not the default seed.
        raw['seed'] = MANIFEST['options']['seed']
        raw['score_calibrated'] = False
        raw['partition_type'] = 'even' if result['model_type'] == 'reg' else 'stratified'
        names = {'Interpolation': 'Interpolation (1-6)',
                 'Extrapol. high y values': 'Extrapolation to higher y values (1)',
                 'Extrapol. low y values': 'Extrapolation to lower y values (2)',
                 'Extrapol. descriptor-space': 'Descriptor-space extrapolation (3)'}
        for row in result['cv_test']:
            row['check'] = names.get(row['check'], row['check'])
        if result['model_type'] == 'reg':
            # The old JSON stores four times this SD. No new-version value is
            # used to supply an expected metric, score, threshold or warning.
            raw['cv_sd_test'] = raw['cv_4sd'] / 4
            # The new per-region totals contain no newly measured quantity:
            # derive them independently from the three frozen region components.
            for side in ('high', 'low'):
                raw[f'boundary_{side}_score'] = (
                    raw[f'sorted_cv_{side}_score'] + raw[f'spearman_score_{side}'] +
                    raw[f'degradation_score_{side}'])
    # Keep the original pip numerical output untouched. Audited diagnostic changes have
    # explicit before/after values and reasons, rather than broad exclusions.
    documented = _read_json(FIXTURES / 'diagnostic_changes.json').get(case_id, {})
    for change in documented.get('changes', []):
        assert change['path'][0] == 'No PFI'
        assert change['path'][1:] in [
            ['warnings', 'moderate'], ['raw', 'scaled_mcc_sorted'],
            ['raw', 'min_scaled_mcc'], ['raw', 'max_scaled_mcc'],
            ['raw', 'scaled_mcc_results_sorted'], ['raw', 'sorted_cv_score'],
            ['raw', 'leverage_mcc'],
        ], 'A diagnostic exception must never replace a scored value'
        assert change['operation'] in {'add', 'remove', 'replace'}
        target = payload
        for key in change['path'][:-1]:
            target = target[key]
        key = change['path'][-1]
        operation = change['operation']
        if operation == 'add':
            assert key not in target, change['path']
        else:
            assert target[key] == change['before'], change['path']
        if operation == 'remove':
            del target[key]
        else:
            target[key] = change['after']
    # This approved rule intentionally changes only zero-MCC assessments. Keep
    # its expectation separate from both pip data and unscored diagnostics.
    policy = _read_json(FIXTURES / 'scoring_policy_changes.json').get(case_id)
    if policy:
        value = payload['No PFI']
        assert value['model_type'] == 'clas' and value['raw']['r2_cv'] == 0.
        assert policy['applicable_tests'] == ['y_shuffle', 'onehot']
        penalty = -2. * len(policy['applicable_tests'])
        assert policy['expected_flawed'] == penalty
        assert value['subscores']['flawed'] == value['raw']['flawed_mod_score'] == policy['original_flawed']
        assert value['score_interpolation'] == value['raw']['interp_score'] == policy['original_total']
        total = max(0., policy['original_total'] + penalty-policy['original_flawed'])
        assert total == policy['expected_total']
        value['subscores']['flawed'] = value['raw']['flawed_mod_score'] = penalty
        value['score_interpolation'] = value['raw']['interp_score'] = total
        value['raw']['flawed_zero_mcc'] = True
        value['warnings']['severe'].insert(0, 'CV MCC is zero (Section B.1)')
    # This later policy removes the constant-baseline term and its diagnostic
    # counts. The old pip payload remains frozen, including previously floored totals.
    constant_policy = _read_json(FIXTURES / 'constant_baseline_policy_changes.json')['cases'].get(case_id)
    if constant_policy:
        value = payload['No PFI']
        raw = value['raw']
        penalty = value['subscores']['flawed'] - constant_policy['removed_penalty']
        penalty = float(Decimal(str(penalty)).quantize(Decimal('.1'), rounding=ROUND_HALF_UP))
        value['subscores']['flawed'] = raw['flawed_mod_score'] = penalty
        raw['failed_tests'] -= constant_policy['removed_failed']
        raw['unclear_tests'] -= constant_policy['removed_unclear']
        # Reconstruct the unfloored total: adding to a previously floored zero
        # would overstate the increase for weak models.
        total = penalty + sum(value['subscores'][key] for key in ('cv', 'test', 'train_val_gap', 'cv_vs_test', 'stability'))
        total = max(0., float(Decimal(str(total)).quantize(Decimal('.1'), rounding=ROUND_HALF_UP)))
        value['score_interpolation'] = raw['interp_score'] = total
        if constant_policy['baseline_failed']:
            warnings = value['warnings']['severe']
            preceding = [i for i, message in enumerate(warnings) if message in (
                'Failing required tests (Section B.1)', 'CV MCC is zero (Section B.1)')]
            position = max(preceding, default=-1) + 1
            warnings.insert(position, 'No meaningful improvement over the constant baseline (Section B.1)')
    for variant, result in payload.items():
        if variant != 'schema_version':
            result['warnings']['moderate'].insert(0, CUSTOM_SEED_WARNING)
    return payload


def _current_reference(payload, case_id):
    """Apply only explicit, audited before/after changes to the immutable baseline."""
    payload = _legacy_assessment(payload, case_id)
    policy = _read_json(FIXTURES / 'approved_reference_changes.json')
    for transition in policy['transitions']:
        for change in transition['cases'].get(case_id, {}).get('changes', []):
            path = change['path']
            assert path[0] == 'No PFI'
            assert (path[1:] == ['score_interpolation'] or
                    len(path) == 3 and path[1] in {'raw', 'subscores', 'warnings'})
            target = payload
            for key in path[:-1]:
                target = target[key]
            key = path[-1]
            _assert_same(target[key], change['before'], f'{case_id}.approved_before.{path}')
            if path[1:] == ['warnings', 'moderate']:
                warning = 'Predictions do not rank the points in the lower half of the y range (Section B.6)'
                assert warning not in change['before']
                assert [message for message in change['after'] if message != warning] == change['before']
                assert change['after'].count(warning) == 1
            else:
                assert isinstance(target[key], (int, float)) and not isinstance(target[key], bool)
                assert type(change['after']) is type(target[key])
            target[key] = copy.deepcopy(change['after'])
    return payload


def _historical_fields(payload):
    """Validate new diagnostics and project explicit policy changes to the old formula."""
    payload = _assessment(payload)
    warning = 'No meaningful improvement over the X-shuffle baseline (Section B.1)'
    for variant, result in payload.items():
        if variant == 'schema_version':
            continue
        raw = result['raw']
        descriptors = raw.pop('num_descriptors')
        assert descriptors == int(raw['points_descp_ratio'].split(':')[-1])
        if result['model_type'] == 'reg':
            train = raw.pop('rmse_trainfit')
            near_zero = raw.pop('near_zero_training_gap')
            tolerance = 2 ** -26 * abs(raw['y_range'])
            ratio = (0. if max(train, raw['rmse_cv']) <= tolerance else
                     raw['rmse_cv'] / train if train > 0 else math.inf)
            assert raw['factor_trainfit'] == pytest.approx(ratio)
            assert near_zero is (train <= tolerance and raw['rmse_cv'] > tolerance and ratio >= 1.75)

            def points(value):
                value = max(0., min(2., 4 * (1.75 - value)))
                return float(Decimal(str(value)).quantize(Decimal('.1'), rounding=ROUND_HALF_UP))

            new_points = points(ratio)
            assert raw['train_val_gap_score'] == new_points
            assert result['subscores']['train_val_gap'] == new_points
            # Reconstruct the frozen rounded-scaled-error policy independently
            # from still-frozen inputs. The raw-error policy is checked above;
            # other metrics, warnings, scores, and the saved references stay strict.
            denominator = raw['scaled_rmse_trainfit']
            numerator = raw['scaled_rmse_cv']
            historical_ratio = numerator / denominator if denominator > 0 else 0. if numerator == 0 else math.inf
            historical_points = points(historical_ratio)
            raw['factor_trainfit'] = historical_ratio
            raw['train_val_gap_score'] = result['subscores']['train_val_gap'] = historical_points
            total = raw['flawed_mod_score'] + sum(result['subscores'][key] for key in
                ('cv', 'test', 'train_val_gap', 'cv_vs_test', 'stability'))
            total = max(0., float(Decimal(str(total)).quantize(Decimal('.1'), rounding=ROUND_HALF_UP)))
            raw['interp_score'] = result['score_interpolation'] = total
            gap_warning = 'Overfitting observed between train and validation (Section B.4)'
            severe = result['warnings']['severe']
            assert severe.count(gap_warning) == int(new_points == 0.)
            if new_points == 0. and historical_points != 0.:
                severe.remove(gap_warning)
            elif new_points != 0. and historical_points == 0.:
                position = next((i for i, message in enumerate(severe)
                                 if re.search(r'Section B\.[5-9]', message)), len(severe))
                severe.insert(position, gap_warning)
        controls = result['raw'].pop('randomization_controls')
        assert controls['seeds'] == [0, 1, 2, 3, 4]
        assert controls['metric'] == ('rmse' if result['model_type'] == 'reg' else 'mcc')
        base = controls['cv_score']
        assert math.isfinite(base)
        for name in ('x_shuffle', 'y_shuffle'):
            measured = controls[name]
            assert len(measured['values']) == 5
            assert all(math.isfinite(value) for value in measured['values'])
            assert measured['mean'] == pytest.approx(statistics.mean(measured['values']), rel=1e-12, abs=1e-12)
            assert measured['sd'] == pytest.approx(statistics.stdev(measured['values']), rel=1e-12, abs=1e-12)
            assert measured['scored'] is (name == 'y_shuffle')
        mean = controls['x_shuffle']['mean']
        if result['model_type'] == 'reg':
            status = 'failed' if mean <= base*1.15 else 'unclear' if mean <= base*1.30 else 'passed'
        else:
            status = 'failed' if mean >= base-.15*abs(base) else 'unclear' if mean >= base-.30*abs(base) else 'passed'
        assert controls['x_shuffle']['status'] == status
        severe = result['warnings']['severe']
        assert severe.count(warning) == int(status == 'failed')
        if status == 'failed':
            severe.remove(warning)
        # The unscored control and raw-error gap transition are independently
        # checked above. All unrelated historical fields remain strict.
    return payload


def test_constant_baseline_policy_is_explicit_and_does_not_replace_frozen_results():
    reference = _read_json(FIXTURES / 'expected.json')
    untouched = copy.deepcopy(reference)
    expected = {'underfit_svr': (-6., 0.), 'reg_correlated_noise': (-4.7, 1.),
                'reg_binary_interactions': (-4., .2), 'clas_no_signal': (-4., 2.)}
    for case_id, (penalty, total) in expected.items():
        revised = _legacy_assessment(reference[case_id], case_id)['No PFI']
        assert revised['subscores']['flawed'] == penalty
        assert revised['score_interpolation'] == total
        assert revised['score_boundary'] == reference[case_id]['No PFI']['score_boundary']
    assert reference == untouched


@pytest.fixture(scope='module', params=list(CASES), ids=list(CASES))
def python_assessment(request, tmp_path_factory):
    """Reuse twenty real assessments across the two test families."""
    case = CASES[request.param]
    folder = tmp_path_factory.mktemp(case['id'])
    previous = Path.cwd()
    try:
        os.chdir(folder)
        result = checkml(csv_name=str(FIXTURES / case['csv']),
                         model_params=str(FIXTURES / case['params']), type=case['type'],
                         output_mode='scores', ml_workers=1, **MANIFEST['options'])
    finally:
        os.chdir(previous)
    saved = _read_json(folder / 'CHECKML/checkml_results.json')
    # The Python API object, CheckML JSON and structured evaluation JSON must
    # expose every field identically, including warnings and unrounded raw data.
    assert {key: value.to_dict() for key, value in result.results.items()} == {
        key: value for key, value in saved.items() if key != 'schema_version'}
    assert _read_json(folder / 'PREDICT/evaluation_results.json') == {
        'schema_version': saved['schema_version'],
        'models': {'best': {key: value for key, value in saved.items() if key != 'schema_version'}}}
    return case, folder, saved


def test_scores_and_warnings_match_published_223(python_assessment, record_property):
    """All totals, 13 subscores, CV/Test diagnostics, warnings and raw metrics."""
    case, _, actual = python_assessment
    provenance = _read_json(FIXTURES / 'provenance.json')
    assert provenance['package'] == 'robert==2.2.3'
    assert provenance['options'] == MANIFEST['options']
    for filename in (case['csv'], case['params']):
        normalized = (FIXTURES / filename).read_bytes().replace(b'\r\n', b'\n')
        assert hashlib.sha256(normalized).hexdigest() == provenance['inputs'][filename]
    expected = _read_json(FIXTURES / 'expected.json')[case['id']]
    assert expected['No PFI']['robert_version'] == '2.2.3'
    assert expected['No PFI']['score_available'] is True
    reference = _current_reference(expected, case['id'])
    summary = {
        'case': case['id'], 'baseline_version': '2.2.3',
        'current_version': actual['No PFI']['robert_version'],
        'baseline': {key: expected['No PFI'][key] for key in ('score_interpolation', 'score_boundary')},
        'expected': {key: reference['No PFI'][key] for key in ('score_interpolation', 'score_boundary')},
        'actual': {key: actual['No PFI'][key] for key in ('score_interpolation', 'score_boundary')},
    }
    record_property('checkml_score_comparison', json.dumps(summary, allow_nan=False))
    artifact_root = os.environ.get('ROBERT_CI_SCORE_ARTIFACTS')
    if artifact_root:
        artifact = Path(artifact_root) / f"{case['id']}.json"
        artifact.parent.mkdir(parents=True, exist_ok=True)
        artifact.write_text(json.dumps(dict(summary=summary, baseline=expected, expected=reference,
                                           actual=actual), indent=2, allow_nan=False) + '\n', encoding='utf-8')
    _assert_same(_historical_fields(actual), reference, case['id'])


def test_python_json_matches_full_cli_workflow(python_assessment):
    """Real CLI with figures, explanations and PDF versus Python scores API."""
    case, folder, python_json = python_assessment
    cli_dir = folder / 'cli'
    cli_dir.mkdir()
    options = dict(MANIFEST['options'], csv_name=str(FIXTURES / case['csv']),
                   model_params=str(FIXTURES / case['params']), type=case['type'], ml_workers=1)
    command = [sys.executable, '-m', 'checkml']
    for key, value in options.items():
        command.extend([f'--{key}', str(value)])
    environment = os.environ.copy()
    environment.update(PYTHONPATH=os.pathsep.join(filter(None, [str(ROOT / 'src'), environment.get('PYTHONPATH', '')])),
                       MPLBACKEND='Agg', QT_QPA_PLATFORM='offscreen',
                       PYTHONIOENCODING='utf-8')
    if sys.platform == 'win32':
        dlls = str(Path(sys.prefix) / 'Library/bin')
        environment['PATH'] = dlls + os.pathsep + environment.get('PATH', '')
        environment['WEASYPRINT_DLL_DIRECTORIES'] = dlls
    process = subprocess.run(command, cwd=cli_dir, env=environment, capture_output=True,
                             text=True, encoding='utf-8', timeout=600)
    assert process.returncode == 0, process.stdout[-8000:] + process.stderr[-4000:]
    cli_json = _read_json(cli_dir / 'CHECKML/checkml_results.json')
    assert _read_json(cli_dir / 'PREDICT/evaluation_results.json') == {
        'schema_version': cli_json['schema_version'],
        'models': {'best': {key: value for key, value in cli_json.items() if key != 'schema_version'}}}
    pdf = cli_json['No PFI']['pdf']
    assert pdf and (cli_dir / pdf).read_bytes().startswith(b'%PDF-')
    assert Path(pdf).name.startswith('CheckML_')
    assert all(path.name.startswith('CheckML_') for path in cli_dir.glob('*.pdf'))
    assert cli_json['No PFI']['robert_version'] == python_json['No PFI']['robert_version']
    _assert_same(_assessment(python_json), _assessment(cli_json), case['id'])
