"""Cross-engine journeys and measurable text enlargement/reflow, without scientific mocks in production."""

import json

from playwright.sync_api import expect

from support import BrowserCase, dataset


# Reuse the production UI journeys. The dedicated launcher simulates results;
# the ordinary Chromium suite retains all three real scientific evaluations.
COMPATIBILITY_TESTS = [
    "test_browser_compatibility.BrowserCompatibilityTests",
    *[f"test_web_interface.InterfaceTests.{name}" for name in (
        "test_key_elements_navigation_and_responsive_layout",
        "test_favicon_declared_in_page_head_loads_checkml_icon",
        "test_csv_loading_metadata_confirmations_clear_and_reupload",
        "test_locked_steps_explain_upload_and_each_missing_confirmation",
        "test_confirmation_toggles_preserve_dataset_layout_while_validating",
    )],
    *[f"test_evaluation_results_browser.EvaluationResultsBrowserTests.{name}" for name in (
        "test_result_disclosures_start_collapsed_support_keyboard_and_open_the_correct_documentation",
        "test_regression_inspector_supports_keyboard_hover_click_and_missing_structures",
        "test_classification_cell_clicks_and_keyboard_filters_select_matching_datapoints",
        "test_unavailable_scores_have_empty_tracks_and_available_scores_keep_their_fills",
    )],
]


