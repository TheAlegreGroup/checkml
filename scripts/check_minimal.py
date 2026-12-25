"""Run before release/doc tooling can add unrelated transitive dependencies."""
from importlib.util import find_spec

unused = ['rdkit', 'bayes_opt', 'PySide6', 'pdfplumber', 'openpyxl', 'ansi2html', 'requests', 'keyring', 'progress']
present = [name for name in unused if find_spec(name)]
if present:
    raise SystemExit(f'Optional packages unexpectedly installed in the minimal runtime: {present}')
print('Minimal CheckML runtime has none of the nine excluded feature dependencies.')
