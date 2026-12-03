"""Regression tests against the installed Gradio and real asyncio primitives."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
import gc
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import gradio
from gradio import queueing, utils
from gradio_compat import configure_gradio_asyncio
from runtime_config import read_runtime_config


class GradioAsyncioTests(unittest.TestCase):
    def setUp(self):
        configure_gradio_asyncio()

    def test_installed_runtime_matches_the_space_configuration(self):
        config = read_runtime_config()
        self.assertEqual(gradio.__version__, config.gradio)
        self.assertEqual(".".join(map(str, sys.version_info[:3])), config.python)

    def test_sync_helpers_do_not_allocate_or_replace_event_loops(self):
        with patch.object(asyncio, "new_event_loop", side_effect=AssertionError("Unused loop created")), patch.object(
            asyncio, "set_event_loop", side_effect=AssertionError("Loop policy changed")
        ):
            for _ in range(10):
                self.assertIsInstance(utils.safe_get_lock(), asyncio.Lock)
                self.assertIsInstance(queueing.safe_get_lock(), asyncio.Lock)
                self.assertIsInstance(utils.safe_get_stop_event(), asyncio.Event)
            gc.collect()

    def test_helpers_work_outside_the_main_thread(self):
        def construct():
            return utils.safe_get_lock(), utils.safe_get_stop_event()

        with patch.object(asyncio, "new_event_loop", side_effect=AssertionError("Unused loop created")), ThreadPoolExecutor(1) as pool:
            lock, event = pool.submit(construct).result()
        self.assertIsInstance(lock, asyncio.Lock)
        self.assertIsInstance(event, asyncio.Event)

    def test_locks_and_events_still_coordinate_async_tasks(self):
        lock, event = utils.safe_get_lock(), utils.safe_get_stop_event()

        async def exercise():
            values = []

            async def first():
                async with lock:
                    await asyncio.sleep(.01)
                    values.append(1)
                event.set()

            async def second():
                async with lock:
                    values.append(2)

            async def observer():
                await event.wait()
                self.assertTrue(event.is_set())

            await asyncio.gather(first(), second(), observer())
            self.assertEqual(values, [1, 2])

        asyncio.run(exercise())

    def test_workaround_does_not_change_other_gradio_versions(self):
        with patch.object(gradio, "__version__", "99.0.0"), patch.object(utils, "safe_get_lock") as original:
            self.assertFalse(configure_gradio_asyncio())
            self.assertIs(utils.safe_get_lock, original)
