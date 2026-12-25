"""Publishing skips existing versions and cannot precede its released backend."""
import importlib.util
from pathlib import Path
from unittest.mock import Mock

import pytest


@pytest.fixture
def release(tmp_path, monkeypatch):
    source = Path(__file__).resolve().parents[1]/'.circleci/release.py'
    spec = importlib.util.spec_from_file_location('checkml_release_test', source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    (tmp_path/'src/checkml').mkdir(parents=True)
    (tmp_path/'src/checkml/_version.py').write_text('__version__ = "0.1"')
    (tmp_path/'pyproject.toml').write_text('[project]\ndependencies = ["robert==2.4.0"]\n')
    (tmp_path/'dist').mkdir()
    (tmp_path/'dist/checkml-0.1-py3-none-any.whl').write_bytes(b'checked wheel fixture')
    monkeypatch.setattr(module, '__file__', str(tmp_path/'.circleci/release.py'))
    monkeypatch.setattr(module.subprocess, 'run', Mock())
    return module


def test_existing_release_never_uploads(release, monkeypatch):
    monkeypatch.setattr(release, 'project', lambda url: {'releases': {'0.1': []}})
    assert release.main() == 0
    release.subprocess.run.assert_not_called()


def test_first_release_requires_published_robert(release, monkeypatch):
    monkeypatch.setattr(release, 'project', lambda url: None)
    with pytest.raises(RuntimeError, match='Publish ROBERT 2.4.0'):
        release.main()
    release.subprocess.run.assert_not_called()


def test_new_release_publishes_only_after_backend_check(release, monkeypatch):
    seen = []
    # A previous local build must not be published with the selected release.
    (Path(release.__file__).resolve().parents[1]/'dist/checkml-1.0-py3-none-any.whl').write_bytes(b'stale build')
    def project(url):
        seen.append(url)
        return {'info': {'version': '2.4.0'}} if '/robert/' in url else None
    monkeypatch.setattr(release, 'project', project)
    assert release.main() == 0
    assert seen[-1] == 'https://pypi.org/pypi/robert/2.4.0/json'
    command = release.subprocess.run.call_args.args[0]
    assert command[1:5] == ['-m', 'twine', 'upload', '--non-interactive']
    assert command[-1].endswith('checkml-0.1-py3-none-any.whl')
    assert not any('checkml-1.0' in item for item in command)


def test_missing_current_release_artifacts_never_upload(release, monkeypatch):
    root = Path(release.__file__).resolve().parents[1]
    (root/'dist/checkml-0.1-py3-none-any.whl').rename(root/'dist/checkml-1.0-py3-none-any.whl')
    monkeypatch.setattr(release, 'project', lambda url: {'info': {'version': '2.4.0'}} if '/robert/' in url else None)
    with pytest.raises(RuntimeError, match='Build CheckML 0.1 distributions'):
        release.main()
    release.subprocess.run.assert_not_called()
