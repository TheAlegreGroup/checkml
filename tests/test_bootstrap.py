"""Install the first paired source releases without requiring either on PyPI."""
from contextlib import nullcontext
from pathlib import Path
import runpy
import subprocess
from urllib.error import HTTPError
import urllib.request

import pytest


@pytest.mark.parametrize('published', [True, False])
def test_backend_and_local_checkml_are_resolved_together(monkeypatch, published):
    root = Path(__file__).resolve().parents[1]
    calls = []
    monkeypatch.delenv('CHECKML_BOOTSTRAP_ROBERT_REF', raising=False)

    def index(url, **kwargs):
        assert url == 'https://pypi.org/pypi/robert/2.4.0/json'
        if not published:
            raise HTTPError(url, 404, 'not published', {}, None)
        return nullcontext()

    monkeypatch.setattr(urllib.request, 'urlopen', index)
    monkeypatch.setattr(subprocess, 'run', lambda command, **kwargs: calls.append(command))
    runpy.run_path(str(root/'.circleci/install_backend.py'))
    assert len(calls) == 1
    assert calls[0][1:4] == ['-m', 'pip', 'install']
    backend = ('robert==2.4.0' if published else
               'robert @ git+https://github.com/TheAlegreGroup/robert.git@update-checkml-public-url')
    assert calls[0][-2:] == [backend, str(root)]
