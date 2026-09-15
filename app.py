"""Minimal ROBERT web interface for Hugging Face Spaces."""

from __future__ import annotations

import html
import hashlib
import os
import queue
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Generator
from urllib.parse import quote

import gradio as gr
import numpy as np
import pandas as pd
import plotly.graph_objects as go


APP_TITLE = "CheckML"
JOB_ROOT = Path(tempfile.gettempdir()) / "checkml_jobs"
REPORT_ROOT = Path(tempfile.gettempdir()) / "checkml_reports"
JOB_ROOT.mkdir(parents=True, exist_ok=True)
REPORT_ROOT.mkdir(parents=True, exist_ok=True)
gr.set_static_paths(paths=[REPORT_ROOT])

# Conservative defaults for a public, shared Space. They can be changed in the
# Space Settings by adding variables with these names.
MAX_UPLOAD_MB = int(os.getenv("ROBERT_MAX_UPLOAD_MB", "20"))
MAX_ROWS = int(os.getenv("ROBERT_MAX_ROWS", "2000"))
# CPU Spaces do not impose the short ZeroGPU function limit. A one-hour default
# still protects a public deployment from abandoned or unexpectedly stuck jobs.
TIMEOUT_SECONDS = int(os.getenv("ROBERT_TIMEOUT_SECONDS", "3600"))
CPU_THREADS = max(1, int(os.getenv("ROBERT_CPU_THREADS", "2")))
MAX_CONCURRENT_JOBS = max(1, int(os.getenv("ROBERT_MAX_CONCURRENT_JOBS", "1")))
JOB_TTL_SECONDS = int(os.getenv("ROBERT_JOB_TTL_SECONDS", "21600"))
MAX_LOG_CHARS = 120_000
MAX_GALLERY_IMAGES = 24

REGRESSION_MODELS = ["RF", "GB", "NN", "MVL", "GP", "AdaB"]
CLASSIFICATION_MODELS = ["RF", "GB", "NN", "AdaB"]
REGRESSION_DEFAULT_MODELS = ["RF", "GB", "NN", "MVL"]
CLASSIFICATION_DEFAULT_MODELS = ["RF", "GB", "NN", "AdaB"]
SPLIT_ARGUMENTS = {
    "EVEN": "even",
    "RND": "RND",
    "STRATIFIED": "stratified",
    "KN": "KN",
    "EXTRA_Q1": "extra_q1",
    "EXTRA_Q5": "extra_q5",
}
INTERACTIVE_VIEWS = [
    "Observed vs predicted",
    "Outlier analysis",
    "Williams plot",
]


# ROBERT remains the sole source of the scientific values used by the two
# diagnostic plots.  This tiny runner wraps ROBERT's own plotting functions,
# records the exact arrays they receive, and then lets ROBERT continue normally
# so its PNGs and reports are unchanged.
ROBERT_CAPTURE_RUNNER = r'''from __future__ import annotations

import os
import runpy

import numpy as np
import pandas as pd
import robert.utils as robert_utils


_original_outlier_plot = robert_utils.outlier_plot
_original_applicability_domain_plot = robert_utils.applicability_domain_plot
_original_williams_plot = robert_utils._williams_plot
_williams_context = {}


def _capture_path(path_n_suffix, prefix):
    path_text = str(path_n_suffix)
    return os.path.join(
        os.path.dirname(path_text),
        f"{prefix}_{os.path.basename(path_text)}.csv",
    )


def _capture_outlier_plot(self, Xy_data, path_n_suffix, name_points, graph_style):
    result = _original_outlier_plot(
        self, Xy_data, path_n_suffix, name_points, graph_style
    )
    try:
        # Call ROBERT's own filter: these are exactly the values supplied to
        # the two Matplotlib scatter series in outlier_plot().
        outliers_data, _ = robert_utils.outlier_filter(self, Xy_data, name_points)
        train = np.asarray(outliers_data["train_scaled"], dtype=float)
        test = np.asarray(outliers_data["test_scaled"], dtype=float)
        all_values = np.concatenate([train, test])
        # Mirror outlier_plot()'s own limit selection, including its minimum.
        axis_limit = float(max(train, key=abs))
        if len(test) > 0:
            test_limit = float(max(test, key=abs))
            if test_limit > axis_limit:
                axis_limit = test_limit
        axis_limit = max(2.5, axis_limit + 0.5)
        captured = pd.DataFrame(
            {
                "__row": np.arange(len(all_values), dtype=int),
                "__outlier_set": (["CV"] * len(train)) + (["Test"] * len(test)),
                "__outlier_scaled": all_values,
                "__outlier_t_value": float(self.args.t_value),
                "__outlier_axis_limit": axis_limit,
            }
        )
        captured.to_csv(
            _capture_path(path_n_suffix, "Interactive_outliers"), index=False
        )
    except Exception as exc:
        print(f"ROBERT web capture warning (outliers): {exc}")
    return result


def _capture_applicability_domain(self, model_data, Xy_data, path_n_suffix):
    key = str(path_n_suffix)
    try:
        # Reproduce only ROBERT's stable two-pass row ordering so identifiers
        # can be joined back to the prediction CSV. Predictions and residuals
        # are not recomputed here; they are captured from _williams_plot below.
        X_all = np.concatenate(
            [
                np.asarray(Xy_data["X_train_scaled"]),
                np.asarray(Xy_data["X_test_scaled"]),
            ]
        )
        n_test = max(1, round(len(X_all) * 0.2))

        def leverage(X_ref, X_query):
            inverse = np.linalg.pinv(X_ref.T @ X_ref)
            return np.einsum("ij,jk,ik->i", X_query, inverse, X_query)

        provisional = leverage(X_all, X_all)
        provisional_train = np.argsort(provisional, kind="stable")[:-n_test]
        final_leverage = leverage(X_all[provisional_train], X_all)
        ordered = np.argsort(final_leverage, kind="stable")
        _williams_context[key] = {
            "train_idx": ordered[:-n_test],
            "test_idx": ordered[-n_test:],
        }
    except Exception as exc:
        _williams_context.pop(key, None)
        print(f"ROBERT web capture warning (Williams ordering): {exc}")

    try:
        return _original_applicability_domain_plot(
            self, model_data, Xy_data, path_n_suffix
        )
    finally:
        _williams_context.pop(key, None)


def _capture_williams_plot(
    path_n_suffix,
    leverage_train,
    resid_train,
    leverage_test,
    resid_test,
    h_star,
    print_fun=True,
):
    result = _original_williams_plot(
        path_n_suffix,
        leverage_train,
        resid_train,
        leverage_test,
        resid_test,
        h_star,
        print_fun=print_fun,
    )
    context = _williams_context.get(str(path_n_suffix))
    if context is None or not print_fun:
        return result
    try:
        train_idx = np.asarray(context["train_idx"], dtype=int)
        test_idx = np.asarray(context["test_idx"], dtype=int)
        leverage_values = np.concatenate(
            [np.asarray(leverage_train, dtype=float), np.asarray(leverage_test, dtype=float)]
        )
        residual_values = np.concatenate(
            [np.asarray(resid_train, dtype=float), np.asarray(resid_test, dtype=float)]
        )
        captured = pd.DataFrame(
            {
                "__row": np.concatenate([train_idx, test_idx]),
                "__ad_set": (["Typical 80%"] * len(train_idx))
                + (["High leverage 20%"] * len(test_idx)),
                "__leverage": leverage_values,
                "__std_residual": residual_values,
                "__leverage_threshold": float(h_star),
            }
        )
        captured.to_csv(
            _capture_path(path_n_suffix, "Interactive_williams"), index=False
        )
    except Exception as exc:
        print(f"ROBERT web capture warning (Williams values): {exc}")
    return result


robert_utils.outlier_plot = _capture_outlier_plot
robert_utils.applicability_domain_plot = _capture_applicability_domain
robert_utils._williams_plot = _capture_williams_plot

runpy.run_module("robert", run_name="__main__")
'''


