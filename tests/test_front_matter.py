"""The v5 design preserves recorded values and never crops or silently drops content."""
import copy
import json
from pathlib import Path
from types import SimpleNamespace

from PIL import Image
import pymupdf
import pytest

from checkml._front_matter import FrontMatter, from_report
from checkml.report import report
from checkml.report_utils import css_content


@pytest.fixture
def example(tmp_path):
    root = Path(__file__).parent / 'fixtures/frontpage_v5'
    data = json.loads((root / 'example.json').read_text(encoding='utf-8'))
    details = json.loads((root / 'details.json').read_text(encoding='utf-8'))
    plot = tmp_path / 'plot.png'
    Image.new('RGB', (1969, 1613), '#ebedf1').save(plot)
    data['plot'] = dict(type='image', image=str(plot))
    return data, details


def assert_inside_pages(document):
    for page in document:
        for block in page.get_text('dict')['blocks']:
            for line in block.get('lines', []):
                for span in line['spans']:
                    x0, y0, x1, y1 = span['bbox']
                    assert 0 <= x0 <= x1 <= page.rect.width + .1
                    assert 0 <= y0 <= y1 <= page.rect.height + .1


def test_reference_layout_has_two_pages_complete_warnings_and_three_checkboxes(example):
    plan = FrontMatter(*example)
    assert plan.count == 2
    with pymupdf.open(stream=plan.render(10), filetype='pdf') as doc:
        assert len(doc) == 2
        first, second = doc[0].get_text(), doc[1].get_text()
        for text in ('CheckML scores', 'Sub-scores'.upper(), '0.0', '3.0', 'CV-test split diagnostic', '47.4%', '15.8%', '36.8%', '14.7%'):
            assert text in first
        assert 'Page 1 of 10' in first and 'Page 2 of 10' in second
        assert '2 severe' in second and '11 moderate' in second
        assert len(list(doc[1].widgets())) == 3
        assert all(widget.field_value == 'Off' for widget in doc[1].widgets())
        assert_inside_pages(doc)


@pytest.mark.parametrize('shape', [(2400, 300), (300, 2400), (600, 600), (1969, 1613)])
def test_entire_plot_is_fitted_without_changing_aspect_ratio(example, tmp_path, shape):
    data, details = example
    image = tmp_path / 'varied_plot.png'
    Image.new('RGB', shape, '#8aada0').save(image)
    data['plot']['image'] = str(image)
    with pymupdf.open(stream=FrontMatter(data, details).render(2), filetype='pdf') as doc:
        embedded = next(item for item in doc[0].get_images() if (item[2], item[3]) == shape)
        rect = doc[0].get_image_rects(embedded[0])[0]
        assert rect.width / rect.height == pytest.approx(shape[0] / shape[1], rel=1e-5)
        assert rect.width <= 260 and rect.height <= 175.1
        assert_inside_pages(doc)


@pytest.mark.parametrize('value', [None, float('nan'), float('inf')])
def test_missing_scores_and_diagnostics_are_not_rendered_as_zero_or_pass(example, value):
    data, details = example
    for panel in ('interpolation', 'boundary'):
        data[panel]['score'] = value
        for row in data[panel]['items']:
            row['score'] = value
    data['interpolation']['penalty'] = value
    data['split'] = [dict(row, status='N/A', difference_pct=None) for row in data['split']]
    data['plot']['image'] = None
    with pymupdf.open(stream=FrontMatter(data, details).render(2), filetype='pdf') as doc:
        first = doc[0].get_text()
        assert first.count('N/A') >= 12
        assert 'Reliable' not in first
        assert '0.0' not in first.splitlines()
        assert 'Plot unavailable' in first
        assert_inside_pages(doc)


def test_unbounded_differences_remain_warnings(example):
    data, details = example
    data['split'][0]['difference_pct'] = float('inf')
    with pymupdf.open(stream=FrontMatter(data, details).render(2), filetype='pdf') as doc:
        assert 'unbounded' in doc[0].get_text()
        assert 'Warning' in doc[0].get_text()


def test_no_warnings_and_no_hyperparameters_keep_the_two_page_layout(example):
    data, details = example
    details['groups'] = []
    details['hyperparameters'] = {}
    data['test_points'] = 0
    plan = FrontMatter(data, details)
    assert plan.count == 2
    with pymupdf.open(stream=plan.render(2), filetype='pdf') as doc:
        assert 'No warnings were reported.' in doc[1].get_text()
        assert 'No hyperparameters were recorded.' in doc[1].get_text()
        assert len(list(doc[1].widgets())) == 3
        assert_inside_pages(doc)


