"""Minimal ROBERT web interface for Hugging Face Spaces."""

from __future__ import annotations

import base64
import html
import hashlib
import importlib.util
import inspect
import json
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


def _is_inside_git_checkout(path: Path) -> bool:
    return any((parent / ".git").exists() for parent in (path, *path.parents))


def _patch_backend_report_wording(package_root: Path) -> int:
    """Align the generated report heading with CheckML's terminology.

    Only rewrites backend copies installed for the Space, never a source
    checkout (i.e. a developer's ROBERT repository found through PYTHONPATH).
    """
    if _is_inside_git_checkout(Path(package_root).resolve()):
        return 0
    changed_files = 0
    pattern = re.compile(r"Boundary robustness(?!\s*\()", re.IGNORECASE)
    for source_path in package_root.rglob("*.py"):
        try:
            original = source_path.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            continue
        updated = pattern.sub("Boundary robustness (extrapolation)", original)
        if updated == original:
            continue
        source_path.write_text(updated, encoding="utf-8")
        changed_files += 1
    return changed_files


def _patch_build_backend_wording() -> int:
    """Apply the same wording adjustment to the build-time fallback package.

    Only on the Space: a local run must not modify the developer's installation.
    """
    if not os.getenv("SPACE_ID"):
        return 0
    try:
        spec = importlib.util.find_spec("robert")
        locations = list(spec.submodule_search_locations or []) if spec else []
        if not locations:
            return 0
        return _patch_backend_report_wording(Path(locations[0]))
    except (ImportError, OSError, AttributeError):
        return 0


from backend_versions import BackendManager  # noqa: E402  (needs the helpers above)


def _startup_log(message: str) -> None:
    print(message, flush=True)


# One isolated scientific backend per CheckML version (see backend_versions.py
# and checkml_versions.json). The interface never imports ROBERT: every job runs
# it in a subprocess whose PYTHONPATH points to the version chosen by the user.
# "latest" follows ROBERT's master branch and is reinstalled on every restart
# (a normal Hugging Face restart reuses the container image, so the VCS
# dependency of requirements.txt alone would keep an old copy); releases are
# installed once, on first use. If GitHub can't be reached at startup, the
# version installed in the image is used instead, as before.
BACKENDS = BackendManager(
    Path(__file__).resolve().parent / "checkml_versions.json",
    patch_backend=_patch_backend_report_wording,
)
BACKENDS.prepare_startup(_startup_log)
if BACKENDS.get(BACKENDS.default_id).builtin:
    _patch_build_backend_wording()
ROBERT_RUNTIME_REVISION = BACKENDS.get(BACKENDS.default_id).describe()
_startup_log(f"CheckML startup: default version {ROBERT_RUNTIME_REVISION}.")

import gradio as gr
import pymupdf
import numpy as np
import pandas as pd
import plotly.graph_objects as go
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import simpleSplit
from reportlab.pdfgen import canvas


# PyMuPDF renamed its public import from ``fitz`` to ``pymupdf``. Keep the
# short internal alias without triggering the deprecated-import warning.
fitz = pymupdf


APP_TITLE = "CheckML"
APP_ROOT = Path(__file__).resolve().parent
LOGO_PATH = APP_ROOT / "Logo_init.png"
JOB_ROOT = Path(tempfile.gettempdir()) / "checkml_jobs"
REPORT_ROOT = Path(tempfile.gettempdir()) / "checkml_reports"
JOB_ROOT.mkdir(parents=True, exist_ok=True)
REPORT_ROOT.mkdir(parents=True, exist_ok=True)
gr.set_static_paths(paths=[REPORT_ROOT, LOGO_PATH])