CSS = """
.gradio-container {
    max-width: 1240px !important;
    margin: 0 auto !important;
    padding: 0 1rem !important;
}
.gradio-container::before {
    background:
      radial-gradient(circle at 18% 0%, rgba(79,70,229,.14), transparent 32rem),
      radial-gradient(circle at 88% 18%, rgba(37,99,235,.10), transparent 28rem);
    content: "";
    inset: 0;
    pointer-events: none;
    position: fixed;
    z-index: -1;
}
.hero {
    padding: 2.8rem 1.2rem 1.9rem;
    text-align: center;
}
.hero .eyebrow {
    color: #6366f1;
    font-size: .78rem;
    font-weight: 700;
    letter-spacing: .14em;
    text-transform: uppercase;
}
.hero h1 {
    font-size: clamp(2.8rem, 8vw, 5.2rem);
    line-height: .95;
    margin: .45rem 0 .8rem;
    letter-spacing: -.06em;
}
.hero p {
    color: #64748b;
    font-size: 1.05rem;
    margin: 0 auto;
    max-width: 700px;
}
.hero-flow {
    align-items: center;
    display: flex;
    flex-wrap: wrap;
    gap: .45rem;
    justify-content: center;
    margin-top: 1rem;
}
.hero-flow span {
    background: color-mix(in srgb, var(--block-background-fill) 90%, #4f46e5 10%);
    border: 1px solid color-mix(in srgb, var(--border-color-primary) 75%, #6366f1 25%);
    border-radius: 999px;
    color: var(--body-text-color-subdued);
    font-size: .78rem;
    font-weight: 650;
    padding: .32rem .7rem;
}
.hero-flow i { color: #6366f1; font-style: normal; }
.section-title {
    margin-top: .35rem;
}
.workspace-card, .results-card {
    background: color-mix(in srgb, var(--block-background-fill) 95%, #4f46e5 5%);
    border: 1px solid var(--border-color-primary);
    border-radius: 16px;
    box-shadow: 0 12px 35px rgba(15, 23, 42, .07);
    padding: 1rem 1.05rem .9rem;
}
.config-accordion {
    border-radius: 13px !important;
    border-width: 1px !important;
    box-shadow: 0 5px 16px rgba(15, 23, 42, .10) !important;
    margin-top: .7rem !important;
    overflow: hidden !important;
    transition: border-color .18s ease, box-shadow .18s ease, background .18s ease;
}
.config-accordion .label-wrap,
.config-accordion > button,
.config-accordion > summary {
    font-weight: 750 !important;
    min-height: 48px !important;
    transition: filter .16s ease, background .18s ease !important;
}
.config-accordion .label-wrap:hover,
.config-accordion > button:hover,
.config-accordion > summary:hover {
    filter: brightness(1.16);
}
.optional-accordion {
    background: color-mix(in srgb, var(--block-background-fill) 92%, #7c3aed 8%) !important;
    border-color: color-mix(in srgb, var(--border-color-primary) 50%, #8b5cf6 50%) !important;
    box-shadow: inset 4px 0 0 #8b5cf6, 0 5px 16px rgba(15,23,42,.10) !important;
}
.optional-accordion .label-wrap,
.optional-accordion > button,
.optional-accordion > summary {
    background: color-mix(in srgb, var(--block-background-fill) 82%, #7c3aed 18%) !important;
    color: color-mix(in srgb, var(--body-text-color) 82%, #a78bfa 18%) !important;
}
.validation-accordion {
    background: color-mix(in srgb, var(--block-background-fill) 92%, #0891b2 8%) !important;
    border-color: color-mix(in srgb, var(--border-color-primary) 50%, #06b6d4 50%) !important;
    box-shadow: inset 4px 0 0 #06b6d4, 0 5px 16px rgba(15,23,42,.10) !important;
}
.validation-accordion .label-wrap,
.validation-accordion > button,
.validation-accordion > summary {
    background: color-mix(in srgb, var(--block-background-fill) 82%, #0891b2 18%) !important;
    color: color-mix(in srgb, var(--body-text-color) 82%, #22d3ee 18%) !important;
}
.models-accordion {
    background: color-mix(in srgb, var(--block-background-fill) 92%, #d97706 8%) !important;
    border-color: color-mix(in srgb, var(--border-color-primary) 50%, #f59e0b 50%) !important;
    box-shadow: inset 4px 0 0 #f59e0b, 0 5px 16px rgba(15,23,42,.10) !important;
}
.models-accordion .label-wrap,
.models-accordion > button,
.models-accordion > summary {
    background: color-mix(in srgb, var(--block-background-fill) 82%, #d97706 18%) !important;
    color: color-mix(in srgb, var(--body-text-color) 82%, #fbbf24 18%) !important;
}
.config-accordion:has([aria-expanded="true"]) {
    border-width: 2px !important;
    box-shadow: inset 4px 0 0 currentColor, 0 10px 28px rgba(15,23,42,.18) !important;
}
.config-accordion:has([aria-expanded="true"]) .label-wrap,
.config-accordion:has([aria-expanded="true"]) > button,
.config-accordion:has([aria-expanded="true"]) > summary {
    filter: brightness(1.22);
}
#run-status {
    border-left: 3px solid #6366f1;
    padding: .45rem .8rem;
}
.checkml-dashboard {
    display: grid;
    gap: 1rem;
    margin: .7rem 0 1.1rem;
}
.checkml-summary {
    align-items: stretch;
    display: grid;
    gap: .8rem;
    grid-template-columns: minmax(180px,.65fr) minmax(260px,1.35fr);
}
.score-card, .assessment-card, .test-card, .empty-check-card {
    background: color-mix(in srgb, var(--block-background-fill) 94%, #6366f1 6%);
    border: 1px solid var(--border-color-primary);
    border-radius: 15px;
    padding: 1rem 1.05rem;
}
.score-card { border-top: 5px solid #6366f1; text-align: center; }
.score-card strong { display: block; font-size: clamp(2.4rem,5vw,4rem); line-height: 1; }
.score-card span { color: var(--body-text-color-subdued); font-weight: 700; }
.assessment-card h3, .test-card h4 { margin: 0 0 .4rem; }
.assessment-card p, .test-card p { margin: .2rem 0; }
.test-overview {
    display: grid;
    gap: .75rem;
    grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
}
.test-card { border-left: 5px solid #64748b; }
.test-card.fail { background: color-mix(in srgb, var(--block-background-fill) 88%, #ef4444 12%); border-left-color: #ef4444; }
.test-card.warning { background: color-mix(in srgb, var(--block-background-fill) 89%, #f59e0b 11%); border-left-color: #f59e0b; }
.test-card.pass { background: color-mix(in srgb, var(--block-background-fill) 91%, #10b981 9%); border-left-color: #10b981; }
.test-state { font-size: .76rem; font-weight: 850; letter-spacing: .08em; text-transform: uppercase; }
.fail .test-state { color: #ef4444; }
.warning .test-state { color: #f59e0b; }
.pass .test-state { color: #10b981; }
.warning-list { display: grid; gap: .45rem; margin-top: .7rem; }
.warning-item { border-radius: 9px; padding: .55rem .7rem; }
.warning-item.severe { background: rgba(239,68,68,.13); border: 1px solid rgba(239,68,68,.38); }
.warning-item.moderate { background: rgba(245,158,11,.12); border: 1px solid rgba(245,158,11,.34); }
.model-diagnostic + .model-diagnostic { border-top: 1px solid var(--border-color-primary); margin-top: 1.1rem; padding-top: 1.1rem; }
@media (max-width: 720px) { .checkml-summary { grid-template-columns: 1fr; } }
.interactive-plot { min-height: 520px; }
.distribution-plot { min-height: 300px; }
.structure-frame {
    align-items: center;
    background: #ffffff;
    border-radius: 12px;
    display: flex;
    justify-content: center;
    min-height: 360px;
    overflow: hidden;
    padding: .5rem;
}
.structure-frame img {
    display: block;
    height: auto;
    max-height: 350px;
    max-width: 100%;
    object-fit: contain;
}
.structure-frame [hidden] { display: none !important; }
.structure-placeholder {
    color: #64748b;
    font-size: .9rem;
    padding: 2rem;
    text-align: center;
}
.molecule-card {
    background: color-mix(in srgb, var(--block-background-fill) 94%, #6366f1 6%);
    border: 1px solid var(--border-color-primary);
    border-radius: 14px;
    line-height: 1.5;
    min-height: 112px;
    padding: .85rem 1rem;
}
.molecule-card .mol-id { font-size: 1.02rem; font-weight: 750; }
.molecule-card .mol-meta { color: var(--body-text-color-subdued); font-size: .86rem; }
.molecule-card code { overflow-wrap: anywhere; white-space: normal; }
#run-button {
    background: linear-gradient(90deg, #4f46e5, #2563eb) !important;
    border: 0 !important;
    box-shadow: 0 8px 24px rgba(79,70,229,.24) !important;
}
.footer {
    color: #64748b;
    font-size: .86rem;
    padding: 1.8rem .4rem .6rem;
    text-align: center;
}
"""


# Gradio does not forward Plotly hover events to Python. All information needed
# by the side panel is therefore attached to each point and rendered directly
# in the browser. This avoids a server round trip for every movement.
HOVER_PANEL_JS = r"""
() => {
    if (window.__robertHoverPanelStarted) return [];
    window.__robertHoverPanelStarted = true;

    let pending = null;
    let lastPointKey = null;

    const updatePanel = (point) => {
        const custom = point && point.customdata;
        if (!Array.isArray(custom) || custom.length < 9) return;
        const row = custom[0];
        const source = custom[8];
        const pointKey = `${source}::${row}`;
        if (pointKey === lastPointKey) return;

        const panel = document.querySelector("#hover-detail-panel");
        if (!panel) return;
        const identifier = panel.querySelector('[data-robert="identifier"]');
        const summary = panel.querySelector('[data-robert="summary"]');
        const metrics = panel.querySelector('[data-robert="metrics"]');
        const diagnostics = panel.querySelector('[data-robert="diagnostics"]');
        const image = panel.querySelector('[data-robert="structure"]');
        const placeholder = panel.querySelector('[data-robert="placeholder"]');
        if (!identifier || !summary || !metrics || !diagnostics || !image || !placeholder) return;

        identifier.textContent = String(custom[1] ?? "Datapoint");
        summary.textContent = `Set: ${custom[2] ?? "—"} · Observed: ${custom[6] ?? "—"} · Predicted: ${custom[7] ?? "—"}`;
        metrics.textContent = `Residual: ${custom[4] ?? "—"} · Prediction SD: ${custom[5] ?? "—"}`;
        diagnostics.textContent = `Outlier score: ${custom[11] ?? "—"} SD · AD group: ${custom[12] ?? "—"} · Std. residual: ${custom[9] ?? "—"} · Leverage: ${custom[10] ?? "—"}`;

        const structureUrl = String(custom[3] ?? "");
        if (structureUrl) {
            image.src = structureUrl;
            image.alt = `2D structure of ${custom[1] ?? "datapoint"}`;
            image.hidden = false;
            placeholder.hidden = true;
        } else {
            image.removeAttribute("src");
            image.hidden = true;
            placeholder.hidden = false;
            placeholder.textContent = "No molecular structure is available for this point.";
        }
        lastPointKey = pointKey;
    };

    const queuePoint = (event) => {
        if (!event || !event.points || !event.points.length) return;
        window.clearTimeout(pending);
        pending = window.setTimeout(() => updatePanel(event.points[0]), 45);
    };

    const bindPlots = () => {
        document.querySelectorAll(".interactive-plot .js-plotly-plot").forEach((plot) => {
            if (plot.dataset.robertHoverBound === "true" || typeof plot.on !== "function") {
                return;
            }
            plot.dataset.robertHoverBound = "true";
            plot.on("plotly_hover", queuePoint);
            plot.on("plotly_click", queuePoint);
            plot.on("plotly_unhover", () => window.clearTimeout(pending));
        });
    };

    bindPlots();
    window.setInterval(bindPlots, 500);
    return [];
}
"""


def _empty_column_controls(
) -> tuple[gr.Dropdown, gr.Dropdown, gr.Dropdown, gr.Dropdown, gr.Dropdown]:
    return (
        gr.Dropdown(choices=[], value=None),
        gr.Dropdown(choices=[], value=None),
        gr.Dropdown(choices=[], value=None),
        gr.Dropdown(choices=[], value=[]),
        gr.Dropdown(choices=[], value=[]),
    )


def _read_csv(path: str | Path, *, preview_only: bool = False) -> pd.DataFrame:
    """Read common CSV variants and fail with a concise user-facing message."""
    source = Path(path)
    if not source.is_file():
        raise ValueError("The uploaded file is no longer available.")

    size_mb = source.stat().st_size / (1024 * 1024)
    if size_mb > MAX_UPLOAD_MB:
        raise ValueError(
            f"The file is {size_mb:.1f} MB. The current limit is {MAX_UPLOAD_MB} MB."
        )

    kwargs: dict[str, object] = {
        "sep": None,
        "engine": "python",
        "encoding": "utf-8-sig",
    }
    if preview_only:
        kwargs["nrows"] = 100

    try:
        dataframe = pd.read_csv(source, **kwargs)
    except UnicodeDecodeError:
        kwargs["encoding"] = "latin-1"
        dataframe = pd.read_csv(source, **kwargs)
    except Exception as exc:
        raise ValueError(f"The CSV could not be read: {exc}") from exc

    if dataframe.empty:
        raise ValueError("The CSV is empty.")
    if len(dataframe.columns) < 3:
        raise ValueError(
            "The CSV must contain at least a name/ID column, a target column "
            "and one descriptor column."
        )
    return dataframe


def _guess_column(columns: list[str], candidates: tuple[str, ...]) -> str | None:
    lowered = {column.strip().lower(): column for column in columns}
    for candidate in candidates:
        if candidate in lowered:
            return lowered[candidate]
    return None


