"""One isolated scientific backend per CheckML version.

Each CheckML version is a ROBERT git reference (a release tag such as ``2.2.0``,
or the ``master`` branch for the latest development version). Its backend is
installed once into its own folder (``<env root>/<version>/backend``) and every
evaluation runs ROBERT in a subprocess whose ``PYTHONPATH`` points to the folder
of the version chosen by the user. The web interface itself never imports
ROBERT, so several versions can be served side by side by the same Space.

* Released versions are immutable: they are built on first use (or at startup
  with ``CHECKML_PREBUILD_VERSIONS=1``) and reused while the folder exists. With
  Hugging Face persistent storage (``/data``) they survive restarts.
* ``latest`` follows ROBERT's ``master`` branch and is rebuilt on every startup.
* A version may pin its own dependencies (``requirements`` in
  ``checkml_versions.json``), installed into ``<version>/deps`` so they take
  priority over the packages of the Space image. Without pins, all versions
  share the image's scikit-learn/numpy/pandas.
* Versions are discovered automatically at startup from ``ROBERT_VERSION`` in
  ``robert/_version.py`` (``auto_discover.source = "version_file"``, default):
  every time that number changes on master, the previous version is frozen at
  the last master commit that still had it, and the current number is the
  ``latest`` version. Bumping ``ROBERT_VERSION`` and restarting the Space is
  enough to offer the previous version as a fixed, reproducible one. Release
  tags can be used instead (``"source": "tags"``).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

ROBERT_GIT_URL = os.getenv("CHECKML_ROBERT_GIT_URL", "https://github.com/jvalegre/robert.git")
LATEST_ID = "latest"
BUILTIN_ID = "builtin"
VERSION_FILE = "robert/_version.py"
_SEMVER = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)$")
_VERSION_ASSIGNMENT = re.compile(r"""ROBERT_VERSION\s*=\s*["']([^"']+)["']""")


def read_version_text(text: str) -> str | None:
    """ROBERT_VERSION value of the content of robert/_version.py."""
    match = _VERSION_ASSIGNMENT.search(text or "")
    return match.group(1).strip() if match else None
# a failed build is retried at most this often, so a broken version can't make
# every request wait for a new (and failing) installation
RETRY_AFTER_SECONDS = 120


def version_key(text: str) -> tuple[int, int, int] | None:
    """(major, minor, patch) of a release tag such as '2.2.0' or 'v2.2.0'."""
    match = _SEMVER.match(str(text).strip())
    return tuple(int(part) for part in match.groups()) if match else None


def _installed_robert_version() -> str:
    """ROBERT_VERSION of the ROBERT installed in the current environment, if any."""
    try:
        import importlib.util

        spec = importlib.util.find_spec("robert")
        locations = list(spec.submodule_search_locations or []) if spec else []
        if locations:
            text = (Path(locations[0]) / "_version.py").read_text(encoding="utf-8")
            return read_version_text(text) or ""
    except (ImportError, OSError, UnicodeError, ValueError):
        pass
    return ""


def _safe_folder_name(version_id: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", version_id) or "version"


def default_env_root() -> Path:
    """Persistent storage (/data) when the Space has it, otherwise temporary disk."""
    configured = os.getenv("CHECKML_ENV_ROOT", "").strip()
    if configured:
        return Path(configured)
    data_dir = Path("/data")
    if data_dir.is_dir() and os.access(data_dir, os.W_OK):
        return data_dir / "checkml_envs"
    return Path(tempfile.gettempdir()) / "checkml_envs"


@dataclass
class BackendVersion:
    id: str
    label: str
    ref: str = ""
    requirements: list[str] = field(default_factory=list)
    notes: str = ""
    # branches (latest) are rebuilt on every startup; tags/commits are cached
    immutable: bool = True
    # builtin: the ROBERT installed in the Space image (no extra PYTHONPATH)
    builtin: bool = False
    status: str = "pending"  # pending | building | ready | failed
    revision: str = ""
    robert_version: str = ""  # ROBERT_VERSION of the installed backend
    error: str = ""
    path: Path | None = None
    failed_at: float = 0.0
    lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    @property
    def ready(self) -> bool:
        return self.builtin or self.status == "ready"

    def pythonpath_entries(self) -> list[str]:
        """Folders to put first in the subprocess PYTHONPATH (backend, then pins)."""
        if self.builtin or self.path is None:
            return []
        entries = [self.path / "backend", self.path / "deps"]
        return [str(entry) for entry in entries if entry.is_dir()]

    def describe(self) -> str:
        """Short text for the interface and the logs (version + exact revision)."""
        revision = f" · revision {self.revision[:10]}" if self.revision else ""
        return f"{self.label}{revision}"

    def refresh_label(self) -> None:
        """Show the real number of the moving versions (latest/installed)."""
        if not self.robert_version:
            return
        if self.id == LATEST_ID:
            self.label = f"CheckML {self.robert_version} (latest)"
        elif self.builtin:
            self.label = f"CheckML {self.robert_version} (installed)"


class BackendManager:
    """Registry of CheckML versions and builder of their isolated backends."""

    def __init__(
        self,
        registry_path: Path,
        patch_backend: Callable[[Path], int] | None = None,
        env_root: Path | None = None,
        on_space: bool | None = None,
    ) -> None:
        self.registry_path = Path(registry_path)
        self.patch_backend = patch_backend
        self.env_root = Path(env_root) if env_root is not None else default_env_root()
        self.on_space = bool(os.getenv("SPACE_ID")) if on_space is None else on_space
        self.versions: dict[str, BackendVersion] = {}
        self.default_id = LATEST_ID
        self.discovery_error = ""
        self._load_registry()

    # ------------------------------------------------------------------ registry
    def _read_registry(self) -> dict:
        try:
            payload = json.loads(self.registry_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            payload = {}
        return payload if isinstance(payload, dict) else {}

    def _load_registry(self) -> None:
        payload = self._read_registry()
        auto_update = os.getenv("CHECKML_AUTO_UPDATE_ROBERT", "1") == "1"

        if not self.on_space or not auto_update:
            # local runs (and Spaces with the refresh disabled) use the ROBERT
            # installed in the current Python environment, as before
            label = "Installed version" if not self.on_space else "Installed version (automatic update disabled)"
            self._add(BackendVersion(id=BUILTIN_ID, label=label, builtin=True, immutable=False))
            self.default_id = BUILTIN_ID
            return

        latest_ref = os.getenv("CHECKML_ROBERT_GIT_REF", "").strip() or "master"
        self.latest_ref = latest_ref
        self._add(BackendVersion(
            id=LATEST_ID,
            label="Latest version",
            ref=latest_ref,
            immutable=False,
            notes="Follows ROBERT's master branch and is updated on every restart.",
        ))

        for entry in payload.get("versions", []):
            if not isinstance(entry, dict) or not entry.get("id") or entry.get("id") == LATEST_ID:
                continue
            version_id = str(entry["id"]).strip()
            self._add(BackendVersion(
                id=version_id,
                label=str(entry.get("label") or f"CheckML {version_id}"),
                ref=str(entry.get("ref") or version_id).strip(),
                requirements=[str(req) for req in entry.get("requirements", []) if str(req).strip()],
                notes=str(entry.get("notes") or ""),
                immutable=bool(entry.get("immutable", True)),
            ))

        discovery = payload.get("auto_discover", {})
        if not isinstance(discovery, dict):
            discovery = {}
        if os.getenv("CHECKML_AUTO_DISCOVER_VERSIONS", "1" if discovery.get("enabled", True) else "0") == "1":
            minimum = version_key(os.getenv("CHECKML_MIN_VERSION", str(discovery.get("min_version", "2.2.0")))) or (0, 0, 0)
            excluded = {str(tag) for tag in discovery.get("exclude", [])}
            source = os.getenv("CHECKML_VERSION_SOURCE", str(discovery.get("source", "version_file")))
            found = self._release_tags() if source == "tags" else self._version_file_history(latest_ref)
            for version_text, ref in found:
                key = version_key(version_text)
                if key is None or key < minimum or version_text in excluded:
                    continue
                version_id = version_text.lstrip("v")
                if version_id not in self.versions:
                    self._add(BackendVersion(id=version_id, label=f"CheckML {version_id}", ref=ref))

        default = os.getenv("CHECKML_DEFAULT_VERSION", str(payload.get("default", LATEST_ID))).strip()
        self.default_id = default if default in self.versions else LATEST_ID

    def _add(self, version: BackendVersion) -> None:
        version.path = None if version.builtin else self.env_root / _safe_folder_name(version.id)
        if version.builtin:
            version.robert_version = _installed_robert_version()
            version.refresh_label()
        self.versions[version.id] = version

    def _git(self, arguments: list[str], cwd: Path | None = None, timeout: int | None = None) -> str:
        completed = subprocess.run(
            ["git", *arguments], cwd=cwd, check=True, capture_output=True, text=True,
            timeout=timeout or int(os.getenv("CHECKML_DISCOVERY_TIMEOUT", "120")),
        )
        return completed.stdout

    def _release_tags(self) -> list[tuple[str, str]]:
        """(version, ref) of the release tags of the ROBERT repository (no clone)."""
        try:
            output = self._git(["ls-remote", "--tags", "--refs", ROBERT_GIT_URL])
        except (OSError, subprocess.SubprocessError) as exc:
            self.discovery_error = str(exc)
            return []
        tags = []
        for line in output.splitlines():
            ref = line.split("\t")[-1].strip()
            if ref.startswith("refs/tags/"):
                tag = ref[len("refs/tags/"):]
                tags.append((tag, tag))
        return tags

    def _version_file_history(self, branch: str) -> list[tuple[str, str]]:
        """(version, frozen commit) of every past ROBERT_VERSION of the branch.

        Walks the first-parent history of robert/_version.py: when a commit
        changes the number from A to B, version A is frozen at that commit's
        parent, i.e. the last state of the branch that still was version A. The
        current number is not included (it is the moving "latest" version). The
        clone has no file contents (--filter=blob:none): only the few versions of
        _version.py are downloaded, so it is fast and needs no GitHub API token.
        """
        history = self.env_root / "_robert_history"
        try:
            if (history / ".git").is_dir():
                self._git(["fetch", "--quiet", "--filter=blob:none", "origin", branch], cwd=history)
                tip = "FETCH_HEAD"
            else:
                shutil.rmtree(history, ignore_errors=True)
                history.parent.mkdir(parents=True, exist_ok=True)
                self._git(["clone", "--quiet", "--filter=blob:none", "--no-checkout",
                           "--single-branch", "--branch", branch, ROBERT_GIT_URL, str(history)])
                tip = "HEAD"
            log = self._git(["log", "--first-parent", "--format=%H %P", tip, "--", VERSION_FILE], cwd=history)
            commits = []  # newest first: (commit, first parent, version at that commit)
            for line in log.splitlines():
                parts = line.split()
                if not parts:
                    continue
                content = self._git(["show", f"{parts[0]}:{VERSION_FILE}"], cwd=history)
                commits.append((parts[0], parts[1] if len(parts) > 1 else "", read_version_text(content)))
        except (OSError, subprocess.SubprocessError) as exc:
            self.discovery_error = str(exc)
            return []

        frozen: list[tuple[str, str]] = []
        for (commit, parent, version), (_, _, older_version) in zip(commits, commits[1:]):
            # this commit bumped older_version -> version: older_version ends at the parent
            if version and older_version and version != older_version and parent:
                if older_version not in {item[0] for item in frozen}:
                    frozen.append((older_version, parent))
        return frozen

    # ------------------------------------------------------------- interface
    def ordered(self) -> list[BackendVersion]:
        """Latest/installed first, then releases from newest to oldest."""
        special = [v for v in self.versions.values() if v.id in (LATEST_ID, BUILTIN_ID)]
        releases = [v for v in self.versions.values() if v.id not in (LATEST_ID, BUILTIN_ID)]
        releases.sort(key=lambda v: (version_key(v.id) or (0, 0, 0), v.id), reverse=True)
        return special + releases

    def choices(self) -> list[tuple[str, str]]:
        """(label, id) pairs for a dropdown."""
        return [(version.label, version.id) for version in self.ordered()]

    def get(self, version_id: str | None) -> BackendVersion:
        return self.versions.get(str(version_id or ""), self.versions[self.default_id])

    def subprocess_pythonpath(self, version: BackendVersion, base: str | None = None) -> str:
        """PYTHONPATH for a job: the version's folders before anything else."""
        base = os.environ.get("PYTHONPATH", "") if base is None else base
        entries = version.pythonpath_entries() + [part for part in base.split(os.pathsep) if part]
        # drop duplicates while keeping the order
        return os.pathsep.join(dict.fromkeys(entries))

    # ----------------------------------------------------------------- builds
    def ensure(self, version_id: str | None, log: Callable[[str], None] = print) -> BackendVersion:
        """Return a ready backend, building it first if needed (thread safe)."""
        version = self.get(version_id)
        if version.ready:
            return version
        with version.lock:
            if version.ready:
                return version
            if version.status == "failed" and time.time() - version.failed_at < RETRY_AFTER_SECONDS:
                raise RuntimeError(f"{version.label} could not be installed: {version.error}")
            self._build(version, log)
        if not version.ready:
            raise RuntimeError(f"{version.label} could not be installed: {version.error}")
        return version

    def _pip(self, arguments: list[str], timeout: int) -> str:
        completed = subprocess.run(
            [sys.executable, "-m", "pip", "install", "--disable-pip-version-check",
             "--no-cache-dir", *arguments],
            check=True, capture_output=True, text=True, timeout=timeout,
        )
        return f"{completed.stdout}\n{completed.stderr}"

    def _build(self, version: BackendVersion, log: Callable[[str], None]) -> None:
        assert version.path is not None
        marker = version.path / ".complete.json"
        if version.immutable and marker.is_file():
            try:
                info = json.loads(marker.read_text(encoding="utf-8"))
                if info.get("ref") == version.ref and info.get("requirements", []) == version.requirements:
                    version.revision = str(info.get("revision") or version.ref)
                    version.robert_version = str(info.get("robert_version") or "")
                    version.refresh_label()
                    version.status, version.error = "ready", ""
                    return
            except (OSError, UnicodeError, json.JSONDecodeError):
                pass

        version.status = "building"
        log(f"CheckML: installing {version.label} (ROBERT {version.ref})...")
        partial = version.path.with_name(f"{version.path.name}.partial-{os.getpid()}-{threading.get_ident()}")
        shutil.rmtree(partial, ignore_errors=True)
        try:
            partial.mkdir(parents=True, exist_ok=True)
            timeout = int(os.getenv("CHECKML_ROBERT_UPDATE_TIMEOUT", "300"))
            output = self._pip(
                ["--no-deps", "--target", str(partial / "backend"),
                 f"git+{ROBERT_GIT_URL}@{version.ref}"],
                timeout,
            )
            if version.requirements:
                # pinned scientific stack of this version (with its own dependencies)
                self._pip(["--target", str(partial / "deps"), *version.requirements],
                          int(os.getenv("CHECKML_DEPS_INSTALL_TIMEOUT", "900")))
            if self.patch_backend is not None:
                self.patch_backend(partial / "backend")
            commit = re.search(r"\bcommit\s+([0-9a-f]{7,40})\b", output, re.IGNORECASE)
            version.revision = commit.group(1) if commit else version.ref
            try:
                version.robert_version = read_version_text(
                    (partial / "backend" / VERSION_FILE).read_text(encoding="utf-8")
                ) or ""
            except (OSError, UnicodeError):
                version.robert_version = ""
            version.refresh_label()
            (partial / ".complete.json").write_text(json.dumps({
                "id": version.id, "ref": version.ref, "revision": version.revision,
                "robert_version": version.robert_version,
                "requirements": version.requirements,
                "built_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            }, indent=2), encoding="utf-8")
            shutil.rmtree(version.path, ignore_errors=True)
            partial.rename(version.path)
        except (OSError, subprocess.SubprocessError) as exc:
            shutil.rmtree(partial, ignore_errors=True)
            stderr = getattr(exc, "stderr", "") or ""
            version.status = "failed"
            version.failed_at = time.time()
            version.error = (str(stderr).strip().splitlines() or [str(exc)])[-1]
            log(f"CheckML: {version.label} could not be installed ({version.error}).")
            return
        version.status, version.error = "ready", ""
        log(f"CheckML: {version.describe()} is ready.")

    def prepare_startup(self, log: Callable[[str], None] = print) -> None:
        """Build the default version now and, optionally, every other one in background.

        If the default (latest) version can't be installed (i.e. GitHub is down),
        the Space falls back to the ROBERT of the image, as before.
        """
        default = self.versions.get(self.default_id)
        if default is not None and not default.builtin:
            try:
                self.ensure(default.id, log)
            except RuntimeError as exc:
                log(f"CheckML startup: {exc}. Using the installed version instead.")
                if BUILTIN_ID not in self.versions:
                    self._add(BackendVersion(id=BUILTIN_ID, label="Installed version (fallback)",
                                             builtin=True, immutable=False))
                self.default_id = BUILTIN_ID

        if os.getenv("CHECKML_PREBUILD_VERSIONS", "0") == "1":
            pending = [v.id for v in self.ordered() if not v.ready and v.id != self.default_id]

            def build_all() -> None:
                for version_id in pending:
                    try:
                        self.ensure(version_id, log)
                    except RuntimeError:
                        continue

            threading.Thread(target=build_all, name="checkml-prebuild", daemon=True).start()
