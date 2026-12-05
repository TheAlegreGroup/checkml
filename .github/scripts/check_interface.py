"""Run browser tests against a fresh, isolated instance of the real application."""

import argparse
import fnmatch
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from urllib.parse import urlsplit

import psutil

from check_startup import local_response, startup_errors

ROOT = Path(__file__).resolve().parents[2]


def matching_tests(suite, patterns):
    """Filter nested suites consistently, including explicitly named journeys."""
    for test in suite:
        if isinstance(test, unittest.TestSuite):
            yield from matching_tests(test, patterns)
        elif any(fnmatch.fnmatchcase(test.id(), pattern) for pattern in patterns):
            yield test


def wait_for_server(process, url, timeout=180):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"Application exited before startup: {process.returncode}")
        try:
            with local_response(urlsplit(url).port, "/config", timeout=3) as response:
                config = json.load(response)
            if config.get("title") == "CheckML" and config.get("components"):
                return
        except (TimeoutError, ConnectionError):
            pass
        time.sleep(.25)
    raise TimeoutError("Application did not become ready for browser tests")


def stop_server(process):
    """Stop only this test server and its evaluation subprocesses."""
    try:
        parent = psutil.Process(process.pid)
        processes = parent.children(recursive=True) + [parent]
    except psutil.NoSuchProcess:
        processes = []
    for child in processes:
        try:
            child.terminate()
        except psutil.NoSuchProcess:
            pass
    _, alive = psutil.wait_procs(processes, timeout=15)
    for child in alive:
        try:
            child.kill()
        except psutil.NoSuchProcess:
            pass
    psutil.wait_procs(alive, timeout=10)
    process.wait(timeout=10)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifacts", type=Path, default=ROOT / ".github/test-artifacts/interface")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--ui-only", action="store_true", help="Run interface/validation checks without scientific evaluations")
    mode.add_argument("--cancellation-only", action="store_true", help="Test the real Stop button against controlled worker processes")
    mode.add_argument("--results-only", action="store_true", help="Test result rendering, disclosures and lifecycle with simulated results")
    mode.add_argument("--compatibility-only", action="store_true", help="Test reflow, enlarged text and key journeys with simulated results")
    mode.add_argument("--performance-only", action="store_true", help="Measure interface preparation and responsiveness with large simulated results")
    mode.add_argument("--accessibility-only", action="store_true", help="Check Chromium's accessibility tree and real tab zoom with simulated results")
    parser.add_argument("--browser", choices=("chromium", "firefox", "webkit"), default="chromium")
    parser.add_argument("--test", action="append", help="Run test IDs matching this shell-style pattern (repeatable)")
    args = parser.parse_args()
    if args.accessibility_only and args.browser != "chromium":
        parser.error("--accessibility-only requires Chromium's accessibility/extension APIs")
    artifacts = args.artifacts.resolve()
    artifacts.mkdir(parents=True, exist_ok=True)
    with socket.socket() as reservation:
        reservation.bind(("127.0.0.1", 0))
        port = reservation.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    os.environ["CHECKML_TEST_BASE_URL"] = url
    os.environ["CHECKML_TEST_ARTIFACTS"] = str(artifacts)
    os.environ["CHECKML_TEST_BROWSER"] = args.browser
    result = None
    with tempfile.TemporaryDirectory(prefix="checkml-interface-") as temporary:
        env = os.environ.copy()
        env.update({
            "GRADIO_SERVER_NAME": "127.0.0.1",
            "GRADIO_SERVER_PORT": str(port),
            "GRADIO_ANALYTICS_ENABLED": "False",
            "CHECKML_PREBUILD_VERSIONS": "0",
            "CHECKML_ALLOW_PICKLE_MODELS": "0",
            "ROBERT_CPU_THREADS": "1",
            "ROBERT_MAX_CONCURRENT_JOBS": "2" if args.cancellation_only else "1",
            "PYTHONUNBUFFERED": "1",
            "PYTHONUTF8": "1",
            "TMPDIR": temporary,
            "TEMP": temporary,
            "TMP": temporary,
        })
        with (artifacts / "server.log").open("w", encoding="utf-8") as log:
            if args.cancellation_only:
                launcher = ROOT / ".github/interface_tests/cancellation_server.py"
            elif args.results_only or args.compatibility_only or args.performance_only or args.accessibility_only:
                launcher = ROOT / ".github/interface_tests/results_server.py"
            else:
                launcher = ROOT / "app.py"
            process = subprocess.Popen(
                [sys.executable, "-u", str(launcher)], cwd=ROOT, env=env,
                stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
            )
            try:
                wait_for_server(process, url)
                sys.path.insert(0, str(ROOT))
                sys.path.insert(0, str(ROOT / ".github/interface_tests"))
                loader = unittest.TestLoader()
                if args.cancellation_only:
                    suite = loader.loadTestsFromName("test_cancellation_browser.CancellationBrowserTests")
                elif args.accessibility_only:
                    suite = loader.loadTestsFromName("test_accessibility_browser.AccessibilityBrowserTests")
                elif args.performance_only:
                    suite = loader.loadTestsFromName("test_interface_performance.InterfacePerformanceTests")
                elif args.compatibility_only:
                    from test_browser_compatibility import COMPATIBILITY_TESTS
                    suite = loader.loadTestsFromNames(COMPATIBILITY_TESTS)
                elif args.results_only:
                    suite = loader.loadTestsFromName("test_evaluation_results_browser.EvaluationResultsBrowserTests")
                elif args.ui_only:
                    suite = loader.loadTestsFromName("test_web_interface.InterfaceTests")
                else:
                    suite = loader.discover(str(ROOT / ".github/interface_tests"), pattern="test_web_interface.py")
                if args.test:
                    suite = unittest.TestSuite(matching_tests(suite, args.test))
                    if not suite.countTestCases():
                        raise ValueError("No tests matched --test; refusing an empty successful check.")
                result = unittest.TextTestRunner(verbosity=2, failfast=True).run(suite)
                if process.poll() is not None:
                    raise RuntimeError("Application exited during browser tests")
            finally:
                stop_server(process)
        output = (artifacts / "server.log").read_text(encoding="utf-8", errors="replace")
        if startup_errors(output):
            print(output, file=sys.stderr)
            raise RuntimeError("Application logs contain a traceback or asyncio cleanup error")
    print(f"Browser traces, screenshots, downloads, and server logs: {artifacts}")
    return 0 if result is not None and result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