def inspect_training_csv(
    csv_path: str | None,
) -> tuple[
    pd.DataFrame,
    gr.Dropdown,
    gr.Dropdown,
    gr.Dropdown,
    gr.Dropdown,
    gr.Dropdown,
    str,
    go.Figure,
]:
    """Preview a dataset, populate selectors and plot the target distribution."""
    if not csv_path:
        target, names, smiles, ignored, discarded = _empty_column_controls()
        return (
            pd.DataFrame(),
            target,
            names,
            smiles,
            ignored,
            discarded,
            "Upload a CSV to begin.",
            _empty_distribution_figure(),
        )

    try:
        dataframe = _read_csv(csv_path)
    except ValueError as exc:
        target, names, smiles, ignored, discarded = _empty_column_controls()
        return (
            pd.DataFrame(),
            target,
            names,
            smiles,
            ignored,
            discarded,
            f"❌ {exc}",
            _empty_distribution_figure("The data distribution is unavailable."),
        )

    columns = [str(column) for column in dataframe.columns]
    names_value = _guess_column(
        columns, ("name", "names", "id", "entry", "code", "compound")
    )
    target_value = _guess_column(
        columns,
        ("target", "target_values", "y", "response", "property", "activity"),
    )
    smiles_value = _guess_column(
        columns,
        ("smiles", "canonical_smiles", "isomeric_smiles", "canonical smiles"),
    )

    if names_value is None:
        names_value = columns[0]
    if target_value is None:
        target_value = next(
            (column for column in columns if column != names_value), columns[0]
        )

    return (
        dataframe.head(100),
        gr.Dropdown(choices=columns, value=target_value),
        gr.Dropdown(choices=columns, value=names_value),
        gr.Dropdown(choices=columns, value=smiles_value),
        gr.Dropdown(choices=columns, value=[]),
        gr.Dropdown(choices=columns, value=[]),
        f"✅ CSV detected: {len(dataframe):,} rows and {len(columns)} columns. "
        f"Showing the first {min(len(dataframe), 100)} rows.",
        _distribution_figure(dataframe, target_value),
    )


def _empty_distribution_figure(
    message: str = "Upload a CSV to see the target distribution.",
) -> go.Figure:
    figure = go.Figure()
    figure.add_annotation(
        text=message,
        x=0.5,
        y=0.5,
        xref="paper",
        yref="paper",
        showarrow=False,
        font={"color": "#94a3b8", "size": 14},
    )
    figure.update_layout(
        height=300,
        margin={"l": 45, "r": 20, "t": 38, "b": 42},
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        xaxis={"visible": False},
        yaxis={"visible": False},
    )
    return figure


def _visible_axis(title: str) -> dict[str, object]:
    """Shared high-contrast Plotly axis styling for the dark/light Space themes."""
    return {
        "title": {"text": title, "font": {"color": "#60a5fa", "size": 14}},
        "tickfont": {"color": "#cbd5e1", "size": 12},
        "gridcolor": "rgba(148,163,184,.28)",
        "linecolor": "rgba(96,165,250,.72)",
        "linewidth": 1.3,
        "mirror": True,
        "ticks": "outside",
        "tickcolor": "#60a5fa",
        "zerolinecolor": "rgba(96,165,250,.45)",
    }


def _distribution_figure(dataframe: pd.DataFrame, target: str | None) -> go.Figure:
    """Create an immediate numeric histogram or categorical count chart."""
    if not target or target not in dataframe.columns:
        return _empty_distribution_figure("Choose a target column to see its distribution.")

    values = dataframe[target]
    non_missing = values.dropna()
    if non_missing.empty:
        return _empty_distribution_figure(f"{target} contains no non-missing values.")

    numeric = pd.to_numeric(non_missing, errors="coerce")
    is_numeric = numeric.notna().mean() >= 0.95 and numeric.nunique() > 8
    figure = go.Figure()

    if is_numeric:
        clean = numeric.dropna()
        bin_count = max(8, min(36, round(len(clean) ** 0.5)))
        figure.add_trace(
            go.Histogram(
                x=clean,
                nbinsx=bin_count,
                marker={
                    "color": "#6366f1",
                    "line": {"color": "#a5b4fc", "width": 1},
                },
                opacity=0.9,
                hovertemplate="Range: %{x}<br>Count: %{y}<extra></extra>",
            )
        )
        xaxis = _visible_axis(str(target))
        yaxis = _visible_axis("Datapoints")
    else:
        counts = non_missing.astype(str).value_counts().head(30)
        figure.add_trace(
            go.Bar(
                x=counts.index.tolist(),
                y=counts.values.tolist(),
                marker={
                    "color": "#06b6d4",
                    "line": {"color": "#67e8f9", "width": 1},
                },
                hovertemplate="Class: %{x}<br>Count: %{y}<extra></extra>",
            )
        )
        xaxis = _visible_axis(str(target))
        yaxis = _visible_axis("Datapoints")
        xaxis["type"] = "category"

    missing = int(values.isna().sum())
    subtitle = f"n = {len(non_missing):,} · missing = {missing:,}"
    figure.update_layout(
        title={
            "text": f"Target distribution · {subtitle}",
            "x": 0.02,
            "font": {"color": "#e2e8f0", "size": 15},
        },
        height=300,
        bargap=0.08,
        margin={"l": 62, "r": 22, "t": 52, "b": 58},
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(30,41,59,.52)",
        showlegend=False,
        hoverlabel={
            "bgcolor": "#0f172a",
            "bordercolor": "#818cf8",
            "font": {"color": "#f8fafc", "size": 13},
        },
        xaxis=xaxis,
        yaxis=yaxis,
    )
    return figure


def update_distribution(csv_path: str | None, target: str | None) -> go.Figure:
    if not csv_path:
        return _empty_distribution_figure()
    try:
        dataframe = _read_csv(csv_path)
    except ValueError as exc:
        return _empty_distribution_figure(str(exc))
    return _distribution_figure(dataframe, target)


def _normalize_csv(source_path: str, destination: Path) -> pd.DataFrame:
    dataframe = _read_csv(source_path)
    if len(dataframe) > MAX_ROWS:
        raise ValueError(
            f"The dataset contains {len(dataframe):,} rows. The public Space is "
            f"limited to {MAX_ROWS:,} rows."
        )
    dataframe.to_csv(destination, index=False)
    return dataframe


def _cleanup_old_jobs() -> None:
    """Remove stale temporary jobs while keeping recent downloads available."""
    cutoff = time.time() - JOB_TTL_SECONDS
    for root in (JOB_ROOT, REPORT_ROOT):
        for item in root.iterdir():
            try:
                if item.stat().st_mtime >= cutoff:
                    continue
                if item.is_dir():
                    shutil.rmtree(item)
                elif item.is_file():
                    item.unlink()
            except OSError:
                # Cleanup must never prevent a new calculation from starting.
                continue


def _terminate_process(process: subprocess.Popen[str]) -> None:
    if process.poll() is not None:
        return
    try:
        os.killpg(process.pid, signal.SIGTERM)
        process.wait(timeout=5)
    except (ProcessLookupError, subprocess.TimeoutExpired):
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


def _build_command(
    training_name: str,
    target: str,
    names: str,
    problem_type: str,
    ignored_columns: list[str] | None,
    discarded_columns: list[str] | None,
    corr_filter_x: bool,
    corr_filter_y: bool,
    auto_fill: bool,
    test_name: str | None,
    split_strategy: str,
    test_set: float,
    auto_test: bool,
    kfold: int,
    repeat_kfolds: int,
    seed: int,
    models: list[str] | None,
    all_models: bool,
    error_type: str,
    init_points: int,
    n_iter: int,
    rfecv_filter: bool,
    pfi_filter: bool,
    pfi_threshold: float,
    pfi_max: int,
) -> list[str]:
    command = [
        sys.executable,
        "-u",
        "-m",
        "robert",
        "--csv_name",
        training_name,
        "--y",
        target,
        "--names",
        names,
    ]

    if problem_type == "Classification":
        command.extend(["--type", "clas"])
    if ignored_columns:
        command.extend(["--ignore", repr(ignored_columns)])
    if discarded_columns:
        command.extend(["--discard", repr(discarded_columns)])
    command.extend(
        [
            "--corr_filter_x",
            str(bool(corr_filter_x)),
            "--corr_filter_y",
            str(bool(corr_filter_y)),
            "--auto_fill",
            str(bool(auto_fill)),
        ]
    )
    if test_name:
        command.extend(["--csv_test", test_name])

    command.extend(
        [
            "--split",
            SPLIT_ARGUMENTS[split_strategy],
            "--test_set",
            str(float(test_set)),
            "--auto_test",
            str(bool(auto_test)),
            "--kfold",
            str(int(kfold)),
            "--repeat_kfolds",
            str(int(repeat_kfolds)),
            "--seed",
            str(int(seed)),
            "--error_type",
            error_type,
            "--init_points",
            str(int(init_points)),
            "--n_iter",
            str(int(n_iter)),
            "--rfecv_filter",
            str(bool(rfecv_filter)),
            "--pfi_filter",
            str(bool(pfi_filter)),
            "--pfi_threshold",
            str(float(pfi_threshold)),
            "--pfi_max",
            str(int(pfi_max)),
        ]
    )
    if models:
        command.extend(["--model", repr(models)])
    command.extend(["--all_models", str(bool(all_models))])
    return command


def _collect_figures(run_directory: Path) -> list[tuple[str, str]]:
    extensions = {".png", ".jpg", ".jpeg"}
    paths = sorted(
        path
        for path in run_directory.rglob("*")
        if path.is_file() and path.suffix.lower() in extensions
    )[:MAX_GALLERY_IMAGES]
    return [(str(path), path.name) for path in paths]


def _collect_reports(run_directory: Path) -> list[Path]:
    """Collect primary PDFs, with recursive discovery as a compatibility fallback."""
    reports = sorted(
        path
        for path in run_directory.iterdir()
        if path.is_file() and path.suffix.lower() == ".pdf"
    )
    if reports:
        return sorted(
            reports,
            key=lambda path: (
                "robert" not in path.name.lower(),
                "report" not in path.name.lower(),
                path.name.lower(),
            ),
        )

    reports = sorted(
        path
        for path in run_directory.rglob("*")
        if path.is_file() and path.suffix.lower() == ".pdf"
    )
    return sorted(
        reports,
        key=lambda path: (
            "robert" not in path.name.lower(),
            "report" not in path.name.lower(),
            path.as_posix().lower(),
        ),
    )


_SCORE_COMPONENT = re.compile(
    r"^\s*(?P<number>\d+(?:[a-z])?\.)\s*"
    r"(?P<title>.+?)\s*\(\s*(?P<earned>-?\d+(?:\.\d+)?)\s*/\s*"
    r"(?P<maximum>-?\d+(?:\.\d+)?)\s*\)\s*$",
    re.IGNORECASE,
)


def _extract_report_text(report_path: Path) -> str:
    """Extract selectable text from a ROBERT PDF without changing the report."""
    try:
        from pypdf import PdfReader

        reader = PdfReader(str(report_path))
        return "\n".join((page.extract_text() or "") for page in reader.pages)
    except Exception:
        return ""


def _clean_report_line(value: str) -> str:
    value = value.replace("\u00a0", " ").replace("◉", "").replace("•", "")
    return re.sub(r"\s+", " ", value).strip(" ·\t")


