"""User journeys through Chromium, including real ROBERT evaluations and downloads."""

import csv
import hashlib
import io
import json
import math
from pathlib import Path
import re
import time
from urllib.parse import parse_qs, urljoin, urlsplit
import zipfile

from playwright.sync_api import expect

from support import BrowserCase, ROOT, VERSIONS, dataset, write_csv, observe_log_polls
from contrast import MEASURE_TEXT, assert_text_contrast
from ui_assets import CSS, SCRIPTS
from report_reference import assert_report_agreement, dashboard_summary


class InterfaceTests(BrowserCase):
    def test_external_styles_and_all_browser_callbacks_are_loaded_and_valid(self):
        config = self.page.request.get(urljoin(self.page.url, "/config")).json()
        self.assertEqual(config["css"], CSS)
        wired = {dependency.get("js") for dependency in config["dependencies"] if dependency.get("js")}
        for name, source in SCRIPTS.items():
            self.assertIn(source, wired, f"The {name} callback is not bound to the interface")
        parsed = self.page.evaluate("""sources => sources.map(([name, source]) => {
            const callback = new Function('return (\\n' + source + '\\n)')();
            if (typeof callback !== 'function') throw new Error(name + ' is not a callback function');
            return name;
        })""", list(SCRIPTS.items()))
        self.assertCountEqual(parsed, SCRIPTS)

    def test_delayed_column_scope_response_after_clear_cannot_restore_old_confirmations(self):
        source = self.artifacts / "database.csv"
        dataset(source)
        self.upload(source)
        expect(self.page.locator(".input-status-panel.pass")).to_be_visible(timeout=60_000)
        config = self.page.request.get(urljoin(self.page.url, "/config")).json()
        component = next(c["id"] for c in config["components"] if c["props"].get("elem_id") == "dataset-scope-request")
        callback = next(d["id"] for d in config["dependencies"] if [component, "change"] in d["targets"])
        pending = []
        hold = [True]

        def delay_scope(route):
            if route.request.method == "POST" and route.request.post_data_json.get("fn_index") == callback and hold[0]:
                hold[0] = False
                pending.append(route)
            else:
                route.continue_()

        self.page.route("**/gradio_api/run/predict", delay_scope)
        try:
            self.select("target-column", "x1")
            deadline = time.monotonic() + 15
            while not pending and time.monotonic() < deadline:
                self.page.wait_for_timeout(20)
            self.assertEqual(len(pending), 1)
            self.clear()
            expect(self.page.locator("#target-column input")).to_be_disabled()
            old = pending.pop()
            token = old.request.post_data_json["data"][0]
            with self.page.expect_response(lambda response: response.request.method == "POST"
                                           and response.url.endswith("/run/predict")
                                           and response.request.post_data_json.get("fn_index") == callback
                                           and response.request.post_data_json["data"][0] == token) as completed:
                old.continue_()
            self.assertEqual(completed.value.status, 200)
            self.page.wait_for_timeout(300)
            expect(self.page.locator(".input-status-panel.info")).to_contain_text("Upload a CSV")
            expect(self.page.locator(".input-status-panel.caution")).to_have_count(0)
            expect(self.page.locator("#run-button")).to_be_disabled()
        finally:
            for route in pending:
                route.continue_()
            self.page.unroute("**/gradio_api/run/predict", delay_scope)

    def test_idle_page_and_rejected_uploads_do_not_poll_and_manual_refresh_stays_available(self):
        requests, interval, callback = observe_log_polls(self.page)
        self.page.wait_for_timeout(int(interval * 2200))
        self.assertEqual(requests, [])
        self.page.locator("#live-log-panel > .label-wrap").click()
        with self.page.expect_response(lambda response: response.request.method == "POST"
                                       and response.url.endswith("/run/predict")
                                       and response.request.post_data_json.get("fn_index") == callback):
            self.page.locator("#refresh-live-log").click()
        self.assertEqual(len(requests), 1)
        invalid = self.artifacts / "invalid.csv"
        invalid.write_text("Name,y,x,x\na,1,2,3\n")
        self.upload(invalid)
        expect(self.page.locator(".input-status-panel.fail")).to_be_visible(timeout=60_000)
        self.page.wait_for_timeout(int(interval * 2200))
        self.assertEqual(len(requests), 1)
        expect(self.page.locator("#live-log-panel textarea")).to_have_value("")

    def configure_ridge(self):
        source = self.artifacts / "database.csv"
        dataset(source)
        self.upload(source)
        expect(self.page.locator(".input-status-panel.pass")).to_be_visible(timeout=60_000)
        self.confirm_scope()
        self.select("model-source", "Pick a scikit-learn model")
        expect(self.page.locator("#sklearn-estimator input")).to_be_enabled(timeout=180_000)
        self.select("sklearn-estimator", "Ridge")
        expect(self.parameter_cell("alpha", 0)).to_be_visible()
        expect(self.page.locator("#run-button")).to_be_enabled()

    def parameter_cell(self, name, column):
        row = self.page.locator("#model-parameters-table .virtual-row").filter(
            has=self.page.get_by_role("button", name=name, exact=True)
        )
        return row.locator(f'[data-col="{column}"]')

    def edit_parameter(self, name, value):
        self.parameter_cell(name, 1).dblclick()
        editor = self.page.locator('#model-parameters-table').get_by_role("textbox", name="Edit cell", exact=True)
        expect(editor).to_have_count(1)
        editor.fill(value)
        editor.press("Enter")

    def test_version_switch_clears_overrides_and_ignores_a_delayed_model_catalog(self):
        self.configure_ridge()
        self.edit_parameter("alpha", ".5")
        expect(self.page.locator("#run-button")).to_be_enabled()
        config = self.page.request.get(urljoin(self.page.url, "/config")).json()
        component = next(c["id"] for c in config["components"] if c["props"].get("elem_id") == "model-catalog-request")
        callback = next(d["id"] for d in config["dependencies"] if [component, "change"] in d["targets"])
        pending = []

        def delay_catalog(route):
            if (route.request.method == "POST" and route.request.post_data_json.get("fn_index") == callback
                    and route.request.post_data_json["data"][0]["version"] == VERSIONS[-1]):
                pending.append((route, route.fetch(timeout=120_000)))
            else:
                route.continue_()

        self.page.route("**/gradio_api/run/predict", delay_catalog)
        try:
            self.select("checkml-version", VERSIONS[-1])
            expect(self.page.locator("#run-button")).to_be_disabled()
            expect(self.page.locator("#model-parameters-table")).to_be_hidden()
            expect(self.page.locator("#model-settings-status")).to_contain_text("Loading model settings")
            deadline = time.monotonic() + 120
            while not pending and time.monotonic() < deadline:
                self.page.wait_for_timeout(20)
            self.assertEqual(len(pending), 1)
            self.select("checkml-version", VERSIONS[0])
            expect(self.page.locator("#model-settings-status")).to_contain_text(f"Model settings: CheckML {VERSIONS[0]}")
            expect(self.parameter_cell("alpha", 1)).to_have_text("")
            expect(self.page.locator("#run-button")).to_be_enabled()
            old, response = pending.pop()
            old.fulfill(response=response)
            self.page.wait_for_timeout(400)
            expect(self.page.locator("#model-settings-status")).to_contain_text(f"Model settings: CheckML {VERSIONS[0]}")
            expect(self.page.locator("#sklearn-estimator input")).to_have_value("Ridge")
            expect(self.parameter_cell("alpha", 1)).to_have_text("")
            expect(self.page.locator("#run-button")).to_be_enabled()
        finally:
            for route, response in pending:
                route.fulfill(response=response)
            self.page.unroute("**/gradio_api/run/predict", delay_catalog)

    def test_failed_catalog_hides_the_old_table_and_disables_evaluation_until_recovery(self):
        self.configure_ridge()
        config = self.page.request.get(urljoin(self.page.url, "/config")).json()
        component = next(c["id"] for c in config["components"] if c["props"].get("elem_id") == "model-catalog-request")
        callback = next(d["id"] for d in config["dependencies"] if [component, "change"] in d["targets"])

        def fail_catalog(route):
            if route.request.method != "POST" or route.request.post_data_json.get("fn_index") != callback:
                route.continue_()
                return
            response = route.fetch(timeout=120_000)
            body = response.json()
            body["data"][0] = {"request": route.request.post_data_json["data"][0]["request"],
                               "picker": True, "error": True,
                               "message": "Model settings could not be loaded. Evaluation remains disabled."}
            route.fulfill(response=response, json=body)

        self.page.route("**/gradio_api/run/predict", fail_catalog)
        try:
            self.select("checkml-version", VERSIONS[-1])
            expect(self.page.locator("#model-settings-status")).to_contain_text("could not be loaded", timeout=120_000)
            expect(self.page.locator("#model-parameters-table")).to_be_hidden()
            expect(self.page.locator("#run-button")).to_be_disabled()
        finally:
            self.page.unroute("**/gradio_api/run/predict", fail_catalog)
        self.select("checkml-version", VERSIONS[0])
        self.select("sklearn-estimator", "Ridge")
        expect(self.parameter_cell("alpha", 0)).to_be_visible()
        expect(self.page.locator("#run-button")).to_be_enabled()

    def test_hyperparameter_names_defaults_are_read_only_and_invalid_overrides_block_evaluation(self):
        self.configure_ridge()
        for column, expected in ((0, "alpha"), (2, "1.0")):
            cell = self.parameter_cell("alpha", column)
            cell.dblclick()
            expect(cell.locator('textarea, input, [contenteditable="true"]')).to_have_count(0)
            cell.get_by_role("button", name=expected, exact=True).press("Enter")
            expect(cell.locator('textarea, input, [contenteditable="true"]')).to_have_count(0)
            expect(cell).to_have_text(expected)
        for value in ("-1", "wrong"):
            self.edit_parameter("alpha", value)
            expect(self.page.locator(".input-status-panel.fail")).to_contain_text("Invalid hyperparameters for Ridge")
            expect(self.page.locator("#run-button")).to_be_disabled()
        self.edit_parameter("alpha", ".5")
        expect(self.page.locator(".input-status-panel.pass")).to_be_visible()
        expect(self.page.locator("#run-button")).to_be_enabled()
        self.edit_parameter("alpha", "")
        expect(self.page.locator("#run-button")).to_be_enabled()
        expect(self.parameter_cell("alpha", 2)).to_have_text("1.0")

    def test_delayed_validation_responses_cannot_replace_the_latest_success_or_failure(self):
        self.configure_ridge()
        config = self.page.request.get(urljoin(self.page.url, "/config")).json()
        component = next(c["id"] for c in config["components"] if c["props"].get("elem_id") == "input-validation-request")
        callback = next(d["id"] for d in config["dependencies"] if [component, "change"] in d["targets"])
        hold = {"next": False, "pending": []}

        def delay_validation(route):
            if route.request.method != "POST" or route.request.post_data_json.get("fn_index") != callback or not hold["next"]:
                route.continue_()
                return
            hold["next"] = False
            response = route.fetch()
            hold["pending"].append((route, response))

        self.page.route("**/gradio_api/run/predict", delay_validation)
        try:
            # An old failure must not disable the corrected configuration.
            hold["next"] = True
            self.edit_parameter("alpha", "-1")
            expect(self.page.locator("#run-button")).to_be_disabled()
            deadline = time.monotonic() + 15
            while not hold["pending"] and time.monotonic() < deadline:
                self.page.wait_for_timeout(20)
            self.assertEqual(len(hold["pending"]), 1)
            self.edit_parameter("alpha", ".5")
            expect(self.page.locator(".input-status-panel.pass")).to_be_visible()
            expect(self.page.locator("#run-button")).to_be_enabled()
            old, response = hold["pending"].pop()
            self.assertFalse(response.json()["data"][0]["valid"])
            old.fulfill(response=response)
            self.page.wait_for_timeout(400)  # Deliver the deliberately delayed response and its client callback.
            expect(self.page.locator(".input-status-panel.pass")).to_be_visible()
            expect(self.page.locator("#run-button")).to_be_enabled()

            # An old success must not re-enable an incomplete model source.
            hold["next"] = True
            self.edit_parameter("alpha", "2")
            deadline = time.monotonic() + 15
            while not hold["pending"] and time.monotonic() < deadline:
                self.page.wait_for_timeout(20)
            self.assertEqual(len(hold["pending"]), 1)
            self.select("model-source", "From a hyperparameters CSV (param,value)")
            expect(self.page.locator(".input-status-panel.fail")).to_contain_text("Upload the model hyperparameters CSV")
            old, response = hold["pending"].pop()
            self.assertTrue(response.json()["data"][0]["valid"])
            old.fulfill(response=response)
            self.page.wait_for_timeout(400)
            expect(self.page.locator(".input-status-panel.fail")).to_contain_text("Upload the model hyperparameters CSV")
            expect(self.page.locator("#run-button")).to_be_disabled()

            # Also release two results back-to-back. Publication must not depend
            # on a pause between network responses or share an obsolete payload.
            self.select("model-source", "Pick a scikit-learn model")
            expect(self.page.locator("#run-button")).to_be_enabled()
            for value, count in (("-1", 1), (".5", 2)):
                hold["next"] = True
                self.edit_parameter("alpha", value)
                deadline = time.monotonic() + 15
                while len(hold["pending"]) < count and time.monotonic() < deadline:
                    self.page.wait_for_timeout(20)
                self.assertEqual(len(hold["pending"]), count)
            newest, newest_response = hold["pending"].pop()
            older, older_response = hold["pending"].pop()
            newest.fulfill(response=newest_response)
            older.fulfill(response=older_response)
            expect(self.page.locator(".input-status-panel.pass")).to_be_visible()
            expect(self.page.locator("#run-button")).to_be_enabled()
        finally:
            for route, response in hold["pending"]:
                route.fulfill(response=response)
            self.page.unroute("**/gradio_api/run/predict", delay_validation)

    def test_contrast_measurement_handles_known_colors_and_nested_transparency(self):
        self.page.evaluate("""() => {
            const reference = document.createElement('div');
            reference.id = 'contrast-reference';
            reference.style.cssText = 'background:#fff;color:#000;opacity:1';
            reference.innerHTML = '<span class="sample" style="color:#000;background:#fff">Black</span>'
                + '<span class="sample" style="color:#fff;background:#000">White</span>'
                + '<div style="background:rgba(0,0,0,.5);opacity:.5">'
                + '<span class="sample" style="color:#000">Nested opacity</span></div>';
            document.body.append(reference);
        }""")
        try:
            measured = self.page.locator("#contrast-reference .sample").evaluate_all(MEASURE_TEXT)
            self.assertEqual(len(measured), 3)
            self.assertAlmostEqual(measured[0]["ratio"], 21)
            self.assertAlmostEqual(measured[1]["ratio"], 21)
            self.assertEqual(measured[2]["foreground"], [.5, .5, .5, 1])
            self.assertEqual(measured[2]["background"], [.75, .75, .75, 1])
            self.assertLess(measured[2]["ratio"], 4.5)
        finally:
            self.page.locator("#contrast-reference").evaluate("e => e.remove()")

    def test_validation_text_contrast_in_info_pass_caution_and_failure_states(self):
        assert_text_contrast(self, self.page.locator(".input-status-title, .input-status-panel p"), "upload-info")
        source = self.artifacts / "database.csv"
        dataset(source)
        self.upload(source)
        expect(self.page.locator(".input-status-panel.pass")).to_be_visible(timeout=60_000)
        expect(self.page.locator(".input-status-panel.caution")).to_have_count(2)
        assert_text_contrast(self, self.page.locator(".input-status-title, .input-status-panel p"), "pass-and-caution")
        self.page.locator(".dataset-checks-card").screenshot(path=str(self.artifacts / "validation-colors.png"))
        self.clear()
        invalid = self.artifacts / "invalid.csv"
        invalid.write_text("Name,y,x,x\na,1,2,3\n")
        self.upload(invalid)
        expect(self.page.locator(".input-status-panel.fail")).to_contain_text("Duplicate", timeout=60_000)
        assert_text_contrast(self, self.page.locator(".input-status-title, .input-status-panel p, .input-status-panel li"), "failure")

    def test_upload_endpoint_rejects_over_20_mb_even_without_the_file_widget(self):
        # Exercise the production multipart parser: a client/API cannot bypass
        # the browser's size check. The exact limit is accepted by transport;
        # CSV semantics are checked separately when a component loads the file.
        for size, expected in [(20_000_000, 200), (20_000_001, 413)]:
            with self.subTest(size=size):
                response = self.page.request.post(
                    urljoin(self.page.url, "/gradio_api/upload"),
                    multipart={"files": {"name": "size_boundary.csv", "mimeType": "text/csv", "buffer": b"x" * size}},
                    timeout=60_000,
                )
                self.assertEqual(response.status, expected, response.text()[:300])
        expect(self.page.locator("#run-button")).to_be_disabled()

    def test_binary_and_formula_uploads_fail_and_corrected_csv_can_load(self):
        source = self.artifacts / "untrusted.csv"
        for content, message in [(b"Name,y,x\na,1,2\x00\n", "binary"), (b"Name,y,x\n=1+1,1,2\n", "formula")]:
            with self.subTest(message=message):
                self.page.reload(wait_until="domcontentloaded")
                expect(self.page.locator(".input-status-panel.info")).to_be_visible()
                source.write_bytes(content)
                self.upload(source)
                expect(self.page.locator(".input-status-panel.fail")).to_contain_text(message, timeout=60_000)
                expect(self.page.locator(".input-status-panel.pass")).to_have_count(0)
                expect(self.page.locator("#dataset-preview")).to_be_hidden()
                expect(self.page.locator("#run-button")).to_be_disabled()
        dataset(source, smiles=True)
        self.upload(source)
        expect(self.page.locator(".input-status-panel.pass")).to_contain_text("80 entries", timeout=60_000)
        self.confirm_scope()
        expect(self.page.locator("#run-button")).to_be_enabled()

    def test_hyperparameter_errors_disable_evaluation_until_csv_is_corrected(self):
        source = self.artifacts / "database.csv"
        dataset(source)
        self.upload(source)
        expect(self.page.locator(".input-status-panel.pass")).to_be_visible(timeout=60_000)
        self.confirm_scope()
        self.select("model-source", "From a hyperparameters CSV (param,value)")
        expect(self.page.locator("#run-button")).to_be_disabled()
        params = self.artifacts / "parameters.csv"
        for content, message in [
            ("param,value\nmodel,Ridge\nmodel,MVL\n", "Duplicate"),
            ("param,value\nmodel,Ridge\nalpha,1\n" + " " * 1_000_000, "limit is 1 MB"),
        ]:
            with self.subTest(message=message):
                params.write_text(content)
                self.page.locator('#model-params-file input[type="file"]').set_input_files(str(params))
                expect(self.page.locator(".input-status-panel.fail")).to_contain_text(message, timeout=60_000)
                expect(self.page.locator(".input-status-panel.pass")).to_have_count(0)
                expect(self.page.locator("#run-button")).to_be_disabled()
                self.page.locator("#model-params-file").get_by_role("button", name="Clear", exact=True).click()
                expect(self.page.locator(".input-status-panel.fail")).to_contain_text("Upload the model hyperparameters CSV", timeout=60_000)
        params.write_text("param,value\nmodel,Ridge\nalpha,1.0\n")
        self.page.locator('#model-params-file input[type="file"]').set_input_files(str(params))
        expect(self.page.locator(".input-status-panel.pass")).to_be_visible(timeout=60_000)
        expect(self.page.locator("#run-button")).to_be_enabled()

    def test_favicon_declared_in_page_head_loads_checkml_icon(self):
        expected = hashlib.sha256((ROOT / "assets/favicon.png").read_bytes()).digest()
        for scheme in ("light", "dark"):
            with self.subTest(color_scheme=scheme):
                self.page.emulate_media(color_scheme=scheme)
                self.page.reload(wait_until="domcontentloaded")
                icon = self.page.locator('head link[rel="icon"]')
                expect(icon).to_have_count(1)
                expect(icon).to_have_attribute("type", "image/png")
                icon_url = urljoin(self.page.url, icon.get_attribute("href"))
                self.assertEqual(urlsplit(icon_url).netloc, urlsplit(self.page.url).netloc)
                self.assertEqual(urlsplit(icon_url).path, "/favicon.ico")
                response = self.page.request.get(icon_url)
                self.assertEqual(response.status, 200)
                self.assertEqual(hashlib.sha256(response.body()).digest(), expected)
                # Exercise the browser's image decoder as well as the endpoint:
                # an HTML declaration alone does not establish a usable icon.
                dimensions = self.page.evaluate("""async url => {
                    const image = new Image();
                    image.src = url;
                    await image.decode();
                    return {width: image.naturalWidth, height: image.naturalHeight};
                }""", icon_url)
                self.assertGreater(dimensions["width"], 0)
                self.assertEqual(dimensions["width"], dimensions["height"])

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
        footer = self.page.get_by_role("contentinfo", name="CheckML resources", exact=True)
        project_links = footer.get_by_role("navigation", name="Project links", exact=True)
        destinations = (
            ("Source code", "https://github.com/TheAlegreGroup/checkml"),
            ("Report an interface issue", "https://github.com/TheAlegreGroup/checkml/issues/new?template=bug_report.md"),
            ("ROBERT core and protocols", "https://github.com/TheAlegreGroup/robert"),
        )
        expect(project_links.get_by_role("link")).to_have_count(3)
        project_links.get_by_role("link", name=destinations[0][0], exact=True).focus()
        # Check native Tab order before opening popups, while this page owns focus.
        for index, (label, _) in enumerate(destinations):
            link = project_links.get_by_role("link", name=label, exact=True)
            expect(link).to_be_focused()
            if index < len(destinations) - 1:
                link.press("Tab")
        # Follow the links without depending on GitHub availability or signing in.
        self.context.route("https://github.com/TheAlegreGroup/**", lambda route: route.fulfill(
            status=200, content_type="text/html", body="<title>Project destination</title>"))
        source_page_url = self.page.url
        for label, destination in destinations:
            link = project_links.get_by_role("link", name=label, exact=True)
            expect(link).to_have_attribute("href", destination)
            expect(link).to_have_attribute("target", "_blank")
            self.assertTrue({"noopener", "noreferrer"}.issubset(set(link.get_attribute("rel").split())))
            expect(link.locator("svg")).to_have_attribute("aria-hidden", "true")
            with self.context.expect_page() as opened:
                link.press("Enter")
            popup = opened.value
            try:
                popup.wait_for_load_state("domcontentloaded")
                expect(popup).to_have_url(destination)
                self.assertIsNone(popup.evaluate("window.opener"))
            finally:
                popup.close()
            self.assertEqual(self.page.url, source_page_url)
        template = parse_qs(urlsplit(destinations[1][1]).query)["template"][0]
        self.assertTrue((ROOT / ".github/ISSUE_TEMPLATE" / template).is_file())
        expect(footer.get_by_role("link", name="ddalmau@unizar.es", exact=True)).to_have_attribute("href", "mailto:ddalmau@unizar.es")
        expect(footer.get_by_role("link", name="jv.alegre@csic.es", exact=True)).to_have_attribute("href", "mailto:jv.alegre@csic.es")
        expect(footer).to_contain_text("Default version:")
        self.page.get_by_role("tab", name="Results", exact=True).click()
        expect(footer).to_be_visible()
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
            for label, _ in destinations:
                link = project_links.get_by_role("link", name=label, exact=True)
                expect(link).to_be_visible()
                box = link.bounding_box()
                self.assertGreaterEqual(box["x"], 0)
                self.assertLessEqual(box["x"] + box["width"], width + 1)
            self.assertTrue(self.page.evaluate("document.documentElement.scrollWidth <= innerWidth"), f"Overflow at {width}px")

    def test_locked_steps_explain_upload_and_each_missing_confirmation(self):
        setup = self.page.locator("#evaluation-setup")
        model = self.page.locator("#model-configuration")
        model_notice = model.locator(":scope > .step-lock-guidance")
        for card in (setup, model):
            expect(card).to_have_attribute("aria-disabled", "true")
            expect(card.locator(":scope > .step-lock-guidance")).to_contain_text("Upload a valid CSV in step 1")
            card.hover()
            expect(card).to_have_attribute("title", re.compile("Upload a valid CSV"))
            description = card.get_attribute("aria-describedby")
            expect(self.page.locator(f"#{description}")).to_be_visible()
            self.assertEqual(card.evaluate("e => getComputedStyle(e).pointerEvents"), "auto")
        setup.focus()
        expect(setup).to_be_focused()
        setup.press("Tab")
        expect(model).to_be_focused()
        model.press("Tab")
        self.assertFalse(model.evaluate("e => e.contains(document.activeElement)"))
        self.assertTrue(self.page.locator("#model-source input").evaluate("e => Boolean(e.closest('[inert]'))"))
        model.screenshot(path=str(self.artifacts / "locked-model-before-upload.png"))

        rejected = self.artifacts / "duplicate_headers.csv"
        rejected.write_text("Name,Target_values,x1,x1\na,1,2,3\n", encoding="utf-8")
        self.upload(rejected)
        expect(self.page.locator(".input-status-panel.fail")).to_be_visible(timeout=60_000)
        for card in (setup, model):
            expect(card).to_have_attribute("aria-disabled", "true")

        valid = self.artifacts / "valid.csv"
        dataset(valid)
        self.upload(valid)
        expect(self.page.locator(".input-status-panel.pass")).to_be_visible(timeout=60_000)
        expect(setup).not_to_have_attribute("aria-disabled", "true")
        expect(setup.locator(":scope > .step-lock-guidance")).to_be_hidden()
        expect(setup).not_to_have_attribute("title")
        expect(model_notice).to_contain_text("the final model descriptors and the complete dataset")
        descriptor = self.page.locator('#descriptor-scope-confirmation input[type="checkbox"]')
        entries = self.page.locator('#datapoint-scope-confirmation input[type="checkbox"]')
        descriptor.check()
        expect(model_notice).to_contain_text("for the complete dataset")
        expect(model_notice).not_to_contain_text("final model descriptors")
        expect(model).to_have_attribute("title", re.compile("complete dataset"))
        entries.check()
        expect(model).not_to_have_attribute("aria-disabled", "true")
        expect(model_notice).to_be_hidden()
        expect(model).not_to_have_attribute("title")
        self.assertFalse(self.page.locator("#model-source input").evaluate("e => Boolean(e.closest('[inert]'))"))
        expect(self.page.locator("#run-button")).to_be_enabled()
        descriptor.uncheck()
        expect(model_notice).to_contain_text("for the final model descriptors")
        expect(model).to_have_attribute("aria-disabled", "true")
        expect(self.page.locator("#run-button")).to_be_disabled()
        for width in (768, 390, 320):
            self.page.set_viewport_size({"width": width, "height": 1100})
            expect(model_notice).to_be_visible()
            self.assertTrue(self.page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
        model.screenshot(path=str(self.artifacts / "locked-model-missing-confirmation.png"))

        self.page.set_viewport_size({"width": 1440, "height": 1100})
        self.clear()
        for card in (setup, model):
            expect(card).to_have_attribute("aria-disabled", "true")
            expect(card).to_have_attribute("title", re.compile("Upload a valid CSV"))
        binary = self.artifacts / "binary.csv"
        dataset(binary, classification=True)
        self.upload(binary)
        expect(self.page.locator("#problem-type-warning .problem-type-needed")).to_be_visible(timeout=60_000)
        self.confirm_scope()
        expect(model_notice).to_contain_text("for the selected problem type")
        expect(model_notice).not_to_contain_text("final model descriptors")
        self.page.locator('#problem-type-confirmation input[type="checkbox"]').check()
        expect(model_notice).to_be_hidden()
        expect(self.page.locator("#run-button")).to_be_enabled()

        self.clear()
        invalid = self.artifacts / "text_descriptor.csv"
        rows = dataset(invalid)
        rows[0]["x1"] = "not_numeric"
        write_csv(invalid, rows)
        self.upload(invalid)
        expect(self.page.locator(".input-status-panel.fail")).to_contain_text("containing text", timeout=60_000)
        expect(model_notice).to_contain_text("Fix any reported issues")
        expect(model).to_have_attribute("aria-disabled", "true")
        expect(setup).not_to_have_attribute("aria-disabled", "true")
        expect(self.page.locator("#target-column input")).to_be_enabled()

    def test_confirmation_toggles_preserve_dataset_layout_while_validating(self):
        source = self.artifacts / "binary.csv"
        dataset(source, classification=True)
        config = self.page.request.get(urljoin(self.page.url, "/config")).json()
        request_id = next(c["id"] for c in config["components"]
                          if c["props"].get("elem_id") == "input-validation-request")
        callback = next(d["id"] for d in config["dependencies"] if [request_id, "change"] in d["targets"])
        pending = []

        def hold_validation(route):
            if route.request.method == "POST" and route.request.post_data_json.get("fn_index") == callback:
                pending.append(route)
            else:
                route.continue_()

        ids = ("descriptor-scope-confirmation", "datapoint-scope-confirmation", "problem-type-confirmation")
        checks = [self.page.locator(f'#{component} input[type="checkbox"]') for component in ids]
        for width in (1440, 390):
            with self.subTest(width=width):
                self.page.set_viewport_size({"width": width, "height": 1100})
                self.upload(source)
                expect(self.page.locator(".input-status-panel.pass")).to_be_visible(timeout=60_000)
                for checkbox in checks:
                    expect(checkbox).to_be_visible()
                    expect(checkbox).not_to_be_checked()
                status = self.page.locator(".dataset-checks-card .input-status-panel.pass").inner_html()
                upload_width = self.page.locator("#dataset-upload").bounding_box()["width"]
                self.page.route("**/gradio_api/run/predict", hold_validation)
                try:
                    for index in (0, 1, 2, 2, 1, 0):
                        checkbox = checks[index]
                        checkbox.set_checked(not checkbox.is_checked())
                        deadline = time.monotonic() + 15
                        while not pending and time.monotonic() < deadline:
                            self.page.wait_for_timeout(20)
                        self.assertEqual(len(pending), 1, "Confirmation must still validate on the server")
                        # Keep the request pending through multiple frames so a
                        # fast local server cannot hide the transient layout.
                        self.page.wait_for_timeout(150)
                        expect(self.page.locator(".dataset-checks-card .input-status-panel.info")).to_have_count(0)
                        self.assertEqual(self.page.locator(".dataset-checks-card .input-status-panel.pass").inner_html(), status)
                        for item in checks:
                            expect(item).to_be_visible()
                        self.assertAlmostEqual(self.page.locator("#dataset-upload").bounding_box()["width"], upload_width, delta=1)
                        expect(self.page.locator("#run-button")).to_be_disabled()
                        with self.page.expect_response(lambda response: response.request.method == "POST"
                                                       and response.url.endswith("/run/predict")
                                                       and response.request.post_data_json.get("fn_index") == callback) as completed:
                            pending.pop().continue_()
                        self.assertEqual(completed.value.status, 200)
                        if all(item.is_checked() for item in checks):
                            expect(self.page.locator("#run-button")).to_be_enabled()
                        else:
                            expect(self.page.locator("#run-button")).to_be_disabled()
                finally:
                    for route in pending:
                        route.continue_()
                    pending.clear()
                    self.page.unroute("**/gradio_api/run/predict", hold_validation)
                self.clear()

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
        expect(self.page.locator("#target-distribution text").filter(has_text="n = 120")).to_be_visible()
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
        wide = self.artifacts / "too_many_descriptors.csv"
        write_csv(wide, [{"Name": f"sample_{n}", "Target_values": n * .5,
                          **{f"x{column}": n + column for column in range(301)}} for n in range(80)])
        for source, message in ((empty, "rejected"), (short, "at least"), (bad_name, "file name"),
                                (large, "exceeds"), (wide, "301 descriptors")):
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
            if section == "dataset-requirements":
                notice = body.locator(".privacy-note")
                expect(notice).to_contain_text("become eligible for automatic deletion after 6 hours")
                expect(notice).to_contain_text("Cleanup runs hourly while the service is running")
                expect(notice).to_contain_text("Download your results promptly")
                expect(notice).not_to_contain_text("are deleted automatically after")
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

    def distribution(self, kind, *, classes=None):
        chart = self.page.locator("#target-distribution .js-plotly-plot")
        self.page.locator("#target-distribution").scroll_into_view_if_needed()
        self.page.wait_for_function("""({kind, classes}) => {
            const plot = document.querySelector('#target-distribution .js-plotly-plot');
            const trace = plot?._fullData?.[0];
            return trace?.type === kind && (classes == null || trace.customdata?.length === classes);
        }""", arg={"kind": kind, "classes": classes})
        return chart.evaluate("""plot => {
            const trace = plot._fullData[0];
            return {kind: trace.type, orientation: trace.orientation,
                x: Array.from(trace.x || []), y: Array.from(trace.y || []),
                names: Array.from(trace.customdata || []),
                xType: plot._fullLayout.xaxis.type, yType: plot._fullLayout.yaxis.type};
        }""")

    def test_target_distribution_follows_problem_type_and_target_selection(self):
        source = self.artifacts / "numeric_classes.csv"
        write_csv(source, [{"Name": f"sample_{n}", "Target_values": n % 12,
                            "alternate_target": n % 3, "x": n * .1} for n in range(480)])
        self.upload(source)
        expect(self.page.locator(".input-status-panel.pass")).to_be_visible(timeout=60_000)
        self.page.locator("#dataset-preview > .label-wrap").click()
        histogram = self.distribution("histogram")
        self.assertEqual(len(histogram["x"]), 480)
        self.assertEqual(histogram["xType"], "linear")
        classification = self.page.locator("#problem-type").get_by_role("radio", name="Classification", exact=True)
        regression = self.page.locator("#problem-type").get_by_role("radio", name="Regression", exact=True)
        classification.check()
        bar = self.distribution("bar", classes=12)
        self.assertEqual(set(bar["names"]), {str(n) for n in range(12)})
        self.assertEqual(bar["y"], [40] * 12)
        self.assertEqual(bar["xType"], "category")
        self.select("target-column", "alternate_target")
        bar = self.distribution("bar", classes=3)
        self.assertEqual(bar["y"], [160] * 3)
        regression.check()
        self.assertEqual(len(self.distribution("histogram")["x"]), 480)
        # Rapid changes must settle on the most recent selection.
        for control in (classification, regression, classification):
            control.check()
        self.assertEqual(self.distribution("bar", classes=3)["y"], [160] * 3)
        self.clear()
        dataset(source, classification=True)
        self.upload(source)
        expect(self.page.locator(".input-status-panel.pass")).to_be_visible(timeout=60_000)
        self.page.locator("#dataset-preview > .label-wrap").click()
        self.assertEqual(self.distribution("bar", classes=2)["y"], [40, 40])

    def test_target_distribution_groups_all_entries_and_keeps_mobile_labels_readable(self):
        source = self.artifacts / "many_classes.csv"
        write_csv(source, [{"Name": f"sample_{n}", "Target_values": f"Class {n % 35:02d}: a long descriptive label",
                            "x": n * .1} for n in range(700)])
        self.upload(source)
        expect(self.page.locator("#target-column input")).to_be_enabled(timeout=60_000)
        self.page.locator("#problem-type").get_by_role("radio", name="Classification", exact=True).check()
        expect(self.page.locator(".input-status-panel.pass")).to_be_visible(timeout=60_000)
        self.page.locator("#dataset-preview > .label-wrap").click()
        bar = self.distribution("bar", classes=30)
        self.assertEqual(bar["orientation"], "h")
        self.assertEqual(sum(bar["x"]), 700)
        self.assertEqual(bar["x"][-1], 120)
        self.assertEqual(bar["names"][-1], "Other (6 classes)")
        note = self.page.locator("#target-distribution text").filter(has_text="Top 29")
        expect(note).to_contain_text("Top 29 of 35 classes.")
        expect(note).to_contain_text("Other: 6 classes · 120 entries.")
        expect(note).to_contain_text("All 700 non-missing entries are included.")
        self.page.set_viewport_size({"width": 390, "height": 844})
        chart = self.page.locator("#target-distribution")
        chart.scroll_into_view_if_needed()
        self.page.wait_for_function("""() => {
            const plot = document.querySelector('#target-distribution .js-plotly-plot');
            const svg = plot?.querySelector('svg.main-svg');
            return svg && svg.getBoundingClientRect().width <= plot.getBoundingClientRect().width + 1;
        }""")
        chart.screenshot(path=str(self.artifacts / "grouped-distribution-mobile.png"))
        bounds = chart.bounding_box()
        for label in [note, *chart.locator(".gtitle, .ytick text").all()]:
            box = label.bounding_box()
            self.assertGreaterEqual(box["x"], bounds["x"] - 1)
            self.assertLessEqual(box["x"] + box["width"], bounds["x"] + bounds["width"] + 1)
        last_bar = chart.locator(".barlayer .point path").last
        last_bar.scroll_into_view_if_needed()
        box = last_bar.bounding_box()
        self.page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        expect(chart.locator(".hovertext")).to_contain_text("Other (6 classes)")
        expect(chart.locator(".hovertext")).to_contain_text("Count: 120")
        # A separate touch-enabled browser context verifies that full labels
        # remain available on a phone, where hovering is unavailable.
        touch = self.browser.new_page(viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True)
        self.addCleanup(touch.close)
        touch.on("pageerror", lambda error: self.browser_errors.append(str(error)))
        touch.goto(self.page.url, wait_until="domcontentloaded", timeout=90_000)
        touch.locator('#dataset-upload input[type="file"]').set_input_files(str(source))
        expect(touch.locator("#target-column input")).to_be_enabled(timeout=60_000)
        touch.locator("#problem-type").get_by_role("radio", name="Classification", exact=True).check()
        expect(touch.locator(".input-status-panel.pass")).to_be_visible(timeout=60_000)
        touch.locator("#dataset-preview > .label-wrap").click()
        touch_bar = touch.locator("#target-distribution .barlayer .point path").last
        touch_bar.scroll_into_view_if_needed()
        box = touch_bar.bounding_box()
        touch.touchscreen.tap(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        expect(touch.locator("#target-distribution .hovertext")).to_contain_text("Other (6 classes)")
        expect(touch.locator("#target-distribution .hovertext")).to_contain_text("Count: 120")


    def test_duplicate_blank_and_ambiguous_headers_are_blocked(self):
        source = self.artifacts / "bad_headers.csv"
        records = dataset(source)
        original = source.read_text(encoding="utf-8")
        header, body = original.split("\n", 1)
        for replacement, message in [
            (header.replace("x2", "x1"), "Duplicate column headers"),
            (header.replace("x2", ""), "blank column header"),
            (header.replace("x2", " x1"), "Duplicate column headers"),
        ]:
            with self.subTest(header=replacement):
                self.page.reload(wait_until="domcontentloaded")
                expect(self.page.locator(".input-status-panel.info")).to_be_visible()
                source.write_text(replacement + "\n" + body, encoding="utf-8")
                self.upload(source)
                expect(self.page.locator(".input-status-panel.fail")).to_contain_text(message, timeout=60_000)
                expect(self.page.locator(".input-status-panel.pass")).to_have_count(0)
                expect(self.page.locator("#run-button")).to_be_disabled()
                expect(self.page.locator("#dataset-preview")).to_be_hidden()

    def test_invalid_ids_class_counts_and_partitions_require_a_corrected_csv(self):
        source = self.artifacts / "invalid_data.csv"
        cases = []
        for name, message in [("duplicate", "ambiguous Name/ID"), ("numeric_ids", "ambiguous Name/ID"),
                              ("missing", "missing value"), ("padded", "whitespace"),
                              ("all_test", "non-Test"), ("few_training", "non-Test"),
                              ("one_test", "two test rows"), ("constant", "constant"),
                              ("degenerate_split", "automatic even split"),
                              ("few_rows", "too few")]:
            records = dataset(source, rows=8 if name == "few_rows" else 80)
            if name == "duplicate":
                records[1]["Name"] = records[0]["Name"]
            elif name == "numeric_ids":
                records[0]["Name"], records[1]["Name"] = "1", "1.0"
            elif name == "missing":
                records[0]["Name"] = ""
            elif name == "padded":
                records[0]["Name"] = " sample_000 "
            elif name in {"all_test", "few_training", "one_test"}:
                for index, row in enumerate(records):
                    row["Set"] = "Training" if (name == "few_training" and index < 4) or (name == "one_test" and index < 79) else "Test"
            elif name == "constant":
                for row in records:
                    row["Target_values"] = 1.
            elif name == "degenerate_split":
                for index, row in enumerate(records):
                    row["Target_values"] = 1. if index == len(records) - 1 else 0.
            cases.append((name, records, message, False))
        for name, message in [("single_class", "at least two"), ("rare_class", "insufficient data"),
                              ("insufficient_cv", "training/CV partition"), ("missing_test_class", "test partition")]:
            records = dataset(source, classification=True, rows=12 if name == "insufficient_cv" else 80)
            for index, row in enumerate(records):
                if name == "single_class":
                    row["Target_values"] = 0
                elif name == "rare_class":
                    row["Target_values"] = 1 if index < 4 else 0
                elif name == "missing_test_class":
                    row["Set"] = "Test" if row["Target_values"] == 0 else "Training"
            cases.append((name, records, message, True))
        for name, records, message, classification in cases:
            with self.subTest(case=name):
                self.page.reload(wait_until="domcontentloaded")
                expect(self.page.locator(".input-status-panel.info")).to_be_visible()
                write_csv(source, records)
                self.upload(source)
                if classification:
                    expect(self.page.locator("#target-column input")).to_be_enabled(timeout=60_000)
                    self.page.locator("#problem-type").get_by_role("radio", name="Classification", exact=True).check()
                    expect(self.page.locator("#model-source input")).to_have_value("Pick a scikit-learn model")
                expect(self.page.locator(".input-status-panel.fail")).to_contain_text(message, timeout=60_000)
                expect(self.page.locator(".input-status-panel.pass")).to_have_count(0)
                expect(self.page.locator("#run-button")).to_be_disabled()
                expect(self.page.locator("#descriptor-scope-confirmation")).to_be_hidden()
                expect(self.page.locator("#datapoint-scope-confirmation")).to_be_hidden()
        # A corrected CSV must restore the normal input checks and confirmations.
        self.clear()
        dataset(source, classification=True)
        self.upload(source)
        expect(self.page.locator(".input-status-panel.pass")).to_be_visible(timeout=60_000)
        self.confirm_scope()
        expect(self.page.locator("#run-button")).to_be_enabled()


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
        summary = self.page.locator(".evaluation-summary")
        expected_model = "LogisticRegression" if classification else "Ridge" if parameters else "MVL (multivariate linear)"
        for value in (source.name, "Target_values", selected_version, expected_model):
            expect(summary).to_contain_text(value)
        started_at = summary.locator("time").get_attribute("datetime")
        self.assertTrue(started_at.endswith("Z"))
        expect(self.page.locator(".checkml-version-line")).to_contain_text(selected_version)
        expect(self.page.locator(".score-card")).to_have_count(2)
        if partition:
            expect(self.page.locator(".score-unavailable-card")).to_contain_text("test set was chosen by the user")
            for score in self.page.locator(".score-value").all():
                expect(score).to_have_text("N/A")
            expect(self.page.locator(".subscore-bar span")).to_have_count(0)
            for value in self.page.locator(".subscore-head strong").all():
                expect(value).to_have_text("Not available")
        else:
            for score in self.page.locator(".score-value").all():
                self.assertGreaterEqual(float(score.inner_text()), 0)
                self.assertLessEqual(float(score.inner_text()), 10)
            self.assertGreater(self.page.locator(".subscore-bar span").count(), 0)
        if classification:
            expect(self.page.locator(".boundary-score")).to_contain_text("Disabled for classification")
        displayed_diagnosis = dashboard_summary(self.page)
        self.page.get_by_role("tab", name="Interactive plots", exact=True).click()
        plot = self.page.locator(".interactive-plot .js-plotly-plot").first
        expect(plot).to_be_visible()
        self.assertTrue(plot.evaluate("e => e.data.some(trace => trace.x && trace.x.length > 0)"), "Prediction plot is empty")
        inspector = self.page.locator(".datapoint-inspector")
        expect(inspector.locator('[data-robert="identifier"]')).to_have_text("No datapoint selected")
        points = json.loads(inspector.get_attribute("data-inspector-payload"))["points"]
        self.assertTrue(points)
        selected = points[0]
        self.page.get_by_role("searchbox", name="Find a datapoint", exact=True).fill(selected[1])
        selector = self.page.get_by_label("Datapoint", exact=True)
        expect(selector.locator("option")).to_have_count(2)
        selector.focus()
        selector.press("Space")
        selector.press("ArrowDown")
        selector.press("Enter")
        expect(inspector.locator('[data-robert="identifier"]')).to_have_text(selected[1])
        if classification:
            expect(inspector.locator('[data-robert="summary"]')).to_contain_text(f"Observed class: {selected[6]}")
            expect(inspector.locator('[data-robert="metrics"]')).not_to_contain_text("Residual")
        else:
            expect(inspector.locator('[data-robert="metrics"]')).to_contain_text("Residual:")
        self.page.get_by_role("tab", name="Figures", exact=True).click()
        gallery = self.page.locator("#results-figures")
        heading = self.page.get_by_role("heading", name="Generated figures", exact=True)
        expect(heading).to_be_visible()
        expect(gallery.get_by_text("Generated figures", exact=True)).to_be_hidden()
        for width in (1440, 768, 390):
            self.page.set_viewport_size({"width": width, "height": 1100})
            expect(gallery.locator("img").first).to_be_visible()
            gallery.locator("img").first.scroll_into_view_if_needed()
            self.page.wait_for_function("""() => {
                const images = [...document.querySelectorAll('#results-figures img')].slice(0, 3);
                return images.length === 3 && images.every(image => image.complete && image.naturalWidth > 0);
            }""")
            self.page.evaluate("() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
            title_box, image_box = heading.bounding_box(), gallery.locator("img").first.bounding_box()
            self.assertLessEqual(title_box["y"] + title_box["height"], image_box["y"], "Gallery title covers a figure")
            if width == 1440:
                thumbnails = gallery.locator("img")
                self.assertGreaterEqual(thumbnails.count(), 3)
                first_row = [thumbnails.nth(index).bounding_box() for index in range(3)]
                for left, right in zip(first_row, first_row[1:]):
                    self.assertAlmostEqual(left["y"], right["y"], delta=2, msg="Desktop figures must share three columns")
                    self.assertLessEqual(left["x"] + left["width"], right["x"])
            self.assertTrue(self.page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
            self.page.locator("#generated-figures-panel").screenshot(path=str(self.artifacts / f"figures-{width}.png"))
        self.page.set_viewport_size({"width": 1440, "height": 1100})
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
        report_diagnosis = assert_report_agreement(self, displayed_diagnosis, pdf_response.body())
        (self.artifacts / "report-agreement.json").write_text(json.dumps({
            "dashboard": displayed_diagnosis, "pdf": report_diagnosis,
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        with zipfile.ZipFile(io.BytesIO(zip_response.body())) as bundle:
            self.assertIsNone(bundle.testzip())
            pdf_members = [name for name in bundle.namelist() if name.lower().endswith(".pdf")]
            self.assertTrue(pdf_members, "Evaluation ZIP contains no PDF report")
            for member in pdf_members:
                with pymupdf.open(stream=bundle.read(member), filetype="pdf") as report:
                    self.assertGreater(len(report), 0)
                    self.assertGreater(sum(len(page.get_text()) for page in report), 500)
            metadata = json.loads(bundle.read("CheckML_evaluation.json"))
            self.assertEqual(metadata["dataset_filename"], source.name)
            self.assertEqual(metadata["target_column"], "Target_values")
            self.assertEqual(metadata["model"], expected_model)
            self.assertEqual(metadata["checkml_version"], selected_version)
            self.assertEqual(metadata["problem_type"], "Classification" if classification else "Regression")
            self.assertEqual(metadata["entry_count"], len(records))
            self.assertEqual(metadata["descriptor_count"], 2)
            self.assertEqual(metadata["started_at_utc"], started_at)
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
        # Also check invalidation after a genuine scientific evaluation, in
        # addition to the separate deterministic result-lifecycle fixture.
        self.select("checkml-version", VERSIONS[-1])
        expect(self.page.locator(".score-card")).to_have_count(0)
        expect(self.page.locator(".results-notice")).to_have_count(0)
        expect(self.page.locator(".evaluation-summary")).to_have_count(0)
        expect(self.page.locator('a[href*="CheckML_results.zip"]')).to_have_count(0)

    def test_evaluation_02_classification_and_alternate_release(self):
        self.evaluate(classification=True, version=VERSIONS[-1])

    def test_evaluation_03_hyperparameters_and_user_defined_test_set(self):
        self.evaluate(partition=True, parameters=True)
