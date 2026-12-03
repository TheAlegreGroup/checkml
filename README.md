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
and open the live log. When the outputs are ready, CheckML shows a **Results
ready** notice and opens **Results → Diagnosis**. If the run only produces a
ZIP, CheckML opens **Results → Downloads**. The Results tab also contains the
PDF preview, interactive plots, and figures. The desktop banner offers CheckML
installers for Windows, macOS, and Debian/Ubuntu to run evaluations locally.
The **Version for web and desktop** selector controls the ROBERT release used for
web evaluations and the version downloaded by each desktop button.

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

The web evaluation and desktop downloads share one selector. The newest
configured release is selected by default. Choose an earlier release to run an
evaluation with its ROBERT version or download its corresponding installer.
The output ZIP records the selected release and pinned ROBERT package in
`CheckML_version.txt`.

The Space image installs `robert==2.2.0` from `requirements.txt`. CheckML uses
that environment for the matching release. Other releases are installed from
PyPI in a separate Python environment on first use and cached for later runs.
An installation failure is reported for the selected release.

To add a release:

1. Publish the exact `robert` package version on PyPI.
2. Add its version to `checkml_versions.json`, for example `{"id": "2.2.1"}`.
   An entry can include a `requirements` list to pin additional dependencies.
3. Add the corresponding `checkml-2.2.1.exe`, `checkml-2.2.1.dmg` and
   `checkml-2.2.1.deb` in `downloads/`. A platform button is disabled for any
   version without its installer.

Use `CHECKML_PREBUILD_VERSIONS=1` to prepare environments in the background on
startup. `CHECKML_ENV_ROOT` configures the environment directory, which defaults
to persistent storage when `/data` is available. `CHECKML_DEPS_INSTALL_TIMEOUT`
sets the installation timeout in seconds.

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
CheckML desktop installers at the top of the app.

## Outputs

CheckML keeps ROBERT's reports and calculations intact, while adding:

- an immediate target-distribution plot after CSV upload;
- a live `INPUT CHECK → CHECKML → REPORT` progress bar that marks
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
upload confidential data to a public Space. The interface shows the same
privacy note and points to the CheckML desktop installers.

## Development and deployment

[GitHub](https://github.com/TheAlegreGroup/checkml) is the source repository.
Create a development branch and open a pull request against `main`. The
deployment workflow checks Python syntax, Git LFS files, and the deployment
verifier's tests on pull requests. A separate check verifies that the current
PR base on `main` is deployed to Hugging Face and running. These two checks
must pass, the PR must be up to date with `main`, and another developer must
approve before merging. Unmerged application changes are not deployed.

Every push to `main` automatically uploads the application to the existing
[Hugging Face Space](https://huggingface.co/spaces/alegregroup/CheckML).
You can also select **Run workflow** on `main` in
[GitHub Actions](https://github.com/TheAlegreGroup/checkml/actions/workflows/deploy-huggingface.yml)
to redeploy it. The workflow uses the repository's `HF_TOKEN` secret. The
previously configured `HF_USERNAME` secret is not needed for HTTP uploads.

GitHub uses SHA-256 objects and the Space uses SHA-1, so deployment uploads file
contents through Hugging Face's official `hub-sync` action rather than pushing
Git commits. Existing Space history is retained; new deployments have their
own commits. Files removed from GitHub are removed from the deployment, and
Git metadata and GitHub configuration are excluded. The deployed
`.checkml-deployment.json` records the originating GitHub commit and workflow
run. After an upload, verification waits up to 15 minutes for that exact Space
revision to reach **Running**, compares the deployed file list and SHA-256
file hashes against GitHub (including LFS contents), and checks that the
Gradio application responds. Missing, changed, or stale files and failed
builds fail the workflow. The same verification checks the deployed base
revision on PRs, so a failed deployment prevents subsequent PRs from merging.
The checks use public read access and do not expose deployment secrets to PRs.