def _report_label(report_path: Path, text: str) -> str:
    stem = report_path.stem.lower()
    if "no_pfi" in stem or "no-pfi" in stem:
        return "No PFI model"
    if re.search(r"(?:^|[_-])pfi(?:$|[_-])", stem):
        return "PFI model"
    model_match = re.search(r"\bModel\s*=\s*([^\n·]+)", text, re.IGNORECASE)
    if model_match:
        return f"{_clean_report_line(model_match.group(1))} model"
    return report_path.stem.replace("_", " ")


def _next_report_statement(lines: list[str], start: int) -> str:
    """Find the first informative line after a report heading."""
    ignored = (
        "scoring from",
        "pass:",
        "this section",
        "more details",
        "robert report",
        "robert v",
    )
    for raw_line in lines[start : start + 8]:
        line = _clean_report_line(raw_line)
        lower = line.lower()
        if not line or any(lower.startswith(prefix) for prefix in ignored):
            continue
        if _SCORE_COMPONENT.match(line) or lower.startswith("section "):
            break
        return line
    return ""


def _extract_warning_sections(lines: list[str]) -> tuple[list[str], list[str]]:
    severe: list[str] = []
    moderate: list[str] = []
    active: list[str] | None = None
    for raw_line in lines:
        line = _clean_report_line(raw_line)
        lower = line.lower()
        if lower == "severe warnings":
            active = severe
            continue
        if lower == "moderate warnings":
            active = moderate
            continue
        if lower == "overall assessment" or lower.startswith("section "):
            active = None
            continue
        if active is None or not line:
            continue
        if any(
            marker in lower
            for marker in (
                "failing",
                "failed",
                "unclear",
                "warning",
                "uneven",
                "correlat",
                "overfit",
                "underfit",
                "limitation",
                "no severe warnings",
                "no moderate warnings",
            )
        ):
            if line not in active:
                active.append(line)
    return severe, moderate


def _parse_report_diagnostic(report_path: Path) -> dict[str, object]:
    text = _extract_report_text(report_path)
    lines = [line for line in text.splitlines() if _clean_report_line(line)]

    score: float | None = None
    score_matches = re.findall(
        r"\bScore\s*(?:[:=]\s*)?(-?\d+(?:\.\d+)?)\b", text, re.IGNORECASE
    )
    if score_matches:
        score = float(score_matches[0])

    assessment = ""
    for index, raw_line in enumerate(lines):
        if _clean_report_line(raw_line).lower() == "overall assessment":
            assessment = _next_report_statement(lines, index + 1)
            if assessment:
                break

    components: list[dict[str, object]] = []
    for index, raw_line in enumerate(lines):
        line = _clean_report_line(raw_line)
        match = _SCORE_COMPONENT.match(line)
        if match is None:
            continue
        earned = float(match.group("earned"))
        maximum = float(match.group("maximum"))
        if earned >= maximum:
            state = "pass"
        elif maximum <= 0:
            state = "fail" if earned <= -2 else "warning"
        elif earned <= 0:
            state = "fail"
        else:
            state = "warning"
        components.append(
            {
                "number": match.group("number"),
                "title": _clean_report_line(match.group("title")),
                "earned": earned,
                "maximum": maximum,
                "state": state,
                "detail": _next_report_statement(lines, index + 1),
            }
        )

    # PDF extraction can repeat a heading when a page uses a two-column layout.
    unique_components: list[dict[str, object]] = []
    seen_components: set[tuple[object, ...]] = set()
    for component in components:
        key = (
            component["number"],
            component["title"],
            component["earned"],
            component["maximum"],
        )
        if key not in seen_components:
            seen_components.add(key)
            unique_components.append(component)

    severe, moderate = _extract_warning_sections(lines)
    return {
        "label": _report_label(report_path, text),
        "filename": report_path.name,
        "score": score,
        "assessment": assessment,
        "components": unique_components,
        "severe": severe,
        "moderate": moderate,
        "text_available": bool(text.strip()),
    }


def _format_score(value: float | None) -> str:
    if value is None:
        return "—"
    return str(int(value)) if float(value).is_integer() else f"{value:.1f}"


def _diagnostic_dashboard(report_paths: list[Path] | None, state: str = "empty") -> str:
    if not report_paths:
        messages = {
            "running": "ROBERT is checking the model. Scores and failed tests will appear here.",
            "error": "No diagnostic could be generated. Open the live log to see the error.",
            "empty": "Run CheckML to see the ROBERT score and the tests that need attention.",
        }
        return (
            '<div class="checkml-dashboard"><div class="empty-check-card">'
            f"{html.escape(messages.get(state, messages['empty']))}</div></div>"
        )

    model_blocks: list[str] = []
    for report_path in report_paths:
        diagnostic = _parse_report_diagnostic(report_path)
        components = list(diagnostic["components"])
        state_order = {"fail": 0, "warning": 1, "pass": 2}
        components.sort(key=lambda item: state_order[str(item["state"])])
        counts = {
            name: sum(item["state"] == name for item in components)
            for name in ("fail", "warning", "pass")
        }

        component_cards = []
        state_names = {"fail": "Failed", "warning": "Needs attention", "pass": "Passed"}
        state_icons = {"fail": "✕", "warning": "!", "pass": "✓"}
        for item in components:
            component_state = str(item["state"])
            detail = html.escape(str(item["detail"])) if item["detail"] else ""
            detail_html = f"<p>{detail}</p>" if detail else ""
            component_cards.append(
                f'<article class="test-card {component_state}">'
                f'<div class="test-state">{state_icons[component_state]} '
                f'{state_names[component_state]}</div>'
                f'<h4>{html.escape(str(item["number"]))} '
                f'{html.escape(str(item["title"]))}</h4>'
                f'<p><strong>{_format_score(float(item["earned"]))} / '
                f'{_format_score(float(item["maximum"]))} points</strong></p>'
                f'{detail_html}</article>'
            )

        warning_items: list[str] = []
        for warning in diagnostic["severe"]:
            if "no severe warnings" not in str(warning).lower():
                warning_items.append(
                    f'<div class="warning-item severe"><strong>Severe:</strong> '
                    f'{html.escape(str(warning))}</div>'
                )
        for warning in diagnostic["moderate"]:
            if "no moderate warnings" not in str(warning).lower():
                warning_items.append(
                    f'<div class="warning-item moderate"><strong>Warning:</strong> '
                    f'{html.escape(str(warning))}</div>'
                )

        assessment = html.escape(str(diagnostic["assessment"] or "See the detailed ROBERT report."))
        source_note = html.escape(str(diagnostic["filename"]))
        extraction_note = "" if diagnostic["text_available"] else (
            '<p><strong>PDF text could not be extracted.</strong> Use the report below.</p>'
        )
        model_blocks.append(
            '<section class="model-diagnostic">'
            f'<h2>{html.escape(str(diagnostic["label"]))}</h2>'
            '<div class="checkml-summary">'
            '<div class="score-card"><span>ROBERT score</span>'
            f'<strong>{_format_score(diagnostic["score"])}</strong><span>out of 10</span></div>'
            '<div class="assessment-card"><h3>Model assessment</h3>'
            f'<p>{assessment}</p>{extraction_note}'
            f'<p><strong>{counts["fail"]}</strong> failed · '
            f'<strong>{counts["warning"]}</strong> need attention · '
            f'<strong>{counts["pass"]}</strong> passed</p>'
            f'<small>Read directly from {source_note}</small></div></div>'
            + (f'<div class="warning-list">{"".join(warning_items)}</div>' if warning_items else "")
            + (f'<div class="test-overview">{"".join(component_cards)}</div>' if component_cards else "")
            + '</section>'
        )

    return f'<div class="checkml-dashboard">{"".join(model_blocks)}</div>'


def _empty_interactive_figure(message: str = "Interactive results will appear here.") -> go.Figure:
    """Create a branded placeholder instead of an empty plotting canvas."""
    figure = go.Figure()
    figure.add_annotation(
        text=message,
        x=0.5,
        y=0.5,
        xref="paper",
        yref="paper",
        showarrow=False,
        font={"color": "#64748b", "size": 15},
    )
    figure.update_layout(
        height=520,
        margin={"l": 30, "r": 30, "t": 35, "b": 30},
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        xaxis={"visible": False},
        yaxis={"visible": False},
    )
    return figure


def _prediction_store(
    run_directory: Path,
    target: str,
    names: str,
    smiles_column: str | None,
    problem_type: str,
    training_data: pd.DataFrame,
    external_data: pd.DataFrame | None,
) -> dict[str, object]:
    """Collect prediction tables and prepare browser-visible structure images."""
    lookup_frames = [training_data]
    if external_data is not None:
        lookup_frames.append(external_data)

    smiles_lookup: dict[str, str] = {}
    if smiles_column:
        for frame in lookup_frames:
            if names not in frame.columns or smiles_column not in frame.columns:
                continue
            for identifier, smiles in zip(frame[names], frame[smiles_column]):
                if pd.notna(identifier) and pd.notna(smiles):
                    smiles_lookup.setdefault(str(identifier), str(smiles))

    predict_directory = run_directory / "PREDICT"
    candidates = sorted(predict_directory.glob("*.csv"))
    candidates.extend(sorted((predict_directory / "csv_test").glob("*.csv")))
    tables: dict[str, list[dict[str, object]]] = {}
    predicted_column = f"{target}_pred"
    sd_column = f"{target}_pred_sd"
    structure_cache: dict[str, str] = {}
    structure_directory = REPORT_ROOT / run_directory.name / "structures"

    def structure_url(smiles: object) -> str:
        smiles_text = str(smiles or "").strip()
        if not smiles_text:
            return ""
        if smiles_text in structure_cache:
            return structure_cache[smiles_text]
        try:
            from rdkit import Chem
            from rdkit.Chem import Draw

            molecule = Chem.MolFromSmiles(smiles_text)
            if molecule is None:
                structure_cache[smiles_text] = ""
                return ""
            structure_directory.mkdir(parents=True, exist_ok=True)
            digest = hashlib.sha256(smiles_text.encode("utf-8")).hexdigest()[:20]
            image_path = structure_directory / f"{digest}.png"
            if not image_path.is_file():
                image = Draw.MolToImage(molecule, size=(520, 360))
                image.save(image_path, format="PNG")
            url = f"/gradio_api/file={quote(image_path.as_posix(), safe='/')}"
            structure_cache[smiles_text] = url
            return url
        except Exception:
            structure_cache[smiles_text] = ""
            return ""

    for path in candidates:
        try:
            dataframe = pd.read_csv(path)
        except (OSError, ValueError, pd.errors.ParserError):
            continue
        if target not in dataframe.columns or predicted_column not in dataframe.columns:
            continue

        frame = dataframe.copy()
        frame["__id"] = (
            frame[names].astype(str)
            if names in frame.columns
            else pd.Series([f"Point {index + 1}" for index in range(len(frame))])
        )
        if smiles_column and smiles_column in frame.columns:
            frame["__smiles"] = frame[smiles_column].fillna("").astype(str)
        else:
            frame["__smiles"] = frame["__id"].map(smiles_lookup).fillna("")
        frame["__structure_url"] = frame["__smiles"].map(structure_url)
        frame["__set"] = (
            frame["Set"].fillna("Unassigned").astype(str)
            if "Set" in frame.columns
            else "External"
        )
        frame["__actual"] = frame[target]
        frame["__predicted"] = frame[predicted_column]
        frame["__sd"] = frame[sd_column] if sd_column in frame.columns else None
        actual_numeric = pd.to_numeric(frame["__actual"], errors="coerce")
        predicted_numeric = pd.to_numeric(frame["__predicted"], errors="coerce")
        frame["__residual"] = predicted_numeric - actual_numeric
        frame["__row"] = range(len(frame))

        # These values come from the arrays used by ROBERT's own plotting
        # functions.  Missing capture files deliberately produce an unavailable
        # interactive diagnostic instead of substituting a different formula.
        capture_columns = {
            "__outlier_scaled": None,
            "__outlier_t_value": None,
            "__outlier_axis_limit": None,
            "__outlier_set": None,
            "__leverage": None,
            "__std_residual": None,
            "__leverage_threshold": None,
            "__ad_set": None,
        }
        for column, default in capture_columns.items():
            frame[column] = default

        capture_specs = [
            (
                path.with_name(f"Interactive_outliers_{path.stem}.csv"),
                [
                    "__outlier_scaled",
                    "__outlier_t_value",
                    "__outlier_axis_limit",
                    "__outlier_set",
                ],
            ),
            (
                path.with_name(f"Interactive_williams_{path.stem}.csv"),
                [
                    "__leverage",
                    "__std_residual",
                    "__leverage_threshold",
                    "__ad_set",
                ],
            ),
        ]
        for capture_path, capture_names in capture_specs:
            if not capture_path.is_file():
                continue
            try:
                captured = pd.read_csv(capture_path)
                if "__row" not in captured.columns:
                    continue
                captured = captured.drop_duplicates("__row").set_index("__row")
                for column in capture_names:
                    if column in captured.columns:
                        frame[column] = frame["__row"].map(captured[column])
            except (OSError, ValueError, pd.errors.ParserError):
                continue

        columns = [
            "__row",
            "__id",
            "__set",
            "__actual",
            "__predicted",
            "__residual",
            "__outlier_scaled",
            "__outlier_t_value",
            "__outlier_axis_limit",
            "__outlier_set",
            "__std_residual",
            "__leverage",
            "__leverage_threshold",
            "__ad_set",
            "__sd",
            "__structure_url",
        ]
        clean_frame = frame[columns].astype(object).where(pd.notna(frame[columns]), None)
        label = path.relative_to(run_directory).with_suffix("").as_posix()
        tables[label] = clean_frame.to_dict(orient="records")

    return {
        "target": target,
        "problem_type": problem_type,
        "smiles_column": smiles_column or "",
        "run_id": run_directory.name,
        "tables": tables,
    }


