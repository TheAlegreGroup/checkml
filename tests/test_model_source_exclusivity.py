"""Conflicting model sources are rejected before accessing or loading a model."""
from itertools import combinations
from types import SimpleNamespace

import joblib
import pandas as pd
import pytest
from sklearn.linear_model import LinearRegression

from checkml._workflow import checkml
from robert._internal._errors import RobertError


SOURCES = ('model_obj', 'model_file', 'model_params')
CONFLICTS = [*combinations(SOURCES, 2), SOURCES]


class UnreadableModel:
    def __bool__(self):
        raise AssertionError('Do not test an estimator object for truthiness.')

    def get_params(self, **kwargs):
        raise AssertionError('Conflicting sources must be rejected before inspecting a model.')


def runner(**options):
    messages = []
    instance = checkml.__new__(checkml)
    instance.args = SimpleNamespace(model_obj=None, model_file='', model_params='',
                                    eval_model='MVL', type='reg', seed=0,
                                    log=SimpleNamespace(write=messages.append))
    for key, value in options.items():
        setattr(instance.args, key, value)
    return instance, messages


@pytest.mark.parametrize('provided', CONFLICTS)
def test_every_conflict_stops_with_corrective_warning_before_model_access(provided, monkeypatch):
    options = dict(model_obj=UnreadableModel(), model_file='missing.joblib', model_params='missing.csv')
    instance, messages = runner(**{name: options[name] for name in provided})
    def forbidden(*args, **kwargs):
        raise AssertionError('No model file or parameter CSV may be loaded for conflicting sources.')
    monkeypatch.setattr(joblib, 'load', forbidden)
    monkeypatch.setattr(pd, 'read_csv', forbidden)
    with pytest.raises(RobertError, match='only one') as caught:
        instance.resolve_eval_model()
    for name in provided:
        assert name in str(caught.value)
    assert len(messages)==1 and 'WARNING!' in messages[0]
    assert 'Remove the extra options and try again.' in messages[0]


@pytest.mark.parametrize('source', [None, *SOURCES])
def test_single_sources_and_default_remain_usable(tmp_path, source):
    options = {}
    if source=='model_obj':
        options[source] = LinearRegression(fit_intercept=False)
    elif source=='model_file':
        path=tmp_path/'model.joblib'
        joblib.dump(LinearRegression(fit_intercept=False), path)
        options[source]=str(path)
    elif source=='model_params':
        path=tmp_path/'model.csv'
        pd.DataFrame([('model','LinearRegression'),('fit_intercept','False')], columns=['param','value']).to_csv(path,index=False)
        options[source]=str(path)
    instance, _ = runner(**options)
    params = instance.resolve_eval_model()
    if source is not None:
        assert params['fit_intercept'] is False
        assert instance.args.eval_model=='LinearRegression'
    else:
        assert params=={} and instance.args.eval_model=='MVL'


def test_python_workflow_reports_conflict_without_starting_evaluation(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    pd.DataFrame({'Name':[f'row-{i}' for i in range(20)], 'target':range(20),
                  'x':[i*.5 for i in range(20)]}).to_csv('input.csv',index=False)
    with pytest.raises(RobertError, match='Conflicting options: model_obj, model_file'):
        checkml(csv_name='input.csv', names='Name', y='target',
                model_obj=LinearRegression(), model_file='unused.joblib')
    assert not (tmp_path/'VERIFY').exists()
    assert not (tmp_path/'PREDICT').exists()
