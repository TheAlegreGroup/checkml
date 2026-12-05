"""Balance browser suites across runners without dropping coverage or failures."""

import argparse
from collections import Counter
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
SUITES = {
    "inputs": ("chromium", ["--ui-only"]),
    "evaluations": ("chromium", ["--test", "*EvaluationTests.*"]),
    "cancellation": ("chromium", ["--cancellation-only"]),
    "results": ("chromium", ["--results-only"]),
    "chromium": ("chromium", ["--compatibility-only"]),
    "firefox": ("firefox", ["--compatibility-only"]),
    "webkit": ("webkit", ["--compatibility-only"]),
    "performance": ("chromium", ["--performance-only"]),
    "accessibility": ("chromium", ["--accessibility-only"]),
}
# Based on run 47546669695, excluding installation: ~190, 135, 197, 204, 158s.
GROUPS = {
    "evaluations": ("evaluations",),
    "inputs-and-accessibility": ("inputs", "accessibility"),
    "cancellation-and-chromium": ("cancellation", "chromium"),
    "results-and-performance": ("results", "performance"),
    "firefox-and-webkit": ("firefox", "webkit"),
}


def matrix():
    assigned = Counter(suite for suites in GROUPS.values() for suite in suites)
    if assigned != Counter({suite: 1 for suite in SUITES}):
        raise ValueError("Every browser suite must run exactly once across the matrix")
    return {"include": [
        {"group": group, "browsers": " ".join(sorted({SUITES[suite][0] for suite in suites}))}
        for group, suites in GROUPS.items()
    ]}


def run_group(group, artifacts):
    matrix()  # Validate the full plan, including when a group is run directly.
    failed = []
    for suite in GROUPS[group]:
        browser, arguments = SUITES[suite]
        print(f"::group::{suite} ({browser})", flush=True)
        started = time.monotonic()
        result = subprocess.run([
            sys.executable, str(ROOT / ".github/scripts/check_interface.py"),
            *arguments, "--browser", browser,
            "--artifacts", str(artifacts / suite),
        ], cwd=ROOT, check=False)
        print(f"{suite}: exit={result.returncode}, elapsed={time.monotonic() - started:.1f}s", flush=True)
        print("::endgroup::", flush=True)
        if result.returncode:
            failed.append(suite)
    if failed:
        print(f"Failed suites: {', '.join(failed)}", file=sys.stderr)
    return int(bool(failed))


def require_success(needs):
    expected = {"validate", "cancellation", "interface-suites"}
    if set(needs) != expected or any(needs[name].get("result") != "success" for name in expected):
        print(f"Required CI dependencies did not all succeed: {json.dumps(needs)}", file=sys.stderr)
        return 1
    print("Every browser group and both cancellation platforms passed.")
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--github-output", action="store_true")
    mode.add_argument("--group", choices=GROUPS)
    mode.add_argument("--require-success", action="store_true")
    parser.add_argument("--artifacts", type=Path, default=ROOT / ".github/test-artifacts/interface")
    args = parser.parse_args()
    if args.github_output:
        with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as output:
            output.write("matrix=" + json.dumps(matrix()) + "\n")
        return 0
    if args.require_success:
        return require_success(json.loads(os.environ["CI_NEEDS"]))
    return run_group(args.group, args.artifacts)


if __name__ == "__main__":
    raise SystemExit(main())