def _plot_prediction_source(
    source: str | None,
    store: dict[str, object] | None,
    view: str = "Observed vs predicted",
) -> go.Figure:
    """Build synchronized prediction, outlier and applicability-domain plots."""
    if not source or not store:
        return _empty_interactive_figure()
    tables = store.get("tables", {})
    if not isinstance(tables, dict) or source not in tables:
        return _empty_interactive_figure("No compatible prediction table was found.")

    records = tables[source]
    if not isinstance(records, list) or not records:
        return _empty_interactive_figure("The selected prediction table is empty.")
    dataframe = pd.DataFrame(records)
    target = str(store.get("target", "Target"))
    problem_type = str(store.get("problem_type", "Regression"))
    if view not in INTERACTIVE_VIEWS:
        view = INTERACTIVE_VIEWS[0]
    if problem_type == "Classification" and view != INTERACTIVE_VIEWS[0]:
        return _empty_interactive_figure(
            f"{view} is available for regression models only."
        )
    plot_sets = dataframe["__set"].fillna("Unassigned").astype(str)

    actual_numeric = pd.to_numeric(dataframe["__actual"], errors="coerce")
    predicted_numeric = pd.to_numeric(dataframe["__predicted"], errors="coerce")
    numeric_plot = actual_numeric.notna().all() and predicted_numeric.notna().all()

    customdata = []
    source_key = f"{store.get('run_id', '')}::{source}"
    for record in records:
        residual = record.get("__residual")
        prediction_sd = record.get("__sd")
        standardized_residual = record.get("__std_residual")
        leverage = record.get("__leverage")
        outlier_scaled = record.get("__outlier_scaled")
        customdata.append(
            [
                record.get("__row"),
                record.get("__id", ""),
                record.get("__set", ""),
                record.get("__structure_url", ""),
                "—" if residual is None else f"{float(residual):.4g}",
                "—" if prediction_sd is None else f"{float(prediction_sd):.4g}",
                record.get("__actual", ""),
                record.get("__predicted", ""),
                source_key,
                "—"
                if standardized_residual is None
                else f"{float(standardized_residual):.4g}",
                "—" if leverage is None else f"{float(leverage):.4g}",
                "—" if outlier_scaled is None else f"{float(outlier_scaled):.4g}",
                record.get("__ad_set") or "—",
            ]
        )

    tick_settings: dict[str, object] = {}
    x_range: list[float] | None = None
    y_range: list[float] | None = None
    guide_shapes: list[dict[str, object]] = []
    guide_annotations: list[dict[str, object]] = []

    if view == "Observed vs predicted":
        if numeric_plot:
            x_values = actual_numeric.tolist()
            y_values = predicted_numeric.tolist()
            axis_min = min(x_values + y_values)
            axis_max = max(x_values + y_values)
            padding = max((axis_max - axis_min) * 0.06, 1e-9)
            x_range = [axis_min - padding, axis_max + padding]
            y_range = list(x_range)
            guide_shapes.append(
                {
                    "type": "line",
                    "x0": x_range[0],
                    "x1": x_range[1],
                    "y0": y_range[0],
                    "y1": y_range[1],
                    "line": {"color": "#94a3b8", "dash": "dash", "width": 1.4},
                }
            )
            x_title = f"Observed {target}"
            y_title = f"Predicted {target}"
        else:
            labels = list(
                dict.fromkeys(
                    dataframe["__actual"].astype(str).tolist()
                    + dataframe["__predicted"].astype(str).tolist()
                )
            )
            label_codes = {label: index for index, label in enumerate(labels)}
            offsets = [((index % 7) - 3) * 0.018 for index in range(len(dataframe))]
            x_values = [
                label_codes[str(value)] + offsets[index]
                for index, value in enumerate(dataframe["__actual"])
            ]
            y_values = [
                label_codes[str(value)] - offsets[index]
                for index, value in enumerate(dataframe["__predicted"])
            ]
            x_range = [-0.35, max(len(labels) - 0.65, 0.35)]
            y_range = list(x_range)
            guide_shapes.append(
                {
                    "type": "line",
                    "x0": x_range[0],
                    "x1": x_range[1],
                    "y0": y_range[0],
                    "y1": y_range[1],
                    "line": {"color": "#94a3b8", "dash": "dash", "width": 1.4},
                }
            )
            x_title, y_title = "Observed class", "Predicted class"
            tick_settings = {
                "tickmode": "array",
                "tickvals": list(label_codes.values()),
                "ticktext": labels,
            }
        hover_template = (
            "<b>%{customdata[1]}</b><br>"
            "Set: %{customdata[2]}<br>"
            "Observed: %{customdata[6]}<br>"
            "Predicted: %{customdata[7]}<extra></extra>"
        )
    elif view == "Outlier analysis":
        scaled_errors = pd.to_numeric(
            dataframe["__outlier_scaled"], errors="coerce"
        )
        if scaled_errors.notna().sum() != len(dataframe):
            return _empty_interactive_figure(
                "ROBERT's outlier arrays were not captured for this model."
            )
        x_values = scaled_errors.tolist()
        y_values = scaled_errors.tolist()
        limit_values = pd.to_numeric(
            dataframe["__outlier_axis_limit"], errors="coerce"
        ).dropna()
        threshold_values = pd.to_numeric(
            dataframe["__outlier_t_value"], errors="coerce"
        ).dropna()
        limit = (
            float(limit_values.iloc[0])
            if not limit_values.empty
            else max(2.5, float(scaled_errors.abs().max()) + 0.5)
        )
        threshold = float(threshold_values.iloc[0]) if not threshold_values.empty else 2.0
        x_range = [-limit, limit]
        y_range = [-limit, limit]
        x_title = "SD of the errors"
        y_title = "SD of the errors"
        for lower, upper in ((threshold, limit), (-limit, -threshold)):
            guide_shapes.append(
                {
                    "type": "rect",
                    "x0": lower,
                    "x1": upper,
                    "y0": lower,
                    "y1": upper,
                    "fillcolor": "rgba(148,163,184,.28)",
                    "line": {"width": 0},
                    "layer": "below",
                }
            )
        guide_annotations.append(
            {
                "text": f"ROBERT outlier threshold: ±{threshold:g} SD",
                "x": 0.01,
                "xref": "paper",
                "y": 0.99,
                "yref": "paper",
                "showarrow": False,
                "font": {"color": "#fbbf24", "size": 11},
                "xanchor": "left",
                "yanchor": "top",
            }
        )
        hover_template = (
            "<b>%{customdata[1]}</b><br>"
            "Set: %{customdata[2]}<br>"
            "Error (SD units): %{customdata[11]}<extra></extra>"
        )
    else:
        leverage = pd.to_numeric(dataframe["__leverage"], errors="coerce")
        standardized = pd.to_numeric(dataframe["__std_residual"], errors="coerce")
        if leverage.notna().sum() != len(dataframe) or standardized.notna().sum() != len(dataframe):
            return _empty_interactive_figure(
                "ROBERT's Williams-plot arrays were not captured for this model."
            )
        plot_sets = dataframe["__ad_set"].fillna("Unassigned").astype(str)
        x_values = leverage.tolist()
        y_values = standardized.tolist()
        threshold_values = pd.to_numeric(
            dataframe["__leverage_threshold"], errors="coerce"
        ).dropna()
        leverage_threshold = (
            float(threshold_values.iloc[0]) if not threshold_values.empty else 1.0
        )
        x_max = max(float(leverage.max()), leverage_threshold) * 1.1
        y_limit = max(3.4, float(standardized.abs().max()) * 1.12)
        x_range = [0, x_max]
        y_range = [-y_limit, y_limit]
        x_title = "Leverage (h)"
        y_title = "Standardized residual"
        for boundary in (-3, 3):
            guide_shapes.append(
                {
                    "type": "line",
                    "xref": "paper",
                    "x0": 0,
                    "x1": 1,
                    "y0": boundary,
                    "y1": boundary,
                    "line": {"color": "#ef4444", "dash": "dash", "width": 1.5},
                }
            )
        guide_shapes.append(
            {
                "type": "line",
                "x0": leverage_threshold,
                "x1": leverage_threshold,
                "y0": y_range[0],
                "y1": y_range[1],
                "line": {"color": "#f59e0b", "dash": "dash", "width": 1.5},
            }
        )
        guide_annotations.append(
            {
                "text": f"h* = {leverage_threshold:.3g}",
                "x": leverage_threshold,
                "y": 1,
                "yref": "paper",
                "showarrow": False,
                "font": {"color": "#fbbf24", "size": 11},
                "xshift": 24,
            }
        )
        hover_template = (
            "<b>%{customdata[1]}</b><br>"
            "AD set: %{customdata[12]}<br>"
            "Leverage: %{customdata[10]}<br>"
            "Std. residual: %{customdata[9]}<extra></extra>"
        )

    palette = {
        "CV": "#6366f1",
        "Test": "#06b6d4",
        "External": "#f59e0b",
        "Typical 80%": "#6366f1",
        "High leverage 20%": "#ef4444",
        "Unassigned": "#94a3b8",
    }
    discovered_sets = list(dict.fromkeys(plot_sets.tolist()))
    fallback_colours = ["#8b5cf6", "#14b8a6", "#f97316", "#ec4899"]
    colour_map = {
        set_name: palette.get(set_name, fallback_colours[index % len(fallback_colours)])
        for index, set_name in enumerate(discovered_sets)
    }

    figure = go.Figure()
    figure.add_trace(
        go.Scatter(
            x=x_values,
            y=y_values,
            mode="markers",
            customdata=customdata,
            marker={
                "color": [colour_map[set_name] for set_name in plot_sets],
                "line": {"color": "rgba(255,255,255,.75)", "width": 1},
                "opacity": 0.9,
                "size": 10,
            },
            name="Datapoints",
            hovertemplate=hover_template,
        )
    )
    for set_name in discovered_sets:
        figure.add_trace(
            go.Scatter(
                x=[None],
                y=[None],
                mode="markers",
                marker={"color": colour_map[set_name], "size": 9},
                name=set_name,
                hoverinfo="skip",
            )
        )
    figure.update_layout(
        title={
            "text": f"{view} · {source.replace('PREDICT/', '')}",
            "x": 0.02,
            "font": {"color": "#e2e8f0", "size": 16},
        },
        height=540,
        dragmode="zoom",
        hovermode="closest",
        margin={"l": 70, "r": 25, "t": 65, "b": 65},
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(99,102,241,.035)",
        font={"color": "#cbd5e1"},
        hoverlabel={
            "bgcolor": "#0f172a",
            "bordercolor": "#818cf8",
            "font": {"color": "#f8fafc", "size": 13},
            "align": "left",
        },
        legend={
            "orientation": "h",
            "y": 1.08,
            "x": 1,
            "xanchor": "right",
            "font": {"color": "#cbd5e1"},
        },
        shapes=guide_shapes,
        annotations=guide_annotations,
        uirevision=f"{source}:{view}",
        xaxis={
            **_visible_axis(x_title),
            **({"range": x_range} if x_range is not None else {}),
            **tick_settings,
        },
        yaxis={
            **_visible_axis(y_title),
            **({"range": y_range} if y_range is not None else {}),
            **tick_settings,
        },
    )
    return figure


