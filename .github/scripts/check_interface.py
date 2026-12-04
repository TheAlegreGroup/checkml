"""Run browser tests against a fresh, isolated instance of the real application."""

import argparse
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from urllib.error import URLError
from urllib.request import urlopen

import psutil

from check_startup import startup_errors

ROOT = Path(__file__).resolve().parents[2]


def wait_for_server(process, url, timeout=180):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"Application exited before startup: {process.returncode}")
        try:
            with urlopen(f"{url}/config", timeout=3) as response:
                config = json.load(response)
            if config.get("title") == "CheckML" and config.get("components"):
                return
        except (URLError, TimeoutError, ConnectionError):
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
    parser.add_argument("--ui-only", action="store_true", help="Run interface/validation checks without scientific evaluations")
    args = parser.parse_args()
    artifacts = args.artifacts.resolve()
    artifacts.mkdir(parents=True, exist_ok=True)
    with socket.socket() as reservation:
        reservation.bind(("127.0.0.1", 0))
        port = reservation.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    os.environ["CHECKML_TEST_BASE_URL"] = url
    os.environ["CHECKML_TEST_ARTIFACTS"] = str(artifacts)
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
            "ROBERT_MAX_CONCURRENT_JOBS": "1",
            "PYTHONUNBUFFERED": "1",
            "PYTHONUTF8": "1",
            "TMPDIR": temporary,
            "TEMP": temporary,
            "TMP": temporary,
        })
        with (artifacts / "server.log").open("w", encoding="utf-8") as log:
            process = subprocess.Popen(
                [sys.executable, "-u", str(ROOT / "app.py")], cwd=ROOT, env=env,
                stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
            )
            try:
                wait_for_server(process, url)
                sys.path.insert(0, str(ROOT / ".github/interface_tests"))
                loader = unittest.TestLoader()
                if args.ui_only:
                    suite = loader.loadTestsFromName("test_web_interface.InterfaceTests")
                else:
                    suite = loader.discover(str(ROOT / ".github/interface_tests"))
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
