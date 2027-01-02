"""Generate CheckML v5 Sections C to E, separately or with pages 1 to 4.

All measurements and plots come from one report. This file prepares display
labels, shares and navigation. It does not fit, evaluate or score a model.
"""

from __future__ import annotations

import base64
from contextlib import contextmanager
from decimal import Decimal
from pathlib import Path

from reportlab.lib.utils import ImageReader
from reportlab.pdfbase.pdfdoc import PDFString

from checkml import _frontpage_primitives as r
from checkml import _frontpage_details as rd
from checkml import _report_analysis_layout as rb
from checkml._frontpage_primitives import W, H, L, R, RIGHT, COL, PAD, BODY, BOLD, width, number

FULL = RIGHT - L
TOP = 128
FOOT = 774
TITLES = {"C": "Distribution of y", "D": "Feature importance", "E": "Outlier analysis"}
PLOTS = {
    "distribution": "Histogram of all observed y values with four equal-width intervals",
    "shap": "SHAP contributions to the fitted model's predictions",
    "pfi": "Permutation feature importance",
    "correlations": "Pairwise descriptor correlations",
    "outliers": "Prediction errors in units of the CV error standard deviation",
}
MARKERS = {"cv": "#61708B", "test": "#C86E57"}


def percent(count, total):
    return f"{100*count/total:.1f}%" if total else 'N/A'


def signed_term(value):
    val = Decimal(str(value))
    return ("−" if val.is_signed() else "+"), format(abs(val), "f")


