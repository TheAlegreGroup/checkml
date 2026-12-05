"""Native Chromium zoom and the accessibility tree exposed to assistive tools.

These checks do not claim to test a screen reader's spoken output or Safari.
The test extension changes real tab zoom; CSS and font sizes are not patched.
"""

import base64
import json
import re
import tempfile

from playwright.sync_api import expect

from support import BrowserCase, ROOT, dataset


class AccessibilityBrowserTests(BrowserCase):
    def accessibility_snapshot(self, stage):
        tree = self.context.new_cdp_session(self.page)
        try:
            nodes = tree.send("Accessibility.getFullAXTree")["nodes"]
        finally:
            tree.detach()
        (self.artifacts / f"accessibility-{stage}.json").write_text(json.dumps(nodes, indent=2), encoding="utf-8")
        return [node for node in nodes if not node.get("ignored")]

    def accessible_node(self, nodes, role, name):
        matches = [node for node in nodes if node.get("role", {}).get("value") == role
                   and node.get("name", {}).get("value") == name]
        self.assertEqual(len(matches), 1, f"Expected one accessible {role} named {name!r}")
        return matches[0]

    def properties(self, node):
        return {prop["name"]: prop["value"].get("value") for prop in node.get("properties", [])}

    def test_accessibility_tree_explains_locked_steps_and_exposes_controls_and_announcements(self):
        expect(self.page.locator("#model-configuration")).to_have_attribute("aria-disabled", "true")
        nodes = self.accessibility_snapshot("locked")
        for label in ("2 · Evaluation setup", "3 · Model configuration"):
            node = self.accessible_node(nodes, "group", label)
            self.assertTrue(self.properties(node)["disabled"])
            self.assertTrue(self.properties(node)["focusable"])
            self.assertIn("Upload a valid CSV in step 1", node.get("description", {}).get("value", ""))
        self.assertFalse(any(node.get("name", {}).get("value") in {"Target column", "Model source"} for node in nodes))
        self.accessible_node(nodes, "link", "Documentation")
        self.accessible_node(nodes, "contentinfo", "CheckML resources")

        source = self.artifacts / "result_help_accessibility.csv"
        dataset(source)
        self.upload(source)
        expect(self.page.locator(".input-status-panel.pass")).to_be_visible(timeout=60_000)
        expect(self.page.locator("#model-configuration-lock-message")).to_contain_text("final model descriptors")
        nodes = self.accessibility_snapshot("confirmations-needed")
        for label in ("Target column", "Name / ID column", "SMILES column (optional)"):
            self.accessible_node(nodes, "listbox", label)
        self.accessible_node(nodes, "radio", "Regression")
        self.accessible_node(nodes, "radio", "Classification")
        node = self.accessible_node(nodes, "group", "3 · Model configuration")
        self.assertIn("final model descriptors and the complete dataset", node["description"]["value"])
        self.confirm_scope()
        expect(self.page.locator("#run-button")).to_be_enabled()
        nodes = self.accessibility_snapshot("ready")
        self.accessible_node(nodes, "listbox", "Model source")
        self.assertFalse(self.properties(self.accessible_node(nodes, "button", "Evaluate model")).get("disabled", False))
        progress = self.accessible_node(nodes, "progressbar", "Evaluation progress")
        self.assertEqual(progress["value"]["value"], 0)
        self.assertEqual(self.properties(progress)["valuemax"], 3)
        statuses = [self.properties(node) for node in nodes if node.get("role", {}).get("value") == "status"]
        self.assertTrue(any(node.get("live") == "polite" and node.get("atomic") for node in statuses))

        self.page.locator("#run-button").click()
        self.wait_for_results()
        nodes = self.accessibility_snapshot("results")
        for tab in ("Diagnosis", "PDF report", "Interactive plots", "Figures", "Downloads"):
            self.accessible_node(nodes, "tab", tab)
        # Native disclosure semantics expose state as well as a readable name.
        disclosures = [node for node in nodes if node.get("role", {}).get("value") == "DisclosureTriangle"]
        self.assertGreaterEqual(len(disclosures), 4)
        self.assertTrue(all(node.get("name", {}).get("value", "").strip() for node in disclosures))
        self.assertTrue(all(self.properties(node).get("expanded") is False for node in disclosures))
        self.page.get_by_role("tab", name="Evaluation", exact=True).click()
        nodes = self.accessibility_snapshot("completed")
        progress = self.accessible_node(nodes, "progressbar", "Evaluation progress")
        self.assertEqual(progress["value"]["value"], 3)
        expect(self.page.locator("#evaluation-announcement")).to_contain_text(re.compile("completed|ready", re.I))

    def test_native_browser_zoom_keeps_locked_forms_and_results_usable_at_200_and_400_percent(self):
        extension = ROOT / ".github/interface_tests/zoom_extension"
        evidence = []
        with tempfile.TemporaryDirectory(prefix="checkml-native-zoom-") as profile:
            context = self.playwright.chromium.launch_persistent_context(
                profile, channel="chromium", headless=True, no_viewport=True,
                reduced_motion="reduce", args=[
                    f"--disable-extensions-except={extension}", f"--load-extension={extension}",
                    "--window-size=1280,1000",
                ],
            )
            try:
                worker = context.service_workers[0] if context.service_workers else context.wait_for_event("serviceworker")
                page = context.pages[0]
                cdp = context.new_cdp_session(page)
                page.on("pageerror", lambda error: self.browser_errors.append(str(error)))
                page.goto(self.page.url, wait_until="domcontentloaded", timeout=90_000)
                expect(page.locator("#model-configuration")).to_have_attribute("aria-disabled", "true")
                baseline = page.evaluate("({width: innerWidth, dpr: devicePixelRatio})")

                def set_zoom(factor):
                    actual = worker.evaluate("""async ({url, factor}) => {
                        const tab = (await chrome.tabs.query({})).find(tab => tab.url === url);
                        if (!tab) throw new Error('Test tab not found');
                        await chrome.tabs.setZoom(tab.id, factor);
                        return await chrome.tabs.getZoom(tab.id);
                    }""", {"url": page.url, "factor": factor})
                    self.assertAlmostEqual(actual, factor, places=5)
                    page.wait_for_function("""({factor, baseline}) =>
                        Math.abs(devicePixelRatio - baseline.dpr * factor) < .02 &&
                        Math.abs(innerWidth - baseline.width / factor) <= 2
                    """, arg={"factor": factor, "baseline": baseline})
                    page.evaluate("() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")

                def verify(stage, selectors):
                    for factor in (1, 2, 4):
                        set_zoom(factor)
                        dimensions = page.evaluate("({width: innerWidth, content: document.documentElement.scrollWidth, dpr: devicePixelRatio})")
                        self.assertLessEqual(dimensions["content"], dimensions["width"] + 1, f"Page overflow: {stage}, {factor}")
                        for selector in selectors:
                            nodes = page.locator(selector)
                            self.assertGreater(nodes.count(), 0, f"Missing {selector}")
                            for node in nodes.all():
                                expect(node).to_be_visible()
                                box = node.bounding_box()
                                self.assertGreaterEqual(box["x"], -1, f"Clipped {selector}")
                                self.assertLessEqual(box["x"] + box["width"], dimensions["width"] + 1, f"Clipped {selector}")
                        focus = page.locator("#model-configuration" if stage == "locked" else "#run-button" if stage == "evaluation" else '.diagnostic-help > summary')
                        focus.focus()
                        focus.scroll_into_view_if_needed()
                        expect(focus).to_be_focused()
                        # Capture the actual browser viewport: Playwright's CSS
                        # clip coordinates do not account for native tab zoom.
                        captured = cdp.send("Page.captureScreenshot", {"format": "png", "captureBeyondViewport": False})
                        (self.artifacts / f"native-{stage}-{factor}x.png").write_bytes(base64.b64decode(captured["data"]))
                        evidence.append({"stage": stage, "zoom": factor, **dimensions})
                    set_zoom(1)

                verify("locked", (".step-lock-notice", ".header-documentation-link", ".footer-project-links a"))
                source = self.artifacts / "result_help_native_zoom.csv"
                dataset(source)
                page.locator('#dataset-upload input[type="file"]').set_input_files(str(source))
                expect(page.locator(".input-status-panel.pass")).to_be_visible(timeout=60_000)
                for component in ("descriptor-scope-confirmation", "datapoint-scope-confirmation"):
                    page.locator(f'#{component} input[type="checkbox"]').check()
                expect(page.locator("#run-button")).to_be_enabled()
                for component in ("dataset-requirements", "evaluation-protocol", "model-input-help"):
                    page.locator(f"#{component} > .label-wrap").press("Enter")
                verify("evaluation", (".input-status-panel", "#target-column", "#model-source", ".info-accordion > .label-wrap", "#run-button", "#stop-button"))
                page.locator("#run-button").click()
                expect(page.get_by_role("tab", name="Results", exact=True)).to_have_attribute("aria-selected", "true", timeout=60_000)
                expect(page.locator(".score-card")).to_have_count(2)
                for summary in page.locator(".result-help > summary").all():
                    summary.press("Enter")
                verify("results", (".score-card", ".subscore-card", ".result-help-content", ".warning-card", '#result-navigation [role="tab"]'))
                version = cdp.send("Browser.getVersion")
                (self.artifacts / "native-zoom.json").write_text(json.dumps({"browser": version, "baseline": baseline, "samples": evidence}, indent=2), encoding="utf-8")
            finally:
                context.close()
