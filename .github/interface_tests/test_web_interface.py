"""User journeys through Chromium, including real ROBERT evaluations and downloads."""

import csv
import hashlib
import io
import math
from pathlib import Path
import re
from urllib.parse import urljoin
import zipfile

from playwright.sync_api import expect

from support import BrowserCase, ROOT, VERSIONS, dataset, write_csv


class InterfaceTests(BrowserCase):
    def test_key_elements_navigation_and_responsive_layout(self):
        docs = self.page.get_by_role("link", name="Documentation", exact=True)
        expect(docs).to_have_attribute("href", "https://robert.readthedocs.io/en/latest/Report/score.html")
        self.assertTrue(docs.locator("img").evaluate("e => e.complete && e.naturalWidth > 0"))
        expect(self.page.locator(".brand-logo img")).to_be_visible()
        expect(self.page.locator("#checkml-version input")).to_have_value(VERSIONS[0])
        for label in ("Windows (.exe)", "macOS (.dmg)", "Linux (.deb)"):
            expect(self.page.locator(".desktop-download-actions").locator("a, button").filter(has_text=label)).to_be_visible()
        expect(self.page.locator(".desktop-python-instructions a")).to_have_attribute(
            "href", "https://robert.readthedocs.io/en/latest/Report/checkml_evaluation.html"
        )
        expect(self.page.locator("#dataset-upload")).to_be_visible()
        expect(self.page.locator("#dataset-preview")).to_be_hidden()
        expect(self.page.locator("#target-column input")).to_be_disabled()
        expect(self.page.locator("#run-button")).to_be_disabled()
        expect(self.page.locator("#evaluation-progress")).to_contain_text("Waiting to start")
        for section in ("dataset-requirements", "evaluation-protocol", "model-input-help"):
            toggle = self.page.locator(f"#{section} > .label-wrap")
            expect(toggle).to_be_visible()
            self.assertNotIn("open", toggle.get_attribute("class"))
        favicon = self.page.request.get(urljoin(self.page.url, "/favicon.ico"))
        self.assertEqual(favicon.status, 200)
        self.assertEqual(hashlib.sha256(favicon.body()).digest(), hashlib.sha256((ROOT / "assets/favicon.png").read_bytes()).digest())
        self.page.get_by_role("tab", name="Results", exact=True).click()
        for tab in ("Diagnosis", "PDF report", "Interactive plots", "Figures", "Downloads"):
            control = self.page.get_by_role("tab", name=tab, exact=True)
            control.click()
            expect(control).to_have_attribute("aria-selected", "true")
        self.page.get_by_role("tab", name="Evaluation", exact=True).click()
        for width in (1440, 768, 390, 320):
            self.page.set_viewport_size({"width": width, "height": 1000})
            expect(docs).to_be_visible()
            expect(self.page.locator("#run-button")).to_be_visible()
            expect(self.page.locator("#stop-button")).to_be_visible()
            self.assertTrue(self.page.evaluate("document.documentElement.scrollWidth <= innerWidth"), f"Overflow at {width}px")

    def test_csv_loading_metadata_confirmations_clear_and_reupload(self):
        source = self.artifacts / "database.csv"
        dataset(source, rows=120, smiles=True)
        self.upload(source)
        expect(self.page.locator(".input-status-panel.pass")).to_contain_text("120 entries", timeout=60_000)
        expect(self.page.locator(".input-status-panel.pass")).to_contain_text("2 descriptors")
        expect(self.page.locator("#target-column input")).to_have_value("Target_values")
        expect(self.page.locator("#names-column input")).to_have_value("Name")
        expect(self.page.locator("#smiles-column input")).to_have_value("SMILES")
        preview = self.page.locator("#dataset-preview > .label-wrap")
        expect(preview).to_be_visible(timeout=60_000)
        self.assertNotIn("open", preview.get_attribute("class"))
        expect(self.page.locator("#run-button")).to_be_disabled()
        self.confirm_scope()
        expect(self.page.locator("#run-button")).to_be_enabled()
        self.page.locator('#descriptor-scope-confirmation input[type="checkbox"]').uncheck()
        expect(self.page.locator("#run-button")).to_be_disabled()
        self.page.locator('#descriptor-scope-confirmation input[type="checkbox"]').check()
        expect(self.page.locator("#run-button")).to_be_enabled()
        preview.click()
        expect(self.page.locator("#dataset-preview table")).to_contain_text("sample_000")
        expect(self.page.locator("#dataset-preview .gtitle")).to_contain_text("n = 120")
        self.clear()
        expect(self.page.locator("#run-button")).to_be_disabled()
        expect(self.page.locator("#target-column input")).to_be_disabled()
        self.upload(source)
        expect(preview).to_be_visible(timeout=60_000)
        expect(preview).not_to_have_class(re.compile(r"\bopen\b"))
        expect(self.page.locator("#run-button")).to_be_disabled()
        for component_id in ("descriptor-scope-confirmation", "datapoint-scope-confirmation"):
            expect(self.page.locator(f'#{component_id} input[type="checkbox"]')).not_to_be_checked()

    def test_rejected_uploads_never_offer_an_evaluation(self):
        empty = self.artifacts / "empty.csv"
        empty.write_text("")
        short = self.artifacts / "missing_columns.csv"
        short.write_text("Name,Target_values\na,1\nb,2\n")
        bad_name = self.artifacts / "bad name.csv"
        dataset(bad_name)
        large = self.artifacts / "too_many_entries.csv"
        dataset(large, rows=10_001)
        for source, message in ((empty, "rejected"), (short, "at least"), (bad_name, "file name"), (large, "exceeds")):
            with self.subTest(source=source.name):
                self.page.reload(wait_until="domcontentloaded")
                expect(self.page.locator(".input-status-panel.info")).to_be_visible()
                self.upload(source)
                expect(self.page.locator(".input-status-panel.fail")).to_contain_text(message, timeout=60_000)
                expect(self.page.locator("#run-button")).to_be_disabled()
                expect(self.page.locator("#dataset-preview")).to_be_hidden()
        self.page.reload(wait_until="domcontentloaded")
        expect(self.page.locator(".input-status-panel.info")).to_be_visible()
        invalid = self.artifacts / "text_descriptor.csv"
        records = dataset(invalid)
        records[0]["x1"] = "not_numeric"
        write_csv(invalid, records)
        self.upload(invalid)
        expect(self.page.locator(".input-status-panel.fail")).to_contain_text("containing text", timeout=60_000)
        expect(self.page.locator("#descriptor-scope-confirmation")).to_be_hidden()
        expect(self.page.locator("#run-button")).to_be_disabled()

    def test_help_content_and_keyboard_controls(self):
        source = self.artifacts / "database.csv"
        dataset(source)
        self.upload(source)
        expect(self.page.locator(".input-status-panel.pass")).to_be_visible(timeout=60_000)
        self.confirm_scope()
        expect(self.page.locator("#run-button")).to_be_enabled()
        for section, text in (
            ("dataset-requirements", "Data privacy."),
            ("evaluation-protocol", "5-fold cross-validation repeated 10 times"),
            ("model-input-help", "Default if blank"),
        ):
            toggle = self.page.locator(f"#{section} > .label-wrap")
            toggle.click()
            body = self.page.locator(f'#{section} > [data-testid="accordion-content"]')
            expect(body).to_be_visible()
            expect(body).to_contain_text(text)
            toggle.press("Enter")
            expect(body).to_be_hidden()
        self.select("model-source", "From a hyperparameters CSV (param,value)")
        expect(self.page.locator("#model-params-file")).to_be_visible()
        self.select("model-source", "Pick a scikit-learn model")
        expect(self.page.locator("#sklearn-estimator")).to_be_visible()
        expect(self.page.locator("#model-parameters-table")).to_be_visible()

    def test_version_selection_routes_installer_downloads(self):
        for version in VERSIONS:
            self.select("checkml-version", version)
            for label, suffix in (("Windows (.exe)", ".exe"), ("macOS (.dmg)", ".dmg"), ("Linux (.deb)", ".deb")):
                button = self.page.locator(".desktop-download-actions").locator("a, button").filter(has_text=label)
                installer = ROOT / "downloads" / f"checkml-{version}{suffix}"
                if installer.is_file():
                    expect(button).to_be_enabled()
                    with self.page.expect_download() as downloaded:
                        button.click()
                    download = downloaded.value
                    self.assertEqual(download.suggested_filename, installer.name)
                    received = Path(download.path())
                    self.assertEqual(received.stat().st_size, installer.stat().st_size)
                    with received.open("rb") as actual, installer.open("rb") as expected:
                        self.assertEqual(hashlib.file_digest(actual, "sha256").digest(), hashlib.file_digest(expected, "sha256").digest())
                else:
                    expect(button).to_be_disabled()

    def test_problem_type_switching_and_regression_only_model_guard(self):
        source = self.artifacts / "classification.csv"
        dataset(source, classification=True)
        self.upload(source)
        expect(self.page.locator("#target-column input")).to_be_enabled(timeout=60_000)
        self.page.locator("#problem-type").get_by_role("radio", name="Classification", exact=True).check()
        expect(self.page.locator("#model-source input")).to_have_value("Pick a scikit-learn model")
        self.confirm_scope()
        expect(self.page.locator("#sklearn-estimator")).to_be_visible()
        self.select("sklearn-estimator", "LogisticRegression")
        self.select("model-source", "Default (multivariate linear model, MVL)")
        expect(self.page.locator(".input-status-panel.fail")).to_contain_text("cannot be used for classification")
        expect(self.page.locator("#run-button")).to_be_disabled()
        self.select("model-source", "Pick a scikit-learn model")
        expect(self.page.locator("#run-button")).to_be_enabled()
        self.page.locator("#problem-type").get_by_role("radio", name="Regression", exact=True).check()
        expect(self.page.locator("#model-source input")).to_have_value("Default (multivariate linear model, MVL)")
        expect(self.page.locator("#sklearn-estimator")).to_be_hidden()


