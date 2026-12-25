"""Editable supporting-information methods; never recompute assessment scores.

Canonical Word renderer for the independent CheckML package. The web server
keeps its own compatibility renderer for legacy ROBERT-only releases.
"""

from __future__ import annotations

import ast
import json
import math
from datetime import datetime, timezone
from pathlib import Path
from robert._internal._provenance import (
    _literal, find_curation, record_curation, load_evaluation_artifacts,
)
from checkml._version import __version__

DOCUMENTATION = "https://checkml.readthedocs.io/en/latest/CheckML/score.html"
CURATE_DOCUMENTATION = "https://robert.readthedocs.io/en/latest/Modules/curate.html"
LEAKAGE_ACKNOWLEDGEMENT = (
    "After the evaluation, I will complete the Word report (Results → Downloads) and "
    "include its sections in any publication's Supporting Information (more information here)."
)
INTERPOLATION = (
    ("flawed", "Model vs flawed models (penalty)", "0"),
    ("cv", "CV predictions", "2"), ("test", "Test predictions", "2"),
    ("train_val_gap", "Train vs validation gap", "2"),
    ("cv_vs_test", "CV vs test consistency", "2"), ("stability", "Prediction stability", "2"),
)
BOUNDARY = (
    ("high_prediction", "Higher-target prediction", "2"),
    ("high_spearman", "Higher-target rank correlation", "1"),
    ("high_degradation", "Higher-target degradation", "1"),
    ("low_prediction", "Lower-target prediction", "2"),
    ("low_spearman", "Lower-target rank correlation", "1"),
    ("low_degradation", "Lower-target degradation", "1"),
    ("leverage", "Descriptor-space extrapolation (leverage)", "2"),
)


def _display(value):
    if value is None or (isinstance(value, float) and not math.isfinite(value)):
        return "N/A"
    if isinstance(value, float):
        return f"{value:.4g}"
    return str(value)


def _score_display(value):
    if value is None:
        return "N/A"
    number = float(value)
    return f"{number:.1f}" if math.isfinite(number) else "N/A"


def _parameter_text(value):
    """Present typed JSON as methods text without importing/deserializing objects."""
    if not value:
        return "not recorded"
    try:
        value = json.loads(value) if isinstance(value, str) else value
    except ValueError:
        value = _literal(value, value)
    if isinstance(value, dict) and value.get('__robert_safe_params__'):
        value = value.get('params', {})

    def show(item):
        if isinstance(item, dict):
            kind = item.get('kind')
            if kind == 'dict':
                return '{' + ', '.join(f'{show(k)}: {show(v)}' for k, v in item['items']) + '}'
            if kind in ('tuple', 'list'):
                opening, closing = ('(', ')') if kind == 'tuple' else ('[', ']')
                return opening + ', '.join(show(v) for v in item['items']) + closing
            if kind == 'sklearn':
                return str(item['class']) + '(' + show(item['params']) + ')'
            if kind == 'pickle' or '__robert_pickled_param__' in item:
                return '[custom serialized object; see archived parameter artifact]'
            return '{' + ', '.join(f'{k}: {show(v)}' for k, v in item.items()) + '}'
        if isinstance(item, list):
            return '[' + ', '.join(show(v) for v in item) + ']'
        return repr(item)
    return show(value)


def _table(document, headings, rows):
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt

    table = document.add_table(rows=1, cols=len(headings))
    table.style = "Table Grid"
    for cell, text in zip(table.rows[0].cells, headings):
        cell.text = text
        shading = OxmlElement("w:shd")
        shading.set(qn("w:fill"), "E7E6E6")
        cell._tc.get_or_add_tcPr().append(shading)
        for run in cell.paragraphs[0].runs:
            run.bold = True
    for values in rows:
        for cell, value in zip(table.add_row().cells, values):
            cell.text = _display(value)
    spacer = document.add_paragraph()
    spacer.paragraph_format.space_after = Pt(0)
    return table


def _author_heading(document, title):
    from docx.enum.text import WD_COLOR_INDEX

    heading = document.add_heading(level=1)
    heading.add_run(title + " ")
    heading.add_run("— authors complete").font.highlight_color = WD_COLOR_INDEX.YELLOW
    return heading


def _completion_placeholder(paragraph, prompt):
    from docx.enum.text import WD_COLOR_INDEX

    opening = paragraph.add_run("[")
    marker = paragraph.add_run("COMPLETE:")
    marker.font.highlight_color = WD_COLOR_INDEX.YELLOW
    remainder = paragraph.add_run(" " + prompt + "]")
    return opening, marker, remainder


