"""Exercise result rendering, disclosures and ownership through real UI events."""

import re
import io
import json
import zipfile
import time
from urllib.parse import urljoin

from playwright.sync_api import expect

from support import BrowserCase, VERSIONS, dataset
from contrast import assert_text_contrast
from report_reference import assert_report_agreement, dashboard_summary


class EvaluationResultsBrowserTests(BrowserCase):
    def result_help_sample(self, name="regression", *, classification=False):
        self.configure(f"result_help_{name}.csv", classification=classification)
        self.page.locator("#run-button").click()
        self.wait_for_results()
        expect(self.page.locator(".model-diagnostic")).to_have_count(1)
        expect(self.page.locator(".diagnostic-card")).to_be_visible()

    def test_result_disclosures_start_collapsed_support_keyboard_and_open_the_correct_documentation(self):
        self.result_help_sample()
        destination = "https://robert.readthedocs.io/en/latest/Report/score.html"
        self.context.route("https://robert.readthedocs.io/**", lambda route: route.fulfill(
            status=200, content_type="text/html", body="<title>Documentation destination</title>"))
        disclosures = (
            (".diagnostic-help", "Explanation and legend", "Effect of holding out 20%", "cv-test-split-diagnostic"),
            (".consideration-protocol", "Scores reflect your model, not an exact copy.", "CheckML retrains your model", "protocols-followed-by-checkml"),
            (".consideration-interpretation", "Scores are indicative.", "A low score does not make a model unusable", "overview-and-considerations"),
            (".warning-help", "List of warnings", "Warning boxes include details", "list-of-warnings"),
        )
        expect(self.page.locator(".result-help")).to_have_count(4)
        for selector, title, explanation, anchor in disclosures:
            panel = self.page.locator(selector)
            summary = panel.locator(":scope > summary")
            body = panel.locator(":scope > .result-help-content")
            self.assertFalse(panel.evaluate("e => e.open"))
            expect(body).to_be_hidden()
            expect(summary).to_contain_text(title)
            decoration = summary.locator("span").evaluate("""span => ({
                icon: getComputedStyle(span, '::before').backgroundImage,
                instruction: getComputedStyle(span, '::after').content
            })""")
            self.assertIn("svg", decoration["icon"])
            self.assertIn("Click to view", decoration["instruction"])
            summary.press("Enter")
            expect(panel).to_have_attribute("open", "")
            expect(body).to_be_visible()
            expect(body).to_contain_text(explanation)
            self.assertIn("Click to collapse", summary.locator("span").evaluate("span => getComputedStyle(span, '::after').content"))
            link = body.get_by_role("link").last
            expect(link).to_have_attribute("href", destination + "#" + anchor)
            expect(link).to_have_attribute("target", "_blank")
            self.assertTrue({"noopener", "noreferrer"} <= set(link.get_attribute("rel").split()))
            with self.page.expect_popup() as opened:
                link.press("Enter")
            popup = opened.value
            popup.wait_for_load_state("domcontentloaded")
            self.assertEqual(popup.url, destination + "#" + anchor)
            popup.close()
            summary.press("Space")
            self.assertFalse(panel.evaluate("e => e.open"))
            expect(body).to_be_hidden()
        # The legend and its documentation link each occupy their own line.
        self.page.locator(".diagnostic-help > summary").press("Enter")
        legend = self.page.locator(".diag-legend > p")
        expect(legend.locator("strong")).to_have_text(["Pass:", "Unclear:", "Warning:"])
        for row, meaning in zip(legend.all(), ("this sub-score is reliable", "potentially unreliable sub-score", "do not use it")):
            expect(row).to_contain_text(meaning)
        boxes = [row.bounding_box() for row in legend.all()]
        self.assertTrue(all(b["y"] >= a["y"] + a["height"] for a, b in zip(boxes, boxes[1:])))
        link_box = self.page.locator(".diag-details-link").bounding_box()
        self.assertGreaterEqual(link_box["y"], boxes[-1]["y"] + boxes[-1]["height"])
        for selector, anchor in ((".interpolation-score", "interpolation-0-to-10"),
                                 (".boundary-score", "boundary-robustness-0-to-10-for-regression-only")):
            expect(self.page.locator(selector + " .subscore-help a")).to_have_attribute("href", destination + "#" + anchor)

    def test_collapsed_result_help_keeps_bottom_alignment_and_reflows_for_short_diagnostics(self):
        for name, classification in (("regression", False), ("classification", True), ("missing", False)):
            with self.subTest(diagnostic=name):
                self.result_help_sample(name, classification=classification)
                for width in (1440, 1024, 721, 720, 390, 320):
                    with self.subTest(width=width):
                        self.page.set_viewport_size({"width": width, "height": 1100})
                        self.page.evaluate("() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
                        left = self.page.locator(".diagnostic-card").bounding_box()
                        right = self.page.locator(".considerations-card").bounding_box()
                        explanation = self.page.locator(".diagnostic-help > summary").bounding_box()
                        protocol = self.page.locator(".consideration-protocol > summary").bounding_box()
                        interpretation = self.page.locator(".consideration-interpretation > summary").bounding_box()
                        if width > 720:
                            self.assertAlmostEqual(left["y"], right["y"], delta=2)
                            self.assertAlmostEqual(explanation["y"] + explanation["height"],
                                                   interpretation["y"] + interpretation["height"], delta=2)
                            title = self.page.locator(".considerations-card > .note-title").bounding_box()
                            first_gap = protocol["y"] - title["y"] - title["height"]
                            second_gap = interpretation["y"] - protocol["y"] - protocol["height"]
                            self.assertGreaterEqual(first_gap, 8)
                            self.assertAlmostEqual(first_gap, second_gap, delta=2)
                        else:
                            self.assertGreaterEqual(right["y"], left["y"] + left["height"] + 8)
                            self.assertAlmostEqual(left["x"], right["x"], delta=2)
                            self.assertAlmostEqual(left["width"], right["width"], delta=2)
                        warning_help = self.page.locator(".warning-help > summary").bounding_box()
                        notes = self.page.locator(".checkml-notes-row").bounding_box()
                        heading = self.page.locator(".warnings-title").bounding_box()
                        warning_columns = self.page.locator(".score-warning-summary").bounding_box()
                        self.assertGreaterEqual(heading["y"], notes["y"] + notes["height"])
                        self.assertGreaterEqual(warning_help["y"], warning_columns["y"] + warning_columns["height"])
                        for box in (explanation, protocol, interpretation, warning_help):
                            self.assertGreaterEqual(box["x"], 0)
                            self.assertLessEqual(box["x"] + box["width"], width + 1)
                            self.assertGreaterEqual(box["height"], 64)
                        self.assertTrue(self.page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
                self.page.set_viewport_size({"width": 1440, "height": 1100})
                self.page.locator(".checkml-notes-row").screenshot(path=str(self.artifacts / f"{name}-closed.png"))
                self.page.get_by_role("tab", name="Evaluation", exact=True).click()
                self.clear()

    def test_expanded_result_help_content_stays_readable_and_does_not_overlap(self):
        self.result_help_sample()
        panels = (".diagnostic-help", ".consideration-protocol", ".consideration-interpretation", ".warning-help")
        for width in (1440, 720, 390, 320):
            self.page.set_viewport_size({"width": width, "height": 1100})
            for selector in panels:
                panel = self.page.locator(selector)
                if not panel.evaluate("e => e.open"):
                    panel.locator(":scope > summary").press("Enter")
            for selector in panels:
                panel = self.page.locator(selector)
                expect(panel.locator(".result-help-content")).to_be_visible()
                self.assertTrue(panel.evaluate("e => e.scrollWidth <= e.clientWidth + 1"))
                header = panel.locator(":scope > summary").bounding_box()
                body = panel.locator(":scope > .result-help-content").bounding_box()
                self.assertGreaterEqual(body["y"], header["y"] + header["height"] - 1)
            first = self.page.locator(".consideration-protocol").bounding_box()
            second = self.page.locator(".consideration-interpretation").bounding_box()
            self.assertGreaterEqual(second["y"], first["y"] + first["height"])
            self.assertTrue(self.page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
            self.page.locator(".model-diagnostic").screenshot(path=str(self.artifacts / f"expanded-{width}.png"))

    def test_dashboard_scores_and_all_warning_groups_match_the_downloaded_pdf(self):
        for name, options in (
            ("regression", {}), ("unavailable", {"partition": True}),
            ("classification", {"classification": True}),
            ("classification_unavailable", {"classification": True, "partition": True}),
        ):
            with self.subTest(case=name):
                self.configure(f"report_agreement_{name}.csv", **options)
                self.page.locator("#run-button").click()
                self.wait_for_results()
                displayed = dashboard_summary(self.page)
                self.page.get_by_role("tab", name="Downloads", exact=True).click()
                link = self.page.locator('#downloads-tab a[href*="Simulated_report.pdf"]').first
                response = self.page.request.get(link.get_attribute("href"))
                self.assertEqual(response.status, 200)
                reference = assert_report_agreement(self, displayed, response.body())
                (self.artifacts / f"{name}.pdf").write_bytes(response.body())
                (self.artifacts / f"{name}-agreement.json").write_text(json.dumps({
                    "dashboard": displayed, "pdf": reference,
                }, ensure_ascii=False, indent=2), encoding="utf-8")
                self.page.get_by_role("tab", name="Evaluation", exact=True).click()
                self.clear()

    def test_preview_images_are_requested_only_when_inspected_or_scrolled_into_view(self):
        requested = []
        self.page.on("request", lambda request: requested.append(request.url) if "/checkml-preview/" in request.url else None)
        self.configure("inspector_regression_lazy_previews.csv", smiles=True)
        self.page.locator("#run-button").click()
        self.wait_for_results()
        self.assertEqual(requested, [])
        self.page.get_by_role("tab", name="Interactive plots", exact=True).click()
        expect(self.page.get_by_label("Datapoint", exact=True)).to_be_enabled()
        self.assertEqual(requested, [])
        self.choose_point_by_keyboard("sample_000")
        image = self.page.locator('[data-robert="structure"]')
        expect(image).to_be_visible()
        self.assertEqual(len(set(requested)), 1)
        first_url = image.get_attribute("src")
        self.choose_point_by_keyboard("sample_001")
        expect(image).to_be_visible()
        self.assertNotEqual(image.get_attribute("src"), first_url)
        self.assertEqual(len(set(requested)), 2)
        self.choose_point_by_keyboard("sample_003")
        expect(self.page.locator('[data-robert="placeholder"]')).to_have_text("No molecular structure is available for this point.")
        expect(image).to_be_hidden()
        self.choose_point_by_keyboard("sample_000")
        expect(image).to_be_visible()
        expect(image).to_have_attribute("src", first_url)
        self.page.get_by_role("tab", name="PDF report", exact=True).click()
        pages = self.page.locator(".pdf-preview-page")
        expect(pages).to_have_count(40)
        expect(pages.first.locator("img")).to_be_visible()
        urls = pages.evaluate_all("pages => pages.map(page => page.dataset.previewSrc)")
        pdf_requested = lambda: {url for url in requested if any(url.endswith(path) for path in urls)}
        self.assertGreaterEqual(len(pdf_requested()), 1)
        self.assertLess(len(pdf_requested()), 5)
        self.assertIsNone(pages.nth(39).locator("img").get_attribute("src"))
        pages.nth(4).scroll_into_view_if_needed()
        expect(pages.nth(4).locator("img")).to_be_visible()
        self.assertIn(urljoin(self.page.url, urls[4]), pdf_requested())
        self.assertLess(len(pdf_requested()), 10)
        self.page.get_by_role("tab", name="Diagnosis", exact=True).click()
        self.page.get_by_role("tab", name="PDF report", exact=True).click()
        expect(pages.first).to_have_attribute("data-preview-src", urls[0])
        expect(self.page.get_by_text("Only the first 40 pages are shown.", exact=False)).to_be_visible()
        failed_url = urljoin(self.page.url, urls[8])
        self.page.route(failed_url, lambda route: route.fulfill(status=404, body="Unavailable"))
        pages.nth(8).scroll_into_view_if_needed()
        expect(pages.nth(8)).to_contain_text("This page preview is unavailable or expired.")
        expect(self.page.get_by_role("link", name="Download PDF", exact=True)).to_have_count(1)

    def test_delayed_pdf_response_cannot_restore_a_report_after_inputs_change(self):
        self.configure("preview_race.csv")
        self.page.locator("#run-button").click()
        self.wait_for_results()
        config = self.page.request.get(urljoin(self.page.url, "/config")).json()
        component = next(c["id"] for c in config["components"] if c["props"].get("elem_id") == "pdf-preview-request")
        callback = next(d["id"] for d in config["dependencies"] if [component, "change"] in d["targets"])
        held = []
        def delay(route):
            if route.request.method != "POST" or route.request.post_data_json.get("fn_index") != callback:
                route.continue_()
                return
            held.append((route, route.fetch()))
        self.page.route("**/gradio_api/run/predict", delay)
        try:
            self.page.get_by_role("tab", name="PDF report", exact=True).click()
            deadline = time.monotonic() + 15
            while not held and time.monotonic() < deadline:
                self.page.wait_for_timeout(20)
            self.assertEqual(len(held), 1)
            self.select("checkml-version", VERSIONS[-1])
            expect(self.page.locator(".results-notice")).to_have_count(0)
            route, response = held.pop()
            route.fulfill(response=response)
            self.page.wait_for_timeout(400)
            expect(self.page.locator(".pdf-preview-page")).to_have_count(0)
            expect(self.page.locator("#pdf-report-preview")).to_contain_text("The PDF preview will appear here")
        finally:
            for route, response in held:
                route.fulfill(response=response)
            self.page.unroute("**/gradio_api/run/predict", delay)

    def test_result_text_contrast_across_score_warning_diagnostic_and_progress_states(self):
        self.configure("contrast_scores.csv")
        self.page.locator("#run-button").click()
        self.wait_for_results()
        expect(self.page.locator(".score-card")).to_have_count(6)
        expect(self.page.locator(".warning-card.severe")).to_have_count(3)
        expect(self.page.locator(".warning-card.moderate")).to_have_count(3)
        for summary in self.page.locator(".diagnostic-help > summary").all():
            summary.click()
        for scheme in ("light", "dark"):
            self.page.emulate_media(color_scheme=scheme)
            assert_text_contrast(self, self.page.locator(
                ".score-title, .score-value, .score-rating, .score-denominator, "
                ".subscore-head strong, .subscore-help a, .warning-label, .warning-text, "
                ".diag-row, .diag-legend strong, .result-help-content a, "
                ".workflow-step > span:last-child, .workflow-live-note"
            ), f"results-{scheme}")
        self.page.emulate_media(color_scheme="light")
        self.page.locator(".checkml-dashboard").nth(1).screenshot(path=str(self.artifacts / "result-colors.png"))

    def configure(self, filename="database.csv", *, partition=False, classification=False, smiles=False, rows=80):
        source = self.artifacts / filename
        dataset(source, partition=partition, classification=classification, smiles=smiles, rows=rows)
        self.upload(source)
        expect(self.page.locator("#target-column input")).to_be_enabled(timeout=60_000)
        self.page.locator("#problem-type").get_by_role("radio", name="Classification" if classification else "Regression", exact=True).check()
        expect(self.page.locator(".input-status-panel.pass")).to_be_visible(timeout=60_000)
        if classification:
            expect(self.page.locator("#model-source input")).to_have_value("Pick a scikit-learn model")
        self.confirm_scope()
        if classification:
            self.select("sklearn-estimator", "LogisticRegression")
        expect(self.page.locator("#run-button")).to_be_enabled()

    def open_inspector(self, filename, **kwargs):
        self.configure(filename, smiles=True, **kwargs)
        self.page.locator("#run-button").click()
        self.wait_for_results()
        self.page.get_by_role("tab", name="Interactive plots", exact=True).click()
        expect(self.page.get_by_label("Datapoint", exact=True)).to_be_enabled()
        expect(self.page.get_by_label("Datapoint", exact=True).locator("option")).not_to_have_count(1)
        return self.page.locator(".interactive-plot .js-plotly-plot").first

    def advance_native_select(self, control, steps=1):
        expect(control).to_be_focused()
        # Native picker behavior differs across engines. Firefox commits from
        # the closed select; Chromium/WebKit use the Space-opened popup.
        if self.browser_name != "firefox":
            self.page.keyboard.press("Space")
        for _ in range(steps):
            self.page.keyboard.press("ArrowDown")
        self.page.keyboard.press("Enter")

    def choose_point_by_keyboard(self, name):
        search = self.page.get_by_role("searchbox", name="Find a datapoint", exact=True)
        self.page.get_by_label("Datapoint", exact=True).evaluate("""node => {
            window.__testInspectorKeys = [];
            if (node.dataset.testKeyRecorder) return;
            node.dataset.testKeyRecorder = 'true';
            for (const type of ['focus', 'blur', 'keydown', 'input', 'change'])
                node.addEventListener(type, event => window.__testInspectorKeys.push({
                    type, key: event.key, value: node.value, active: document.activeElement?.id
                }), true);
        }""")
        search.fill(name)
        point = self.page.get_by_label("Datapoint", exact=True)
        expect(point.locator("option")).to_have_count(2)
        expect(point.locator("option").filter(has_text=name)).to_have_count(1)
        expected_value = point.locator("option").filter(has_text=name).get_attribute("value")
        search.press("Tab")
        if self.page.get_by_label("Confusion-matrix cell", exact=True).is_visible():
            self.page.keyboard.press("Tab")
        self.advance_native_select(point)
        try:
            expect(point).to_have_value(expected_value)
            expect(self.page.locator('[data-robert="identifier"]')).to_have_text(name)
        finally:
            (self.artifacts / f"keyboard-{name}.json").write_text(json.dumps(self.page.evaluate("""() => ({
                events: window.__testInspectorKeys,
                value: document.getElementById('inspector-point')?.value,
                identifier: document.querySelector('[data-robert="identifier"]')?.textContent
            })"""), indent=2), encoding="utf-8")

    def test_regression_inspector_supports_keyboard_hover_click_and_missing_structures(self):
        plot = self.open_inspector("inspector_regression.csv")
        expect(self.page.locator('[data-robert="identifier"]')).to_have_text("No datapoint selected")
        self.choose_point_by_keyboard("sample_012")
        expect(self.page.locator('[data-robert="metrics"]')).to_contain_text("Residual: 0.125")
        image = self.page.locator('[data-robert="structure"]')
        expect(image).to_have_attribute("alt", "2D structure of sample_012")
        self.assertEqual(self.page.request.get(urljoin(self.page.url, image.get_attribute("src"))).status, 200)
        marker = plot.locator(".scatterlayer .point").first
        marker.hover(force=True)
        expect(self.page.locator('[data-inspector-mode]')).to_have_text("Hover preview")
        # Near-overlapping markers may cause Plotly to choose another nearby
        # row. The inspector must agree with the tooltip actually shown.
        hovered_id = self.page.locator('[data-robert="identifier"]').inner_text()
        expect(plot.locator(".hoverlayer")).to_contain_text(hovered_id)
        payload = json.loads(self.page.locator(".datapoint-inspector").get_attribute("data-inspector-payload"))
        hovered_row = next(point[0] for point in payload["points"] if point[1] == hovered_id)
        self.page.get_by_role("heading", name="Datapoint inspector", exact=True).hover()
        expect(self.page.locator('[data-robert="identifier"]')).to_have_text("sample_012")
        marker.click(force=True)
        self.page.get_by_role("heading", name="Datapoint inspector", exact=True).hover()
        expect(self.page.locator('[data-robert="identifier"]')).to_have_text(hovered_id)
        expect(self.page.get_by_label("Datapoint", exact=True)).to_have_value(str(hovered_row))
        expect(self.page.locator('[data-inspector-mode]')).to_have_text("Selected datapoint")
        self.choose_point_by_keyboard("sample_002")
        expect(image).to_be_hidden()
        expect(image).not_to_have_attribute("src")
        expect(self.page.locator('[data-robert="placeholder"]')).to_contain_text("No molecular structure")

    def test_classification_cell_clicks_and_keyboard_filters_select_matching_datapoints(self):
        plot = self.open_inspector("inspector_classification.csv", classification=True)
        expect(self.page.locator('[data-robert="identifier"]')).to_have_text("No datapoint selected")
        self.assertEqual(plot.evaluate("e => e.data[0].x"), ["0", "1"])
        self.choose_point_by_keyboard("sample_000")
        expect(self.page.locator('[data-robert="summary"]')).to_contain_text("Observed class: 0 · Predicted class: 1")
        expect(self.page.locator('[data-robert="metrics"]')).to_have_text("Misclassified")
        self.choose_point_by_keyboard("sample_001")
        expect(self.page.locator('[data-robert="metrics"]')).to_have_text("Correct prediction")
        cell = self.page.get_by_label("Confusion-matrix cell", exact=True)
        point = self.page.get_by_label("Datapoint", exact=True)
        point.press("Shift+Tab")
        expect(cell).to_be_focused()
        cell.press("Home")
        cell.press("ArrowDown")
        expect(cell).to_have_value('["0","1"]')
        # Clear the name search so both cases in this cell are available.
        self.page.get_by_role("searchbox", name="Find a datapoint", exact=True).fill("")
        expect(point.locator("option")).to_have_count(3)
        self.page.get_by_role("searchbox", name="Find a datapoint", exact=True).press("Tab")
        self.page.keyboard.press("Tab")
        self.advance_native_select(point, steps=2)
        expect(self.page.locator('[data-robert="identifier"]')).to_have_text("sample_002")

        def position(observed, predicted):
            return plot.evaluate("""(e, pair) => ({
                x: e._fullLayout.xaxis._offset + e._fullLayout.xaxis.d2p(pair[1]),
                y: e._fullLayout.yaxis._offset + e._fullLayout.yaxis.d2p(pair[0])
            })""", [observed, predicted])

        plot.evaluate("""e => {
            e.__testMatrixDoubleClicks = 0;
            e.on('plotly_doubleclick', () => { e.__testMatrixDoubleClicks += 1; });
        }""")
        plot.hover(position=position("1", "1"))
        expect(self.page.locator('[data-robert="identifier"]')).to_have_text("sample_002")
        plot.click(position=position("1", "0"))
        expect(cell).to_have_value('["1","0"]')
        expect(point).to_be_disabled()
        expect(self.page.locator('[data-robert="identifier"]')).to_have_text("No datapoint selected")
        expect(self.page.locator('[data-robert="summary"]')).to_contain_text("contains no datapoints")
        # These are two separate cell-selection gestures. Faster CI can send
        # them inside Plotly's double-click window, producing an axis reset.
        # Use the chart's actual interval, preserving its normal UI behavior.
        interval = plot.evaluate("e => e._context.doubleClickDelay")
        self.assertIsInstance(interval, (int, float))
        self.page.wait_for_timeout(interval + 1)
        plot.click(position=position("0", "1"))
        expect(cell).to_have_value('["0","1"]')
        expect(point.locator("option")).to_have_count(3)
        expect(self.page.locator('[data-robert="identifier"]')).to_have_text("No datapoint selected")
        point.focus()
        self.advance_native_select(point)
        expect(self.page.locator('[data-robert="identifier"]')).to_have_text("sample_000")
        self.assertEqual(plot.evaluate("e => e.__testMatrixDoubleClicks"), 0)
        self.page.locator(".plot-inspector").screenshot(path=str(self.artifacts / "classification-inspector.png"))

    def test_inspector_search_reaches_all_rows_and_rejects_old_table_events(self):
        plot = self.open_inspector("inspector_many.csv", rows=501)
        expect(self.page.locator("#inspector-count")).to_contain_text("Showing 200 of 501")
        self.choose_point_by_keyboard("sample_500")
        old_point = plot.evaluate("e => e.data.flatMap(t => t.customdata || []).find(p => p[1] === 'sample_500')")
        self.select("prediction-source", "PREDICT/b_model")
        expect(self.page.locator('[data-robert="identifier"]')).to_have_text("No datapoint selected")
        plot.evaluate("(e, point) => e.emit('plotly_click', {points: [{customdata: point}]})", old_point)
        expect(self.page.locator('[data-robert="identifier"]')).to_have_text("No datapoint selected")
        self.choose_point_by_keyboard("alternate_sample_500")
        filename = re.compile(r"inspector_many\s*\.csv")
        expect(self.page.locator("#dataset-upload")).to_contain_text(filename)
        for width in (768, 390, 320):
            self.page.set_viewport_size({"width": width, "height": 1100})
            self.page.evaluate("() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
            self.assertTrue(self.page.locator(".datapoint-inspector").evaluate("e => e.scrollWidth <= e.clientWidth"))
            expect(self.page.locator("#dataset-upload")).to_contain_text(filename)
        self.page.get_by_role("tab", name="Evaluation", exact=True).click()
        expect(self.page.get_by_role("tab", name="Evaluation", exact=True)).to_have_attribute("aria-selected", "true")
        expect(self.page.locator("#dataset-upload")).to_contain_text(filename)
        self.clear()
        self.page.get_by_role("tab", name="Results", exact=True).click()
        self.page.get_by_role("tab", name="Interactive plots", exact=True).click()
        expect(self.page.get_by_label("Datapoint", exact=True)).to_be_disabled()
        plot.evaluate("(e, point) => e.emit('plotly_click', {points: [{customdata: point}]})", old_point)
        expect(self.page.locator('[data-robert="identifier"]')).to_have_text("No datapoint selected")

    def evaluate(self):
        self.page.get_by_role("tab", name="Evaluation", exact=True).click()
        self.page.locator("#run-button").click()
        self.wait_for_results()
        expect(self.page.locator(".score-card")).to_contain_text("Simulated score")
        self.page.get_by_role("tab", name="Downloads", exact=True).click()
        expect(self.page.locator('a[href*="Simulated_results.zip"]')).to_have_count(1)
        expect(self.page.locator('a[href*="Simulated_report.pdf"]')).not_to_have_count(0)
        self.page.get_by_role("tab", name="PDF report", exact=True).click()
        expect(self.page.get_by_role("img", name="Simulated_report.pdf, page 1", exact=True)).to_be_visible()
        self.page.get_by_role("tab", name="Figures", exact=True).click()
        expect(self.page.locator("#results-figures img").first).to_be_visible()
        self.page.get_by_role("tab", name="Interactive plots", exact=True).click()
        expect(self.page.get_by_role("listbox", name="Prediction table / model")).to_have_value("Simulated model")
        plot = self.page.locator(".interactive-plot .js-plotly-plot").first
        expect(plot).to_be_visible()
        self.assertTrue(plot.evaluate("e => e.data.some(t => t.x && t.x.length)"))
        self.page.get_by_role("tab", name="Evaluation", exact=True).click()
        if self.page.get_by_label("CheckML output", exact=True).count() == 0:
            self.page.locator("#evaluation-progress .label-wrap").filter(has_text="Live log").click()
        expect(self.page.get_by_label("CheckML output", exact=True)).to_have_value(re.compile("Simulated evaluation completed"))
        self.page.get_by_role("tab", name="Results", exact=True).click()
        self.page.get_by_role("tab", name="Diagnosis", exact=True).click()

    def assert_cleared(self):
        self.page.get_by_role("tab", name="Results", exact=True).click()
        self.page.get_by_role("tab", name="Diagnosis", exact=True).click()
        expect(self.page.locator(".score-card")).to_have_count(0)
        expect(self.page.locator(".results-notice")).to_have_count(0)
        expect(self.page.locator(".evaluation-summary")).to_have_count(0)
        self.page.get_by_role("tab", name="Downloads", exact=True).click()
        expect(self.page.locator('a[href*="Simulated_report.pdf"]')).to_have_count(0)
        expect(self.page.locator('a[href*="Simulated_results.zip"]')).to_have_count(0)
        self.page.get_by_role("tab", name="PDF report", exact=True).click()
        expect(self.page.get_by_text("The PDF preview will appear here when the evaluation finishes.", exact=True)).to_be_visible()
        self.page.get_by_role("tab", name="Figures", exact=True).click()
        expect(self.page.locator("#results-figures img")).to_have_count(0)
        self.page.get_by_role("tab", name="Interactive plots", exact=True).click()
        expect(self.page.get_by_role("listbox", name="Prediction table / model")).to_have_value("")
        expect(self.page.get_by_text("Simulated datapoint", exact=True)).to_have_count(0)
        expect(self.page.locator(".scatterlayer .trace")).to_have_count(0)
        self.page.get_by_role("tab", name="Evaluation", exact=True).click()
        if self.page.get_by_label("CheckML output", exact=True).count() == 0:
            self.page.locator("#evaluation-progress .label-wrap").filter(has_text="Live log").click()
        expect(self.page.get_by_label("CheckML output", exact=True)).to_have_value("")

    def test_version_column_and_model_changes_clear_completed_results(self):
        self.configure()
        self.evaluate()
        self.select("checkml-version", VERSIONS[-1])
        self.assert_cleared()
        self.evaluate()
        expect(self.page.locator(".evaluation-summary")).to_contain_text(VERSIONS[-1])
        self.page.get_by_role("tab", name="Evaluation", exact=True).click()
        self.select("target-column", "x1")
        self.assert_cleared()
        self.confirm_scope()
        expect(self.page.locator("#run-button")).to_be_enabled()
        self.evaluate()
        expect(self.page.locator(".evaluation-summary")).to_contain_text("x1")
        self.page.get_by_role("tab", name="Evaluation", exact=True).click()
        self.select("model-source", "From a hyperparameters CSV (param,value)")
        expect(self.page.locator("#model-params-file")).to_be_visible()
        self.assert_cleared()
        expect(self.page.locator("#model-params-file")).to_be_visible()
        params = self.artifacts / "parameters.csv"
        params.write_text("param,value\nmodel,Ridge\nalpha,1\n")
        self.page.locator('#model-params-file input[type="file"]').set_input_files(str(params))
        expect(self.page.locator("#run-button")).to_be_enabled()
        self.evaluate()
        expect(self.page.locator(".evaluation-summary")).to_contain_text("Ridge")
        self.page.get_by_role("tab", name="Evaluation", exact=True).click()
        self.page.locator("#model-params-file").get_by_role("button", name="Clear", exact=True).click()
        self.assert_cleared()
        expect(self.page.locator("#run-button")).to_be_disabled()

    def test_summary_matches_the_download_and_fits_narrow_screens(self):
        self.configure("molecules.csv")
        self.evaluate()
        summary = self.page.locator(".evaluation-summary")
        expect(summary).to_contain_text("molecules.csv")
        expect(summary).to_contain_text("Target_values")
        expect(summary).to_contain_text("MVL (multivariate linear)")
        expect(summary).to_contain_text(VERSIONS[0])
        expect(summary).to_contain_text("80 entries · 2 descriptors")
        started_at = summary.locator("time").get_attribute("datetime")
        self.page.get_by_role("tab", name="Downloads", exact=True).click()
        archive = self.page.locator('a[href*="Simulated_results.zip"]')
        response = self.page.request.get(archive.get_attribute("href"))
        self.assertEqual(response.status, 200)
        with zipfile.ZipFile(io.BytesIO(response.body())) as bundle:
            metadata = json.loads(bundle.read("CheckML_evaluation.json"))
        self.assertEqual(metadata["dataset_filename"], "molecules.csv")
        self.assertEqual(metadata["target_column"], "Target_values")
        self.assertEqual(metadata["model"], "MVL (multivariate linear)")
        self.assertEqual(metadata["checkml_version"], VERSIONS[0])
        self.assertEqual(metadata["started_at_utc"], started_at)
        summary.screenshot(path=str(self.artifacts / "evaluation-summary.png"))
        for width in (768, 390, 320):
            self.page.set_viewport_size({"width": width, "height": 1100})
            expect(summary).to_be_visible()
            self.assertTrue(summary.evaluate("e => e.scrollWidth <= e.clientWidth"))
            bounds = summary.bounding_box()
            self.assertGreaterEqual(bounds["x"], 0)
            self.assertLessEqual(bounds["x"] + bounds["width"], width + 1)

    def test_unavailable_scores_have_empty_tracks_and_available_scores_keep_their_fills(self):
        self.configure("unavailable_scores.csv", partition=True)
        self.page.locator("#run-button").click()
        self.wait_for_results()
        expect(self.page.locator(".score-unavailable-card")).to_contain_text("test set was chosen by the user")
        expect(self.page.locator(".score-value")).to_have_text(["N/A", "N/A"])
        expect(self.page.locator(".subscore-value-unavailable")).to_have_text(["Not available"] * 9)
        assert_text_contrast(self, self.page.locator(
            ".score-title, .score-value, .score-rating, .score-denominator, .subscore-value-unavailable"
        ), "unavailable-score-text")
        expect(self.page.locator(".subscore-bar")).to_have_count(8)
        expect(self.page.locator(".subscore-bar span")).to_have_count(0)
        self.page.locator(".score-cards-row").screenshot(path=str(self.artifacts / "unavailable-scores.png"))
        for width in (768, 390, 320):
            self.page.set_viewport_size({"width": width, "height": 1100})
            self.assertTrue(self.page.locator(".subscore-card").evaluate_all(
                "es => es.every(e => e.scrollWidth <= e.clientWidth)"))
            self.assertTrue(self.page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
        self.page.set_viewport_size({"width": 1440, "height": 1100})
        self.page.get_by_role("tab", name="Evaluation", exact=True).click()
        self.clear()
        self.configure("available_scores.csv")
        self.page.locator("#run-button").click()
        self.wait_for_results()
        expect(self.page.locator(".score-unavailable-card")).to_have_count(0)
        expect(self.page.locator(".subscore-value-unavailable")).to_have_count(0)
        expect(self.page.locator(".score-value")).to_have_text(["8.0", "10.0"])
        expect(self.page.locator(".subscore-bar span")).to_have_count(8)
        self.assertEqual(self.page.locator(".boundary-score .subscore-bar span").evaluate_all(
            "es => es.map(e => e.style.width)"), ["100%"] * 3)
        self.page.locator(".score-cards-row").screenshot(path=str(self.artifacts / "available-scores.png"))

    def test_dataset_replacement_and_rejection_clear_previous_downloads(self):
        self.configure()
        self.evaluate()
        self.page.get_by_role("tab", name="Evaluation", exact=True).click()
        self.clear()
        self.assert_cleared()
        self.configure("replacement.csv")
        self.evaluate()
        self.page.get_by_role("tab", name="Evaluation", exact=True).click()
        invalid = self.artifacts / "invalid.csv"
        invalid.write_text("Name,y,x,x\na,1,2,3\n")
        # A loaded single-file widget offers Clear before another upload.
        self.clear()
        self.upload(invalid)
        expect(self.page.locator(".input-status-panel.fail")).to_contain_text("Duplicate", timeout=60_000)
        self.assert_cleared()

    def test_input_changes_during_preparation_cannot_publish_delayed_results(self):
        self.configure("slow_evaluation.csv")
        self.page.locator("#run-button").click()
        expect(self.page.locator("#run-status")).to_contain_text("Preparing simulated", timeout=30_000)
        self.select("checkml-version", VERSIONS[-1])
        expect(self.page.locator("#run-status")).to_contain_text("Inputs changed")
        self.assert_cleared()
        # Wait beyond the controlled backend's delayed success, including one
        # live-log polling interval. The old run must not reclaim the page.
        self.page.wait_for_timeout(4_000)
        self.assert_cleared()
        expect(self.page.get_by_role("tab", name="Evaluation", exact=True)).to_have_attribute("aria-selected", "true")
