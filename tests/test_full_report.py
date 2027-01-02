"""Exercise the whole supplied layout with native-sized plots and recorded edge cases."""
import copy
import json
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
from PIL import Image
import pymupdf
import pytest

from checkml._front_matter import FrontMatter
from checkml import _frontpage_primitives as primitives
from checkml._full_report import FullReport, PLOT_WIDTH, PLOT_HEIGHT, number, from_report


@pytest.fixture
def example(tmp_path):
    root = Path(__file__).parent / 'fixtures'
    load = lambda folder, name: json.loads((root / folder / (name + '.json')).read_text(encoding='utf-8'))
    first, details = [load('frontpage_v5', name) for name in ('example', 'details')]
    b, findings, reference = [load('report_v5', name) for name in ('section_b', 'sections_cde', 'reference')]
    shape_index = 0
    for data in (b, findings):
        for key in data['plots']:
            path = tmp_path / (key + '.png')
            shape = [(2400, 300), (300, 2400), (600, 600), (1969, 1613)][shape_index % 4]
            Image.new('RGB', shape, (100 + shape_index * 4, 140, 180)).save(path)
            data['plots'][key] = str(path)
            shape_index += 1
    first['plot'] = dict(type='image', image=b['plots']['test'])
    findings['_linear'] = True
    findings['_descriptors'] = [row['descriptor'] for row in findings['equation']['terms']]
    reference['_commands'] = ['pip install checkml==1.0.0', 'checkml --csv_name input.csv', reference['prediction']['command']]
    return first, details, b, findings, reference


def render(example):
    first, details, b, findings, reference = example
    return FullReport(FrontMatter(first, details), b, findings, reference).render_full()


def assert_inside(document):
    for i, page in enumerate(document):
        for block in page.get_text('dict')['blocks']:
            for line in block.get('lines', []):
                for span in line['spans']:
                    x0, y0, x1, y1 = span['bbox']
                    assert 0 <= x0 <= x1 <= page.rect.width + .2, (i, span)
                    assert 0 <= y0 <= y1 <= page.rect.height + .2, (i, span)
        for link in page.get_links():
            if link['kind'] == pymupdf.LINK_GOTO:
                assert 0 <= link['page'] < len(document)


def test_complete_ten_page_layout_headings_forms_navigation_and_requested_wrap(example):
    with pymupdf.open(stream=render(example), filetype='pdf') as doc:
        assert len(doc) == 10
        first = doc[0].get_text()
        assert 'SECTION A\nCheckML scores' in first
        assert 'Scores guide interpretation of the evaluation; they are not intended as quantitative measures of model quality.\nA low score does not make a model unusable: assess whether the limitation matters for its intended use.' in first
        assert 'SECTION A\nEvaluation details' in doc[1].get_text()
        for page in (doc[2], doc[3]):
            assert 'SECTION B\n' in page.get_text()
            assert 'ADVANCED SCORE ANALYSIS' not in page.get_text()
        for page, section in [(4, 'C'), (5, 'D'), (6, 'E'), (7, 'F & G'), (8, 'H & I')]:
            text = doc[page].get_text()
            assert 'SECTION' in text and section in text
            assert '/   SOLUBILITY' not in text
        assert 'MISCELLANEOUS' in doc[9].get_text()
        assert len(list(doc[1].widgets())) == 3
        assert len(list(doc[7].widgets())) == 1
        assert all(w.field_value == 'Off' for w in doc[1].widgets())
        assert any(link['kind'] == pymupdf.LINK_GOTO and link['page'] == 2 for link in doc[0].get_links())
        for index, page in enumerate(doc, 1):
            assert f'Page {index} of 10' in page.get_text()
        assert_inside(doc)


