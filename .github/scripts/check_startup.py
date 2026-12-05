"""Launch the real application and reject startup/asyncio cleanup errors."""

import argparse
from contextlib import contextmanager
import gc
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import re
import runpy
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time

ROOT = Path(__file__).resolve().parents[2]
ERROR_PATTERN = re.compile(
    r"Traceback \(most recent call last\)|Exception ignored in:|"
    r"Invalid file descriptor|unclosed event loop",
    re.IGNORECASE,
)


def startup_errors(log: str) -> bool:
    return ERROR_PATTERN.search(log) is not None


@contextmanager
def local_response(port: int, path: str, timeout: float):
    # urllib forces Connection: close, which intermittently truncates large
    # responses with the Windows server transport. Consume the full payload
    # before closing instead; malformed JSON and read timeouts still fail.
    connection = HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        connection.request("GET", path)
        yield connection.getresponse()
    finally:
        connection.close()


def run_child():
    # Collect cycles in the app process, where discarded Gradio loops live.
    sys.path.insert(0, str(ROOT))
    stopped = threading.Event()

    def collect_cycles():
        while not stopped.wait(.5):
            gc.collect()

    collector = threading.Thread(target=collect_cycles, daemon=True)
    collector.start()
    try:
        runpy.run_path(str(ROOT / "app.py"), run_name="__main__")
    finally:
        stopped.set()
        collector.join(timeout=2)
        gc.collect()


def check_startup(timeout=180):
    sys.path.insert(0, str(ROOT))
    from job_control import terminate_process_tree
    with socket.socket() as reservation:
        reservation.bind(("127.0.0.1", 0))
        port = reservation.getsockname()[1]
    env = os.environ.copy()
    env.update({
        "GRADIO_SERVER_NAME": "127.0.0.1",
        "GRADIO_SERVER_PORT": str(port),
        "GRADIO_ANALYTICS_ENABLED": "False",
        "CHECKML_PREBUILD_VERSIONS": "0",
        "PYTHONUNBUFFERED": "1",
        "PYTHONWARNINGS": "default::ResourceWarning",
    })
    failure = None
    with tempfile.TemporaryDirectory(prefix="checkml-startup-") as temp_dir:
        log_path = Path(temp_dir) / "startup.log"
        with log_path.open("w", encoding="utf-8") as log:
            process = subprocess.Popen(
                [sys.executable, "-u", str(Path(__file__).resolve()), "--child"],
                cwd=ROOT, env=env, stdin=subprocess.DEVNULL,
                stdout=log, stderr=subprocess.STDOUT,
            )
            try:
                deadline = time.monotonic() + timeout
                ready = False
                while time.monotonic() < deadline:
                    if process.poll() is not None:
                        raise RuntimeError(f"CheckML exited during startup: {process.returncode}")
                    try:
                        with local_response(port, "/config", timeout=3) as response:
                            if response.status != 200:
                                raise ConnectionError(f"Configuration returned HTTP {response.status}")
                            config = json.load(response)
                        ready = config.get("title") == "CheckML" and bool(config.get("components"))
                        if ready:
                            break
                    except (TimeoutError, ConnectionError):
                        pass
                    time.sleep(.5)
                if not ready:
                    raise RuntimeError("CheckML did not serve its configuration before the timeout.")
                # Exercise repeated requests and give forced GC time to expose __del__ errors.
                for _ in range(5):
                    time.sleep(1)
                    if process.poll() is not None:
                        raise RuntimeError("CheckML exited after becoming ready.")
                    with local_response(port, "/config", timeout=10) as response:
                        if response.status != 200:
                            raise RuntimeError(f"Configuration returned HTTP {response.status}")
                        if not json.load(response).get("components"):
                            raise RuntimeError("CheckML returned an empty configuration.")
                with local_response(port, "/", timeout=10) as response:
                    if response.status != 200:
                        raise RuntimeError("The CheckML page did not respond successfully.")
                    if not response.read():
                        raise RuntimeError("The CheckML page returned an empty body.")
            except Exception as error:
                failure = error
            finally:
                if process.poll() is None:
                    if os.name == "posix":
                        process.send_signal(signal.SIGINT)
                        try:
                            process.wait(timeout=20)
                        except subprocess.TimeoutExpired:
                            terminate_process_tree(process)
                            failure = failure or RuntimeError("CheckML did not shut down cleanly.")
                    else:
                        terminate_process_tree(process)
                if os.name == "posix" and process.returncode not in (0, -signal.SIGINT, 130):
                    failure = failure or RuntimeError(f"CheckML exited with {process.returncode}.")
        output = log_path.read_text(encoding="utf-8", errors="replace")
        print(output, end="", flush=True)
        if startup_errors(output):
            raise RuntimeError("Startup logs contain a traceback or asyncio cleanup error.")
        if failure:
            raise failure
    print("CheckML startup, repeated HTTP requests, garbage collection, and shutdown passed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--child", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.child:
        run_child()
    else:
        check_startup()
