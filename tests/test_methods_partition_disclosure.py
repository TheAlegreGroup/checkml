"""Both DOCX renderers preserve results and request partition/group disclosures."""
import copy
import importlib.util
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_COLOR_INDEX
import pytest

from checkml.methods_report import write_methods_report


@pytest.fixture(params=['native', 'web_compatibility'])
def writer(request):
    if request.param == 'native':
        return write_methods_report
    path = Path(__file__).resolve().parents[2] / 'checkml/methods_report.py'
    if not path.is_file():
        pytest.skip('The separate web compatibility checkout is not present')
    spec = importlib.util.spec_from_file_location('legacy_methods_disclosure', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.write_methods_report


def all_text(document):
    return '\n'.join([p.text for p in document.paragraphs] +
                     [' | '.join(c.text for c in r.cells) for t in document.tables for r in t.rows])


def assert_highlighted_completion(paragraph):
    assert '[COMPLETE:' in paragraph.text
    assert [r.text for r in paragraph.runs if r.font.highlight_color == WD_COLOR_INDEX.YELLOW] == ['COMPLETE:']


@pytest.mark.parametrize('kind', ['reg', 'clas'])
@pytest.mark.parametrize('custom', [False, True])
def test_author_questions_and_section_order(writer, tmp_path, kind, custom):
    result = dict(model_type=kind, score_interpolation=8.8, score_boundary=6.7,
                  raw={'user_defined_set': custom, 'r2_cv': .81},
                  cv_test=[{'check': 'Interpolation (1-6)', 'status': 'Pass', 'difference_pct': 5.9}])
    original = copy.deepcopy(result)
    document = Document(writer(tmp_path / 'example.pdf', result=result, parameters={'split': 'even'}))
    text = all_text(document)
    assert result == original
    headings = [p for p in document.paragraphs if p.style.name == 'Heading 1']
    assert [int(p.text.split('.', 1)[0]) for p in headings] == list(range(1, 9 if custom else 8))
    grouped = next(p for p in document.paragraphs if p.text.startswith('Grouped data and leakage:'))
    assert_highlighted_completion(grouped)
    assert grouped.text == (
        'Grouped data and leakage: [COMPLETE: state whether grouped or related observations were used '
        '(e.g., grouped regioselectivity predictions, combinatorial datasets, etc.). If yes, define '
        'the grouping unit and intended prediction task and describe group-aware validation or other '
        'leakage checks. If grouping or leakage was not assessed, state this explicitly]')
    assert 'Grouped data and leakage assessment' not in text
    assert 'holdout and repeated-CV procedures do not enforce group separation' not in text
    assert text.index('Evaluation methods') < text.index('Grouped data and leakage:') < text.index('Evaluation results')
    assert grouped.runs[0].bold and grouped.runs[0].text == 'Grouped data and leakage: '
    assert all(p.alignment == WD_ALIGN_PARAGRAPH.JUSTIFY for p in document.paragraphs)
    assert all(p.alignment == WD_ALIGN_PARAGRAPH.JUSTIFY
               for t in document.tables for r in t.rows for c in r.cells for p in c.paragraphs)
    for label in ('Evaluation overview:', 'Interpolation diagnostics:',
                  'Evaluation protocols and scoring:', 'Final descriptors:',
                  'Estimator hyperparameters (recorded configuration):', 'Default hyperparameters:'):
        paragraph = next(p for p in document.paragraphs if p.text.startswith(label))
        assert paragraph.runs[0].text == label + ' ' and paragraph.runs[0].bold
    assert 'Interpolation | 8.8 / 10.0' in text
    split_strategy = next(r.cells[1].text for t in document.tables for r in t.rows
                          if r.cells[0].text == 'Split strategy')
    assert split_strategy == ('User-defined' if custom else 'even')
    protocols = [p for p in document.paragraphs if p.text.startswith('Standard evaluation protocol:')]
    assert len(protocols) == (0 if custom else 1)
    if not custom:
        protocol = protocols[0]
        assert protocol.runs[0].bold and protocol.runs[0].text == 'Standard evaluation protocol: '
        assert protocol.text == (
            'Standard evaluation protocol: Standard CheckML evaluations use an EVEN response-distributed '
            'split for regression or a STRATIFIED split for classification, with a nominal 20% test fraction '
            '(subject to minimum test size), and 10-times repeated 5-fold CV on the remaining pool. '
            'The settings and counts above describe this run; unavailable or non-standard scores must '
            'not be reported as calibrated scores. A supplied Set column defines the evaluation partition '
            'instead. User-defined Set partitions, CV settings or evaluation seeds retain normal scores '
            'and warnings, with a calibration notice. A clear chemical-ML rationale, leakage checks '
            'and independent assessment of critical split dependence may help support interpretation. '
            'Descriptor selection is not rerun by standalone CheckML.')
    if custom:
        assert 'Standard CheckML evaluations use an EVEN response-distributed split' not in text
        heading = next(p for p in headings if 'User-defined partition comparison' in p.text)
        assert heading.text.endswith('authors complete')
        assert heading.runs[-1].font.highlight_color == WD_COLOR_INDEX.YELLOW
        comparison = next(p for p in document.paragraphs if p.text.startswith('Comparison with standard evaluation:'))
        assert_highlighted_completion(comparison)
        assert 'same dataset and model configuration' in comparison.text
        assert 'similar results were obtained and how similarity was judged' in comparison.text
        assert 'If no comparison was performed, explain why' in comparison.text
        assert 'give the scores and predictive metrics from both evaluations' in comparison.text
        assert text.index('CV-Test Split Diagnostic') < text.index('User-defined partition comparison') < text.index('5. Warnings')
        assert 'This diagnostic does not apply to user-defined test sets.' in text
        assert 'Recorded status:' not in text
    else:
        assert 'User-defined partition comparison' not in text
        assert 'Comparison with standard evaluation: [COMPLETE:' not in text
        assert 'Recorded status: Pass.' in text


@pytest.mark.parametrize('raw', [{}, {'seed': 7}, {'cv_type': '3x 3-fold CV'}, {'user_defined_set': False}])
def test_only_actual_custom_partitions_get_the_comparison_section(writer, tmp_path, raw):
    document = Document(writer(tmp_path / 'example.pdf', result={'raw': raw},
                               parameters={'split': 'EVEN'},
                               metadata={'curation': None}))
    text = all_text(document)
    assert 'User-defined partition comparison' not in text
    assert 'Grouped data and leakage: [COMPLETE:' in text


def test_recorded_cv_configuration_has_a_bold_inline_label(writer, tmp_path):
    document = Document(writer(tmp_path / 'example.pdf',
                               parameters={'kfold': 5, 'repeat_kfolds': 10, 'seed': 7}))
    paragraph = next(p for p in document.paragraphs if p.text.startswith('Recorded CV configuration:'))
    assert paragraph.runs[0].text == 'Recorded CV configuration: ' and paragraph.runs[0].bold
    assert '10-times repeated 5-fold CV, with random seed 7' in paragraph.text
    assert paragraph.alignment == WD_ALIGN_PARAGRAPH.JUSTIFY
