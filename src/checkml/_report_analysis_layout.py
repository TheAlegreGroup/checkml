"""Section B layout adapted from the supplied CheckML v5 design.

Each plot is a complete image, supplied by the report. The renderer does not
derive statistics from pixels or recalculate any CheckML scores.
"""

from __future__ import annotations

from pathlib import Path
from contextlib import contextmanager
from math import isfinite
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase.pdfdoc import PDFString
from checkml import _frontpage_primitives as r
from checkml import _frontpage_details as rd
from checkml._frontpage_primitives import W, H, L, R, RIGHT, COL, PAD, BODY, BOLD, width, number

TOP = 128
CARD_END = 731
INNER = COL - 2 * PAD
LEFT = L + PAD
BOUND = R + PAD
TRACK = 39
THICK = 4.5
HALF = 453.5
DOC_SECTIONS = {
    "guide": "how-is-the-score-calculated",
    "I1": "1-model-vs-flawed-models",
    "I2": "2-3-cv-and-test-predictions",
    "I3": "2-3-cv-and-test-predictions",
    "I4": "4-5-train-validation-and-cv-test-comparisons",
    "I5": "4-5-train-validation-and-cv-test-comparisons",
    "I6": "6-prediction-stability",
    "a": "1a-and-2a-sorted-cv-rmse",
    "b": "1b-and-2b-spearman-rank",
    "c": "1c-and-2c-degradation-ratio",
    "B3": "3-applicability-domain-leverage",
}
PLOT_NAMES = {
    "baselines": "Model and flawed baseline RMSE",
    "high": "Top 20% held out",
    "low": "Bottom 20% held out",
    "test": "Test predictions with standard deviations",
    "train": "CV predictions with standard deviations",
    "domain": "High-leverage points",
    "williams": "Standardized residuals versus leverage",
}
TITLES = ("Prediction quality", "Stability & leverage")


