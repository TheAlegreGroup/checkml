"""Plot metadata and keyboard inspector choices must describe the same rows."""

from copy import deepcopy
from html.parser import HTMLParser
import json
from pathlib import Path
import sys
import unittest

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import app


def store(problem="Classification"):
    records = [
        {"__row": 40 + index, "__id": f"sample_{index}", "__set": "Test",
         "__actual": actual, "__predicted": predicted, "__residual": .125,
         "__sd": .1, "__outlier_scaled": 1.25, "__outlier_t_value": 1.,
         "__outlier_axis_limit": 4., "__outlier_set": "Test", "__leverage": .05,
         "__std_residual": .25, "__leverage_threshold": .3, "__ad_set": "Test",
         "__structure_url": ""}
        for index, (actual, predicted) in enumerate(((0, 0.), (0, 1.), (1, 1.), (1, 1.)))
    ]
    return {"problem_type": problem, "run_id": "run_a", "target": "y", "tables": {"model": records}}


class InspectorMarkup(HTMLParser):
    def __init__(self, markup):
        super().__init__()
        self.payload = None
        self.controls = {}
        self.tags = []
        self.feed(markup)

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        self.tags.append(tag)
        if "data-inspector-payload" in values:
            self.payload = json.loads(values["data-inspector-payload"])
        if tag in ("input", "select"):
            self.controls[values.get("id")] = values


class PredictionInspectorTests(unittest.TestCase):
    def test_numeric_class_dtypes_share_the_correct_matrix_cells(self):
        data = store()
        original = deepcopy(data)
        figure = app._plot_prediction_source("model", data)
        heatmap = figure.data[0]
        self.assertEqual(list(heatmap.x), ["0", "1"])
        self.assertEqual(list(heatmap.y), ["0", "1"])
        self.assertEqual([list(row) for row in heatmap.z], [[1, 1], [0, 2]])
        self.assertEqual(data, original)

    def test_matrix_cells_include_table_ownership_and_empty_cell_metadata(self):
        data = store()
        heatmap = app._plot_prediction_source("model", data).data[0]
        self.assertEqual(list(heatmap.customdata[0][1][:5]), ["classification-cell", "run_a::model", "0", "1", 1])
        self.assertEqual(list(heatmap.customdata[1][0][:5]), ["classification-cell", "run_a::model", "1", "0", 0])
        self.assertIn("sample_1", heatmap.customdata[0][1][5])
        self.assertIn("None", heatmap.customdata[1][0][5])
        self.assertIn("%{customdata[5]}", heatmap.hovertemplate)

    def test_cell_preview_escapes_labels_and_discloses_truncation(self):
        data = store()
        row = data["tables"]["model"][0]
        data["tables"]["model"] = [{**row, "__id": f'<img src=x>_{index}'} for index in range(25)]
        custom = app._plot_prediction_source("model", data).data[0].customdata[0][0]
        self.assertEqual(custom[4], 25)
        self.assertIn("and 7 more", custom[5])
        self.assertIn("&lt;img", custom[5])
        self.assertNotIn("<img", custom[5])

    def test_inspector_embeds_the_same_class_values_and_uses_table_row_indices(self):
        data = store()
        parsed = InspectorMarkup(app._prediction_inspector("model", data))
        self.assertEqual(parsed.payload["sourceKey"], "run_a::model")
        self.assertTrue(parsed.payload["classification"])
        self.assertEqual([point[0] for point in parsed.payload["points"]], [0, 1, 2, 3])
        self.assertEqual(parsed.payload["points"][1][6:8], ["0", "1"])
        self.assertEqual(set(parsed.controls), {"inspector-search", "inspector-cell", "inspector-point"})
        self.assertTrue(all("disabled" not in control for control in parsed.controls.values()))
        self.assertIn("No datapoint selected", app._prediction_inspector("model", data))

    def test_untrusted_text_stays_inside_the_escaped_metadata_attribute(self):
        data = store()
        text = '</div><img src=x onerror="window.bad=1">&'
        data["tables"]["model"][0]["__id"] = text
        data["tables"]["model"][0]["__actual"] = text
        parsed = InspectorMarkup(app._prediction_inspector("model", data))
        self.assertEqual(parsed.payload["points"][0][1], text)
        self.assertEqual(parsed.payload["points"][0][6], text)
        self.assertEqual(parsed.tags.count("img"), 1)  # Only the fixed, empty structure image.
        self.assertNotIn("script", parsed.tags)

    def test_empty_or_invalid_tables_leave_the_controls_disabled(self):
        for data, source in (({}, None), (store(), "missing"), ({"tables": {"bad": {}}}, "bad")):
            with self.subTest(source=source):
                parsed = InspectorMarkup(app._prediction_inspector(source, data))
                self.assertEqual(parsed.payload["points"], [])
                self.assertEqual(parsed.payload["sourceKey"], "")
                self.assertTrue(all("disabled" in control for control in parsed.controls.values()))

    def test_regression_views_and_inspector_use_the_same_display_metadata(self):
        data = store("Regression")
        expected = InspectorMarkup(app._prediction_inspector("model", data)).payload["points"]
        self.assertEqual(expected[0][4:6], ["0.125", "0.1"])
        for view in app.INTERACTIVE_VIEWS:
            figure = app._plot_prediction_source("model", data, view)
            points = [list(point) for trace in figure.data if trace.customdata is not None for point in trace.customdata]
            self.assertEqual(sorted(points, key=lambda point: point[0]), expected)

    def test_missing_and_text_class_labels_are_not_coerced_to_other_labels(self):
        self.assertEqual(app._classification_label(None), "Missing")
        self.assertEqual(app._classification_label(pd.NA), "Missing")
        self.assertEqual(app._classification_label(float("nan")), "Missing")
        self.assertEqual(app._classification_label(1.), "1")
        self.assertEqual(app._classification_label(2**60 + 1), str(2**60 + 1))
        self.assertEqual(app._classification_label("01"), "01")
        self.assertEqual(app._classification_label("Group A"), "Group A")
