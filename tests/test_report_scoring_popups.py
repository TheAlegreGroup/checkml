"""Section B's PDF notes must retain every scoring reward and penalty."""

from collections import Counter
from html.parser import HTMLParser
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import unquote

import pymupdf
import pytest
try:
    from weasyprint import HTML
except (ImportError, OSError):
    pytest.skip('Optional legacy HTML renderer is unavailable.', allow_module_level=True)

from checkml.report import report
from checkml import report_utils as scoring


class ScoringLinks(HTMLParser):
    def __init__(self, markup):
        super().__init__()
        self.criteria = []
        self.feed(markup)

    def handle_starttag(self, tag, attrs):
        uri = dict(attrs).get('href', '')
        if tag == 'a' and uri.startswith(scoring.SCORE_INFO_SCHEME):
            self.criteria.append(unquote(uri[len(scoring.SCORE_INFO_SCHEME):]))


@pytest.fixture(params=['reg', 'clas'])
def section_b(request):
    kind = request.param
    renderer = report.__new__(report)
    renderer.args = SimpleNamespace(path_icons=Path(scoring.__file__).parent / 'report')
    suffix = 'No PFI'
    values = {f'factor_scaled_rmse_{suffix}': 1.5}
    rows = {
        'flawed': scoring.adv_flawed(suffix, values, '', kind),
        'cv': scoring.adv_predict(renderer, suffix, values, '', kind),
        'test': scoring.adv_test(renderer, suffix, values, '', kind),
        'gap': scoring.adv_train_val_gap(renderer, suffix, values, '', kind),
        'cv_test_gap': scoring.adv_diff_test(renderer, suffix, values, '', kind),
        'stability': scoring.adv_cv_sd(renderer, suffix, values, '', kind),
    }
    if kind == 'reg':
        for side, render in [('high', scoring.adv_sorted_cv_high), ('low', scoring.adv_sorted_cv_low)]:
            for label, markup in zip(('predictions', 'rank', 'degradation'), render(renderer, suffix, values, '')):
                rows[f'{side}_{label}'] = markup
        rows['applicability'] = scoring.adv_applicability_domain(renderer, suffix, values, '')
    criteria = {name: ScoringLinks(markup).criteria for name, markup in rows.items()}
    assert all(len(items) == 1 for items in criteria.values())
    return kind, rows, {name: items[0] for name, items in criteria.items()}


def test_all_section_b_rewards_penalties_and_combination_rules_are_present(section_b):
    kind, _, notes = section_b
    assert len(notes) == (13 if kind == 'reg' else 6)
    flawed = notes['flawed']
    assert f'Scoring from {-8 if kind == "reg" else -6} to 0' in flawed
    assert '0 if ≥ 45%, -1 at 30%, -2 if ≤ 15%' in flawed
    assert 'sum of the applicable penalties; no rewards' in flawed
    assert 'N/A tests are omitted.' in flawed
    if kind == 'clas':
        assert 'If original CV MCC = 0: -2 per applicable test, regardless of its result.' in flawed
    else:
        assert 'Undefined relative degradation (original CV = 0) is omitted.' in flawed

    for name in ('cv', 'test'):
        text = notes[name]
        if kind == 'reg':
            assert '+2 if ≤ 10%, +1 at 20%, 0 if ≥ 30%' in text
            assert f'Penalty - {"Q²" if name == "cv" else "R²"}' in text
            assert '0 if ≥ 0.8, -1 at 0.6, -2 if ≤ 0.4' in text
            assert 'reward + penalty, bounded to 0-2' in text
            assert 'No additional penalty' not in text
        else:
            assert 'MCC: +2 if ≥ 0.6, +1 at 0.3, 0 if ≤ 0' in text
            assert 'No additional penalty' in text
            assert 'Penalty -' not in text

    for name in ('gap', 'cv_test_gap'):
        text = notes[name]
        assert ('+2 if ≤ 1.25, +1 at 1.5, 0 if ≥ 1.75' if kind == 'reg' else
                'absolute ΔMCC: +2 if ≤ 0.15, +1 at 0.30, 0 if ≥ 0.45') in text
        assert 'No additional penalty' in text

    stability = notes['stability']
    assert '+2 if ≤ 15%, +1 at 25%, 0 if ≥ 35%' in stability
    assert 'average of (a), (b) and (c), rounded to one decimal' in stability
    if kind == 'clas':
        assert 'No additional penalty' in stability
        assert 'Spearman' not in stability
        return

    assert '+2 if ≤ 25%, +1 at 50%, 0 if ≥ 75%' in stability
    assert 'max(low/high, high/low)' in stability
    assert '0 if ≤ 1.25, -1 at 1.5, -2 if ≥ 1.75' in stability
    assert 'undefined or zero ratio: -2' in stability
    assert 'Spearman in each half: 0 if ≥ 0.3, -1 at 0.05, -2 if ≤ -0.2' in stability
    assert 'most severe of these penalties, bounded to 0-2' in stability
    assert 'No additional penalty' not in stability
    for side in ('high', 'low'):
        predictions, rank, degradation = (notes[f'{side}_{item}'] for item in ('predictions', 'rank', 'degradation'))
        assert '+2 if ≤ 10%, +1 at 20%, 0 if ≥ 30%' in predictions
        assert 'crossing rate: 0 if ≥ 80%, -1 at 50%, -2 if ≤ 20%' in predictions
        assert 'reward + penalty, bounded to 0-2' in predictions
        assert 'Spearman rank: +1 if ≥ 0.5, +0.5 at 0.35, 0 if ≤ 0.2' in rank
        assert 'lower of the predicted/observed SD and range ratios' in rank
        assert '0 if ≥ 0.5, -0.5 at 0.35, -1 if ≤ 0.2' in rank
        assert 'reward + penalty, bounded to 0-1' in rank
        assert 'extreme 20% scaled RMSE / its remaining 80% scaled RMSE' in degradation
        assert '+1 if ≤ 1.5x, +0.5 at 1.625x, 0 if ≥ 1.75x' in degradation
        assert 'No additional penalty' in degradation
    assert '+2 if ≤ 10%, +1 at 20%, 0 if ≥ 30%' in notes['applicability']
    assert 'No additional penalty' in notes['applicability']


def test_pdf_annotations_keep_all_scoring_text_and_leave_report_body_unchanged(section_b):
    _, rows, expected = section_b
    original = HTML(string=''.join(rows.values())).write_pdf()
    annotated = scoring.add_score_info_popups(original)
    with pymupdf.open(stream=original, filetype='pdf') as before, pymupdf.open(stream=annotated, filetype='pdf') as after:
        assert [page.get_text() for page in before] == [page.get_text() for page in after]
        annotations = [note for page in after for note in page.annots() or ()]
        assert Counter(note.info['content'] for note in annotations) == Counter(expected.values())
        assert all(note.info['title'] == 'Scoring criteria' for note in annotations)
        assert not any(link.get('uri', '').startswith(scoring.SCORE_INFO_SCHEME)
                       for page in after for link in page.get_links())
