"""Reproducibility, reference and model-use layouts for the CheckML v5 report.

All commands are report text. This renderer never executes the displayed
installation, model evaluation or prediction commands.
"""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path

from reportlab.pdfbase.pdfdoc import PDFString

from checkml import _frontpage_primitives as r
from checkml import _frontpage_details as rd
from checkml import _report_findings_layout as rc
from checkml._frontpage_primitives import W, H, L, R, RIGHT, COL, PAD, BODY, BOLD, width

MONO = "CheckML-DM-Mono"
FULL = RIGHT - L
INNER = FULL - 2 * PAD
LEFT = L + PAD
END = RIGHT - PAD
TITLES = {8: "Reproduce the run", 9: "Model reference", 10: "Using the model"}
LEADS = {8: "Sections F & G", 9: "Sections H & I", 10: "Miscellaneous"}
OUTLINE = {
    8: "Sections F and G | Model screening and reproducibility",
    9: "Sections H and I | Transparency and abbreviations",
    10: "Using the model | Improvements and new predictions",
}
DOCS = {
    "command": "Running CheckML from the command line",
    "settings": "Model settings and transparency",
    "predict": "ROBERT PREDICT inputs and outputs",
}


class ReferenceLayout:
    def prepare(self):
        self.ref = self.d["ref"]
        self.setup = self.d["setup"]
        self.index = self.d["page"]
        self.links = []
        self.command_labels = []
        self.widgets = []
        self.terms = []

    def frame(self, x, y, w, end, title, sub, *, docs=None):
        self.box(x, y, w, end - y, "paper", 8)
        self.box(x, y, w, 48, "wash", 8)
        self.box(x, y + 36, w, 12, "wash")
        self.box(x, y, w, end - y, None, 8, "line", 0.75)
        room = w - 2 * PAD - (107 if docs else 0)
        self.text(x + PAD, y + 21.5, title, 13.4, BOLD, "ink", tracking=-0.39, limit=room)
        self.text(x + PAD, y + 36.5, sub, 8.9, BODY, "secondary", tracking=-0.055, limit=room)
        if docs:
            self.doc_label(docs, x + w - PAD, y + 26.8)

    def title(self, x, y, label, span=FULL):
        self.text(x, y, label, 13.4, BOLD, "ink", tracking=-0.38, limit=span)

    def description(self, x, y, label, span=FULL):
        self.text(x, y, label, 9.3, BODY, "text", tracking=-0.07, limit=span)

    def soft_head(self, x, y, w, labels):
        self.box(x, y, w, 21, "subhead", 3.2)
        for k, pos, align in labels:
            self.text(pos, y + 13.6, k, 8.6, BOLD, "secondary", align, tracking=-0.08)

    @contextmanager
    def hot(self, kind, dest, rect, caption):
        self.links.append((kind, dest))
        yield
        a, b, u, v = rect
        if kind == "url":
            self.c.linkURL(
                dest, (a, H - v, u, H - b), relative=0, thickness=0, Contents=PDFString(caption)
            )
        else:
            self.c.linkRect(caption, dest, (a, H - v, u, H - b), relative=0, thickness=0)

    def doc_label(self, key, right, baseline):
        start = right - 31 - width("Read the Docs", 9.1, BOLD, -0.1)
        with self.hot(
            "url",
            self.ref["links"][key],
            (start - 3, baseline - 12, right + 3, baseline + 5),
            DOCS[key],
        ):
            rd.DetailsLayout.docs_art(self, start, baseline)

    def jump(self, x, y, caption, target, right=False):
        live = self.d["combined"]
        size = 9.15
        length = width(caption, size, BOLD, -0.11) + (14 if live else 0)
        xx = x - length if right else x
        if not live:
            self.text(xx, y, caption, size, BOLD, "secondary", tracking=-0.11)
            return
        with self.hot("goto", target, (xx - 2, y - 11, xx + length + 2, y + 5), caption):
            pos = self.text(xx, y, caption, size, BOLD, "accent", tracking=-0.11)
            self.line(pos + 5, y - 3.1, pos + 13, y - 3.1, "accent", 0.95)
            self.path(
                [(pos + 10, y - 6.2), (pos + 13, y - 3.1), (pos + 10, y - 0.05)], "accent", 0.95
            )

    def step(self, x, y, n, title):
        self.text(x, y, str(n) + ".", 10.05, BOLD, "secondary", tracking=-0.13)
        self.text(x + 16, y, title, 10.55, BOLD, "ink", tracking=-0.15, limit=INNER - 16)

    def command(self, x, y, w, k):
        line = self.d["commands"][k]
        self.command_labels.append(line)
        self.box(x, y, w, 31, "subhead", 4.4)
        # Keep the prompt separate from the selectable command.
        self.path([(x + 10.5, y + 12.1), (x + 14, y + 15.6), (x + 10.5, y + 19.1)], "accent", 1.17)
        self.line(x + 16, y + 19.3, x + 21, y + 19.3, "accent", 1.12)
        self.text(x + 30, y + 18.9, line, 9.55, MONO, "ink", limit=w - 39)

    def folio(self):
        rd.DetailsLayout.folio(self)

    def screening(self):
        self.box(L, 128, FULL, 51, "wash", 8, "line", 0.75)
        self.title(LEFT, 149.5, "F. Model screening")
        self.text(
            LEFT,
            165,
            "Model screening is disabled in the CHECKML module. This run evaluated only the supplied "
            + self.d["model"]
            + " model.",
            9.1,
            BODY,
            "secondary",
            tracking=-0.06,
            limit=INNER,
        )

    def reproduce(self):
        self.frame(
            L,
            194,
            FULL,
            544,
            "G. Reproducibility",
            "Use the input file, software version and commands recorded for this evaluation.",
            docs="command",
        )
        x = LEFT + 16
        area = END - x
        self.step(LEFT, 264, 1, "Download the input data")
        self.description(
            x, 280, "Get the original CSV file from the article’s Supporting Information.", area
        )
        self.box(x, 291, area, 45, "subhead", 4.3)
        column = area / 3
        for i, (tag, value) in enumerate(
            [
                ("Input file", self.d["file"]),
                ("Target column", self.setup["target_field"]),
                ("ID column", self.setup["id_field"]),
            ]
        ):
            p = x + column * i
            if i:
                self.line(p, 300, p, 327)
            self.text(p + 11, 307, tag, 8.45, BODY, "secondary")
            self.text(p + 11, 323, value, 9.6, MONO, "ink", limit=column - 22)
        self.line(LEFT, 350, END)
        self.step(LEFT, 370, 2, "Match the CheckML version")
        self.description(
            x,
            386,
            "Check that version "
            + self.d["version"]
            + " is available before using the recorded installation command.",
            area,
        )
        self.command(x, 397, area, 0)
        self.line(LEFT, 442, END)
        self.step(LEFT, 462, 3, "Run the evaluation")
        self.description(
            x,
            478,
            "Open a terminal in the folder containing "
            + self.d["file"]
            + " and run the command below.",
            area,
        )
        self.command(x, 489, area, 1)

    def environment(self):
        run = self.ref["run"]
        self.title(L, 573, "Original run")
        columns = [
            (L, "Software", "Version", [("CheckML", self.d["version"]), ("Python", run["python"])]),
            (
                R,
                "Environment",
                "Recorded value",
                [
                    ("Operating system", run["operating_system"]),
                    ("Execution time", str(run["seconds"]) + " seconds"),
                ],
            ),
        ]
        for x, key, val, rows in columns:
            self.soft_head(x, 588, COL, [(key, x + 9, "left"), (val, x + COL - 9, "right")])
            for i, (label, v) in enumerate(rows):
                y = 609 + 42 * i
                pos = self.text(x + 9, y + 24.3, label, 9.5, BODY, "text", tracking=-0.09)
                self.right(
                    x + COL - 9,
                    y + 24.3,
                    v,
                    9.6,
                    BOLD,
                    "ink",
                    tracking=-0.09,
                    limit=x + COL - pos - 17,
                )
                self.line(x, y + 42, x + COL, sw=0.6)

    def processor_field(self, x, y, w, h):
        self.c.acroForm.textfield(
            name="processor_count",
            tooltip="Number of processors used in the original run",
            value="",
            x=x,
            y=H - y - h,
            width=w,
            height=h,
            maxlen=6,
            fontName="Helvetica",
            fontSize=10.4,
            textColor=self.color("ink"),
            fillColor=self.color("paper"),
            borderColor=self.color("axis"),
            borderWidth=0.7,
            annotationFlags="print",
            fieldFlags="",
        )

    def processors(self):
        y = 715
        self.box(L, y, FULL, 59, "info", 7)
        self.symbol(L + 17, y + 18, "info", 1.2)
        value = self.ref["run"]["processor_count"]
        if value is None:
            self.text(L + 30, y + 21.6, "Processor count", 10.3, BOLD, "ink", tracking=-0.16)
            self.description(
                L + 30,
                y + 39,
                "Enter the number of processors used for the original run before sharing this report.",
                FULL - 139,
            )
            self.widgets.append("processor_count")
            self.processor_field(RIGHT - 95, y + 17.5, 79, 24)
        else:
            self.text(L + 30, y + 21.6, "Processor count", 10.3, BOLD, "ink", tracking=-0.16)
            self.description(
                L + 30, y + 39, "Number of processors used for the original run.", FULL - 139
            )
            self.right(RIGHT - 16, y + 33, str(value), 10.7, BOLD, "ink")

    def transparency(self):
        self.frame(
            L,
            128,
            FULL,
            355,
            "H. Transparency",
            "Settings recorded for this evaluated model and its descriptor selection.",
            docs="settings",
        )
        left = [
            ("Estimator", self.setup["estimator"]),
            ("Model", self.d["model"]),
            ("Task", self.setup["problem"]),
            ("Target column", self.setup["target_field"]),
            ("ID column", self.setup["id_field"]),
            ("CV protocol", self.d["cv"]["label"]),
        ]
        right = list(self.ref["options"].items())
        half = COL - 2 * PAD
        self.line(W / 2, 188, W / 2, 342)
        for j, (x, label, rows) in enumerate(
            [(LEFT, "scikit-learn model", left), (R + PAD, "ROBERT options", right)]
        ):
            self.box(x, 187, half, 21, "subhead", 3.2)
            self.text(x + 7, 200.8, label, 9.15, BOLD, "ink", tracking=-0.135, limit=half - 14)
            for i, (tag, value) in enumerate(rows):
                cy = 208 + (i + 0.5) * 22.5
                a = self.text(
                    x + 7,
                    cy + 3.1,
                    tag,
                    9.25,
                    MONO if j else BODY,
                    "text",
                    tracking=0 if j else -0.07,
                )
                self.right(
                    x + half - 7,
                    cy + 3.25,
                    value,
                    9.38,
                    BOLD,
                    "ink",
                    tracking=-0.09,
                    limit=x + half - a - 15,
                )
                if i < len(rows) - 1:
                    self.line(x, cy + 11.25, x + half, sw=0.56)

    def glossary(self):
        items = sorted(self.ref["abbreviations"].items(), key=lambda row: row[0].lower())
        self.title(L, 381, "I. Abbreviations")
        # Give the two formulas their own space below the alphabetical lists.
        n = (len(items) + 1) // 2
        for offset, xx in [(0, L), (n, R)]:
            group = items[offset : offset + n]
            if not group:
                continue
            self.soft_head(xx, 394, COL, [("Term", xx + 8, "left"), ("Meaning", xx + 74, "left")])
            for i, (term, meaning) in enumerate(group):
                self.terms.append(term)
                y = 415 + 21.75 * i
                self.text(xx + 8, y + 14.25, term, 9.35, BOLD, "ink", tracking=-0.105, limit=62)
                self.text(
                    xx + 74, y + 14.25, meaning, 9.23, BODY, "text", tracking=-0.074, limit=COL - 77
                )
                self.line(xx, y + 21.75, xx + COL, sw=0.56)

    def formulas(self):
        self.box(L, 693, FULL, 81, "info", 7)
        self.line(W / 2, 706, W / 2, 761)
        x = LEFT
        self.text(x, 715, "Q² = 1 − PRESS / SS", 10.35, BOLD, "ink", tracking=-0.13)
        p = self.text(R + PAD, 715, "R² = 1 − SS", 10.35, BOLD, "ink", tracking=-0.13)
        p = self.text(p + 0.3, 717.2, "res", 7.3, BOLD, "ink", tracking=-0.09)
        p = self.text(p + 0.3, 715, " / SS", 10.35, BOLD, "ink", tracking=-0.13)
        self.text(p + 0.3, 717.2, "tot", 7.3, BOLD, "ink", tracking=-0.09)
        for xx, msg in [
            (
                x,
                "Calculate R² for the out-of-fold predictions in each CV repeat, then average the results.",
            ),
            (
                R + PAD,
                "The coefficient of determination for predictions can differ from the squared Pearson correlation.",
            ),
        ]:
            lines = rd.wrap_words(msg, COL - 2 * PAD, 9.25, BODY, -0.085)
            if len(lines) > 3:
                raise ValueError("Check the definition length.")
            for j, text in enumerate(lines):
                self.text(
                    xx,
                    733 + j * 12.7,
                    text,
                    9.25,
                    BODY,
                    "text",
                    tracking=-0.085,
                    limit=COL - 2 * PAD,
                )

    def advice(self):
        for i, card in enumerate(self.ref["advice"]):
            x = [L, R][i]
            self.frame(x, 128, COL, 267, card["title"], card["subtitle"])
            area = COL - 2 * PAD
            lines = rd.wrap_words(card["description"], area, 9.3, BODY, -0.07)
            if len(lines) > 4:
                raise ValueError("Use a shorter model improvement note.")
            for j, line in enumerate(lines):
                self.description(x + PAD, 195.5 + j * 13.4, line, area)
            ref = card["section"]
            self.jump(
                x + PAD, 253, "Section " + ref + "   ·   Page " + str(5 + i), "section-" + ref
            )

    def prediction(self):
        self.frame(
            L,
            282,
            FULL,
            559,
            "Predict new values with ROBERT",
            "Start with the ROBERT project folder containing the fitted model.",
            docs="predict",
        )
        x = LEFT + 16
        area = END - x
        self.step(LEFT, 351, 1, "Prepare a new CSV file")
        terms = self.d["terms"]
        count = self.d.get("descriptor_count", len(terms))
        if count > 6:
            message = ("Use one row per observation, with " + self.setup["id_field"]
                       + f" as the ID. This model uses {count} descriptors. "
                       'Use the complete list in "Additional model descriptors" above.')
            for i, line in enumerate(rd.wrap_words(message, area, 9.3, BODY, -0.07)):
                self.description(x, 367 + i * 13.4, line, area)
        else:
            self.description(
                x, 367, "Use one row per observation, with " + self.setup["id_field"]
                + " as the ID and the following descriptor columns.", area,
            )
            self.box(x, 378, area, 50, "subhead", 4.3)
            for i, term in enumerate(terms):
                col = i % 3
                slot = area / 3
                start = x + slot * col
                if i in (1, 2):
                    self.line(start, 387, start, 419)
                self.text(start + 10, 398 + 16 * (i // 3), term, 9.15, MONO, "ink", limit=slot - 18)
        self.step(LEFT, 450, 2, "Save the file in the project folder")
        self.description(
            x, 466, "Place the CSV alongside the ROBERT module folders, including GENERATE.", area
        )
        self.step(LEFT, 489, 3, "Run the PREDICT module")
        self.description(
            x,
            505,
            "Replace FILENAME.csv with your filename and run this command from the project folder.",
            area,
        )
        self.command(x, 514, area, 2)

    def outputs(self):
        pred = self.ref["prediction"]
        self.title(L, 584, "Prediction files")
        self.description(
            L,
            601,
            "The new PDF ends with the predictions. In "
            + pred["folder"]
            + ", look for the file matching your model’s filter.",
        )
        self.soft_head(
            L,
            613,
            FULL,
            [("Descriptor selection", L + 9, "left"), ("CSV filename pattern", R - 28, "left")],
        )
        for i, (method, filename) in enumerate(pred["outputs"]):
            y = 634 + i * 32.5
            self.text(L + 9, y + 19.5, method, 9.45, BODY, "text", tracking=-0.08, limit=COL - 42)
            self.text(R - 28, y + 19.5, filename, 9.4, MONO, "ink", limit=COL + 18)
            self.line(L, y + 32.5, RIGHT, sw=0.6)

    def closing(self):
        self.box(L, 715, FULL, 59, "info", 7)
        self.symbol(L + 17, 733, "info", 1.2)
        self.text(L + 30, 736.6, "Before using new predictions", 10.3, BOLD, "ink", tracking=-0.16)
        self.description(
            L + 30,
            754,
            "Check whether the model’s limitations matter for the new observations.",
            FULL - 150,
        )
        self.jump(RIGHT - 16, 747.75, "Warnings   ·   Page 2", "details", True)

    def layers(self):
        blocks = {
            8: [
                ("F. Model screening", self.screening),
                ("G. Reproducibility", self.reproduce),
                ("Software and execution time", self.environment),
                ("Processor count", self.processors),
            ],
            9: [
                ("H. Transparency", self.transparency),
                ("I. Abbreviations", self.glossary),
                ("Q² and R² definitions", self.formulas),
            ],
            10: [
                ("Suggestions for the model", self.advice),
                ("New predictions", self.prediction),
                ("Output files", self.outputs),
                ("Model limitations", self.closing),
            ],
        }
        return [
            ("CheckML report header", self.header),
            *blocks[self.index],
            ("Page footer", self.folio),
        ]

    def draw(self):
        self.prepare()
        for _, fn in self.layers():
            fn()