class BrowserCompatibilityTests(BrowserCase):
    def prepare_dataset(self, filename):
        source = self.artifacts / filename
        dataset(source)
        self.upload(source)
        expect(self.page.locator(".input-status-panel.pass")).to_be_visible(timeout=60_000)
        self.confirm_scope()
        expect(self.page.locator("#run-button")).to_be_enabled()

    def resize_text(self, factor):
        """Enlarge actual computed text sizes, including Gradio's pixel-sized fonts.

        This is text enlargement, not native browser zoom or device pixel ratio.
        The independent 320 CSS-pixel cases exercise the 400%-zoom reflow width.
        Snapshot before applying any sizes to avoid multiplying inherited fonts.
        """
        return self.page.evaluate("""factor => {
            if (!document.getElementById('test-text-resize-transitions')) {
                const style = document.createElement('style');
                style.id = 'test-text-resize-transitions';
                style.textContent = '.gradio-container * { transition: none !important; }';
                document.head.append(style);
            }
            const previous = window.__testTextResize;
            if (previous?.factor === factor) return {
                before: previous.buttonFont,
                after: parseFloat(getComputedStyle(document.getElementById('run-button')).fontSize)
            };
            if (previous) {
                for (const [node, value, priority] of previous.styles)
                    node.style.setProperty('font-size', value, priority);
                document.documentElement.style.setProperty('font-size', previous.root, previous.priority);
            }
            const root = document.documentElement;
            const nodes = [...document.querySelectorAll('.gradio-container, .gradio-container *')]
                .filter(node => node instanceof HTMLElement);
            const baseline = nodes.map(node => [node, parseFloat(getComputedStyle(node).fontSize)]);
            window.__testTextResize = {
                factor,
                root: root.style.getPropertyValue('font-size'),
                priority: root.style.getPropertyPriority('font-size'),
                styles: nodes.map(node => [node, node.style.getPropertyValue('font-size'), node.style.getPropertyPriority('font-size')])
            };
            const before = parseFloat(getComputedStyle(document.getElementById('run-button')).fontSize);
            window.__testTextResize.buttonFont = before;
            if (factor !== 1) {
                root.style.setProperty('font-size', `${parseFloat(getComputedStyle(root).fontSize) * factor}px`, 'important');
                for (const [node, size] of baseline)
                    node.style.setProperty('font-size', `${size * factor}px`, 'important');
            }
            return {before, after: parseFloat(getComputedStyle(document.getElementById('run-button')).fontSize)};
        }""", factor)

    def assert_reflow(self, selectors, label):
        # Tables/plots may scroll inside their own viewer. The page and the
        # ordinary help, status, score and navigation panels must still fit.
        self.page.evaluate("() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
        dimensions = self.page.evaluate("({width: innerWidth, content: document.documentElement.scrollWidth})")
        self.assertLessEqual(dimensions["content"], dimensions["width"] + 1, f"Page overflow: {label}: {dimensions}")
        for selector in selectors:
            nodes = self.page.locator(selector)
            self.assertGreater(nodes.count(), 0, f"Missing {selector}")
            for node in nodes.all():
                if not node.is_visible():
                    continue
                box = node.evaluate("""node => {
                    const box = node.getBoundingClientRect();
                    return {left: box.left, right: box.right, width: innerWidth,
                        overflowX: node.scrollWidth - node.clientWidth, overflowY: node.scrollHeight - node.clientHeight};
                }""")
                self.assertGreaterEqual(box["left"], -1, f"Off-screen {selector}: {label}: {box}")
                self.assertLessEqual(box["right"], box["width"] + 1, f"Off-screen {selector}: {label}: {box}")
                self.assertLessEqual(box["overflowX"], 2, f"Clipped text in {selector}: {label}: {box}")
                self.assertLessEqual(box["overflowY"], 2, f"Clipped height in {selector}: {label}: {box}")

    def save_evidence(self, samples):
        (self.artifacts / "reflow.json").write_text(json.dumps({
            "engine": self.browser_name, "version": self.browser.version, "samples": samples,
            "method": "200% computed text enlargement; 320 CSS-pixel reflow viewport; not native browser zoom",
        }, indent=2), encoding="utf-8")

    def test_evaluation_controls_and_expanded_help_fit_at_enlarged_text_and_reflow_widths(self):
        self.prepare_dataset("zoom_input.csv")
        for component in ("dataset-requirements", "evaluation-protocol", "model-input-help", "dataset-preview"):
            toggle = self.page.locator(f"#{component} > .label-wrap")
            toggle.press("Enter")
            expect(self.page.locator(f'#{component} [data-testid="accordion-content"]')).to_be_visible()
        samples = []
        for width, factor in ((1280, 1), (640, 1), (320, 1), (1280, 2), (640, 2)):
            with self.subTest(width=width, text_scale=factor):
                self.page.set_viewport_size({"width": width, "height": 1000})
                self.page.evaluate("() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
                fonts = self.resize_text(factor)
                self.assertAlmostEqual(fonts["after"], fonts["before"] * factor, delta=.1)
                self.assert_reflow((
                    ".space-topbar", ".header-documentation-link", ".desktop-python-instructions",
                    "#checkml-version", ".info-accordion > .label-wrap", ".input-status-panel",
                    "#run-status", ".workflow-progress", "#run-button", "#stop-button",
                ), f"evaluation-{width}-{factor}")
                self.page.locator("#stop-button").focus()
                expect(self.page.locator("#stop-button")).to_be_focused()
                expect(self.page.locator("#run-button")).to_be_enabled()
                self.page.screenshot(path=str(self.artifacts / f"evaluation-{width}-text-{factor}.png"), full_page=True)
                samples.append({"viewport": width, "text_scale": factor, "run_button_font": fonts})
        self.resize_text(1)
        self.clear()
        expect(self.page.locator("#run-button")).to_be_disabled()
        self.save_evidence(samples)

    def test_scores_expanded_diagnostics_and_warnings_fit_at_enlarged_text_and_reflow_widths(self):
        self.prepare_dataset("result_help_zoom.csv")
        self.page.locator("#run-button").click()
        self.wait_for_results()
        expect(self.page.locator(".score-card")).to_have_count(2)
        expect(self.page.locator(".warning-card.severe")).to_have_count(1)
        expect(self.page.locator(".warning-card.moderate")).to_have_count(1)
        for summary in self.page.locator(".result-help > summary").all():
            summary.press("Enter")
        samples = []
        for width, factor in ((1280, 1), (320, 1), (1280, 2), (640, 2)):
            with self.subTest(width=width, text_scale=factor):
                self.page.set_viewport_size({"width": width, "height": 1000})
                self.page.evaluate("() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
                self.resize_text(factor)
                self.assert_reflow((
                    ".results-notice", ".evaluation-summary", ".score-card", ".subscore-card",
                    ".subscore-head", ".checkml-note-card", ".result-help > summary",
                    ".result-help-content", ".warning-card", '#result-navigation [role="tab"]',
                ), f"results-{width}-{factor}")
                cards = self.page.locator(".checkml-notes-row > .checkml-note-card").all()
                if width <= 720:
                    first, second = [node.bounding_box() for node in cards]
                    self.assertGreaterEqual(second["y"], first["y"] + first["height"])
                self.page.locator(".model-diagnostic").screenshot(path=str(self.artifacts / f"results-{width}-text-{factor}.png"))
                samples.append({"viewport": width, "text_scale": factor})
        self.save_evidence(samples)
