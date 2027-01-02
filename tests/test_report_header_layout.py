"""Branding and model labels must preserve the first-page report layout."""

import re
from pathlib import Path
from types import SimpleNamespace

from PIL import Image
import pymupdf
import pytest
try:
    from weasyprint import CSS, HTML
except (ImportError, OSError):
    pytest.skip('Optional legacy HTML renderer is unavailable.', allow_module_level=True)

from checkml.report import report
from checkml.report_utils import combine_cols, css_content, get_col_score


@pytest.mark.parametrize('checkml', [False, True])
def test_all_workflows_use_checkml_logo_without_moving_its_citation(checkml):
    icons = Path(__file__).resolve().parents[1] / 'src' / 'checkml' / 'report'
    renderer = report.__new__(report)
    renderer.args = SimpleNamespace(path_icons=icons)
    renderer.eval_only = checkml
    citation = '<p style="margin-top:-9px;"><br>HEADER CITATION</p>'
    markup = renderer.print_header(citation)
    filename = 'CheckML_logo.jpg'
    assert filename in markup and 'Robert_logo.jpg' not in markup
    baseline_style = 'width: auto; height: 70px; max-width: 50%; object-fit: contain; margin-top: -12px;'
    baseline = f'''<h1 style="text-align: center; margin-bottom: 0.5em;">
        <img src="{(icons / filename).as_uri()}" alt="" style="display: block;
        margin-left: auto; margin-right: auto; {baseline_style}"/>
        <span style="font-weight:bold;"></span></h1>{citation}'''
    positions = []
    for html in [baseline, markup]:
        pdf = HTML(string=html).write_pdf(stylesheets=[CSS(string=css_content('input.csv', 'test', checkml))])
        with pymupdf.open(stream=pdf, filetype='pdf') as document:
            image = document[0].get_images()[0]
            bounds = document[0].get_image_rects(image[0])[0]
            with Image.open(icons / filename) as source:
                assert bounds.width / bounds.height == pytest.approx(source.width / source.height, rel=1e-5)
            positions.append((bounds.height, document[0].search_for('HEADER CITATION')[0].y0))
    scale = 1.05 ** 2
    assert positions[1][0] == pytest.approx(positions[0][0] * scale, abs=0.01)
    assert positions[0][1] == pytest.approx(positions[1][1], abs=0.01)


def _summary_metadata(model, suffix):
    values = {'ML_model': model, 'proportion_ratio_print': 'CV:test 80:20',
              f'interp_score_{suffix}': 6.3, f'total_points_{suffix}': 166,
              f'cv_points_{suffix}': 133, f'test_points_{suffix}': 33,
              f'points_descp_ratio_{suffix}': '166:8'}
    return get_col_score('', values, suffix, 'interpolation', '')


def _render_metadata(markup):
    return HTML(string=combine_cols([markup, '<p>BOUNDARY REFERENCE</p>'], right_offset=25)).write_pdf(
        stylesheets=[CSS(string=css_content('test_checkml.csv', 'test', True))])


@pytest.mark.parametrize('suffix', ['No PFI', 'PFI'])
@pytest.mark.parametrize('model', [
    'RF', 'MVL', 'RandomForestRegressor', 'HistGradientBoostingRegressor',
    'HistGradientBoostingClassifier', 'GaussianProcessClassifier',
])
def test_model_summary_fits_one_line_without_changing_other_rows(model, suffix):
    # Independently render the requested wording at the normal size. Whether
    # it needs shrinking depends on the installed fonts, not the platform name.
    normal = (f'<p style="font-size:12px;">Model = {model}'
              '&nbsp;&nbsp;&middot;&nbsp;&nbsp;CV:test = 80:20</p>')
    with pymupdf.open(stream=_render_metadata(normal), filetype='pdf') as reference:
        normal_fits = any('Model' in line and '80:20' in line
                         for line in reference[0].get_text().splitlines())
    with pymupdf.open(stream=_render_metadata(_summary_metadata(model, suffix)), filetype='pdf') as document:
        assert len(document) == 1
        page = document[0]
        lines = [line for block in page.get_text('dict')['blocks'] if 'lines' in block
                 for line in block['lines']]
        model_lines = [line for line in lines
                       if any('Model' in span['text'] for span in line['spans'])]
        assert len(model_lines) == 1
        model_line = model_lines[0]
        text = re.sub(r'\s+', ' ', ''.join(span['text'] for span in model_line['spans']))
        assert text == f'Model = {model} \u00b7 CV:test = 80:20'
        sizes = [span['size'] for span in model_line['spans']]
        if normal_fits:
            assert sizes == pytest.approx([9.] * len(sizes), abs=.01)
        else:
            assert max(sizes) < 9.
        column_right = page.search_for('BOUNDARY REFERENCE')[0].x0 - 25*.75
        assert model_line['bbox'][2] <= column_right + .1
        points = page.search_for('Points = 166')[0]
        points_spans = [span for line in lines for span in line['spans'] if 'Points =' in span['text']]
        assert points_spans[0]['size'] == pytest.approx(9.)
        with pymupdf.open(stream=_render_metadata(_summary_metadata('RF', suffix)), filetype='pdf') as control:
            assert points.y0 == pytest.approx(control[0].search_for('Points = 166')[0].y0, abs=.05)


