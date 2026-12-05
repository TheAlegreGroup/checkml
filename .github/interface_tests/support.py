"""Deterministic datasets and browser helpers; no backend mocks or protocol shortcuts."""

import csv
import json
import os
from pathlib import Path
import random
import time
import unittest
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright
from browser_diagnostics import is_deferred_resize_notification

ROOT = Path(__file__).resolve().parents[2]
VERSIONS = sorted(
    [entry["id"] for entry in json.loads((ROOT / "checkml_versions.json").read_text())["versions"]],
    key=lambda value: tuple(map(int, value.split("."))), reverse=True,
)


def observe_log_polls(page):
    config = page.request.get(os.environ["CHECKML_TEST_BASE_URL"] + "/config").json()
    timer = next(component for component in config["components"] if component["type"] == "timer")
    callback = next(dependency["id"] for dependency in config["dependencies"]
                    if [timer["id"], "tick"] in dependency["targets"])
    requests = []
    def record(request):
        if request.method == "POST" and urlsplit(request.url).path.endswith("/run/predict"):
            if request.post_data_json.get("fn_index") == callback:
                requests.append(request)
    page.on("request", record)
    return requests, float(timer["props"]["value"]), callback


def dataset(path, *, rows=80, classification=False, smiles=False, partition=False):
    rng = random.Random(5741)
    records = []
    for index in range(rows):
        if classification:
            target = index % 2
            x1 = rng.gauss(2 if target else -2, .5)
            x2 = rng.uniform(-1, 1)
        else:
            x1, x2 = rng.uniform(-4, 4), rng.uniform(-2, 2)
            target = 2.5 * x1 - .8 * x2 + rng.gauss(0, .15)
        record = {"Name": f"sample_{index:03d}", "Target_values": target, "x1": x1, "x2": x2}
        if smiles:
            record["SMILES"] = "CCO"
        if partition:
            record["Set"] = "Test" if index >= rows * .8 else "Training"
        records.append(record)
    write_csv(path, records)
    return records


def write_csv(path, records):
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(records[0]))
        writer.writeheader()
        writer.writerows(records)


class BrowserCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        expect.set_options(timeout=15_000)
        cls.playwright = sync_playwright().start()
        cls.browser_name = os.getenv("CHECKML_TEST_BROWSER", "chromium")
        options = {"headless": True}
        if os.getenv("CHECKML_TEST_BROWSER_EXECUTABLE"):
            options["executable_path"] = os.environ["CHECKML_TEST_BROWSER_EXECUTABLE"]
        try:
            cls.browser = getattr(cls.playwright, cls.browser_name).launch(**options)
        except Exception:
            cls.playwright.stop()
            raise

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.playwright.stop()

    def setUp(self):
        self.artifacts = Path(os.environ["CHECKML_TEST_ARTIFACTS"]) / self.id().rsplit(".", 1)[-1]
        self.artifacts.mkdir(parents=True, exist_ok=True)
        self.context = self.browser.new_context(viewport={"width": 1440, "height": 1100}, reduced_motion="reduce")
        self.context.tracing.start(screenshots=True, snapshots=True, sources=True)
        self.page = self.context.new_page()
        self.page.set_default_timeout(30_000)
        self.browser_errors = []
        self.resize_notifications = []
        self.page.on("pageerror", self.record_browser_error)
        try:
            self.page.goto(os.environ["CHECKML_TEST_BASE_URL"], wait_until="domcontentloaded", timeout=90_000)
            expect(self.page.get_by_role("tab", name="Evaluation", exact=True)).to_be_visible(timeout=60_000)
        except Exception:
            # unittest does not call tearDown when setUp fails. Preserve startup
            # evidence and close this context even if the frontend never mounts.
            try:
                self.page.screenshot(path=str(self.artifacts / "page.png"), full_page=True, timeout=15_000)
                (self.artifacts / "page.html").write_text(self.page.content(), encoding="utf-8")
            finally:
                self.context.tracing.stop(path=str(self.artifacts / "trace.zip"))
                self.context.close()
            raise

    def record_browser_error(self, error):
        if is_deferred_resize_notification(self.browser_name, error.message, error.stack):
            self.resize_notifications.append({"message": error.message, "time": time.monotonic()})
        else:
            self.browser_errors.append(str(error))

    def tearDown(self):
        result = self._outcome.result
        failed = bool(self.browser_errors) or any(
            test is self or getattr(test, "test_case", None) is self
            for test, _ in result.failures + result.errors
        )
        resize_settled = True
        try:
            self.page.screenshot(path=str(self.artifacts / "page.png"), full_page=True, timeout=15_000)
            (self.artifacts / "page.html").write_text(self.page.content(), encoding="utf-8")
            if self.resize_notifications:
                before = len(self.resize_notifications)
                self.page.wait_for_timeout(500)
                resize_settled = len(self.resize_notifications) == before
                (self.artifacts / "resize-notifications.json").write_text(json.dumps({
                    "engine": self.browser_name, "settled": resize_settled,
                    "notifications": self.resize_notifications,
                }, indent=2), encoding="utf-8")
        except Exception:
            failed = True
            raise
        finally:
            failed = failed or bool(self.browser_errors) or not resize_settled or len(self.resize_notifications) > 32
            self.context.tracing.stop(path=str(self.artifacts / "trace.zip") if failed else None)
            if not failed:
                (self.artifacts / "trace.zip").unlink(missing_ok=True)
            self.context.close()
        self.assertEqual(self.browser_errors, [], "Unhandled browser JavaScript errors")
        self.assertTrue(resize_settled, "Resize notifications continued after the layout should have settled")
        self.assertLessEqual(len(self.resize_notifications), 32, "Excessive resize notifications")

    def select(self, component_id, option):
        self.page.locator(f"#{component_id} input").click()
        self.page.get_by_role("option", name=option, exact=True).click()
        expect(self.page.locator(f"#{component_id} input")).to_have_value(option)

    def upload(self, path):
        self.page.locator('#dataset-upload input[type="file"]').set_input_files(str(path))

    def clear(self):
        self.page.locator("#dataset-upload").get_by_role("button", name="Clear", exact=True).click()
        expect(self.page.locator(".input-status-panel.info")).to_be_visible(timeout=60_000)
        expect(self.page.locator("#dataset-preview")).to_be_hidden(timeout=60_000)

    def confirm_scope(self):
        for component_id in ("descriptor-scope-confirmation", "datapoint-scope-confirmation"):
            self.page.locator(f'#{component_id} input[type="checkbox"]').check()

    def wait_for_results(self):
        deadline = time.monotonic() + int(os.getenv("CHECKML_TEST_EVALUATION_TIMEOUT", "900"))
        status = self.page.locator("#run-status")
        while time.monotonic() < deadline:
            text = status.inner_text()
            if "❌" in text:
                self.fail(f"Evaluation failed: {text}; inspect the trace and server log")
            if "No PDF report" in text:
                self.fail(f"Evaluation did not produce its report: {text}")
            if "Results are ready" in text:
                expect(self.page.get_by_role("tab", name="Results", exact=True)).to_have_attribute("aria-selected", "true", timeout=30_000)
                expect(self.page.locator(".results-notice")).to_contain_text("Results ready")
                return
            self.page.wait_for_timeout(500)
        self.fail(f"Evaluation timed out: {status.inner_text()}")
