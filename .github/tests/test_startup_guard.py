"""The startup guard must catch ignored exceptions even when HTTP is healthy."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_startup import startup_errors


class StartupLogGuardTests(unittest.TestCase):
    def test_normal_gradio_startup_passes(self):
        self.assertFalse(startup_errors(
            "CheckML startup: default version CheckML 2.2.3.\n"
            "* Running on local URL: http://127.0.0.1:7860\n"
            "* To create a public link, set share=True in launch().\n"
        ))

    def test_ignored_destructor_exception_fails(self):
        self.assertTrue(startup_errors("Exception ignored in: <function BaseEventLoop.__del__>"))

    def test_invalid_descriptor_fails(self):
        self.assertTrue(startup_errors("ValueError: Invalid file descriptor: -1"))

    def test_other_tracebacks_also_fail(self):
        self.assertTrue(startup_errors("Traceback (most recent call last):\nRuntimeError: broken"))

    def test_unclosed_loop_fails_before_it_causes_a_descriptor_error(self):
        self.assertTrue(startup_errors("ResourceWarning: unclosed event loop <_UnixSelectorEventLoop>"))
