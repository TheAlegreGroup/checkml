"""Real Stop-button requests, independent sessions, and a subsequent restart."""

import json
import os
from pathlib import Path
import time
from urllib.parse import urlsplit

import psutil
from playwright.sync_api import expect

from support import BrowserCase, VERSIONS, dataset, observe_log_polls


class CancellationBrowserTests(BrowserCase):
    def test_progress_announces_transitions_once_preserves_focus_and_survives_results_tab(self):
        announcement = self.page.locator("#evaluation-announcement")
        bar = self.page.get_by_role("progressbar", name="Evaluation progress")
        expect(announcement).to_have_attribute("role", "status")
        expect(announcement).to_have_attribute("aria-live", "polite")
        expect(announcement).to_have_attribute("aria-atomic", "true")
        expect(announcement).to_have_text("")
        expect(bar).to_have_attribute("aria-valuemin", "0")
        expect(bar).to_have_attribute("aria-valuemax", "3")
        expect(bar).to_have_attribute("aria-valuenow", "0")
        self.page.wait_for_function("window.__checkmlProgressAnnouncements === true")
        self.page.evaluate("""() => {
            window.__testProgressNode = document.getElementById('evaluation-announcement');
            window.__testProgressMessages = [];
            window.__testProgressObserver = new MutationObserver(() => {
                const text = window.__testProgressNode.textContent;
                if (text) window.__testProgressMessages.push(text);
            });
            window.__testProgressObserver.observe(window.__testProgressNode, {childList:true, subtree:true});
        }""")
        messages = lambda: self.page.evaluate("window.__testProgressMessages")
        requests, _, _ = observe_log_polls(self.page)
        source = self.artifacts / "announce_success.csv"
        dataset(source)
        self.configure_evaluation(self.page, source)
        self.page.locator("#run-button").click()
        expect(announcement).to_contain_text("Evaluating the model with CheckML", timeout=60_000)
        expect(bar).to_have_attribute("aria-valuenow", "1")
        expect(self.page.locator('.workflow-step[aria-current="step"]')).to_have_attribute("aria-label", "CHECKML: active")
        self.wait_for_polls(requests, 2)
        before = messages()
        self.wait_for_polls(requests, 4)
        self.assertEqual(messages(), before, "Heartbeats repeated the current stage announcement")
        self.page.locator("#stop-button").focus()
        expect(announcement).to_contain_text("Generating the report", timeout=20_000)
        expect(bar).to_have_attribute("aria-valuenow", "2")
        expect(self.page.locator("#stop-button")).to_be_focused()
        expect(announcement).to_contain_text("Results are ready", timeout=30_000)
        expect(self.page.get_by_role("tab", name="Results", exact=True)).to_have_attribute("aria-selected", "true")
        expect(self.page.locator('#evaluation-workflow-progress [role="progressbar"]')).to_have_attribute("aria-valuenow", "3")
        self.assertTrue(announcement.evaluate("""node => {
            if (node !== window.__testProgressNode) return false;
            for (let parent = node; parent; parent = parent.parentElement) {
                const style = getComputedStyle(parent);
                if (parent.getAttribute('aria-hidden') === 'true' || style.display === 'none' || style.visibility === 'hidden') return false;
            }
            return true;
        }"""), "The live region was replaced or hidden by the Results tab")
        completed_messages = messages()
        self.page.get_by_role("tab", name="Evaluation", exact=True).click()
        self.page.locator("#live-log-panel > .label-wrap").click()
        self.page.locator("#refresh-live-log").click()
        expect(self.page.locator(".workflow-live-note")).to_contain_text("Process completed")
        self.page.wait_for_timeout(200)
        self.assertEqual(messages(), completed_messages, "Manual refresh repeated completion")
        self.page.locator("#run-button").click()
        expect(announcement).to_contain_text("Evaluating the model with CheckML", timeout=20_000)
        self.page.locator("#stop-button").click()
        expect(announcement).to_contain_text("Evaluation stopped", timeout=15_000)
        self.page.wait_for_timeout(1_500)
        expect(announcement).to_contain_text("Evaluation stopped")
        final = messages()
        self.assertEqual(sum("Evaluating the model with CheckML" in message for message in final), 2)
        self.assertEqual(sum("Generating the report" in message for message in final), 1)
        self.assertEqual(sum("Results are ready" in message for message in final), 1)
        self.assertEqual(sum("Evaluation stopped" in message for message in final), 1)
        self.assertFalse(any("heartbeat" in message or "automatic refresh" in message for message in final))

    def wait_for_polls(self, requests, count):
        deadline = time.monotonic() + 10
        while len(requests) < count and time.monotonic() < deadline:
            self.page.wait_for_timeout(25)
        self.assertGreaterEqual(len(requests), count, "Active evaluation did not refresh its live log")

    def assert_no_automatic_polls(self, requests, interval):
        self.page.wait_for_timeout(150)
        count = len(requests)
        self.page.wait_for_timeout(int(interval * 2200))
        self.assertEqual(len(requests), count, "Automatic refresh continued while idle")

    def test_live_log_polling_stops_on_stop_and_input_changes_and_restarts_for_a_new_run(self):
        requests, interval, callback = observe_log_polls(self.page)
        self.assert_no_automatic_polls(requests, interval)
        self.assertEqual(requests, [])
        source = self.artifacts / "database.csv"
        dataset(source)
        self.configure_evaluation(self.page, source)
        self.page.locator("#run-button").click()
        expect(self.page.locator("#run-status")).to_contain_text("evaluating the model", timeout=60_000)
        self.wait_for_polls(requests, 2)
        expect(self.page.locator(".workflow-live-note")).to_contain_text("Process active")
        self.page.locator("#stop-button").click()
        expect(self.page.locator("#run-status")).to_contain_text("stopped by the user", timeout=15_000)
        self.assert_no_automatic_polls(requests, interval)
        self.page.locator("#live-log-panel > .label-wrap").click()
        count = len(requests)
        with self.page.expect_response(lambda response: response.request.method == "POST"
                                       and urlsplit(response.url).path.endswith("/run/predict")
                                       and response.request.post_data_json.get("fn_index") == callback):
            self.page.locator("#refresh-live-log").click()
        self.assertEqual(len(requests), count + 1)
        expect(self.page.locator(".workflow-live-note")).to_contain_text("Process stopped by the user")
        self.assert_no_automatic_polls(requests, interval)
        count = len(requests)
        self.page.locator("#run-button").click()
        expect(self.page.locator("#run-status")).to_contain_text("evaluating the model", timeout=15_000)
        self.wait_for_polls(requests, count + 2)
        self.select("checkml-version", VERSIONS[-1])
        expect(self.page.locator("#run-status")).to_contain_text("Inputs changed", timeout=15_000)
        self.assert_no_automatic_polls(requests, interval)

    def test_live_log_polling_stops_after_completion_failure_and_timeout(self):
        for mode, status in (("success", "Results are ready"), ("missing_pdf", "Evaluation incomplete"),
                             ("error", "exit code 1"), ("timeout", "timed out")):
            with self.subTest(mode=mode):
                self.page.reload(wait_until="domcontentloaded")
                requests, interval, callback = observe_log_polls(self.page)
                source = self.artifacts / f"poll_{mode}.csv"
                dataset(source)
                self.configure_evaluation(self.page, source)
                self.page.locator("#run-button").click()
                expect(self.page.locator("#run-status")).to_contain_text("evaluating the model", timeout=60_000)
                self.wait_for_polls(requests, 2)
                expect(self.page.locator("#run-status")).to_contain_text(status, timeout=30_000)
                expected_announcement = "Results are ready" if mode == "success" else "Evaluation failed"
                expect(self.page.locator("#evaluation-announcement")).to_contain_text(expected_announcement)
                if mode == "missing_pdf":
                    expect(self.page.locator("#run-status")).to_contain_text("PDF report missing")
                    expect(self.page.locator('#evaluation-workflow-progress [role="progressbar"]')).to_have_attribute("aria-valuenow", "2")
                self.assert_no_automatic_polls(requests, interval)
                if mode in {"success", "missing_pdf"}:
                    expect(self.page.get_by_role("tab", name="Results", exact=True)).to_have_attribute("aria-selected", "true")
                    self.page.get_by_role("tab", name="Evaluation", exact=True).click()
                self.page.locator("#live-log-panel > .label-wrap").click()
                count = len(requests)
                with self.page.expect_response(lambda response: response.request.method == "POST"
                                               and urlsplit(response.url).path.endswith("/run/predict")
                                               and response.request.post_data_json.get("fn_index") == callback):
                    self.page.locator("#refresh-live-log").click()
                self.assertEqual(len(requests), count + 1)
                self.assert_no_automatic_polls(requests, interval)

    def test_delayed_timer_activation_cannot_restart_polling_after_stop(self):
        requests, interval, _ = observe_log_polls(self.page)
        config = self.page.request.get(os.environ["CHECKML_TEST_BASE_URL"] + "/config").json()
        request_id = next(c["id"] for c in config["components"] if c["props"].get("elem_id") == "live-log-activity-request")
        activity_id = next(d["id"] for d in config["dependencies"] if [request_id, "change"] in d["targets"])
        held = []
        stopping = False
        def delay(route):
            if route.request.method != "POST" or route.request.post_data_json.get("fn_index") != activity_id:
                route.continue_()
                return
            response = route.fetch()
            active = response.json()["data"][0]["active"]
            if active or stopping:
                held.append((route, response))
            else:
                route.fulfill(response=response)
        self.page.route("**/gradio_api/run/predict", delay)
        try:
            source = self.artifacts / "database.csv"
            dataset(source)
            self.configure_evaluation(self.page, source)
            self.page.locator("#run-button").click()
            expect(self.page.locator("#run-status")).to_contain_text("evaluating the model", timeout=60_000)
            deadline = time.monotonic() + 15
            while not held and time.monotonic() < deadline:
                self.page.wait_for_timeout(25)
            self.assertEqual(len(held), 1)
            self.assertTrue(held[0][1].json()["data"][0]["active"])
            stopping = True
            self.page.locator("#stop-button").click()
            expect(self.page.locator("#run-status")).to_contain_text("stopped by the user", timeout=15_000)
            route, response = held.pop(0)
            route.fulfill(response=response)
            # Stop is not queued, so Gradio 6 need not dispatch another State
            # change event. The old activation must be rejected on its own.
            self.assert_no_automatic_polls(requests, interval)
            self.assertEqual(requests, [])
            self.page.locator("#run-button").click()
            expect(self.page.locator("#run-status")).to_contain_text("evaluating the model", timeout=15_000)
            deadline = time.monotonic() + 15
            while not any(response.json()["data"][0]["active"] for _, response in held) and time.monotonic() < deadline:
                self.page.wait_for_timeout(25)
            active = [(index, int(response.json()["data"][0]["request"])) for index, (_, response) in enumerate(held)
                      if response.json()["data"][0]["active"]]
            self.assertTrue(active)
            index = max(active, key=lambda item: item[1])[0]
            route, response = held.pop(index)
            route.fulfill(response=response)
            self.wait_for_polls(requests, 2)
            for route, response in held:
                route.fulfill(response=response)
            held.clear()
            # Any older activity responses must not stop the replacement run.
            count = len(requests)
            self.wait_for_polls(requests, count + 2)
            self.page.locator("#stop-button").click()
            expect(self.page.locator("#run-status")).to_contain_text("stopped by the user", timeout=15_000)
        finally:
            for route, response in held:
                route.fulfill(response=response)
            self.page.unroute("**/gradio_api/run/predict", delay)

    def test_delayed_log_response_cannot_restore_progress_after_input_changes(self):
        requests, interval, callback = observe_log_polls(self.page)
        held = []
        def delay(route):
            if route.request.method == "POST" and route.request.post_data_json.get("fn_index") == callback and not held:
                held.append((route, route.fetch()))
            else:
                route.continue_()
        self.page.route("**/gradio_api/run/predict", delay)
        try:
            source = self.artifacts / "database.csv"
            dataset(source)
            self.configure_evaluation(self.page, source)
            self.page.locator("#run-button").click()
            expect(self.page.locator("#run-status")).to_contain_text("evaluating the model", timeout=60_000)
            deadline = time.monotonic() + 15
            while not held and time.monotonic() < deadline:
                self.page.wait_for_timeout(25)
            self.assertEqual(len(held), 1)
            self.assertTrue(held[0][1].json()["data"][0]["active"])
            self.select("checkml-version", VERSIONS[-1])
            expect(self.page.locator("#run-status")).to_contain_text("Inputs changed", timeout=15_000)
            expect(self.page.locator("#evaluation-announcement")).to_contain_text("Waiting to start an evaluation")
            route, response = held[0]
            route.fulfill(response=response)
            self.page.wait_for_timeout(400)
            expect(self.page.locator("#evaluation-progress")).to_contain_text("Waiting to start")
            expect(self.page.locator(".workflow-live-note")).to_have_count(0)
            expect(self.page.locator("#evaluation-announcement")).to_contain_text("Waiting to start an evaluation")
            self.assert_no_automatic_polls(requests, interval)
        finally:
            self.page.unroute("**/gradio_api/run/predict", delay)

    def setUp(self):
        super().setUp()
        self.preexisting_workers = set((Path(os.environ["CHECKML_TEST_ARTIFACTS"]) / "workers").glob("*.json"))

    def test_input_changes_cancel_running_and_queued_evaluations_only_in_that_session(self):
        source = self.artifacts / "database.csv"
        dataset(source)
        first = self.start_evaluation(self.page, source)
        other_context = self.browser.new_context(viewport={"width": 1440, "height": 1100})
        queued_context = self.browser.new_context(viewport={"width": 1440, "height": 1100})
        self.addCleanup(other_context.close)
        self.addCleanup(queued_context.close)
        other, queued = other_context.new_page(), queued_context.new_page()
        for page in (other, queued):
            page.on("pageerror", lambda error: self.browser_errors.append(str(error)))
            page.goto(os.environ["CHECKML_TEST_BASE_URL"], wait_until="domcontentloaded", timeout=90_000)
        second = self.start_evaluation(other, source)
        self.configure_evaluation(queued, source)
        queued_polls, queued_interval, _ = observe_log_polls(queued)
        with queued.expect_response(lambda response: urlsplit(response.url).path.endswith("/queue/join") and response.request.method == "POST"):
            queued.locator("#run-button").click()
        queued.wait_for_timeout(int(queued_interval * 1200))
        self.assertEqual(queued_polls, [], "A queued evaluation polled before its worker started")
        for page in (queued, self.page):
            page.locator("#checkml-version input").click()
            page.get_by_role("option", name=VERSIONS[-1], exact=True).click()
        expect(self.page.locator("#run-status")).to_contain_text("Inputs changed", timeout=15_000)
        self.assert_workers_stopped(first)
        self.assertTrue(psutil.pid_exists(second["parent"]))
        expect(other.locator("#run-status")).to_contain_text("evaluating the model")
        # A slot is now free. No worker may start for the obsolete queued input.
        queued.wait_for_timeout(1_000)
        self.assertEqual(len(self.worker_files()), 2)
        before = self.worker_files()
        self.page.locator("#run-button").click()
        expect(self.page.locator("#run-status")).to_contain_text("evaluating the model", timeout=30_000)
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and not self.worker_files() - before:
            self.page.wait_for_timeout(50)
        created = self.worker_files() - before
        self.assertEqual(len(created), 1)
        restarted = json.loads(created.pop().read_text(encoding="utf-8"))
        for page, pids in ((self.page, restarted), (other, second)):
            page.locator("#stop-button").click()
            expect(page.locator("#run-status")).to_contain_text("stopped by the user", timeout=15_000)
            self.assert_workers_stopped(pids)

    def worker_files(self):
        return set((Path(os.environ["CHECKML_TEST_ARTIFACTS"]) / "workers").glob("*.json")) - self.preexisting_workers

    def start_evaluation(self, page, source):
        before = self.worker_files()
        self.configure_evaluation(page, source)
        page.locator('#run-button').click()
        expect(page.locator('#run-status')).to_contain_text('evaluating the model', timeout=60_000)
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            created = self.worker_files() - before
            if created:
                return json.loads(created.pop().read_text(encoding='utf-8'))
            page.wait_for_timeout(50)
        self.fail('Evaluation did not start its controlled worker')

    def configure_evaluation(self, page, source):
        page.locator('#dataset-upload input[type="file"]').set_input_files(str(source))
        expect(page.locator('.input-status-panel.pass')).to_be_visible(timeout=60_000)
        config = page.request.get(os.environ['CHECKML_TEST_BASE_URL'] + '/config').json()
        request_id = next(c['id'] for c in config['components'] if c['props'].get('elem_id') == 'input-validation-request')
        callback_id = next(d['id'] for d in config['dependencies'] if [request_id, 'change'] in d['targets'])
        for component in ("descriptor-scope-confirmation", "datapoint-scope-confirmation"):
            # Wait for each validation response, so this Stop test does not race
            # two unrelated confirmation callbacks while other workers run.
            with page.expect_response(lambda response: response.request.method == 'POST'
                                      and urlsplit(response.url).path.endswith('/run/predict')
                                      and response.request.post_data_json.get('fn_index') == callback_id):
                page.locator(f'#{component} input[type="checkbox"]').check()
        expect(page.locator('#run-button')).to_be_enabled()

    def assert_workers_stopped(self, pids):
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            alive = []
            for pid in pids.values():
                try:
                    owned = psutil.Process(pid)
                    if owned.is_running() and owned.status() != psutil.STATUS_ZOMBIE:
                        alive.append(pid)
                except psutil.NoSuchProcess:
                    pass
            if not alive:
                return
            self.page.wait_for_timeout(50)
        self.fail(f'Evaluation workers survived Stop: {alive}')

    def test_stop_is_isolated_and_the_same_session_can_restart(self):
        source = self.artifacts / 'database.csv'
        dataset(source)
        first = self.start_evaluation(self.page, source)
        other_context = self.browser.new_context(viewport={'width': 1440, 'height': 1100})
        self.addCleanup(other_context.close)
        other = other_context.new_page()
        other.on('pageerror', lambda error: self.browser_errors.append(str(error)))
        other.goto(os.environ['CHECKML_TEST_BASE_URL'], wait_until='domcontentloaded', timeout=90_000)
        second = self.start_evaluation(other, source)
        # Both concurrency slots are occupied. A third session must be able to
        # cancel its queued event without ever starting a worker later.
        queued_context = self.browser.new_context(viewport={'width': 1440, 'height': 1100})
        self.addCleanup(queued_context.close)
        queued = queued_context.new_page()
        queued.on('pageerror', lambda error: self.browser_errors.append(str(error)))
        queued.goto(os.environ['CHECKML_TEST_BASE_URL'], wait_until='domcontentloaded', timeout=90_000)
        self.configure_evaluation(queued, source)
        with queued.expect_response(lambda response: urlsplit(response.url).path.endswith('/queue/join') and response.request.method == 'POST'):
            queued.locator('#run-button').click()
        queued.locator('#stop-button').click()
        expect(queued.locator('#run-status')).to_contain_text('queued evaluation has been cancelled', timeout=15_000)
        self.page.locator('#stop-button').click()
        expect(self.page.locator('#run-status')).to_contain_text('stopped by the user', timeout=15_000)
        expect(self.page.locator('#evaluation-progress .workflow-progress-header')).to_contain_text('Evaluation stopped')
        self.assert_workers_stopped(first)
        self.assertTrue(psutil.pid_exists(second['parent']), 'Stopping one user killed another user')
        expect(other.locator('#run-status')).to_contain_text('evaluating the model')
        # Restart through the same browser session and the same mounted controls.
        self.page.locator('#run-button').click()
        expect(self.page.locator('#run-status')).to_contain_text('evaluating the model', timeout=15_000)
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            values = [json.loads(p.read_text(encoding='utf-8')) for p in self.worker_files()]
            restarted = [p for p in values if p['parent'] not in {first['parent'], second['parent']}]
            if restarted:
                break
            self.page.wait_for_timeout(50)
        self.assertTrue(restarted, 'The same browser session could not restart')
        self.assertEqual(len(values), 3, 'A cancelled queued evaluation started unexpectedly')
        self.page.locator('#stop-button').click()
        expect(self.page.locator('#run-status')).to_contain_text('stopped by the user', timeout=15_000)
        self.assert_workers_stopped(restarted[0])
        other.locator('#stop-button').click()
        expect(other.locator('#run-status')).to_contain_text('stopped by the user', timeout=15_000)
        self.assert_workers_stopped(second)
