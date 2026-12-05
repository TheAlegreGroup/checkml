"""The startup guard must catch ignored exceptions even when HTTP is healthy."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sys
import threading
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_startup import local_response, startup_errors


class StartupLogGuardTests(unittest.TestCase):
    def test_normal_gradio_startup_passes(self):
        self.assertFalse(startup_errors(
            "CheckML startup: default version CheckML 2.2.3.\n"
            "* Running on local URL: http://127.0.0.1:7860\n"
            "* To create a public link, set share=True in launch().\n"
        ))

    def test_ignored_destructor_exception_fails(self):
        self.assertTrue(startup_errors("Exception ignored in: <function BaseEventLoop.__del__>"))

    def test_invalid_descriptor_fails(self):
        self.assertTrue(startup_errors("ValueError: Invalid file descriptor: -1"))

    def test_other_tracebacks_also_fail(self):
        self.assertTrue(startup_errors("Traceback (most recent call last):\nRuntimeError: broken"))

    def test_unclosed_loop_fails_before_it_causes_a_descriptor_error(self):
        self.assertTrue(startup_errors("ResourceWarning: unclosed event loop <_UnixSelectorEventLoop>"))


class StartupHttpTests(unittest.TestCase):
    def setUp(self):
        self.payload = {"components": [{"id": 1}], "padding": "x" * 300_000}
        self.requests = []
        owner = self
        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            def do_GET(self):
                owner.requests.append(dict(self.headers))
                body = b"{bad json" if self.path == "/bad" else json.dumps(owner.payload).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            def log_message(self, *_):
                pass
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        threading.Thread(target=lambda: self.server.serve_forever(poll_interval=.05), daemon=True).start()

    def test_large_config_body_is_read_fully_before_connection_closes(self):
        with local_response(self.server.server_port, "/config", timeout=3) as response:
            self.assertEqual(response.status, 200)
            self.assertEqual(json.load(response), self.payload)
        self.assertNotEqual(self.requests[0].get("Connection", "").lower(), "close")

    def test_http_success_cannot_hide_a_malformed_config_response(self):
        with self.assertRaises(json.JSONDecodeError):
            with local_response(self.server.server_port, "/bad", timeout=3) as response:
                json.load(response)