class EvaluationTests(BrowserCase):
    def evaluate(self, *, classification=False, partition=False, parameters=False, version=None):
        source = self.artifacts / "evaluation.csv"
        records = dataset(source, classification=classification, partition=partition)
        selected_version = version or VERSIONS[0]
        self.select("checkml-version", selected_version)
        self.upload(source)
        expect(self.page.locator("#target-column input")).to_be_enabled(timeout=60_000)
        if classification:
            self.page.locator("#problem-type").get_by_role("radio", name="Classification", exact=True).check()
            expect(self.page.locator("#model-source input")).to_have_value("Pick a scikit-learn model")
        self.confirm_scope()
        if classification:
            self.select("sklearn-estimator", "LogisticRegression")
        if parameters:
            self.select("model-source", "From a hyperparameters CSV (param,value)")
            params = self.artifacts / "model_parameters.csv"
            params.write_text("param,value\nmodel,Ridge\nalpha,1.0\n")
            self.page.locator('#model-params-file input[type="file"]').set_input_files(str(params))
            expect(self.page.locator("#model-params-file .filename")).to_have_attribute("aria-label", params.name)
        expect(self.page.locator("#run-button")).to_be_enabled()
        self.page.locator("#run-button").click()
        self.wait_for_results()
        expect(self.page.locator(".checkml-version-line")).to_contain_text(selected_version)
        expect(self.page.locator(".score-card")).to_have_count(2)
        if partition:
            expect(self.page.locator(".score-unavailable-card")).to_contain_text("test set was chosen by the user")
            for score in self.page.locator(".score-value").all():
                expect(score).to_have_text("N/A")
        else:
            for score in self.page.locator(".score-value").all():
                self.assertGreaterEqual(float(score.inner_text()), 0)
                self.assertLessEqual(float(score.inner_text()), 10)
        if classification:
            expect(self.page.locator(".boundary-score")).to_contain_text("Disabled for classification")
        self.page.get_by_role("tab", name="Interactive plots", exact=True).click()
        plot = self.page.locator(".interactive-plot .js-plotly-plot").first
        expect(plot).to_be_visible()
        self.assertTrue(plot.evaluate("e => e.data.some(trace => trace.x && trace.x.length > 0)"), "Prediction plot is empty")
        self.page.get_by_role("tab", name="Figures", exact=True).click()
        expect(self.page.locator("#results-figures img").first).to_be_visible()
        self.page.get_by_role("tab", name="Downloads", exact=True).click()
        pdf = self.page.locator('#downloads-tab a[href*=".pdf"]').first
        archive = self.page.locator('#downloads-tab a[href*=".zip"]').first
        expect(pdf).to_be_visible()
        expect(archive).to_be_visible()
        pdf_response = self.page.request.get(pdf.get_attribute("href"))
        zip_response = self.page.request.get(archive.get_attribute("href"))
        self.assertEqual(pdf_response.status, 200)
        self.assertEqual(zip_response.status, 200)
        (self.artifacts / "CheckML_report.pdf").write_bytes(pdf_response.body())
        (self.artifacts / "CheckML_results.zip").write_bytes(zip_response.body())
        self.assertTrue(pdf_response.body().startswith(b"%PDF-"))
        import pymupdf
        with pymupdf.open(stream=pdf_response.body(), filetype="pdf") as report:
            self.assertGreaterEqual(len(report), 1)
            self.assertGreater(sum(len(page.get_text()) for page in report), 500)
        with zipfile.ZipFile(io.BytesIO(zip_response.body())) as bundle:
            self.assertIsNone(bundle.testzip())
            self.assertIn(f"CheckML {selected_version}", bundle.read("CheckML_version.txt").decode())
            captured = list(csv.DictReader(io.StringIO(bundle.read(source.name).decode("utf-8-sig"))))
            self.assertEqual({row["Name"] for row in captured}, {row["Name"] for row in records})
            predicted = {}
            for name in bundle.namelist():
                if not name.startswith("PREDICT/") or not name.endswith(".csv"):
                    continue
                for row in csv.DictReader(io.StringIO(bundle.read(name).decode("utf-8-sig"))):
                    if "Target_values_pred" in row:
                        self.assertTrue(math.isfinite(float(row["Target_values_pred"])))
                        predicted[row["Name"]] = row
            self.assertEqual(set(predicted), {row["Name"] for row in records}, "Missing/stale predictions")
            held_out = {name for name, row in predicted.items() if row.get("Set", "").lower() == "test"}
            self.assertGreater(len(held_out), 0)
            self.assertLess(len(held_out), len(records))
            if partition:
                self.assertEqual(held_out, {row["Name"] for row in records if row["Set"] == "Test"})
            if classification:
                accuracy = sum(float(predicted[row["Name"]]["Target_values_pred"]) == row["Target_values"] for row in records) / len(records)
                self.assertGreater(accuracy, .8, "Classifier predictions do not match the synthetic relationship")
            else:
                mean = sum(row["Target_values"] for row in records) / len(records)
                error = sum((float(predicted[row["Name"]]["Target_values_pred"]) - row["Target_values"]) ** 2 for row in records)
                variance = sum((row["Target_values"] - mean) ** 2 for row in records)
                self.assertLess(error / variance, .2, "Regressor predictions do not match the synthetic relationship")
            if parameters:
                self.assertIn("Ridge", bundle.read("model_params.csv").decode())
        return selected_version

    def test_evaluation_01_default_regression(self):
        self.evaluate()

    def test_evaluation_02_classification_and_alternate_release(self):
        self.evaluate(classification=True, version=VERSIONS[-1])

    def test_evaluation_03_hyperparameters_and_user_defined_test_set(self):
        self.evaluate(partition=True, parameters=True)
