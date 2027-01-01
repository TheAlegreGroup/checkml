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

DOCUMENTATION = "https://checkml.readthedocs.io/en/latest/CheckML/protocols.html"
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


def _section_heading(document, title, *, recorded=False, completion_needed=False):
    from docx.enum.text import WD_COLOR_INDEX

    heading = document.add_heading(level=1)
    heading.add_run(title + " ")
    suffix = "— recorded automatically" if recorded else "— authors complete"
    if recorded and completion_needed:
        suffix += ", authors complete when needed"
    heading.add_run(suffix).font.highlight_color = WD_COLOR_INDEX.YELLOW
    return heading


def _author_heading(document, title):
    return _section_heading(document, title)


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


def _recorded_field(document, label, text):
    paragraph = document.add_paragraph()
    paragraph.add_run(label + ": ").bold = True
    paragraph.add_run(text)
    return paragraph


def _command_text(command):
    if isinstance(command, str):
        return command
    import os
    import shlex
    import subprocess
    return subprocess.list2cmdline(command) if os.name == 'nt' else shlex.join(command)


def _write_initial_pool(document, curation, metadata):
    origin = metadata.get('feature_generation') or (curation or {}).get('feature_generation')
    if (not origin or origin.get('software') != 'AQME'
            or not (origin.get('commands') or origin.get('workflow_command'))):
        _author_field(document, "Initial feature pool",
                      "source/software used to generate the descriptors and its version, "
                      "generation settings, and initial number of features")
        return
    options = origin.get('options', {})
    _recorded_field(document, 'Initial feature pool',
        f"AQME v{origin.get('version', 'not recorded')} was used to generate descriptors from SMILES "
        f"using the QDESCP/xTB workflow, with descriptor level {options.get('descriptor_level', 'not recorded')}. "
        f"The initial pool supplied to CURATE contained {(curation or {}).get('initial_descriptor_count', 'an unrecorded number of')} "
        "descriptor columns. The commands below record the invocation and its generation settings.")
    if origin.get('workflow_command'):
        _recorded_field(document, 'ROBERT command', _command_text(origin['workflow_command']))
    for number, command in enumerate(origin.get('commands', []), 1):
        _recorded_field(document, f'AQME command {number}', _command_text(command))


def _curate_split_text(options):
    strategy = str(options.get('partition_strategy') or options.get('split') or '').upper()
    if not strategy:
        return 'an unrecorded split strategy'
    if strategy == 'USER_SET':
        return 'a supplied Set column; the configured splitting strategy was not used to repartition the data'
    if strategy == 'NO_HOLDOUT':
        return 'no held-out test partition'
    if strategy == 'EVEN':
        return 'the EVEN response-distributed split, using the same splitting protocol as GENERATE'
    return f'the {strategy} split'


