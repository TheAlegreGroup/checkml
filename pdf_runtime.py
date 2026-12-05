"""Find native PDF libraries and verify rendering in the actual worker process."""

from __future__ import annotations

import argparse
from importlib.metadata import version
import json
import os
from pathlib import Path
import subprocess
import sys


PROBE_TEXT = "CheckML PDF rendering check"
PROBE_PREFIX = "CHECKML_PDF_READY "
_DLL_GROUPS = (
    ("gobject-2.0-0.dll", "libgobject-2.0-0.dll"),
    ("pango-1.0-0.dll", "libpango-1.0-0.dll"),
    ("harfbuzz.dll", "libharfbuzz-0.dll"),
    ("fontconfig-1.dll", "libfontconfig-1.dll"),
    ("pangoft2-1.0-0.dll", "libpangoft2-1.0-0.dll"),
)


class PDFRuntimeError(RuntimeError):
    """The process cannot produce the PDF required by a CheckML evaluation."""


def _windows_candidates(environment: dict[str, str]):
    if environment.get("CONDA_PREFIX"):
        yield Path(environment["CONDA_PREFIX"]) / "Library/bin"
    yield Path(sys.prefix) / "Library/bin"
    yield Path("C:/msys64/ucrt64/bin")
    yield Path("C:/msys64/mingw64/bin")
    yield Path(environment.get("ProgramFiles", "C:/Program Files")) / "GTK3-Runtime Win64/bin"
    for distribution in ("miniconda3", "anaconda3", "miniforge3", "mambaforge"):
        root = Path.home() / distribution
        for name in ("checkml", "robert"):
            yield root / "envs" / name / "Library/bin"
        yield root / "Library/bin"


def report_environment(environment: dict[str, str] | None = None) -> dict[str, str]:
    """Configure only this child environment, keeping other Python tools intact.

    Older WeasyPrint/CFFI releases need PATH as well as their documented DLL
    setting to locate Conda's DLL names. Keep each runtime together; do not
    assemble dependencies from unrelated environments or alter the user's PATH.
    """
    result = dict(os.environ if environment is None else environment)
    if sys.platform != "win32":
        return result
    if result.get("WEASYPRINT_DLL_DIRECTORIES", "").strip():
        directories = [Path(value) for value in result["WEASYPRINT_DLL_DIRECTORIES"].split(";") if value.strip()]
        directories = [path for path in directories if path.is_dir()]
    else:
        directories = []
        for path in _windows_candidates(result):
            if all(any((path / name).is_file() for name in names) for names in _DLL_GROUPS):
                directories = [path]
                result["WEASYPRINT_DLL_DIRECTORIES"] = str(path)
                break
    if directories:
        original = result.get("PATH", "").split(";")
        selected = {str(path).casefold().rstrip("\\/") for path in directories}
        result["PATH"] = ";".join([*(str(path) for path in directories),
                                  *(value for value in original if value.casefold().rstrip("\\/") not in selected)])
    return result


def render_probe(output: Path | None = None) -> dict:
    """Render a real page, catching missing native libraries before calculation."""
    try:
        from weasyprint import HTML
        document = HTML(string=f"<html><body><p>{PROBE_TEXT}</p></body></html>").write_pdf()
        if not document.startswith(b"%PDF-") or b"%%EOF" not in document[-1024:]:
            raise ValueError("The renderer did not produce a complete PDF")
        if output is not None:
            output.write_bytes(document)
    except Exception as exc:
        instructions = (
            "Install Pango using the Windows PDF setup in CONTRIBUTING.md, or set "
            "WEASYPRINT_DLL_DIRECTORIES to a working Pango/GTK Library\\bin folder."
            if sys.platform == "win32" else
            "Install the native libraries and fonts listed in packages.txt."
        )
        raise PDFRuntimeError(f"PDF rendering is unavailable. {instructions} Cause: {exc}") from exc
    return {"weasyprint": version("weasyprint"), "bytes": len(document)}


def check_runtime(python: str | Path = sys.executable, *, timeout: float = 30) -> dict:
    """Check in a subprocess so native DLLs do not affect the interface process."""
    try:
        result = subprocess.run(
            [str(python), str(Path(__file__).resolve()), "--check"],
            env=report_environment(), capture_output=True, text=True, timeout=timeout,
            encoding="utf-8", errors="replace",
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise PDFRuntimeError(f"PDF rendering check could not finish: {exc}") from exc
    for line in result.stdout.splitlines():
        if result.returncode == 0 and line.startswith(PROBE_PREFIX):
            return json.loads(line[len(PROBE_PREFIX):])
    detail = next((line for line in reversed(result.stderr.splitlines()) if line.strip()), "No valid PDF was produced")
    raise PDFRuntimeError(f"PDF rendering check failed: {detail}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", required=True)
    parser.add_argument("--output", type=Path)
    arguments = parser.parse_args()
    os.environ.update(report_environment())
    print(PROBE_PREFIX + json.dumps(render_probe(arguments.output)), flush=True)
