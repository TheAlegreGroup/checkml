"""Generate page 2 of the CheckML v5 design or a two-page proof."""

from __future__ import annotations

from collections import Counter
from pathlib import Path
import argparse
import json
from urllib.parse import urlparse
from xml.etree import ElementTree as ET

from reportlab.pdfgen import canvas

from checkml import _frontpage_primitives as r
from checkml._frontpage_primitives import W, H, L, R, RIGHT, COL, PAD, BODY, BOLD, width, ROOT, ASSETS

CHECKLIST_TITLE = 'Suggested checklist for publishing this model'
CHECKLIST_SUGGESTIONS = (
    'Completing the DOCX report ensures that the study includes sections commonly required in chemical ML studies.',
    'Uploading these files with the publication’s Supporting Information enhances transparency and reproducibility.',
)

FULL = RIGHT - L
CARD_TOP = 128
CHECK_TOP = 668
TABLE_END = CHECK_TOP - 18
SEVERITY_X = RIGHT - 137
SECTION_CENTRE = RIGHT - 27
TEXT_WIDTH = SEVERITY_X - (L + 9) - 13
STATUSES = {"Severe": "Warning", "Moderate": "Unclear"}
TABLE_HEAD = 22
GROUP_GAP = 11
ROW_FONT = 9.45
ROW_TRACK = -0.085
FORM_SIZE = 10


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def wrap_words(text, area, size=ROW_FONT, face=BODY, tracking=ROW_TRACK):
    lines = []
    line = ""
    for word in text.split():
        trial = f"{line} {word}".strip()
        if width(trial, size, face, tracking) > area:
            if line:
                lines.append(line)
            line = ''
            for character in word:
                if line and width(line + character, size, face, tracking) > area:
                    lines.append(line)
                    line = ''
                line += character
        else:
            line = trial
    if line:
        lines.append(line)
    return lines


def merge_details(first, details):
    data = {**first, **details, "page": first["page"] + 1}
    lead = details.get("overline") or "CheckML report   /   " + data["target"]
    data["overline"] = lead if width(lead.upper(), 7.7, BOLD, 0.82) < 175 else "CheckML report"
    if not isinstance(data["hyperparameters"], dict):
        raise ValueError("Supply the recorded hyperparameters as a dictionary.")
    if data["warnings_url"]:
        link = urlparse(data["warnings_url"])
        if link.scheme != "https" or not link.netloc:
            raise ValueError("Use an HTTPS link to the documentation.")
    for group in data["groups"]:
        for row in group["warnings"]:
            if row["severity"] not in STATUSES or not row["message"].strip():
                raise ValueError("Provide the original message and severity for each warning.")
    return data


def checklist_intro():
    """Measure the two suggestions once for native and reference PDF layouts."""
    entries, baseline = [], 34.
    for number, text in enumerate(CHECKLIST_SUGGESTIONS):
        if number:
            baseline += 3
        for index, line in enumerate(wrap_words(text, FULL-37, 9.25, BODY, -.08)):
            entries.append((baseline, line, index == 0))
            baseline += 11.8
    extra = max(0., entries[-1][0] + 10.5 - 57.5)
    return entries, extra


