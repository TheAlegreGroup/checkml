"""Resolve standalone CheckML reproduction instructions without running models."""

import ast
import csv
import io
from pathlib import Path
import re
from types import SimpleNamespace


def _checkml_invocation(command):
    command = str(command).strip()
    if re.match(r'^checkml(?:\s|$)', command, re.IGNORECASE):
        return re.sub(r'(?<!\S)--checkml(?=\s|$)', '', command).strip()
    if re.match(r'^robert\s', command, re.IGNORECASE) and re.search(r'(?<!\S)--checkml(?=\s|$)', command):
        command = re.sub(r'^robert\b', 'checkml', command, count=1, flags=re.IGNORECASE)
        return re.sub(r'(?<!\S)--checkml(?=\s|$)', '', command).strip()
    return ''


_MODEL_FILE = re.compile(
    r"(?<!\S)(--model_(?:params|file))(?:\s+|=)(?:\"([^\"]+)\"|'([^']+)'|(\S+))"
)


def _model_files(command):
    return [next(value for value in match.groups()[1:] if value)
            for match in _MODEL_FILE.finditer(command)]


def _portable_model_files(command):
    """Keep required user files beside the report and use portable CLI paths."""
    import filecmp
    import shutil

    required = []

    def replace(match):
        filename = next(value for value in match.groups()[1:] if value)
        source = Path(filename)
        target = source
        if source.is_file():
            target = Path(source.name)
            counter = 1
            while target.exists() and not filecmp.cmp(source, target, shallow=False):
                target = Path(f'{source.stem}_{counter}{source.suffix}')
                counter += 1
            if not target.exists():
                shutil.copy2(source, target)
        required.append(str(target))
        return match.group(1) + ' ' + _quote(target)

    return _MODEL_FILE.sub(replace, command), list(dict.fromkeys(required))


def _quote(value):
    return chr(34) + str(value).replace(chr(34), chr(92) + chr(34)) + chr(34)


def checkml_reproduction(owner, backend_command):
    """Prefer the CHECKML invocation over commands from internal backend modules.

    Python-API and legacy reports may lack a CLI record. For those, export a
    literal model-parameter CSV and reconstruct the recorded evaluation options.
    Estimators are instantiated only to expose their configuration; never fitted.
    """
    from robert._internal.argument_parser import var_dict
    from robert.utils import deserialize_model_params, load_model
    from robert._internal._errors import RobertError

    log = Path('CHECKML/CHECKML_data.dat')
    if log.is_file():
        for line in log.read_text(encoding='utf-8', errors='replace').splitlines():
            match = re.search(r'Command line used in (?:ROBERT|CheckML):\s*(.+)', line)
            if match:
                command = _checkml_invocation(match.group(1))
                if command and '--csv_name' in command:
                    command, required = _portable_model_files(command)
                    return command, required, ''
    command = _checkml_invocation(backend_command)
    if command and '--csv_name' in command:
        command, required = _portable_model_files(command)
        return command, required, ''

    import pandas as pd
    folder = Path(owner.args.params_dir or 'GENERATE/Best_model') / 'No_PFI'
    files = sorted(path for path in folder.glob('*.csv') if not path.name.endswith('_db.csv'))
    record = pd.read_csv(files[0]).iloc[0].to_dict() if files else {}

    def option(name):
        value = record.get(name, getattr(owner.args, name, var_dict.get(name)))
        if pd.isna(value):
            value = getattr(owner.args, name, var_dict.get(name))
        default = var_dict.get(name)
        return int(value) if type(default) is int and value is not None else value

    parts = ['checkml', '--csv_name', _quote(owner.args.csv_name)]
    for name in ('y', 'names'):
        if option(name):
            parts.extend(('--' + name, _quote(option(name))))
    required = []
    model_name = str(record.get('model', 'MVL'))
    params = deserialize_model_params(record.get('params', '{}'),
                                     allow_unsafe_pickle=getattr(owner.args, 'trust_artifacts', False))
    note = ('The original CheckML command was not recorded. This command uses the archived '
            'model configuration and recorded evaluation settings.')
    original_source = next((
        name for name in ('model_file', 'model_params')
        if getattr(owner.args, 'model_obj', None) is None and getattr(owner.args, name, '')
    ), None)
    if original_source:
        filename = str(getattr(owner.args, original_source))
        parts.extend(('--' + original_source, _quote(filename)))
        required.append(filename)
    elif model_name != 'MVL' or params:
        try:
            estimator = load_model(SimpleNamespace(args=SimpleNamespace(type=option('type'))),
                                   model_name, **params)
            rows = [('model', type(estimator).__name__)]
            for name, value in estimator.get_params(deep=False).items():
                literal = repr(value)
                ast.literal_eval(literal)
                rows.append((name, literal))
        except (ValueError, TypeError, SyntaxError, RobertError):
            return '', [], ('The original CheckML command was not recorded, and the model contains '
                            'parameters that cannot be exported as a literal CSV. Re-run the original '
                            'CheckML Python call with its supplied model object or model file.')
        content = io.StringIO(newline='')
        writer = csv.writer(content, lineterminator='\n')
        writer.writerow(('param', 'value'))
        writer.writerows(rows)
        target = Path('CheckML_reproduction_model_params.csv')
        counter = 1
        while target.exists() and target.read_text(encoding='utf-8') != content.getvalue():
            target = Path(f'CheckML_reproduction_model_params_{counter}.csv')
            counter += 1
        if not target.exists():
            target.write_text(content.getvalue(), encoding='utf-8', newline='\n')
        parts.extend(('--model_params', _quote(target.name)))
        required.append(target.name)
    for name in ('type', 'seed', 'kfold', 'repeat_kfolds', 'error_type', 'split',
                 'group_column', 'smiles_column', 'time_column', 'test_set', 'auto_test', 't_value'):
        value = option(name)
        if value is not None and value != '' and value != var_dict.get(name):
            parts.extend(('--' + name, _quote(value)))
    if getattr(owner.args, 'csv_test', ''):
        parts.extend(('--csv_test', _quote(owner.args.csv_test)))
    command, required = _portable_model_files(' '.join(parts))
    return command, required, note