def test_classification_uses_mcc_and_does_not_invent_boundary_assessments(example):
    data, details = example
    data['classification'] = True
    data['split'] = data['split'][:1]
    for key in ('cv', 'test'):
        data[key].update(fit='.5', accuracy='.8', f1='.7')
    details['problem'] = 'Classification'
    with pymupdf.open(stream=FrontMatter(data, details).render(2), filetype='pdf') as doc:
        text = doc[0].get_text()
        assert 'Not applicable (classification)' in text
        assert 'MCC' in text and 'Accuracy' in text and 'F1' in text
        assert 'Δ RMSE' not in text
        assert 'Higher y values' not in text
        assert_inside_pages(doc)


def test_long_warnings_parameters_and_unbroken_names_continue_without_loss(example):
    data, details = example
    data['file'] = 'dataset_' + 'X' * 180 + '.csv'
    details['report_name'] = 'CheckML_report_' + 'Y' * 160 + '.pdf'
    details['methods_name'] = 'CheckML_report_' + 'Z' * 160 + '_methods.docx'
    details['hyperparameters'] = {f'parameter_{i:03}': 'value_' + 'q' * 220 for i in range(25)}
    details['groups'] = [dict(label='Interpolation', warnings=[
        dict(message=f'warning_{i:03} ' + 'Explain this finding and its implications. ' * 10,
             severity='Severe' if i % 2 else 'Moderate', section='B.1') for i in range(30)])]
    details['groups'][0]['warnings'].append(dict(message='unbroken_' + 'k' * 400,
                                               severity='Moderate', section='B.2'))
    plan = FrontMatter(data, details)
    assert plan.count > 2
    with pymupdf.open(stream=plan.render(plan.count + 3), filetype='pdf') as doc:
        text = ''.join(page.get_text() for page in doc)
        for i in range(30):
            assert f'warning_{i:03}' in text
        for i in range(25):
            assert f'parameter_{i:03}' in text
        assert 'unbroken_' in text
        assert 'Evaluation details (continued)' in text
        assert sum(len(list(page.widgets())) for page in doc) == 3
        for page in list(doc)[1:]:
            assert '15 severe' in page.get_text() and '16 moderate' in page.get_text()
        assert_inside_pages(doc)


def test_front_page_replacement_keeps_later_pages_identical_and_internal_links_work(example):
    plan = FrontMatter(*example)
    try:
        from weasyprint import CSS, HTML
    except (ImportError, OSError):
        pytest.skip('Optional legacy HTML renderer is unavailable.')
    body = HTML(string=plan.placeholders() + '<h2 id="section-b">B. Existing later page</h2><p>Unchanged diagnostic details.</p>').write_pdf(
        stylesheets=[CSS(string=css_content('input.csv', 'test'))])
    with pymupdf.open(stream=body, filetype='pdf') as before:
        pixels = before[plan.count].get_pixmap().samples
        count = len(before)
    pymupdf.TOOLS.mupdf_warnings(reset=True)
    replaced = plan.replace(body)
    assert not pymupdf.TOOLS.mupdf_warnings(reset=True)
    with pymupdf.open(stream=replaced, filetype='pdf') as after:
        assert len(after) == count
        assert after[plan.count].get_pixmap().samples == pixels
        assert f'Page 1 of {count}' in after[0].get_text()
        assert len(list(after[1].widgets())) == 3
        assert any(link['kind'] == pymupdf.LINK_GOTO and link['page'] == plan.count
                   for link in after[0].get_links())


