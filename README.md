---
title: CheckML
emoji: 🩺
colorFrom: red
colorTo: indigo
sdk: gradio
sdk_version: 6.14.0
python_version: 3.12.12
app_file: app.py
suggested_hardware: cpu-basic
pinned: false
license: mit
short_description: Check the reliability and weaknesses of chemical ML models
---

# CheckML

CheckML is a simplified web interface powered by
[ROBERT](https://github.com/jvalegre/robert/tree/master). It runs ROBERT's
dedicated `CHECKML` workflow on an existing scikit-learn model and turns the
result into a concise diagnostic dashboard. It does not run CURATE, GENERATE or
hyperparameter optimization.

Use **Evaluation** to select a dataset and model, follow the evaluation progress,
and open the live log. **Results** contains the diagnosis, PDF preview,
interactive plots, figures, and result downloads. The desktop banner offers
CheckML installers for Windows, macOS, and Debian/Ubuntu to run evaluations locally.
The **Desktop version** selector defaults to the newest installer release. To
offer another release, add its `checkml-<major>.<minor>.<patch>` installers
(`.exe`, `.dmg`, and `.deb`) to `downloads/`. Each version is detected when the
Space starts. The desktop selection is independent of the **CheckML version**
selector used for web evaluations.

The dashboard follows the layout of the report's results summary page:

- the interpolation and boundary robustness scores out of 10 side by side
  (boundary robustness is explicitly disabled for classification), with the
  three boundary robustness sub-scores of the report (higher y values, lower
  y values and descriptor space) inside its card;
- the complete severe- and moderate-warning lists, in two columns
  (interpolation and boundary robustness), with the same cards as the report;
- the CV-Test Split Diagnostic (Pass / Unclear / Warning) and the
  "Considerations when using CheckML" notes of the report, with links to the
  corresponding documentation tabs;
- a "Score not available" explanation (and N/A scores) when the score isn't
  calibrated for the run, e.g. with a user-defined `Set` column;
- the original PDF report (the only PDF to download), figures, predictions
  and the complete ZIP archive. The radar plots of the score components are
  in the PDF report.

There is no written "overall assessment": ROBERT removed it because small
score changes (e.g. 6.9 vs 7.0) flipped the verdict. The scores and the
warnings are the diagnosis.

The scores, sub-scores and CV-Test Split Diagnostic are captured from ROBERT's
own values while the report is built (the PDF text is only a fallback), and
the warnings from ROBERT's own severe/moderate lists. CheckML does not define
a separate scoring or warning system, and it does not modify ROBERT: the PDF
report is identical to the one ROBERT generates.

## CheckML versions

The version number is `ROBERT_VERSION` in ROBERT's `robert/_version.py`. The
first CheckML version is 2.2.0; earlier ROBERT versions are never offered.

- **Latest**: follows ROBERT's `master` branch (the current `ROBERT_VERSION`)
  and is reinstalled on every Space startup, so a normal **Restart** always
  uses the current branch.
- **Past versions**: when `ROBERT_VERSION` changes on `master` (e.g. 2.2.0 →
  2.2.1), the previous number is frozen automatically at the last `master`
  commit that still had it, and appears in the *CheckML version* selector
  after the next restart. This lets users reproduce a published report with
  the version printed on it.

Each version has its own backend folder (`backend_versions.py`): the web app
never imports ROBERT, and each evaluation runs ROBERT in a subprocess whose
`PYTHONPATH` points to the selected version. Past versions are installed on
first use and reused afterwards (with persistent storage at `/data` they also
survive restarts). By default all versions share the scientific packages of
the Space image; to reproduce old results exactly, a version can pin its own
dependencies in `checkml_versions.json`. Every result ZIP includes
`CheckML_version.txt` with the exact version and revision used.

If GitHub cannot be reached during startup, CheckML falls back to the version
installed from `requirements.txt`, so a temporary network problem does not
prevent the Space from opening. The behaviour can be configured with these
Space variables:

- `CHECKML_AUTO_UPDATE_ROBERT=0` disables the startup refresh (only the
  installed version is offered);
- `CHECKML_ROBERT_GIT_REF=master` selects the branch followed by *Latest*;
- `CHECKML_ROBERT_UPDATE_TIMEOUT=300` controls the download timeout in seconds;
- `CHECKML_PREBUILD_VERSIONS=1` installs every past version at startup (in the
  background) instead of on first use;
- `CHECKML_ENV_ROOT` changes where the version folders are stored.

This refresh updates the scientific backend. New command-line options or GUI
controls added upstream still need to be deliberately exposed in CheckML's
`app.py`.

## Input

- A comma-, semicolon- or tab-separated CSV file.
- The complete database used to build the model, including its training,
  validation and held-out test entries.
- One target column.
- One column containing datapoint names or IDs.
- The same numeric descriptor columns expected by the model.
- Optionally, a SMILES column for interactive structures.

The model can be supplied in the same ways exposed by the easyROB CHECKML tab:

- ROBERT's default MVL estimator, with no hyperparameters to tune;
- any compatible scikit-learn regressor or classifier, plus optional constructor
  parameter overrides;
- a `param,value` CSV containing a required `model` row;
- a saved `.joblib`/`.pkl` model on private, trusted deployments only.

Saved pickle/joblib uploads are disabled by default because loading an untrusted
pickle can execute arbitrary code. A private Space owner may enable the option
with the Space variable `CHECKML_ALLOW_PICKLE_MODELS=1`.

CHECKML keeps ROBERT's own defaults (`seed=0`, 10-times repeated 5-fold
cross-validations).
If the main CSV has a `Set` column, rows marked `Test` are held out. Otherwise,
a standardized split samples points evenly across the full target-value range.
The optional SMILES column is excluded from the descriptor matrix and is used
only to render molecular structures in the interactive plots.