def _write_curation_fields(document, curation, descriptors, model, generation):
    options = curation.get('options', {})
    steps = [f"ROBERT {curation.get('robert_version', 'not recorded')} CURATE fitted preprocessing "
             "and selected descriptors on the training/CV pool."]
    if any(options.get(key) for key in ('corr_filter_x', 'corr_filter_y', 'rfecv_filter')):
        steps.append('Constant descriptors were removed when present.')
    if options.get('corr_filter_x'):
        steps.append(f"Descriptor-to-descriptor correlation filtering used an R² threshold of {options.get('thres_x', 'not recorded')}.")
    if options.get('corr_filter_y'):
        steps.append(f"Descriptor-response correlation filtering used a minimum R² of {options.get('thres_y', 'not recorded')}.")
    selection = curation.get('selection', {}).get(str(model).upper(), {})
    method = selection.get('method')
    if method == 'RFECV':
        steps.append(f"RFECV selected features using {options.get('error_type', 'the configured')} scoring, "
                     "one-feature elimination steps and a minimum of two features, followed by importance "
                     f"ranking with a descriptor limit of {selection.get('descriptor_limit', 'not recorded')}.")
    elif method == 'PFI':
        steps.append(f"PFI ranked features after fitting the model on the training/CV pool, using "
                     f"{options.get('pfi_epochs', 'an unrecorded number of')} permutations and "
                     f"{options.get('error_type', 'the configured')} scoring, with a descriptor limit of "
                     f"{selection.get('descriptor_limit', 'not recorded')}.")
    elif method:
        steps.append('Model-specific selection: ' + method + '.')
    elif options.get('RFECV/PFI stage triggered'):
        steps.append('The conditional RFECV/PFI stage was entered; the model-specific method was not recorded.')
    elif options.get('RFECV/PFI stage triggered') is False or options.get('rfecv_filter') is False:
        steps.append('The conditional RFECV/PFI stage was not applied.')
    if generation and 'descriptor-subset' in generation.get('method', ''):
        steps.append('Subsequent GENERATE selection used ' + generation['method'] + '.')
    if generation and generation.get('pfi'):
        steps.append('Subsequent development-only GENERATE/PFI selection: ' + _parameter_text(generation['pfi']) + '.')
    if descriptors:
        steps.append(f"The final evaluated model used {len(descriptors)} descriptors: " + ', '.join(map(str, descriptors)) + '.')
    else:
        steps.append('The final evaluated descriptor list was not recorded.')
    _recorded_field(document, 'Final feature selection', ' '.join(steps))
    document.add_paragraph(
        f"Recorded ROBERT curation: ROBERT {curation['robert_version']} processed an initial pool of "
        f"{curation['initial_descriptor_count']} descriptor columns. CURATE used "
        f"{curation['training_count']} training/CV entries and held out {curation['test_count']} test entries "
        f"using {_curate_split_text(options)} before fitting preprocessing and selecting descriptors. "
        "Selection used the training/CV pool; "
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
                "should be confirmed in the selection disclosure above.")
    document.add_paragraph(
        "Enabled filters are settings, not proof that every conditional selection stage ran. "
        "The recorded model-specific method, where available, is described above. "
        "CURATE pool-level selection is not evidence that feature selection was repeated inside "
        "each subsequent evaluation fold.")
    document.add_paragraph("CURATE documentation: " + CURATE_DOCUMENTATION)
    data_text = (
        f"CURATE used {curation.get('training_count', 'an unrecorded number of')} training/CV entries and "
        f"held out {curation.get('test_count', 'an unrecorded number of')} test entries. Partitioning used "
        f"{_curate_split_text(options)}. The recorded CURATE random seed was {options.get('seed', 'not recorded')}. "
        "Preprocessing and feature selection used only the training/CV pool; the selected columns and "
        "fitted transformations were then applied to held-out rows. The Set assignments saved by "
        "CURATE are reused when GENERATE consumes these curated outputs. "
        "Feature selection was performed before subsequent evaluation, not repeated inside each outer "
        "evaluation fold.")
    if options.get('kfold') and options.get('repeat_kfolds'):
        data_text += (f" CURATE's configured internal selection CV was {options['repeat_kfolds']}-times "
                      f"repeated {options['kfold']}-fold CV; this applies to RFECV when that stage runs.")
    _recorded_field(document, 'Data used for feature selection', data_text)


