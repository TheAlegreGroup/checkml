"""Concurrent queue completion and cancellation must not fail cleanup."""

import asyncio
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import app
import gradio
from gradio.routes import App
from gradio_compat import _IteratorRegistry, configure_gradio_cancellation


class GradioCancellationTests(unittest.TestCase):
    def test_real_gradio_app_uses_the_idempotent_iterator_registry(self):
        self.assertIsInstance(app.demo.app.iterators, _IteratorRegistry)
        self.assertIsInstance(app.demo.app.iterators, dict)

    def test_concurrent_cleanup_can_remove_the_same_iterator_twice(self):
        async def run():
            registry = _IteratorRegistry({"evaluation": object()})
            lock, both_checked = asyncio.Lock(), asyncio.Event()
            checked = 0

            async def cleanup():
                nonlocal checked
                if "evaluation" in registry:
                    checked += 1
                    if checked == 2:
                        both_checked.set()
                    await both_checked.wait()
                    async with lock:
                        del registry["evaluation"]

            await asyncio.wait_for(asyncio.gather(cleanup(), cleanup()), timeout=3)
            self.assertEqual(registry, {})
            with self.assertRaises(KeyError):
                registry["missing"]

        asyncio.run(run())

    def test_repeated_configuration_does_not_wrap_the_constructor_again(self):
        constructor = App.__init__
        self.assertTrue(configure_gradio_cancellation())
        self.assertIs(App.__init__, constructor)

    def test_other_gradio_versions_are_not_patched(self):
        constructor = App.__init__
        with patch.object(gradio, "__version__", "6.15.0"):
            self.assertFalse(configure_gradio_cancellation())
            self.assertIs(App.__init__, constructor)