def _empty_datapoint_panel() -> str:
    return """
    <div class="structure-frame">
      <img data-robert="structure" alt="" hidden>
      <div class="structure-placeholder" data-robert="placeholder">
        Hover over a datapoint to display its molecular structure.
      </div>
    </div>
    <div class="molecule-card">
      <div class="mol-id" data-robert="identifier">Hover over a datapoint</div>
      <div class="mol-meta" data-robert="summary">
        Its observed and predicted values will appear here automatically.
      </div>
      <div class="mol-meta" data-robert="metrics">
        You can also click or tap a point on touch screens.
      </div>
      <div class="mol-meta" data-robert="diagnostics"></div>
    </div>
    """


def _point_choices(
    source: str | None,
    store: dict[str, object] | None,
) -> list[tuple[str, str]]:
    """Build stable, human-readable choices for the molecule inspector."""
    if not source or not store:
        return []
    tables = store.get("tables", {})
    if not isinstance(tables, dict) or source not in tables:
        return []
    records = tables[source]
    if not isinstance(records, list):
        return []

    choices: list[tuple[str, str]] = []
    for row_index, record in enumerate(records):
        identifier = str(record.get("__id", f"Point {row_index + 1}"))
        set_name = str(record.get("__set", ""))
        actual = str(record.get("__actual", "—"))
        predicted = str(record.get("__predicted", "—"))
        label = f"{identifier} · {set_name} · {actual} → {predicted}"
        choices.append((label, str(row_index)))
    return choices


def _datapoint_panel(
    source: str | None,
    store: dict[str, object] | None,
    selected_row: str | int | None,
) -> str:
    """Render the initial panel; later hover updates happen in the browser."""
    if not source or not store:
        return _empty_datapoint_panel()
    tables = store.get("tables", {})
    if not isinstance(tables, dict) or source not in tables:
        return _empty_datapoint_panel()
    records = tables[source]
    if not isinstance(records, list):
        return _empty_datapoint_panel()

    try:
        row_index = int(selected_row) if selected_row is not None else None
    except (TypeError, ValueError):
        row_index = None
    if row_index is None:
        return _empty_datapoint_panel()
    if not 0 <= row_index < len(records):
        return _empty_datapoint_panel()

    record = records[row_index]
    identifier = html.escape(str(record.get("__id", f"Point {row_index + 1}")))
    set_name = html.escape(str(record.get("__set", "")))
    actual = html.escape(str(record.get("__actual", "—")))
    predicted = html.escape(str(record.get("__predicted", "—")))
    residual_value = record.get("__residual")
    residual = "—" if residual_value is None else f"{float(residual_value):.4g}"
    sd_value = record.get("__sd")
    prediction_sd = "—" if sd_value is None else f"{float(sd_value):.4g}"
    standardized_value = record.get("__std_residual")
    standardized = (
        "—" if standardized_value is None else f"{float(standardized_value):.4g}"
    )
    leverage_value = record.get("__leverage")
    leverage = "—" if leverage_value is None else f"{float(leverage_value):.4g}"
    outlier_value = record.get("__outlier_scaled")
    outlier = "—" if outlier_value is None else f"{float(outlier_value):.4g}"
    ad_set = html.escape(str(record.get("__ad_set") or "—"))
    structure_url = html.escape(
        str(record.get("__structure_url", "") or ""), quote=True
    )
    image = (
        f'<img data-robert="structure" src="{structure_url}" '
        f'alt="2D structure of {identifier}">'
        if structure_url
        else '<img data-robert="structure" alt="" hidden>'
    )
    placeholder = (
        '<div class="structure-placeholder" data-robert="placeholder" hidden></div>'
        if structure_url
        else '<div class="structure-placeholder" data-robert="placeholder">'
        'No molecular structure is available for this point.</div>'
    )
    return f"""
    <div class="structure-frame">
      {image}
      {placeholder}
    </div>
    <div class="molecule-card">
      <div class="mol-id" data-robert="identifier">{identifier}</div>
      <div class="mol-meta" data-robert="summary">Set: {set_name} · Observed: {actual} · Predicted: {predicted}</div>
      <div class="mol-meta" data-robert="metrics">Residual: {residual} · Prediction SD: {prediction_sd}</div>
      <div class="mol-meta" data-robert="diagnostics">Outlier score: {outlier} SD · AD group: {ad_set} · Std. residual: {standardized} · Leverage: {leverage}</div>
    </div>
    """


def _reset_interactive_plots(
    source: str | None,
    store: dict[str, object] | None,
) -> tuple[go.Figure, go.Figure, go.Figure, str]:
    choices = _point_choices(source, store)
    first_row = choices[0][1] if choices else ""
    panel = _datapoint_panel(source, store, first_row or None)
    return (
        _plot_prediction_source(source, store, INTERACTIVE_VIEWS[0]),
        _plot_prediction_source(source, store, INTERACTIVE_VIEWS[1]),
        _plot_prediction_source(source, store, INTERACTIVE_VIEWS[2]),
        panel,
    )


def _report_preview_html(report_paths: list[str] | None) -> str:
    if not report_paths:
        return "<p>The PDF preview will appear here when ROBERT finishes.</p>"

    previews = []
    for path in report_paths:
        encoded = quote(Path(path).as_posix(), safe="/")
        url = html.escape(f"/gradio_api/file={encoded}", quote=True)
        name = html.escape(Path(path).name)
        previews.append(
            f"""
            <section style="margin-bottom:1.5rem">
              <div style="display:flex; align-items:center; justify-content:space-between;
                          gap:1rem; margin-bottom:.65rem">
                <strong>{name}</strong>
                <a href="{url}" target="_blank" rel="noopener noreferrer">
                  Open in a new tab
                </a>
              </div>
              <iframe
                src="{url}"
                title="{name}"
                style="width:100%; height:780px; border:1px solid #e2e8f0;
                       border-radius:10px"
              ></iframe>
            </section>
            """
        )
    return "\n".join(previews)


def update_problem_defaults(
    problem_type: str,
) -> tuple[gr.CheckboxGroup, gr.Dropdown, gr.Dropdown]:
    """Use valid ROBERT defaults when switching regression/classification."""
    if problem_type == "Classification":
        return (
            gr.CheckboxGroup(
                choices=CLASSIFICATION_MODELS,
                value=CLASSIFICATION_DEFAULT_MODELS,
            ),
            gr.Dropdown(choices=["mcc", "f1", "acc"], value="mcc"),
            gr.Dropdown(choices=list(SPLIT_ARGUMENTS), value="RND"),
        )
    return (
        gr.CheckboxGroup(
            choices=REGRESSION_MODELS,
            value=REGRESSION_DEFAULT_MODELS,
        ),
        gr.Dropdown(choices=["rmse", "mae", "r2"], value="rmse"),
        gr.Dropdown(choices=list(SPLIT_ARGUMENTS), value="EVEN"),
    )


