"""The independent CLI dispatches once, restores argv and stays headless."""
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest
from checkml.cli import main


def test_cli_dispatches_the_standalone_workflow_once(monkeypatch):
    from checkml import _workflow
    import robert.utils
    calls = []
    monkeypatch.setattr(robert.utils, 'command_line_args', lambda *args: SimpleNamespace(csv_name='data.csv'))
    monkeypatch.setattr(_workflow, 'checkml', lambda **options: calls.append(options))
    original = sys.argv
    assert main(['--csv_name', 'data.csv']) == 0
    assert calls == [{'csv_name': 'data.csv', 'command_line': True}]
    assert sys.argv is original


def test_cli_reports_expected_failures_and_restores_argv(monkeypatch, capsys):
    from checkml import _workflow
    import robert.utils
    monkeypatch.setattr(robert.utils, 'command_line_args', lambda *args: SimpleNamespace())
    def reject(**kwargs):
        raise ValueError('bad input')
    monkeypatch.setattr(_workflow, 'checkml', reject)
    original = sys.argv
    assert main(['--csv_name', 'bad.csv']) == 1
    assert 'CheckML failed: bad input' in capsys.readouterr().err
    assert sys.argv is original


@pytest.mark.parametrize('arguments', [['--help'], ['--version']])
def test_module_cli_does_not_import_optional_features(arguments):
    script = r"""
import importlib.abc
import sys
class RejectOptional(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split('.')[0] in {'PySide6', 'rdkit', 'bayes_opt', 'pdfplumber', 'ansi2html', 'openpyxl', 'keyring', 'requests', 'progress'}:
            raise AssertionError('CLI imported an optional feature: ' + fullname)
sys.meta_path.insert(0, RejectOptional())
from checkml.cli import main
raise SystemExit(main(sys.argv[1:]))
"""
    process = subprocess.run([sys.executable, '-c', script, *arguments], capture_output=True, text=True)
    assert process.returncode == 0, process.stdout + process.stderr
    if arguments == ['--version']:
        from checkml._version import __version__
        assert process.stdout.strip() == f'CheckML {__version__}'
