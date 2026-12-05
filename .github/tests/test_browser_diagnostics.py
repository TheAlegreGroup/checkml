"""The native resize-notification exception must never swallow JS exceptions."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "interface_tests"))
from browser_diagnostics import is_deferred_resize_notification


class BrowserDiagnosticsTests(unittest.TestCase):
    def test_only_the_exact_stackless_webkit_notification_is_recognized(self):
        self.assertTrue(is_deferred_resize_notification(
            "webkit", "ResizeObserver loop completed with undelivered notifications.", ""))

    def test_real_exceptions_and_other_errors_are_never_recognized_as_notifications(self):
        for message, stack in (
            ("ResizeObserver loop completed with undelivered notifications.", "Error at callback (app.js:10)"),
            ("TypeError: Cannot read properties of undefined", ""),
            ("ResizeObserver callback failed", ""),
        ):
            with self.subTest(message=message, stack=stack):
                self.assertFalse(is_deferred_resize_notification("webkit", message, stack))

    def test_other_browser_engines_keep_the_existing_strict_error_guard(self):
        for engine in ("chromium", "firefox"):
            self.assertFalse(is_deferred_resize_notification(
                engine, "ResizeObserver loop completed with undelivered notifications.", ""))
