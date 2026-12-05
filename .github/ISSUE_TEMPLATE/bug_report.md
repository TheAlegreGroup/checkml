---
name: Bug report
about: Create a report to help us improve CheckML
title: ''
labels: bug
assignees: ddgunizar, jvalegre

---

Use this template for the CheckML interface. For bugs or changes in CheckML's scientific calculations or evaluation protocols, use the [ROBERT repository](https://github.com/TheAlegreGroup/robert).

**Describe the bug**
A clear and concise description of what the bug is.

**Steps to reproduce**
Describe the steps that caused the problem, including the dataset columns, model and evaluation options selected. If you used a command line, include the exact command.

**Expected behavior**
A clear and concise description of what you expected to happen and what happened instead. Include the error message, if any.

**CheckML version**

 - CheckML: [e.g. 2.2.3]

For the web app, include the release selected in **CheckML version**. For completed evaluations, use the version shown in the results summary (also saved in `CheckML_evaluation.json`). Attach `CheckML_version.txt` from the results ZIP if available.

**Installation followed**
Did you use the Hugging Face web app, a desktop installer (Windows, macOS or Linux), or run CheckML from source? For desktop or source installations, include the installation steps and commands used.

**System**

 - OS: [e.g. Windows 11]
 - Browser and version: [if using the web app]

**Additional information**
Only attach information you may share publicly. Check and redact CSV, JSON, log, report and ZIP contents before attaching them. If available and safe to share, include:

 - The downloaded `CheckML_results.zip`, including the generated reports and results.
 - The `CheckML_log.txt` file or available error log, especially if the evaluation failed before producing results.
 - A small input CSV that reproduces the problem, along with the model type and parameters or parameter CSV used.
 - Screenshots, if helpful.
