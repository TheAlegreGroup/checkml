"""Evaluation identity must be readable, immutable and safe to render/export."""

from dataclasses import FrozenInstanceError
from datetime import datetime, timezone
from html.parser import HTMLParser
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from result_provenance import EvaluationProvenance


def evaluation(**overrides):
    values = dict(dataset_filename="database.csv", target_column="Target_values",
                  model="Ridge", problem_type="Regression", checkml_version="2.2.0",
                  entry_count=80, descriptor_count=2, started_at_utc="2026-12-04T10:15:30Z")
    values.update(overrides)
    return EvaluationProvenance(**values)


class ProvenanceTests(unittest.TestCase):
    def test_snapshot_is_immutable_and_preserves_the_evaluated_version(self):
        snapshot = evaluation()
        with self.assertRaises(FrozenInstanceError):
            snapshot.checkml_version = "2.2.3"
        self.assertEqual(snapshot.to_dict()["checkml_version"], "2.2.0")
        self.assertIn("2026-12-04 10:15:30", snapshot.render_html())
        self.assertIn("Started (UTC)", snapshot.render_html())

    def test_download_metadata_preserves_types_and_matches_the_summary(self):
        snapshot = evaluation(dataset_filename="molecules_é.csv")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "CheckML_evaluation.json"
            snapshot.write_json(path)
            metadata = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(metadata, snapshot.to_dict())
        self.assertIsInstance(metadata["entry_count"], int)
        self.assertIsInstance(metadata["descriptor_count"], int)
        for value in ("molecules_é.csv", "Target_values", "Ridge", "Regression", "2.2.0", "80 entries", "2 descriptors"):
            self.assertIn(value, snapshot.render_html())

    def test_metadata_text_cannot_inject_markup(self):
        dangerous = '<img src=x onerror="alert(1)">&'
        markup = evaluation(dataset_filename=dangerous, target_column=dangerous, model=dangerous,
                            problem_type=dangerous, checkml_version=dangerous).render_html()
        tags = []

        class Parser(HTMLParser):
            def handle_starttag(self, tag, attrs):
                tags.append(tag)

        Parser().feed(markup)
        self.assertNotIn("img", tags)
        self.assertIn("&lt;img", markup)
        self.assertIn("&amp;", markup)
        self.assertEqual(tags.count("dt"), 5)
        self.assertEqual(tags.count("dd"), 5)

    def test_default_timestamp_has_an_explicit_utc_offset(self):
        values = evaluation().to_dict()
        del values["started_at_utc"]
        snapshot = EvaluationProvenance(**values)
        started = datetime.fromisoformat(snapshot.started_at_utc.replace("Z", "+00:00"))
        self.assertEqual(started.utcoffset(), timezone.utc.utcoffset(started))
        self.assertEqual(started.microsecond, 0)
