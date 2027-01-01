"""Custom evaluations keep normal scores and a compact yellow calibration notice."""
import copy
import json
from pathlib import Path
from types import SimpleNamespace

import fitz
import numpy as np
import pandas as pd
import pytest
from PIL import Image
from sklearn.linear_model import LinearRegression, LogisticRegression

from checkml._front_matter import FrontMatter
from checkml._split_protocol import evaluation_notice, USER_SET_WARNING, CUSTOM_CV_WARNING, CUSTOM_SEED_WARNING
from checkml._workflow import checkml
from checkml.report import report
from test_nonfinite_scores import _complete_regression_logs


@pytest.mark.parametrize('setting', ['set', 'repeats', 'folds', 'seed', 'combined'])
def test_custom_settings_keep_scores_and_record_notice(tmp_path, monkeypatch, setting):
    monkeypatch.chdir(tmp_path)
    logs = _complete_regression_logs()
    renderer = report.__new__(report)
    renderer.report_seed = 7 if setting in ('seed', 'combined') else 0
    renderer.report_split = 'auto'
    if setting in ('set', 'combined'):
        Path('CHECKML').mkdir()
        Path('CHECKML/CHECKML_data.dat').write_text("Using the 'Set' column\n", encoding='utf-8')
        logs['PREDICT'] = [line.replace('80:20', '70:30') for line in logs['PREDICT']]
    cv = '3x 3-fold CV' if setting=='combined' else '3x 5-fold CV' if setting=='repeats' else '10x 3-fold CV' if setting=='folds' else '10x 5-fold CV'
    logs['PREDICT'] = [line.replace('10x 5-fold CV', cv) for line in logs['PREDICT']]
    scores = renderer.calculate_scores(logs, 'reg', 'No PFI')
    assert scores['score_available_No PFI']
    assert scores['score_protocol_available_No PFI']
    assert scores['interp_score_No PFI']==10.
    assert scores['extrap_score_No PFI']==10.
    assert scores['score_calibrated_No PFI'] is False
    assert evaluation_notice(scores, 'No PFI')['warnings']


@pytest.mark.parametrize('setting', ['set', 'cv', 'seed', 'combined'])
def test_notice_is_yellow_and_entire_score_template_stays_on_first_page(tmp_path, setting):
    root = Path(__file__).parent/'fixtures/frontpage_v5'
    data=json.loads((root/'example.json').read_text(encoding='utf-8'))
    details=json.loads((root/'details.json').read_text(encoding='utf-8'))
    image=tmp_path/'plot.png'
    Image.new('RGB',(800,700),'#ebedf1').save(image)
    data['plot']=dict(type='image',image=str(image))
    scores={'cv_type_X':'3x 3-fold CV' if setting in ('cv','combined') else '10x 5-fold CV',
            'seed_X':7 if setting in ('seed','combined') else 0,
            'user_defined_set_X':setting in ('set','combined')}
    data['evaluation_notice']=evaluation_notice(scores,'X')
    data['user_defined_set']=scores['user_defined_set_X']
    plan=FrontMatter(data,details)
    with fitz.open(stream=plan.render(2),filetype='pdf') as pdf:
        assert len(pdf)==2
        first=' '.join(pdf[0].get_text().split())
        for label in (data['evaluation_notice']['title'],'Scores may not be calibrated',
                      'Model metrics','CV-test split diagnostic','Scores are indicative','Page 1 of 2'):
            assert label in first
        if data['user_defined_set']:
            assert 'NOT APPLICABLE' in first
            assert 'This diagnostic does not apply to user-defined test sets.' in first
            assert 'Assessment' not in first
        else:
            for label in ('Reliable','Semi-reliable','Unreliable'):
                assert label in first
        assert any(shape.get('fill') and np.allclose(shape['fill'],[1,248/255,220/255],atol=.002)
                   for shape in pdf[0].get_drawings())
        for block in pdf[0].get_text('dict')['blocks']:
            for line in block.get('lines',[]):
                for span in line['spans']:
                    x0,y0,x1,y1=span['bbox']
                    assert 0<=x0<x1<=pdf[0].rect.width+.1
                    assert 0<=y0<y1<=pdf[0].rect.height+.1
        assert pdf[0].search_for(data['evaluation_notice']['title'])[0].y1 < pdf[0].search_for('Interpolation')[0].y0


@pytest.mark.parametrize('kind',['reg','clas'])
def test_custom_set_cv_seed_reach_pdf_and_json_with_normal_scores(tmp_path,monkeypatch,kind):
    monkeypatch.chdir(tmp_path)
    rng=np.random.default_rng(42)
    x=rng.normal(size=(60,2))
    y=2*x[:,0]+x[:,1]+rng.normal(0,.15,60)
    if kind=='clas': y=(y>np.median(y)).astype(int)
    frame=pd.DataFrame(x,columns=['x1','x2'])
    frame['target']=y
    frame['Name']=[f'row-{i:02}' for i in range(len(frame))]
    frame['Set']=['Test' if i%4==0 else 'Training' for i in range(len(frame))]
    frame.to_csv('input.csv',index=False)
    model=LinearRegression() if kind=='reg' else LogisticRegression(max_iter=1000,random_state=0)
    run=checkml(csv_name='input.csv',names='Name',y='target',type=kind,model_obj=model,
                seed=7,kfold=3,repeat_kfolds=3)
    result=run.results['No PFI']
    assert result.score_available and result.score_interpolation is not None
    if kind=='reg': assert result.score_boundary is not None
    assert result.raw['user_defined_set'] is True
    assert result.raw['score_calibrated'] is False
    assert {USER_SET_WARNING,CUSTOM_CV_WARNING,CUSTOM_SEED_WARNING}.issubset(result.warnings.moderate)
    with fitz.open(result.pdf) as pdf:
        first=' '.join(pdf[0].get_text().split())
        for label in ('User-defined evaluation settings','Scores may not be calibrated',
                      '3 repetitions and 3 folds','evaluation seed is 7','Scores are indicative'):
            assert label in first
        assert 'Score not available' not in first
        assert 'This diagnostic does not apply to user-defined test sets.' in first
        assert 'Assessment' not in first
    saved=json.loads(Path('CHECKML/checkml_results.json').read_text(encoding='utf-8'))['No PFI']
    assert saved['score_interpolation']==result.score_interpolation
    assert saved['warnings']['moderate']==result.warnings.moderate
