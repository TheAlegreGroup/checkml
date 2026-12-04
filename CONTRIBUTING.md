# Developing the CheckML interface

## Runtime versions

Change `python_version` and `sdk_version` only in the YAML configuration at the
top of `README.md`. Hugging Face reads these settings directly. CI and
`runtime_config.py` read the same values; do not add another Gradio pin to
`requirements.txt` or Python pins to the workflow.

`gradio_compat.py` separately identifies a known affected Gradio release. That
guard records which release needs the workaround; it is not a runtime setting
to update when upgrading Gradio. The startup tests verify future upgrades.

## Local preview on Windows

From the repository folder in PowerShell, with `uv` installed:

```powershell
$pythonVersion = uv run python runtime_config.py --python-version
uv venv --python $pythonVersion .venv
.\.venv\Scripts\python.exe runtime_config.py --install
.\.venv\Scripts\python.exe app.py
```

For an existing environment that already matches the configured Python
version, run just the last two commands. If Python changes, recreate the
environment using the configured version. `requirements.txt` lists the other
dependencies; using it alone does not install Gradio for a local preview.

Open the local URL printed by Gradio. Save changes, stop the server with Ctrl+C,
restart it, and refresh the browser to preview edits before committing.

## Interface and evaluation tests

The required `CheckML interface and evaluation` PR check launches an isolated
application and exercises Chromium through the real interface. It checks the
main controls and documentation, version-dependent installers, CSV validation,
column detection, confirmation gating, clearing/replacing uploads, and collapsed
help/preview panels. It also runs three real evaluations: the default MVL model,
a classifier selected from scikit-learn on an alternate published release, and
a model supplied through a hyperparameters CSV with a user-defined test set.

The evaluation tests verify PDF reports, downloaded ZIP contents, version
selection, complete prediction coverage, prediction quality on deterministic
synthetic datasets, interactive plots, and test-set membership. They keep the
normal seed, splits, CV, scoring, and reporting protocols; they do not mock the
backend or compare fragile exact scores. Production deployment also depends on
this check passing.

After installing the application with `runtime_config.py --install`, run:

```bash
python -m pip install -r .github/requirements-interface.txt
python -m playwright install --with-deps chromium
python .github/scripts/check_interface.py
```

The full evaluation tests require the PDF system libraries listed in
`packages.txt`; CI installs them on Ubuntu. For interface-only development,
`python .github/scripts/check_interface.py --ui-only` omits the scientific runs.
CI always runs the full suite. To use an existing Chromium-based browser locally,
set `CHECKML_TEST_BROWSER_EXECUTABLE` to its executable path.

Artifacts default to `.github/test-artifacts/interface/` (ignored by Git).
GitHub Actions retains failure traces, screenshots, server logs, and evaluation
downloads for seven days. Full traces are saved only for failed tests to limit
artifact sizes. Open a trace with `python -m playwright show-trace`.
Fixtures contain synthetic data only. The runner uses a fresh temporary server
directory and stops its own server/evaluation processes after the tests.
