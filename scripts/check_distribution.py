"""Reject copied dependency lists and missing transferred renderer/assets."""
from email.parser import Parser
from pathlib import Path
from zipfile import ZipFile
import runpy
import tomllib

version = runpy.run_path('src/checkml/_version.py')['__version__']
wheels = list(Path('dist').glob(f'checkml-{version}-*.whl'))
assert len(wheels) == 1, f'Expected one CheckML {version} wheel, found {wheels}'
wheel = wheels[0]
with ZipFile(wheel) as archive:
    names = archive.namelist()
    metadata = Parser().parsestr(archive.read(next(n for n in names if n.endswith('/METADATA'))).decode())
    required = [item for item in metadata.get_all('Requires-Dist', []) if 'extra ==' not in item]
    declared = tomllib.loads(Path('pyproject.toml').read_text(encoding='utf-8'))['project']['dependencies']
    assert len(declared) == 1 and declared[0].startswith('robert=='), declared
    assert required == declared, required
    for path in ('checkml/report.py', 'checkml/report_utils.py', 'checkml/_workflow.py', 'checkml/methods_report.py', 'checkml/report/GENERATE.png', 'checkml/report/CheckML_logo.jpg'):
        assert path in names, path
    assert any(n.startswith('checkml/report/') for n in names)
    assert metadata['Version'] == version
print('Minimal dependency metadata and transferred implementations verified.')