def test_all_plot_shapes_are_bounded_and_keep_entire_aspect_ratio(example):
    with pymupdf.open(stream=render(example), filetype='pdf') as doc:
        for page in list(doc)[2:7]:
            plots = [info for info in page.get_image_info() if info['width'] >= 300 and info['height'] >= 300]
            assert plots
            for info in plots:
                rect = pymupdf.Rect(info['bbox'])
                assert rect.width <= PLOT_WIDTH + .1
                assert rect.height <= PLOT_HEIGHT + .1
                assert rect.width / rect.height == pytest.approx(info['width'] / info['height'], rel=1e-5)
        assert_inside(doc)


def test_missing_metrics_images_and_zero_test_count_are_explicit(example):
    first, details, b, findings, reference = example
    for panel in ('interpolation', 'boundary'):
        first[panel]['score'] = None
        for item in first[panel]['items']:
            item['score'] = None
    first['interpolation']['penalty'] = None
    first['test_points'] = 0
    b['plots'] = dict.fromkeys(b['plots'], '')
    for key in ('cv_scaled_rmse_pct', 'test_scaled_rmse_pct', 'validation_to_train_rmse', 'test_to_cv_scaled_rmse', 'leverage_scaled_rmse_pct'):
        b[key] = number(None)
    for fold in b['folds']:
        for key in fold:
            if key not in ('which', 'score_parts'):
                fold[key] = number(None)
        fold['score_parts'] = [number(None)] * 3
    b['stability'] = {key: number(None) for key in b['stability']}
    findings['plots'] = dict.fromkeys(findings['plots'], '')
    findings['_distribution_available'] = False
    findings['_outliers_available'] = False
    findings['_linear'] = False
    findings['strongest_pair'] = None
    with pymupdf.open(stream=render(example), filetype='pdf') as doc:
        text = ''.join(page.get_text() for page in doc)
        assert 'Plot unavailable' in text
        assert text.count('N/A') > 20
        assert 'nan' not in text.lower() and 'inf%' not in text.lower()
        assert 'Outlier counts were not recorded.' in text
        assert 'four equal-width interval counts were not recorded' in text
        assert 'Linear model equation' not in doc[5].get_text()
        assert_inside(doc)


def test_classification_has_mcc_without_invented_regression_metrics(example):
    first, details, b, findings, reference = example
    first['classification'] = True
    first['split'] = first['split'][:1]
    for key in ('cv', 'test'):
        first[key].update(accuracy='.8', f1='.7', fit='.5')
    b.update(classification_gap=number(.1), classification_cv_test_gap=number(.2))
    b['stability'].update(test_disagreement=number(3), cv_disagreement=number(5), mcc_cv_pct=number(8))
    with pymupdf.open(stream=render(example), filetype='pdf') as doc:
        assert 'MCC (CV)' in doc[2].get_text()
        assert 'Scaled RMSE' not in doc[2].get_text()
        assert 'Not applicable (classification)' in doc[2].get_text()
        assert 'Test disagreement' in doc[3].get_text()
        assert 'Class distribution' in doc[4].get_text()
        assert 'Not applicable to classification' in doc[6].get_text()
        assert_inside(doc)


def test_long_warnings_commands_names_and_glossary_continue_without_loss(example):
    first, details, b, findings, reference = example
    details['groups'] = [dict(label='Interpolation', warnings=[
        dict(message=f'warning_{i:03} ' + 'Explain this finding. ' * 35, severity='Moderate', section='B.1') for i in range(25)])]
    findings['equation']['terms'][0]['descriptor'] = 'descriptor_' + 'X' * 180
    reference['_commands'][1] = 'checkml --csv_name "input with spaces.csv" --names Name --y Target --model_params configuration.csv --ml_workers 1'
    reference['abbreviations'].update({f'ZZ_{i:02}': f'Additional glossary value {i}' for i in range(16)})
    with pymupdf.open(stream=render(example), filetype='pdf') as doc:
        assert len(doc) > 10
        text = ''.join(page.get_text() for page in doc)
        collapsed = ''.join(text.split())
        for i in range(25):
            assert f'warning_{i:03}' in text
        assert ''.join(reference['_commands'][1].split()) in collapsed
        assert findings['equation']['terms'][0]['descriptor'] in collapsed
        assert 'Additional glossary value 15' in text
        assert sum(len(list(page.widgets() or [])) for page in doc) == 4
        assert f'Page 1 of {len(doc)}' in doc[0].get_text()
        assert_inside(doc)


