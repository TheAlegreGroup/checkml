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
[ROBERT](https://github.com/jvalegre/robert/tree/ddg_branch). It builds and
validates a chemical machine-learning model from a CSV dataset, then turns the
ROBERT report into a concise diagnostic dashboard.

The dashboard shows:

- the ROBERT score out of 10;
- the overall model assessment;
- failed tests first, in red;
- tests needing attention, in amber;
- passed tests, in green;
- ROBERT's severe and moderate warnings;
- the original PDF reports, figures, predictions and complete ZIP archive.

The scores, component values and warning text are read directly from the PDF
report produced by ROBERT. CheckML does not define a separate scoring system.

## Input

- A comma-, semicolon- or tab-separated CSV file.
- One target column.
- One column containing datapoint names or IDs.
- Numeric descriptor columns used to build the model.
- Optionally, a SMILES column and an external test CSV.

The default settings provide a straightforward ROBERT check. Split, CV,
algorithm and optimization controls remain available in the collapsed advanced
sections for experienced users.

## Hardware and data

The Space is intended for CPU hardware; a GPU is not required. By default it
runs one job at a time with two CPU threads. These Space variables can change
the limits: `ROBERT_CPU_THREADS`, `ROBERT_MAX_CONCURRENT_JOBS` and
`ROBERT_TIMEOUT_SECONDS`.

Uploaded datasets and generated results are kept only on temporary Space disk.
Do not upload confidential data to a public Space.
