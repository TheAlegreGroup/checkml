"""Controlled worker tree for cancellation tests; never used by the application."""

import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

if "--leaf" in sys.argv:
    time.sleep(120)
else:
    child_mode = "--leaf" if "--child" in sys.argv else "--child"
    child = subprocess.Popen(
        [sys.executable, "-u", __file__, child_mode],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    if os.name == "posix":
        def finish(*_):
            child.wait(timeout=5)
            raise SystemExit(0)
        signal.signal(signal.SIGTERM, finish)
    if child_mode == "--leaf":
        payload = {"leaf": child.pid}
    else:
        payload = json.loads(child.stdout.readline())
        payload.update(parent=os.getpid(), child=child.pid)
        if len(sys.argv) > 1:
            metadata = Path(sys.argv[1])
            pending = metadata.with_suffix(".tmp")
            pending.write_text(json.dumps(payload), encoding="utf-8")
            pending.replace(metadata)
    print(json.dumps(payload), flush=True)
    child.wait()