@pytest.mark.parametrize('estimator', ['RandomForestRegressor', 'LinearRegression'])
@pytest.mark.parametrize('descriptor_count', [6, 7, 19])
def test_saved_adapter_retains_full_descriptor_lists_screening_and_new_predictions(example, tmp_path, monkeypatch, estimator, descriptor_count):
    monkeypatch.chdir(tmp_path)
    first, details, b, findings, reference = example
    descriptors = [f'feature_{i:02}' for i in range(descriptor_count)]
    owner = SimpleNamespace(eval_only=False, matches_suffix=lambda *args: True, _filter_by_model=lambda paths: paths,
                            report_run_context=dict(command='robert --csv_name input.csv --y target --names id', python='3.14', seconds=1, os='Example OS'))
    params = pd.DataFrame([dict(model=estimator, y='target', names='id', X_descriptors=repr(descriptors))])
    sections = dict(F='<p>Saved screening result</p><img src="' + (primitives.ASSETS / 'GENERATE.png').as_uri() + '">',
                    J='<p>Prediction for example 123: 2.50</p>')
    logs = {}
    if estimator == 'LinearRegression':
        logs['PREDICT'] = ['o  Linear model equation (standardized descriptors)\n',
                           'y = 1 ' + ' '.join('+ 0.1*z(' + name + ')' for name in descriptors) + '\n',
                           'o  Linear model equation (original units of the descriptors)\n',
                           'y = 2 ' + ' '.join('+ 0.2*' + name for name in descriptors) + '\n']
    plan = from_report(FrontMatter(first, details), owner, {}, {}, 'reg', 'No PFI', 'No_PFI', params, logs, sections)
    assert plan.findings['_linear'] == (estimator == 'LinearRegression')
    assert not plan.findings['_distribution_available']
    assert not any(spec['kind'] == 'images' for spec in plan.extras)
    with pymupdf.open(stream=plan.render_full(), filetype='pdf') as doc:
        text = ''.join(page.get_text() for page in doc)
        for name in descriptors:
            assert name in text
        assert 'Saved screening result' in text
        assert 'Prediction for example 123: 2.50' in text
        prediction_page = ' '.join(next(page.get_text() for page in doc if 'Prepare a new CSV file' in page.get_text()).split())
        if descriptor_count > 6:
            assert f'This model uses {descriptor_count} descriptors.' in prediction_page
            assert 'Use the complete list in "Additional model descriptors" above.' in prediction_page
            assert 'following descriptor columns' not in prediction_page
            assert 'feature_00' not in prediction_page
            assert 'Complete descriptor list for new predictions' not in text
            appendix = ''.join(page.get_text() for page in doc if 'Additional model descriptors' in page.get_text()
                               and 'Linear model equation' not in page.get_text()
                               and 'Prepare a new CSV file' not in page.get_text())
            assert all(name in appendix for name in descriptors)
        else:
            assert 'following descriptor columns' in prediction_page
            assert 'feature_00' in prediction_page
            assert 'Additional model descriptors' not in text
        if estimator == 'LinearRegression':
            if descriptor_count > 6:
                assert 'Linear model equation (continued)' in text
                assert 'remaining coefficients appear' in text
                assert f'{descriptors[-1]}: standardized coefficient 0.1; original-unit coefficient 0.2' in text
            else:
                assert 'Linear model equation' in text
        else:
            assert 'Linear model equation' not in text
        assert 'recorded in its own report section' in text or 'shown in its own report section' in text
        assert_inside(doc)
