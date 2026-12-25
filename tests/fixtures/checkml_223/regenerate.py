"""Explicitly regenerate the reference using the *published* ROBERT 2.2.3 wheel.

Run from any directory with the ROBERT scientific/PDF dependencies installed:
    python tests/fixtures/checkml_223/regenerate.py

Never invoked by pytest. The installed/development ROBERT is not imported.
"""

import argparse
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


HERE = Path(__file__).resolve().parent
WHEEL = 'robert-2.2.3-py3-none-any.whl'
SHA256 = 'de001d54401250a26fc198fc70f4b866d517fcee0f404a46fcaae7217bf1081c'


def input_hash(path):
    # Git can check out CSVs with CRLF on Windows and LF on other platforms.
    return hashlib.sha256(path.read_bytes().replace(b'\r\n', b'\n')).hexdigest()


def run_case(release, case_id):
    # This branch runs in a fresh process, with only the wheel on PYTHONPATH.
    import robert
    from robert._version import ROBERT_VERSION
    from robert.checkml import checkml

    assert Path(robert.__file__).resolve().is_relative_to(release.resolve())
    assert ROBERT_VERSION == importlib.metadata.version('robert') == '2.2.3'
    manifest = json.loads((HERE / 'cases.json').read_text(encoding='utf-8'))
    case = next(case for case in manifest['cases'] if case['id'] == case_id)
    checkml(csv_name=str(HERE / case['csv']), model_params=str(HERE / case['params']),
            type=case['type'], **manifest['options'])
    assert list(Path('.').glob('*_report*.pdf')), 'Reference must use the full PDF workflow'


def regenerate(case_ids=None):
    manifest = json.loads((HERE / 'cases.json').read_text(encoding='utf-8'))
    cases = manifest['cases']
    reference = {}
    if case_ids:
        assert set(case_ids) <= {case['id'] for case in cases}, 'Unknown case'
        reference = json.loads((HERE / 'expected.json').read_text(encoding='utf-8'))
        previous = json.loads((HERE / 'provenance.json').read_text(encoding='utf-8'))
        assert previous['options'] == manifest['options'], 'Options changed: regenerate all cases'
        assert previous['sha256'] == SHA256
        for case in cases:
            if case['id'] not in case_ids:
                assert case['id'] in reference, 'Missing reference: regenerate this case too'
                for filename in (case['csv'], case['params']):
                    assert input_hash(HERE / filename) == previous['inputs'][filename]
        cases = [case for case in cases if case['id'] in case_ids]
    with tempfile.TemporaryDirectory(prefix='robert-pip-223-') as directory:
        scratch = Path(directory)
        subprocess.run([sys.executable, '-m', 'pip', 'download', '--no-deps',
                        '--only-binary=:all:', '--dest', str(scratch), 'robert==2.2.3'], check=True)
        wheel = scratch / WHEEL
        assert hashlib.sha256(wheel.read_bytes()).hexdigest() == SHA256, 'Published wheel changed'
        release = scratch / 'release'
        subprocess.run([sys.executable, '-m', 'pip', 'install', '--no-deps',
                        '--target', str(release), str(wheel)], check=True)
        environment = os.environ.copy()
        environment.update(PYTHONPATH=str(release), MPLBACKEND='Agg', QT_QPA_PLATFORM='offscreen',
                           PYTHONIOENCODING='utf-8')
        if sys.platform == 'win32':
            dlls = str(Path(sys.prefix) / 'Library/bin')
            environment['PATH'] = dlls + os.pathsep + environment.get('PATH', '')
            environment['WEASYPRINT_DLL_DIRECTORIES'] = dlls
        for case in cases:
            print(f"Running pip ROBERT 2.2.3: {case['id']}", flush=True)
            folder = scratch / case['id']
            folder.mkdir()
            with (folder / 'run.log').open('w', encoding='utf-8') as log:
                process = subprocess.run([sys.executable, str(Path(__file__).resolve()),
                                          '--run-case', case['id'], '--release', str(release)],
                                         cwd=folder, env=environment, stdout=log,
                                         stderr=subprocess.STDOUT, timeout=600)
            if process.returncode:
                raise RuntimeError((folder / 'run.log').read_text(encoding='utf-8')[-12000:])
            reference[case['id']] = json.loads(
                (folder / 'CHECKML/checkml_results.json').read_text(encoding='utf-8'))
            # Filenames are presentation metadata, not part of the frozen scores.
            # Normalize only that field to the current CheckML naming convention.
            for value in reference[case['id']].values():
                if isinstance(value, dict) and value.get('pdf'):
                    value['pdf'] = 'CheckML_' + value['pdf'].split('_', 1)[1]
            result = reference[case['id']]['No PFI']
            print(f"  interpolation={result['score_interpolation']}, "
                  f"boundary={result['score_boundary']}", flush=True)
        packages = {name: importlib.metadata.version(name) for name in (
            'numpy', 'scipy', 'scikit-learn', 'pandas', 'shap', 'matplotlib', 'weasyprint',
            'threadpoolctl', 'joblib', 'bayesian-optimization')}
        if case_ids:
            assert previous['dependencies'] == packages, 'Dependencies changed: regenerate all cases'
        reference = {case['id']: reference[case['id']] for case in manifest['cases']}
        provenance = dict(package='robert==2.2.3', wheel=WHEEL, sha256=SHA256,
                          source='https://pypi.org/project/robert/2.2.3/',
                          python=sys.version, dependencies=packages,
                          input_hash_normalization='LF',
                          inputs={path.name: input_hash(path)
                                  for path in sorted(HERE.glob('*.csv'))},
                          options=manifest['options'])
        # Write only after every reference workflow succeeds.
        for name, payload in [('expected.json', reference), ('provenance.json', provenance)]:
            (HERE / name).write_text(json.dumps(payload, indent=2, allow_nan=False) + '\n',
                                     encoding='utf-8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-case')
    parser.add_argument('--release', type=Path)
    parser.add_argument('--case', action='append', help='Regenerate just this case (repeatable)')
    arguments = parser.parse_args()
    if arguments.run_case:
        run_case(arguments.release, arguments.run_case)
    else:
        regenerate(arguments.case)
