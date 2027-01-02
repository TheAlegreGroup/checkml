"""Public entry points reject invalid required values and preserve replicates."""

import os
from pathlib import Path
import subprocess
import sys

import pandas as pd
import pytest

from checkml import checkml
from robert._internal._errors import RobertError


@pytest.fixture
def data():
    return pd.DataFrame({'Name': [f'row_{i}' for i in range(40)],
                         'target': [i * .17 for i in range(40)],
                         'x': [i * .3 + i % 3 for i in range(40)]})


@pytest.mark.parametrize('auto_fill', [False, True])
@pytest.mark.parametrize('column', ['Name', 'target', 'x'])
@pytest.mark.parametrize('blank', [None, '', ' \t '])
def test_python_api_rejects_missing_required_values_before_resolving_model(
        data, tmp_path, monkeypatch, auto_fill, column, blank):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(checkml, 'resolve_eval_model', lambda self: pytest.fail('Invalid input reached model setup'))
    data[column] = data[column].astype(object)
    data.loc[1, column] = blank
    path = tmp_path / 'input.csv'
    data.to_csv(path, index=False)
    original = path.read_bytes()
    with pytest.raises(RobertError, match=r'empty values in row\(s\) 3'):
        checkml(csv_name=str(path), names='Name', y='target', auto_fill=auto_fill, ml_workers=1)
    assert path.read_bytes() == original
    assert not (tmp_path / 'GENERATE').exists()


@pytest.mark.parametrize('ids', [('sample', 'sample'), ('1', '01'), ('1', '1.0'), ('1', '1e0')])
def test_python_api_rejects_duplicate_and_ambiguous_names(data, tmp_path, monkeypatch, ids):
    monkeypatch.chdir(tmp_path)
    data.loc[:1, 'Name'] = ids
    path = tmp_path / 'input.csv'
    data.to_csv(path, index=False)
    with pytest.raises(RobertError, match='Duplicate or ambiguous Name/ID'):
        checkml(csv_name=str(path), names='Name', y='target', ml_workers=1)
    assert not (tmp_path / 'GENERATE').exists()


def test_python_api_rejects_whitespace_only_classification_label(data, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    data['target'] = ['yes', 'no'] * 20
    data.loc[1, 'target'] = '   '
    path = tmp_path / 'input.csv'
    data.to_csv(path, index=False)
    with pytest.raises(RobertError, match='target column .* empty values'):
        checkml(csv_name=str(path), names='Name', y='target', type='clas', ml_workers=1)


@pytest.mark.parametrize('same_target', [False, True])
@pytest.mark.parametrize('blank', [None, '', ' \t '])
def test_preparation_preserves_replicates_and_test_only_partition(
        data, tmp_path, monkeypatch, same_target, blank):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(checkml, '_run_workflow', lambda self, options: None)
    data.loc[1, 'x'] = data.loc[0, 'x']
    if same_target:
        data.loc[1, 'target'] = data.loc[0, 'target']
    data['Set'] = [blank] * 32 + ['Test'] * 8
    data['SMILES'] = blank
    path = tmp_path / 'input.csv'
    data.to_csv(path, index=False)
    original = path.read_bytes()
    checkml(csv_name=str(path), names='Name', y='target', ml_workers=1)
    saved = pd.read_csv(tmp_path / 'GENERATE/Best_model/No_PFI/MVL_db.csv').set_index('Name')
    assert len(saved) == len(data)
    assert saved.loc['row_0', 'x'] == saved.loc['row_1', 'x']
    assert saved.loc['row_0', 'target'] == data.loc[0, 'target']
    assert saved.loc['row_1', 'target'] == data.loc[1, 'target']
    assert set(saved.index[saved.Set.eq('Test')]) == set(data.Name.iloc[32:])
    assert path.read_bytes() == original


@pytest.mark.parametrize('invalid', ['duplicate_id', 'missing_id', 'missing_target', 'missing_descriptor'])
def test_real_cli_returns_failure_and_a_corrective_message(data, tmp_path, invalid):
    if invalid == 'duplicate_id':
        data.loc[1, 'Name'] = data.loc[0, 'Name']
    else:
        column = {'missing_id': 'Name', 'missing_target': 'target', 'missing_descriptor': 'x'}[invalid]
        data[column] = data[column].astype(object)
        data.loc[1, column] = '   '
    path = tmp_path / 'input.csv'
    data.to_csv(path, index=False)
    original = path.read_bytes()
    environment = dict(os.environ)
    # Keep this test valid against an installed package or a source checkout.
    import checkml as package
    import robert
    roots = [str(Path(package.__file__).resolve().parents[1]),
             str(Path(robert.__file__).resolve().parents[1])]
    environment['PYTHONPATH'] = os.pathsep.join(roots + [environment.get('PYTHONPATH', '')])
    result = subprocess.run(
        [sys.executable, '-m', 'checkml', '--csv_name', str(path), '--names', 'Name',
         '--y', 'target', '--ml_workers', '1'],
        cwd=tmp_path, env=environment, capture_output=True, text=True, encoding='utf-8', timeout=60,
    )
    assert result.returncode == 1, result.stdout + result.stderr
    assert 'Invalid CheckML input' in result.stdout + result.stderr
    assert 'row(s)' in result.stdout + result.stderr
    assert not (tmp_path / 'GENERATE').exists()
    assert path.read_bytes() == original
