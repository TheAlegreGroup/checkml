"""PDF environment selection and failure handling without native dependencies."""

from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import pdf_runtime


class PDFEnvironmentTests(unittest.TestCase):
    def test_non_windows_environment_is_copied_without_modification(self):
        original = {"PATH": "/usr/bin", "EXAMPLE": "unchanged"}
        with patch.object(pdf_runtime.sys, "platform", "linux"):
            result = pdf_runtime.report_environment(original)
        self.assertEqual(result, original)
        self.assertIsNot(result, original)

    def test_windows_uses_one_complete_runtime_and_does_not_mutate_the_parent(self):
        with tempfile.TemporaryDirectory() as temporary:
            incomplete, complete = Path(temporary) / "partial", Path(temporary) / "runtime with spaces"
            incomplete.mkdir()
            complete.mkdir()
            for names in pdf_runtime._DLL_GROUPS:
                (complete / names[0]).touch()
            original = {"PATH": "existing-tools", "EXAMPLE": "keep"}
            with patch.object(pdf_runtime.sys, "platform", "win32"), patch.object(
                pdf_runtime, "_windows_candidates", return_value=iter((incomplete, complete))
            ):
                result = pdf_runtime.report_environment(original)
            self.assertEqual(result["WEASYPRINT_DLL_DIRECTORIES"], str(complete))
            self.assertEqual(result["PATH"], str(complete) + ";existing-tools")
            self.assertEqual(original, {"PATH": "existing-tools", "EXAMPLE": "keep"})

    def test_explicit_dll_directories_are_respected_without_duplicate_path_entries(self):
        with tempfile.TemporaryDirectory() as temporary:
            original = {"WEASYPRINT_DLL_DIRECTORIES": temporary, "PATH": temporary + ";other-tools"}
            with patch.object(pdf_runtime.sys, "platform", "win32"), patch.object(pdf_runtime, "_windows_candidates") as discovery:
                self.assertEqual(pdf_runtime.report_environment(original), original)
                discovery.assert_not_called()

    def test_render_failure_and_invalid_pdf_are_reported_as_errors(self):
        for outcome in (OSError("missing native Pango library"), b"not a PDF"):
            with self.subTest(outcome=outcome):
                writer = SimpleNamespace(write_pdf=lambda: outcome)
                if isinstance(outcome, Exception):
                    def fail():
                        raise OSError("missing native Pango library")
                    writer.write_pdf = fail
                with patch.dict(sys.modules, {"weasyprint": SimpleNamespace(HTML=lambda **_: writer)}):
                    with self.assertRaisesRegex(pdf_runtime.PDFRuntimeError, "PDF rendering is unavailable"):
                        pdf_runtime.render_probe()

    def test_successful_process_without_pdf_confirmation_cannot_pass(self):
        finished = subprocess.CompletedProcess([], 0, stdout="some unrelated output", stderr="")
        with patch.object(pdf_runtime.subprocess, "run", return_value=finished):
            with self.assertRaisesRegex(pdf_runtime.PDFRuntimeError, "No valid PDF"):
                pdf_runtime.check_runtime()
