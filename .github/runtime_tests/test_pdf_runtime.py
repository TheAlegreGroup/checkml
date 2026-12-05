"""The configured native renderer must create a readable, nonempty PDF."""

from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import pymupdf

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import app
import pdf_runtime


class PDFRuntimeTests(unittest.TestCase):
    def test_real_native_renderer_produces_a_readable_pdf_with_text(self):
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "probe.pdf"
            result = subprocess.run(
                [sys.executable, str(ROOT / "pdf_runtime.py"), "--check", "--output", str(output)],
                env=pdf_runtime.report_environment(), capture_output=True, timeout=30,
            )
            self.assertEqual(result.returncode, 0, result.stderr.decode(errors="replace"))
            self.assertIn(pdf_runtime.PROBE_PREFIX.encode(), result.stdout)
            with pymupdf.open(output) as document:
                self.assertEqual(len(document), 1)
                self.assertIn(pdf_runtime.PROBE_TEXT, document[0].get_text())

    def test_missing_renderer_prevents_advertising_a_ready_server(self):
        with patch.object(app, "check_pdf_runtime", side_effect=pdf_runtime.PDFRuntimeError("Native PDF libraries missing")), \
                patch.object(app.demo, "queue") as queue:
            with self.assertRaisesRegex(pdf_runtime.PDFRuntimeError, "Native PDF libraries missing"):
                app.launch_app()
            queue.assert_not_called()
