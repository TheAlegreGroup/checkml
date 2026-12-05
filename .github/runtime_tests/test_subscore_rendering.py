"""Unavailable subscores must never imply performance through a filled bar."""

from copy import deepcopy
from html.parser import HTMLParser
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import app


class SubscoreMarkup(HTMLParser):
    def __init__(self, markup):
        super().__init__()
        self.fills = []
        self.feed(markup)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "span" and "width:" in attrs.get("style", ""):
            self.fills.append(attrs["style"])


class SubscoreRenderingTests(unittest.TestCase):
    def render(self, rows, available=True):
        return app._subscores_html({"score_available": available, "subscores": rows},
                                  "subscores", "Subscores", "Report details")

    def test_unavailable_scores_hide_all_fills_even_with_full_underlying_values(self):
        data = {"score_available": False, "subscores": [
            {"label": "CV", "value": 2, "maximum": 2},
            {"label": "High y", "value": 4, "maximum": 4},
            {"label": "Flawed models", "value": -3.7, "penalty": True},
        ]}
        original = deepcopy(data)
        markup = app._subscores_html(data, "subscores", "Subscores", "Report details")
        self.assertEqual(SubscoreMarkup(markup).fills, [])
        self.assertEqual(markup.count('class="subscore-value-unavailable"'), 3)
        self.assertEqual(markup.count("Not available"), 3)
        self.assertNotIn("2.0 / 2", markup)
        self.assertNotIn("4.0 / 4", markup)
        self.assertNotIn("-3.7 penalty", markup)
        self.assertEqual(data, original)

    def test_missing_non_numeric_and_non_finite_scores_are_neutral(self):
        for value in (None, "missing", float("nan"), float("inf"), -float("inf")):
            for penalty in (True, False):
                with self.subTest(value=value, penalty=penalty):
                    markup = self.render([{"label": "Score", "value": value, "maximum": 2, "penalty": penalty}])
                    self.assertIn("Not available", markup)
                    self.assertEqual(SubscoreMarkup(markup).fills, [])

    def test_available_values_preserve_fraction_bars_and_zero_is_a_valid_score(self):
        rows = [{"label": "Score", "value": value, "maximum": 2} for value in (0, .5, 1, 1.5, 2)]
        markup = self.render(rows)
        fills = SubscoreMarkup(markup).fills
        self.assertEqual(len(fills), 5)
        for fill, width in zip(fills, (0, 25, 50, 75, 100)):
            self.assertIn(f"width:{width}%;", fill)
        self.assertIn("0.0 / 2", markup)
        self.assertIn("2.0 / 2", markup)
        self.assertNotIn("Not available", markup)

    def test_available_penalties_remain_text_only(self):
        markup = self.render([{"label": "Flawed models", "value": value, "penalty": True} for value in (-3.7, 0)])
        self.assertIn("-3.7 penalty", markup)
        self.assertIn("no penalty", markup)
        self.assertEqual(SubscoreMarkup(markup).fills, [])
        self.assertNotIn('class="subscore-bar"', markup)

    def test_legacy_available_data_and_missing_rows_keep_their_behavior(self):
        markup = app._subscores_html({"subscores": [{"label": "CV", "value": "1.5", "maximum": 2}]},
                                     "subscores", "Subscores", "Report details")
        self.assertIn("1.5 / 2", markup)
        self.assertIn("width:75%;", markup)
        self.assertEqual(app._subscores_html({}, "subscores", "Subscores", "Report details"), "")
