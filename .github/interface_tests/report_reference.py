"""Independent PDF reference for dashboard/report agreement tests.

Read the report's visible Results summary, rather than app.py's PDF parser or
the captured JSON that supplies the dashboard. Values belong to each run;
there are no golden scores tied to a particular sklearn release.
"""

import re
import unicodedata

import pymupdf


def normalized(text):
    return " ".join(unicodedata.normalize("NFKC", text).replace("\u00ad", "").split())


def pdf_summary(pdf_bytes):
    with pymupdf.open(stream=pdf_bytes, filetype="pdf") as report:
        text = "\n".join(page.get_text(sort=False) for page in report)
    lines = [normalized(line) for line in text.splitlines() if normalized(line)]
    # A long summary can span pages. Running titles, dataset names and page
    # numbers are not part of a card, even when PDF paint order interleaves them.
    lines = [line for line in lines if not (
        re.fullmatch(r"(?:Page\s*\d+\s*of\s*\d+|\d+|[A-Za-z0-9_-]+\.csv)", line, re.IGNORECASE)
        or line.casefold().startswith(("robert report", "checkml report", "robert v"))
    )]
    summaries = [index for index, line in enumerate(lines) if line == "Results summary"]
    if len(summaries) != 1:
        raise ValueError("Expected one readable Results summary in the downloaded PDF.")
    lines = lines[summaries[0] + 1:]
    try:
        scores_start = lines.index("Scores")
        warnings_start = lines.index("Warnings", scores_start + 1)
    except ValueError:
        raise ValueError("The PDF summary is missing its Scores or Warnings section.") from None
    score_text = " ".join(lines[scores_start + 1:warnings_start])
    scores = {}
    for area, heading in (("interpolation", "Interpolation"), ("boundary", "Boundary robustness")):
        match = re.search(
            re.escape(heading) + r"\s*(?:\(related to extrapolation\)\s*)?"
            r"(?:(?P<number>N/A|\d+(?:\.\d+)?)\s+out of 10\b|(?P<disabled>Disabled for classification))",
            score_text,
        )
        if match is None:
            raise ValueError(f"The PDF summary has no readable {heading} score card.")
        scores[area] = match.group("number") or match.group("disabled")
    warnings = {area: {severity: [] for severity in ("severe", "moderate")}
                for area in ("interpolation", "boundary")}
    area = severity = None
    parts = []

    def finish():
        if parts:
            if area is None or severity is None:
                raise ValueError("A PDF warning has no area or severity.")
            warnings[area][severity].append(normalized(" ".join(parts)))
            parts.clear()

    for line in lines[warnings_start + 1:]:
        if line.startswith(("For more information", "CV-Test Split Diagnostic")):
            break
        if line in {"Interpolation warnings", "Boundary robustness warnings"}:
            finish()
            area = "interpolation" if line == "Interpolation warnings" else "boundary"
            severity = None
        elif line in {"SEVERE WARNING", "MODERATE WARNING"}:
            finish()
            severity = "severe" if line == "SEVERE WARNING" else "moderate"
        elif line.startswith(("No interpolation warnings", "No boundary robustness warnings",
                              "Boundary robustness is not evaluated for classification")):
            continue
        elif severity:
            parts.append(line)
    finish()
    return {"scores": scores, "warnings": warnings}


def dashboard_summary(page):
    """Read visible values from the DOM without recomputing model diagnostics."""
    diagnostic = page.locator(".model-diagnostic")
    if diagnostic.count() != 1:
        raise ValueError("Expected one model diagnosis for this evaluation.")
    scores, warnings = {}, {}
    for area in ("interpolation", "boundary"):
        card = diagnostic.locator(f".{area}-score")
        scores[area] = normalized(card.locator(".score-value, .score-disabled-value").inner_text())
        column = diagnostic.locator(".score-warning-column").nth(0 if area == "interpolation" else 1)
        warnings[area] = {}
        for severity in ("severe", "moderate"):
            warnings[area][severity] = [normalized(text) for text in
                                       column.locator(f".warning-card.{severity} .warning-text").all_inner_texts()]
    return {"scores": scores, "warnings": warnings}


def assert_report_agreement(test, dashboard, pdf_bytes):
    reference = pdf_summary(pdf_bytes)
    test.assertEqual(dashboard["scores"], reference["scores"], "Dashboard scores differ from the downloaded PDF")
    for area in ("interpolation", "boundary"):
        for severity in ("severe", "moderate"):
            test.assertEqual(dashboard["warnings"][area][severity], reference["warnings"][area][severity],
                             f"{severity.capitalize()} {area} warnings differ from the downloaded PDF")
    return reference
