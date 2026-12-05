"""Distribution previews must represent the selected task and every target row."""

from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import app


def frequencies(figure):
    bar = figure.data[0]
    return dict(zip(bar.customdata, bar.x if bar.orientation == "h" else bar.y))


class TargetDistributionTests(unittest.TestCase):
    def test_numeric_class_labels_with_more_than_eight_values_stay_categorical(self):
        frame = pd.DataFrame({"y": list(range(12)) * 40})
        figure = app._distribution_figure(frame, "y", "Classification")
        self.assertEqual(figure.data[0].type, "bar")
        self.assertEqual(figure.layout.xaxis.type, "category")
        self.assertEqual(frequencies(figure), {str(n): 40 for n in range(12)})
        self.assertIn("Classification", figure.layout.title.subtitle.text)

    def test_numeric_regression_with_only_a_few_distinct_values_is_a_histogram(self):
        for distinct in (2, 8, 12):
            frame = pd.DataFrame({"y": list(range(distinct)) * 8})
            with self.subTest(distinct=distinct):
                figure = app._distribution_figure(frame, "y", "Regression")
                self.assertEqual(figure.data[0].type, "histogram")
                self.assertEqual(len(figure.data[0].x), len(frame))
                self.assertIn("Regression", figure.layout.title.subtitle.text)

    def test_small_categorical_counts_preserve_labels_and_missing_counts(self):
        frame = pd.DataFrame({"y": ["cat", "cat", "dog", "Missing", None, np.nan, "   "]})
        figure = app._distribution_figure(frame, "y", "Classification")
        self.assertEqual(frequencies(figure), {"cat": 2, "dog": 1, "Missing": 1})
        self.assertIn("n = 4 · missing = 3", figure.layout.title.subtitle.text)
        self.assertIn("All 4 non-missing entries shown", figure.layout.title.subtitle.text)

    def test_regression_never_silently_discards_non_numeric_or_infinite_targets(self):
        cases = [(list(range(99)) + ["class_a"], "1 non-numeric"),
                 ([1, 2, np.inf], "infinite"), ([1, 2, -np.inf], "infinite")]
        for values, expected in cases:
            with self.subTest(expected=expected):
                figure = app._distribution_figure(pd.DataFrame({"y": values}), "y", "Regression")
                self.assertEqual(len(figure.data), 0)
                self.assertIn(expected, figure.layout.annotations[0].text.replace("<br>", " "))

    def test_missing_regression_rows_are_disclosed_and_remaining_values_are_all_plotted(self):
        figure = app._distribution_figure(pd.DataFrame({"y": [1, 2, 3, None, " "]}), "y", "Regression")
        self.assertEqual(list(figure.data[0].x), [1, 2, 3])
        self.assertIn("n = 3 · missing = 2", figure.layout.title.subtitle.text)

    def test_thirty_classes_are_individual_and_more_are_grouped_without_losing_entries(self):
        for classes in (30, 31, 500):
            values = [f"class_{n}" for n in range(classes) for _ in range(2 + n % 5)]
            frame = pd.DataFrame({"y": values})
            before = frame.copy(deep=True)
            with self.subTest(classes=classes):
                figure = app._distribution_figure(frame, "y", "Classification")
                bars = frequencies(figure)
                self.assertEqual(len(bars), 30)
                self.assertEqual(sum(bars.values()), len(values))
                self.assertEqual(figure.layout.yaxis.type, "category")
                counts = frame.y.value_counts(sort=False).sort_values(ascending=False, kind="stable")
                if classes == 30:
                    self.assertEqual(bars, counts.to_dict())
                    self.assertNotIn("Other:", figure.layout.title.subtitle.text)
                else:
                    individual = dict(list(bars.items())[:29])
                    self.assertEqual(individual, counts.head(29).to_dict())
                    self.assertEqual(list(bars.values())[-1], int(counts.iloc[29:].sum()))
                    self.assertIn(f"Top 29 of {classes:,} classes", figure.layout.title.subtitle.text)
                    self.assertIn(f"Other: {classes - 29:,} classes", figure.layout.title.subtitle.text)
                pd.testing.assert_frame_equal(frame, before)

    def test_real_other_classes_do_not_collide_with_the_aggregate_bar(self):
        values = ["Other"] * 90 + ["Other (3 classes)"] * 100 + [f"label_{n}" for n in range(30) for _ in range(2)]
        figure = app._distribution_figure(pd.DataFrame({"y": values}), "y", "Classification")
        bars = frequencies(figure)
        self.assertEqual(bars["Other"], 90)
        self.assertEqual(bars["Other (3 classes)"], 100)
        self.assertEqual(bars["Other (3 classes) (grouped)"], 6)
        self.assertEqual(sum(bars.values()), len(values))
        self.assertEqual(len(set(figure.data[0].y)), 30)

    def test_numeric_class_display_matches_the_prediction_inspector(self):
        figure = app._distribution_figure(pd.DataFrame({"y": [1, 1., "1", "01", "01", 2.]}), "y", "Classification")
        self.assertEqual(frequencies(figure), {"1": 3, "01": 2, "2": 1})

    def test_long_and_html_like_labels_are_escaped_and_remain_available_in_hover(self):
        target = "<b>y</b>"
        label = "<b>long class label that should stay literal</b>"
        frame = pd.DataFrame({target: [label, label, "short"]})
        figure = app._distribution_figure(frame, target, "Classification")
        self.assertEqual(figure.data[0].orientation, "h")
        self.assertIn("&lt;b&gt;long", figure.data[0].customdata[0])
        self.assertNotIn("<b>", figure.data[0].customdata[0])
        self.assertTrue(any("…" in text for text in figure.layout.yaxis.ticktext))
        self.assertIn("full labels", figure.layout.title.subtitle.text)
        self.assertEqual(figure.layout.yaxis.title.text, "&lt;b&gt;y&lt;/b&gt;")
        empty = app._distribution_figure(pd.DataFrame({target: [None]}), target, "Classification")
        self.assertNotIn("<b>", empty.layout.annotations[0].text)

    def test_unavailable_targets_and_problem_types_have_an_explanation(self):
        for frame, target, problem in ((pd.DataFrame(), None, "Regression"),
                                       (pd.DataFrame({"y": [None, " "]}), "y", "Classification"),
                                       (pd.DataFrame({"y": [1, 2]}), "y", "unknown")):
            figure = app._distribution_figure(frame, target, problem)
            self.assertEqual(len(figure.data), 0)
            self.assertTrue(figure.layout.annotations[0].text)

    def test_upload_and_live_selection_use_the_same_problem_type(self):
        with tempfile.TemporaryDirectory(prefix="checkml-distribution-") as temporary:
            source = Path(temporary) / "database.csv"
            frame = pd.DataFrame({"Name": [f"id_{n}" for n in range(480)],
                                  "y": [n % 12 for n in range(480)], "x": np.arange(480) * .1})
            frame.to_csv(source, index=False)
            original = deepcopy(frame)
            version = next(version.id for version in app.BACKENDS.versions.values() if version.builtin)
            uploaded = app.inspect_training_csv(str(source), "Classification", app.MODEL_SOURCE_PICKER,
                                               sklearn_model="LogisticRegression",
                                               model_parameter_table=app._constructor_parameter_rows("LogisticRegression", "Classification", version),
                                               checkml_version=version)
            self.assertEqual(uploaded[5].data[0].type, "bar")
            selection = {"target": "y", "problem_type": "Regression"}
            self.assertEqual(app.update_distribution_selection(str(source), selection).data[0].type, "histogram")
            selection["problem_type"] = "Classification"
            self.assertEqual(app.update_distribution_selection(str(source), selection).data[0].type, "bar")
            self.assertEqual(len(app.update_distribution_selection(None, selection).data), 0)
            pd.testing.assert_frame_equal(pd.read_csv(source), original)


if __name__ == "__main__":
    unittest.main()