def _write_split_diagnostic(document, result, classification):
    metric = "MCC" if classification else "CV RMSE"
    user_defined = bool(result.get('raw', {}).get('user_defined_set'))
    _section_heading(document, "3. CV-Test Split Diagnostic — comparison with full-data CV",
                     recorded=True, completion_needed=not user_defined)
    if user_defined:
        document.add_paragraph(
            "This diagnostic does not apply to user-defined test sets. The CV-test partition "
            "was supplied by the user rather than selected automatically by CheckML.")
        return
    document.add_paragraph(
        f"These checks report the effect of holding out the test set by comparing {metric} "
        "from the evaluation partition with CV on the full dataset. Results and statuses are "
        "copied from CheckML; these diagnostics are separate from the score components.")
    recorded = result.get("cv_test", [])
    labels = [
        ("Interpolation (1-6)", "Interpolation"),
        ("Extrapolation to higher y values (1)", "Extrapol. high y values"),
        ("Extrapolation to lower y values (2)", "Extrapol. low y values"),
        ("Descriptor-space extrapolation (3)", "Extrapol. descriptor-space"),
    ]
    for label, legacy_label in labels[:1] if classification else labels:
        row = next((entry for entry in recorded if entry.get("check") in (label, legacy_label)), {})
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
        paragraph = document.add_paragraph()
        paragraph.add_run(label + ": ").bold = True
        paragraph.add_run(f"Recorded status: {status}. {metric} difference vs. full-data CV: {value}.")
        if status.lower() in ("pass", "passed"):
            paragraph.add_run(
                " The corresponding sub-scores are reliable according to this diagnostic "
                "and can be used to evaluate the model.")
        elif status.lower() in ("unclear", "warning"):
            _completion_placeholder(document.add_paragraph(),
                f"state whether you intend to use the sub-scores corresponding to {label}; "
                "if so, explain how you have individually assessed each of these sub-scores "
                "and justified its use to evaluate your model")
    if not recorded:
        document.add_paragraph("Full-data diagnostic results were not recorded for this evaluation.")
    if classification:
        document.add_paragraph("The three boundary/extrapolation checks do not apply to classification.")


def _write_user_partition_comparison(document):
    _author_heading(document, "4. User-defined partition comparison")
    document.add_paragraph(
        "Comparison with the standard CheckML evaluation documents sensitivity to the "
        "chosen partition. Similar results do not by themselves establish that a custom "
        "partition is free of data leakage or that its scores are calibrated. A standard "
        "split that mixes related groups may be unsuitable for assessing prediction on new groups.")
    _author_field(document, "Comparison with standard evaluation",
        "state whether the same dataset and model configuration were also evaluated using "
        "the standard CheckML partitioning and settings. If so, identify the standard report, "
        "give the scores and predictive metrics from both evaluations, and state whether "
        "similar results were obtained and how similarity was judged. Explain material "
        "differences. If no comparison was performed, explain why, including whether the "
        "standard split would cause group leakage")


def _write_grouped_data_disclosure(document):
    _author_field(document, "Grouped data and leakage",
        "state whether grouped or related observations were used (e.g., grouped regioselectivity "
        "predictions, combinatorial datasets, etc.). If yes, define the grouping unit and "
        "intended prediction task and describe group-aware validation or other leakage "
        "checks. If grouping or leakage was not assessed, state this explicitly")


def _format_methods_document(document):
    """Use compact bold labels in Evaluation methods and justify document text."""
    from docx.enum.text import WD_ALIGN_PARAGRAPH

    labels = (
        ('The supplied model configuration was assessed', 'Evaluation overview', None),
        ('Standard CheckML evaluations use', 'Standard evaluation protocol', None),
        ('For this evaluation, the recorded CV configuration was', 'Recorded CV configuration', None),
        ('Interpolation diagnostics compare ', 'Interpolation diagnostics', 'These checks compare '),
        ('Evaluation protocols and scoring: ', 'Evaluation protocols and scoring', ''),
        ('Final descriptors: ', 'Final descriptors', ''),
        ('Estimator hyperparameters (recorded configuration): ', 'Estimator hyperparameters (recorded configuration)', ''),
        ('Parameters not explicitly listed', 'Default hyperparameters', None),
    )
    evaluation_methods = False
    for paragraph in document.paragraphs:
        if paragraph.style.name == 'Heading 1':
            evaluation_methods = '. Evaluation methods ' in paragraph.text
        if evaluation_methods:
            text = paragraph.text
            for prefix, label, replacement in labels:
                if text.startswith(prefix):
                    body = text if replacement is None else replacement + text[len(prefix):]
                    paragraph.clear()
                    paragraph.add_run(label + ': ').bold = True
                    paragraph.add_run(body)
                    break
        paragraph.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    document.styles['Normal'].paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    for table in document.tables:
        for row in table.rows:
            for cell in row.cells:
                for paragraph in cell.paragraphs:
                    paragraph.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY


