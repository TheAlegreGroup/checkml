"""Custom holdouts get a neutral notice, preserving the front-page geometry."""
import copy

import pymupdf
import pytest

from checkml._front_matter import FrontMatter
from checkml._split_protocol import evaluation_notice
from test_front_matter import example, assert_inside_pages


@pytest.mark.parametrize('kind', ['reg', 'clas'])
@pytest.mark.parametrize('custom_settings', [False, True])
def test_custom_set_replaces_diagnostic_rows_with_neutral_card(example, kind, custom_settings):
    data, details = example
    data['user_defined_set'] = True
    data['classification'] = kind == 'clas'
    settings = {'user_defined_set_X': True}
    if custom_settings:
        settings.update(cv_type_X='3x 3-fold CV', seed_X=7)
    data['evaluation_notice'] = evaluation_notice(settings, 'X', kind)
    original = copy.deepcopy(data)
    plan = FrontMatter(data, details)
    with pymupdf.open(stream=plan.render(plan.count), filetype='pdf') as pdf:
        assert len(pdf) == 2
        first = ' '.join(pdf[0].get_text().split())
        assert 'CV-test split diagnostic' in first
        assert 'NOT APPLICABLE' in first
        assert 'User-defined test set' in first
        assert 'This diagnostic does not apply to user-defined test sets.' in first
        for text in ('Assessment', 'Reliability', 'Split warning', 'Change in CV', '47.4%', '15.8%', '36.8%', '14.7%'):
            assert text not in first
        assert 'Model metrics' in first and 'Scores are indicative' in first
        assert 'Scores may not be calibrated' in first
        assert_inside_pages(pdf)
    assert data == original


def test_custom_set_keeps_model_metrics_positions_and_later_page_unchanged(example):
    data, details = example
    data['evaluation_notice'] = evaluation_notice({'user_defined_set_X': True}, 'X')
    normal = FrontMatter(data, details)
    custom = FrontMatter(dict(data, user_defined_set=True), details)
    with pymupdf.open(stream=normal.render(2), filetype='pdf') as before:
        with pymupdf.open(stream=custom.render(2), filetype='pdf') as after:
            for text in ('Model metrics', 'CV-test split diagnostic', 'CheckML scores', 'Scores are indicative'):
                assert before[0].search_for(text) == after[0].search_for(text)
            for rect in before[0].search_for('Model metrics'):
                left = pymupdf.Rect(0, rect.y0 - 5, 296, 700)
                assert before[0].get_pixmap(clip=left).samples == after[0].get_pixmap(clip=left).samples
            assert before[1].get_pixmap().samples == after[1].get_pixmap().samples


@pytest.mark.parametrize('setting', ['cv', 'seed'])
def test_nonstandard_cv_or_seed_alone_preserves_the_split_diagnostic(example, setting):
    data, details = example
    settings = {'cv_type_X': '3x 3-fold CV'} if setting == 'cv' else {'seed_X': 7}
    data['evaluation_notice'] = evaluation_notice(settings, 'X')
    with pymupdf.open(stream=FrontMatter(data, details).render(2), filetype='pdf') as pdf:
        text = pdf[0].get_text()
        assert '47.4%' in text and 'Assessment' in text
        assert 'User-defined test set' not in text