@pytest.mark.parametrize('kind,model,short_label', [
    ('reg', 'RandomForestRegressor', 'RF'),
    ('clas', 'RandomForestClassifier', 'RF'),
    ('reg', 'HistGradientBoostingRegressor', 'HGB'),
    ('clas', 'HistGradientBoostingClassifier', 'HGB'),
    ('reg', 'ExtraTreesRegressor', 'Custom'),
    ('clas', 'ExtraTreesClassifier', 'Custom'),
])
def test_report_adapter_preserves_recorded_zero_false_metrics_and_partial_totals(tmp_path, monkeypatch, kind, model, short_label):
    import pandas as pd
    monkeypatch.chdir(tmp_path)
    owner = report.__new__(report)
    owner.args = SimpleNamespace(csv_name='input.csv')
    owner.model_suffix = ''
    owner.report_pdf_name = 'CheckML_report.pdf'
    suffix = 'No PFI'
    scores = {f'{key}_{suffix}': value for key, value in dict(
        score_protocol_available=True, interp_score=6.7, extrap_score=None,
        flawed_mod_score=0, cv_score_combined=1.2, test_score_combined=1.5,
        train_val_gap_score=2., diff_scaled_rmse_score=1., cv_sd_score=1.,
        boundary_high_score=3., boundary_low_score=None, applicability_domain_score=2.,
        cv_points=17, test_points=4, total_points=21, r2_cv=.81, r2_test=.7,
        rmse_cv=1.2, rmse_test=1.5, cv_type='10x 5-fold CV',
        full_cv_diff_cv=8., full_cv_diff_high=20., full_cv_diff_low=float('nan'), full_cv_diff_ad=32.).items()}
    params = pd.DataFrame([dict(model=model, y='solubility', names='code_name',
        X_descriptors="['x']", params=json.dumps(dict(max_depth=0, bootstrap=False, custom=None, nested={})))])
    logs = dict(PREDICT=['o  Summary of results RF_No_PFI:\n',
                        '- 10x 5-fold CV : R2 = .81, MAE = .9, RMSE = 1.2\n',
                        '- Test : R2 = .7, MAE = 1.1, RMSE = 1.5\n'])
    if kind == 'clas':
        logs['PREDICT'][1:] = ['- 10x 5-fold CV : Accur. = .9, F1 score = .8, MCC = .81\n',
                              '- Test : Accur. = .8, F1 score = .7, MCC = .7\n']
    plan = from_report(owner, scores, {}, kind, suffix, 'No_PFI', params, logs)
    assert plan.details['hyperparameters'] == dict(max_depth='0', bootstrap='False', custom='None', nested='{}')
    if kind == 'reg':
        assert plan.data['cv']['mae'] == '0.9'
    else:
        assert plan.data['cv']['accuracy'] == '0.9'
        assert plan.data['cv']['f1'] == '0.8'
        assert plan.data['test']['f1'] == '0.7'
    assert plan.data['interpolation']['score'] == 6.7
    assert plan.data['boundary']['score'] is None
    assert plan.data['boundary']['items'][0]['score'] == 3.
    assert plan.data['model'] == short_label
    with pymupdf.open(stream=plan.render(plan.count), filetype='pdf') as doc:
        assert '6.7' in doc[0].get_text() and 'N/A' in doc[0].get_text()
        assert model in doc[1].get_text()
        for page in doc:
            labels = [span for block in page.get_text('dict')['blocks']
                      for line in block.get('lines', []) for span in line['spans']
                      if span['text'] == short_label and span['bbox'][1] < 110]
            assert len(labels) == 1
            assert labels[0]['size'] == pytest.approx(11.3, abs=.05)
            assert 221 <= labels[0]['bbox'][0] < labels[0]['bbox'][2] < 272
        assert 'SECTION A\nEvaluation details' in doc[1].get_text()
        assert_inside_pages(doc)


@pytest.mark.parametrize('parameters', [{}, {'alpha': 0.1, 'hidden_layer_sizes': (32, 16), 'shuffle': False}])
def test_typed_parameters_are_displayed_without_codec_metadata(example, parameters):
    from robert.utils import serialize_model_params
    from checkml._front_matter import _params
    data, details = example
    details['hyperparameters'] = _params({'params': serialize_model_params(parameters)})
    if not parameters:
        assert details['hyperparameters'] == {}
    else:
        assert details['hyperparameters']['alpha'] == '0.1'
        assert details['hyperparameters']['hidden_layer_sizes'] == '(32, 16)'
        assert details['hyperparameters']['shuffle'] == 'False'
    with pymupdf.open(stream=FrontMatter(data, details).render(2), filetype='pdf') as pdf:
        page_text = pdf[1].get_text()
        assert "kind = 'dict'" not in page_text
        assert 'items = []' not in page_text
        if not parameters:
            assert 'No hyperparameters were recorded.' in page_text