def run_robert(
    training_csv: str | None,
    target: str | None,
    names: str | None,
    smiles_column: str | None,
    problem_type: str,
    ignored_columns: list[str] | None,
    discarded_columns: list[str] | None,
    corr_filter_x: bool,
    corr_filter_y: bool,
    auto_fill: bool,
    test_csv: str | None,
    split_strategy: str,
    test_set: float,
    auto_test: bool,
    kfold: int,
    repeat_kfolds: int,
    seed: int,
    models: list[str] | None,
    all_models: bool,
    error_type: str,
    init_points: int,
    n_iter: int,
    rfecv_filter: bool,
    pfi_filter: bool,
    pfi_threshold: float,
    pfi_max: int,
) -> Generator[tuple[object, ...], None, None]:
    """Run ROBERT in an isolated directory and stream its console output."""
    process: subprocess.Popen[str] | None = None
    log_lines: list[str] = []

    try:
        if not training_csv:
            raise ValueError("Upload a training CSV before running ROBERT.")
        if not target or not names:
            raise ValueError("Select both the target and name/ID columns.")
        if target == names:
            raise ValueError("Target and name/ID must be different columns.")
        if smiles_column in {target, names}:
            raise ValueError("The SMILES column must differ from target and name/ID.")

        ignored_columns = ignored_columns or []
        discarded_columns = discarded_columns or []
        if smiles_column:
            if smiles_column in discarded_columns:
                raise ValueError(
                    "The selected SMILES column cannot also be discarded. "
                    "It is ignored automatically as a descriptor."
                )
            if smiles_column not in ignored_columns:
                ignored_columns.append(smiles_column)
        forbidden_columns = sorted(
            {target, names}.intersection(ignored_columns + discarded_columns)
        )
        if forbidden_columns:
            raise ValueError(
                "Target and name/ID cannot be ignored or discarded: "
                + ", ".join(forbidden_columns)
            )
        overlap = sorted(set(ignored_columns).intersection(discarded_columns))
        if overlap:
            raise ValueError(
                "A column cannot be both ignored and discarded: " + ", ".join(overlap)
            )

        kfold = int(kfold)
        repeat_kfolds = int(repeat_kfolds)
        seed = int(seed)
        init_points = int(init_points)
        n_iter = int(n_iter)
        pfi_max = int(pfi_max)
        if kfold < 2:
            raise ValueError("CV folds must be at least 2.")
        if repeat_kfolds < 1:
            raise ValueError("CV repetitions must be at least 1.")
        if not 0 <= float(test_set) < 1:
            raise ValueError("Test fraction must be between 0 and 1.")

        valid_models = (
            CLASSIFICATION_MODELS
            if problem_type == "Classification"
            else REGRESSION_MODELS
        )
        invalid_models = sorted(set(models or []).difference(valid_models))
        if invalid_models:
            raise ValueError(
                f"Models not available for {problem_type.lower()}: "
                + ", ".join(invalid_models)
            )

        valid_errors = (
            {"mcc", "f1", "acc"}
            if problem_type == "Classification"
            else {"rmse", "mae", "r2"}
        )
        if error_type not in valid_errors:
            raise ValueError(
                f"The {error_type} objective is not valid for "
                f"{problem_type.lower()}."
            )

        _cleanup_old_jobs()
        run_directory = Path(tempfile.mkdtemp(prefix="job_", dir=JOB_ROOT))
        training_path = run_directory / "training.csv"
        training_data = _normalize_csv(training_csv, training_path)

        required_columns = [target, names]
        if smiles_column:
            required_columns.append(smiles_column)
        missing = [column for column in required_columns if column not in training_data.columns]
        if missing:
            raise ValueError("Columns not found in the CSV: " + ", ".join(missing))

        test_name: str | None = None
        external_data: pd.DataFrame | None = None
        if test_csv:
            test_path = run_directory / "external_test.csv"
            external_data = _normalize_csv(test_csv, test_path)
            test_name = test_path.name

        command = _build_command(
            training_path.name,
            target,
            names,
            problem_type,
            ignored_columns,
            discarded_columns,
            corr_filter_x,
            corr_filter_y,
            auto_fill,
            test_name,
            split_strategy,
            test_set,
            auto_test,
            kfold,
            repeat_kfolds,
            seed,
            models,
            all_models,
            error_type,
            init_points,
            n_iter,
            rfecv_filter,
            pfi_filter,
            pfi_threshold,
            pfi_max,
        )
        runner_path = JOB_ROOT / f"{run_directory.name}_robert_runner.py"
        runner_path.write_text(ROBERT_CAPTURE_RUNNER, encoding="utf-8")
        # Replace ``-m robert`` with the wrapper; all ROBERT CLI arguments and
        # execution behavior remain identical.
        command[2:4] = [str(runner_path)]

        environment = os.environ.copy()
        environment.update(
            {
                "PYTHONUNBUFFERED": "1",
                "MPLBACKEND": "Agg",
                "MPLCONFIGDIR": str(run_directory / ".matplotlib"),
                "OMP_NUM_THREADS": str(CPU_THREADS),
                "OPENBLAS_NUM_THREADS": str(CPU_THREADS),
                "MKL_NUM_THREADS": str(CPU_THREADS),
                "NUMBA_NUM_THREADS": str(CPU_THREADS),
                "NUMEXPR_NUM_THREADS": str(CPU_THREADS),
                "BLIS_NUM_THREADS": str(CPU_THREADS),
                "VECLIB_MAXIMUM_THREADS": str(CPU_THREADS),
                "LOKY_MAX_CPU_COUNT": str(CPU_THREADS),
                "OMP_DYNAMIC": "FALSE",
                "MKL_DYNAMIC": "FALSE",
                "JOBLIB_TEMP_FOLDER": str(run_directory / ".joblib"),
                "QT_QPA_PLATFORM": "offscreen",
            }
        )

        process = subprocess.Popen(
            command,
            cwd=run_directory,
            env=environment,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            start_new_session=True,
        )

        output_queue: queue.Queue[str] = queue.Queue()

        def read_output() -> None:
            assert process is not None and process.stdout is not None
            for output_line in process.stdout:
                output_queue.put(output_line.rstrip())

        reader = threading.Thread(target=read_output, daemon=True)
        reader.start()
        started_at = time.monotonic()
        last_update = 0.0

        log_lines.append("ROBERT calculation started.")
        yield (
            "⏳ ROBERT is running…",
            _diagnostic_dashboard(None, "running"),
            "\n".join(log_lines),
            None,
            None,
            [],
            _report_preview_html(None),
            gr.Dropdown(choices=[], value=None),
            _empty_interactive_figure("ROBERT is running…"),
            _empty_interactive_figure("ROBERT is running…"),
            _empty_interactive_figure("ROBERT is running…"),
            {},
            _empty_datapoint_panel(),
        )

        timed_out = False
        while process.poll() is None or not output_queue.empty():
            received_output = False
            while True:
                try:
                    log_lines.append(output_queue.get_nowait())
                    received_output = True
                except queue.Empty:
                    break

            if time.monotonic() - started_at > TIMEOUT_SECONDS:
                timed_out = True
                _terminate_process(process)
                log_lines.append(
                    f"ERROR: calculation exceeded the configured "
                    f"{TIMEOUT_SECONDS}-second limit."
                )
                break

            now = time.monotonic()
            if received_output and now - last_update >= 0.35:
                visible_log = "\n".join(log_lines)[-MAX_LOG_CHARS:]
                yield (
                    "⏳ ROBERT is running…",
                    _diagnostic_dashboard(None, "running"),
                    visible_log,
                    None,
                    None,
                    [],
                    _report_preview_html(None),
                    gr.Dropdown(choices=[], value=None),
                    _empty_interactive_figure("ROBERT is running…"),
                    _empty_interactive_figure("ROBERT is running…"),
                    _empty_interactive_figure("ROBERT is running…"),
                    {},
                    _empty_datapoint_panel(),
                )
                last_update = now
            time.sleep(0.12)

        reader.join(timeout=1)
        while not output_queue.empty():
            log_lines.append(output_queue.get_nowait())
        try:
            runner_path.unlink()
        except OSError:
            pass

        visible_log = "\n".join(log_lines)[-MAX_LOG_CHARS:]
        if timed_out:
            yield (
                "❌ The calculation timed out.",
                _diagnostic_dashboard(None, "error"),
                visible_log,
                None,
                None,
                [],
                _report_preview_html(None),
                gr.Dropdown(choices=[], value=None),
                _empty_interactive_figure("The calculation timed out."),
                _empty_interactive_figure("The calculation timed out."),
                _empty_interactive_figure("The calculation timed out."),
                {},
                _empty_datapoint_panel(),
            )
            return
        if process.returncode != 0:
            yield (
                f"❌ ROBERT stopped with exit code {process.returncode}.",
                _diagnostic_dashboard(None, "error"),
                visible_log,
                None,
                None,
                [],
                _report_preview_html(None),
                gr.Dropdown(choices=[], value=None),
                _empty_interactive_figure("ROBERT did not finish successfully."),
                _empty_interactive_figure("ROBERT did not finish successfully."),
                _empty_interactive_figure("ROBERT did not finish successfully."),
                {},
                _empty_datapoint_panel(),
            )
            return

        reports = _collect_reports(run_directory)
        report_paths: list[str] = []
        if reports:
            public_report_directory = REPORT_ROOT / run_directory.name
            for source_report in reports:
                relative_path = source_report.relative_to(run_directory)
                public_report = public_report_directory / relative_path
                public_report.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source_report, public_report)
                report_paths.append(str(public_report))
        figures = _collect_figures(run_directory)
        plot_store = _prediction_store(
            run_directory,
            target,
            names,
            smiles_column,
            problem_type,
            training_data,
            external_data,
        )
        # Capture tables are an internal bridge between ROBERT and Plotly, not
        # new ROBERT result files. Keep the downloaded ZIP identical in spirit
        # to a normal ROBERT run.
        for capture_path in run_directory.rglob("Interactive_*.csv"):
            try:
                capture_path.unlink()
            except OSError:
                pass

        archive_base = JOB_ROOT / f"{run_directory.name}_ROBERT_results"
        archive_path = shutil.make_archive(
            str(archive_base), "zip", root_dir=run_directory
        )
        plot_tables = plot_store.get("tables", {})
        plot_choices = list(plot_tables) if isinstance(plot_tables, dict) else []
        selected_plot = plot_choices[0] if plot_choices else None
        if selected_plot:
            interactive_figures = [
                _plot_prediction_source(selected_plot, plot_store, view)
                for view in INTERACTIVE_VIEWS
            ]
        else:
            interactive_figures = [
                _empty_interactive_figure(
                    "No compatible PREDICT CSV was generated for an interactive plot."
                )
                for _ in INTERACTIVE_VIEWS
            ]
        initial_row = "0" if _point_choices(selected_plot, plot_store) else ""
        initial_panel = _datapoint_panel(selected_plot, plot_store, initial_row or None)

        status = "✅ ROBERT finished successfully."
        if report_paths:
            report_word = "report" if len(report_paths) == 1 else "reports"
            status += f" {len(report_paths)} {report_word} detected."
        else:
            status += " No PDF file was found; check the log and ZIP archive."
        yield (
            status,
            _diagnostic_dashboard(reports),
            visible_log,
            report_paths or None,
            archive_path,
            figures,
            _report_preview_html(report_paths),
            gr.Dropdown(choices=plot_choices, value=selected_plot),
            *interactive_figures,
            plot_store,
            initial_panel,
        )

    except Exception as exc:
        log_lines.append(f"ERROR: {exc}")
        yield (
            "❌ The calculation could not be started.",
            _diagnostic_dashboard(None, "error"),
            "\n".join(log_lines),
            None,
            None,
            [],
            _report_preview_html(None),
            gr.Dropdown(choices=[], value=None),
            _empty_interactive_figure("The calculation could not be started."),
            _empty_interactive_figure("The calculation could not be started."),
            _empty_interactive_figure("The calculation could not be started."),
            {},
            _empty_datapoint_panel(),
        )
    finally:
        if process is not None and process.poll() is None:
            _terminate_process(process)


