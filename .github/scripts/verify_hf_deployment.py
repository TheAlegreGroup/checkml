"""Verify a public Space's files and running revision against a GitHub checkout."""

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import json
from pathlib import Path, PurePosixPath
import subprocess
import time
from urllib.parse import quote
from urllib.request import urlopen


class Waiting(RuntimeError):
    """The expected deployment has not finished yet."""


class VerificationFailed(RuntimeError):
    """The published deployment differs from its declared GitHub revision."""


def request_timeout(deadline, maximum):
    if deadline is None:
        return maximum
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise VerificationFailed("Deployment verification timed out.")
    return min(maximum, remaining)


def read_json(url, *, deadline=None):
    with urlopen(url, timeout=request_timeout(deadline, 30)) as response:
        return json.load(response)


def digest(stream, *, deadline=None):
    hasher = hashlib.sha256()
    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
        request_timeout(deadline, 60)
        hasher.update(chunk)
    return hasher.hexdigest()


def is_deployed_path(path):
    parts = PurePosixPath(path).parts
    return not parts[0].startswith(".git") and not any(
        part in {".git", ".github"} for part in parts[:-1]
    )


def source_hashes(source_dir):
    paths = subprocess.check_output(
        ["git", "-C", str(source_dir), "ls-files", "-z"]
    ).decode("utf-8").split("\0")
    hashes = {}
    for path in paths:
        if path and is_deployed_path(path):
            with (source_dir / path).open("rb") as stream:
                hashes[path] = digest(stream)
    if not hashes:
        raise VerificationFailed("No tracked deployment files were found.")
    return hashes


def verify_files(expected_files, resolve, *, deadline=None):
    """Check every byte against the pinned revision, with four bounded requests."""
    def verify_file(path, expected_hash):
        with urlopen(resolve + quote(path, safe="/"), timeout=request_timeout(deadline, 60)) as response:
            if digest(response, deadline=deadline) != expected_hash:
                raise VerificationFailed(f"Deployed file contents differ: {path}")
        return path

    started = time.monotonic()
    print(f"Checking contents of {len(expected_files)} deployed files (up to 4 requests at a time).", flush=True)
    with ThreadPoolExecutor(max_workers=4) as executor:
        futures = [executor.submit(verify_file, path, expected_hash) for path, expected_hash in expected_files.items()]
        try:
            for count, future in enumerate(as_completed(futures), 1):
                path = future.result()
                print(f"Verified file {count}/{len(futures)}: {path} ({time.monotonic() - started:.1f}s elapsed)", flush=True)
        except Exception:
            for future in futures:
                future.cancel()
            raise


def verify_once(expected_files, expected_commit, github_repo, space_id, *, deadline=None):
    api_url = f"https://huggingface.co/api/spaces/{space_id}"
    info = read_json(f"{api_url}?check={time.time_ns()}", deadline=deadline)
    revision = info["sha"]
    resolve = f"https://huggingface.co/spaces/{space_id}/resolve/{revision}/"
    marker = read_json(resolve + ".checkml-deployment.json", deadline=deadline)
    if marker.get("commit") != expected_commit:
        raise Waiting(f"Waiting for GitHub commit {expected_commit}; found {marker.get('commit')}.")
    if marker.get("repository", "").lower() != github_repo.lower():
        raise VerificationFailed("The deployment marker names a different GitHub repository.")

    runtime = info.get("runtime", {})
    stage = runtime.get("stage")
    if stage in {"BUILD_ERROR", "RUNTIME_ERROR", "CONFIG_ERROR", "NO_APP"}:
        raise VerificationFailed(f"Hugging Face reports {stage} for the deployment.")
    if stage != "RUNNING" or runtime.get("sha") != revision:
        raise Waiting(f"Waiting for Space revision {revision} to run; stage={stage}.")

    published = {entry["rfilename"] for entry in info["siblings"]}
    missing = set(expected_files) - published
    extra = published - set(expected_files) - {".checkml-deployment.json", ".gitattributes"}
    if missing or extra:
        raise VerificationFailed(f"Deployment file list differs: missing={sorted(missing)}, extra={sorted(extra)}.")
    verify_files(expected_files, resolve, deadline=deadline)

    domains = runtime.get("domains", [])
    domain = next((item["domain"] for item in domains if item.get("stage") == "READY"), None)
    if not domain:
        raise Waiting("The Space application domain is not ready.")
    print(f"Checking the running Gradio application at {domain}.", flush=True)
    config = read_json(f"https://{domain}/config", deadline=deadline)
    if not isinstance(config, dict) or "components" not in config:
        raise VerificationFailed("The Space did not return a Gradio application configuration.")
    latest = read_json(f"{api_url}?check={time.time_ns()}", deadline=deadline)
    if latest["sha"] != revision or latest.get("runtime", {}).get("sha") != revision:
        raise Waiting("The Space changed revisions during verification; checking again.")
    if latest.get("runtime", {}).get("stage") != "RUNNING":
        raise Waiting("The Space stopped running during verification.")
    return revision


def wait_for_deployment(expected_files, expected_commit, github_repo, space_id, timeout):
    deadline = time.monotonic() + timeout
    while True:
        try:
            return verify_once(expected_files, expected_commit, github_repo, space_id, deadline=deadline)
        except (Waiting, OSError) as error:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise VerificationFailed(f"Deployment verification timed out: {error}") from error
            print(str(error), flush=True)
            time.sleep(min(15, remaining))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-dir", type=Path, required=True)
    parser.add_argument("--expected-commit", required=True)
    parser.add_argument("--github-repository", required=True)
    parser.add_argument("--space-id", default="alegregroup/CheckML")
    parser.add_argument("--timeout", type=int, default=900)
    args = parser.parse_args()
    try:
        hashes = source_hashes(args.source_dir)
        revision = wait_for_deployment(
            hashes, args.expected_commit, args.github_repository, args.space_id, args.timeout
        )
    except VerificationFailed as error:
        raise SystemExit(str(error)) from error
    print(f"Verified {len(hashes)} files, GitHub commit {args.expected_commit}, and running Space revision {revision}.")


if __name__ == "__main__":
    main()
