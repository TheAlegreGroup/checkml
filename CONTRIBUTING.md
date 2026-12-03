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
