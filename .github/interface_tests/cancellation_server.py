"""Test-only launcher: real UI and job controller, controlled backend workers."""

import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import app

# Scientific evaluations are covered separately with the unmodified ROBERT backend.
# This fixture makes a long-running process tree deterministic on both platforms.
for backend in app.BACKENDS.versions.values():
    backend.builtin = True
app.TIMEOUT_SECONDS = 90
workers = Path(os.environ["CHECKML_TEST_ARTIFACTS"]) / "workers"
workers.mkdir(parents=True, exist_ok=True)


def start_worker(_command, **kwargs):
    source = next(Path(kwargs["cwd"]).glob("poll_*.csv"), None)
    app.TIMEOUT_SECONDS = 4 if source and source.stem == "poll_timeout" else 90
    if (Path(kwargs["cwd"]) / "announce_success.csv").is_file():
        return subprocess.Popen(
            [sys.executable, "-u", "-c",
             "import time; print('CHECKML', flush=True); time.sleep(8); print('REPORT', flush=True); time.sleep(8)"],
            **kwargs,
        )
    if source and source.stem in {"poll_success", "poll_error", "poll_timeout"}:
        duration = 20 if source.stem == "poll_timeout" else 4
        exit_code = 1 if source.stem == "poll_error" else 0
        return subprocess.Popen(
            [sys.executable, "-u", "-c",
             f"import time; print('CHECKML', flush=True); time.sleep({duration}); print('REPORT', flush=True); raise SystemExit({exit_code})"],
            **kwargs,
        )
    metadata = workers / f"{Path(kwargs['cwd']).name}.json"
    return subprocess.Popen(
        [sys.executable, "-u", str(ROOT / ".github/job_tests/worker_tree.py"), str(metadata)],
        **kwargs,
    )


app.subprocess = SimpleNamespace(Popen=start_worker, PIPE=subprocess.PIPE, STDOUT=subprocess.STDOUT)
app.launch_app()
