"""Batch PDF resource reuse preserves rendering and expires between runs."""
import fitz
from PIL import Image

from checkml import report_utils


def pages(pdf):
    with fitz.open(stream=pdf, filetype='pdf') as document:
        return [(page.get_text(), tuple(page.rect), page.get_pixmap().samples) for page in document]


def test_pdf_batch_resources_and_rendering(tmp_path):
    import pytest
    try:
        from weasyprint import HTML
    except (ImportError, OSError):
        pytest.skip('Optional legacy HTML renderer is unavailable.')
    css = tmp_path / 'style.css'
    css.write_text('body { font-family: sans-serif; color: #123456 }')
    picture = tmp_path / 'picture.png'
    Image.new('RGB', (32, 32), 'red').save(picture)
    html = f'<h1>Reproducible report</h1><p>CV score: 0.602</p><img src="{picture.as_uri()}">'
    expected = pages(report_utils.make_pdf(html, HTML, [str(css)]))
    @report_utils.pdf_batch
    def render():
        first = pages(report_utils.make_pdf(html, HTML, [str(css)]))
        second = pages(report_utils.make_pdf(html, HTML, [str(css)]))
        resources = report_utils._pdf_resources.get()
        assert len(resources['css']) == 1
        assert resources['fonts'] is not None
        assert resources['images']
        return first, second
    assert render() == (expected, expected)
    assert report_utils._pdf_resources.get() is None
    Image.new('RGB', (32, 32), 'blue').save(picture)
    changed = render()
    assert changed[0] != expected
    assert changed[0] == changed[1]
