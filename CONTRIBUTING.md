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

### Evaluation CPU budget

Each public evaluation uses **one ML worker**, independently of the queue's
concurrent-request limit. The launcher and capture runner enforce
`ROBERT_MAX_ML_WORKERS=1`, replacing any inherited value. On backend releases
supporting `ml_workers`, the runner also sets the default and appends
`--ml_workers 1` after the server-owned CLI arguments. Older releases receive
no unsupported option. CLI, YAML and API requests cannot raise the new backend's
environment-enforced ceiling.

This preserves the server's one-CPU-per-evaluation setup when newer local
ROBERT/CheckML releases default to four workers. Local scientific workflows
automatically reduce their budget to the process CPU allocation; they can
request serial execution with `ml_workers=1`. Native thread limits and the
number of simultaneous public evaluations remain separate controls.

### Native PDF libraries

PDF reports need Pango/GLib native libraries as well as Python packages.
`pdf_runtime.py` configures only the renderer/worker subprocess environment on
Windows. It respects `WEASYPRINT_DLL_DIRECTORIES`, then checks an active Conda
environment, standard MSYS2/GTK installations and existing `checkml`/`robert`
environments in common Conda installation folders. It keeps each runtime's DLLs
together and leaves the parent process and system PATH unchanged.

For a new Windows installation, follow the
[WeasyPrint Windows instructions](https://doc.courtbouillon.org/weasyprint/stable/first_steps.html#windows):
install MSYS2, then run `pacman -S mingw-w64-ucrt-x86_64-pango` in its UCRT64 shell.
For a nonstandard installation, set the documented environment variable before
launching the server, for example:

```powershell
$env:WEASYPRINT_DLL_DIRECTORIES='C:\msys64\ucrt64\bin'
.\.venv\Scripts\python.exe pdf_runtime.py --check
.\.venv\Scripts\python.exe app.py
```

The usual `.\.venv\Scripts\python.exe app.py` command needs no extra setting when
a supported native runtime is detected. Startup renders a real test PDF in an
isolated subprocess, and each selected backend worker checks its own renderer
before calculation. Missing libraries therefore fail early with setup guidance.
If the backend nevertheless exits without a PDF, partial results remain
downloadable but the evaluation is marked incomplete instead of successful.

Hugging Face installs its native dependencies/fonts from `packages.txt`. The
required startup check renders a PDF, runtime tests verify its text, and all
three scientific browser journeys require readable PDFs both in Downloads and
inside the results ZIP. Gallery tests also check that the separate figures title
stays above the images at desktop, tablet and phone widths.

## Interface assets

The page stylesheet is `assets/checkml.css`. Browser callbacks are separate
files in `assets/scripts/`; the prediction inspector and lazy preview renderer
remain in `assets/prediction-inspector.js` and `assets/preview-images.js`.
`ui_assets.py` lists these files and loads them as UTF-8 relative to its own
location, so launching from a different working directory is supported.

`app.py` binds callbacks with `js=SCRIPTS["callback-name"]` and passes `CSS` to
Gradio. The browser receives these strings in the same way as embedded code;
there is no additional JavaScript build step or script-load ordering dependency.
Keep event inputs, outputs, cancellation bindings and request guards in sync
when changing a callback. The inspector renders hover details in the browser
without a server round trip, and the parameter-table callback controls its
toolbar and in-page scroller.

Register new callback files in `ui_assets.py`. Required checks verify that every
registered script is used, that CSS/scripts are included in deployment hashes,
and that callbacks parse and are bound in the real browser configuration. The
existing browser journeys cover their behavior, layout, contrast and controls.
Save, restart the local server and refresh the browser after editing an asset.

## Python modules

`app.py` builds the Gradio interface, binds events, coordinates evaluations and
renders results. Shared responsibilities already live in smaller modules:

- `csv_validation.py` and `input_security.py`: bounded CSV reading, input checks
  and safe parameter parsing.
- `backend_versions.py` and `estimator_runtime.py`: published backend versions,
  environment preparation and version-specific model settings.
- `job_control.py`, `evaluation_state.py` and `result_provenance.py`: session-owned
  cancellation, input revisions and evaluation metadata.
- `preview_assets.py`: lazy report/structure previews with access and expiry checks.
- `ui_assets.py`: the stylesheet and registered browser callbacks.

Keep changes with the module that owns the behavior. Before removing a helper,
check event bindings, browser callbacks and test fixtures as well as direct
Python calls. The backend capture runner in `app.py` is a string executed in a
separate process; its imports belong to that runner, not to the app process.

## Interface and evaluation tests

### Repository contents and coverage

The root Python modules and `assets/` provide the running interface. The
`downloads/` files are versioned desktop installers offered by that interface;
keep older installers while their release remains in `checkml_versions.json`.
Keep that registry in ascending version order: the README version badge reads
its last release, and the interface selects the newest configured release.

The tests, browser fixtures, launchers, zoom extension, and verification scripts
under `.github/` are used by the current Actions workflow. The manual checklist
records checks that automation cannot establish. Local experiments, traces,
screenshots, and downloaded test browsers belong in the ignored
`.github/test-artifacts/` directory, which is not part of the GitHub source or
the Hugging Face deployment. `.venv/` and Python caches are also ignored.

The startup job measures Python line and branch coverage across the validation,
runtime, and process-test suites with Coverage.py. All root Python modules are
included, including unexecuted code; test fixtures and virtual environments are
excluded. The percentage does not measure JavaScript/CSS, browser journeys, or
ROBERT's scientific implementation, which lives in the ROBERT repository. The
existing browser and scientific checks still run independently.

Coverage XML is saved as the `checkml-python-coverage` Actions artifact and
uploaded to [Codecov](https://codecov.io/gh/TheAlegreGroup/checkml). Enable this
repository in the Codecov GitHub integration before expecting a percentage in
the README badge. Uploads prefer the `CODECOV_TOKEN` Actions repository secret
when configured, and otherwise use GitHub OIDC. To configure the secret, copy
this repository's upload token from Codecov's Configuration > General page
into GitHub Settings > Secrets and variables > Actions > New repository secret,
named `CODECOV_TOKEN`. Keep its value out of repository files and logs. OIDC is
disabled when the secret is available because Codecov otherwise ignores it.
An unavailable coverage service does not bypass tests or block deployment; the
measured XML remains available in Actions. The badge shows the latest report
from `main`, and will be unknown until its first upload is processed.

Keep the Codecov preparation plugins disabled (`plugins: noop`). Coverage.py
already generates XML with this repository's configuration. The uploader's
default Python plugin instead regenerates XML from the data-file directory;
with relative source paths, that can replace the measured report with an empty
one. CI rejects an empty report and checks its SHA-256 digest after upload so
the uploaded file must match the measured artifact.

To reproduce the measurement from the repository root:

```bash
python -m pip install -r .github/requirements-coverage.txt
python -m coverage run --rcfile=.github/coverage.ini -m unittest discover -s .github/tests -v
python -m coverage run --rcfile=.github/coverage.ini --append -m unittest discover -s .github/runtime_tests -v
python -m coverage run --rcfile=.github/coverage.ini --append -m unittest discover -s .github/job_tests -v
python -m coverage report --rcfile=.github/coverage.ini
python -m coverage xml --rcfile=.github/coverage.ini
```

Locked evaluation/model cards show a readable lock notice, repeat its instructions
on hover, and expose the same explanation when focused with the keyboard. Blocked
controls are inert while the card itself remains focusable. Step 3 names the
outstanding dataset/problem-type confirmations and updates after uploads, clears
and validation responses. A readable CSV keeps step 2 available for correcting
column roles or problem type even when input validation fails. Required browser
journeys cover these states, Tab order and narrow-screen layout in all engines.

The named CheckML footer links to this interface's source and bug-report template,
and to ROBERT for scientific code and protocols. Its links open in a separate
tab so the current evaluation stays available. Keep the issue template's version
instructions aligned with the visible selector and the evaluated version recorded
in the results summary/ZIP. Reports and feature requests must use data that can
be shared publicly. The navigation browser checks cover destinations, keyboard
access, new-tab behavior and narrow-screen layout in all three engines.
The link-order check uses native Tab navigation. Project links have explicit
`tabindex="0"` so WebKit also includes them when its default link-tabbing
preference skips ordinary anchors; no browser preference is overridden.
Tests intercept GitHub navigation locally and verify that the bug-report
template exists in the checkout.

The required `CheckML interface and evaluation` PR check aggregates five parallel
browser jobs and the Windows/Linux cancellation matrix. Every dependency must
succeed; failed, skipped or cancelled dependencies fail the required check. The
browser jobs launch isolated applications and exercise the real interface. They check the
main controls and documentation, version-dependent installers, CSV validation,
column detection, confirmation gating, clearing/replacing uploads, and collapsed
help/preview panels. It also runs three real evaluations: the default MVL model,
a classifier selected from scikit-learn on an alternate published release, and
a model supplied through a hyperparameters CSV with a user-defined test set.

The evaluation tests verify PDF reports, downloaded ZIP contents, version
selection, complete prediction coverage, prediction quality on deterministic
synthetic datasets, interactive plots, and test-set membership. They keep the
normal seed, splits, CV, scoring, and reporting protocols; they do not mock the
backend or depend on fixed golden scores. Production deployment also depends on
this check passing.

The three scientific journeys compare the two dashboard score cards and every
warning against the downloaded PDF's visible Results summary. The independent
test reader uses PyMuPDF, not the app's PDF parser or captured report JSON.
It checks numeric/N/A/disabled states and the full warning text, order, severity
and interpolation/boundary column. Expectations come from each run's report;
there are no fixed numeric scores that must change with sklearn upgrades.
An unreadable or ambiguous summary fails the check. Page headers/footers,
wrapped text and PDF ligatures are treated as layout rather than content.
`report-agreement.json` is saved with each scientific test's artifacts.

Synthetic PDF/browser cases exercise long warning lists, joint warnings,
boundary section pointers without an extrapolation keyword, unavailable scores
and classification. These test presentation only. Negative tests deliberately
change in-range scores or remove, duplicate, move and reclassify warnings to
verify that the independent comparison detects each mismatch. The ordinary
scientific suite still runs the unmodified ROBERT evaluations on Linux.

Result-disclosure tests check the diagnostic explanation/legend, both
considerations panels and warning guidance. Each starts collapsed, retains its
icon/instruction, opens with Enter and closes with Space. The legend entries and
documentation link stay on separate lines. Link tests check the expected score
documentation fragments, new-tab behavior and `noopener noreferrer`; navigation
is intercepted locally so CI does not depend on documentation-server uptime.

The same required browser suite measures the closed help-box bottoms and
considerations spacing at desktop widths, then checks the stacked layout at
720, 390 and 320 pixels. It includes regression, classification and missing
diagnostic metrics. Expanded content must fit without overlapping other panels
or causing horizontal page overflow. The diagnostics stay above warnings and
the warning guidance stays below them. Screenshots are saved with the test
artifacts; there are no fixed image snapshots or font-dependent pixel baselines.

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

The groups in `.github/scripts/interface_suites.py` balance the recorded test
times (run 47546669695), excluding each runner's dependency installation:

| Parallel group | Suites | Prior test duration |
| --- | --- | --- |
| Evaluations | Three real scientific evaluations and PDFs | About 3m 10s |
| Inputs and accessibility | UI/CSV validation, native zoom and accessibility | About 2m 15s |
| Cancellation and Chromium | Stop/restart and Chromium compatibility | About 3m 17s |
| Results and performance | Result rendering and large-dataset performance | About 3m 24s |
| Firefox and WebKit | Compatibility journeys in both engines | About 2m 38s |

Each runner installs only its needed browsers and saves a separately named
artifact. All groups run even if another fails; suites within a group also
continue after a failure so their diagnostics are collected. Failures still
fail the group and the required aggregate check. No `continue-on-error` is used.
Test-plan checks ensure that all original suites remain assigned exactly once.
Run a single group locally with `python .github/scripts/interface_suites.py
--group inputs-and-accessibility`; ordinary `check_interface.py` commands remain
available for individual suites. Setup time and runner availability affect the
total wall time; these figures are measurements of the tests, not time limits.

On PRs, `Verify Hugging Face deployment` starts after validation, alongside the
browser jobs, and verifies the already-deployed base revision. It has a five
minute verification deadline. On main, the deploy job runs the same verifier
after upload, allowing up to 15 minutes for the new build to become ready.
Verification still checks every deployed file, the revision marker and running
application. Up to four content downloads run concurrently, progress is printed
per file, and request timeouts respect the overall deadline.

The same required PR check also runs a focused compatibility suite in Chromium,
Firefox and WebKit. It reuses CSV loading/confirmation/clear, navigation,
documentation and disclosure keyboard journeys, regression/classification
inspectors, and unavailable-score checks. Results are explicitly simulated in
this suite; the ordinary Chromium scientific journeys remain unchanged.
All three engines must pass; a missing browser or failed check fails the job.
WebKit coverage exercises that engine, not the branded Safari application.

The compatibility suite checks normal reflow down to 320 CSS pixels and actual
200% text enlargement at desktop and narrower widths. It measures page and panel
overflow, clipping, expanded help, result cards/warnings and usable controls.
The test helper doubles computed font sizes, including Gradio's pixel-sized
fonts, and the root font for generated instruction text. It disables transitions
only inside these tests so measurements do not sample an intermediate size.
This text-enlargement mode is separate from native browser zoom: a 320 CSS-pixel
viewport supplies the reflow width equivalent to a 1280-pixel page at 400% zoom.
Screenshots and `reflow.json`
record the engine/version, viewport and text scale without golden-image baselines.
WebKit's exact stackless deferred ResizeObserver delivery notification is recorded
separately in `resize-notifications.json`. The layout must settle for 500 ms and
the notification count is bounded; persistent delivery loops fail. Actual
JavaScript exceptions, including exceptions with the same message and a stack,
still fail. Production error handling is unchanged.

To run this focused suite locally after installing browser-test dependencies:

```bash
python -m playwright install --with-deps chromium firefox webkit
python .github/scripts/check_interface.py --compatibility-only --browser chromium
python .github/scripts/check_interface.py --compatibility-only --browser firefox
python .github/scripts/check_interface.py --compatibility-only --browser webkit
```

Use a different `--artifacts` directory for each engine to retain all screenshots.
Clear `CHECKML_TEST_BROWSER_EXECUTABLE` before switching away from a locally
configured Chrome/Edge executable; Firefox/WebKit need Playwright's own builds.
For focused debugging, add a quoted pattern such as `--test "*inspector*"`.
Repeat `--test` to select several patterns; an unmatched selection fails rather
than reporting an empty successful run. CI uses the complete suite without filters.

The required PR job also runs `--accessibility-only` in Chromium. A test-only
extension uses [`chrome.tabs.setZoom`](https://developer.chrome.com/docs/extensions/reference/api/tabs#method-setZoom)
at 100%, 200% and 400% in an isolated browser profile. It verifies the actual zoom
factor, device pixel ratio and reduced CSS viewport width, then checks locked
cards, configured forms, expanded help, result cards/warnings and keyboard focus.
There are no CSS/font overrides in this test. `native-zoom.json` records browser
version and dimensions, with screenshots captured from the browser viewport.
The extension is never installed in the app or the user's normal browser profile.
This needs Playwright's full Chromium build, installed by the normal browser
installation command above; a headless-shell-only install is insufficient.

A second test reads Chromium's accessibility tree before upload, while waiting
for confirmations, when ready, and after evaluation. It checks accessible names,
lock descriptions, blocked controls, native disclosure state, progress values and
the persistent polite announcement region. `accessibility-*.json` saves the tree.
These are browser semantics checks; spoken screen-reader output and actual Safari
still need the [manual interface checks](.github/MANUAL_INTERFACE_CHECKS.md).

```bash
python .github/scripts/check_interface.py --accessibility-only
```

The required check also runs `--performance-only` in Chromium with three
deterministic workloads: 1,000 rows/30 descriptors for regression, the online
limits of 10,000 rows/300 descriptors for regression, and 10,000 rows/30
descriptors with four classes. Compact numeric values keep every CSV below
20 MB. Predictions and a 45-page PDF are test fixtures; fitting is omitted.
The production CSV reader, validation, prediction-store preparation, all three
interactive plots, inspector and lazy preview routes execute normally.
The separate real scientific evaluations remain required.

Each case saves `performance.json` with platform/browser details, upload and
confirmation times, results delivery, plot rendering, last-row search, frame
gaps, payload sizes and separately measured server postprocessing. Fixture CSV
generation has its own timing and is excluded from postprocessing. These are
observations on the test machine, not promises about public-server speed.
Generous timing ceilings detect major regressions: 90 seconds for upload/results,
60 for plot rendering/server preparation, 5 for search, and no search-phase
frame gap of 2 seconds or upload-phase gap of 5 seconds. Structural checks bound
payload sizes and native option counts, retain every prediction row and forbid
eager molecule/PDF rendering. Inspector searches must not queue server callbacks.

Dataset previews retain every column and at most 100 rows, with a 6,000-cell
budget for wide tables. A 303-column CSV therefore shows 19 preview rows, and
the input summary reports that count. Validation, distribution, evaluation and
downloaded datasets still use all rows. Regression does not build hidden
classification-filter options. Runtime/browser checks protect both bounds.

```bash
python .github/scripts/check_interface.py --performance-only
```

Cancellation tests also run against real child/grandchild processes on Windows
and Linux. The required interface check explicitly fails if either platform's
cancellation tests fail. Its separate browser cancellation test starts controlled
workers through the real interface, checks that Stop affects only its own
session, and restarts an evaluation in that same browser session. These controlled
workers are test fixtures; the three scientific evaluation tests still use ROBERT.

This process-test matrix uses uv's managed interpreter in a dedicated environment.
Some security-only CPython patches have no Windows artifact in `setup-python`;
uv keeps both platforms on the exact version read from `README.md`. The psutil
constraint still comes from `requirements.txt`; there is no separate Windows pin.

```bash
python -m unittest discover -s .github/job_tests -v
python -m unittest discover -s .github/runtime_tests -v
python .github/scripts/check_interface.py --cancellation-only
```

Stopping during first-use version preparation cancels that evaluation's wait.
The shared environment installation can finish in the background so another
user's evaluation is not interrupted.

Windows log-download sharing collisions use a short bounded retry, followed by
a separate log snapshot if needed, so cancellation can still finish and retain
the complete log. Required runtime/browser checks cover stopping and restarting.

Automatic log polling starts only when a current evaluation has a live log and
an active session-owned job. The timer is off on initial load, while queued or
preparing an environment, and after success, error, timeout, Stop or input
changes. Final logs remain available through `Refresh log now` and download;
a manual refresh does not restart polling after completion. Running and
finalizing evaluations retain the independent heartbeat/progress updates.

Log paths stay in private Gradio session state. Activity checks do not read the
log, and automatic/manual refreshes share one listener with at most one pending
refresh. Browser generations discard delayed activity and log responses, so an
old response cannot reactivate a stopped timer or restore previous progress.
Required browser checks count actual polling requests during idle, queued,
running and terminal states, including Stop/restart and delayed responses.

The evaluation progress bar exposes completed stages (0–3), its accessible
name and a description of the current phase. The visual fill retains a small
active-stage hint; it is not an elapsed-time estimate. A persistent polite
status region outside the tabs announces input checking, version preparation,
stage changes, completion, failure and cancellation without moving focus.
Heartbeat updates and repeated manual refreshes do not repeat announcements.
Required runtime/browser checks cover these semantics, stage transitions,
quiet heartbeats, completion across tab changes and stale-response rejection.

Changing a dataset, column role, problem type, model source/parameters, or
CheckML version clears previous scores, reports, figures, prediction plots,
download links, and live-log state together. Changing those inputs during an
evaluation stops that session's worker and cancels its queued evaluation.
Other users' evaluations continue. Each session tracks an input revision so
an obsolete evaluation or delayed log refresh cannot restore old output.
A new evaluation also clears old results before validation or first-use version
preparation begins. Downloads already saved on the user's computer are retained.

Completed results include a compact evaluation summary: uploaded CSV filename,
target, model, problem type, dataset/descriptor counts, resolved CheckML version,
and the worker's start time in UTC. These fields are captured before worker
execution, independently of later interface selections. The same snapshot is
saved in `CheckML_evaluation.json` in the results ZIP. It contains no absolute
server paths or session identifiers; scientific reports and protocols are unchanged.

Unavailable subscores display `Not available` with an empty neutral track and
no fill element, even if the captured report data contains numeric values.
Missing or non-finite subscore values use the same presentation. Available zero
scores retain their numeric label and zero-width fill; penalty rows remain
text-only. The required runtime/browser checks cover these distinctions and the
manual-partition scientific evaluation verifies unavailable-score rendering.

Colored text uses separate foreground tokens from pastel backgrounds, borders
and bar fills. Targeted browser checks measure the rendered text against its
effective sRGB background, including transparent backgrounds and ancestor
opacity, using the WCAG relative-luminance formula. They require at least
4.5:1 for the tested validation headings, score/subscore values, warning labels,
diagnostic legends and progress/heartbeat text, including unavailable scores.
These checks run within the required interface workflow and save measurements
as `contrast.json`; they are not a complete WCAG accessibility audit.

The datapoint inspector uses labeled native search/select controls. All records
are searchable by ID, set, observed value or predicted value; at most 200 matching
choices are mounted at once, with an explicit count when more are available.
Classification also offers observed/predicted-class pairs with cell counts.
A confusion-matrix click sets that filter and clears any individual selection,
including for empty cells. Hovering a matrix cell shows only its cell summary.
Regression hover is a temporary preview; clicking or choosing a point keeps it
selected. Moving away restores that selection. Classification details show
class labels and correctness instead of regression-only residual diagnostics.

Filtering and selection run locally; only the displayed molecular image is
requested from the server. The panel and
plots carry the same run/table identifier so old plot events and delayed hover
callbacks cannot populate a new inspector. A new prediction table/evaluation
starts without an individual selection. Text is assigned through DOM text APIs,
and the server escapes the JSON metadata attribute. Required runtime/browser
tests cover matrix membership, keyboard selection, empty cells, missing
structures, capped lists/searching later rows, and clearing/table changes.

Result preparation registers molecular previews without parsing or drawing
SMILES. The selected/hovered point requests its image through an opaque,
server-registered URL. PDF metadata is prepared only when the PDF tab opens;
an IntersectionObserver then requests individual pages near the viewport.
Reopening a report reuses the same page URLs. Invalid/expired previews show a
fallback while the report download and datapoint details remain available.

`preview_assets.py` keeps manifests and images in a private temporary directory
blocked from Gradio's general file endpoint. Its image endpoint reuses Gradio's
configured authentication and accepts registered identifiers, with no arbitrary
client-supplied paths or rendering expressions. Rendering is serialized and
queued asynchronously, uses atomic cached images, and does not extend the
retention deadline. PDF raster dimensions/pixel counts and molecular preview
sizes are bounded; oversized/invalid structures affect only their preview.
The original dataset, downloadable PDF and scientific evaluation are unchanged.
Preview responses also carry a browser generation so a delayed PDF callback
cannot restore an old report after input changes, Stop, or a new evaluation.
Required runtime/browser tests cover lazy preparation, concurrent cache reuse,
authentication, expiry, blocked manifests, scrolling, errors and stale responses.

The target distribution follows the selected problem type: regression uses a
numeric histogram, including targets with only a few distinct values, while
classification uses class counts, including numeric class labels. Missing
entries are counted explicitly. Non-numeric or infinite regression targets
produce an explanation instead of being silently dropped from the histogram.
Changing the target or problem type refreshes the preview through one listener
that keeps the latest pending selection.

Up to 30 classes are shown individually. Above that limit, the 29 most frequent
classes have individual bars and all remaining entries are combined in a distinct
`Other` bar. The caption reports the number of combined classes and entries;
bar counts always sum to all non-missing targets. Real classes named `Other`
retain their own bar. Longer class lists use horizontal bars, and shortened
labels remain available in full in tooltips. This grouping changes only the
preview; the dataset and scientific evaluation are unchanged. Required runtime
and browser tests cover these counts, problem/target switches, upload/clear,
and the narrow-screen chart layout.

Estimator choices, constructor defaults and hyperparameter constraints come
from the selected CheckML release's Python environment, including its installed
scikit-learn version. `estimator_runtime.py` shares one cached catalog per
release and a bounded JSON probe for environments outside the web interpreter.
It instantiates estimators to validate parameters without fitting them. No
catalog, defaults or validation silently fall back to another release.

Model settings load on demand for the picker and parameter CSV sources. A
first-use installation is shared between sessions and awaited asynchronously;
disconnecting does not cancel another session's preparation. MVL does not need
this catalog. Version/model changes hide the previous table and disable
evaluation until the matching schema is ready. Changing versions resets
overrides, even when constructor defaults happen to be identical. Tagged
responses prevent a delayed catalog or validation from restoring stale settings.
Failed preparation leaves evaluation disabled and has a retry cooldown. The
required runtime and browser checks cover version-specific schemas/constraints,
parameter CSVs, stale tables/responses, loading failures and recovery.
Column-scope confirmations also use captured values and tagged responses, so
Clear cannot invalidate an in-flight dropdown request or restore old warnings.

The required interface check includes a deterministic browser suite for these
transitions, using simulated scores and real downloadable PDF/ZIP files. The
three scientific evaluations still use the real, unmodified ROBERT backend.
The default regression journey also verifies clearing results after a real run.

```bash
python .github/scripts/check_interface.py --results-only
```

CSV integrity failures are blocking errors, with no confirmation override.
Headers must be non-empty and unique without surrounding whitespace; only one
case-insensitive `Set` column is allowed. Name/ID values must be present, unique,
and free of surrounding whitespace. Numeric equivalents such as `1`, `01`, and
`1.0` are ambiguous across CSV readers and must be replaced with distinct IDs.
Replicate measurements remain separate rows and need separate datapoint IDs.
The interface does not repair or merge user data.

The preflight requires five training/CV rows after splitting. Classification
also requires two or more classes, at least five training/CV entries per class,
and representation of each class in the test set. Manual test partitions need
at least two test rows. A `Set` column without any `Test` rows still uses the
documented automatic split. These checks do not change ROBERT's evaluation
protocol. Invalid inputs are checked again before backend preparation or worker
creation, even when confirmation flags are supplied through the API.

Public uploads have a 20 MB transport limit (20,000,000 bytes), configured by
`ROBERT_MAX_UPLOAD_MB`. Dataset parsing uses that same limit before opening the
file. Hyperparameter CSVs have an additional 1 MB application limit and at most
256 parameter rows. Gradio applies the global transport limit while receiving
each file; the smaller parameter limit is checked immediately when that CSV is
loaded. These are per-file bounds, not a total disk quota or a request-rate limit.
Three million full-precision values can exceed 20 MB even within the row and
descriptor limits; keep the original data and use offline execution in that case.

The privacy notice describes a cleanup age threshold, rather than an exact
deletion deadline. `ROBERT_JOB_TTL_SECONDS` defaults to six hours. App-owned
jobs, reports and preview files are checked hourly, including when no new
evaluations start; starting an evaluation also triggers a cleanup pass.
Gradio's upload/cache cleanup uses the same age threshold and shared
`CLEANUP_INTERVAL_SECONDS`. Each stored copy ages independently, so this is not
a single deadline measured from the initial upload. Scheduling, a suspended
service or filesystem errors can delay removal. Users should download results
promptly and use offline execution for confidential data. Runtime/browser checks
cover the displayed policy, configured schedules and expired versus recent files.

Before dataframe allocation, a streaming preflight checks the entire CSV for
row/column bounds, consistent row widths, binary signatures/control bytes,
and spreadsheet-formula-like prefixes (`=`, `+`, `-`, `@`, including whitespace
and Unicode variants). Signed numeric literals and ordinary SMILES remain valid.
It caps cells at 32,768 characters, headers at 256, logical records at 131,072,
and blank records at 128. UTF-8/BOM and Latin-1 text remain supported. Invalid
files are rejected; values are never silently sanitized or data rows removed.

Hyperparameter names must be unique, match the selected estimator's constructor,
and include exactly one `model` row. Values must be bounded ordinary literals;
object expressions and ROBERT's reserved pickle marker are rejected in CSVs and
the editable table before preparing a backend. The picker permits edits only in
`Your value (optional)`; parameter names, defaults, and table dimensions are fixed.
The server rejects altered or stale table metadata and validates overrides with
scikit-learn's constructor constraints without fitting a model. Invalid types,
ranges, options, or quoted model class names block the input check. Checks that
depend on training data still run in the scientific worker.

Input validation captures the current controls and tags each request in the
browser. Evaluation is disabled while checking. Responses update hidden data
first, and the browser publishes a status/button update only for the current
request. Older successes and failures cannot replace newer checks. The browser
tests deliberately hold and release HTTP responses in reverse order to exercise
both cases. File inputs retain Gradio's trusted-upload preprocessing; captured
column and estimator selections are validated against the dataset and sklearn
instead of changing dropdown choices during an in-flight request.

Versioned public workers also
restrict legacy deserialization to built-in literal containers, denying global
and persistent object references. Tuples and numeric class-weight keys retain
their types. Saved-model uploads remain an explicitly trusted private-mode
feature; enabling them permits executable pickle/joblib files by design.
These checks do not perform antivirus scanning or certify a file as malware-free.
The required startup and interface checks exercise these safeguards, including
an actual multipart upload at and above the 20 MB boundary.

Artifacts default to `.github/test-artifacts/interface/` (ignored by Git).
GitHub Actions retains failure traces, screenshots, server logs, and evaluation
downloads for seven days. Full traces are saved only for failed tests to limit
artifact sizes. Open a trace with `python -m playwright show-trace`.
Fixtures contain synthetic data only. The runner uses a fresh temporary server
directory and stops its own server/evaluation processes after the tests.
