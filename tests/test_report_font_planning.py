"""AQME reproduction continuations can be planned in a fresh interpreter."""

import subprocess
import sys


def test_command_flow_can_be_measured_before_any_report_is_rendered():
    script = '''
from checkml._full_report import _flow_pages, MONO
from reportlab.pdfbase.pdfmetrics import getFont
command = 'python -m robert --aqme --csv_name molecules.csv --y target'
pages = _flow_pages('G', 'Additional reproduction instructions', [command])
assert getFont(MONO)
rows = [row for page in pages for row in page['rows'] if row[0]]
assert ' '.join(row[0] for row in rows) == command
assert all(row[2] == MONO for row in rows)
'''
    result = subprocess.run([sys.executable, '-c', script],
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
