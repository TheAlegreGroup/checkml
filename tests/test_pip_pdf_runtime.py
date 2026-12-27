"""The current renderer and bundled fonts never import the native HTML stack."""
import importlib.abc
import sys

import pymupdf


def test_pdf_probe_works_when_weasyprint_cannot_be_imported(monkeypatch):
    class RejectHTML(importlib.abc.MetaPathFinder):
        def find_spec(self, fullname, path=None, target=None):
            if fullname.split('.')[0] == 'weasyprint':
                raise AssertionError('The pip-only renderer imported WeasyPrint')
    monkeypatch.setattr(sys, 'meta_path', [RejectHTML(), *sys.meta_path])
    from checkml._pdf_runtime import render_probe
    pdf = render_probe('CheckML pip PDF check')
    with pymupdf.open(stream=pdf, filetype='pdf') as document:
        assert len(document) == 1
        assert 'CheckML pip PDF check' in document[0].get_text()
        assert any('Inter' in font[3] for font in document[0].get_fonts())