def _author_field(document, label, prompt):
    paragraph = document.add_paragraph()
    paragraph.add_run(label + ": ").bold = True
    from docx.shared import RGBColor
    for run in _completion_placeholder(paragraph, prompt):
        run.font.color.rgb = RGBColor.from_string("555555")


def _write_split_diagnostic(document, result, classification):
    metric = "MCC" if classification else "CV RMSE"
    document.add_heading("CV-Test Split Diagnostic — comparison with full-data CV", 2)
    document.add_paragraph(
        f"These checks report the effect of holding out the test set by comparing {metric} "
        "from the evaluation partition with CV on the full dataset. Results and statuses are "
        "copied from CheckML; these diagnostics are separate from the score components.")
    recorded = result.get("cv_test", [])
    labels = ["Interpolation"] if classification else [
        "Interpolation", "Extrapol. high y values", "Extrapol. low y values", "Extrapol. descriptor-space"]
    rows = []
    for label in labels:
        row = next((entry for entry in recorded if entry.get("check") == label), {})
        status = row.get("status", "N/A")
        value = row.get("value")
        if value is None:
            difference = row.get("difference_pct")
            if difference is not None:
                value = f"{difference:.1f}%"
            else:
                # The Python results use None for both missing and unbounded
                # differences; the backend's Warning status distinguishes the latter.
                value = "unbounded" if status == "Warning" else "N/A"
        elif value == "unavailable":
            value = "N/A"
        rows.append((label, status, value))
    _table(document, ("Diagnostic", "Recorded status", f"{metric} difference vs. full-data CV"), rows)
    if not recorded:
        document.add_paragraph("Full-data diagnostic results were not recorded for this evaluation.")
    if classification:
        document.add_paragraph("The three boundary/extrapolation checks do not apply to classification.")
    document.add_paragraph(
        "Pass: reliable according to this diagnostic. Unclear: use with caution and assess "
        "independently. Warning: do not rely on the affected sub-score; assess that aspect "
        "independently. N/A: unavailable.")


