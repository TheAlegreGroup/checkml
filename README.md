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
[ROBERT](https://github.com/jvalegre/robert/tree/ddg_branch). It runs ROBERT's
dedicated `EVALUATE` workflow on an existing scikit-learn model and turns the
result into a concise diagnostic dashboard. It does not run CURATE, GENERATE or
hyperparameter optimization.

The dashboard shows:

- the interpolation and boundary robustness scores out of 10;
- the overall model assessment;
- severe warnings first, in red;
- moderate warnings in amber;
- passed tests, in green;
- ROBERT's severe and moderate warnings;
- the original PDF reports, figures, predictions and complete ZIP archive.

The scores, component values and warning text are read directly from the PDF
report produced by ROBERT. CheckML does not define a separate scoring system.

## Input

- A comma-, semicolon- or tab-separated CSV file.
- One target column.
- One column containing datapoint names or IDs.
- The same numeric descriptor columns expected by the model.
- Optionally, a SMILES column and an external test CSV.

The model can be supplied in the same ways exposed by the easyROB EVALUATE tab:

- ROBERT's default MVL estimator, with no hyperparameters to tune;
- any compatible scikit-learn regressor or classifier, plus optional constructor
  parameter overrides;
- a `param,value` CSV containing a required `model` row;
- a saved `.joblib`/`.pkl` model on private, trusted deployments only.

Saved pickle/joblib uploads are disabled by default because loading an untrusted
pickle can execute arbitrary code. A private Space owner may enable the option
with the Space variable `CHECKML_ALLOW_PICKLE_MODELS=1`.

EVALUATE keeps ROBERT's own defaults (`seed=0`, 5-fold CV repeated 10 times).
If the main CSV has a `Set` column, rows marked `Test` are held out. Otherwise,
ROBERT creates its normal split. The optional SMILES column is excluded from the
descriptor matrix and is used only to render molecular structures in the
interactive plots.

## Outputs

CheckML keeps ROBERT's reports and calculations intact, while adding:

- an immediate target-distribution plot after CSV upload;
- a prominent severe/moderate/passed dashboard parsed from the ROBERT PDFs;
- previews and downloads for every generated PDF;
- interactive observed-vs-predicted, outlier and Williams plots using the exact
  values passed to ROBERT's native plotting functions;
- molecule and datapoint details that update on hover;
- the complete ROBERT output as a ZIP archive.

## Hardware and data

The Space is intended for CPU hardware; a GPU is not required. By default it
runs one job at a time with two CPU threads. These Space variables can change
the limits: `ROBERT_CPU_THREADS`, `ROBERT_MAX_CONCURRENT_JOBS` and
`ROBERT_TIMEOUT_SECONDS`.

Uploaded datasets and generated results are kept only on temporary Space disk.
Do not upload confidential data to a public Space.
