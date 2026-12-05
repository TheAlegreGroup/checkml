"""Wide previews stay bounded without dropping columns or changing the dataset."""

from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import app


class DatasetPreviewTests(unittest.TestCase):
    def test_wide_preview_retains_every_column_in_order_and_leaves_all_rows_untouched(self):
        data = pd.DataFrame(np.arange(10_000 * 303).reshape(10_000, 303))
        original = data.copy()
        preview = data.head(app._dataset_preview_row_count(data))
        self.assertEqual(preview.shape, (19, 303))
        self.assertLessEqual(preview.size, 6_000)
        self.assertEqual(list(preview.columns), list(data.columns))
        pd.testing.assert_frame_equal(preview, original.iloc[:19])
        pd.testing.assert_frame_equal(data, original)

    def test_ordinary_and_short_datasets_keep_the_existing_preview_rows(self):
        for rows, expected in ((37, 37), (100, 100), (1_000, 100), (0, 0)):
            with self.subTest(rows=rows):
                self.assertEqual(app._dataset_preview_row_count(pd.DataFrame(np.zeros((rows, 12)))), expected)

    def test_status_reports_full_dimensions_and_the_actual_preview_row_count(self):
        data = pd.DataFrame({"Name": [f"sample_{n}" for n in range(200)],
                             "Target_values": np.arange(200) * .1, "SMILES": "CCO",
                             **{f"x{n}": np.arange(200) for n in range(300)}})
        original = data.copy()
        with patch.object(app, "_read_csv", return_value=data):
            uploaded = app.inspect_training_csv("wide.csv")
        status = uploaded[4]
        self.assertIn("input-status-panel pass", status)
        self.assertEqual(uploaded[0].shape, (19, 303))
        pd.testing.assert_frame_equal(uploaded[0], original.iloc[:19])
        self.assertEqual(len(uploaded[5].data[0].x), 200)
        pd.testing.assert_frame_equal(data, original)
        self.assertIn("200 entries", status)
        self.assertIn("300 descriptors", status)
        self.assertIn("Showing the first 19 rows", status)