# Conservative defaults for a public, shared Space. They can be changed in the
# Space Settings by adding variables with these names.
MAX_UPLOAD_MB = int(os.getenv("ROBERT_MAX_UPLOAD_MB", "100"))
MAX_ROWS = int(os.getenv("ROBERT_MAX_ROWS", "10000"))
MAX_DESCRIPTORS = int(os.getenv("CHECKML_MAX_DESCRIPTORS", "300"))
# CPU Spaces do not impose the short ZeroGPU function limit. A one-hour default
# still protects a public deployment from abandoned or unexpectedly stuck jobs.
TIMEOUT_SECONDS = int(os.getenv("ROBERT_TIMEOUT_SECONDS", "3600"))
# Give each public CheckML evaluation one CPU. The queue can then use every
# vCPU available to the Space (eight simultaneous users on an 8-vCPU Space),
# rather than giving a few threads to one user and leaving the rest idle.
# Explicit Space variables remain available but cannot exceed the hardware.
def _detect_available_cpus() -> int:
    """Return the vCPUs this container may use, not the host's core count.

    On Hugging Face (and Docker in general) ``os.cpu_count()`` reports every
    core of the host machine, while the Space is throttled to its hardware tier
    through a cgroup CPU quota. Reading that quota keeps the job concurrency
    equal to the vCPUs actually purchased (e.g. 8 on an 8-vCPU Space).
    """
    counts: list[int] = []
    try:
        counts.append(len(os.sched_getaffinity(0)))
    except (AttributeError, OSError):
        pass
    quota_files = (
        ("/sys/fs/cgroup/cpu.max", None),  # cgroup v2: "<quota> <period>"
        (
            "/sys/fs/cgroup/cpu/cpu.cfs_quota_us",
            "/sys/fs/cgroup/cpu/cpu.cfs_period_us",
        ),  # cgroup v1
    )
    for quota_path, period_path in quota_files:
        try:
            if period_path is None:
                quota, period = Path(quota_path).read_text().split()[:2]
            else:
                quota = Path(quota_path).read_text().strip()
                period = Path(period_path).read_text().strip()
            if quota != "max" and int(quota) > 0 and int(period) > 0:
                counts.append(max(1, int(quota) // int(period)))
                break
        except (OSError, ValueError):
            continue
    counts.append(os.cpu_count() or 1)
    return max(1, min(counts))


AVAILABLE_CPU_COUNT = _detect_available_cpus()
CPU_THREADS = min(
    AVAILABLE_CPU_COUNT, max(1, int(os.getenv("ROBERT_CPU_THREADS", "1")))
)
MAX_CONCURRENT_JOBS = min(
    AVAILABLE_CPU_COUNT,
    max(
        1,
        int(os.getenv("ROBERT_MAX_CONCURRENT_JOBS", str(AVAILABLE_CPU_COUNT))),
    ),
)
JOB_TTL_SECONDS = int(os.getenv("ROBERT_JOB_TTL_SECONDS", "21600"))
MAX_LIVE_LOG_CHARS = int(os.getenv("CHECKML_MAX_LIVE_LOG_CHARS", "12000"))
MAX_LIVE_LOG_LINES = int(os.getenv("CHECKML_MAX_LIVE_LOG_LINES", "180"))
LIVE_LOG_POLL_SECONDS = float(os.getenv("CHECKML_LIVE_LOG_POLL_SECONDS", "1.0"))
MAX_GALLERY_IMAGES = 24
MAX_PDF_PREVIEW_PAGES = 40

MODEL_SOURCE_DEFAULT = "Default (multivariate linear model, MVL)"
MODEL_SOURCE_PICKER = "Pick a scikit-learn model"
MODEL_SOURCE_CSV = "From a hyperparameters CSV (param,value)"
MODEL_SOURCE_FILE = "From a saved model file (joblib/pickle)"
EASYROB_DOWNLOAD_URL = "https://github.com/MiguelMartzFdez/easyROB/releases/latest"
# Loading pickle/joblib supplied by anonymous users can execute arbitrary code.
# Keep the easyROB option available for private/trusted deployments only.
ALLOW_PICKLE_MODELS = os.getenv("CHECKML_ALLOW_PICKLE_MODELS", "0") == "1"
MODEL_SOURCE_CHOICES = [
    MODEL_SOURCE_DEFAULT,
    MODEL_SOURCE_PICKER,
    MODEL_SOURCE_CSV,
]
if ALLOW_PICKLE_MODELS:
    MODEL_SOURCE_CHOICES.append(MODEL_SOURCE_FILE)
INTERACTIVE_VIEWS = [
    "Observed vs predicted",
    "Outlier analysis",
    "Williams plot",
]
CHECKML_STAGES = ("INPUT CHECK", "CHECKML", "REPORT")


# ROBERT remains the sole source of the scientific values used by the two
# diagnostic plots.  This tiny runner wraps ROBERT's own plotting functions,
# records the exact arrays they receive, and then lets ROBERT continue normally
# so its PNGs and reports are unchanged.
ROBERT_CAPTURE_RUNNER = r'''from __future__ import annotations

import json
import os
import runpy
import inspect
import sys
import importlib

import numpy as np
import pandas as pd

# CheckML was renamed from ROBERT in current development builds. Support both
# module names so the instrumentation always patches the package that is
# actually launched by the Space.
try:
    robert_utils = importlib.import_module("CheckML.utils")
    _backend_module = "CheckML"
except ModuleNotFoundError:
    robert_utils = importlib.import_module("robert.utils")
    _backend_module = "robert"


_original_outlier_plot = robert_utils.outlier_plot
_original_applicability_domain_plot = robert_utils.applicability_domain_plot
_original_williams_plot = robert_utils._williams_plot
_williams_context = {}
_warning_summary = {"severe": [], "moderate": []}


# Hyperparameters are loaded from CSV by ROBERT. Its generic dictionary parser
# turns dictionary keys into strings, while scikit-learn's class_weight needs
# the same numeric labels as the internally encoded 0/1 target. Restore only
# numeric class_weight keys, leaving non-numeric labels and every other
# hyperparameter untouched.
_original_dict_formating = robert_utils.dict_formating


def _numeric_class_label(value):
    if not isinstance(value, str):
        return value
    cleaned = value.strip()
    try:
        numeric = float(cleaned)
    except ValueError:
        return value
    if not np.isfinite(numeric):
        return value
    return int(numeric) if numeric.is_integer() else numeric


def _restore_class_weight_keys(params):
    formatted = _original_dict_formating(params)
    target = formatted if isinstance(formatted, dict) else params
    if not isinstance(target, dict):
        return formatted
    weights = target.get("class_weight")
    if isinstance(weights, dict):
        target["class_weight"] = {
            _numeric_class_label(key): value for key, value in weights.items()
        }
    return formatted


robert_utils.dict_formating = _restore_class_weight_keys


def _warning_strings(value):
    """Extract plain warning text without serializing arbitrary objects."""
    if isinstance(value, str):
        text = value.strip()
        if text.lower() in {"severe", "moderate", "warning", "warnings"}:
            return []
        # Colour codes (e.g. "#c56666") are styling, never warning text.
        if text.startswith("#"):
            return []
        return [text] if len(text) > 4 else []
    if isinstance(value, (list, tuple, set)):
        strings = []
        for item in value:
            strings.extend(_warning_strings(item))
        return strings
    return []


def _remember_warnings(severity, value):
    if severity not in _warning_summary:
        return
    for warning in _warning_strings(value):
        if warning not in _warning_summary[severity]:
            _warning_summary[severity].append(warning)


def _capture_warning_locals(frame, event, return_value):
    """Capture ROBERT's complete report-summary lists before PDF truncation.

    The PDF renderer may replace the final summary entry with an ellipsis when
    space is tight. At function return, the original severe/moderate warning
    lists are still present in the report builder's local variables.
    """
    try:
        if event != "return":
            return
        filename = str(frame.f_code.co_filename).replace("\\", "/").lower()
        if "/robert/" not in filename and "/checkml/" not in filename:
            return

        candidates = list(frame.f_locals.items())
        owner = frame.f_locals.get("self")
        owner_state = getattr(owner, "__dict__", None) if owner is not None else None
        if isinstance(owner_state, dict):
            candidates.extend(owner_state.items())
        if "warn" in frame.f_code.co_name.lower():
            candidates.append(("warning_return", return_value))
        for variable_name, value in candidates:
            name = str(variable_name).lower()
            if "warn" not in name:
                continue
            # The report's SUMMARY_WARNING_STYLES maps "severe"/"moderate" to
            # colour codes; style/colour tables are not warning lists.
            if any(word in name for word in ("style", "color", "colour")):
                continue
            if "severe" in name:
                _remember_warnings("severe", value)
            elif "moderate" in name:
                _remember_warnings("moderate", value)
            elif isinstance(value, dict):
                for key, nested_value in value.items():
                    key_name = str(key).lower()
                    if "severe" in key_name:
                        _remember_warnings("severe", nested_value)
                    elif "moderate" in key_name:
                        _remember_warnings("moderate", nested_value)
    except Exception:
        return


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
        print(f"CheckML capture warning (outliers): {exc}")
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
        n_test = max(4, round(len(X_all) * 0.2))
        if n_test >= len(X_all):
            raise ValueError("not enough datapoints for the Williams split")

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
        print(f"CheckML capture warning (Williams ordering): {exc}")

    try:
        return _original_applicability_domain_plot(
            self, model_data, Xy_data, path_n_suffix
        )
    finally:
        _williams_context.pop(key, None)


def _capture_williams_plot(*args, **kwargs):
    # Forward the call untouched. CheckML/ROBERT may add plotting arguments in
    # development versions; a flexible wrapper must never break the run.
    result = _original_williams_plot(*args, **kwargs)

    try:
        bound = inspect.signature(_original_williams_plot).bind_partial(
            *args, **kwargs
        )
        bound.apply_defaults()
        values = bound.arguments
    except (TypeError, ValueError):
        values = {}

    def captured_argument(names, position, default=None):
        for name in names:
            if name in values:
                return values[name]
        if position < len(args):
            return args[position]
        return default

    path_n_suffix = captured_argument(
        ("path_n_suffix", "path_suffix", "output_path"), 0
    )
    leverage_train = captured_argument(
        ("leverage_train", "train_leverage"), 1
    )
    resid_train = captured_argument(
        ("resid_train", "residuals_train", "train_residuals"), 2
    )
    leverage_test = captured_argument(
        ("leverage_test", "test_leverage"), 3
    )
    resid_test = captured_argument(
        ("resid_test", "residuals_test", "test_residuals"), 4
    )
    h_star = captured_argument(
        ("h_star", "leverage_threshold", "h_threshold"), 5
    )
    print_fun = bool(captured_argument(("print_fun",), 6, True))

    context = _williams_context.get(str(path_n_suffix))
    if context is None or not print_fun:
        return result
    try:
        if any(
            value is None
            for value in (
                leverage_train,
                resid_train,
                leverage_test,
                resid_test,
                h_star,
            )
        ):
            raise ValueError(
                "the updated Williams-plot arguments could not be identified"
            )
        train_idx = np.asarray(context["train_idx"], dtype=int)
        test_idx = np.asarray(context["test_idx"], dtype=int)
        if (
            len(train_idx) != len(leverage_train)
            or len(test_idx) != len(leverage_test)
            or len(train_idx) != len(resid_train)
            or len(test_idx) != len(resid_test)
        ):
            raise ValueError(
                "Williams split differs from the report; interactive data "
                "were not exported to avoid assigning points to incorrect groups"
            )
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
        print(f"CheckML capture warning (Williams values): {exc}")
    return result


robert_utils.outlier_plot = _capture_outlier_plot
robert_utils.applicability_domain_plot = _capture_applicability_domain
robert_utils._williams_plot = _capture_williams_plot

# The web preflight asks the user to confirm binary-target regression. Respect
# that explicit choice instead of running ROBERT's automatic class conversion.
_original_check_clas_problem = robert_utils.check_clas_problem

def _respect_requested_problem_type(owner, dataframe, *args, **kwargs):
    if os.environ.get("CHECKML_REQUESTED_TYPE") == "reg":
        if owner.args.type != "reg":
            raise ValueError("Backend problem type differs from the requested regression type.")
        return owner
    return _original_check_clas_problem(owner, dataframe, *args, **kwargs)

robert_utils.check_clas_problem = _respect_requested_problem_type


# Values of the report's results summary (page 2), read from ROBERT's own
# data_score right before it builds that page: score availability (and why it
# is not available), both scores, the three boundary robustness sub-scores of
# Section A and the CV-Test Split Diagnostic. Older backends without these
# features simply produce fewer keys (the dashboard then reads the PDF text).
_report_data = {}


def _json_number(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if np.isfinite(number) else None


def _summarize_report(owner, pred_type, data_score, suffix):
    get = lambda key, default=None: data_score.get(f"{key}_{suffix}", default)
    summary = {
        "pred_type": str(pred_type),
        "score_available": bool(get("score_available", True)),
        "unavailable_reason": get("score_unavailable_reason"),
        "cv_type": get("cv_type"),
        "n_test": get("n_test"),
        "interpolation_score": _json_number(get("interp_score")),
        "boundary_score": _json_number(get("extrap_score")) if str(pred_type) == "reg" else None,
        "model": str(getattr(owner, "report_model_name", "") or ""),
    }
    if str(pred_type) == "reg":
        def total(keys):
            values = [_json_number(get(key)) for key in keys]
            return None if all(v is None for v in values) else sum(v or 0 for v in values)
        summary["boundary_subscores"] = [
            {"key": "high", "label": "Extrapolation to higher y values", "maximum": 4,
             "value": total(("sorted_cv_high_score", "spearman_score_high", "degradation_score_high"))},
            {"key": "low", "label": "Extrapolation to lower y values", "maximum": 4,
             "value": total(("sorted_cv_low_score", "spearman_score_low", "degradation_score_low"))},
            {"key": "descriptor", "label": "Descriptor-space extrapolation", "maximum": 2,
             "value": _json_number(get("applicability_domain_score"))},
        ]
    diagnostic = getattr(type(owner), "cv_test_diagnostic", None)
    if callable(diagnostic):
        metric_name, missing, rows = diagnostic(data_score, suffix, pred_type)
        summary["cv_test_diagnostic"] = {
            "metric": metric_name,
            "missing": bool(missing),
            "rows": [{"status": status, "label": label, "value": value}
                     for status, _icon, _colour, label, value in rows],
        }
    return summary


try:
    _robert_report = importlib.import_module(f"{_backend_module}.report")
    _original_summary_page = _robert_report.report.print_summary_page

    def _capture_summary_page(self, *args, **kwargs):
        try:
            bound = inspect.signature(_original_summary_page).bind(self, *args, **kwargs)
            values = bound.arguments
            suffix = str(values["suffix"])
            _report_data[suffix] = _summarize_report(
                self, values["pred_type"], values["data_score"], suffix
            )
        except Exception as exc:
            print(f"CheckML capture warning (report summary): {exc}")
        return _original_summary_page(self, *args, **kwargs)

    _robert_report.report.print_summary_page = _capture_summary_page
except Exception as exc:
    print(f"CheckML capture warning (report module): {exc}")


sys.setprofile(_capture_warning_locals)
try:
    runpy.run_module(_backend_module, run_name="__main__")
finally:
    sys.setprofile(None)
    with open("CheckML_warning_summary.json", "w", encoding="utf-8") as capture_file:
        json.dump(_warning_summary, capture_file, ensure_ascii=False, indent=2)
    with open("CheckML_report_data.json", "w", encoding="utf-8") as capture_file:
        json.dump(_report_data, capture_file, ensure_ascii=False, indent=2, default=str)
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
    padding: .5rem 1.2rem 1.9rem;
    text-align: center;
}
.brand-logo {
    background: transparent !important;
    border: 0 !important;
    border-radius: 16px !important;
    box-shadow: none !important;
    height: 300px !important;
    margin: 1.15rem auto 0 !important;
    flex: 0 0 auto !important;
    max-width: calc(100% - 2rem) !important;
    overflow: hidden !important;
    padding: 0 !important;
    width: 1000px !important;
}
.brand-logo > div,
.brand-logo .image-container,
.brand-logo .image-frame {
    height: 300px !important;
    max-width: none !important;
    width: 100% !important;
}
.brand-logo img {
    background: #ffffff !important;
    border-radius: 16px !important;
    height: 300px !important;
    object-fit: cover !important;
    object-position: center !important;
    width: 100% !important;
}
.offline-link {
    color: var(--body-text-color-subdued);
    font-size: .9rem;
    margin: .9rem auto 0;
}
.offline-link a {
    color: #6366f1;
    font-weight: 750;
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
    max-width: 1100px;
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
.dataset-title {
    font-size: 1.17rem;
    font-weight: 800;
    margin: .35rem 0 1rem;
}
.dataset-title a {
    color: #4f46e5;
    font-size: .95rem;
    font-weight: 650;
    margin-left: .35rem;
    text-decoration: underline;
    text-underline-offset: 2px;
}
.dataset-title a:hover { color: #3730a3; }
.dataset-limit-note {
    color: var(--body-text-color-subdued);
    font-size: .86rem;
    line-height: 1.4;
    margin: -0.6rem 0 1rem;
}
.dataset-limit-note a {
    color: #4f46e5;
    font-weight: 750;
    text-decoration: underline;
    text-underline-offset: 2px;
}
.dataset-info-list {
    color: var(--body-text-color-subdued);
    font-size: .86rem;
    line-height: 1.45;
    margin: -.55rem 0 1rem 1.2rem;
    padding: 0;
}
.dataset-info-list li { margin: .24rem 0; }
.dataset-info-list a {
    color: #4f46e5;
    font-weight: 750;
    text-decoration: underline;
    text-underline-offset: 2px;
}
.workspace-card, .results-card {
    background: color-mix(in srgb, var(--block-background-fill) 95%, #4f46e5 5%);
    border: 1px solid var(--border-color-primary);
    border-radius: 16px;
    box-shadow: 0 12px 35px rgba(15, 23, 42, .07);
    padding: 1rem 1.05rem .9rem;
}
.setup-row {
    align-items: stretch !important;
}
.setup-row > div {
    height: auto !important;
}
.dataset-checks-card {
    align-self: flex-start !important;
}
.dataset-checks-card .form,
.dataset-checks-card .block {
    min-height: 0 !important;
}
.dataset-check-confirmation {
    /* Keep the acknowledgement controls legible in both light and dark themes. */
    background: #fffaf0 !important;
    border: 2px solid #f59e0b !important;
    border-radius: 10px;
    margin: -.45rem 0 .7rem !important;
    padding: .55rem .7rem !important;
    box-shadow: 0 2px 7px rgba(245, 158, 11, .18);
    color: #1f2937 !important;
}
.dataset-check-confirmation label,
.dataset-check-confirmation span,
.dataset-check-confirmation p {
    color: #1f2937 !important;
    font-weight: 400 !important;
    opacity: 1 !important;
}
.form:has(> .dataset-check-confirmation) {
    /* Gradio's form wrapper otherwise shows as a grey strip under the box. */
    background: transparent !important;
    border: none !important;
    box-shadow: none !important;
}
.dataset-check-confirmation input[type="checkbox"] {
    appearance: none !important;
    -webkit-appearance: none !important;
    width: 1.1rem !important;
    height: 1.1rem !important;
    min-width: 1.1rem !important;
    margin: 0 .55rem 0 0 !important;
    background-color: #ffffff !important;
    border: 2px solid #334155 !important;
    border-radius: 4px !important;
    box-shadow: 0 1px 2px rgba(15, 23, 42, .18) !important;
    opacity: 1 !important;
    cursor: pointer;
}
.dataset-check-confirmation input[type="checkbox"]:checked {
    background-color: #4f46e5 !important;
    border-color: #312e81 !important;
    background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 16 16'%3E%3Cpath fill='none' stroke='white' stroke-width='2.4' stroke-linecap='round' stroke-linejoin='round' d='m3 8 3 3 7-7'/%3E%3C/svg%3E") !important;
    background-position: center !important;
    background-repeat: no-repeat !important;
    background-size: .84rem .84rem !important;
}
.model-config-card {
    transition: opacity .18s ease, filter .18s ease;
}
.model-config-card:has(#model-source [disabled]),
.model-config-card:has(#model-source [aria-disabled="true"]) {
    filter: grayscale(.35) blur(.45px);
    opacity: .48;
    pointer-events: none;
}
.model-config-card:has(#descriptor-scope-confirmation input:not(:checked)),
.model-config-card:has(#datapoint-scope-confirmation input:not(:checked)) {
    filter: grayscale(.35) blur(.45px);
    opacity: .48;
    pointer-events: none;
}
.model-config-card.model-config-locked {
    filter: grayscale(.35) blur(.45px);
    opacity: .48;
    pointer-events: none;
}
.setup-row:has(#problem-type-warning .problem-type-needed)
.model-config-card:has(#problem-type-confirmation input:not(:checked)) {
    filter: grayscale(.35) blur(.45px);
    opacity: .48;
    pointer-events: none;
}
.evaluation-step-card:has(#target-column [disabled]),
.evaluation-step-card:has(#target-column [aria-disabled="true"]) {
    filter: grayscale(.25) blur(.3px);
    opacity: .62;
}
#problem-type-confirmation { display: none !important; }
#descriptor-scope-confirmation,
#datapoint-scope-confirmation { display: none !important; }
.dataset-checks-card:has(.descriptor-scope-needed)
#descriptor-scope-confirmation { display: block !important; }
.dataset-checks-card:has(.datapoint-scope-needed)
#datapoint-scope-confirmation { display: block !important; }
.dataset-checks-card:has(#problem-type-warning .problem-type-needed)
#problem-type-confirmation { display: block !important; }
.run-actions {
    align-items: center !important;
    justify-content: center !important;
    margin: 1rem auto 1.2rem !important;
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
/* The scikit-learn catalogue is longer than a viewport on many screens.
   Keep its menu inside a scrollable, foreground layer instead of clipping it
   at the surrounding configuration card. The selectors cover Gradio 6's
   current markup and its accessible listbox fallback. */
#sklearn-estimator,
#sklearn-estimator .wrap,
#sklearn-estimator .secondary-wrap {
    overflow: visible !important;
}
#sklearn-estimator .dropdown-options,
#sklearn-estimator [role="listbox"],
#sklearn-estimator ul.options {
    max-height: min(420px, 55vh) !important;
    overflow-x: hidden !important;
    overflow-y: auto !important;
    overscroll-behavior: contain;
    scrollbar-gutter: stable;
    touch-action: pan-y;
    z-index: 1000 !important;
}
#sklearn-estimator .dropdown-options::-webkit-scrollbar,
#sklearn-estimator [role="listbox"]::-webkit-scrollbar,
#sklearn-estimator ul.options::-webkit-scrollbar { width: 11px; }
#sklearn-estimator .dropdown-options::-webkit-scrollbar-thumb,
#sklearn-estimator [role="listbox"]::-webkit-scrollbar-thumb,
#sklearn-estimator ul.options::-webkit-scrollbar-thumb {
    background: #94a3b8;
    border: 3px solid transparent;
    border-radius: 999px;
    background-clip: padding-box;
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
/* Keep long estimator parameter lists usable in the normal page view. */
#model-parameters-table,
#model-parameters-table .table-wrap,
#model-parameters-table .table-container,
#model-parameters-table [data-testid="dataframe"] {
    max-height: 510px !important;
    overflow-x: auto !important;
    overflow-y: auto !important;
    overscroll-behavior: contain;
    scrollbar-gutter: stable;
}
#model-parameters-table .table-wrap::-webkit-scrollbar,
#model-parameters-table .table-container::-webkit-scrollbar { width: 11px; }
#model-parameters-table .table-wrap::-webkit-scrollbar-thumb,
#model-parameters-table .table-container::-webkit-scrollbar-thumb {
    background: #94a3b8;
    border: 3px solid transparent;
    border-radius: 999px;
    background-clip: padding-box;
}
#model-parameters-table button[aria-label*="Copy"],
#model-parameters-table button[aria-label*="Fullscreen"],
#model-parameters-table button[title*="Copy"],
#model-parameters-table button[title*="Fullscreen"] { display: none !important; }
#run-status {
    border-left: 3px solid #6366f1;
    padding: .45rem .8rem;
}
.workflow-progress {
    background: color-mix(in srgb, var(--block-background-fill) 94%, #4f46e5 6%);
    border: 1px solid color-mix(in srgb, var(--border-color-primary) 70%, #6366f1 30%);
    border-radius: 14px;
    margin: .45rem 0 1rem;
    padding: .85rem 1rem 1rem;
}
.workflow-progress-header {
    align-items: center;
    display: flex;
    gap: .75rem;
    justify-content: space-between;
    margin-bottom: .55rem;
}
.workflow-progress-header span {
    color: var(--body-text-color-subdued);
    font-size: .82rem;
}
.workflow-progress-track {
    background: color-mix(in srgb, var(--border-color-primary) 75%, transparent);
    border-radius: 999px;
    height: 8px;
    overflow: hidden;
}
.workflow-progress-fill {
    background: linear-gradient(90deg, #4f46e5, #2563eb, #06b6d4);
    border-radius: inherit;
    height: 100%;
    transition: width .35s ease;
}
.workflow-steps {
    display: grid;
    gap: .55rem;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    margin-top: .8rem;
}
.workflow-step {
    align-items: center;
    border-radius: 10px;
    color: var(--body-text-color-subdued);
    display: flex;
    font-size: .76rem;
    font-weight: 750;
    gap: .4rem;
    justify-content: center;
    padding: .42rem .3rem;
}
.workflow-step-icon {
    align-items: center;
    border: 1px solid currentColor;
    border-radius: 50%;
    display: inline-flex;
    height: 1.35rem;
    justify-content: center;
    width: 1.35rem;
}
.workflow-step.complete { background: rgba(16,185,129,.12); color: #10b981; }
.workflow-step.active { background: rgba(59,130,246,.14); color: #3b82f6; }
.workflow-step.failed { background: rgba(239,68,68,.14); color: #ef4444; }
.workflow-step.pending { opacity: .68; }
.workflow-live-note {
    color: var(--body-text-color-subdued);
    font-size: .78rem;
    margin: -.55rem 0 .75rem;
}
.workflow-live-note.running { color: #10b981; }
.workflow-live-note.stale { color: #f59e0b; }
@media (max-width: 720px) {
    .workflow-steps { grid-template-columns: 1fr; }
    .workflow-step { justify-content: flex-start; }
}
.input-status-panel {
    border: 2px solid var(--status-color, #6366f1);
    border-left-width: 7px;
    border-radius: 14px;
    margin: .8rem 0;
    padding: .9rem 1rem;
}
.input-status-panel.info {
    --status-color: #6366f1;
    background: color-mix(in srgb, var(--block-background-fill) 92%, #6366f1 8%);
}
.input-status-panel.pass {
    --status-color: #10b981;
    background: color-mix(in srgb, var(--block-background-fill) 89%, #10b981 11%);
}
.input-status-panel.fail {
    --status-color: #ef4444;
    background: color-mix(in srgb, var(--block-background-fill) 87%, #ef4444 13%);
}
.input-status-panel.caution {
    --status-color: #f59e0b;
    background: color-mix(in srgb, var(--block-background-fill) 87%, #f59e0b 13%);
}
.input-status-title {
    color: var(--status-color);
    font-size: 1.16rem;
    font-weight: 900;
    line-height: 1.25;
    margin-bottom: .45rem;
}
.input-status-panel p { margin: .3rem 0; }
.input-status-panel ul { margin: .45rem 0 .2rem 1.2rem; padding: 0; }
.input-status-panel li { margin: .25rem 0; }
.checkml-dashboard {
    display: grid;
    gap: 1rem;
    margin: .7rem 0 1.1rem;
}
.checkml-summary {
    align-items: stretch;
    display: grid;
    gap: .8rem;
    grid-template-columns: repeat(2, minmax(220px,1fr));
}
.score-warning-summary { align-items: start; }
.score-warning-column { min-width: 0; }
.score-warnings-heading {
    color: var(--body-text-color);
    font-size: .98rem;
    margin: .8rem 0 .45rem;
    text-align: center;
}
.score-warning-list {
    display: grid;
    gap: .55rem;
}
.score-warning-list .test-card {
    min-height: 0;
    padding: .75rem .85rem;
}
.score-warning-list .test-card h4 {
    font-size: .95rem;
    line-height: 1.25;
    margin-bottom: 0;
}
.score-card, .test-card, .empty-check-card {
    background: color-mix(in srgb, var(--block-background-fill) 94%, #6366f1 6%);
    border: 1px solid var(--border-color-primary);
    border-radius: 15px;
    padding: 1rem 1.05rem;
}
.score-card {
    border-top: 5px solid var(--score-color, #6366f1);
    text-align: center;
}
.score-card .score-title {
    color: var(--body-text-color);
    display: block;
    font-size: 1.02rem;
    font-weight: 850;
    line-height: 1.2;
    min-height: 2.45rem;
}
.score-card .score-value {
    color: var(--score-color, #6366f1);
    display: block;
    font-size: clamp(2.7rem,5vw,4.3rem);
    font-weight: 900;
    line-height: 1;
    margin-top: .25rem;
}
.score-card .score-denominator {
    color: var(--body-text-color-subdued);
    display: block;
    font-weight: 700;
}
.score-card .score-rating {
    color: var(--score-color, #6366f1);
    display: block;
    font-size: 1.05rem;
    font-weight: 900;
    margin-top: .45rem;
}
.score-card.score-disabled {
    align-items: center;
    display: flex;
    flex-direction: column;
    justify-content: center;
}
.score-card .score-disabled-value {
    color: var(--body-text-color-subdued);
    display: block;
    font-size: 1.15rem;
    font-weight: 850;
    line-height: 1.25;
    margin: .65rem auto .35rem;
    max-width: 18rem;
}
.score-documentation-link {
    color: var(--body-text-color-subdued);
    font-size: .96rem;
    font-weight: 650;
    margin: .7rem 0 .25rem;
    text-align: center;
}
.hero-score-documentation-link {
    margin: .95rem 0 .75rem;
}
.checkml-help-link {
    color: var(--body-text-color-subdued);
    font-size: .9rem;
    margin: .7rem 0 .1rem;
}
.checkml-help-link a {
    color: #2563eb;
    font-weight: 800;
    text-decoration: underline;
    text-underline-offset: 2px;
}
.score-documentation-link a {
    color: #2563eb;
    font-weight: 800;
    text-decoration: underline;
    text-underline-offset: 2px;
}
.score-documentation-link a:hover { color: #1d4ed8; }
/* Radar plot of the score components (white PNG from the report), kept on a
   white card so it reads the same in light and dark themes. */
.radar-figure {
    background: #ffffff;
    border: 1px solid var(--border-color-primary);
    border-radius: 15px;
    margin: .6rem 0 0;
    padding: .4rem;
    text-align: center;
}
.radar-figure img {
    display: block;
    height: auto;
    margin: 0 auto;
    max-width: 100%;
    width: 420px;
}
.extraction-note { margin: .6rem 0 0; }
.test-card h4 { margin: 0 0 .4rem; }
.test-card p { margin: .2rem 0; }
.warning-detail {
    color: var(--body-text-color-subdued);
    font-size: .86rem;
    line-height: 1.35;
    margin-top: .45rem !important;
}
.warnings-heading {
    font-size: 1.08rem;
    margin: 1rem 0 .25rem;
}
.test-overview {
    display: grid;
    gap: .75rem;
    margin-top: .85rem;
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
    flex: 0 0 260px !important;
    max-width: 260px !important;
}
#stop-button {
    background: #dc2626 !important;
    border-color: #dc2626 !important;
    color: #fff !important;
    flex: 0 0 135px !important;
    max-width: 135px !important;
}
#stop-button:hover {
    background: #b91c1c !important;
    border-color: #b91c1c !important;
}
.footer {
    color: #64748b;
    font-size: .86rem;
    padding: 1.8rem .4rem .6rem;
    text-align: center;
}
.footer.footer-version { font-size: .78rem; padding-top: 0; }
/* grey boxes of the PDF (CV-Test Split Diagnostic, considerations, score not
   available) and the boundary robustness sub-scores */
.checkml-note-card, .subscore-card {
    background: color-mix(in srgb, var(--block-background-fill) 92%, #64748b 8%);
    border: 1px solid var(--border-color-primary);
    border-radius: 12px;
    font-size: .9rem;
    line-height: 1.4;
    padding: .7rem .9rem;
}
.checkml-note-card p, .subscore-card p { margin: .3rem 0; }
.checkml-note-card a, .subscore-card a, .privacy-note a, .dataset-info-list a {
    color: #2563eb;
    font-weight: 700;
    text-decoration: underline;
}
.note-title { font-size: .92rem; font-weight: 850; letter-spacing: .02em; margin-bottom: .2rem; }
.score-unavailable-card { border-left: 5px solid #94a3b8; margin: .2rem 0 .8rem; }
.checkml-notes-row {
    display: grid;
    gap: .8rem;
    grid-template-columns: repeat(2, minmax(220px, 1fr));
    margin-top: .9rem;
}
@media (max-width: 720px) { .checkml-notes-row { grid-template-columns: 1fr; } }
.diag-caption { font-weight: 700; }
.diag-row { align-items: center; display: flex; font-size: .88rem; gap: .4rem; margin: .15rem 0; }
.diag-icon {
    border-radius: 50%;
    color: #fff;
    display: inline-flex;
    font-size: .7rem;
    font-weight: 900;
    height: 1.05rem;
    justify-content: center;
    line-height: 1;
    width: 1.05rem;
}
.diag-legend { color: var(--body-text-color-subdued); font-size: .82rem; }
.subscore-card { margin-top: .6rem; }
.subscore-row { margin: .45rem 0; }
.subscore-head { display: flex; font-size: .88rem; gap: .5rem; justify-content: space-between; }
.subscore-bar {
    background: color-mix(in srgb, var(--block-background-fill) 80%, #64748b 20%);
    border-radius: 99px;
    height: .45rem;
    margin-top: .2rem;
    overflow: hidden;
}
.subscore-bar span { border-radius: 99px; display: block; height: 100%; }
.subscore-help { color: var(--body-text-color-subdued); font-size: .8rem; }
.checkml-version-line { color: var(--body-text-color-subdued); font-size: .85rem; margin: -.3rem 0 .6rem; }
.privacy-note {
    background: color-mix(in srgb, var(--block-background-fill) 92%, #2563eb 8%);
    border-left: 4px solid #2563eb;
    border-radius: 8px;
    font-size: .88rem;
    line-height: 1.4;
    margin: .3rem 0 .8rem;
    padding: .5rem .75rem;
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


# Gradio's dataframe toolbar exposes copy/fullscreen actions by default. For
# model parameters, a fixed-height in-page scroller is clearer and avoids
# sending users to the fullscreen view just to reach later rows.
PARAMETER_TABLE_JS = r"""
() => {
    if (window.__checkmlParameterTableStarted) return [];
    window.__checkmlParameterTableStarted = true;

    const configure = () => {
        const component = document.querySelector("#model-parameters-table");
        if (!component) return;

        component.querySelectorAll("button").forEach((button) => {
            const label = `${button.getAttribute("aria-label") || ""} ${button.getAttribute("title") || ""} ${button.textContent || ""}`.toLowerCase();
            if (label.includes("copy table") || label.includes("copy data") || label.includes("fullscreen") || label.includes("full screen")) {
                button.style.setProperty("display", "none", "important");
            }
        });

        const table = component.querySelector("table");
        const scroller = table && table.parentElement;
        if (!scroller) return;
        scroller.style.setProperty("display", "block", "important");
        scroller.style.setProperty("height", "460px", "important");
        scroller.style.setProperty("max-height", "460px", "important");
        scroller.style.setProperty("overflow-y", "auto", "important");
        scroller.style.setProperty("overflow-x", "auto", "important");
        scroller.style.setProperty("overscroll-behavior", "contain", "important");
    };

    configure();
    new MutationObserver(configure).observe(document.body, {childList: true, subtree: true});
    return [];
}
"""

CHECK_CONFIRMATIONS_JS = r"""
() => {
  const confirmationIds = [
    "descriptor-scope-confirmation",
    "datapoint-scope-confirmation",
  ];
  const checked = (id) => Boolean(document.querySelector(`#${id} input`)?.checked);
  const refresh = () => {
    const modelCard = document.querySelector(".model-config-card");
    if (!modelCard) return;
    const typeWarning = document.querySelector(
      "#problem-type-warning .problem-type-needed"
    );
    const typeConfirmed = !typeWarning || checked("problem-type-confirmation");
    const unlocked = confirmationIds.every(checked) && typeConfirmed;
    modelCard.classList.toggle("model-config-locked", !unlocked);
  };
  document.addEventListener("change", (event) => {
    if (event.target.closest("#problem-type-confirmation, #descriptor-scope-confirmation, #datapoint-scope-confirmation")) {
      refresh();
    }
  });
  document.addEventListener("input", () => window.setTimeout(refresh, 80));
  window.setTimeout(refresh, 250);
  window.setTimeout(refresh, 1000);
}
"""

def _problem_confirmation_checkbox(
    label: str = "I confirm: continue with the selected problem type",
) -> gr.Checkbox:
    # Keep the input mounted, including resets. CSS displays it atomically with
    # the warning; hiding/unmounting it in Gradio can lose the first update.
    return gr.Checkbox(
        value=False, visible=True, interactive=True, label=label,
        elem_id="problem-type-confirmation",
        elem_classes="dataset-check-confirmation",
    )


def _empty_column_controls(
) -> tuple[gr.Dropdown, gr.Dropdown, gr.Dropdown]:
    return (
        gr.Dropdown(choices=[], value=None, interactive=False),
        gr.Dropdown(choices=[], value=None, interactive=False),
        gr.Dropdown(choices=[], value=None, interactive=False),
    )


def _uploaded_csv_name(source: str, used: tuple[str, ...] = ()) -> str:
    """Keep the uploaded basename while avoiding collisions with job files."""
    name = str(source).replace("\\", "/").rsplit("/", 1)[-1]
    if name in {"", ".", ".."}:
        name = "dataset.csv"
    if not name.lower().endswith(".csv"):
        name += ".csv"
    reserved = {value.casefold() for value in (*used, "model_params.csv")}
    candidate = name
    index = 2
    while candidate.casefold() in reserved:
        candidate = f"{Path(name).stem}_{index}{Path(name).suffix}"
        index += 1
    return candidate


def _csv_filename_issue(source: str | Path | None) -> str | None:
    """Return a concise error when a name is unsafe for ROBERT's CLI workflow."""
    if not source:
        return None
    name = str(source).replace("\\", "/").rsplit("/", 1)[-1]
    if re.fullmatch(r"[A-Za-z0-9_-]+\.csv", name):
        return None
    return (
        f"The CSV file name `{name}` is not supported. Rename it using only "
        "letters, numbers, underscores (_) or hyphens (-), followed by `.csv` "
        "(for example, `robert_example.csv`)."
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


def _short_column_list(columns: list[str], limit: int = 8) -> str:
    shown = ", ".join(f"`{column}`" for column in columns[:limit])
    remaining = len(columns) - limit
    return f"{shown} and {remaining} more" if remaining > 0 else shown


def _missing_mask(series: pd.Series) -> pd.Series:
    """Treat empty and whitespace-only cells as missing values."""
    missing = series.isna()
    if pd.api.types.is_object_dtype(series) or pd.api.types.is_string_dtype(series):
        missing = missing | series.astype("string").str.strip().eq("").fillna(False)
    return missing


def _descriptor_columns(
    dataframe: pd.DataFrame,
    target: str,
    names: str,
    smiles_column: str | None,
) -> list[str]:
    metadata = {target, names}
    if smiles_column:
        metadata.add(smiles_column)
    # EVALUATE uses Set to recover a user-defined held-out test partition.
    metadata.update(
        column for column in dataframe.columns if str(column).strip().lower() == "set"
    )
    return [str(column) for column in dataframe.columns if column not in metadata]


def _dataset_validation_issues(
    dataframe: pd.DataFrame,
    target: str,
    names: str,
    smiles_column: str | None,
    problem_type: str | None,
    *,
    dataset_label: str = "dataset",
    expected_descriptors: list[str] | None = None,
) -> tuple[list[str], list[str]]:
    """Run inexpensive checks before starting the scientific workflow."""
    issues: list[str] = []
    columns = [str(column) for column in dataframe.columns]

    if len(dataframe) > MAX_ROWS:
        issues.append(
            f"The {dataset_label} contains {len(dataframe):,} entries; the online "
            f"limit is {MAX_ROWS:,}."
        )
    required = [target, names]
    absent = [column for column in required if column not in columns]
    if absent:
        issues.append(
            f"Columns missing from the {dataset_label}: {_short_column_list(absent)}."
        )
        return [], issues

    descriptors = _descriptor_columns(dataframe, target, names, smiles_column)
    if not descriptors:
        issues.append("No descriptor columns remain after excluding metadata columns.")
        return descriptors, issues
    if len(descriptors) > MAX_DESCRIPTORS:
        issues.append(
            f"The {dataset_label} contains {len(descriptors):,} descriptors; the online "
            f"limit is {MAX_DESCRIPTORS:,}."
        )

    if expected_descriptors is not None:
        missing_descriptors = [
            column for column in expected_descriptors if column not in descriptors
        ]
        extra_descriptors = [
            column for column in descriptors if column not in expected_descriptors
        ]
        if missing_descriptors:
            issues.append(
                "Descriptor columns missing from the external test dataset: "
                f"{_short_column_list(missing_descriptors)}."
            )
        if extra_descriptors:
            issues.append(
                "Unexpected descriptor columns in the external test dataset: "
                f"{_short_column_list(extra_descriptors)}."
            )

    names_missing = int(_missing_mask(dataframe[names]).sum())
    if names_missing:
        issues.append(
            f"The name/ID column `{names}` contains {names_missing:,} missing value(s)."
        )

    target_missing_mask = _missing_mask(dataframe[target])
    target_missing = int(target_missing_mask.sum())
    if target_missing:
        issues.append(
            f"The target column `{target}` contains {target_missing:,} missing value(s)."
        )
    if problem_type == "Regression":
        numeric_target = pd.to_numeric(dataframe[target], errors="coerce")
        target_text = int((numeric_target.isna() & ~target_missing_mask).sum())
        if target_text:
            issues.append(
                f"The regression target `{target}` contains {target_text:,} non-numeric "
                "value(s)."
            )
        finite_target = numeric_target.dropna().to_numpy(dtype=float, copy=False)
        if finite_target.size and not np.isfinite(finite_target).all():
            issues.append(f"The target column `{target}` contains infinite value(s).")

    missing_descriptor_columns: list[str] = []
    text_descriptor_columns: list[str] = []
    infinite_descriptor_columns: list[str] = []
    for column in descriptors:
        series = dataframe[column]
        missing_mask = _missing_mask(series)
        if bool(missing_mask.any()):
            missing_descriptor_columns.append(column)
        numeric = pd.to_numeric(series, errors="coerce")
        if bool((numeric.isna() & ~missing_mask).any()):
            text_descriptor_columns.append(column)
        finite_values = numeric.dropna().to_numpy(dtype=float, copy=False)
        if finite_values.size and not np.isfinite(finite_values).all():
            infinite_descriptor_columns.append(column)

    if missing_descriptor_columns:
        issues.append(
            "Missing descriptor values were found in: "
            f"{_short_column_list(missing_descriptor_columns)}."
        )
    if text_descriptor_columns:
        issues.append(
            "Descriptor columns containing text were found in: "
            f"{_short_column_list(text_descriptor_columns)}. Convert them to numeric "
            "values before using CheckML."
        )
    if infinite_descriptor_columns:
        issues.append(
            "Infinite descriptor values were found in: "
            f"{_short_column_list(infinite_descriptor_columns)}."
        )
    return descriptors, issues


def _initial_upload_message() -> str:
    return (
        '<div class="input-status-panel info">'
        '<div class="input-status-title">Upload a CSV to begin</div>'
        '<p>Upload the complete database used to build the model, including all '
        'datapoints used during its development.</p>'
        '<p><strong>Keep only the final descriptors used by the fitted model.</strong> '
        'For example, if descriptor selection retained two descriptors, upload '
        'those two—not the full initial descriptor library. Keep the target and '
        'name/ID columns as well.</p>'
        '</div>'
    )


def _input_check_panel(
    valid: bool,
    summary: str,
    issues: list[str] | None = None,
    *,
    rejected: bool = False,
) -> str:
    """Create an unmistakable validation result above the run button."""
    state = "pass" if valid else "fail"
    icon = "&#10003;" if valid else "&#10005;"
    title = "Input check passed" if valid else "Input check failed — evaluation disabled"
    issue_markup = ""
    if issues:
        issue_markup = "<ul>" + "".join(
            f"<li>{html.escape(str(issue))}</li>" for issue in issues
        ) + "</ul>"
    rejected_markup = (
        "<p><strong>The CSV was rejected and removed.</strong> "
        f"The online version accepts up to {MAX_ROWS:,} entries and "
        f"{MAX_DESCRIPTORS:,} descriptors. For larger databases, use the "
        f'<a href="{EASYROB_DOWNLOAD_URL}" target="_blank" '
        'rel="noopener noreferrer">easyROB desktop executable</a> offline.</p>'
        if rejected
        else ""
    )
    return (
        f'<div class="input-status-panel {state}">'
        f'<div class="input-status-title">{icon} {title}</div>'
        f'<p>{summary}</p>{rejected_markup}{issue_markup}'
        '</div>'
    )


def _model_configuration_issue(problem_type: str, model_source: str | None) -> str | None:
    if problem_type == "Classification" and model_source == MODEL_SOURCE_DEFAULT:
        return (
            "The default MVL model is a regression model and cannot be used for "
            "classification. Select a compatible scikit-learn classifier."
        )
    return None


def _looks_like_classification_target(series: pd.Series) -> bool:
    """Suggest classification for exactly two distinct observed target values.

    This is a UI warning only; the confirmed problem type controls evaluation.
    """
    values = series.loc[~_missing_mask(series)]
    numeric = pd.to_numeric(values, errors="coerce")
    if numeric.notna().all():
        return numeric.nunique() == 2
    return values.astype("string").str.strip().nunique() == 2


def _problem_type_warning(series: pd.Series, problem_type: str) -> str:
    """Require an informed choice without changing labels or problem type."""
    values = series.loc[~_missing_mask(series)]
    numeric = pd.to_numeric(values, errors="coerce")
    distinct = int(numeric.nunique() if numeric.notna().all()
                   else values.astype("string").str.strip().nunique())
    count = len(series)
    if problem_type == "Classification" and distinct > 3:
        return (
            f"The selected target contains {distinct:,} distinct values across "
            f"{count:,} datapoints. Classification will treat these as "
            f"{distinct:,} separate classes. Are you sure this is intended? "
            "If the target is a continuous quantity, select Regression under Problem type in step 2 (Evaluation setup). Otherwise, "
            "tick the confirmation box to continue with Classification."
        )
    if problem_type == "Regression" and _looks_like_classification_target(series):
        return (
            f"Your dataset contains {count:,} datapoints and {distinct:,} distinct "
            "target values. The target may represent classes, but Regression is selected. "
            "Select Classification under Problem type in step 2 (Evaluation setup), or tick the confirmation box to continue with regression."
        )
    return ""


def _problem_type_controls(
    csv_path: str | None,
    target: str | None,
    problem_type: str,
) -> tuple[str, gr.Checkbox]:
    """Reset confirmation whenever the dataset, target or selected type changes."""
    message = ""
    if csv_path and target:
        try:
            dataframe = _read_csv(csv_path)
            if target in dataframe.columns:
                message = _problem_type_warning(dataframe[target], problem_type)
        except ValueError:
            pass
    if not message:
        return (
            "",
            _problem_confirmation_checkbox(),
        )
    warning = (
        '<div class="input-status-panel caution problem-type-needed">'
        '<div class="input-status-title">&#9888; Input check — confirm problem type</div>'
        f'<p>{html.escape(message)}</p></div>'
    )
    return (
        warning,
        _problem_confirmation_checkbox(
            (
                "I confirm: continue with Classification for these target classes"
                if problem_type == "Classification"
                else "I confirm: continue with Regression for this binary target"
            ),
        ),
    )


def _dataset_scope_controls(
    csv_path: str | None,
    target: str | None,
    names: str | None,
    smiles_column: str | None,
    problem_type: str,
) -> tuple[str, gr.Checkbox, str, gr.Checkbox]:
    """Ask the two dataset-scope confirmations without creating event loops."""
    # Keep both checkboxes mounted (see _problem_confirmation_checkbox). CSS
    # shows each one only while its warning panel is present.
    hidden = gr.Checkbox(value=False, visible=True)
    if not csv_path or not target or not names or target == names:
        return "", hidden, "", hidden
    if smiles_column in {target, names}:
        return "", hidden, "", hidden
    try:
        dataframe = _read_csv(csv_path)
        descriptors, issues = _dataset_validation_issues(
            dataframe, target, names, smiles_column, problem_type
        )
    except ValueError:
        return "", hidden, "", hidden
    if issues:
        return "", hidden, "", hidden
    return (
        (
            '<div class="input-status-panel caution descriptor-scope-needed">'
            '<div class="input-status-title">&#9888; Input check — confirm final descriptors</div>'
            f'<p>This CSV currently contains <strong>{len(descriptors):,} final numerical '
            'descriptor(s)</strong>. It must include only the descriptors used by the '
            'fitted model—not the original descriptor library or variables removed during '
            'feature selection.</p></div>'
        ),
        gr.Checkbox(
            value=False,
            visible=True,
            label=(
                f"I confirm that these {len(descriptors):,} final descriptors are "
                "exactly those used by the fitted model."
            ),
            elem_id="descriptor-scope-confirmation",
            elem_classes="dataset-check-confirmation",
        ),
        (
            '<div class="input-status-panel caution datapoint-scope-needed">'
            '<div class="input-status-title">&#9888; Input check — confirm complete dataset</div>'
            f'<p>This CSV currently contains <strong>{len(dataframe):,} datapoints</strong>. '
            'Upload every datapoint used during model development, including the training, '
            'validation and held-out test entries (if any), rather than only a subset.</p></div>'
        ),
        gr.Checkbox(
            value=False,
            visible=True,
            label=(
                f"I confirm that this CSV contains all {len(dataframe):,} datapoints "
                "used for training, validation and testing."
            ),
            elem_id="datapoint-scope-confirmation",
            elem_classes="dataset-check-confirmation",
        ),
    )


def _model_step_access(
    csv_path: str | None,
    target: str | None,
    problem_type: str,
    confirm_problem_type: bool,
    confirm_descriptor_count: bool,
    confirm_datapoint_count: bool,
) -> gr.Dropdown:
    """Unlock model configuration only after the applicable confirmations."""
    needs_problem_confirmation = False
    if csv_path and target:
        try:
            dataframe = _read_csv(csv_path)
            if target in dataframe.columns:
                needs_problem_confirmation = bool(
                    _problem_type_warning(dataframe[target], problem_type)
                )
        except ValueError:
            pass
    unlocked = (
        confirm_descriptor_count
        and confirm_datapoint_count
        and (not needs_problem_confirmation or confirm_problem_type)
    )
    return gr.Dropdown(interactive=unlocked)


def _loaded_dataset_status(
    dataframe: pd.DataFrame,
    target: str,
    names: str,
    smiles_column: str | None,
    problem_type: str | None,
    model_source: str | None = None,
) -> tuple[str, bool]:
    descriptors, issues = _dataset_validation_issues(
        dataframe,
        target,
        names,
        smiles_column,
        problem_type,
    )
    columns = [str(column) for column in dataframe.columns]
    model_issue = _model_configuration_issue(str(problem_type or ""), model_source)
    if model_issue:
        issues.append(model_issue)
    summary = (
        f"CSV loaded: <strong>{len(dataframe):,} entries</strong>, "
        f"<strong>{len(descriptors):,} descriptors</strong> and "
        f"{len(columns):,} total columns. Showing the first "
        f"{min(len(dataframe), 100):,} rows. To load a different CSV, first "
        "remove this one using the × above."
    )
    set_columns = [column for column in dataframe.columns if str(column).strip().lower() == "set"]
    if set_columns:
        n_test = int(
            dataframe[set_columns[0]].astype(str).str.strip().str.lower().eq("test").sum()
        )
        if n_test:
            summary += (
                f"<br><strong>Set column detected:</strong> its {n_test:,} <code>Test</code> "
                "row(s) will be the test set, so the report will include every analysis "
                "but <strong>no CheckML score</strong>. Remove the Set column to obtain a score."
            )
        else:
            summary += (
                "<br><strong>Set column detected</strong> without <code>Test</code> rows: it is "
                "ignored and CheckML's standardized split is used."
            )
    return _input_check_panel(not issues, summary, issues), not issues


# Points users to where the column roles are chosen (the summary is rendered as HTML).
_COLUMN_SELECTION_HINT = (
    "Choose the columns in <strong>2 · Evaluation setup</strong> (Target column, "
    "Name / ID column and SMILES column)."
)


def validate_training_selection(
    csv_path: str | None,
    target: str | None,
    names: str | None,
    smiles_column: str | None,
    problem_type: str,
    model_source: str,
    confirm_problem_type: bool = False,
    confirm_descriptor_count: bool = False,
    confirm_datapoint_count: bool = False,
) -> tuple[str, gr.Button]:
    """Re-check data whenever the user changes its column interpretation."""
    if not csv_path:
        # Leave the status panel alone: a rejected upload clears the file and its
        # column dropdowns, and those change events must not replace the rejection
        # message. The file widget's clear handler restores the initial message.
        return gr.skip(), gr.Button(interactive=False)
    filename_issue = _csv_filename_issue(csv_path)
    if filename_issue:
        return (
            _input_check_panel(False, "The CSV file name is not supported.", [filename_issue]),
            gr.Button(interactive=False),
        )
    if not target or not names:
        return (
            _input_check_panel(
                False,
                "The CSV is loaded, but its required columns are not configured. "
                + _COLUMN_SELECTION_HINT,
                [
                    "Your CSV must include two separate required columns: Name/ID (a name or identifier for each datapoint) and Target (the output value to predict), in addition to the model descriptors.",
                    "SMILES is optional and must be a separate column. It cannot be used as the Name/ID column.",
                    "If your CSV has SMILES and Target but no names, add a Name/ID column with identifiers such as sample_1, sample_2, etc., upload the updated CSV and select the corresponding columns.",
                ],
            ),
            gr.Button(interactive=False),
        )
    if target == names or smiles_column in {target, names}:
        return (
            _input_check_panel(
                False,
                "Name/ID and Target are required and must be different columns. "
                + _COLUMN_SELECTION_HINT,
                [
                    "Your CSV must include a Name/ID column (a name or identifier for each datapoint) and a separate Target column (the output value to predict), in addition to the model descriptors.",
                    "SMILES is optional. If included, it must be a third, separate column: it cannot also be selected as Name/ID or Target.",
                    "If you only have SMILES and Target, add a Name/ID column with identifiers such as sample_1, sample_2, etc., upload the updated CSV and select the corresponding columns.",
                ],
            ),
            gr.Button(interactive=False),
        )
    filename_issue = _csv_filename_issue(csv_path)
    if filename_issue:
        return (
            _input_check_panel(False, "The CSV file name is not supported.", [filename_issue]),
            gr.Button(interactive=False),
        )
    try:
        dataframe = _read_csv(csv_path)
        status, valid = _loaded_dataset_status(
            dataframe, target, names, smiles_column, problem_type, model_source
        )
    except ValueError as exc:
        return (
            _input_check_panel(False, "The CSV could not be validated.", [str(exc)]),
            gr.Button(interactive=False),
        )
    return (
        status,
        gr.Button(interactive=valid),
    )


def inspect_training_csv(
    csv_path: str | None,
    problem_type: str = "Regression",
    model_source: str = MODEL_SOURCE_DEFAULT,
) -> tuple[object, ...]:
    """Preview a dataset, populate selectors and plot the target distribution."""
    if not csv_path:
        target, names, smiles = _empty_column_controls()
        return (
            pd.DataFrame(),
            target,
            names,
            smiles,
            _initial_upload_message(),
            _empty_distribution_figure(),
            gr.Button(interactive=False),
            None,
            "",
            _problem_confirmation_checkbox(),
        )

    filename_issue = _csv_filename_issue(csv_path)
    if filename_issue:
        target, names, smiles = _empty_column_controls()
        return (
            pd.DataFrame(),
            target,
            names,
            smiles,
            _input_check_panel(
                False,
                "The uploaded CSV was rejected because its file name is not supported.",
                [filename_issue],
            ),
            _empty_distribution_figure("The rejected CSV was not loaded."),
            gr.Button(interactive=False),
            gr.skip(),
            "",
            _problem_confirmation_checkbox(),
        )

    try:
        dataframe = _read_csv(csv_path)
    except ValueError as exc:
        target, names, smiles = _empty_column_controls()
        return (
            pd.DataFrame(),
            target,
            names,
            smiles,
            _input_check_panel(
                False,
                "The uploaded file was rejected.",
                [str(exc)],
                rejected=True,
            ),
            _empty_distribution_figure("The data distribution is unavailable."),
            gr.Button(interactive=False),
            None,
            "",
            _problem_confirmation_checkbox(),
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

    descriptors = _descriptor_columns(
        dataframe, target_value, names_value, smiles_value
    )
    limit_issues: list[str] = []
    if len(dataframe) > MAX_ROWS:
        limit_issues.append(
            f"The dataset contains {len(dataframe):,} entries; the online limit is "
            f"{MAX_ROWS:,}."
        )
    if len(descriptors) > MAX_DESCRIPTORS:
        limit_issues.append(
            f"The dataset contains {len(descriptors):,} descriptors; the online limit "
            f"is {MAX_DESCRIPTORS:,}."
        )
    if limit_issues:
        target, names, smiles = _empty_column_controls()
        return (
            pd.DataFrame(),
            target,
            names,
            smiles,
            _input_check_panel(
                False,
                "The uploaded dataset exceeds the capacity of the online version.",
                limit_issues,
                rejected=True,
            ),
            _empty_distribution_figure("The rejected CSV was not loaded."),
            gr.Button(interactive=False),
            None,
            "",
            _problem_confirmation_checkbox(),
        )

    status, valid = _loaded_dataset_status(
        dataframe,
        target_value,
        names_value,
        smiles_value,
        problem_type,
        model_source,
    )

    return (
        dataframe.head(100),
        gr.Dropdown(choices=columns, value=target_value, interactive=True),
        gr.Dropdown(choices=columns, value=names_value, interactive=True),
        gr.Dropdown(choices=columns, value=smiles_value, interactive=True),
        status,
        _distribution_figure(dataframe, target_value),
        gr.Button(interactive=False),
        gr.skip(),
        *_problem_type_controls(csv_path, target_value, problem_type),
    )


def reset_training_csv() -> tuple[object, ...]:
    """Reset dataset-dependent controls when the user clears the file widget."""
    target, names, smiles = _empty_column_controls()
    return (
        pd.DataFrame(),
        target,
        names,
        smiles,
        _initial_upload_message(),
        _empty_distribution_figure(),
        gr.Button(interactive=False),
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


def _report_axis(title: str) -> dict[str, object]:
    """Axis styling that mirrors the white ROBERT report figures."""
    return {
        "title": {"text": title, "font": {"color": "#111827", "size": 14}},
        "tickfont": {"color": "#111827", "size": 12},
        "gridcolor": "rgba(148,163,184,.32)",
        "linecolor": "#111827",
        "linewidth": 1.2,
        "mirror": True,
        "ticks": "outside",
        "tickcolor": "#111827",
        "zerolinecolor": "rgba(17,24,39,.35)",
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


# These exclusions are copied from easyROB's EVALUATE tab. The omitted
# estimators either require another estimator as a constructor argument or do
# not support ROBERT's single-target input contract.
_INCOMPATIBLE_REGRESSORS = {
    "CCA", "IsotonicRegression", "MultiOutputRegressor", "MultiTaskElasticNet",
    "MultiTaskElasticNetCV", "MultiTaskLasso", "MultiTaskLassoCV",
    "PLSCanonical", "RegressorChain", "StackingRegressor", "VotingRegressor",
}
_INCOMPATIBLE_CLASSIFIERS = {
    "ClassifierChain", "FixedThresholdClassifier", "MultiOutputClassifier",
    "OneVsOneClassifier", "OneVsRestClassifier", "OutputCodeClassifier",
    "SelfTrainingClassifier", "StackingClassifier", "TunedThresholdClassifierCV",
    "VotingClassifier",
}


def _sklearn_estimators(problem_type: str) -> list[tuple[str, type]]:
    """Return the same compatible estimator list used by easyROB EVALUATE."""
    try:
        from sklearn.utils import all_estimators

        classification = problem_type == "Classification"
        kind = "classifier" if classification else "regressor"
        excluded = (
            _INCOMPATIBLE_CLASSIFIERS if classification else _INCOMPATIBLE_REGRESSORS
        )
        return sorted(
            (pair for pair in all_estimators(type_filter=kind) if pair[0] not in excluded),
            key=lambda pair: pair[0],
        )
    except Exception:
        return []


def _estimator_names(problem_type: str) -> list[str]:
    return [name for name, _ in _sklearn_estimators(problem_type)]


def _constructor_parameter_rows(
    model_name: str | None, problem_type: str
) -> list[list[str]]:
    """Build editable override rows while displaying sklearn's own defaults."""
    model_class = dict(_sklearn_estimators(problem_type)).get(str(model_name or ""))
    if model_class is None:
        return []
    try:
        signature = inspect.signature(model_class.__init__)
    except (TypeError, ValueError):
        return []

    rows: list[list[str]] = []
    for name, parameter in signature.parameters.items():
        if name == "self" or parameter.kind in (
            inspect.Parameter.VAR_POSITIONAL,
            inspect.Parameter.VAR_KEYWORD,
        ):
            continue
        default = (
            "(required)"
            if parameter.default is inspect.Parameter.empty
            else repr(parameter.default)
        )
        rows.append([name, "", default])
    return rows


def update_model_source(
    source: str,
) -> tuple[gr.Dropdown, gr.Dataframe, gr.File, gr.File]:
    picker = source == MODEL_SOURCE_PICKER
    csv_source = source == MODEL_SOURCE_CSV
    file_source = source == MODEL_SOURCE_FILE and ALLOW_PICKLE_MODELS
    return (
        gr.Dropdown(visible=picker),
        gr.Dataframe(visible=picker),
        gr.File(visible=csv_source),
        gr.File(visible=file_source),
    )


def update_estimator_list(
    problem_type: str,
) -> tuple[gr.Dropdown, gr.Dropdown, gr.Dataframe]:
    names = _estimator_names(problem_type)
    selected = names[0] if names else None
    classification = problem_type == "Classification"
    model_choices = (
        [choice for choice in MODEL_SOURCE_CHOICES if choice != MODEL_SOURCE_DEFAULT]
        if classification
        else MODEL_SOURCE_CHOICES
    )
    model_value = MODEL_SOURCE_PICKER if classification else MODEL_SOURCE_DEFAULT
    return (
        gr.Dropdown(choices=model_choices, value=model_value, interactive=True),
        gr.Dropdown(choices=names, value=selected, visible=classification),
        gr.Dataframe(
            value=_constructor_parameter_rows(selected, problem_type),
            visible=classification,
        ),
    )


def update_estimator_parameters(
    model_name: str | None, problem_type: str
) -> gr.Dataframe:
    return gr.Dataframe(value=_constructor_parameter_rows(model_name, problem_type))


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
    csv_name: str,
    target: str,
    names: str,
    problem_type: str,
    model_params_name: str | None = None,
    model_file_name: str | None = None,
) -> list[str]:
    """Build the CHECKML command used by the current ROBERT interface."""
    command = [
        sys.executable,
        "-u",
        "-m",
        "robert",
        "--checkml",
        "--csv_name",
        csv_name,
        "--y",
        target,
        "--names",
        names,
    ]

    command.extend(["--type", "clas" if problem_type == "Classification" else "reg"])
    if model_params_name:
        command.extend(["--model_params", model_params_name])
    if model_file_name:
        command.extend(["--model_file", model_file_name])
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
    model_match = re.search(r"\bModel\s*=\s*([^\n·]+)", text, re.IGNORECASE)
    if model_match:
        model_name = _clean_report_line(model_match.group(1))
        if model_name.upper() in {"MVL", "MVL MODEL"}:
            return "MVL (multivariate linear) model"
        return f"{model_name} model"
    return "Model diagnosis"


def _named_report_score(text: str, label: str) -> float | None:
    """Read a labelled /10 score despite PDF line breaks and column ordering."""
    flattened = re.sub(r"\s+", " ", text)
    number = r"(-?\d+(?:\.\d+)?)"
    patterns = (
        rf"{label}[^\d.;]{{0,40}}?\bscore\b[\s:=()\-]{{0,20}}{number}",
        rf"\bscore\b[^\d.;]{{0,40}}?{label}[\s:=()\-]{{0,20}}{number}",
        rf"\bscore\b[^\d-]{{0,25}}{number}(?:\s*/\s*10)?[^.;]{{0,40}}?{label}",
        rf"{label}[^\d.;-]{{0,30}}{number}\s*(?:/\s*10|out\s+of\s+10)",
        rf"{number}\s*(?:/\s*10|out\s+of\s+10)[^.;]{{0,40}}?{label}",
    )
    for pattern in patterns:
        match = re.search(pattern, flattened, re.IGNORECASE)
        if match:
            return float(match.group(1))
    return None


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


_WARNING_CARD_LABEL = re.compile(r"^(severe|moderate)\s+warning$", re.IGNORECASE)


def _extract_warning_sections(lines: list[str]) -> tuple[list[str], list[str]]:
    """Read the warning cards of the report's results summary page (page 2).

    Each card is a "SEVERE WARNING"/"MODERATE WARNING" label followed by the
    warning text, which the PDF layout may wrap over a few lines. Every
    warning ends with its "(Section X)"/"(Boundary robustness)" pointer.
    """
    severe: list[str] = []
    moderate: list[str] = []
    index = 0
    while index < len(lines):
        label = _WARNING_CARD_LABEL.match(_clean_report_line(lines[index]))
        index += 1
        if label is None:
            continue
        parts: list[str] = []
        while index < len(lines) and len(parts) < 4:
            line = _clean_report_line(lines[index])
            lower = line.lower()
            if (
                not line
                or _WARNING_CARD_LABEL.match(line)
                or lower.endswith("warnings")
                or lower.startswith(("no interpolation warnings", "no boundary robustness warnings", "boundary robustness is not evaluated", "robert report", "robert v", "section "))
            ):
                break
            parts.append(line)
            index += 1
            if line.endswith(")"):
                break
        warning = " ".join(parts).strip()
        target = severe if label.group(1).lower() == "severe" else moderate
        if warning and warning not in target:
            target.append(warning)
    return severe, moderate


def _captured_warning_summary(run_directory: Path) -> dict[str, list[str]]:
    """Load the complete report-summary lists captured before PDF layout."""
    capture_path = run_directory / "CheckML_warning_summary.json"
    summary: dict[str, list[str]] = {"severe": [], "moderate": []}
    try:
        payload = json.loads(capture_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return summary

    for severity in summary:
        values = payload.get(severity, []) if isinstance(payload, dict) else []
        if not isinstance(values, list):
            continue
        for value in values:
            warning = _clean_report_line(str(value))
            lower = warning.lower()
            if not warning or re.fullmatch(r"[.\u2026\u00b7\u2022\s_-]+", warning):
                continue
            # Colour codes from the report's warning styles are not warnings.
            if re.fullmatch(r"#[0-9a-f]{3,8}", lower):
                continue
            if lower in {
                "no severe warnings",
                "no moderate warnings",
                "severe warnings",
                "moderate warnings",
            }:
                continue
            if warning not in summary[severity]:
                summary[severity].append(warning)
    return summary


def _merge_report_warnings(
    visible: list[str], captured: list[str] | None
) -> list[str]:
    """Combine warning lists in order, dropping repeated entries."""
    merged: list[str] = []
    seen: set[str] = set()
    for warning in [*visible, *(captured or [])]:
        cleaned = _clean_report_line(str(warning))
        normalized = re.sub(r"[^a-z0-9]+", " ", cleaned.lower()).strip()
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        merged.append(cleaned)
    return merged


def _report_warnings(
    diagnostic: dict[str, object],
    captured: dict[str, list[str]] | None,
) -> tuple[list[str], list[str]]:
    """Severe and moderate warnings of one report, in the report's order.

    ROBERT's own lists, captured while the report is built, are exact. The
    warning cards read from the PDF text are only a fallback, because line
    wrapping in the PDF can alter the text slightly and create duplicates.
    """
    captured = captured or {}
    if captured.get("severe") or captured.get("moderate"):
        return (
            _merge_report_warnings([], captured.get("severe")),
            _merge_report_warnings([], captured.get("moderate")),
        )
    return (
        _merge_report_warnings([str(value) for value in diagnostic["severe"]], None),
        _merge_report_warnings([str(value) for value in diagnostic["moderate"]], None),
    )


def _radar_images(directory: Path) -> dict[str, Path]:
    """Radar plots of the score components saved by ROBERT (PREDICT folder).

    Returns {"interpolation": png, "boundary": png} with the plots found;
    classification reports only have the interpolation one.
    """
    images: dict[str, Path] = {}
    for folder in (directory / "PREDICT", directory):
        for key in ("interpolation", "boundary"):
            if key in images or not folder.is_dir():
                continue
            matches = sorted(folder.glob(f"CheckML_radar_{key}*.png"))
            if matches:
                images[key] = matches[0]
    return images


def _image_data_uri(path: Path | None) -> str:
    if path is None:
        return ""
    try:
        encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    except OSError:
        return ""
    return f"data:image/png;base64,{encoded}"


def _parse_report_diagnostic(report_path: Path) -> dict[str, object]:
    text = _extract_report_text(report_path)
    lines = [line for line in text.splitlines() if _clean_report_line(line)]

    interpolation_score = _named_report_score(text, r"interpolation")
    boundary_score = _named_report_score(
        text, r"boundary(?:\s+robustness)?"
    )
    score_matches = re.findall(
        r"\bScore\s*(?:[:=]\s*)?(-?\d+(?:\.\d+)?)\b", text, re.IGNORECASE
    )
    if interpolation_score is None and score_matches:
        # The original ROBERT score is the interpolation score.
        interpolation_score = float(score_matches[0])
    if boundary_score is None and len(score_matches) > 1:
        # Current reports print interpolation first and boundary robustness second.
        boundary_score = float(score_matches[1])

    # The report no longer prints a written "Overall assessment" verdict (it
    # flipped on tiny score changes, e.g. 6.9 vs 7.0): the scores and the
    # warnings of the results summary page are the diagnosis.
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
        "score": interpolation_score,
        "interpolation_score": interpolation_score,
        "boundary_score": boundary_score,
        "radar_images": _radar_images(report_path.parent),
        "components": unique_components,
        "severe": severe,
        "moderate": moderate,
        "text_available": bool(text.strip()),
    }


def _format_score(value: float | None) -> str:
    if value is None:
        return "—"
    # ROBERT scores use gradual scoring (one decimal, e.g. 8.8) and the report
    # prints them with one decimal, so the score card shows the same value.
    number = float(value)
    return f"{number:.1f}" if np.isfinite(number) and 0 <= number <= 10 else "—"


def _score_presentation(value: float | None) -> tuple[str, str]:
    """Use the PDF's five-colour scale and its documented model classes."""
    if value is None:
        return "#94a3b8", "Not available"
    # The report picks its coloured score bar by rounding half up (8.5 -> 9),
    # so decimal scores get the same colour and class as in the PDF.
    # Same tiers as checkml_score_tier() in ROBERT: <=2, <=4, <=6, <=8, above.
    score = max(0.0, min(10.0, float(np.floor(float(value) + 0.5))))
    if score <= 2:
        return "#ef4444", "Very weak"
    if score <= 4:
        return "#f97316", "Weak"
    if score <= 6:
        return "#eab308", "Moderate"
    if score <= 8:
        return "#67b7dc", "Strong"
    return "#2563eb", "Very strong"


def _warning_score_areas(warning: str) -> list[str]:
    """Map report-summary warnings to the score(s) that they describe.

    A warning about both scores (i.e. "...in Interpolation and Boundary
    robustness") is listed under both.
    """
    text = warning.casefold()
    is_boundary = "boundary" in text or "extrapolat" in text
    if is_boundary and "interpolation" in text:
        return ["interpolation", "boundary"]
    return ["boundary"] if is_boundary else ["interpolation"]


def _warning_cards(items: list[tuple[str, str]], empty_text: str) -> str:
    """Render compact report-summary warning cards for one diagnostic score."""
    cards: list[str] = []
    for warning, detail in items:
        severity = "fail" if detail == "severe" else "warning"
        state = "Severe warning" if detail == "severe" else "Moderate warning"
        cards.append(
            f'<article class="test-card {severity}">'
            f'<div class="test-state">! {state}</div>'
            f'<h4>{html.escape(warning)}</h4></article>'
        )
    if not cards:
        cards.append(
            '<article class="test-card pass">'
            '<div class="test-state">✓ Passed</div>'
            f'<h4>{html.escape(empty_text)}</h4></article>'
        )
    return "".join(cards)


SCORE_DOCS_URL = "https://robert.readthedocs.io/en/latest/Report/score.html"
DATABASE_DOCS_URL = "https://robert.readthedocs.io/en/latest/Report/checkml_database.html"


def _docs_link(anchor: str, text: str) -> str:
    """Link to one tab of the CheckML score documentation (same anchors as the PDF)."""
    url = f"{SCORE_DOCS_URL}#{anchor}" if anchor else SCORE_DOCS_URL
    return (
        f'<a href="{html.escape(url)}" target="_blank" '
        f'rel="noopener noreferrer">{html.escape(text)}</a>'
    )


def _captured_report_data(run_directory: Path) -> dict[str, dict]:
    """Report-summary values captured from ROBERT (see ROBERT_CAPTURE_RUNNER)."""
    try:
        payload = json.loads(
            (run_directory / "CheckML_report_data.json").read_text(encoding="utf-8")
        )
    except (OSError, UnicodeError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _report_data_for(report_path: Path, report_data: dict | None) -> dict:
    """Captured values of the report's own variant (No PFI / PFI)."""
    if not report_data:
        return {}
    name = report_path.name.lower()
    suffix = "No PFI" if "no_pfi" in name else "PFI" if "pfi" in name else None
    if suffix in report_data and isinstance(report_data[suffix], dict):
        return report_data[suffix]
    values = [value for value in report_data.values() if isinstance(value, dict)]
    return values[0] if len(values) == 1 else {}


def _score_unavailable_reason(data: dict) -> tuple[str, str, str] | None:
    """(plain-text reason, docs anchor, link text) when the score isn't available."""
    if not data or data.get("score_available", True):
        return None
    reason = data.get("unavailable_reason")
    protocols = ("protocols-followed-by-checkml", "Protocols followed by CheckML")
    if reason == "user_set":
        return (
            "the test set was chosen by the user (Set column) instead of CheckML's "
            "standardized ~20% split, which the score is calibrated for. Remove the Set "
            "column from the CSV and run CheckML again to obtain a score.",
            "model-evaluation-with-user-defined-data-partitions",
            "Model evaluation with user-defined data partitions",
        )
    if reason == "cv":
        return (
            f"this evaluation used {data.get('cv_type') or 'a custom CV'} instead of the "
            "standard 10x repeated 5-fold CV the score is calibrated for.",
            *protocols,
        )
    if reason == "split":
        return (
            "the test set was selected with a non-standard split method instead of the "
            "standardized split the score is calibrated for.",
            *protocols,
        )
    return (
        f"the test set has {data.get('n_test', '?')} point(s), not the standard ~20% "
        "split the score is calibrated for.",
        *protocols,
    )


_SCORE_UNAVAILABLE_NOTE = (
    "All the analyses, plots and warnings are still valid; only the 0-10 scores and "
    "their sub-scores are not shown."
)


def _score_unavailable_html(data: dict) -> str:
    """Same "Score not available" explanation as Section A of the PDF."""
    reason = _score_unavailable_reason(data)
    if reason is None:
        return ""
    text, anchor, link_text = reason
    return (
        '<div class="checkml-note-card score-unavailable-card">'
        '<div class="note-title">Score not available</div>'
        f'<p>{html.escape(text)} {_SCORE_UNAVAILABLE_NOTE} More details: '
        f'{_docs_link(anchor, link_text)}.</p></div>'
    )


def _subscore_colour(value: float | None, maximum: float) -> str:
    """Same four-colour scale as the 0-2 bars of the PDF, applied to the fraction."""
    if value is None or maximum <= 0:
        return "#94a3b8"
    fraction = max(0.0, min(1.0, float(value) / float(maximum)))
    if fraction < 0.25:
        return "#ef4444"
    if fraction < 0.5:
        return "#f97316"
    if fraction < 0.75:
        return "#67b7dc"
    return "#2563eb"


def _boundary_subscores_html(data: dict) -> str:
    """The three boundary robustness sub-scores of Section A (high y, low y, descriptors)."""
    rows = data.get("boundary_subscores") if data else None
    if not rows:
        return ""
    available = data.get("score_available", True)
    items: list[str] = []
    for row in rows:
        value = _json_float(row.get("value"))
        maximum = float(row.get("maximum") or 0) or 1.0
        shown = value is not None and available
        colour = _subscore_colour(value, maximum) if shown else "#94a3b8"
        width = 0.0 if value is None else max(0.0, min(100.0, 100 * value / maximum))
        value_text = f"{value:.1f} / {maximum:g}" if shown else "N/A"
        items.append(
            '<div class="subscore-row">'
            f'<div class="subscore-head"><span>{html.escape(str(row.get("label", "")))}</span>'
            f'<strong style="color:{colour}">{value_text}</strong></div>'
            '<div class="subscore-bar">'
            f'<span style="width:{width:.0f}%; background:{colour};'
            f'{"" if shown else " opacity:.35;"}"></span></div></div>'
        )
    return (
        '<div class="subscore-card">'
        '<div class="note-title">Boundary robustness sub-scores</div>'
        f'{"".join(items)}'
        f'<p class="subscore-help">Sum of items 1a-1c, 2a-2c and 3 of Section B of the '
        f'report. {_docs_link("boundary-robustness-0-to-10-for-regression-only", "How are they calculated?")}</p>'
        '</div>'
    )


def _json_float(value: object) -> float | None:
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return number if np.isfinite(number) else None


_DIAGNOSTIC_STYLE = {
    "Pass": ("#15803d", "&#10003;"),
    "Unclear": ("#a16207", "!"),
    "Warning": ("#b91c1c", "&#10005;"),
    "N/A": ("#64748b", "&minus;"),
}


def _cv_test_diagnostic_html(data: dict) -> str:
    """CV-Test Split Diagnostic box (pages 1 and 2 of the report)."""
    diagnostic = data.get("cv_test_diagnostic") if data else None
    if not diagnostic:
        return ""
    metric = html.escape(str(diagnostic.get("metric") or "CV metric"))
    if diagnostic.get("missing"):
        results = '<p>The full-data or partition CV metrics are missing in this run.</p>'
    else:
        lines = []
        for row in diagnostic.get("rows", []):
            status = str(row.get("status", "N/A"))
            colour, icon = _DIAGNOSTIC_STYLE.get(status, _DIAGNOSTIC_STYLE["N/A"])
            lines.append(
                f'<div class="diag-row" style="color:{colour}">'
                f'<span class="diag-icon" style="background:{colour}">{icon}</span>'
                f'<strong>{html.escape(status)}</strong> · {html.escape(str(row.get("label", "")))}: '
                f'{html.escape(str(row.get("value", "")))}</div>'
            )
        results = f'<p class="diag-caption">{metric} difference vs. full-data CV:</p>{"".join(lines)}'
    return (
        '<div class="checkml-note-card">'
        '<div class="note-title">CV-Test Split Diagnostic</div>'
        f'<p>Effect of holding out 20% of the data as a test set ({metric} with 80% vs. '
        f'100% of the data).</p>{results}'
        '<p class="diag-legend"><strong style="color:#15803d">Pass:</strong> this sub-score is reliable. '
        '<strong style="color:#a16207">Unclear:</strong> potentially unreliable sub-score, use it with '
        'caution and further assess that aspect of your model with your own analyses. '
        '<strong style="color:#b91c1c">Warning:</strong> unreliable sub-score, do not use it and assess '
        f'that aspect of your model with your own analyses. '
        f'{_docs_link("cv-test-split-diagnostic", "More details")}.</p></div>'
    )


def _considerations_html() -> str:
    """'Considerations when using CheckML' box of page 1 of the report."""
    return (
        '<div class="checkml-note-card">'
        '<div class="note-title">Considerations when using CheckML</div>'
        '<p><u>Scores reflect your model, not an exact copy.</u> CheckML retrains your '
        'model with standardized (not user-defined) splits and CV, so scores closely '
        'reflect, but do not exactly match, its performance. '
        f'{_docs_link("protocols-followed-by-checkml", "More details")}.</p>'
        '<p><u>Scores are indicative.</u> A low score does not make a model unusable: '
        'assess whether the limitation matters for its intended use. '
        f'{_docs_link("overview-and-considerations", "More details")}.</p></div>'
    )


def _diagnostic_dashboard(
    report_paths: list[Path] | None,
    state: str = "empty",
    problem_type: str | None = None,
    captured_warnings: dict[str, list[str]] | None = None,
    report_data: dict | None = None,
    version_text: str = "",
) -> str:
    if not report_paths:
        messages = {
            "running": "CheckML is evaluating the model. Scores and warnings will appear here.",
            "error": "No diagnostic could be generated. Open the live log to see the error.",
            "empty": "Run CheckML to see both scores and the resulting warnings.",
        }
        return (
            '<div class="checkml-dashboard"><div class="empty-check-card">'
            f"{html.escape(messages.get(state, messages['empty']))}</div></div>"
        )

    model_blocks: list[str] = []
    for report_path in report_paths:
        diagnostic = _parse_report_diagnostic(report_path)
        data = _report_data_for(report_path, report_data)
        # values captured from ROBERT take priority over the PDF text
        for key in ("interpolation_score", "boundary_score"):
            if data.get(key) is not None:
                diagnostic[key] = data[key]
        score_available = data.get("score_available", True)
        if not score_available:
            # same as the PDF: no number or tier when the score isn't calibrated
            diagnostic["interpolation_score"] = diagnostic["boundary_score"] = None
        interpolation_colour, interpolation_rating = _score_presentation(
            diagnostic["interpolation_score"]
        )
        classification = str(problem_type or "").strip().lower() == "classification"
        boundary_colour, boundary_rating = _score_presentation(
            diagnostic["boundary_score"]
        )
        score_text = {
            key: (_format_score(diagnostic[key]) if score_available else "N/A")
            for key in ("interpolation_score", "boundary_score")
        }
        severe_warnings, moderate_warnings = _report_warnings(
            diagnostic, captured_warnings
        )

        # Keep the report-summary warnings only, while placing each warning
        # directly below the score it qualifies. Boundary/extrapolation
        # warnings form the boundary group; all other report warnings concern
        # interpolation quality.
        score_warnings: dict[str, list[tuple[str, str]]] = {
            "interpolation": [],
            "boundary": [],
        }
        for warning in severe_warnings:
            for area in _warning_score_areas(warning):
                score_warnings[area].append((warning, "severe"))
        for warning in moderate_warnings:
            for area in _warning_score_areas(warning):
                score_warnings[area].append((warning, "moderate"))
        extraction_note = "" if diagnostic["text_available"] else (
            '<p class="extraction-note"><strong>PDF text could not be extracted.</strong> '
            'Use the report below.</p>'
        )

        # Radar plot of the 0-2 components behind each score (same image as
        # page 1 of the report), at the end of its score column.
        radar_images = diagnostic.get("radar_images") or {}

        def radar_figure(key: str, title: str) -> str:
            uri = _image_data_uri(radar_images.get(key))
            if not uri:
                return ""
            return (
                '<figure class="radar-figure">'
                f'<img src="{uri}" alt="{html.escape(title)}" loading="lazy">'
                '</figure>'
            )

        interpolation_radar_html = radar_figure(
            "interpolation", "Interpolation score components"
        )
        boundary_radar_html = radar_figure(
            "boundary", "Boundary robustness score components"
        )
        if classification:
            boundary_card = (
                '<div class="score-card boundary-score score-disabled" '
                'style="--score-color:#64748b">'
                '<span class="score-title">Boundary robustness<br>'
                '(related to extrapolation)</span>'
                '<span class="score-disabled-value">Disabled for classification</span>'
                '</div>'
            )
        else:
            boundary_card = (
                f'<div class="score-card boundary-score" style="--score-color:{boundary_colour}">'
                '<span class="score-title">Boundary robustness<br>(related to extrapolation)</span>'
                f'<span class="score-value">{score_text["boundary_score"]}</span>'
                '<span class="score-denominator">out of 10</span>'
                f'<span class="score-rating">{html.escape(boundary_rating)}</span></div>'
            )
        if classification:
            # Boundary robustness is not evaluated for classification, so it
            # must not be presented as a successful test or warning-free area.
            boundary_section = (
                '<section class="score-warning-column">'
                f'{boundary_card}'
                '</section>'
            )
        else:
            boundary_warnings_html = ""
            if score_warnings["boundary"]:
                boundary_warnings_html = (
                    '<h3 class="score-warnings-heading">Boundary robustness warnings</h3>'
                    '<div class="score-warning-list">'
                    f'{_warning_cards(score_warnings["boundary"], "")}'
                    '</div>'
                )
            boundary_section = (
                '<section class="score-warning-column">'
                f'{boundary_card}'
                f'{_boundary_subscores_html(data)}'
                f'{boundary_warnings_html}'
                f'{boundary_radar_html}'
                '</section>'
            )

        version_html = (
            f'<p class="checkml-version-line">Evaluated with {html.escape(version_text)}</p>'
            if version_text else ""
        )
        model_blocks.append(
            '<section class="model-diagnostic">'
            f'<h2>{html.escape(str(diagnostic["label"]))}</h2>'
            f'{version_html}'
            f'{_score_unavailable_html(data)}'
            '<div class="checkml-summary score-warning-summary">'
            '<section class="score-warning-column">'
            f'<div class="score-card interpolation-score" style="--score-color:{interpolation_colour}">'
            '<span class="score-title">Interpolation</span>'
            f'<span class="score-value">{score_text["interpolation_score"]}</span>'
            '<span class="score-denominator">out of 10</span>'
            f'<span class="score-rating">{html.escape(interpolation_rating)}</span></div>'
            f'{extraction_note}'
            '<h3 class="score-warnings-heading">Interpolation warnings</h3>'
            '<div class="score-warning-list">'
            f'{_warning_cards(score_warnings["interpolation"], "No interpolation warnings were detected.")}'
            f'</div>{interpolation_radar_html}</section>'
            f'{boundary_section}</div>'
            '<div class="checkml-notes-row">'
            f'{_cv_test_diagnostic_html(data)}'
            f'{_considerations_html()}'
            '</div>'
            '<p class="checkml-help-link">'
            'The radar plots break each score into its 0-2 components (page 1 of '
            'the PDF report). Every warning is also listed on page 2 (Results '
            'summary), and the section in brackets (e.g. Section B.1) is where '
            'the report explains it. What each warning means and how to address it: '
            f'{_docs_link("list-of-warnings", "List of warnings")}.'
            '</p>'
            '<p class="score-documentation-link">'
            'Want to know how these scores are calculated? '
            '<a href="https://robert.readthedocs.io/en/latest/Report/score.html" '
            'target="_blank" rel="noopener noreferrer">CheckML score</a>.'
            '</p>'
            + '</section>'
        )

    return f'<div class="checkml-dashboard">{"".join(model_blocks)}</div>'


def _results_summary_pdf(
    report_values: str | Path | list[str] | list[Path] | None,
    training_csv: str | None,
    target: str | None,
    names: str | None,
    smiles_column: str | None,
    problem_type: str,
    model_source: str,
    sklearn_model: str | None,
    model_parameter_table: pd.DataFrame | list[list[object]] | None,
    model_params_csv: str | None,
    model_file: str | None,
) -> gr.File:
    """Create a consistently formatted PDF summary, independent of browser print CSS."""
    if isinstance(report_values, (str, Path)):
        candidates = [report_values]
    elif isinstance(report_values, (list, tuple)):
        candidates = list(report_values)
    else:
        candidates = []
    reports = [Path(str(value)) for value in candidates if Path(str(value)).is_file()]
    if not reports:
        return gr.File(value=None, visible=False)

    captured_summary: dict[str, list[str]] = {"severe": [], "moderate": []}
    for report in reports:
        # Same cleaning as the web dashboard (drops colour codes and headings).
        payload = _captured_warning_summary(report.parent)
        for severity in captured_summary:
            captured_summary[severity] = _merge_report_warnings(
                captured_summary[severity], payload[severity]
            )
    # report values captured from ROBERT and the CheckML version (see run_evaluate)
    report_data = _captured_report_data(reports[0].parent)
    version_text = str(report_data.get("_version") or "")

    output_directory = REPORT_ROOT / "result_summaries"
    output_directory.mkdir(parents=True, exist_ok=True)
    output_path = output_directory / f"CheckML_results_summary_{int(time.time())}.pdf"
    page_width, page_height = A4
    margin = 42
    content_width = page_width - (2 * margin)
    document = canvas.Canvas(str(output_path), pagesize=A4)

    navy = colors.HexColor("#172554")
    indigo = colors.HexColor("#4f46e5")
    muted = colors.HexColor("#475569")
    pale = colors.HexColor("#f8fafc")
    severe = colors.HexColor("#ef4444")
    moderate = colors.HexColor("#f59e0b")

    def new_page() -> float:
        document.setFillColor(pale)
        document.rect(0, 0, page_width, page_height, fill=1, stroke=0)
        document.setFillColor(navy)
        document.rect(0, page_height - 88, page_width, 88, fill=1, stroke=0)
        document.setFillColor(colors.white)
        document.setFont("Helvetica-Bold", 20)
        document.drawString(margin, page_height - 43, "CheckML results summary")
        document.setFont("Helvetica", 9)
        document.drawString(margin, page_height - 61, "Concise complement to the complete CheckML report")
        if version_text:
            document.drawString(margin, page_height - 74, f"Evaluated with {version_text}")
        return page_height - 112

    def ensure_space(y: float, needed: float) -> float:
        if y - needed >= 38:
            return y
        document.showPage()
        return new_page()

    def lines(text: object, font: str, size: float, width: float) -> list[str]:
        return simpleSplit(str(text), font, size, width)

    def note_box(y: float, title: str, paragraphs: list[tuple[str, str]]) -> float:
        """Grey box like the ones of the report: (text, hex colour) paragraphs."""
        wrapped = [
            (line, colour)
            for text, colour in paragraphs
            for line in lines(text, "Helvetica", 8.5, content_width - 24)
        ]
        height = 30 + 11 * len(wrapped)
        y = ensure_space(y, height + 10)
        document.setFillColor(colors.HexColor("#f1f5f9"))
        document.setStrokeColor(colors.HexColor("#cbd5e1"))
        document.roundRect(margin, y - height, content_width, height, 6, fill=1, stroke=1)
        document.setFillColor(navy)
        document.setFont("Helvetica-Bold", 10)
        document.drawString(margin + 12, y - 17, title)
        document.setFont("Helvetica", 8.5)
        line_y = y - 31
        for line, colour in wrapped:
            document.setFillColor(colors.HexColor(colour))
            document.drawString(margin + 12, line_y, line)
            line_y -= 11
        return y - height - 12

    y = new_page()
    try:
        dataset = _read_csv(training_csv) if training_csv else pd.DataFrame()
    except (OSError, ValueError, pd.errors.ParserError):
        dataset = pd.DataFrame()
    excluded_columns = {value for value in (target, names, smiles_column) if value}
    descriptor_names = [
        column for column in dataset.columns
        if column not in excluded_columns and pd.api.types.is_numeric_dtype(dataset[column])
    ]
    target_series = dataset[target] if target and target in dataset.columns else pd.Series(dtype=float)
    if problem_type == "Classification":
        class_counts = target_series.value_counts(dropna=False)
        distribution = "; ".join(
            f"{value}: {count}" for value, count in class_counts.items()
        ) or "No target values available"
    else:
        numeric_target = pd.to_numeric(target_series, errors="coerce").dropna()
        if numeric_target.empty:
            distribution = "No numeric target values available"
        else:
            distribution = (
                f"n = {len(numeric_target):,}; range = {numeric_target.min():.4g} to "
                f"{numeric_target.max():.4g}; mean = {numeric_target.mean():.4g}; "
                f"SD = {numeric_target.std(ddof=0):.4g}"
            )

    model_label = model_source
    parameters = pd.DataFrame()
    picker_defaults = False
    try:
        if model_source == MODEL_SOURCE_PICKER:
            model_label = sklearn_model or "scikit-learn estimator"
            picker_defaults = True
            override_values: dict[str, str] = {}
            if model_parameter_table is not None:
                parameter_frame = (
                    model_parameter_table.copy()
                    if isinstance(model_parameter_table, pd.DataFrame)
                    else pd.DataFrame(model_parameter_table)
                )
                if not parameter_frame.empty and len(parameter_frame.columns) >= 2:
                    name_column = parameter_frame.columns[0]
                    value_column = parameter_frame.columns[1]
                    for _, row in parameter_frame.iterrows():
                        name = str(row.get(name_column, "")).strip()
                        raw_value = row.get(value_column, "")
                        value = "" if pd.isna(raw_value) else str(raw_value).strip()
                        if name and value:
                            override_values[name] = value
            parameters = pd.DataFrame(
                [
                    [name, override_values.get(name, ""), default]
                    for name, _, default in _constructor_parameter_rows(
                        sklearn_model, problem_type
                    )
                ],
                columns=["Parameter", "Your value (optional)", "Default if blank"],
            )
        elif model_source == MODEL_SOURCE_CSV and model_params_csv:
            model_label = f"Hyperparameters CSV: {Path(model_params_csv).name}"
            parameters = _read_model_params_csv(model_params_csv)
        elif model_source == MODEL_SOURCE_FILE and model_file:
            model_label = f"Saved scikit-learn model: {Path(model_file).name}"
        elif model_source == MODEL_SOURCE_DEFAULT:
            model_label = "Multivariate linear model (MVL)"
    except (OSError, ValueError, TypeError):
        parameters = pd.DataFrame()

    document.setFillColor(colors.HexColor("#eef2ff"))
    document.roundRect(margin, y - 136, content_width, 136, 9, fill=1, stroke=0)
    document.setFillColor(navy)
    document.setFont("Helvetica-Bold", 13)
    document.drawString(margin + 14, y - 20, "Evaluation setup")
    setup_lines = [
        f"Dataset: {Path(training_csv).name if training_csv else 'Not available'}",
        f"Datapoints: {len(dataset):,} | Final numerical descriptors: {len(descriptor_names):,}",
        f"Target: {target or 'Not selected'} | Name / ID: {names or 'Not selected'}",
        f"SMILES column: {smiles_column or 'Not used'} | Problem type: {problem_type}",
        f"Model: {model_label}",
    ]
    document.setFont("Helvetica", 9.5)
    line_y = y - 38
    for setup_line in setup_lines:
        document.drawString(margin + 14, line_y, setup_line)
        line_y -= 17
    y -= 151

    y = ensure_space(y, 74)
    document.setFillColor(navy)
    document.setFont("Helvetica-Bold", 13)
    document.drawString(margin, y, "Target distribution")
    document.setFillColor(colors.white)
    document.setStrokeColor(colors.HexColor("#cbd5e1"))
    document.roundRect(margin, y - 48, content_width, 35, 6, fill=1, stroke=1)
    document.setFillColor(muted)
    document.setFont("Helvetica", 9.5)
    distribution_lines = lines(distribution, "Helvetica", 9.5, content_width - 20)
    distribution_y = y - 27
    for distribution_line in distribution_lines[:2]:
        document.drawString(margin + 10, distribution_y, distribution_line)
        distribution_y -= 12
    y -= 65

    if not parameters.empty:
        y = ensure_space(y, 76)
        document.setFillColor(navy)
        document.setFont("Helvetica-Bold", 13)
        document.drawString(margin, y, "Model hyperparameters")
        y -= 16
        if picker_defaults:
            has_overrides = parameters["Your value (optional)"].astype(str).str.strip().ne("").any()
            document.setFillColor(muted)
            document.setFont("Helvetica", 8.5)
            document.drawString(
                margin, y,
                "Custom values are shown in 'Your value (optional)'. "
                + ("Blank entries use the displayed scikit-learn defaults." if has_overrides
                   else "No custom values were entered; all scikit-learn defaults below are used."),
            )
            y -= 15
            table_columns = ["Parameter", "Your value (optional)", "Default if blank"]
            table_widths = [content_width * .48, content_width * .24, content_width * .28]
        else:
            table_columns = list(parameters.columns[:2])
            table_widths = [content_width * .42, content_width * .58]
        header_height = 24
        y = ensure_space(y, header_height + 24)
        x = margin
        for column, width in zip(table_columns, table_widths):
            document.setFillColor(navy)
            document.rect(x, y - header_height, width, header_height, fill=1, stroke=0)
            document.setFillColor(colors.white)
            document.setFont("Helvetica-Bold", 8)
            for line_index, header_line in enumerate(lines(column, "Helvetica-Bold", 8, width - 10)[:2]):
                document.drawString(x + 5, y - 14 - line_index * 9, header_line)
            x += width
        y -= header_height
        for _, parameter in parameters.iterrows():
            cell_lines = [
                lines(
                    ("—" if picker_defaults and column == "Your value (optional)" and not str(parameter.get(column, "")).strip() else parameter.get(column, "")),
                    "Helvetica", 8.5, width - 10,
                )[:2]
                for column, width in zip(table_columns, table_widths)
            ]
            row_height = max(22, 8 + max(len(value) for value in cell_lines) * 10)
            y = ensure_space(y, row_height + 2)
            x = margin
            for value_lines, width in zip(cell_lines, table_widths):
                document.setFillColor(colors.white)
                document.setStrokeColor(colors.HexColor("#cbd5e1"))
                document.rect(x, y - row_height, width, row_height, fill=1, stroke=1)
                document.setFillColor(muted)
                document.setFont("Helvetica", 8.5)
                for line_index, value_line in enumerate(value_lines):
                    document.drawString(x + 5, y - 13 - line_index * 10, value_line)
                x += width
            y -= row_height
        y -= 10

    for index, report_path in enumerate(reports):
        diagnostic = _parse_report_diagnostic(report_path)
        is_classification = problem_type.strip().lower() == "classification"
        data = _report_data_for(report_path, report_data)
        # values captured from ROBERT take priority over the PDF text
        for key in ("interpolation_score", "boundary_score"):
            if data.get(key) is not None:
                diagnostic[key] = data[key]
        score_available = data.get("score_available", True)
        severe_warnings, moderate_warnings = _report_warnings(
            diagnostic, captured_summary
        )
        # No written verdict: ROBERT dropped the "Overall assessment" because it
        # flipped on tiny score changes. Scores, radars and warnings remain.
        radar_images = diagnostic.get("radar_images") or {}
        radar_height = 165 if radar_images else 0
        y = ensure_space(y, 30 + 134 + 60)
        document.setFillColor(navy)
        document.setFont("Helvetica-Bold", 16)
        document.drawString(margin, y, str(diagnostic["label"]))
        y -= 16
        unavailable = _score_unavailable_reason(data)
        if unavailable is not None:
            text, anchor, link_text = unavailable
            y = note_box(y, "Score not available", [
                (f"{text[0].upper()}{text[1:]} {_SCORE_UNAVAILABLE_NOTE}", "#334155"),
                (f"More details: {link_text} ({SCORE_DOCS_URL}#{anchor})", "#2563eb"),
            ])
            y = ensure_space(y, 134 + 60)

        card_gap = 12
        card_width = (content_width - card_gap) / 2
        score_items = [("Interpolation", diagnostic["interpolation_score"])]
        if is_classification:
            score_items.append(("Boundary robustness", None))
        else:
            score_items.append(("Boundary robustness", diagnostic["boundary_score"]))
        for card_index, (title, score) in enumerate(score_items):
            x = margin + (card_index * (card_width + card_gap))
            colour, rating = _score_presentation(score)
            document.setFillColor(colors.white)
            document.setStrokeColor(
                colors.HexColor(colour) if score is not None and score_available else muted
            )
            document.setLineWidth(2)
            document.roundRect(x, y - 112, card_width, 112, 9, fill=1, stroke=1)
            document.setFillColor(navy)
            document.setFont("Helvetica-Bold", 12)
            document.drawCentredString(x + card_width / 2, y - 24, title)
            if card_index == 1 and is_classification:
                document.setFillColor(muted)
                document.setFont("Helvetica-Bold", 11)
                document.drawCentredString(x + card_width / 2, y - 63, "Disabled for classification")
            elif score is None or not score_available:
                # same as the report: no number or tier when the score isn't available
                document.setFillColor(muted)
                document.setFont("Helvetica-Bold", 30)
                document.drawCentredString(x + card_width / 2, y - 62, "N/A")
                document.setFont("Helvetica-Bold", 10)
                document.drawCentredString(x + card_width / 2, y - 96, "Not available")
            else:
                document.setFillColor(colors.HexColor(colour))
                document.setFont("Helvetica-Bold", 30)
                document.drawCentredString(x + card_width / 2, y - 62, _format_score(score))
                document.setFont("Helvetica", 9)
                document.drawCentredString(x + card_width / 2, y - 78, "out of 10")
                document.setFont("Helvetica-Bold", 10)
                document.drawCentredString(x + card_width / 2, y - 96, rating)
        y -= 134

        # the three boundary robustness sub-scores of Section A (regression only)
        subscores = data.get("boundary_subscores") or []
        if subscores and not is_classification:
            parts = []
            for row in subscores:
                value = _json_float(row.get("value"))
                shown = f"{value:.1f} / {float(row.get('maximum') or 0):g}" if (
                    value is not None and score_available) else "N/A"
                parts.append(f"{row.get('label', '')}: {shown}")
            y = note_box(y, "Boundary robustness sub-scores", [(" | ".join(parts), "#334155")])

        warning_groups: list[tuple[str, list[tuple[str, str, colors.Color]]]] = []
        interpolation_warnings = [
            ("Severe warning", warning, severe)
            for warning in severe_warnings
            if "interpolation" in _warning_score_areas(warning)
        ] + [
            ("Moderate warning", warning, moderate)
            for warning in moderate_warnings
            if "interpolation" in _warning_score_areas(warning)
        ]
        warning_groups.append(("Interpolation warnings", interpolation_warnings))
        if not is_classification:
            boundary_warnings = [
                ("Severe warning", warning, severe)
                for warning in severe_warnings
                if "boundary" in _warning_score_areas(warning)
            ] + [
                ("Moderate warning", warning, moderate)
                for warning in moderate_warnings
                if "boundary" in _warning_score_areas(warning)
            ]
            warning_groups.append(("Boundary robustness warnings", boundary_warnings))
        warning_gap = 12
        warning_width = (
            content_width - warning_gap * (len(warning_groups) - 1)
        ) / len(warning_groups)
        warning_heights: list[float] = []
        for _, group_warnings in warning_groups:
            if not group_warnings:
                warning_heights.append(46)
                continue
            total_height = 0.0
            for _, warning, _ in group_warnings:
                warning_lines = lines(warning, "Helvetica-Bold", 8.5, warning_width - 18)
                total_height += max(33, 21 + len(warning_lines) * 10) + 6
            warning_heights.append(total_height)
        warnings_height = max(warning_heights) if warning_heights else 46
        y = ensure_space(y, 36 + warnings_height)
        document.setFillColor(navy)
        document.setFont("Helvetica-Bold", 13)
        document.drawString(margin, y, "Warnings")
        cards_top = y - 17
        for group_index, (group_title, group_warnings) in enumerate(warning_groups):
            x = margin + group_index * (warning_width + warning_gap)
            document.setFillColor(navy)
            document.setFont("Helvetica-Bold", 9.5)
            document.drawString(x, cards_top, group_title)
            card_y = cards_top - 8
            if not group_warnings:
                document.setFillColor(colors.HexColor("#e2e8f0"))
                document.roundRect(x, card_y - 30, warning_width, 30, 5, fill=1, stroke=0)
                document.setFillColor(muted)
                document.setFont("Helvetica", 8.5)
                document.drawString(x + 8, card_y - 18, "No warnings listed in the report.")
                continue
            for warning_type, warning, colour in group_warnings:
                warning_lines = lines(warning, "Helvetica-Bold", 8.5, warning_width - 18)
                box_height = max(33, 21 + len(warning_lines) * 10)
                document.setFillColor(colour)
                document.roundRect(x, card_y - box_height, warning_width, box_height, 5, fill=1, stroke=0)
                document.setFillColor(colors.white)
                document.setFont("Helvetica-Bold", 8)
                document.drawString(x + 8, card_y - 12, warning_type.upper())
                document.setFont("Helvetica-Bold", 8.5)
                line_y = card_y - 23
                for line in warning_lines:
                    document.drawString(x + 8, line_y, line)
                    line_y -= 10
                card_y -= box_height + 6
        y -= warnings_height + 34

        # Radar plot of the 0-2 components of each score (as on page 1 of the
        # report), after the warnings, in the column of its score;
        # classification only has the interpolation one.
        if radar_images:
            y = ensure_space(y, radar_height)
            image_height = radar_height - 10
            image_width = image_height * 270 / 215
            for card_index, key in enumerate(("interpolation", "boundary")):
                image_path = radar_images.get(key)
                if image_path is None:
                    continue
                x = margin + card_index * (card_width + card_gap)
                try:
                    document.drawImage(
                        str(image_path),
                        x + (card_width - image_width) / 2,
                        y - image_height,
                        width=image_width,
                        height=image_height,
                        preserveAspectRatio=True,
                        mask="auto",
                    )
                except Exception:
                    continue
            y -= radar_height + 10

        # CV-Test Split Diagnostic (same box as pages 1 and 2 of the report)
        cv_diagnostic = data.get("cv_test_diagnostic")
        if cv_diagnostic:
            metric = str(cv_diagnostic.get("metric") or "CV metric")
            paragraphs = [(
                f"Effect of holding out 20% of the data as a test set ({metric} with 80% "
                f"vs. 100% of the data). {metric} difference vs. full-data CV:", "#334155")]
            if cv_diagnostic.get("missing"):
                paragraphs.append(("The full-data or partition CV metrics are missing in this run.", "#64748b"))
            status_colours = {"Pass": "#15803d", "Unclear": "#a16207", "Warning": "#b91c1c"}
            for row in cv_diagnostic.get("rows", []):
                status = str(row.get("status", "N/A"))
                paragraphs.append((
                    f"{status} · {row.get('label', '')}: {row.get('value', '')}",
                    status_colours.get(status, "#64748b"),
                ))
            paragraphs += [
                ("Pass: this sub-score is reliable. Unclear: potentially unreliable sub-score, "
                 "use it with caution and further assess that aspect of your model with your "
                 "own analyses. Warning: unreliable sub-score, do not use it and assess that "
                 "aspect of your model with your own analyses.", "#475569"),
                (f"More details: {SCORE_DOCS_URL}#cv-test-split-diagnostic", "#2563eb"),
            ]
            y = note_box(y, "CV-Test Split Diagnostic", paragraphs)
        if index < len(reports) - 1:
            document.showPage()
            y = new_page()

    # "Considerations when using CheckML" (page 1 of the report)
    y = note_box(y, "Considerations when using CheckML", [
        ("Scores reflect your model, not an exact copy: CheckML retrains your model with "
         "standardized (not user-defined) splits and CV, so scores closely reflect, but do "
         "not exactly match, its performance.", "#334155"),
        (f"More details: {SCORE_DOCS_URL}#protocols-followed-by-checkml", "#2563eb"),
        ("Scores are indicative: a low score does not make a model unusable; assess whether "
         "the limitation matters for its intended use.", "#334155"),
        (f"More details: {SCORE_DOCS_URL}#overview-and-considerations", "#2563eb"),
    ])

    y = ensure_space(y, 62)
    document.setFillColor(colors.HexColor("#e0f2fe"))
    document.roundRect(margin, y - 43, content_width, 43, 7, fill=1, stroke=0)
    document.setFillColor(colors.HexColor("#0f172a"))
    document.setFont("Helvetica-Bold", 10)
    document.drawString(margin + 12, y - 17, "About this PDF")
    document.setFont("Helvetica", 8.8)
    document.drawString(
        margin + 12, y - 31,
        "This concise summary complements the complete CheckML report(s), which contain all analyses and studies.",
    )
    document.setFillColor(muted)
    document.setFont("Helvetica", 8)
    document.drawRightString(page_width - margin, 22, "Generated by CheckML")
    document.save()
    return gr.File(value=str(output_path), visible=True)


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
    if problem_type == "Classification" and view == INTERACTIVE_VIEWS[0]:
        # An observed-vs-predicted scatter collapses classification results into
        # a handful of corners. A confusion matrix retains the full result and
        # exposes the cases in each observed/predicted combination on hover.
        actual_labels = dataframe["__actual"].fillna("Missing").astype(str)
        predicted_labels = dataframe["__predicted"].fillna("Missing").astype(str)
        labels = list(dict.fromkeys(actual_labels.tolist() + predicted_labels.tolist()))
        matrix = [[0 for _ in labels] for _ in labels]
        cell_points: list[list[list[str]]] = [
            [[] for _ in labels] for _ in labels
        ]
        label_index = {label: index for index, label in enumerate(labels)}
        for row_index, (actual, predicted) in enumerate(zip(actual_labels, predicted_labels)):
            actual_index = label_index[actual]
            predicted_index = label_index[predicted]
            matrix[actual_index][predicted_index] += 1
            identifier = html.escape(str(dataframe.iloc[row_index]["__id"]))
            set_name = html.escape(str(dataframe.iloc[row_index]["__set"]))
            cell_points[actual_index][predicted_index].append(
                f"{identifier} ({set_name})"
            )

        hover_details: list[list[str]] = []
        for row in cell_points:
            detail_row: list[str] = []
            for points in row:
                preview = "<br>".join(points[:18])
                remainder = len(points) - len(points[:18])
                if remainder:
                    preview += f"<br>… and {remainder} more"
                detail_row.append(f"Datapoints:<br>{preview or 'None'}")
            hover_details.append(detail_row)

        figure = go.Figure(
            data=go.Heatmap(
                x=labels,
                y=labels,
                z=matrix,
                customdata=hover_details,
                colorscale=[[0, "#eff6ff"], [0.5, "#60a5fa"], [1, "#1d4ed8"]],
                hovertemplate=(
                    "Observed: %{y}<br>Predicted: %{x}<br>Cases: %{z}<br>"
                    "%{customdata}<extra></extra>"
                ),
                colorbar={"title": "Cases"},
            )
        )
        figure.update_layout(
            title={
                "text": f"Confusion matrix · {source.replace('PREDICT/', '')}",
                "x": 0.02,
                "font": {"color": "#111827", "size": 16},
            },
            height=540,
            margin={"l": 95, "r": 70, "t": 65, "b": 90},
            paper_bgcolor="#ffffff",
            plot_bgcolor="#ffffff",
            font={"color": "#111827"},
            hoverlabel={
                "bgcolor": "#ffffff",
                "bordercolor": "#111827",
                "font": {"color": "#111827", "size": 13},
                "align": "left",
            },
            uirevision=f"{source}:{view}",
            xaxis={**_report_axis("Predicted class"), "side": "bottom"},
            yaxis={**_report_axis("Observed class"), "autorange": "reversed"},
        )
        return figure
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
    prediction_error_y: dict[str, object] | None = None

    if view == "Observed vs predicted":
        if numeric_plot:
            x_values = actual_numeric.tolist()
            y_values = predicted_numeric.tolist()
            range_values = x_values + y_values
            prediction_sd = pd.to_numeric(dataframe["__sd"], errors="coerce")
            if problem_type == "Regression" and prediction_sd.notna().any():
                ci_half_width = prediction_sd.abs() * 2
                prediction_error_y = {
                    "type": "data",
                    "array": ci_half_width.fillna(0).tolist(),
                    "visible": True,
                    "color": "rgba(17,24,39,.58)",
                    "thickness": 1.15,
                    "width": 3,
                }
                range_values += (
                    predicted_numeric - ci_half_width.fillna(0)
                ).tolist()
                range_values += (
                    predicted_numeric + ci_half_width.fillna(0)
                ).tolist()
                guide_annotations.append(
                    {
                        "text": "Prediction uncertainty: ±2 SD",
                        "x": 0.01,
                        "xref": "paper",
                        "y": 0.99,
                        "yref": "paper",
                        "showarrow": False,
                        "font": {"color": "#111827", "size": 11},
                        "xanchor": "left",
                        "yanchor": "top",
                        "bgcolor": "rgba(255,255,255,.78)",
                    }
                )
            axis_min = min(range_values)
            axis_max = max(range_values)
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
                    "line": {"color": "#111827", "dash": "dash", "width": 1.35},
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
                    "line": {"color": "#111827", "dash": "dash", "width": 1.35},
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
                "The outlier values were not captured for this model."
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
                "text": f"Outlier threshold: ±{threshold:g} SD",
                "x": 0.01,
                "xref": "paper",
                "y": 0.99,
                "yref": "paper",
                "showarrow": False,
                "font": {"color": "#111827", "size": 11},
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
                "The Williams-plot values were not captured for this model."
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
                "font": {"color": "#111827", "size": 11},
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
        "CV": "#2563eb",
        "Test": "#ef4444",
        "External": "#ef4444",
        "Typical 80%": "#2563eb",
        "High leverage 20%": "#ef4444",
        "Unassigned": "#64748b",
    }
    discovered_sets = list(dict.fromkeys(plot_sets.tolist()))
    fallback_colours = ["#2563eb", "#ef4444"]
    colour_map = {
        set_name: palette.get(set_name, fallback_colours[index % len(fallback_colours)])
        for index, set_name in enumerate(discovered_sets)
    }

    figure = go.Figure()
    for set_name in discovered_sets:
        indices = [
            index for index, value in enumerate(plot_sets.tolist()) if value == set_name
        ]
        set_error_y = None
        if prediction_error_y is not None:
            set_error_y = dict(prediction_error_y)
            error_values = prediction_error_y.get("array", [])
            set_error_y["array"] = [error_values[index] for index in indices]
        figure.add_trace(
            go.Scatter(
                x=[x_values[index] for index in indices],
                y=[y_values[index] for index in indices],
                mode="markers",
                customdata=[customdata[index] for index in indices],
                marker={
                    "color": colour_map[set_name],
                    "line": {"color": "#111827", "width": 1.15},
                    "opacity": 0.94,
                    "size": 10,
                },
                error_y=set_error_y,
                name=set_name,
                hovertemplate=hover_template,
            )
        )
    figure.update_layout(
        title={
            "text": f"{view} · {source.replace('PREDICT/', '')}",
            "x": 0.02,
            "font": {"color": "#111827", "size": 16},
        },
        height=540,
        dragmode="zoom",
        hovermode="closest",
        margin={"l": 70, "r": 25, "t": 65, "b": 65},
        paper_bgcolor="#ffffff",
        plot_bgcolor="#ffffff",
        font={"color": "#111827"},
        hoverlabel={
            "bgcolor": "#ffffff",
            "bordercolor": "#111827",
            "font": {"color": "#111827", "size": 13},
            "align": "left",
        },
        legend={
            "orientation": "h",
            "y": 1.08,
            "x": 1,
            "xanchor": "right",
            "font": {"color": "#111827"},
        },
        shapes=guide_shapes,
        annotations=guide_annotations,
        uirevision=f"{source}:{view}",
        xaxis={
            **_report_axis(x_title),
            **({"range": x_range} if x_range is not None else {}),
            **tick_settings,
        },
        yaxis={
            **_report_axis(y_title),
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
        return "<p>The PDF preview will appear here when the evaluation finishes.</p>"

    previews: list[str] = []
    for path_value in report_paths:
        pdf_path = Path(path_value)
        encoded_pdf = quote(pdf_path.as_posix(), safe="/")
        pdf_url = html.escape(f"/gradio_api/file={encoded_pdf}", quote=True)
        name = html.escape(pdf_path.name)
        page_markup: list[str] = []
        preview_error = ""

        try:
            stat = pdf_path.stat()
            fingerprint = hashlib.sha256(
                f"{pdf_path.resolve()}:{stat.st_size}:{stat.st_mtime_ns}".encode(
                    "utf-8"
                )
            ).hexdigest()[:12]
            safe_stem = re.sub(r"[^A-Za-z0-9_.-]+", "_", pdf_path.stem)
            preview_directory = pdf_path.parent / "_pdf_preview" / (
                f"{safe_stem}_{fingerprint}"
            )
            preview_directory.mkdir(parents=True, exist_ok=True)

            with fitz.open(str(pdf_path)) as document:
                page_count = min(len(document), MAX_PDF_PREVIEW_PAGES)
                if page_count == 0:
                    raise ValueError("the PDF has no pages")
                for page_index in range(page_count):
                    image_path = preview_directory / f"page_{page_index + 1:03d}.png"
                    if not image_path.is_file():
                        page = document.load_page(page_index)
                        pixmap = page.get_pixmap(
                            matrix=fitz.Matrix(1.45, 1.45), alpha=False
                        )
                        pixmap.save(str(image_path))
                    encoded_image = quote(image_path.as_posix(), safe="/")
                    image_url = html.escape(
                        f"/gradio_api/file={encoded_image}", quote=True
                    )
                    page_markup.append(
                        f'<img src="{image_url}" loading="lazy" '
                        f'alt="{name}, page {page_index + 1}" '
                        'style="display:block; width:100%; height:auto; '
                        'background:#fff; border:1px solid #cbd5e1; '
                        'border-radius:8px; margin:0 0 1rem">'
                    )
                if len(document) > MAX_PDF_PREVIEW_PAGES:
                    page_markup.append(
                        '<p style="text-align:center">Only the first '
                        f'{MAX_PDF_PREVIEW_PAGES} pages are shown. Download the PDF '
                        'to see the complete report.</p>'
                    )
        except Exception as exc:
            preview_error = html.escape(str(exc))

        if preview_error:
            body = (
                '<div class="empty-check-card">The report could not be rendered '
                f'inside the page ({preview_error}). You can still download it.</div>'
            )
        else:
            body = "".join(page_markup)

        previews.append(
            f"""
            <section style="margin-bottom:2rem">
              <div style="display:flex; align-items:center; justify-content:space-between;
                          gap:1rem; margin-bottom:.75rem">
                <strong>{name}</strong>
                <a href="{pdf_url}" target="_blank" rel="noopener noreferrer" download>
                  Download PDF
                </a>
              </div>
              <div style="max-width:980px; margin:0 auto">{body}</div>
            </section>
            """
        )
    return "\n".join(previews)


def _cap_n_jobs(params: pd.DataFrame) -> pd.DataFrame:
    """Keep a user-supplied ``n_jobs`` within this job's CPU share.

    ROBERT only sets ``n_jobs=1`` when the parameter is absent; an explicit
    value such as ``-1`` or ``8`` would let one user occupy every vCPU of the
    shared Space.
    """
    params = params.copy()
    is_n_jobs = params["param"].astype(str).str.strip() == "n_jobs"
    if is_n_jobs.any():
        params.loc[is_n_jobs, "value"] = str(CPU_THREADS)
    return params


def _read_model_params_csv(source_path: str) -> pd.DataFrame:
    source = Path(source_path)
    if not source.is_file():
        raise ValueError("The hyperparameters CSV is no longer available.")
    try:
        dataframe = pd.read_csv(source, sep=None, engine="python", encoding="utf-8-sig")
    except Exception as exc:
        raise ValueError(f"The hyperparameters CSV could not be read: {exc}") from exc
    if not {"param", "value"}.issubset(dataframe.columns):
        raise ValueError("The hyperparameters CSV must contain 'param' and 'value' columns.")
    if not (dataframe["param"].astype(str).str.strip() == "model").any():
        raise ValueError(
            "The hyperparameters CSV needs a row with param='model' and the exact "
            "scikit-learn estimator class in value."
        )
    return dataframe[["param", "value"]]


def _picker_params_dataframe(
    model_name: str | None,
    parameter_table: pd.DataFrame | list[list[object]] | None,
    problem_type: str,
) -> pd.DataFrame:
    valid_names = set(_estimator_names(problem_type))
    if not model_name or model_name not in valid_names:
        raise ValueError("Select a compatible scikit-learn model.")

    rows: list[dict[str, object]] = [{"param": "model", "value": model_name}]
    if parameter_table is None:
        return pd.DataFrame(rows)
    table = (
        parameter_table.copy()
        if isinstance(parameter_table, pd.DataFrame)
        else pd.DataFrame(parameter_table)
    )
    if table.empty:
        return pd.DataFrame(rows)

    # Gradio returns the headers configured below; positional fallback keeps
    # this compatible with older/newer Dataframe serialization.
    param_column = "param" if "param" in table.columns else table.columns[0]
    value_column = "value" if "value" in table.columns else table.columns[1]
    for _, table_row in table.iterrows():
        param = str(table_row.get(param_column, "")).strip()
        raw_value = table_row.get(value_column, "")
        value = "" if pd.isna(raw_value) else str(raw_value).strip()
        if param and value:
            rows.append({"param": param, "value": value})
    return pd.DataFrame(rows)


def _workflow_progress_html(
    log_lines: list[str] | None,
    state: str = "idle",
) -> str:
    """Render progress for CheckML's evaluation-only workflow."""
    combined_log = "\n".join(log_lines or []).upper()
    if re.search(r"\bREPORT\b", combined_log):
        active_index = 2
    else:
        # Reaching the subprocess means the input check already passed and the
        # dedicated CHECKML workflow is active.
        active_index = 1

    if state == "success":
        completed = len(CHECKML_STAGES)
        active_index = -1
        headline = "Evaluation completed"
        progress = 100.0
    elif state == "input_error":
        completed = 0
        active_index = 0
        headline = "Input check failed"
        progress = 0.0
    elif state == "error":
        completed = max(0, active_index)
        headline = f"Stopped in {CHECKML_STAGES[active_index]}"
        progress = 100.0 * completed / len(CHECKML_STAGES)
    elif state == "running":
        completed = active_index
        headline = f"Running {CHECKML_STAGES[active_index]}"
        progress = 100.0 * (completed + 0.35) / len(CHECKML_STAGES)
    else:
        completed = 0
        active_index = -1
        headline = "Waiting to start"
        progress = 0.0

    steps: list[str] = []
    for index, stage in enumerate(CHECKML_STAGES):
        if state == "success" or index < active_index:
            step_state, symbol = "complete", "✓"
        elif index == active_index and state in {"error", "input_error"}:
            step_state, symbol = "failed", "×"
        elif index == active_index and state == "running":
            step_state, symbol = "active", "●"
        else:
            step_state, symbol = "pending", str(index + 1)
        steps.append(
            f'<div class="workflow-step {step_state}">'
            f'<span class="workflow-step-icon">{symbol}</span>'
            f'<span>{html.escape(stage)}</span></div>'
        )

    return (
        '<div class="workflow-progress">'
        '<div class="workflow-progress-header">'
        f'<strong>{html.escape(headline)}</strong>'
        f'<span>{completed}/{len(CHECKML_STAGES)} stages completed</span></div>'
        '<div class="workflow-progress-track">'
        f'<div class="workflow-progress-fill" style="width:{progress:.1f}%"></div></div>'
        f'<div class="workflow-steps">{"".join(steps)}</div></div>'
    )


def _live_status_path(log_path: Path) -> Path:
    """Return the small sidecar used by the independent log poller."""
    return JOB_ROOT / f"{log_path.parent.name}_{log_path.stem}_status.json"


def _write_live_status(log_path: Path | None, state: str) -> None:
    """Publish process state atomically without sending UI events."""
    if log_path is None:
        return
    status_path = _live_status_path(log_path)
    temporary_path = status_path.with_suffix(".tmp")
    try:
        temporary_path.write_text(
            json.dumps({"state": state, "heartbeat": time.time()}),
            encoding="utf-8",
        )
        os.replace(temporary_path, status_path)
    except OSError:
        pass


def _read_live_log_tail(log_path: Path) -> tuple[str, list[str]]:
    """Read a bounded tail so large logs cannot freeze the browser."""
    try:
        with log_path.open("rb") as handle:
            handle.seek(0, os.SEEK_END)
            size = handle.tell()
            handle.seek(max(0, size - 250_000))
            text = handle.read().decode("utf-8", errors="replace")
    except OSError:
        return "", []
    lines = text.splitlines()
    visible = "\n".join(lines[-MAX_LIVE_LOG_LINES:])[-MAX_LIVE_LOG_CHARS:]
    return visible, lines


def poll_live_log(live_log_state: dict | None) -> tuple[object, object]:
    """Refresh only the lightweight log viewer and progress card."""
    if not isinstance(live_log_state, dict) or not live_log_state.get("path"):
        return gr.skip(), gr.skip()
    try:
        log_path = Path(str(live_log_state["path"])).resolve()
        log_path.relative_to(JOB_ROOT.resolve())
    except (OSError, ValueError):
        return gr.skip(), gr.skip()

    visible, lines = _read_live_log_tail(log_path)
    state = "running"
    heartbeat = 0.0
    try:
        status = json.loads(_live_status_path(log_path).read_text(encoding="utf-8"))
        state = str(status.get("state", "running"))
        heartbeat = float(status.get("heartbeat", 0.0))
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        pass

    age = max(0, int(time.time() - heartbeat)) if heartbeat else 0
    if state == "running" and age <= 5:
        note_class = "running"
        note = f"● Process active · automatic refresh · heartbeat {age}s ago"
    elif state == "running":
        note_class = "stale"
        note = f"● Waiting for the process · last heartbeat {age}s ago"
    elif state == "success":
        note_class, note = "running", "✓ Process completed · complete log available"
    elif state == "finalizing":
        note_class, note = "running", "● Evaluation finished · preparing results"
    elif state == "stopped":
        note_class, note = "stale", "■ Process stopped by the user"
    else:
        note_class, note = "stale", "× Process ended with an error"

    progress_state = "running" if state == "finalizing" else state
    if state == "stopped":
        progress_state = "error"
    progress = _workflow_progress_html(lines, progress_state)
    progress += (
        f'<div class="workflow-live-note {note_class}">{html.escape(note)}</div>'
    )
    return visible, progress


def run_evaluate(
    training_csv: str | None,
    target: str | None,
    names: str | None,
    smiles_column: str | None,
    problem_type: str,
    confirm_problem_type: bool,
    confirm_descriptor_count: bool,
    confirm_datapoint_count: bool,
    model_source: str,
    sklearn_model: str | None,
    model_parameter_table: pd.DataFrame | list[list[object]] | None,
    model_params_csv: str | None,
    model_file: str | None,
    checkml_version: str | None = None,
) -> Generator[tuple[object, ...], None, None]:
    """Evaluate one existing model with ROBERT's dedicated CHECKML module."""
    process: subprocess.Popen[str] | None = None
    log_lines: list[str] = []
    run_directory: Path | None = None
    log_path: Path | None = None
    live_process_state = "idle"

    def public_log() -> str:
        """Keep backend package names out of the public CheckML interface."""
        visible = "\n".join(log_lines[-MAX_LIVE_LOG_LINES:])[-MAX_LIVE_LOG_CHARS:]
        return re.sub("ROBERT", "CheckML", visible, flags=re.IGNORECASE)

    def save_log() -> str:
        """Persist the complete log independently of the lightweight viewer."""
        nonlocal log_path
        if log_path is None:
            if run_directory is not None:
                log_path = run_directory / "CheckML_log.txt"
            else:
                descriptor, temporary_path = tempfile.mkstemp(
                    prefix="CheckML_log_", suffix=".txt", dir=JOB_ROOT
                )
                os.close(descriptor)
                log_path = Path(temporary_path)
        complete_log = re.sub(
            "ROBERT", "CheckML", "\n".join(log_lines), flags=re.IGNORECASE
        )
        log_path.write_text(complete_log + "\n", encoding="utf-8")
        return str(log_path)

    try:
        if not training_csv:
            raise ValueError("Upload the CSV used by the model before running CheckML.")
        training_filename_issue = _csv_filename_issue(training_csv)
        if training_filename_issue:
            raise ValueError(f"Input validation failed:\n• {training_filename_issue}")
        if not target or not names:
            raise ValueError("Select both the target and name/ID columns.")
        if target == names:
            raise ValueError("Target and name/ID must be different columns.")
        if smiles_column in {target, names}:
            raise ValueError("The SMILES column must differ from target and name/ID.")
        if not confirm_descriptor_count or not confirm_datapoint_count:
            raise ValueError(
                "Confirm both the final descriptor count and the complete dataset "
                "scope before running CheckML."
            )
        if model_source not in MODEL_SOURCE_CHOICES:
            raise ValueError("Select a valid model source.")
        model_issue = _model_configuration_issue(problem_type, model_source)
        if model_issue:
            raise ValueError(model_issue)
        if model_source == MODEL_SOURCE_CSV and not model_params_csv:
            raise ValueError("Upload the model hyperparameters CSV.")
        if model_source == MODEL_SOURCE_FILE:
            if not ALLOW_PICKLE_MODELS:
                raise ValueError(
                    "Saved pickle/joblib models are disabled on this public deployment. "
                    "Use the scikit-learn picker or a param,value CSV instead."
                )
            if not model_file:
                raise ValueError("Upload the saved scikit-learn model file.")

        training_data = _read_csv(training_csv)
        required_columns = [target, names]
        if smiles_column:
            required_columns.append(smiles_column)
        missing = [column for column in required_columns if column not in training_data.columns]
        if missing:
            raise ValueError("Columns not found in the CSV: " + ", ".join(missing))

        warning_message = _problem_type_warning(training_data[target], problem_type)
        if warning_message and not confirm_problem_type:
            yield (
                f"⚠️ {warning_message}",
                gr.skip(), gr.skip(), gr.skip(), gr.skip(), gr.skip(), gr.skip(),
                gr.skip(), gr.skip(), gr.skip(), gr.skip(), gr.skip(), gr.skip(),
                gr.skip(), gr.skip(), gr.skip(),
            )
            return

        descriptor_columns, input_issues = _dataset_validation_issues(
            training_data,
            target,
            names,
            smiles_column,
            problem_type,
        )

        if input_issues:
            details = "\n".join(f"• {issue}" for issue in input_issues)
            raise ValueError(f"Input validation failed:\n{details}")

        # No calculation directory or subprocess is created until every input
        # check above has passed.
        _cleanup_old_jobs()
        run_directory = Path(tempfile.mkdtemp(prefix="job_", dir=JOB_ROOT))
        log_path = run_directory / "CheckML_log.txt"
        training_path = run_directory / _uploaded_csv_name(training_csv)

        # SMILES is retained in memory for the molecule-on-hover panel, but it
        # is display metadata rather than a model descriptor. CHECKML receives
        # the same numeric descriptor matrix the user's estimator expects.
        evaluate_training = training_data.copy()
        if smiles_column:
            evaluate_training = evaluate_training.drop(columns=[smiles_column])
        # ROBERT reads the user-defined test set from a column named exactly "Set"
        # (the input checks above already accept any capitalization)
        evaluate_training = evaluate_training.rename(
            columns={
                column: "Set"
                for column in evaluate_training.columns
                if str(column).strip().lower() == "set" and column != "Set"
            }
        )
        evaluate_training.to_csv(training_path, index=False)

        # CheckML version chosen by the user: each one has its own backend folder
        # (see backend_versions.py), installed on first use
        backend = BACKENDS.get(checkml_version)
        if not backend.ready:
            yield (
                f"⏳ Preparing {backend.label} (first use of this version, it can take a minute)…",
                gr.skip(), gr.skip(), gr.skip(), gr.skip(), gr.skip(), gr.skip(),
                gr.skip(), gr.skip(), gr.skip(), gr.skip(), gr.skip(), gr.skip(),
                gr.skip(), gr.skip(), gr.skip(),
            )
        backend = BACKENDS.ensure(backend.id, log_lines.append)
        version_text = backend.describe()
        (run_directory / "CheckML_version.txt").write_text(
            f"{version_text}\nROBERT reference: {backend.ref or 'installed package'}\n",
            encoding="utf-8",
        )

        model_params_name: str | None = None
        model_file_name: str | None = None
        if model_source == MODEL_SOURCE_PICKER:
            params_dataframe = _cap_n_jobs(
                _picker_params_dataframe(
                    sklearn_model, model_parameter_table, problem_type
                )
            )
            params_path = run_directory / "model_params.csv"
            params_dataframe.to_csv(params_path, index=False)
            model_params_name = params_path.name
        elif model_source == MODEL_SOURCE_CSV:
            assert model_params_csv is not None
            params_dataframe = _cap_n_jobs(_read_model_params_csv(model_params_csv))
            params_path = run_directory / "model_params.csv"
            params_dataframe.to_csv(params_path, index=False)
            model_params_name = params_path.name
        elif model_source == MODEL_SOURCE_FILE:
            assert model_file is not None
            source_model = Path(model_file)
            extension = source_model.suffix.lower()
            if extension not in {".joblib", ".pkl", ".pickle"}:
                raise ValueError("The saved model must be a .joblib, .pkl or .pickle file.")
            destination_model = run_directory / f"model{extension}"
            shutil.copy2(source_model, destination_model)
            model_file_name = destination_model.name

        command = _build_command(
            training_path.name,
            target,
            names,
            problem_type,
            model_params_name,
            model_file_name,
        )
        runner_path = JOB_ROOT / f"{run_directory.name}_robert_runner.py"
        runner_path.write_text(ROBERT_CAPTURE_RUNNER, encoding="utf-8")
        # Replace ``-m robert`` with the wrapper; all ROBERT CLI arguments and
        # execution behavior remain identical.
        command[2:4] = [str(runner_path)]

        environment = os.environ.copy()
        environment.update(
            {
                "CHECKML_REQUESTED_TYPE": "clas" if problem_type == "Classification" else "reg",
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
                # backend of the selected CheckML version first
                "PYTHONPATH": BACKENDS.subprocess_pythonpath(backend),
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

        log_lines.append(f"CheckML version: {version_text}")
        log_lines.append(f"Selected problem type: {problem_type}")
        log_lines.append("CheckML evaluation started.")
        save_log()
        live_process_state = "running"
        _write_live_status(log_path, live_process_state)

        output_queue: queue.Queue[str] = queue.Queue()

        def read_output() -> None:
            assert process is not None and process.stdout is not None
            assert log_path is not None
            with log_path.open("a", encoding="utf-8", buffering=1) as log_handle:
                for output_line in process.stdout:
                    clean_line = output_line.rstrip()
                    output_queue.put(clean_line)
                    public_line = re.sub(
                        "ROBERT", "CheckML", clean_line, flags=re.IGNORECASE
                    )
                    log_handle.write(public_line + "\n")

        reader = threading.Thread(target=read_output, daemon=True)
        reader.start()
        started_at = time.monotonic()
        last_heartbeat = 0.0

        yield (
            "⏳ CheckML is evaluating the model…",
            _diagnostic_dashboard(None, "running"),
            public_log(),
            None,
            None,
            [],
            _report_preview_html(None),
            gr.Dropdown(choices=[], value=None),
            _empty_interactive_figure("CheckML is running…"),
            _empty_interactive_figure("CheckML is running…"),
            _empty_interactive_figure("CheckML is running…"),
            {},
            _empty_datapoint_panel(),
            str(log_path),
            _workflow_progress_html(log_lines, "running"),
            {"path": str(log_path)},
        )

        timed_out = False
        while process.poll() is None or not output_queue.empty():
            while True:
                try:
                    log_lines.append(output_queue.get_nowait())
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
            if now - last_heartbeat >= 1.0:
                _write_live_status(log_path, "running")
                last_heartbeat = now
            time.sleep(0.12)

        reader.join(timeout=1)
        while not output_queue.empty():
            log_lines.append(output_queue.get_nowait())
        try:
            runner_path.unlink()
        except OSError:
            pass

        visible_log = public_log()
        if timed_out:
            live_process_state = "error"
            save_log()
            _write_live_status(log_path, live_process_state)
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
                save_log(),
                _workflow_progress_html(log_lines, "error"),
                {"path": str(log_path)},
            )
            return
        if process.returncode != 0:
            live_process_state = "error"
            save_log()
            _write_live_status(log_path, live_process_state)
            yield (
                f"❌ The evaluation stopped with exit code {process.returncode}.",
                _diagnostic_dashboard(None, "error"),
                visible_log,
                None,
                None,
                [],
                _report_preview_html(None),
                gr.Dropdown(choices=[], value=None),
                _empty_interactive_figure("The evaluation did not finish successfully."),
                _empty_interactive_figure("The evaluation did not finish successfully."),
                _empty_interactive_figure("The evaluation did not finish successfully."),
                {},
                _empty_datapoint_panel(),
                save_log(),
                _workflow_progress_html(log_lines, "error"),
                {"path": str(log_path)},
            )
            return

        live_process_state = "finalizing"
        _write_live_status(log_path, live_process_state)
        reports = _collect_reports(run_directory)
        report_paths: list[str] = []
        if reports:
            public_report_directory = REPORT_ROOT / run_directory.name
            for source_report in reports:
                relative_path = source_report.relative_to(run_directory)
                public_name = re.sub(
                    "robert", "CheckML", relative_path.name, flags=re.IGNORECASE
                )
                if public_name == relative_path.name:
                    public_name = f"CheckML_{public_name}"
                public_report = (
                    public_report_directory / relative_path.parent / public_name
                )
                public_report.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source_report, public_report)
                report_paths.append(str(public_report))
                # The concise summary PDF is built later from the public copy,
                # so its radar plots (saved by ROBERT in PREDICT) go with it.
                for radar_image in _radar_images(source_report.parent).values():
                    try:
                        shutil.copy2(radar_image, public_report.parent / radar_image.name)
                    except OSError:
                        pass
        figures = _collect_figures(run_directory)
        plot_store = _prediction_store(
            run_directory,
            target,
            names,
            smiles_column,
            problem_type,
            training_data,
            # CheckML uses the held-out split created internally by ROBERT;
            # the former external-test upload is no longer part of the UI.
            None,
        )
        captured_warnings = _captured_warning_summary(run_directory)
        captured_report_data = _captured_report_data(run_directory)
        # The complete warning list is captured before the backend PDF layout.
        # Keep a small sidecar beside the public reports so the concise PDF
        # summary can contain the same warnings shown in the web dashboard.
        if report_paths:
            try:
                summary_capture_path = (
                    Path(report_paths[0]).parent / "CheckML_warning_summary.json"
                )
                summary_capture_path.write_text(
                    json.dumps(captured_warnings, ensure_ascii=False), encoding="utf-8"
                )
                # same for the report values and the version used (summary PDF)
                (Path(report_paths[0]).parent / "CheckML_report_data.json").write_text(
                    json.dumps({**captured_report_data, "_version": version_text},
                               ensure_ascii=False, default=str),
                    encoding="utf-8",
                )
            except OSError:
                pass
        # Capture tables are an internal bridge between ROBERT and Plotly, not
        # new ROBERT result files. Keep the downloaded ZIP identical in spirit
        # to a normal ROBERT run.
        for capture_path in run_directory.rglob("Interactive_*.csv"):
            try:
                capture_path.unlink()
            except OSError:
                pass
        for capture_name in ("CheckML_warning_summary.json", "CheckML_report_data.json"):
            try:
                (run_directory / capture_name).unlink()
            except OSError:
                pass

        # Keep concurrent jobs isolated internally while exposing a clean,
        # stable download name to the user.
        download_directory = JOB_ROOT / f"{run_directory.name}_downloads"
        download_directory.mkdir(parents=True, exist_ok=True)
        log_download_path = save_log()
        archive_base = download_directory / "CheckML_results"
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

        status = "✅ Evaluation finished successfully."
        if report_paths:
            report_word = "PDF report" if len(report_paths) == 1 else "PDF reports"
            status += f" {len(report_paths)} {report_word} detected."
        else:
            status += " No PDF file was found; check the log and ZIP archive."
        live_process_state = "success"
        _write_live_status(log_path, live_process_state)
        yield (
            status,
            _diagnostic_dashboard(
                reports,
                problem_type=(
                    problem_type
                ),
                captured_warnings=captured_warnings,
                report_data=captured_report_data,
                version_text=version_text,
            ),
            visible_log,
            report_paths or None,
            archive_path,
            figures,
            _report_preview_html(report_paths),
            gr.Dropdown(choices=plot_choices, value=selected_plot),
            *interactive_figures,
            plot_store,
            initial_panel,
            log_download_path,
            _workflow_progress_html(log_lines, "success"),
            {"path": str(log_path)},
        )

    except Exception as exc:
        log_lines.append(f"ERROR: {exc}")
        live_process_state = "input_error" if process is None else "error"
        saved_log_path = save_log()
        _write_live_status(log_path, live_process_state)
        error_text = str(exc)
        if error_text.startswith("Input validation failed:"):
            validation_details = error_text.split(":", 1)[1].strip().replace("• ", "- ")
            status_text = (
                "❌ **The evaluation was not started because the CSV failed the "
                f"input checks.**\n\n{validation_details}"
            )
        else:
            status_text = f"❌ **The evaluation could not be started:** {error_text}"
        yield (
            status_text,
            _diagnostic_dashboard(None, "error"),
            public_log(),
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
            saved_log_path,
            _workflow_progress_html(
                log_lines,
                "input_error" if process is None else "error",
            ),
            {"path": str(log_path)},
        )
    finally:
        if process is not None and process.poll() is None:
            _terminate_process(process)
            if live_process_state == "running":
                live_process_state = "stopped"
                _write_live_status(log_path, live_process_state)


def _periodic_cleanup() -> None:
    """Delete expired jobs every hour, even when nobody starts a new evaluation."""
    while True:
        time.sleep(3600)
        try:
            _cleanup_old_jobs()
        except Exception:
            continue


threading.Thread(target=_periodic_cleanup, name="checkml-cleanup", daemon=True).start()


# delete_cache: Gradio's own copies of the uploaded files are removed with the
# same lifetime as the jobs (checked every hour), as stated in the privacy note
with gr.Blocks(title=APP_TITLE, delete_cache=(3600, JOB_TTL_SECONDS)) as demo:
    gr.Image(
        value=str(LOGO_PATH),
        show_label=False,
        interactive=False,
        height=300,
        buttons=[],
        elem_classes="brand-logo",
    )
    gr.HTML(
        """
        <div class="hero">
          <p>
            Evaluate an existing chemical machine-learning model without
            reoptimizing it. Designed for tabular datasets of numerical
            descriptors, CheckML supports compatible scikit-learn algorithms
            and linear models. See interpolation and boundary robustness
            scores, together with severe and moderate warnings, at a glance.
          </p>
          <div class="hero-flow">
            <span>Upload data</span><i>→</i><span>Select model</span><i>→</i>
            <span>Evaluate model</span><i>→</i><span>Find weaknesses</span>
          </div>
          <div class="score-documentation-link hero-score-documentation-link">
            Want to know how these scores are calculated?
            <a href="https://robert.readthedocs.io/en/latest/Report/score.html"
               target="_blank" rel="noopener noreferrer">CheckML score</a>.
          </div>
        </div>
        """
    )

    with gr.Row(equal_height=False, elem_classes="setup-row"):
        with gr.Column(scale=5, elem_classes="workspace-card"):
            gr.HTML(
                '<div class="dataset-title">1 · Dataset</div>'
                '<ul class="dataset-info-list">'
                '<li>New to CheckML or need more information? <a '
                'href="https://robert.readthedocs.io/en/latest/Report/checkml_database.html" '
                'target="_blank" rel="noopener noreferrer">Follow the step-by-step '
                'guide to prepare a database.</a></li>'
                f'<li>The online version accepts up to {MAX_ROWS:,} entries and '
                f'{MAX_DESCRIPTORS:,} descriptors. For larger databases, use the '
                f'<a href="{EASYROB_DOWNLOAD_URL}" target="_blank" '
                'rel="noopener noreferrer">easyROB desktop executable</a> offline.</li>'
                '<li>To obtain the CheckML score, upload the CSV <strong>without</strong> '
                'partition information. A <code>Set</code> column with <code>Test</code> rows '
                'evaluates your own test set instead, but the report then has no score '
                f'({_docs_link("model-evaluation-with-user-defined-data-partitions", "details")}).</li>'
                '</ul>'
                '<div class="privacy-note"><strong>Data privacy.</strong> Uploaded files and '
                'results are processed on a temporary disk of this server, are not shared '
                f'and are deleted automatically after {max(1, round(JOB_TTL_SECONDS / 3600)):d} '
                'hours. This is a public service: do not upload confidential or unpublished '
                'data you are not allowed to share. For those, use the '
                f'<a href="{EASYROB_DOWNLOAD_URL}" target="_blank" rel="noopener noreferrer">'
                'easyROB desktop executable</a>, which runs entirely on your computer.</div>'
            )
            training_file = gr.File(
                label="Complete model dataset (.csv)",
                file_types=[".csv"],
                type="filepath",
            )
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

        with gr.Column(scale=4, elem_classes=["workspace-card", "dataset-checks-card"]):
            gr.Markdown("### Dataset checks", elem_classes="section-title")
            file_status = gr.HTML(_initial_upload_message())
            problem_type_warning = gr.HTML(
                value="", container=False, elem_id="problem-type-warning"
            )
            confirm_problem_type = _problem_confirmation_checkbox()
            descriptor_scope_warning = gr.HTML(value="", container=False)
            confirm_descriptor_count = gr.Checkbox(
                value=False,
                visible=True,
                label="I confirm that these are the final descriptors used by the fitted model.",
                elem_id="descriptor-scope-confirmation",
                elem_classes="dataset-check-confirmation",
            )
            datapoint_scope_warning = gr.HTML(value="", container=False)
            confirm_datapoint_count = gr.Checkbox(
                value=False,
                visible=True,
                label="I confirm that this CSV contains every datapoint used.",
                elem_id="datapoint-scope-confirmation",
                elem_classes="dataset-check-confirmation",
            )

    with gr.Column(elem_classes="setup-row"):
        with gr.Column(elem_classes=["workspace-card", "evaluation-step-card"]):
            gr.Markdown("### 2 · Evaluation setup", elem_classes="section-title")
            gr.Markdown(
                "CheckML uses seed 0 and 10-times repeated 5-fold cross-validation "
                "to evaluate the complete dataset. It does not curate or optimize "
                "the model.\n\n"
                "<div class=\"checkml-help-link\">New to CheckML? "
                "<a href=\"https://robert.readthedocs.io/en/latest/Report/checkml_evaluation.html\" "
                "target=\"_blank\" rel=\"noopener noreferrer\">Perform a CheckML evaluation</a>."
                "</div>"
            )
            target_column = gr.Dropdown(
                label="Target column", choices=[], interactive=False,
                elem_id="target-column",
            )
            names_column = gr.Dropdown(
                label="Name / ID column", choices=[], interactive=False,
            )
            smiles_column = gr.Dropdown(
                label="SMILES column (optional)",
                choices=[],
                interactive=False,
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
            checkml_version = gr.Dropdown(
                label="CheckML version",
                choices=BACKENDS.choices(),
                value=BACKENDS.default_id,
                interactive=len(BACKENDS.choices()) > 1,
                info=(
                    "Use the latest version for new evaluations. To reproduce a "
                    "published report, select the version printed on it."
                ),
                elem_id="checkml-version",
            )

        with gr.Column(elem_classes=["workspace-card", "model-config-card"]):
            gr.Markdown("### 3 · Model configuration", elem_classes="section-title")
            model_source = gr.Dropdown(
                label="Model source",
                choices=MODEL_SOURCE_CHOICES,
                value=MODEL_SOURCE_DEFAULT,
                info="Choose how the model configuration is supplied to CheckML.",
                elem_id="model-source",
            )
            initial_estimators = _estimator_names("Regression")
            initial_estimator = initial_estimators[0] if initial_estimators else None
            sklearn_model = gr.Dropdown(
                label="scikit-learn estimator",
                choices=initial_estimators,
                value=initial_estimator,
                visible=False,
                info="Choose the estimator class used by your existing model.",
                elem_id="sklearn-estimator",
            )
            model_parameter_table = gr.Dataframe(
                headers=["Parameter", "Your value (optional)", "Default if blank"],
                value=_constructor_parameter_rows(initial_estimator, "Regression"),
                datatype=["str", "str", "str"],
                interactive=True,
                wrap=True,
                visible=False,
                label="Constructor hyperparameters",
                max_height=510,
                elem_id="model-parameters-table",
            )
            model_params_file = gr.File(
                label="Model hyperparameters CSV",
                file_types=[".csv"],
                type="filepath",
                visible=False,
            )
            model_file = gr.File(
                label="Saved scikit-learn model",
                file_types=[".joblib", ".pkl", ".pickle"],
                type="filepath",
                visible=False,
            )
            gr.Markdown(
                "Enter a value only in `Your value (optional)` when you want "
                "to override a setting. Leave it blank to use the value shown "
                "under `Default if blank`. For a "
                "hyperparameters CSV, use columns `param,value` and include "
                "a row such as `model,RandomForestRegressor`. Saved pickle/joblib "
                "uploads are disabled by default on public Spaces because loading "
                "them can execute code."
            )

    with gr.Row(elem_classes="run-actions"):
        run_button = gr.Button(
            "Evaluate model",
            variant="primary",
            elem_id="run-button",
            scale=0,
            interactive=False,
        )
        stop_button = gr.Button(
            "Stop", variant="stop", elem_id="stop-button", scale=0
        )

    gr.Markdown("### 4 · Model diagnosis", elem_classes="section-title")
    run_status = gr.Markdown("The diagnosis will appear here.", elem_id="run-status")
    workflow_progress = gr.HTML(_workflow_progress_html([], "idle"))
    diagnostic_panel = gr.HTML(_diagnostic_dashboard(None))
    plot_store = gr.State({})
    live_log_state = gr.State(None)
    live_log_timer = gr.Timer(value=LIVE_LOG_POLL_SECONDS, active=True)
    with gr.Tabs(elem_classes="results-card"):
        with gr.Tab("Report & downloads"):
            with gr.Row():
                report_file = gr.File(
                    label="CheckML report(s) (PDF)",
                    file_count="multiple",
                    interactive=False,
                )
                results_summary_file = gr.File(
                    label="CheckML summary (PDF)",
                    interactive=False,
                    visible=False,
                )
                results_archive = gr.File(
                    label="Raw CheckML results (ZIP)", interactive=False
                )
            gr.Markdown(
                "The **CheckML summary** is a concise overview of this web evaluation. "
                "Use the **CheckML report(s)** for the complete analyses and studies."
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
                "automatically. For classification, hover over a confusion-matrix "
                "cell to see the datapoints it contains."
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
                        with gr.Tab("Prediction performance"):
                            observed_plot = gr.Plot(
                                value=_empty_interactive_figure(),
                                label="Prediction performance",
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
                label="CheckML output",
                lines=20,
                max_lines=30,
                interactive=False,
            )
            refresh_log_button = gr.Button("Refresh log now", size="sm")
            log_download = gr.File(
                label="Download complete CheckML log (.txt)",
                interactive=False,
            )

    gr.HTML(
        """
        <div class="footer">
          Contact: <a href="mailto:ddalmau@unizar.es">ddalmau@unizar.es</a>
          and <a href="mailto:jv.alegre@csic.es">jv.alegre@csic.es</a>
        </div>
        """
        + f'<div class="footer footer-version">Default version: {html.escape(ROBERT_RUNTIME_REVISION)}</div>'
    )

    # File components in Gradio 6 expose upload/clear events rather than the
    # generic input event. Keeping them separate also prevents a rejected file
    # from recursively replacing its own validation message.
    training_upload_event = training_file.upload(
        fn=inspect_training_csv,
        inputs=[training_file, problem_type, model_source],
        outputs=[
            preview,
            target_column,
            names_column,
            smiles_column,
            file_status,
            distribution_plot,
            run_button,
            training_file,
            problem_type_warning,
            confirm_problem_type,
        ],
    )
    upload_scope_event = training_upload_event.then(
        fn=_dataset_scope_controls,
        inputs=[training_file, target_column, names_column, smiles_column, problem_type],
        outputs=[
            descriptor_scope_warning,
            confirm_descriptor_count,
            datapoint_scope_warning,
            confirm_datapoint_count,
        ],
        queue=False,
    )
    training_file.clear(
        fn=reset_training_csv,
        inputs=None,
        outputs=[
            preview,
            target_column,
            names_column,
            smiles_column,
            file_status,
            distribution_plot,
            run_button,
        ],
        queue=False,
    )
    training_file.clear(
        fn=lambda: (
            "",
            _problem_confirmation_checkbox(),
        ),
        inputs=None,
        outputs=[problem_type_warning, confirm_problem_type],
        queue=False,
    )
    training_file.clear(
        fn=lambda: (
            "",
            gr.Checkbox(value=False, visible=True),
            "",
            gr.Checkbox(value=False, visible=True),
        ),
        inputs=None,
        outputs=[
            descriptor_scope_warning,
            confirm_descriptor_count,
            datapoint_scope_warning,
            confirm_datapoint_count,
        ],
        queue=False,
    )

    target_column.change(
        fn=update_distribution,
        inputs=[training_file, target_column],
        outputs=distribution_plot,
        queue=False,
    )
    target_problem_event = target_column.input(
        fn=_problem_type_controls,
        inputs=[training_file, target_column, problem_type],
        outputs=[problem_type_warning, confirm_problem_type],
        queue=False,
    )

    validation_inputs = [
        training_file,
        target_column,
        names_column,
        smiles_column,
        problem_type,
        model_source,
        confirm_problem_type,
        confirm_descriptor_count,
        confirm_datapoint_count,
    ]
    upload_scope_event.then(
        fn=validate_training_selection,
        inputs=validation_inputs,
        outputs=[file_status, run_button],
        queue=False,
    )
    target_scope_event = target_problem_event.then(
        fn=_dataset_scope_controls,
        inputs=[training_file, target_column, names_column, smiles_column, problem_type],
        outputs=[
            descriptor_scope_warning,
            confirm_descriptor_count,
            datapoint_scope_warning,
            confirm_datapoint_count,
        ],
        queue=False,
    )
    target_scope_event.then(
        fn=validate_training_selection,
        inputs=validation_inputs,
        outputs=[file_status, run_button],
        queue=False,
    )
    for validation_control in (
        names_column,
        smiles_column,
    ):
        scope_event = validation_control.change(
            fn=_dataset_scope_controls,
            inputs=[training_file, target_column, names_column, smiles_column, problem_type],
            outputs=[
                descriptor_scope_warning,
                confirm_descriptor_count,
                datapoint_scope_warning,
                confirm_datapoint_count,
            ],
            queue=False,
        )
        scope_event.then(
            fn=validate_training_selection,
            inputs=validation_inputs,
            outputs=[file_status, run_button],
            queue=False,
        )

    model_source.change(
        fn=validate_training_selection,
        inputs=validation_inputs,
        outputs=[file_status, run_button],
        queue=False,
    )

    model_source.change(
        fn=update_model_source,
        inputs=model_source,
        outputs=[
            sklearn_model,
            model_parameter_table,
            model_params_file,
            model_file,
        ],
        queue=False,
    )

    problem_type_event = problem_type.change(
        fn=update_estimator_list,
        inputs=problem_type,
        outputs=[model_source, sklearn_model, model_parameter_table],
        queue=False,
    )
    problem_confirmation_event = problem_type.input(
        fn=_problem_type_controls,
        inputs=[training_file, target_column, problem_type],
        outputs=[problem_type_warning, confirm_problem_type],
        queue=False,
    )
    problem_scope_event = problem_confirmation_event.then(
        fn=_dataset_scope_controls,
        inputs=[training_file, target_column, names_column, smiles_column, problem_type],
        outputs=[
            descriptor_scope_warning,
            confirm_descriptor_count,
            datapoint_scope_warning,
            confirm_datapoint_count,
        ],
        queue=False,
    )
    problem_scope_event.then(
        fn=validate_training_selection,
        inputs=validation_inputs,
        outputs=[file_status, run_button],
        queue=False,
    )

    sklearn_model.change(
        fn=update_estimator_parameters,
        inputs=[sklearn_model, problem_type],
        outputs=model_parameter_table,
        queue=False,
    )

    run_event = run_button.click(
        fn=run_evaluate,
        inputs=[
            training_file,
            target_column,
            names_column,
            smiles_column,
            problem_type,
            confirm_problem_type,
            confirm_descriptor_count,
            confirm_datapoint_count,
            model_source,
            sklearn_model,
            model_parameter_table,
            model_params_file,
            model_file,
            checkml_version,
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
            log_download,
            workflow_progress,
            live_log_state,
        ],
        concurrency_limit=MAX_CONCURRENT_JOBS,
        concurrency_id="robert_calculation",
    )
    stop_button.click(fn=None, cancels=[run_event])
    report_file.change(
        fn=_results_summary_pdf,
        inputs=[
            report_file,
            training_file,
            target_column,
            names_column,
            smiles_column,
            problem_type,
            model_source,
            sklearn_model,
            model_parameter_table,
            model_params_file,
            model_file,
        ],
        outputs=results_summary_file,
        queue=False,
    )

    live_log_timer.tick(
        fn=poll_live_log,
        inputs=live_log_state,
        outputs=[console, workflow_progress],
        queue=False,
        show_progress="hidden",
    )
    refresh_log_button.click(
        fn=poll_live_log,
        inputs=live_log_state,
        outputs=[console, workflow_progress],
        queue=False,
        show_progress="hidden",
    )

    plot_source.change(
        fn=_reset_interactive_plots,
        inputs=[plot_source, plot_store],
        outputs=[observed_plot, outlier_plot, williams_plot, detail_panel],
        queue=False,
    )

    demo.load(fn=None, js=HOVER_PANEL_JS)
    demo.load(fn=None, js=PARAMETER_TABLE_JS)
    demo.load(fn=None, js=CHECK_CONFIRMATIONS_JS)


if __name__ == "__main__":
    demo.queue(
        default_concurrency_limit=MAX_CONCURRENT_JOBS,
        max_size=max(5, MAX_CONCURRENT_JOBS * 4),
    ).launch(
        theme=gr.themes.Soft(primary_hue="indigo", neutral_hue="slate"),
        css=CSS,
        ssr_mode=False,
    )
