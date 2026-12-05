"""The report oracle must detect changed scores and lost/misclassified warnings."""

from copy import deepcopy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / ".github/interface_tests"))
import app
from report_cases import case, summary_pdf
from report_reference import assert_report_agreement, pdf_summary


class ReportAgreementTests(unittest.TestCase):
    def test_numeric_unavailable_classification_and_empty_warning_summaries(self):
        for options in ({}, {"available": False}, {"classification": True},
                        {"classification": True, "available": False}, {"warnings": False}):
            with self.subTest(options=options):
                _, _, expected = case(**options)
                self.assertEqual(pdf_summary(summary_pdf(expected)), expected)

    def test_reference_detects_numeric_errors_even_when_both_scores_are_in_range(self):
        _, _, expected = case()
        for key in ("interpolation", "boundary"):
            changed = deepcopy(expected)
            changed["scores"][key] = "7.0"
            with self.subTest(key=key), self.assertRaisesRegex(AssertionError, "scores differ"):
                assert_report_agreement(self, changed, summary_pdf(expected))

    def test_reference_detects_missing_extra_repeated_wrong_severity_and_wrong_area_warnings(self):
        _, _, expected = case()
        changes = []
        for mode in ("missing", "extra", "duplicate", "severity", "area"):
            changed = deepcopy(expected)
            warnings = changed["warnings"]
            warning = warnings["interpolation"]["severe"][0]
            if mode == "extra":
                warnings["interpolation"]["severe"].append("Invented warning")
            elif mode == "duplicate":
                warnings["interpolation"]["severe"].append(warning)
            else:
                warnings["interpolation"]["severe"].remove(warning)
                if mode == "severity": warnings["interpolation"]["moderate"].append(warning)
                if mode == "area": warnings["boundary"]["severe"].append(warning)
            changes.append((mode, changed))
        pdf = summary_pdf(expected)
        for mode, changed in changes:
            with self.subTest(mode=mode), self.assertRaisesRegex(AssertionError, "warnings differ"):
                assert_report_agreement(self, changed, pdf)

    def test_unreadable_or_missing_summary_cannot_silently_pass(self):
        import pymupdf
        with pymupdf.open() as document:
            document.new_page().insert_text((30, 30), "A PDF without a results summary")
            pdf = document.tobytes()
        with self.assertRaisesRegex(ValueError, "Results summary"):
            pdf_summary(pdf)

    def test_multi_page_summary_ignores_running_headers_and_footers_between_warning_groups(self):
        import pymupdf
        _, _, expected = case()
        with pymupdf.open(stream=summary_pdf(expected), filetype="pdf") as source:
            text = "\n".join(page.get_text() for page in source)
        left, right = text.split("Boundary robustness warnings", 1)
        with pymupdf.open() as document:
            page = document.new_page(height=1200)
            page.insert_text((30, 30), left + "\nPage 2 of 8\nROBERT v 2.2.3\n", fontsize=9)
            page = document.new_page(height=1200)
            page.insert_text((30, 30), "CheckML Report\nevaluation.csv\nBoundary robustness warnings" + right, fontsize=9)
            pdf = document.tobytes()
        self.assertEqual(pdf_summary(pdf), expected)

    def test_boundary_section_references_match_report_warning_placement(self):
        # A word such as 'extrapolation' is not required in a boundary warning:
        # the report also uses B.1a-c, B.2a-c and B.3, right as area pointers.
        for text in ("Ranking is unreliable (Section B.1c)", "Ranking is unreliable (Sections B.2b)",
                     "Descriptor predictions degrade (Section B.3, right)"):
            with self.subTest(text=text):
                self.assertEqual(app._warning_score_areas(text), ["boundary"])
        for text in ("Failing required tests (Section B.1)", "A test prediction issue (Section B.3)"):
            self.assertEqual(app._warning_score_areas(text), ["interpolation"])
        self.assertEqual(app._warning_score_areas("Joint issue in Interpolation and Boundary robustness"),
                         ["interpolation", "boundary"])


if __name__ == "__main__":
    unittest.main()
