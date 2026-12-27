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
    for path in ('checkml/report.py', 'checkml/report_utils.py', 'checkml/_workflow.py', 'checkml/methods_report.py',
                 'checkml/_front_matter.py', 'checkml/_frontpage_primitives.py', 'checkml/_frontpage_details.py',
                 'checkml/_full_report.py', 'checkml/_report_analysis_layout.py',
                 'checkml/_report_findings_layout.py', 'checkml/_report_reference_layout.py',
                 'checkml/report/DMMono_400Regular.ttf', 'checkml/report/DMMono-OFL.txt',
                 'checkml/report/Inter_400Regular.ttf', 'checkml/report/Inter_700Bold.ttf',
                 'checkml/report/Inter_400Regular_Italic.ttf', 'checkml/report/OFL.txt',
                 'checkml/report/CheckML.png', 'checkml/report/GENERATE.png', 'checkml/report/CheckML_logo.jpg'):
        # Legacy module icon spelling varies between Windows build caches.
        assert path in names or (path == 'checkml/report/GENERATE.png' and
                                 'checkml/report/generate.png' in names), path
    assert any(n.startswith('checkml/report/') for n in names)
    assert metadata['Version'] == version
print('Minimal dependency metadata and transferred implementations verified.')