def _write_warnings(document, result, number=4):
    _section_heading(document, f"{number}. Warnings", recorded=True, completion_needed=True)
    for severity in ("severe", "moderate"):
        warnings = result.get("warnings", {}).get(severity, [])
        document.add_heading(f"{severity.capitalize()} warnings ({len(warnings)})", 2)
        for warning in warnings:
            document.add_paragraph(str(warning), style="List Bullet")
            _completion_placeholder(document.add_paragraph(),
                "state whether you have examined this warning and explain why it does not "
                "interfere with the intended use of your model, including any supporting assessment")
        if not warnings:
            document.add_paragraph(f"No {severity} warnings recorded.")


def _write_tuning(document, generation, parameters):
    _recorded_field(document, 'Model choice and hyperparameter search',
        f"Recorded ROBERT GENERATE: ROBERT {generation.get('robert_version', 'not recorded')} "
        f"was configured to compare the following model classes: {', '.join(generation.get('models', [])) or 'not recorded'}. "
        f"The development search for {parameters.get('model', 'not recorded')} used "
        f"{generation.get('method', 'not recorded')}.")
    _table(document, ("Recorded GENERATE setting", "Value"), [
        ("Selection metric", parameters.get('error_type')),
        ("Objective protocol", parameters.get('optimization_protocol', 'Combined development-CV objective')),
        ("Objective weights", parameters.get('objective_weights')),
        ("Hyperparameter search space", _parameter_text(generation.get('search_space'))),
        ("Initial Latin hypercube points (configured)", generation.get('init_points')),
        ("Bayesian iterations (configured)", generation.get('n_iter')),
        ("Search evaluations (recorded)", generation.get('evaluations')),
        ("Descriptor subsets screened (recorded)", generation.get('screened_subsets')),
        ("Descriptor-subset screening budget", generation.get('subset_budget')),
        ("Full-objective finalist budget", generation.get('finalists_budget')),
        ("Search seed", generation.get('seed')),
        ("Training/CV entries used for tuning", generation.get('training_count')),
        ("Held-out test entries", generation.get('test_count')),
        ("Development CV folds", generation.get('kfold')),
        ("Development CV repetitions", generation.get('repeat_kfolds')),
        ("Development split strategy", generation.get('split')),
    ])
    if generation.get('additional_control'):
        document.add_paragraph('Additional development control (outside the Bayesian search count): ' +
                               _parameter_text(generation['additional_control']))
    if generation.get('pfi'):
        document.add_paragraph('Subsequent development-only PFI selection/retuning: ' +
                               _parameter_text(generation['pfi']))
    document.add_paragraph(
        "Recorded selected hyperparameters: " + _parameter_text(parameters.get('params')))
    _recorded_field(document, 'Data used for hyperparameter tuning',
        "The search used the development training/CV pool and excluded the held-out test rows. "
        "It ran once before the subsequent CheckML evaluation, rather than being repeated within "
        "each outer evaluation fold. The development CV protocol above describes tuning and can "
        "differ from the evaluation CV protocol below.")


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
    curation = metadata.get("curation")
    _section_heading(document, "1. Feature generation and selection", recorded=bool(curation))
    _write_initial_pool(document, curation, metadata)
    if curation:
        _write_curation_fields(document, curation, descriptors, model, metadata.get('generation'))
    else:
        _author_field(document, "Final feature selection",
                  "none (all features retained), or software/version, filtering/selection steps, thresholds, "
                  "selection metric and stopping rule; include manual screening, any PFI step and "
                  "features reselected after inspecting CheckML results")
        _author_field(document, "Data used for feature selection",
                  "identify the training/validation/test splits and seeds used for preprocessing and "
                  "feature selection; state whether these steps were repeated within each training "
                  "fold (nested validation) or done once before evaluation; disclose any use of test data")
    generation = metadata.get("generation")
    _section_heading(document, "2. Model hyperparameter tuning", recorded=bool(generation))
    if generation:
        _write_tuning(document, generation, parameters)
    else:
        _author_field(document, "Model choice and hyperparameter search",
                  "fixed a priori (no tuning), or software/version, model classes compared, search "
                  "method, hyperparameters and ranges tested, selection metric, number of candidates/trials "
                  "and search seed; include model changes or retuning after inspecting CheckML results")
        _author_field(document, "Data used for hyperparameter tuning",
                  "if no tuning, write 'Not applicable'; otherwise identify the training/validation/test "
                  "splits or CV folds/repetitions and seeds used to choose settings; state whether tuning "
                  "was repeated within each outer training fold (nested CV) or done once before "
                  "evaluation; disclose any use of test data")
    _write_split_diagnostic(document, result, classification)
    section_offset = int(bool(result.get('raw', {}).get('user_defined_set')))
    if section_offset:
        _write_user_partition_comparison(document)
    _write_warnings(document, result, number=4 + section_offset)
    _author_heading(document, f"{5 + section_offset}. Dataset and report availability")
    _author_field(document, "Evaluated CSV",
                  "filename and where the exact CSV used in CheckML is stored; provide an ESI "
                  "file name, repository URL/DOI or other access location, and how readers can obtain it")
    _author_field(document, "CheckML report",
                  "filename and where the resulting PDF report is stored; provide an ESI file "
                  "name, repository URL/DOI or other access location, and how readers can obtain it")
    _author_field(document, "Access conditions",
                  "state whether the files are openly available; describe any restrictions, "
                  "embargo or access procedure, or write 'None; both files are openly available'")
    _section_heading(document, f"{6 + section_offset}. Evaluation methods",
                     recorded=True, completion_needed=True)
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
        ("Random seed", parameters.get("seed")),
        ("Split strategy", "User-defined" if section_offset else parameters.get("split")),
    ]
    if classification and parameters.get("class_mapping_reverse"):
        rows.append(("Class-label encoding", parameters["class_mapping_reverse"]))
    _table(document, ("Evaluation setting", "Recorded value"), rows)
    if not section_offset:
        document.add_paragraph(
            "Standard CheckML evaluations use an EVEN response-distributed split for regression or a "
            "STRATIFIED split for classification, with a nominal 20% test fraction (subject to minimum "
            "test size), and 10-times repeated 5-fold CV on the remaining pool. The settings and counts "
            "above describe this run; unavailable or non-standard scores must not be reported as "
            "calibrated scores. A supplied Set column defines the evaluation partition instead. "
            "User-defined Set partitions, CV settings or evaluation seeds retain normal scores and "
            "warnings, with a calibration notice. A clear chemical-ML rationale, leakage checks and "
            "independent assessment of critical split dependence may help support interpretation. "
            "Descriptor selection is not rerun by standalone CheckML.")
    _write_grouped_data_disclosure(document)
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
    _section_heading(document, f"{7 + section_offset}. Evaluation results", recorded=True)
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
        ("r2_cv", "Q² (CV)"), ("r2_test", "R² (test)"))
    metrics = [(label, raw[key]) for key, label in metric_names if key in raw]
    if metrics:
        document.add_heading("Recorded predictive metrics", 2)
        _table(document, ("Metric", "Value"), metrics)
    _format_methods_document(document)
    destination = pdf_path.with_name(pdf_path.stem + "_methods.docx")
    document.save(destination)
    return destination