with gr.Blocks(title=APP_TITLE) as demo:
    gr.HTML(
        """
        <div class="hero">
          <div class="eyebrow">Model reliability check powered by ROBERT</div>
          <h1>CheckML</h1>
          <p>
            Check whether a chemical machine-learning model is genuinely reliable.
            See the ROBERT score, failed tests and warnings at a glance.
          </p>
          <div class="hero-flow">
            <span>Upload data</span><i>→</i><span>Build model</span><i>→</i>
            <span>Check reliability</span><i>→</i><span>Find weaknesses</span>
          </div>
        </div>
        """
    )

    with gr.Row(equal_height=False):
        with gr.Column(scale=5, elem_classes="workspace-card"):
            gr.Markdown("### 1 · Dataset", elem_classes="section-title")
            training_file = gr.File(
                label="Training dataset (.csv)",
                file_types=[".csv"],
                type="filepath",
            )
            file_status = gr.Markdown("Upload a CSV to begin.")
            preview = gr.Dataframe(
                label="Dataset preview",
                interactive=False,
                wrap=True,
                max_height=330,
            )
            distribution_plot = gr.Plot(
                value=_empty_distribution_figure(),
                label="Target distribution",
                elem_classes="distribution-plot",
            )

        with gr.Column(scale=4, elem_classes="workspace-card"):
            gr.Markdown("### 2 · Model setup", elem_classes="section-title")
            target_column = gr.Dropdown(label="Target column", choices=[])
            names_column = gr.Dropdown(label="Name / ID column", choices=[])
            smiles_column = gr.Dropdown(
                label="SMILES column (optional)",
                choices=[],
                info=(
                    "Detected automatically when named SMILES. It is excluded from "
                    "the descriptors and used only for interactive structures."
                ),
            )
            problem_type = gr.Radio(
                label="Problem type",
                choices=["Regression", "Classification"],
                value="Regression",
            )

            with gr.Accordion(
                "Optional settings",
                open=False,
                elem_classes=["config-accordion", "optional-accordion"],
            ):
                ignored_columns = gr.Dropdown(
                    label="Columns to ignore during curation",
                    choices=[],
                    multiselect=True,
                    value=[],
                    info="Retained in the curated CSV but not processed as descriptors.",
                )
                discarded_columns = gr.Dropdown(
                    label="Columns to discard",
                    choices=[],
                    multiselect=True,
                    value=[],
                    info="Removed from the curated CSV and from model building.",
                )
                test_file = gr.File(
                    label="External test dataset (.csv)",
                    file_types=[".csv"],
                    type="filepath",
                )
                gr.Markdown("#### Data curation")
                corr_filter_x = gr.Checkbox(
                    label="Remove highly correlated descriptors",
                    value=True,
                    info="ROBERT corr_filter_x (default: enabled).",
                )
                corr_filter_y = gr.Checkbox(
                    label="Remove descriptors weakly correlated with target",
                    value=False,
                    info="ROBERT corr_filter_y; mainly recommended for MVL.",
                )
                auto_fill = gr.Checkbox(
                    label="Impute missing numeric values",
                    value=True,
                    info="ROBERT auto_fill uses its KNN imputation protocol.",
                )
                rfecv_filter = gr.Checkbox(
                    label="Allow automatic RFECV descriptor filtering",
                    value=True,
                    info=(
                        "ROBERT rfecv_filter. Disable it to skip RFECV. When enabled, "
                        "ROBERT applies it only if descriptors exceed one third of the "
                        "datapoints."
                    ),
                )

            with gr.Accordion(
                "Validation & splitting",
                open=False,
                elem_classes=["config-accordion", "validation-accordion"],
            ):
                split_strategy = gr.Dropdown(
                    label="Train/test split",
                    choices=list(SPLIT_ARGUMENTS),
                    value="EVEN",
                    info=(
                        "EVEN balances the response range; EXTRA_Q1 and EXTRA_Q5 "
                        "test extrapolation at the low or high end."
                    ),
                )
                test_set = gr.Slider(
                    label="Test fraction",
                    minimum=0,
                    maximum=0.5,
                    value=0.2,
                    step=0.05,
                )
                auto_test = gr.Checkbox(
                    label="Ensure at least 20% test data",
                    value=True,
                    info="ROBERT's auto_test option.",
                )
                with gr.Row():
                    kfold = gr.Slider(
                        label="CV folds",
                        minimum=2,
                        maximum=10,
                        value=5,
                        step=1,
                    )
                    repeat_kfolds = gr.Slider(
                        label="CV repetitions",
                        minimum=1,
                        maximum=20,
                        value=10,
                        step=1,
                    )
                seed = gr.Number(
                    label="Random seed",
                    value=0,
                    precision=0,
                    minimum=0,
                )

            with gr.Accordion(
                "Models & optimization",
                open=False,
                elem_classes=["config-accordion", "models-accordion"],
            ):
                models = gr.CheckboxGroup(
                    label="Models",
                    choices=REGRESSION_MODELS,
                    value=REGRESSION_DEFAULT_MODELS,
                    info="Leave the recommended selection unless you need a faster run.",
                )
                all_models = gr.Checkbox(
                    label="Create reports for all screened models",
                    value=False,
                    info="ROBERT all_models. Disabled keeps only the normal best-model reports.",
                )
                error_type = gr.Dropdown(
                    label="Optimization metric",
                    choices=["rmse", "mae", "r2"],
                    value="rmse",
                )
                with gr.Row():
                    init_points = gr.Slider(
                        label="Bayesian initial points",
                        minimum=1,
                        maximum=30,
                        value=10,
                        step=1,
                    )
                    n_iter = gr.Slider(
                        label="Bayesian iterations",
                        minimum=1,
                        maximum=50,
                        value=10,
                        step=1,
                    )
                pfi_filter = gr.Checkbox(
                    label="Generate PFI-filtered models",
                    value=True,
                    info=(
                        "ROBERT pfi_filter controls the separate PFI models in GENERATE; "
                        "it is independent of the curation RFECV switch above."
                    ),
                )
                pfi_threshold = gr.Slider(
                    label="PFI threshold",
                    minimum=0,
                    maximum=1,
                    value=0.2,
                    step=0.05,
                    info="Fraction of the model score used as the PFI cutoff.",
                )
                pfi_max = gr.Slider(
                    label="Maximum descriptors after PFI (0 = no maximum)",
                    minimum=0,
                    maximum=100,
                    value=0,
                    step=1,
                )

            with gr.Row():
                run_button = gr.Button(
                    "Check model", variant="primary", elem_id="run-button", scale=3
                )
                stop_button = gr.Button("Stop", variant="stop", scale=1)

    gr.Markdown("### 3 · Model diagnosis", elem_classes="section-title")
    run_status = gr.Markdown("The diagnosis will appear here.", elem_id="run-status")
    diagnostic_panel = gr.HTML(_diagnostic_dashboard(None))
    plot_store = gr.State({})
    with gr.Tabs(elem_classes="results-card"):
        with gr.Tab("Report & downloads"):
            with gr.Row():
                report_file = gr.File(
                    label="ROBERT report(s) (PDF)",
                    file_count="multiple",
                    interactive=False,
                )
                results_archive = gr.File(
                    label="All ROBERT results (ZIP)", interactive=False
                )
        with gr.Tab("PDF preview"):
            report_preview = gr.HTML(_report_preview_html(None))
        with gr.Tab("Figures"):
            figures_gallery = gr.Gallery(
                label="Generated figures",
                columns=3,
                object_fit="contain",
            )
        with gr.Tab("Interactive predictions"):
            gr.Markdown(
                "Hover over a point to update the structure and prediction details "
                "automatically. Click or tap a point to keep using the panel on "
                "touch screens."
            )
            plot_source = gr.Dropdown(
                label="Prediction table / model",
                choices=[],
                value=None,
                interactive=True,
            )
            with gr.Row(equal_height=False):
                with gr.Column(scale=7):
                    with gr.Tabs():
                        with gr.Tab("Observed vs predicted"):
                            observed_plot = gr.Plot(
                                value=_empty_interactive_figure(),
                                label="Observed vs predicted",
                                elem_classes="interactive-plot",
                            )
                        with gr.Tab("Outlier analysis"):
                            outlier_plot = gr.Plot(
                                value=_empty_interactive_figure(),
                                label="Standardized residuals",
                                elem_classes="interactive-plot",
                            )
                        with gr.Tab("Williams plot"):
                            williams_plot = gr.Plot(
                                value=_empty_interactive_figure(),
                                label="Applicability domain",
                                elem_classes="interactive-plot",
                            )
                with gr.Column(scale=3):
                    gr.Markdown("#### Datapoint under cursor")
                    detail_panel = gr.HTML(
                        _empty_datapoint_panel(),
                        elem_id="hover-detail-panel",
                    )
        with gr.Tab("Live log"):
            console = gr.Textbox(
                label="ROBERT output",
                lines=20,
                max_lines=30,
                interactive=False,
            )

    gr.HTML(
        """
        <div class="footer">
          CheckML · powered by ROBERT ·
          <a href="https://github.com/jvalegre/robert/tree/ddg_branch" target="_blank">GitHub</a>
          ·
          <a href="https://robert.readthedocs.io/" target="_blank">Documentation</a>
          <br>Uploaded files and results are temporary. Do not upload confidential data.
        </div>
        """
    )

    training_file.upload(
        fn=inspect_training_csv,
        inputs=training_file,
        outputs=[
            preview,
            target_column,
            names_column,
            smiles_column,
            ignored_columns,
            discarded_columns,
            file_status,
            distribution_plot,
        ],
    )
    training_file.clear(
        fn=inspect_training_csv,
        inputs=training_file,
        outputs=[
            preview,
            target_column,
            names_column,
            smiles_column,
            ignored_columns,
            discarded_columns,
            file_status,
            distribution_plot,
        ],
    )

    target_column.change(
        fn=update_distribution,
        inputs=[training_file, target_column],
        outputs=distribution_plot,
        queue=False,
    )

    problem_type.change(
        fn=update_problem_defaults,
        inputs=problem_type,
        outputs=[models, error_type, split_strategy],
    )

    run_event = run_button.click(
        fn=run_robert,
        inputs=[
            training_file,
            target_column,
            names_column,
            smiles_column,
            problem_type,
            ignored_columns,
            discarded_columns,
            corr_filter_x,
            corr_filter_y,
            auto_fill,
            test_file,
            split_strategy,
            test_set,
            auto_test,
            kfold,
            repeat_kfolds,
            seed,
            models,
            all_models,
            error_type,
            init_points,
            n_iter,
            rfecv_filter,
            pfi_filter,
            pfi_threshold,
            pfi_max,
        ],
        outputs=[
            run_status,
            diagnostic_panel,
            console,
            report_file,
            results_archive,
            figures_gallery,
            report_preview,
            plot_source,
            observed_plot,
            outlier_plot,
            williams_plot,
            plot_store,
            detail_panel,
        ],
        concurrency_limit=MAX_CONCURRENT_JOBS,
        concurrency_id="robert_calculation",
    )
    stop_button.click(fn=None, cancels=[run_event])

    plot_source.change(
        fn=_reset_interactive_plots,
        inputs=[plot_source, plot_store],
        outputs=[observed_plot, outlier_plot, williams_plot, detail_panel],
        queue=False,
    )

    demo.load(fn=None, js=HOVER_PANEL_JS)


if __name__ == "__main__":
    demo.queue(
        default_concurrency_limit=MAX_CONCURRENT_JOBS,
        max_size=max(5, MAX_CONCURRENT_JOBS * 4),
    ).launch(
        theme=gr.themes.Soft(primary_hue="indigo", neutral_hue="slate"),
        css=CSS,
        ssr_mode=False,
    )
