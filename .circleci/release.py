"""Publish a new checked version only after its numerical backend is on PyPI."""
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tomllib
from urllib.error import HTTPError
from urllib.request import urlopen


def project(url):
    try:
        with urlopen(url, timeout=30) as response:
            return json.load(response)
    except HTTPError as error:
        if error.code == 404:
            return None
        raise


def main():
    from packaging.version import Version
    root = Path(__file__).resolve().parents[1]
    version = runpy.run_path(str(root/'src/checkml/_version.py'))['__version__']
    index = project('https://pypi.org/pypi/checkml/json')
    published = {Version(item) for item in (index or {}).get('releases', {})}
    if Version(version) in published:
        print(f'CheckML {version} already published; skipping upload.')
        return 0
    if published and Version(version) < max(published):
        raise RuntimeError('Increase the CheckML version before publishing.')
    requirement = tomllib.loads((root/'pyproject.toml').read_text(encoding='utf-8'))['project']['dependencies'][0]
    backend_version = requirement.split('==', 1)[1]
    if project(f'https://pypi.org/pypi/robert/{backend_version}/json') is None:
        raise RuntimeError(f'Publish ROBERT {backend_version} before CheckML {version}.')
    distributions = sorted((root/'dist').glob(f'checkml-{version}-*.whl'))
    sdist = root/'dist'/f'checkml-{version}.tar.gz'
    if sdist.is_file():
        distributions.append(sdist)
    if not distributions:
        raise RuntimeError(f'Build CheckML {version} distributions before publishing.')
    subprocess.run([sys.executable, '-m', 'twine', 'upload', '--non-interactive', *map(str, distributions)], check=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