Before starting CHECKML, CheckML checks that the selected target, identifiers
and descriptors exist and that X and y do not contain missing, infinite or
invalid text values. Invalid input is reported directly in the interface and
no ROBERT subprocess is started.

The public web app accepts at most 10,000 entries and 300 descriptors. Larger
databases, or users who prefer a private offline workflow, can use the
[easyROB desktop executable](https://github.com/MiguelMartzFdez/easyROB/releases/latest).

## Outputs

CheckML keeps ROBERT's reports and calculations intact, while adding:

- an immediate target-distribution plot after CSV upload;
- a live `INPUT CHECK → CHECKML → PREDICT → REPORT` progress bar that marks
  completed, active, pending and failed stages;
- an independent Live log poller that reads only the last 180 lines from disk,
  without sharing the calculation's response stream or retransmitting plots;
- a visible process heartbeat and a complete downloadable `CheckML_log.txt`;
- a manual log refresh button for browsers that throttle background tabs;
- a prominent severe/moderate/passed dashboard parsed from the ROBERT PDFs;
- reliable page-by-page previews and downloads for every generated PDF;
- interactive observed-vs-predicted, outlier and Williams plots using the exact
  values passed to ROBERT's native plotting functions;
- molecule and datapoint details that update on hover;
- the complete ROBERT output as a ZIP archive.

The raw-results download uses the clean filename `CheckML_results.zip`; each
job remains isolated internally so concurrent users cannot overwrite it.

## Hardware and data

The Space is intended for CPU hardware; a GPU is not required. By default it
uses one CPU thread per evaluation and permits as many concurrent evaluations
as detected vCPUs (eight users on an 8-vCPU Space). The vCPU count is read from
the container's cgroup quota, not the host's core count, and any `n_jobs` in a
user's hyperparameters is capped to the per-job thread count. ROBERT's CheckML
itself runs in a single process. These Space variables can
lower the limits: `ROBERT_CPU_THREADS`, `ROBERT_MAX_CONCURRENT_JOBS` and
`ROBERT_TIMEOUT_SECONDS`.

Uploaded datasets and generated results are kept only on temporary Space disk
and are deleted automatically after `ROBERT_JOB_TTL_SECONDS` (6 hours by
default, checked every hour, including Gradio's own upload cache). Do not
upload confidential data to a public Space; the interface shows the same
privacy note and points to the offline easyROB executable.
