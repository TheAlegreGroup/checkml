"""Bootstrap only unpublished development backends; never alter wheel metadata."""
import os
import subprocess
import sys
import tomllib
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import urlopen

root = Path(__file__).resolve().parents[1]
requirement = tomllib.loads((root/'pyproject.toml').read_text(encoding='utf-8'))['project']['dependencies'][0]
backend_version = requirement.split('==', 1)[1]
try:
    with urlopen(f'https://pypi.org/pypi/robert/{backend_version}/json', timeout=30):
        pass
except HTTPError as error:
    if error.code != 404:
        raise
    ref = os.environ.get('CHECKML_BOOTSTRAP_ROBERT_REF', 'update-checkml-public-url')
    requirement = f'robert @ git+https://github.com/TheAlegreGroup/robert.git@{ref}'
    print('ROBERT 2.4.0 is unpublished; CI only is testing its coordinated source ref.', flush=True)
# Resolve the local CheckML package and its backend together, including the
# first release where neither distribution is available from PyPI yet.
subprocess.run([sys.executable, '-m', 'pip', 'install', requirement, str(root)], check=True)
