# Final interface verification

Automated browser checks cover keyboard journeys, three rendering engines,
contrast, text enlargement/reflow, native Chromium zoom and the accessibility
tree. They do not verify a screen reader's spoken output or the Safari app.
Record those results separately; a WebKit pass must not be recorded as Safari.

Use a local candidate build and synthetic/public data. Record the candidate
commit, OS, browser/version, screen reader/version and any reproducible failure.

## Screen reader and keyboard

Use Safari with VoiceOver on macOS, or Chrome/Firefox with NVDA or Narrator on
Windows. Test with the chosen screen reader actually running and listen to its
output. Accessibility-tree snapshots alone do not complete this section.

- Before upload, Tab to steps 2 and 3. Their names, blocked state and upload/
  confirmation instructions should be available; their blocked controls should
  be excluded from keyboard navigation.
- Upload a valid CSV. Read the selected column roles, problem-type radio buttons,
  input summary and the descriptor/dataset confirmation labels. Tick one
  confirmation at a time; step 3 should explain what is still missing, including
  a problem-type confirmation when applicable. Focus should stay with the user.
- Try an invalid CSV (for example duplicate headers), read its failure details,
  and verify that evaluation stays unavailable until a corrected CSV is supplied.
- Select a model, edit an optional hyperparameter and read its default. Parameter
  names/defaults should remain read-only. Source/model changes should not leave
  stale settings or results in the interface.
- Run a small evaluation. Listen for stage changes, completion and cancellation;
  routine heartbeat refreshes should not repeatedly announce the same stage.
  Check one Stop/restart sequence without a keyboard trap or unexpected focus move.
- Navigate result tabs, score values/unavailable states, warnings and help
  disclosures. Enter/Space should toggle help and expose its expanded state.
  Read the diagnostic legend and documentation links.
- In classification results, use the search and native matrix-cell/datapoint
  selectors. Read the selected ID, observed/predicted classes and structure
  description or missing-structure message. Check the footer links and return
  to the original evaluation after opening an external resource.

## Safari and native zoom

Use the Safari application on macOS, with keyboard navigation enabled in the
user's normal configuration. Check one regression and one classification upload,
required confirmations, evaluation, reports/downloads and the native selectors.

At a desktop window width around 1280 pixels, use the browser's own zoom setting
at 100%, 200% and 400%. Check both the initial locked interface and results with
expanded guidance. Content may scroll vertically; ordinary cards, help text,
buttons and navigation should remain reachable without horizontal page scrolling
or overlapping content. Data tables/plots may scroll inside their own viewer.

Restore the user's zoom setting afterward. Record Safari and screen-reader
results, including any remaining issues, before marking either check complete.

## Linux CI on the candidate revision

Run the existing workflow on a PR containing the reviewed candidate changes.
Uncommitted local changes are not exercised by GitHub Actions. Record the PR,
candidate commit and Actions run URL before interpreting a run as verification.

Require the validation, startup, Windows/Linux process cancellation, full real
evaluation/browser suite, results/disclosures, three-engine compatibility,
large-dataset performance and native-zoom/accessibility checks to pass. Retain the
uploaded traces, logs and screenshots when investigating a failure. The three
scientific journeys must execute real ROBERT evaluations with the configured
runtime and Linux PDF libraries; simulated results do not replace them.

PRs intentionally skip production deployment. Their Hugging Face check verifies
the already deployed main revision; it does not deploy the candidate PR.

## Verification record

| Check | Environment and evidence | Result |
| --- | --- | --- |
| Native Chromium zoom/accessibility tree | `--accessibility-only`; JSON and screenshots in test artifacts | Record the candidate run |
| Actual screen-reader listening session | OS, browser/reader versions and candidate commit | Pending manual verification |
| Actual Safari | macOS/Safari version and candidate commit | Pending manual verification |
| Full Linux CI | Candidate commit, PR and Actions run URL | Pending candidate CI run |
