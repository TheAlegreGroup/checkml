"""Describe the exact input snapshot used by one CheckML evaluation."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import html
import json
from pathlib import Path


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


@dataclass(frozen=True)
class EvaluationProvenance:
    dataset_filename: str
    target_column: str
    model: str
    problem_type: str
    checkml_version: str
    entry_count: int
    descriptor_count: int
    started_at_utc: str = field(default_factory=_utc_now)

    def to_dict(self) -> dict:
        return asdict(self)

    def write_json(self, path: Path) -> None:
        path.write_text(json.dumps(self.to_dict(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    def render_html(self) -> str:
        started = datetime.fromisoformat(self.started_at_utc.replace("Z", "+00:00")).astimezone(timezone.utc)
        rows = [
            ("Dataset", html.escape(self.dataset_filename),
             f"{self.entry_count:,} entries · {self.descriptor_count:,} descriptors"),
            ("Target", html.escape(self.target_column), ""),
            ("Model", html.escape(self.model), html.escape(self.problem_type)),
            ("CheckML version", html.escape(self.checkml_version), ""),
            ("Started (UTC)",
             f'<time datetime="{html.escape(self.started_at_utc, quote=True)}">{started:%Y-%m-%d %H:%M:%S}</time>', ""),
        ]
        fields = "".join(
            f'<div><dt>{label}</dt><dd>{value}'
            + (f'<small>{detail}</small>' if detail else "")
            + "</dd></div>"
            for label, value, detail in rows
        )
        return '<section class="evaluation-summary" aria-label="Evaluation details"><dl>' + fields + '</dl></section>'