class DetailsLayout:
    def measure(self):
        self.layouts = []
        self.tally = Counter()
        self.controls = []
        self.rendered_rows = []
        self.params = self.d.get('_parameter_lines', [])
        if '_parameter_lines' not in self.d:
            for k, v in self.d["hyperparameters"].items():
                self.params.extend(wrap_words(f"{k} = {v}", COL - 2 * PAD, 9.1, BODY, -0.05))
        self.card_h = max(92, 62 + len(self.params) * 13.4)
        self.card_h = max(self.card_h, self.d.get('_setup_height', 92))
        self.title_y = CARD_TOP + self.card_h + 29.5
        self.top = self.title_y + 12.5
        num = 0
        extra = 0
        for g in self.d["groups"]:
            if not g["warnings"]:
                continue
            entries = []
            for row in g["warnings"]:
                lines = row.get('_lines') or wrap_words(row["message"], TEXT_WIDTH)
                entries.append((row, lines))
                self.tally[row["severity"]] += 1
                num += 1
                extra += len(lines) - 1
            self.layouts.append((g["label"], entries))
        nblocks = len(self.layouts)
        slots = (
            (self.d.get('_check_top', CHECK_TOP-checklist_intro()[1]) - 18)
            - self.top
            - TABLE_HEAD * nblocks
            - GROUP_GAP * max(0, nblocks - 1)
            - extra * 12
        )
        self.pitch = min(27, slots / max(1, num))
        if self.pitch < 18:
            raise ValueError(
                "Content exceeds one details page. Move additional entries to a continuation page."
            )

    def card(self, x, title, sub):
        y = CARD_TOP
        self.box(x, y, COL, self.card_h, "paper", 8)
        self.box(x, y, COL, 48, "wash", 8)
        self.box(x, y + 36, COL, 12, "wash")
        self.box(x, y, COL, self.card_h, None, 8, "line", 0.75)
        self.text(x + PAD, y + 21.5, title, 13.4, BOLD, "ink", tracking=-0.39, limit=COL - 2 * PAD)
        self.text(
            x + PAD, y + 36.5, sub, 8.9, BODY, "secondary", tracking=-0.055, limit=COL - 2 * PAD
        )

    def setup(self):
        d = self.d
        self.card(L, "Evaluation setup", d["problem"] + "   ·   " + d["file"])
        y = CARD_TOP + 48 + (self.card_h - 48) / 2
        for x, key, val in [
            (L + PAD, "Target", d["target_field"]),
            (L + COL / 2 + PAD, "Name / ID", d["id_field"]),
        ]:
            self.text(x, y - 4.3, key, 8.55, BODY, "secondary")
            self.text(x, y + 10.2, val, 9.65, BOLD, "ink", tracking=-0.12, limit=COL / 2 - 2 * PAD)
        self.line(L + COL / 2, y - 12, L + COL / 2, y + 11.5)

    def parameters(self):
        d = self.d
        self.card(R, "Model hyperparameters", f"{d['estimator']} ({d['model']})")
        y = CARD_TOP + 48 + (self.card_h - 48) / 2
        if not self.params:
            self.text(
                R + PAD,
                y + 3.45,
                "No hyperparameters were recorded.",
                9.45,
                BODY,
                "text",
                tracking=-0.085,
                limit=COL - 2 * PAD,
            )
        else:
            for i, ln in enumerate(self.params):
                self.text(
                    R + PAD,
                    y + 3.3 + 13.4 * (i - (len(self.params) - 1) / 2),
                    ln,
                    9.1,
                    BODY,
                    "ink",
                    tracking=-0.05,
                    limit=COL - 2 * PAD,
                )

    def docs_art(self, x, y):
        self.book(x + 6, y - 3.2)
        end = self.text(x + 19, y, "Read the Docs", 9.1, BOLD, "accent", tracking=-0.10)
        self.path([(end + 6, y - 0.5), (end + 12, y - 6.5)], "accent", 0.95)
        self.path([(end + 6.6, y - 6.5), (end + 12, y - 6.5), (end + 12, y - 1.1)], "accent", 0.95)

    def docs_link(self, x, y):
        self.docs_art(x, y)
        self.c.linkURL(
            self.d["warnings_url"],
            (x - 3, H - y - 5, RIGHT + 1, H - y + 12),
            relative=0,
            thickness=0,
        )

    def warning_intro(self):
        end = self.text(L, self.title_y, "Warnings", 13.4, BOLD, "ink", tracking=-0.38)
        summary = "   ·   ".join(
            f"{self.tally[key]} {key.lower()}" for key in STATUSES if self.tally[key]
        )
        if summary:
            self.text(
                end + 12, self.title_y - 0.5, summary, 9.05, BODY, "secondary", tracking=-0.05
            )
        else:
            self.text(L, self.top + 13, "No warnings were reported.", 9.45, BODY, "text")
        if self.d["warnings_url"]:
            self.docs_link(
                RIGHT - 32 - width("Read the Docs", 9.1, BOLD, -0.1), self.title_y - 0.45
            )

    def group_header(self, y, title):
        self.box(L, y, FULL, TABLE_HEAD, "subhead", 3.2)
        self.text(
            L + 9,
            y + TABLE_HEAD / 2 + 3.35,
            title,
            9.65,
            BOLD,
            "ink",
            tracking=-0.14,
            limit=TEXT_WIDTH,
        )
        self.text(SEVERITY_X, y + TABLE_HEAD / 2 + 3, "Severity", 8.4, BOLD, "secondary")
        self.text(
            SECTION_CENTRE, y + TABLE_HEAD / 2 + 3, "Section", 8.4, BOLD, "secondary", "center"
        )

    def warning_row(self, y, row, lines, section_title):
        h = self.pitch + (len(lines) - 1) * 12
        mid = y + h / 2
        severity = row["severity"]
        tone = STATUSES[severity]
        for j, ln in enumerate(lines):
            self.text(
                L + 9,
                mid + 3.35 + 12 * (j - (len(lines) - 1) / 2),
                ln,
                ROW_FONT,
                BODY,
                "ink",
                tracking=ROW_TRACK,
                limit=TEXT_WIDTH,
            )
        self.symbol(SEVERITY_X + 4.4, mid, tone, 0.98)
        self.text(SEVERITY_X + 14, mid + 3.2, severity, 9, BOLD, tone, tracking=-0.12)
        self.text(
            SECTION_CENTRE,
            mid + 3.25,
            row["section"],
            9.2,
            BODY,
            "secondary",
            "center",
            tracking=-0.07,
            limit=43,
        )
        self.line(L, y + h, RIGHT, sw=0.6)
        self.rendered_rows.append((section_title, row["section"], severity, y, h))
        return y + h

    def warnings(self):
        self.warning_intro()
        y = self.top
        for title, entries in self.layouts:
            self.group_header(y, title)
            y += TABLE_HEAD
            for row, lines in entries:
                y = self.warning_row(y, row, lines, title)
            y += GROUP_GAP

    def check_widget(self, x, y, name, description):
        self.c.acroForm.checkbox(
            name=name,
            tooltip=description,
            x=x,
            y=H - y - FORM_SIZE,
            size=FORM_SIZE,
            buttonStyle="check",
            checked=False,
            fillColor=self.color("paper"),
            textColor=self.color("accent"),
            borderColor=self.color("axis"),
            borderWidth=0.78,
            annotationFlags="print",
            fieldFlags="",
        )

    def checklist(self):
        intro, extra = checklist_intro()
        y = self.d.get('_check_top', CHECK_TOP-extra)
        a = L + 31
        self.box(L, y, FULL, 57.5+extra, "info", 7)
        self.symbol(L + 17, y + 16, "info", 1.25)
        self.text(a, y+19.5, CHECKLIST_TITLE, 10.2, BOLD, 'ink', tracking=-.18)
        for offset, line, bullet in intro:
            if bullet:
                self.text(L+17, y+offset, '•', 9.25, BODY, 'text', 'center')
            self.text(L+25, y+offset, line, 9.25, BODY, 'text', tracking=-.08, limit=FULL-37)
        for x, key, caption, file, avail in [
            (L+17, "report", "PDF report", self.d["report_name"], 135),
            (L + 188, "methods", "Methods document", self.d["methods_name"], 175),
            (L + 393, "data", "Input dataset", self.d["file"], 95),
        ]:
            self.check_widget(
                x,
                y + 71.1 + extra,
                "include_" + key,
                "Include " + file + " as a separate file with the Supporting Information",
            )
            self.controls.append((key, file))
            self.text(x + 16, y + 74.5 + extra, caption, 9.0, BOLD, "ink", tracking=-0.08, limit=avail)
            self.text(x + 16, y + 88.7 + extra, file, 8.65, BODY, "secondary", tracking=-0.08, limit=avail)

    def folio(self):
        self.line(L, 788, RIGHT)
        self.text(L, 806, "CheckML v" + self.d["version"], 8.35, BOLD, "secondary")
        self.right(
            RIGHT, 806, f"Page {self.d['page']} of {self.d['page_count']}", 8.35, BOLD, "secondary"
        )

    def layers(self):
        return [
            ("Report header", self.header),
            ("Evaluation setup", self.setup),
            ("Model hyperparameters", self.parameters),
            ("Warnings", self.warnings),
            ("Publication checklist", self.checklist),
            ("Page footer", self.folio),
        ]

    def draw(self):
        self.measure()
        for _, fn in self.layers():
            fn()


class Details(DetailsLayout, r.Page):
    pass