@pytest.mark.parametrize('reason,unavailable', [
    (None, ()), ('nonfinite_metrics', ('interp_score', 'extrap_score')),
    ('nonfinite_metrics', ('interp_score',)), ('nonfinite_metrics', ('extrap_score',)),
    ('cv', ()), ('user_set', ()), ('split', ()),
])
def test_regression_first_page_keeps_subscores_metrics_and_notes_together(tmp_path, monkeypatch, reason, unavailable):
    monkeypatch.chdir(tmp_path)
    icons = Path(__file__).resolve().parents[1] / 'robert/report'
    renderer = report.__new__(report)
    renderer.args = SimpleNamespace(path_icons=icons)
    renderer.model_suffix = ''
    renderer.spacing_PFI = '&nbsp;' * 4
    renderer.eval_only = False
    suffix = 'No PFI'
    scores = {'ML_model': 'HistGradientBoostingRegressor', 'proportion_ratio_print': 'CV:test 78:22'}
    scores.update({f'{key}_{suffix}': value for key, value in {
        'score_available': reason is None, 'score_unavailable_reason': reason,
        'interp_score': 6.3, 'extrap_score': 4.2, 'total_points': 23,
        'cv_points': 18, 'test_points': 5, 'points_descp_ratio': '18:6',
        'cv_type': '1x 5-fold CV',
        'score_protocol_available': reason in (None, 'nonfinite_metrics'),
    }.items()})
    for key in unavailable:
        scores[f'{key}_{suffix}'] = None
    monkeypatch.setattr(renderer, 'calculate_scores', lambda *args: scores)
    (tmp_path / 'PREDICT').mkdir()
    (tmp_path / 'PREDICT/PREDICT_data.dat').write_text(
        '   o  Summary of results RF_No_PFI:\n'
        '      -  Points CV (train+valid.):Test = 18:5\n'
        '      -  Proportion CV (train+valid.):Test = 78:22\n'
        '      -  Number of descriptors = 6\n'
        '      -  Proportion (train+valid.) points:descriptors = 18:6\n'
        '      -  10x 5-fold CV : R2 = .43, MAE = 4.7, RMSE = 6.4\n'
        '      -  Test : R2 = .17, MAE = 3.8, RMSE = 5.4\n')
    Image.new('RGB', (800, 700), 'white').save(tmp_path / 'PREDICT/Results_RF_No_PFI.png')
    header = renderer.print_header('<p style="margin-top:-9px;"><br>ROBERT v 2.3.0<br>'
                                   'Please cite ROBERT and CheckML.</p>')
    score_html, metrics_html, _ = renderer.print_score({}, 'reg', suffix, 'No_PFI')
    markup = header + score_html + metrics_html + '<div style="page-break-before:always;">Evaluation setup</div>'
    pdf = HTML(string=markup).write_pdf(stylesheets=[CSS(string=css_content('input.csv', 'test'))])
    with pymupdf.open(stream=pdf, filetype='pdf') as document:
        assert len(document) == 2
        first_page = document[0].get_text()
        for text in ('10x 5-fold CV', 'Test :', 'Sub-scores',
                     'CV-Test Split Diagnostic', 'Scores are indicative, not quantitative',
                     'whether the limitation'):
            assert text in first_page
        assert 'Evaluation setup' in document[1].get_text()
        # All first-page content stays above the bottom margin, including the metrics plot and boundary icons.
        for image in document[0].get_images():
            assert all(rect.y1 < document[0].rect.height - 56 for rect in document[0].get_image_rects(image[0]))


@pytest.mark.parametrize('model_name', ['RandomForestRegressor', 'HistGradientBoostingRegressor'])
def test_checkml_long_model_names_keep_section_a_on_first_page(tmp_path, monkeypatch, model_name):
    import numpy as np
    import pandas as pd
    from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor
    from checkml._workflow import checkml

    monkeypatch.chdir(tmp_path)
    rng = np.random.default_rng(42)
    features = rng.normal(size=(166, 8))
    frame = pd.DataFrame(features, columns=[f'x{i}' for i in range(8)])
    frame['Name'] = [f'mol-{i:03}' for i in range(166)]
    frame['target'] = 3*features[:, 0] - features[:, 1] + rng.normal(0, .1, 166)
    frame.to_csv('input.csv', index=False)
    estimator = (RandomForestRegressor(n_estimators=8, max_depth=3, random_state=0)
                 if model_name == 'RandomForestRegressor'
                 else HistGradientBoostingRegressor(max_iter=8, max_depth=3, random_state=0))
    checkml(csv_name='input.csv', y='target', names='Name', model_obj=estimator,
            debug_report=True, ml_workers=1)
    with pymupdf.open('CheckML_report.pdf') as document:
        first_page = document[0].get_text()
        assert model_name in document[1].get_text()
        for text in ('Model metrics', '10 × 5-fold CV', 'Test set',
                     'CV-test split diagnostic', 'Scores are indicative'):
            assert text in first_page
        assert first_page.count('SUB-SCORES') == 2
        assert 'Evaluation setup' in document[1].get_text()