class AnalysisLayout:
    def prepare(self, index):
        self.index = index
        self.b = self.d["analysis"]
        self.pictures = []
        self.scores = []
        self.targets = []
        self.urls = []

    def anchor(self, name, x, y):
        self.targets.append(name)
        self.c.bookmarkPage(name, fit="XYZ", left=x - 6, top=H - y + 12, zoom=0)

    @contextmanager
    def hot(self, key, x1, y1, x2, y2, caption):
        url = self.b["documentation"] + "#" + DOC_SECTIONS[key]
        self.urls.append(url)
        yield
        self.c.linkURL(
            url, (x1, H - y2, x2, H - y1), relative=0, thickness=0, Contents=PDFString(caption)
        )

    def picture(self, name, x, top, max_height, max_width=INNER):
        path = self.base / self.b["plots"][name]
        if path.suffix.lower() != ".png":
            raise ValueError("The PDF and SVG plots must be supplied as PNG files.")
        iw, ih = ImageReader(str(path)).getSize()
        scale = min(max_height / ih, max_width / iw)
        w, h = iw * scale, ih * scale
        px, py = x + (INNER - w) / 2, top + (max_height - h) / 2
        self.pictures.append((name, px, py, w, h))
        self.embed_plot(path, px, py, w, h)

    def panel(self, x, title, subtitle):
        rd.DetailsLayout.card(self, x, title, subtitle)

    def head(self):
        self.header()
        self.card_h = CARD_END - TOP
        self.panel(
            L,
            "Interpolation",
            (
                "Predictions within the training range"
                if not self.index
                else "Variation in test and CV predictions"
            ),
        )
        self.panel(
            R,
            "Boundary robustness",
            ("Tests of extrapolation" if not self.index else "Extrapolation in descriptor space"),
        )

    def mini_score(self, x, y, item):
        pts, maximum = item["score"], item["maximum"]
        if not (isfinite(pts) and 0 <= pts <= maximum and maximum > 0):
            raise ValueError("Sub-score out of bounds.")
        left, top = x + INNER - 38 - TRACK, y - 3.15 - THICK / 2
        self.scores.append((left, top, TRACK, THICK, pts, maximum))
        self.box(left, top, TRACK, THICK, "track", THICK / 2)
        extent = TRACK * pts / maximum
        if extent:
            self.box(left, top, extent, THICK, "fill", min(THICK, extent) / 2)
        self.fraction(x + INNER, y, item)

    def test_title(self, x, y, code, label, key, item=None, *, small=False):
        sz = 9.2 if small else 9.55
        track = -0.15
        offset = 16.5 if small else 12
        if key.startswith("I") or key == "B3":
            self.anchor(key, x, y)
        length = offset + width(label, sz, BOLD, track)
        if length + 12 > (INNER - 38 - TRACK - 4 if item is not None else INNER - 60):
            raise ValueError("Test name too wide: " + label)
        with self.hot(
            key,
            x - 2,
            y - 10,
            x + length + 14,
            y + 3.5,
            label + " - scoring methods and thresholds",
        ):
            self.text(x, y, code + ".", sz - 0.35, BODY, "muted", tracking=-0.07)
            end = self.text(x + offset, y, label, sz, BOLD, "ink", tracking=track)
            self.symbol(end + 8.5, y - 3.17, "info", 0.81)
        if item is not None:
            self.mini_score(x, y, item)

    def baselines(self):
        p = self.d["interpolation"]
        x = LEFT
        self.test_title(x, 196, "1", p["penalty_label"], "I1")
        penalty = number(f'{p["penalty"]:.1f}') + " penalty" if p["penalty"] else "No penalty"
        self.right(x + INNER, 196, penalty, 9.2, BOLD, "ink", tracking=-0.12, limit=60)
        if self.b.get("baseline_warning"):
            self.symbol(x + 4.4, 212.85, "Warning", 0.96)
            tag = self.text(x + 14, 216, "Warning", 8.9, BOLD, "Warning", tracking=-0.11)
            self.text(
                tag + 5,
                216,
                self.b["baseline_warning"],
                8.95,
                BODY,
                "text",
                tracking=-0.09,
                limit=x + INNER - tag - 5,
            )
        self.picture("baselines", x, 229, 207)
        self.line(x, HALF, x + INNER, sw=0.75)

    def kv(self, x, y, key, val, size=8.95):
        label_end = self.text(x, y, key, size, BODY, "secondary", tracking=-0.08)
        self.right(
            x + INNER, y, val, size, BOLD, "ink", tracking=-0.09, limit=x + INNER - label_end - 5
        )

    def interpolation(self):
        p = self.d["interpolation"]
        b = self.b
        x = LEFT
        rows = [
            [
                ("Scaled RMSE", f'{b["cv_scaled_rmse_pct"]:.2f}%'),
                ("Q² (" + b["cv_protocol"] + ")", number(self.d["cv"]["fit"])),
            ],
            [
                ("Scaled RMSE", f'{b["test_scaled_rmse_pct"]:.2f}%'),
                ("R² (test set)", number(self.d["test"]["fit"])),
            ],
            [("Validation RMSE / training RMSE", f'{b["validation_to_train_rmse"]:.2f}×')],
            [("Scaled RMSE ratio (test / CV)", f'{b["test_to_cv_scaled_rmse"]:.2f}×')],
        ]
        for i, body in enumerate(rows):
            top = [HALF, 531.5, 609.5, 666.5][i]
            item = p["items"][i]
            self.test_title(x, top + 19, str(i + 2), item["label"], "I" + str(i + 2), item)
            for k, (label, value) in enumerate(body):
                self.kv(x, top + 37 + k * 16, label, value)
            if i < 3:
                self.line(x, [531.5, 609.5, 666.5][i], x + INNER, sw=0.62)

    def fold(self, i):
        fold = self.b["folds"][i]
        x = BOUND
        y = [176, HALF][i]
        if i:
            self.line(x, y, x + INNER, sw=0.75)
        num = str(i + 1)
        ident = "B" + num
        self.anchor(ident, x, y + 20)
        name = self.d["boundary"]["items"][i]
        end = self.text(x, y + 20, num + ". " + name["label"], 10.1, BOLD, "ink", tracking=-0.2)
        self.text(
            end + 7,
            y + 20,
            ("Top " if not i else "Bottom ") + self.d["tail_fraction"],
            8.8,
            BODY,
            "secondary",
            tracking=-0.1,
        )
        self.fraction(x + INNER, y + 20, name)
        self.picture(fold["which"], x, y + 26, 155)
        captions = [
            f'Scaled RMSE {fold["scaled_rmse_pct"]:.2f}%   ·   Beyond training range {fold["beyond_training_pct"]:g}%',
            "ρ = "
            + number(f'{fold["spearman"]:g}')
            + f'   ·   Prediction SD ratio {fold["prediction_sd_ratio"]:.2f}   ·   Range ratio {fold["range_ratio"]:.2f}',
            f'{fold["degradation"]:.2f}× the RMSE of the remaining 80% of points',
        ]
        for j, (suffix, label, value, maximum) in enumerate(
            zip(
                "abc",
                ("Predictions", "Spearman rank", "Degradation ratio"),
                fold["score_parts"],
                (2, 1, 1),
            )
        ):
            start = y + 193 + 30.3 * j
            self.test_title(
                x,
                start,
                num + suffix,
                label,
                suffix,
                {"score": value, "maximum": maximum},
                small=True,
            )
            self.text(
                x + 1,
                start + 12.6,
                captions[j],
                8.55,
                BODY,
                "secondary",
                tracking=-0.08,
                limit=INNER - 1,
            )

    def right_one(self):
        self.fold(0)
        self.fold(1)

    def measures(self, x, values):
        for i, (label, val) in enumerate(values):
            self.kv(x, 217.5 + i * 19.5, label, val)
            if i != 2:
                self.line(x, 223.7 + i * 19.5, x + INNER, sw=0.55)

    def plot_title(self, x, top, title, stat=""):
        self.box(x, top, INNER, 20, "subhead", 3.2)
        end = self.text(
            x + 7, top + 13.3, title, 9.15, BOLD, "ink", tracking=-0.135, limit=INNER - 14
        )
        if stat:
            self.right(
                x + INNER - 7,
                top + 13.3,
                stat,
                8.35,
                BODY,
                "secondary",
                tracking=-0.075,
                limit=x + INNER - 14 - end,
            )

    def stability(self):
        s = self.b["stability"]
        x = LEFT
        item = self.d["interpolation"]["items"][4]
        self.test_title(x, 197, "6", item["label"], "I6", item)
        self.measures(
            x,
            [
                ("RMSE coefficient of variation", f'{s["rmse_cv_pct"]:.2f}%'),
                ("Symmetric RMSE ratio (50% halves)", f'{s["symmetric_rmse_ratio"]:.2f}'),
                (
                    "Spearman ρ (lower / upper half)",
                    number(f'{s["spearman_low_half"]:.2f} / {s["spearman_high_half"]:.2f}'),
                ),
            ],
        )
        for i, (pic, title, prefix) in enumerate(
            [("test", "Test set", "test"), ("train", "Training (CV)", "cv")]
        ):
            y = 271 + i * 226
            self.plot_title(
                x,
                y,
                title,
                f'4 × SD = {s[prefix+"_4sd"]:g}  ({s[prefix+"_y_range_pct"]:g}% of y range)',
            )
            self.picture(pic, x, y + 26, 190.5)

    def leverage(self):
        x = BOUND
        self.test_title(x, 197, "3", "Applicability domain", "B3", self.d["boundary"]["items"][2])
        self.measures(
            x,
            [
                ("Training set", "Remaining 80%"),
                ("Held-out set", "Top 20% by leverage"),
                ("Scaled RMSE (held-out set)", f'{self.b["leverage_scaled_rmse_pct"]:.2f}%'),
            ],
        )
        for i, (pic, title) in enumerate(
            [
                ("domain", "Predicted vs. observed " + self.d["target"].lower()),
                ("williams", "Standardized residuals vs. leverage"),
            ]
        ):
            y = 271 + i * 226
            self.plot_title(x, y, title)
            self.picture(pic, x, y + 26, 190.5)

    def guide(self):
        y = 758.5
        self.box(L, 743.5, RIGHT - L, 30.5, "info", 7)
        self.symbol(L + 16.5, y, "info", 1.14)
        self.text(
            L + 29.5,
            y + 3.2,
            "Select a test name or its info icon to see the method and scoring thresholds.",
            9.1,
            BODY,
            "text",
            tracking=-0.09,
        )
        x = RIGHT - 45 - width("Read the Docs", 9.1, BOLD, -0.1)
        with self.hot(
            "guide", x - 3, y - 10, RIGHT - 9, y + 10, "How CheckML calculates the score"
        ):
            rd.DetailsLayout.docs_art(self, x, y + 3.15)

    def folio(self):
        rd.DetailsLayout.folio(self)

    def layers(self):
        content = (
            [
                ("Flawed models", self.baselines),
                ("Interpolation 2 to 5", self.interpolation),
                ("Higher and lower y values", self.right_one),
            ]
            if not self.index
            else [("Prediction stability", self.stability), ("Applicability domain", self.leverage)]
        )
        return [
            ("Report header and panels", self.head),
            *content,
            ("Scoring guide", self.guide),
            ("Page footer", self.folio),
        ]

    def draw(self, index):
        self.prepare(index)
        for label, fn in self.layers():
            fn()
