"""Clearly synthetic report cases for testing presentation, never model quality."""

from io import BytesIO

from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from xml.sax.saxutils import escape


SEVERE = [
    "Failing required tests (Section B.1)",
    "Tree-based algorithm, not designed to extrapolate outside the training range",
    "Overfitting observed between train and validation (Section B.4)",
]
MODERATE = [
    'Potential "faulty" outliers (Section E)',
    "Difficult to extrapolate new predictions in the upper zone (Section B.1)",
    "Predictions do not rank the points in the upper zone (Section B.1c)",
    "Descriptor-space predictions degrade (Section B.3, right)",
    "A joint issue in Interpolation and Boundary robustness (Section B.2c)",
    "max_features = 1 (integer) means ONE sample/feature in scikit-learn, use 1.0 "
    "if all of them were intended (Section H)",
]


def case(*, classification=False, available=True, warnings=True):
    data = {
        "pred_type": "clas" if classification else "reg",
        "score_available": available, "unavailable_reason": None if available else "user_set",
        "interpolation_score": 8.5, "boundary_score": None if classification else 2.4,
        "interpolation_subscores": [
            {"label": "1. Model vs flawed models", "value": -1.5, "penalty": True},
            *[{"label": label, "value": 2.0, "maximum": 2} for label in (
                "2. CV predictions", "3. Test set predictions", "4. Train vs validation gap",
                "5. CV vs test consistency", "6. Prediction stability",
            )],
        ],
        "boundary_subscores": [
            {"label": label, "value": value, "maximum": maximum} for label, value, maximum in (
                ("Extrapolation to higher y values", .8, 4),
                ("Extrapolation to lower y values", 1.2, 4),
                ("Descriptor-space extrapolation", .4, 2),
            )
        ],
    }
    captured = {"severe": SEVERE.copy() if warnings else [], "moderate": MODERATE.copy() if warnings else []}
    areas = {
        "interpolation": {"severe": [SEVERE[0], SEVERE[2]], "moderate": [MODERATE[0], MODERATE[4], MODERATE[5]]},
        "boundary": {"severe": [SEVERE[1]], "moderate": MODERATE[1:5]},
    }
    if not warnings:
        areas = {area: {severity: [] for severity in ("severe", "moderate")} for area in areas}
    if classification:
        areas["boundary"] = {"severe": [], "moderate": []}
    expected = {"scores": {
        "interpolation": "8.5" if available else "N/A",
        "boundary": "Disabled for classification" if classification else "2.4" if available else "N/A",
    }, "warnings": areas}
    return data, captured, expected


def summary_pdf(expected):
    """Produce a real PDF with wrapped, two-column summary cards."""
    stream = BytesIO()
    doc = SimpleDocTemplate(stream, pagesize=(8.27 * inch, 11.69 * inch),
                            leftMargin=35, rightMargin=35, topMargin=30, bottomMargin=30)
    styles = getSampleStyleSheet()
    normal = styles["BodyText"]
    normal.fontSize, normal.leading = 10, 13
    paragraph = lambda text: Paragraph(escape(text), normal)
    rows = [paragraph("Results summary"), paragraph("Simulated report for interface presentation tests"),
            Spacer(1, 10), paragraph("Scores")]
    cells = []
    for area, title in (("interpolation", "Interpolation"), ("boundary", "Boundary robustness")):
        value = expected["scores"][area]
        cells.append([paragraph(title), paragraph(value)] + ([] if value == "Disabled for classification" else [paragraph("out of 10")]))
    table = Table([cells], colWidths=[255, 255])
    table.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("BOX", (0, 0), (-1, -1), 1, colors.gray)]))
    rows += [table, Spacer(1, 12), paragraph("Warnings")]
    cells = []
    for area, title in (("interpolation", "Interpolation warnings"), ("boundary", "Boundary robustness warnings")):
        cell = [paragraph(title)]
        for severity in ("severe", "moderate"):
            for warning in expected["warnings"][area][severity]:
                cell.extend([paragraph(severity.upper() + " WARNING"), paragraph(warning), Spacer(1, 5)])
        if len(cell) == 1:
            cell.append(paragraph("Boundary robustness is not evaluated for classification." if expected["scores"][area] == "Disabled for classification"
                                  else f"No {area if area == 'interpolation' else 'boundary robustness'} warnings detected."))
        cells.append(cell)
    table = Table([cells], colWidths=[255, 255])
    table.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP")]))
    rows += [table, paragraph("For more information about the warnings, see the documentation.")]
    doc.build(rows)
    return stream.getvalue()