def write_methods_report(pdf_path, *, result=None, metadata=None, parameters=None):
    """Create a real .docx beside its PDF, with explicit author placeholders."""
    from docx import Document
    from docx.enum.style import WD_STYLE_TYPE
    from docx.shared import Inches, Pt, RGBColor

    pdf_path = Path(pdf_path)
    result, metadata, parameters = dict(result or {}), dict(metadata or {}), dict(parameters or {})
    descriptors = metadata.get("descriptors", _literal(parameters.get("X_descriptors"), []))
    classification = result.get("model_type", parameters.get("type")) == "clas"
    version = metadata.get("checkml_version") or __version__
    model = result.get("model") or parameters.get("model") or metadata.get("model", "not recorded")
    document = Document()
    document.core_properties.title = "CheckML evaluation methods and feature-selection disclosure"
    document.core_properties.author = "CheckML"
    section = document.sections[0]
    section.top_margin = section.bottom_margin = Inches(.7)
    document.styles["Normal"].font.name = "Calibri"
    document.styles["Normal"].font.size = Pt(11)
    for style in document.styles:
        if style.type in (WD_STYLE_TYPE.PARAGRAPH, WD_STYLE_TYPE.CHARACTER):
            style.font.color.rgb = RGBColor(0, 0, 0)
    document.add_heading("CheckML evaluation methods", 0)
    introduction = document.add_paragraph("Supporting-information draft. Complete every ")
    _completion_placeholder(introduction, "…")
    introduction.add_run(
        " field, verify the recorded details, and replace the placeholders before copying "
        "this text into a publication.")
    _author_heading(document, "1. Feature generation and selection")
    curation = metadata.get("curation")
    if not curation:
        _author_field(document, "Initial feature pool",
                      "source/software used to generate the descriptors and its version, "
                      "generation settings, and initial number of features")
    if curation:
        options = curation["options"]
        document.add_paragraph(
            f"Recorded ROBERT curation: ROBERT {curation['robert_version']} processed an initial pool of "
            f"{curation['initial_descriptor_count']} descriptor columns. CURATE used "
            f"{curation['training_count']} training/CV entries and held out {curation['test_count']} test entries "
            "before fitting preprocessing and selecting descriptors. Selection used the training/CV pool; "
            "the retained columns were then applied to the held-out rows. This describes the CURATE "
            "partition, which need not be the same as a later CheckML partition.")
        _table(document, ("Recorded CURATE setting", "Value"), options.items())
        if options.get("rfecv_filter"):
            repetitions, folds = options.get("repeat_kfolds"), options.get("kfold")
            if repetitions is not None and folds is not None:
                document.add_paragraph(
                    f"For RFECV feature selection, CURATE was configured with {repetitions}-times "
                    f"repeated {folds}-fold cross-validation ({repetitions}×{folds}-fold CV). "
                    "This is the feature-selection CV protocol, distinct from CheckML's subsequent "
                    "evaluation CV. The recorded stage-trigger status indicates whether the "
                    "conditional RFECV/PFI stage was entered; applicable model-specific steps "
                    "should be confirmed in the selection disclosure below.")
        document.add_paragraph(
            "Enabled filters are settings, not proof that every conditional selection stage ran. "
            "Describe any subsequent GENERATE/PFI selection or manual changes in the field below. "
            "CURATE pool-level selection is not evidence that feature selection was repeated inside "
            "each subsequent evaluation fold.")
        document.add_paragraph("CURATE documentation: " + CURATE_DOCUMENTATION)
    _author_field(document, "Final feature selection",
                  "none (all features retained), or software/version, filtering/selection steps, thresholds, "
                  "selection metric and stopping rule; include manual screening, any PFI step and "
                  "features reselected after inspecting CheckML results")
    _author_field(document, "Data used for feature selection",
                  "identify the training/validation/test splits and seeds used for preprocessing and "
                  "feature selection; state whether these steps were repeated within each training "
                  "fold (nested validation) or done once before evaluation; disclose any use of test data")
    _author_heading(document, "2. Model hyperparameter tuning")
    _author_field(document, "Model choice and hyperparameter search",
                  "fixed a priori (no tuning), or software/version, model classes compared, search "
                  "method, hyperparameters and ranges tested, selection metric, number of candidates/trials "
                  "and search seed; include model changes or retuning after inspecting CheckML results")
    _author_field(document, "Data used for hyperparameter tuning",
                  "if no tuning, write 'Not applicable'; otherwise identify the training/validation/test "
                  "splits or CV folds/repetitions and seeds used to choose settings; state whether tuning "
                  "was repeated within each outer training fold (nested CV) or done once before "
                  "evaluation; disclose any use of test data")
    _author_heading(document, "3. Dataset and report availability")
    _author_field(document, "Evaluated CSV",
                  "filename and where the exact CSV used in CheckML is stored; provide an ESI "
                  "file name, repository URL/DOI or other access location, and how readers can obtain it")
    _author_field(document, "CheckML report",
                  "filename and where the resulting PDF report is stored; provide an ESI file "
                  "name, repository URL/DOI or other access location, and how readers can obtain it")
    _author_field(document, "Access conditions",
                  "state whether the files are openly available; describe any restrictions, "
                  "embargo or access procedure, or write 'None; both files are openly available'")
    document.add_heading("4. Evaluation methods — recorded automatically", 1)
    target = metadata.get("target_column") or parameters.get("y", "not recorded")
    names = metadata.get("names_column") or parameters.get("names", "not recorded")
    count = metadata.get("entry_count", "not recorded")
    document.add_paragraph(
        f"The supplied model configuration was assessed with CheckML {version} (ROBERT {result.get('robert_version') or metadata.get('robert_version') or '2.4.0'} backend). "
        f"The evaluated dataset contained {count} entries and {len(descriptors) if descriptors else metadata.get('descriptor_count', 'not recorded')} "
        f"final numerical descriptor columns. The response was '{target}', the identifier column was "
        f"'{names}', and the estimator was {model} ({'classification' if classification else 'regression'}). "
        "CheckML refitted the estimator during evaluation using the supplied configuration; "
        "previously fitted model weights were not reused as validation predictions.")
    rows = [
        ("Dataset", metadata.get("dataset_filename", "See archived evaluation CSV")),
        ("Generated (UTC)", datetime.now(timezone.utc).isoformat(timespec="seconds")),
        ("Companion PDF", pdf_path.name),
        ("Training/CV entries", metadata.get("cv_count")), ("Test entries", metadata.get("test_count")),
        ("CV folds", parameters.get("kfold")), ("CV repetitions", parameters.get("repeat_kfolds")),
        ("Random seed", parameters.get("seed")), ("Split strategy", parameters.get("split")),
    ]
    if classification and parameters.get("class_mapping_reverse"):
        rows.append(("Class-label encoding", parameters["class_mapping_reverse"]))
    _table(document, ("Evaluation setting", "Recorded value"), rows)
    document.add_paragraph(
        "Standard CheckML evaluations use an EVEN response-distributed split for regression or a "
        "STRATIFIED split for classification, with a nominal 20% test fraction (subject to minimum "
        "test size), and 10-times repeated 5-fold CV on the remaining pool. The settings and counts "
        "above describe this run; unavailable or non-standard scores must not be reported as "
        "calibrated scores. A supplied Set column defines the evaluation partition instead and "
        "disables calibrated scores. Descriptor selection is not rerun by standalone CheckML.")
    if parameters.get("kfold") and parameters.get("repeat_kfolds"):
        document.add_paragraph(
            f"For this evaluation, the recorded CV configuration was {parameters['repeat_kfolds']}-times "
            f"repeated {parameters['kfold']}-fold CV, with random seed {parameters.get('seed', 'not recorded')}. "
            "The dataset partitions and version-specific preprocessing/metric definitions are "
            "documented in the archived outputs and linked protocol.")
    document.add_paragraph(
        "Interpolation diagnostics compare the fitted configuration with flawed models, examine CV "
        "and test predictions, the training–validation gap, CV–test consistency and prediction "
        "stability. For regression, boundary robustness additionally evaluates high/low response "
        "regions and descriptor-space extrapolation through leverage. These are robustness probes, "
        "not a guarantee of prediction beyond the observed chemical domain.")
    document.add_paragraph("Evaluation protocols and scoring: " + DOCUMENTATION)
    document.add_paragraph("Final descriptors: " + (", ".join(map(str, descriptors)) or "not recorded"))
    document.add_paragraph("Estimator hyperparameters (recorded configuration): " +
                           _parameter_text(parameters.get("params")))
    document.add_paragraph("Parameters not explicitly listed use the defaults of the evaluation backend version.")
    document.add_heading("5. Evaluation results — recorded automatically", 1)
    _table(document, ("Score", "Value / maximum"), [
        ("Interpolation", _score_display(result.get("score_interpolation")) + " / 10.0"),
        ("Boundary robustness (extrapolation)",
         "Not applicable (classification)" if classification else _score_display(result.get("score_boundary")) + " / 10.0"),
    ])
    if result.get("score_unavailable_reason"):
        document.add_paragraph("Score availability limitation: " + str(result["score_unavailable_reason"]))
    document.add_paragraph(
        "N/A means unavailable, not zero. Values below are copied from the evaluation output; "
        "individual available diagnostics may remain informative when a calibrated total is unavailable.")
    subscores = result.get("subscores", {})
    document.add_heading("Interpolation subscores", 2)
    _table(document, ("Diagnostic", "Value", "Maximum"),
           [(label, _score_display(subscores.get(key)), _score_display(maximum))
            for key, label, maximum in INTERPOLATION])
    if not classification:
        document.add_heading("Boundary robustness / extrapolation subscores", 2)
        _table(document, ("Diagnostic", "Value", "Maximum"),
               [(label, _score_display(subscores.get(key)), _score_display(maximum))
                for key, label, maximum in BOUNDARY])
    raw = result.get("raw", {})
    metric_names = (("r2_cv", "MCC (CV)"), ("r2_test", "MCC (test)")) if classification else (
        ("scaled_rmse_cv", "Scaled RMSE (CV, %)"), ("scaled_rmse_test", "Scaled RMSE (test, %)"),
        ("r2_cv", "R² (CV)"), ("r2_test", "R² (test)"))
    metrics = [(label, raw[key]) for key, label in metric_names if key in raw]
    if metrics:
        document.add_heading("Recorded predictive metrics", 2)
        _table(document, ("Metric", "Value"), metrics)
    _write_split_diagnostic(document, result, classification)
    document.add_heading("Warnings", 2)
    for severity in ("severe", "moderate"):
        warnings = result.get("warnings", {}).get(severity, [])
        document.add_heading(f"{severity.capitalize()} warnings ({len(warnings)})", 3)
        if warnings:
            for warning in warnings:
                document.add_paragraph(str(warning), style="List Bullet")
        else:
            document.add_paragraph(f"No {severity} warnings recorded.")
    destination = pdf_path.with_name(pdf_path.stem + "_methods.docx")
    document.save(destination)
    return destination