class FindingsLayout:
    def prepare(self):
        self.sec = self.d["report_part"]
        self.a = self.d["analysis_cde"]
        self.total = self.d["cv_points"] + self.d["test_points"]
        self.pictures = []
        self.shares = []
        self.note = self.a.get("notes", {}).get(self.sec)
        self.urls = []

    def picture(self, key, x, top, max_w, max_h):
        path = self.base / self.a["plots"][key]
        iw, ih = ImageReader(str(path)).getSize()
        k = min(max_w / iw, max_h / ih)
        w, h = k * iw, k * ih
        left = x + (max_w - w) / 2
        y = top + (max_h - h) / 2
        self.pictures.append((key, left, y, w, h))
        self.embed_plot(path, left, y, w, h)

    def main_panel(self, end, title, subtitle, reserved=0):
        self.box(L, TOP, FULL, end - TOP, "paper", 8)
        self.box(L, TOP, FULL, 48, "wash", 8)
        self.box(L, TOP + 36, FULL, 12, "wash")
        self.box(L, TOP, FULL, end - TOP, None, 8, "line", 0.75)
        self.text(
            L + PAD,
            TOP + 21.5,
            title,
            13.4,
            BOLD,
            "ink",
            tracking=-0.39,
            limit=FULL - 2 * PAD - reserved,
        )
        self.text(
            L + PAD,
            TOP + 36.5,
            subtitle,
            8.9,
            BODY,
            "secondary",
            tracking=-0.055,
            limit=FULL - 2 * PAD - reserved,
        )

    def section_title(self, x, y, title, sub, span=FULL):
        self.text(x, y, title, 13.4, BOLD, "ink", tracking=-0.38, limit=span)
        if sub:
            self.text(x, y + 15, sub, 8.95, BODY, "secondary", tracking=-0.065, limit=span)

    def table_head(self, y, columns, x=L, w=FULL):
        self.box(x, y, w, 21, "subhead", 3.2)
        for pos, label, align in columns:
            self.text(pos, y + 13.5, label, 8.55, BOLD, "secondary", align, tracking=-0.09)

    def histogram(self):
        title = self.d["target"] + " histogram"
        self.main_panel(
            509,
            title,
            f"The five bars count all {self.total} CV and test points. The red dashed lines mark the four intervals used to assess uniformity.",
        )
        self.picture("distribution", L + PAD, 187, FULL - 2 * PAD, 311)

    def intervals(self):
        self.section_title(
            L,
            536,
            "Points by interval",
            "Q1 to Q4 each span a quarter of the observed y range. Quartiles divide the data into groups of similar size.",
        )
        end = RIGHT - 11
        xbar = L + 196
        barw = end - 50 - xbar
        self.table_head(
            562,
            [
                (L + 10, "Interval", "left"),
                (L + 158, "Points", "right"),
                (xbar, "Share of all points", "left"),
            ],
        )
        keymark = end - width("25% if uniform", 8.55, BODY, -0.04) - 6
        self.line(keymark, 567, keymark, 578, "secondary", 1.1)
        self.right(end, 575.5, "25% if uniform", 8.55, BODY, "secondary", tracking=-0.04, limit=82)
        for i, count in enumerate(self.a["interval_counts"]):
            center = 583 + (i + 0.5) * 29
            self.text(L + 10, center + 3.3, f"Q{i+1}", 9.6, BOLD, "ink", tracking=-0.12)
            if i in (0, 3):
                self.text(
                    L + 33,
                    center + 3.3,
                    "Lowest y" if i == 0 else "Highest y",
                    8.9,
                    BODY,
                    "secondary",
                    tracking=-0.05,
                )
            self.right(L + 158, center + 3.3, str(count), 9.6, BOLD, "ink")
            self.shares.append((count, self.total))
            self.box(xbar, center - 2.25, barw, 4.5, "track", 2.25)
            ext = barw * count / self.total
            if count:
                self.box(xbar, center - 2.25, ext, 4.5, "fill", min(2.25, ext / 2))
            ref = xbar + barw / 4
            self.line(ref, center - 5.5, ref, center + 5.5, "paper", 2.35)
            self.line(ref, center - 5.3, ref, center + 5.3, "secondary", 1.1)
            self.right(end, center + 3.3, percent(count, self.total), 9.45, BOLD, "ink", limit=46)
            self.line(L, center + 14.5, RIGHT, sw=0.6)

    def equation_frame(self):
        self.main_panel(
            336,
            "Linear model equation",
            f"The model was fitted to the {self.d['cv_points']} CV points used for training and validation.",
        )
        self.line(W / 2, 188, W / 2, 323, sw=0.65)

    def equation(self, standard):
        x = (L if standard else R) + PAD
        w = COL - 2 * PAD
        key = "standardized" if standard else "original"
        eq = self.a["equation"]
        self.box(x, 187, w, 20, "subhead", 3.2)
        head = "Standardized descriptors" if standard else "Original descriptor units"
        p = self.text(x + 7, 200.3, head, 9.1, BOLD, "ink", tracking=-0.135, limit=w - 14)
        if standard:
            self.right(
                x + w - 7,
                200.3,
                "z = (x − mean) / SD",
                8.65,
                BODY,
                "secondary",
                tracking=-0.075,
                limit=x + w - 12 - p,
            )
        count = len(eq["terms"]) + 1
        pitch = min(16.55, 116 / count)
        y = 273.1 - (count - 1) * pitch / 2
        # Keep the sign with the coefficient and align decimal points.
        signx = x + 27
        op_x = x + 70 if standard else x + 84
        self.text(
            x + 7,
            y,
            "y = " + number(eq["intercept"][key]),
            10.25,
            BOLD,
            "ink",
            tracking=-0.07,
            limit=w - 14,
        )
        for i, term in enumerate(eq["terms"]):
            base = y + (i + 1) * pitch
            sign, magnitude = signed_term(term[key])
            self.text(
                signx,
                base,
                sign + " " + magnitude,
                10,
                BODY,
                "ink",
                tracking=-0.065,
                limit=op_x - signx - 2.7,
            )
            self.text(op_x, base, "×", 9.8, BODY, "secondary")
            name = term["descriptor"]
            if standard:
                name = "z(" + name + ")"
            self.text(
                op_x + 13, base, name, 9.8, BODY, "text", tracking=-0.07, limit=x + w - op_x - 15
            )

    def importance(self):
        self.section_title(
            L, 362, "SHAP values", "How each descriptor contributes to individual predictions", COL
        )
        self.picture("shap", L, 385, COL, 98)
        self.line(L, 494, L + COL)
        self.text(
            L,
            515,
            "Permutation feature importance (PFI)",
            12.9,
            BOLD,
            "ink",
            tracking=-0.38,
            limit=COL,
        )
        self.picture("pfi", L, 523, COL, 178)

    def matrix(self):
        self.section_title(
            R,
            362,
            "Descriptor correlations",
            "Correlation coefficient (r) for each pair of descriptors",
            COL,
        )
        self.picture("correlations", R, 385, COL, 261)
        pair = self.a.get("strongest_pair")
        if pair:
            self.table_head(
                653,
                [
                    (R + 7, "Strongest correlation", "left"),
                    (RIGHT - 55, "r", "right"),
                    (RIGHT - 7, "R²", "right"),
                ],
                R,
                COL,
            )
            self.text(
                R + 7,
                691,
                " and ".join(pair["descriptors"]),
                8.95,
                BODY,
                "ink",
                tracking=-0.105,
                limit=COL - 101,
            )
            self.right(RIGHT - 55, 691, number(f'{pair["r"]:.2f}'), 9.45, BOLD, "ink")
            self.right(RIGHT - 7, 691, f'{pair["r_squared"]:.2f}', 9.45, BOLD, "ink")
            self.line(R, 700, RIGHT, sw=0.6)

    def marker_label(self, x, y, which):
        self.dot(x, y, 2.95, MARKERS[which], "#3D4352", 0.55)
        title = self.d["train_label"] if which == "cv" else "Test set"
        self.text(x + 8.7, y + 3.1, title, 9.15, BODY, "text", tracking=-0.085, limit=70)

    def errors(self):
        self.main_panel(
            509,
            "Prediction errors",
            "Both axes express each error in standard deviations (SD) of the CV prediction errors.",
            143,
        )
        self.marker_label(RIGHT - 142, 152, "cv")
        self.marker_label(RIGHT - 56, 152, "test")
        self.picture("outliers", L + PAD, 187, FULL - 2 * PAD, 311)

    def outlier_table(self):
        a = self.a["outliers"]
        self.section_title(
            L,
            536,
            "Flagged points",
            "The shaded regions mark values outside ±2 SD. The table shows up to "
            + str(a["limit"])
            + " outliers.",
        )
        self.right(
            RIGHT, 535.65, a["filter"], 9.05, BODY, "secondary", tracking=-0.06, limit=FULL - 145
        )
        cols = [L + 10, L + 184, L + 276, L + 402, RIGHT - 11]
        self.table_head(
            562,
            [
                (pos, s, "left" if i == 0 else "right")
                for i, (pos, s) in enumerate(
                    zip(cols, ["Set", "Outliers", "Share of set", "Point ID", "Error (SD)"])
                )
            ],
        )
        total = 0
        for i, key in enumerate(["cv", "test"]):
            n = self.d[key + "_points"]
            rec = a[key]
            count = rec["count"]
            total += count
            self.shares.append((count, n))
            cy = 583 + 19.5 + i * 39
            self.marker_label(cols[0] + 3, cy, key)
            self.right(cols[1], cy + 3.3, f"{count} of {n}", 9.55, BOLD, "ink", limit=65)
            self.right(cols[2], cy + 3.3, percent(count, n), 9.5, BODY, "text")
            for j, (prop, slot) in enumerate([("id", 105), ("error_sd", 106)]):
                items = [
                    str(row[prop]) if not j else number(f"{row[prop]:.1f}") for row in rec["points"]
                ]
                self.right(
                    cols[j + 3], cy + 3.3, ", ".join(items) or "None", 9.6, BOLD, "ink", limit=slot
                )
            self.line(L, cy + 19.5, RIGHT, sw=0.6)
        self.text(cols[0], 683.5, "All points", 9.55, BOLD, "ink", tracking=-0.095)
        self.right(cols[1], 683.5, f"{total} of {self.total}", 9.55, BOLD, "ink")
        self.right(cols[2], 683.5, percent(total, self.total), 9.55, BOLD, "ink")
        self.line(L, 699, RIGHT, sw=0.6)

    @contextmanager
    def hot(self, x, y, url):
        yield
        self.c.linkURL(
            url,
            (x - 3, H - y - 5, RIGHT - 9, H - y + 12),
            relative=0,
            thickness=0,
            Contents=PDFString("CheckML warning explanations and suggested actions"),
        )

    def guidance(self):
        url = self.d["warnings_url"]
        self.urls.append(url)
        y = FOOT - 54 if self.note else FOOT - 31
        self.box(L, y, FULL, FOOT - y, "info", 7)
        x = RIGHT - 45 - width("Read the Docs", 9.1, BOLD, -0.1)
        if self.note:
            note = self.note
            tone = rd.STATUSES[note["severity"]]
            self.symbol(L + 17, y + 15.9, tone, 1.18)
            self.text(
                L + 30, y + 19.5, note["title"], 10.4, BOLD, "ink", tracking=-0.16, limit=x - L - 41
            )
            self.text(
                L + 30, y + 37.8, note["text"], 9.05, BODY, "text", tracking=-0.085, limit=FULL - 40
            )
        else:
            self.symbol(L + 17, y + 15.5, "info", 1.1)
            self.text(L + 30, y + 19, "CheckML methods and interpretation", 9.2, BODY, "text")
        with self.hot(x, y + 19, url):
            rd.DetailsLayout.docs_art(self, x, y + 19)

    def folio(self):
        rd.DetailsLayout.folio(self)

    def layers(self):
        content = {
            "C": [
                ("Response histogram", self.histogram),
                ("Equal-width intervals", self.intervals),
            ],
            "D": [
                ("Linear model", self.equation_frame),
                ("Standardized descriptors", lambda: self.equation(True)),
                ("Original units", lambda: self.equation(False)),
                ("SHAP and PFI", self.importance),
                ("Descriptor correlations", self.matrix),
            ],
            "E": [
                ("Standardized prediction errors", self.errors),
                ("Outlier details", self.outlier_table),
            ],
        }
        return [
            ("Report header", self.header),
            *content[self.sec],
            ("Interpretation and documentation", self.guidance),
            ("Page footer", self.folio),
        ]

    def draw(self):
        self.prepare()
        for _, fn in self.layers():
            fn()
