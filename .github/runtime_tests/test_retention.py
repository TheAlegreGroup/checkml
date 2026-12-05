"""Cleanup eligibility, scheduling and the displayed privacy notice agree."""

import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import app


class RetentionTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="checkml-retention-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.roots = []
        for attribute in ("JOB_ROOT", "REPORT_ROOT", "PREVIEW_ROOT"):
            directory = (self.root / attribute.lower()).resolve()
            self.assertTrue(directory.is_relative_to(self.root))
            directory.mkdir()
            self.roots.append(directory)
            replacement = patch.object(app, attribute, directory)
            replacement.start()
            self.addCleanup(replacement.stop)
        self.now = 2_000_000_000

    def entry(self, root, name, age, *, directory=False):
        path = (root / name).resolve()
        self.assertTrue(path.is_relative_to(self.root))
        if directory:
            path.mkdir()
            (path / "data.csv").write_text("Name,y,x\na,1,2\n")
        else:
            path.write_text("temporary test data")
        modified = self.now - age
        os.utime(path, (modified, modified))
        return path

    def test_expired_data_is_removed_from_all_app_roots_and_recent_data_survives(self):
        expired, retained = [], []
        for root in self.roots:
            for directory in (False, True):
                suffix = "directory" if directory else "file"
                expired.append(self.entry(root, "expired_" + suffix, app.JOB_TTL_SECONDS + 1, directory=directory))
                retained.append(self.entry(root, "recent_" + suffix, app.JOB_TTL_SECONDS - 1, directory=directory))
                retained.append(self.entry(root, "boundary_" + suffix, app.JOB_TTL_SECONDS, directory=directory))
        with patch.object(app.time, "time", return_value=self.now), patch.object(app.PREVIEW_ASSETS, "clear_cache") as clear:
            app._cleanup_old_jobs()
        self.assertTrue(all(not path.exists() for path in expired))
        self.assertTrue(all(path.exists() for path in retained))
        clear.assert_called_once()

    def test_a_locked_file_is_retried_on_a_later_pass_without_blocking_other_cleanup(self):
        blocked = self.entry(self.roots[0], "locked.txt", app.JOB_TTL_SECONDS + 1)
        other = self.entry(self.roots[1], "expired.txt", app.JOB_TTL_SECONDS + 1)
        unlink = Path.unlink

        def locked_unlink(path, *args, **kwargs):
            if path == blocked:
                raise PermissionError("test file is temporarily locked")
            return unlink(path, *args, **kwargs)

        with patch.object(app.time, "time", return_value=self.now), patch.object(app.PREVIEW_ASSETS, "clear_cache"):
            with patch.object(Path, "unlink", locked_unlink):
                app._cleanup_old_jobs()
            self.assertTrue(blocked.exists())
            self.assertFalse(other.exists())
            app._cleanup_old_jobs()
            self.assertFalse(blocked.exists())

    def test_gradio_cache_and_periodic_app_cleanup_share_the_configured_schedule(self):
        self.assertEqual(app.demo.delete_cache, (app.CLEANUP_INTERVAL_SECONDS, app.JOB_TTL_SECONDS))
        with patch.object(app.time, "sleep", side_effect=[None, StopIteration]) as sleep, patch.object(app, "_cleanup_old_jobs") as cleanup:
            with self.assertRaises(StopIteration):
                app._periodic_cleanup()
        self.assertEqual(sleep.call_args_list[0].args, (app.CLEANUP_INTERVAL_SECONDS,))
        cleanup.assert_called_once()

    def test_notice_follows_non_default_settings_without_rounding_the_retention_age(self):
        with patch.object(app, "JOB_TTL_SECONDS", 5400), patch.object(app, "CLEANUP_INTERVAL_SECONDS", 1800):
            notice = app._privacy_notice_html()
        self.assertIn("become eligible for automatic deletion after 90 minutes", notice)
        self.assertIn("Cleanup runs every 30 minutes while the service is running", notice)
        self.assertIn("Download your results promptly", notice)
        self.assertIn("offline options", notice)
        self.assertNotIn("are deleted automatically after", notice)
        self.assertNotIn("are not shared", notice)


if __name__ == "__main__":
    unittest.main()
