"""Report links must resolve to the maintained guide and its current headings."""

from pathlib import Path
import re
from urllib.parse import urlsplit

import pytest

from checkml._documentation import SCORE_DOCS_PAGES, score_docs_url


@pytest.mark.parametrize('section', [None, *SCORE_DOCS_PAGES])
def test_report_link_targets_a_current_documentation_page_and_heading(section):
    target = urlsplit(score_docs_url(section))
    assert target.scheme == 'https'
    assert target.hostname == 'checkml.readthedocs.io'
    assert target.path.startswith('/en/latest/CheckML/')
    assert not target.path.endswith('/score.html')
    document = Path(__file__).resolve().parents[1] / 'docs' / target.path.removeprefix('/en/latest/')
    document = document.with_suffix('.rst')
    lines = document.read_text(encoding='utf-8').splitlines()
    if target.fragment:
        headings = [lines[index - 1] for index, line in enumerate(lines)
                    if index and line and set(line) <= set('=-~+')]
        ids = {re.sub(r'[^a-z0-9]+', '-', heading.lower()).strip('-') for heading in headings}
        assert target.fragment in ids


def test_individual_interpolation_elements_have_distinct_destinations():
    sections = ['flawed', 'cv', 'test', 'train_val_gap', 'cv_vs_test', 'stability']
    assert len({score_docs_url(section) for section in sections}) == len(sections)
