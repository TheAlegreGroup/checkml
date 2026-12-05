"""Load interface assets without depending on the launch working directory.

Gradio receives CSS and callback source strings as before. Each callback is
loaded independently, preserving its event wiring and avoiding browser script
load-order dependencies or an additional JavaScript build step.
"""

from pathlib import Path


ASSET_ROOT = Path(__file__).resolve().parent / "assets"
STYLESHEET_PATH = ASSET_ROOT / "checkml.css"
SCRIPT_PATHS = {
    "prediction-inspector": ASSET_ROOT / "prediction-inspector.js",
    "preview-images": ASSET_ROOT / "preview-images.js",
    **{
        name: ASSET_ROOT / "scripts" / f"{name}.js"
        for name in (
            "parameter-table",
            "confirmations",
            "progress-announcements",
            "collapse-dataset-preview",
            "start-input-validation",
            "publish-input-validation",
            "start-model-settings",
            "publish-model-settings",
            "start-dataset-scope",
            "invalidate-dataset-scope",
            "publish-dataset-scope",
            "open-results",
            "publish-live-log",
            "capture-distribution",
            "select-model-source",
            "invalidate-live-log",
            "reset-live-log",
            "invalidate-pdf-preview",
            "request-pdf-preview",
            "publish-pdf-preview",
        )
    },
}

CSS = STYLESHEET_PATH.read_text(encoding="utf-8")
SCRIPTS = {name: path.read_text(encoding="utf-8") for name, path in SCRIPT_PATHS.items()}
