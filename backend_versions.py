"""Install and select the ROBERT environment for each published CheckML release."""

from __future__ import annotations

import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import venv
from concurrent.futures import Future
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

_SEMVER = re.compile(r"v?(\d+)\.(\d+)\.(\d+)")
_VERSION_ASSIGNMENT = re.compile(r"""ROBERT_VERSION\s*=\s*["']([^"']+)["']""")
RETRY_AFTER_SECONDS = 120


def version_key(text: str) -> tuple[int, int, int] | None:
    """Return the numeric ordering key for a stable release number."""
    match = _SEMVER.fullmatch(text)
    if match:
        major, minor, patch = (int(part) for part in match.groups())
        return major, minor, patch
    return None


def _installed_robert_version() -> str:
    """Read the version of the ROBERT package visible to this interpreter."""
    spec = importlib.util.find_spec("robert")
    locations = list(spec.submodule_search_locations or []) if spec else []
    if not locations:
        return ""
    try:
        version_file = Path(locations[0]) / "_version.py"
        match = _VERSION_ASSIGNMENT.search(version_file.read_text(encoding="utf-8"))
    except (OSError, UnicodeError):
        return ""
    return match.group(1).strip() if match else ""


def default_env_root() -> Path:
    """Use persistent Space storage when available."""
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
    path: Path
    requirements: list[str] = field(default_factory=list)
    builtin: bool = False
    status: str = "pending"
    error: str = ""
    failed_at: float = 0.0
    lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    @property
    def label(self) -> str:
        return f"CheckML {self.id}"

    @property
    def requirement(self) -> str:
        return f"robert=={self.id}"

    @property
    def ready(self) -> bool:
        return self.builtin or self.status == "ready"

    @property
    def python_executable(self) -> Path:
        if self.builtin:
            return Path(sys.executable)
        executable = "Scripts/python.exe" if os.name == "nt" else "bin/python"
        return self.path / executable

    def describe(self) -> str:
        return self.label


class BackendManager:
    """Route each published version to its own pinned Python environment."""

    def __init__(self, registry_path: Path, env_root: Path | None = None) -> None:
        payload = json.loads(registry_path.read_text(encoding="utf-8"))
        entries = payload["versions"]
        root = (env_root if env_root is not None else default_env_root()).resolve()
        installed = _installed_robert_version()
        self.versions: dict[str, BackendVersion] = {}
        for entry in entries:
            version_id = entry["id"]
            key = version_key(version_id)
            if key is None or version_id != ".".join(map(str, key)) or version_id in self.versions:
                raise ValueError(f"Invalid or duplicate CheckML release: {version_id}")
            requirements = entry.get("requirements", [])
            self.versions[version_id] = BackendVersion(
                id=version_id,
                path=root / version_id / "venv",
                requirements=requirements,
                builtin=version_id == installed and not requirements,
            )
        if not self.versions:
            raise ValueError("Configure at least one CheckML release.")
        self.version_ids = sorted(self.versions, key=version_key, reverse=True)
        self.default_id = self.version_ids[0]
        self._preparations: dict[str, Future[BackendVersion]] = {}
        self._preparation_lock = threading.Lock()

    def get(self, version_id: str | None) -> BackendVersion:
        selected = self.default_id if version_id is None else version_id
        try:
            return self.versions[selected]
        except KeyError:
            raise ValueError(f"CheckML version {selected} is unavailable.") from None

    def ensure(self, version_id: str | None, log: Callable[[str], None] = print) -> BackendVersion:
        """Build the selected environment once, with bounded retries after failure."""
        version = self.get(version_id)
        if version.ready:
            return version
        with version.lock:
            if not version.ready:
                if version.status != "failed" or time.time() - version.failed_at >= RETRY_AFTER_SECONDS:
                    self._build(version, log)
            if not version.ready:
                raise RuntimeError(f"{version.label} could not be installed: {version.error}")
        return version

    def prepare(self, version_id: str, log: Callable[[str], None] = print) -> Future[BackendVersion]:
        """Share one preparation task per release, including cancelled callers."""
        with self._preparation_lock:
            previous = self._preparations.get(version_id)
            if previous is not None and not previous.done():
                return previous
            prepared: Future[BackendVersion] = Future()
            self._preparations[version_id] = prepared

            def run() -> None:
                try:
                    prepared.set_result(self.ensure(version_id, log))
                except Exception as exc:
                    prepared.set_exception(exc)

            threading.Thread(target=run, name=f"checkml-prepare-{version_id}", daemon=True).start()
            return prepared

    def _build(self, version: BackendVersion, log: Callable[[str], None]) -> None:
        marker = version.path / ".checkml-ready.json"
        requirements = [version.requirement, *version.requirements]
        signature = {"python": sys.version, "requirements": requirements}
        try:
            if version.python_executable.is_file() and json.loads(marker.read_text(encoding="utf-8")) == signature:
                version.status = "ready"
                return
        except (OSError, UnicodeError, json.JSONDecodeError):
            pass

        clean_env = os.environ.copy()
        clean_env.pop("PYTHONHOME", None)
        clean_env.pop("PYTHONPATH", None)
        log(f"CheckML: installing {version.requirement} in a dedicated environment.")
        try:
            marker.unlink(missing_ok=True)
            venv.EnvBuilder(with_pip=False, clear=True).create(version.path)
            subprocess.run(
                [sys.executable, "-m", "pip", "--python", str(version.python_executable),
                 "install", "--disable-pip-version-check", *requirements],
                env=clean_env, capture_output=True, text=True, check=True,
                timeout=int(os.getenv("CHECKML_DEPS_INSTALL_TIMEOUT", "900")),
            )
            marker.write_text(json.dumps(signature), encoding="utf-8")
        except (OSError, subprocess.SubprocessError) as exc:
            message = getattr(exc, "stderr", "") or str(exc)
            version.status = "failed"
            version.failed_at = time.time()
            version.error = message.strip().splitlines()[-1] if message.strip() else str(exc)
            log(f"CheckML: installation failed for {version.label} ({version.error}).")
            return
        version.status, version.error = "ready", ""
        log(f"CheckML: {version.label} is ready.")

    def prepare_startup(self, log: Callable[[str], None] = print) -> None:
        """Optionally prepare the published environments in the background."""
        if os.getenv("CHECKML_PREBUILD_VERSIONS", "0") != "1":
            return

        def build_all() -> None:
            for version_id in self.version_ids:
                try:
                    self.ensure(version_id, log)
                except RuntimeError:
                    continue

        threading.Thread(target=build_all, name="checkml-prebuild", daemon=True).start()
