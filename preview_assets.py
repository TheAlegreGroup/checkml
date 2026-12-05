"""Bounded, cached rendering of server-registered result previews."""

from __future__ import annotations

import asyncio
from functools import lru_cache
import hashlib
import json
import math
import os
from pathlib import Path
import re
import threading
import time
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, Response
import pymupdf
from starlette.concurrency import run_in_threadpool


class PreviewUnavailable(ValueError):
    pass


def _authorize(request: Request) -> None:
    # Gradio builds authentication inside create_app. Reuse the configured
    # /config login dependency instead of duplicating cookie/auth logic.
    try:
        config = next(route for route in request.app.routes if getattr(route, "path", None) == "/config")
        login = next(dependency for dependency in config.dependant.dependencies if dependency.call.__name__ == "login_check")
        current_user = next(dependency.call for dependency in login.dependencies if dependency.name == "user")
        login.call(user=current_user(request))
    except (AttributeError, StopIteration):
        raise HTTPException(status_code=401, detail="Authentication unavailable.") from None


class PreviewAssets:
    """URLs identify immutable manifests, never client-supplied paths or SMILES."""

    def __init__(self, root: Path, ttl: int, report_root: Path | None = None):
        self.root = root.resolve()
        self.report_root = (report_root or root).resolve()
        self.ttl = ttl
        self._render_lock = threading.RLock()

    @staticmethod
    def _key(spec: dict) -> str:
        return hashlib.sha256(json.dumps(spec, sort_keys=True).encode("utf-8")).hexdigest()

    def _save(self, entries: dict, created: float | None = None) -> str:
        created = time.time() if created is None else created
        if created + self.ttl <= time.time():
            raise PreviewUnavailable("The preview has expired.")
        token = uuid.uuid4().hex
        directory = self.root / ("preview_" + token)
        directory.mkdir(parents=True, exist_ok=False)
        (directory / "manifest.json").write_text(
            json.dumps({"created": created, "entries": entries}), encoding="utf-8",
        )
        # Rendering a later page must not extend the cleanup deadline.
        os.utime(directory, (created, created))
        return token

    @staticmethod
    def _url(token: str, key: str) -> str:
        return f"/checkml-preview/{token}/{key}.png"

    def molecules(self, values) -> dict[str, str]:
        entries, keys = {}, {}
        for value in values:
            smiles = str(value or "").strip()
            if not smiles or len(smiles) > 8192 or smiles in keys:
                continue
            spec = {"kind": "molecule", "smiles": smiles}
            key = self._key(spec)
            entries[key] = spec
            keys[smiles] = key
        if not entries:
            return {}
        token = self._save(entries)
        return {smiles: self._url(token, key) for smiles, key in keys.items()}

    def pdf_pages(self, source: Path, maximum: int) -> tuple[list[dict], int]:
        source = source.resolve()
        if not source.is_relative_to(self.report_root):
            raise PreviewUnavailable("The report is outside the preview directory.")
        stat = source.stat()
        with self._render_lock:
            pages, total, token = self._pdf_catalog(str(source), stat.st_size, stat.st_mtime_ns, maximum)
            directory = self.root / ("preview_" + token)
            if not directory.is_dir() or stat.st_mtime + self.ttl <= time.time():
                raise PreviewUnavailable("The preview has expired.")
            return pages, total

    @staticmethod
    def _scale(rect) -> float:
        # Normal A4 reports retain the previous resolution. Also bound unusual
        # page sizes so a single preview cannot allocate an enormous pixmap.
        if rect.width <= 0 or rect.height <= 0:
            raise PreviewUnavailable("The report page has no area.")
        return min(1.45, 1800 / max(rect.width, rect.height), math.sqrt(2_000_000 / (rect.width * rect.height)))

    @lru_cache(maxsize=32)
    def _pdf_catalog(self, source: str, size: int, modified: int, maximum: int):
        entries, pages = {}, []
        with pymupdf.open(source) as document:
            total = len(document)
            if not total:
                raise PreviewUnavailable("The report has no pages.")
            for index in range(min(total, maximum)):
                rect = document.load_page(index).rect
                scale = self._scale(rect)
                spec = {"kind": "pdf", "source": source, "size": size, "modified": modified, "page": index}
                key = self._key(spec)
                entries[key] = spec
                pages.append({"key": key, "width": math.ceil(rect.width * scale), "height": math.ceil(rect.height * scale)})
        token = self._save(entries, created=min(time.time(), modified / 1e9))
        return [{**page, "url": self._url(token, page["key"])} for page in pages], total, token

    @lru_cache(maxsize=4)
    def _catalog(self, token: str) -> dict:
        return json.loads((self.root / ("preview_" + token) / "manifest.json").read_text(encoding="utf-8"))

    def clear_cache(self) -> None:
        with self._render_lock:
            self._catalog.cache_clear()
            self._pdf_catalog.cache_clear()

    def render(self, token: str, key: str) -> bytes:
        if not re.fullmatch(r"[a-f0-9]{32}", token) or not re.fullmatch(r"[a-f0-9]{64}", key):
            raise PreviewUnavailable("Unknown preview.")
        directory = self.root / ("preview_" + token)
        with self._render_lock:
            try:
                if not directory.is_dir() or directory.is_symlink():
                    raise PreviewUnavailable("Unknown preview.")
                catalog = self._catalog(token)
                if catalog["created"] + self.ttl <= time.time():
                    raise PreviewUnavailable("The preview has expired.")
                spec = catalog["entries"].get(key)
                if not spec:
                    raise PreviewUnavailable("Unknown preview.")
                image = directory / (key + ".png")
                missing = directory / (key + ".missing")
                if image.is_symlink() or missing.exists():
                    raise PreviewUnavailable("The preview is unavailable.")
                if spec["kind"] == "pdf":
                    source = Path(spec["source"]).resolve()
                    stat = source.stat()
                    if not source.is_relative_to(self.report_root) or (stat.st_size, stat.st_mtime_ns) != (spec["size"], spec["modified"]):
                        raise PreviewUnavailable("The report has changed or expired.")
                if not image.is_file():
                    temporary = directory / (uuid.uuid4().hex + ".png")
                    try:
                        self._draw(spec, temporary)
                        temporary.replace(image)
                    except Exception:
                        missing.touch()
                        raise PreviewUnavailable("The preview is unavailable.") from None
                    finally:
                        temporary.unlink(missing_ok=True)
                        if directory.is_dir():
                            os.utime(directory, (catalog["created"], catalog["created"]))
                return image.read_bytes()
            except (OSError, KeyError, ValueError) as exc:
                raise PreviewUnavailable("The preview is unavailable or has expired.") from exc

    def _draw(self, spec: dict, destination: Path) -> None:
        if spec["kind"] == "molecule":
            from rdkit import Chem, rdBase
            from rdkit.Chem import Draw

            with rdBase.BlockLogs():
                molecule = Chem.MolFromSmiles(spec["smiles"])
            if molecule is None or molecule.GetNumAtoms() > 2048:
                raise PreviewUnavailable("The molecular structure is unavailable.")
            Draw.MolToImage(molecule, size=(520, 360)).save(destination, format="PNG")
        elif spec["kind"] == "pdf":
            with pymupdf.open(spec["source"]) as document:
                page = document.load_page(spec["page"])
                scale = self._scale(page.rect)
                page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False).save(str(destination))
        else:
            raise PreviewUnavailable("Unknown preview.")

    def routes(self) -> list:
        router = APIRouter(dependencies=[Depends(_authorize)])
        slots = asyncio.Semaphore(2)

        @router.get("/checkml-preview/{token}/{key}.png", include_in_schema=False)
        async def preview(token: str, key: str, request: Request):
            # Queued image requests wait asynchronously instead of occupying all
            # of the threads used for validation and other Gradio callbacks.
            async with slots:
                if await request.is_disconnected():
                    return Response(status_code=499)
                try:
                    content = await run_in_threadpool(self.render, token, key)
                except PreviewUnavailable:
                    return Response("Preview unavailable or expired.", status_code=404, media_type="text/plain")
            return Response(content, media_type="image/png", headers={"Cache-Control": "private, max-age=300"})

        return router.routes
