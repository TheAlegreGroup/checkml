"""Vector primitives adapted from the user-supplied CheckML v5 design.

This renderer displays supplied results. It does not evaluate a model, assign
points or infer reliability. See README.md for plotting and integration.
"""

from __future__ import annotations

from urllib.parse import urlparse
from math import isfinite
from pathlib import Path

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase.pdfmetrics import registerFont, stringWidth
from reportlab.pdfbase.ttfonts import TTFont

ROOT = Path(__file__).resolve().parent
ASSETS = ROOT / "report"
W, H = A4
MARGIN, GAP, PAD = 31, 15, 13
RIGHT = W - MARGIN
COL = (W - 2 * MARGIN - GAP) / 2
L, R = MARGIN, MARGIN + COL + GAP
BAR_W = COL - 2 * PAD
BAR_H = 4.5
MARK_RADIUS = 2.55
MARK_STROKE = 0.55
FRAME_STROKE = 0.6
PANEL_TOP = 128
PANEL_HEIGHT = 276
LOWER_TITLE = 432
TABLE_BOTTOM = LOWER_TITLE + 267.5
# Keep the custom-evaluation body scale independent of section spacing.
BODY_BOTTOM = 699.5
BODY = "CheckML-Inter"
BOLD = "CheckML-Inter-Bold"
ITALIC = "CheckML-Inter-Italic"

# Restrict status colours to the diagnostic symbols and short labels.
COLORS = dict(
    paper="#FFFFFF",
    ink="#111C34",
    text="#22304A",
    secondary="#506078",
    muted="#5E6C83",
    line="#D8DFEA",
    grid="#E6EAF0",
    axis="#838D9D",
    accent="#5144CD",
    fill="#5750DD",
    wash="#F4F5FE",
    track="#E3E8F2",
    subhead="#F3F6FA",
    info="#F2F5FC",
    cv="#4C72B0",
    test="#C54F51",
    marker_edge="#202020",
    whisker="#9AA6B8",
    Warning="#AC343A",
    Unclear="#5A6880",
    Pass="#0B6C5B",
    unavailable="#5E6C83",
)
ROW_GUIDANCE = {"Warning": "Unreliable", "Unclear": "Semi-reliable", "Pass": "Reliable"}
ACTIONS = {
    "Warning": "Unreliable sub-score.",
    "Unclear": "Semi-reliable sub-score.",
    "Pass": "",
}
GROUP_ACTIONS = {
    "Warning": "Unreliable interpolation sub-scores.",
    "Unclear": "Semi-reliable interpolation sub-scores.",
    "Pass": "",
}


def init_fonts():
    for name, file in [
        (BODY, "Inter_400Regular.ttf"),
        (BOLD, "Inter_700Bold.ttf"),
        (ITALIC, "Inter_400Regular_Italic.ttf"),
        ("CheckML-DM-Mono", "DMMono_400Regular.ttf"),
    ]:
        registerFont(TTFont(name, str(ASSETS / file)))


def width(s, size, face=BODY, tracking=0):
    return stringWidth(str(s), face, size) + max(0, len(str(s)) - 1) * tracking


def number(s):
    return str(s).replace("-", "−")


class Page:
    """All layout coordinates use points from the top left of the page."""

    def __init__(self, c, data, base, colors):
        self.c, self.d, self.base, self.colors = c, data, base, colors
        self.bars = []
        self.local_warnings = []
        self.summary_rows = []
        self.doc_links = []

    def color(self, key):
        return HexColor(self.colors.get(key, key))

    def text(
        self, x, y, s, size=9.5, face=BODY, color="text", align="left", tracking=0, limit=None
    ):
        s = str(s)
        w = width(s, size, face, tracking)
        if limit is not None and w > limit + 0.02:
            raise ValueError(f"{s!r} is {w:.1f} pt wide, the slot fits {limit:.1f} pt.")
        x -= {"left": 0, "center": 0.5, "right": 1}[align] * w
        if x < 0 or x + w > W or y < 0 or y > H:
            raise ValueError(f"Outside page: {s}")
        t = self.c.beginText(x, H - y)
        t.setFont(face, size)
        t.setFillColor(self.color(color))
        t.setCharSpace(tracking)
        t.textOut(s)
        self.c.drawText(t)
        return x + w

    def link(self, key, left, baseline, right):
        # Optional links for Section B and the interpretation guide.
        link = self.d.get("links", {}).get(key)
        if not link:
            return
        dest = urlparse(link)
        if dest.scheme != "https" or not dest.netloc:
            raise ValueError(f"Provide an absolute HTTPS link for {key}.")
        pad = 3 if key == "diagnostic" else 0
        self.c.linkURL(
            link,
            (left, H - baseline - 2 - pad, right, H - baseline + 9 + pad),
            relative=0,
            thickness=0,
        )

    def right(self, x, y, s, *args, **kwargs):
        return self.text(x, y, s, *args, align="right", **kwargs)

    def label(self, x, y, s, color="muted"):
        return self.text(x, y, s.upper(), 7.7, BOLD, color, tracking=0.82)

    def line(self, x, y, x2, y2=None, color="line", sw=0.65, dash=None):
        c = self.c
        c.saveState()
        c.setStrokeColor(self.color(color))
        c.setLineWidth(sw)
        if dash:
            c.setDash(dash)
        c.line(x, H - y, x2, H - (y if y2 is None else y2))
        c.restoreState()

    def box(self, x, y, w, h, fill=None, r=0, border=None, sw=0.7):
        c = self.c
        if fill:
            c.setFillColor(self.color(fill))
        if border:
            c.setStrokeColor(self.color(border))
            c.setLineWidth(sw)
        c.roundRect(x, H - y - h, w, h, r, fill=int(bool(fill)), stroke=int(bool(border)))

    def dot(self, x, y, r, fill=None, stroke=None, sw=0.8):
        if fill:
            self.c.setFillColor(self.color(fill))
        if stroke:
            self.c.setLineWidth(sw)
            self.c.setStrokeColor(self.color(stroke))
        self.c.circle(x, H - y, r, fill=int(bool(fill)), stroke=int(bool(stroke)))

    def path(self, pts, col, sw=1, fill=False, close=False):
        c = self.c
        c.saveState()
        c.setLineWidth(sw)
        c.setLineJoin(1)
        c.setLineCap(1)
        c.setStrokeColor(self.color(col))
        if fill:
            c.setFillColor(self.color(col if fill is True else fill))
        p = c.beginPath()
        p.moveTo(pts[0][0], H - pts[0][1])
        for a, b in pts[1:]:
            p.lineTo(a, H - b)
        if close:
            p.close()
        c.drawPath(p, fill=int(bool(fill)), stroke=1)
        c.restoreState()

    def symbol(self, x, y, status, s=1):
        col = status if status != "info" else "accent"

        def draw(pts, th=1.1, close=False):
            self.path([(x + a * s, y + b * s) for a, b in pts], col, th * s, close=close)

        if status == "Warning":
            self.dot(x, y, 4.0 * s, None, col, 1.05 * s)
            draw([(-1.4, -1.4), (1.4, 1.4)])
            draw([(-1.4, 1.4), (1.4, -1.4)])
        elif status == "Unclear":
            draw([(-4.4, 3.55), (0, -4.05), (4.4, 3.55)], 1, True)
            draw([(0, -0.95), (0, 0.7)], 0.95)
            self.dot(x, y + 2 * s, 0.55 * s, col)
        elif status == "Pass":
            self.dot(x, y, 4.0 * s, None, col, 1.05 * s)
            draw([(-1.95, 0.05), (-0.58, 1.44), (2, -1.3)], 1.1)
        else:
            self.dot(x, y, 4.75 * s, None, col, 1.05 * s)
            draw([(0, -0.2), (0, 2.1)], 1.15)
            self.dot(x, y - 2.0 * s, 0.69 * s, col)

    def bar(self, x, y, value, maximum):
        # The same geometry is used on both sides, independent of labels
        # and icons. A penalty is not a share of a maximum and gets no bar.
        if value is None or not isfinite(value):
            self.box(x, y, BAR_W, BAR_H, 'track', BAR_H / 2)
            self.line(x, y + BAR_H / 2, x + BAR_W, color='muted', sw=.4, dash=[2, 3])
            return
        f = value / maximum
        if not (0 <= f <= 1):
            raise ValueError("Scores must fall within the displayed range.")
        w, h = BAR_W, BAR_H
        self.bars.append((x, y, w, h, value, maximum))
        self.box(x, y, w, h, "track", h / 2)
        if f > 0:
            self.box(x, y, w * f, h, "fill", min(w * f / 2, h / 2))

    def logo(self, x, y, w, h):
        self.c.drawImage(str(ASSETS / "CheckML.png"), x, H - y - h, w, h, mask="auto")

    def header(self):
        d = self.d
        self.logo(MARGIN - 2.3, 55.3 - 138 * 96 / 330, 138, 138 * 96 / 330)
        self.right(RIGHT, 32, d["file"], 10.5, BOLD, "ink", tracking=-0.15, limit=335)
        self.right(
            RIGHT,
            47.5,
            f"CheckML v{d['version']}   ·   {d['run_date']}   ·   {d['run_time']}",
            8.7,
            BODY,
            "secondary",
            limit=335,
        )
        self.line(MARGIN, 65, RIGHT, sw=0.8)
        self.label(
            L,
            84.5,
            d.get("overline") or "Section " + d["section"] + "   /   CheckML score",
            "accent",
        )
        title = d.get("heading") or d["target"] + " model"
        if width(title, 21.6, BOLD, -0.86) > 175:
            title = (
                d["target"] if width(d["target"], 21.6, BOLD, -0.86) <= 175 else "Model reliability"
            )
        self.text(L - 1, 108.6, title, 21.6, BOLD, "ink", tracking=-0.86, limit=175)
        n = d["cv_points"] + d["test_points"]
        cv_pct = round(100 * d["cv_points"] / n)
        fields = [
            ("Model", d["model"], 222),
            ("Points", n, 285),
            ("Descriptors", d["descriptors"], 342),
            (d.get("training_label", "CV set"), d["cv_points"], 432),
            ("Test set", d["test_points"], 514),
        ]
        for idx, (key, val, x) in enumerate(fields):
            if idx:
                self.line(x - 13, 83, x - 13, 108.5)
            self.text(x, 87.5, key, 8.5, BODY, "secondary")
            # Scale a longer model abbreviation or a high point count within its column.
            available = fields[idx + 1][2] - x - 18 if idx < 4 else RIGHT - x
            portion = cv_pct if idx == 3 else 100 - cv_pct
            suffix = f"({portion}%)" if idx > 2 else ""
            factor = min(
                1.0,
                available
                / (width(str(val), 11.3, BOLD, -0.18) + (4 + width(suffix, 9.4) if suffix else 0)),
            )
            if factor < 0.77:
                raise ValueError(f"Use compact labels for {key} in the report header.")
            end = self.text(x, 105.5, val, 11.3 * factor, BOLD, "ink", tracking=-0.18 * factor)
            if idx > 2:
                self.text(end + 4 * factor, 105.5, suffix, 9.4 * factor, BODY, "secondary")

    def flag(self, row, end, baseline):
        # A single interpolation flag covers all six rows. A boundary flag
        # refers only to the named test. No icon changes the line layout.
        if self.d["split"][row]["status"] == "Warning":
            self.local_warnings.append(row)
            self.symbol(end + 10, baseline - 3.1, "Warning", 0.96)
            right = self.text(
                end + 18, baseline - 0.16, "Split warning", 8.15, BOLD, "Warning", tracking=-0.08
            )
            self.link_warning(row, end + 4, baseline, right)

    def link_warning(self, row, left, baseline, right):
        # At high zoom, let a reader jump straight to the matching action.
        desc = (GROUP_ACTIONS if row == 0 else ACTIONS)["Warning"]
        self.c.linkRect(
            desc,
            f"split-check-{row}",
            (left, H - baseline - 3, right + 2, H - baseline + 10),
            relative=0,
            thickness=0,
        )

    def anchor_row(self, row, top):
        self.c.bookmarkPage(f"split-check-{row}", fit="XYZ", left=R - 5, top=H - top + 4, zoom=0)

    def fraction(self, x, y, item):
        # Totals and sub-scores use the same type size and weight.
        suffix = f"/ {item['maximum']}"
        a = x - width(suffix, 9.15, BODY, -0.12) - 3
        value = item.get('score')
        label = f'{value:.1f}' if value is not None and isfinite(value) else 'N/A'
        self.right(a, y, label, 9.5, BOLD, "ink", tracking=-0.12)
        self.right(x, y, suffix, 9.15, BODY, "secondary", tracking=-0.12)

    def score_panel(self, x, key):
        is_left = key == "interpolation"
        d = self.d
        section = d[key]
        y = PANEL_TOP
        h = PANEL_HEIGHT
        a, b = x + PAD, x + COL - PAD
        self.box(x, y, COL, h, "paper", 8)
        self.box(x, y, COL, 48, "wash", 8)
        self.box(x, y + 36, COL, 12, "wash")
        self.box(x, y, COL, h, None, 8, "line", 0.75)
        self.text(a, y + 21.5, section["title"], 13.4, BOLD, "ink", tracking=-0.39, limit=BAR_W)
        self.text(
            a, y + 36.5, section["subtitle"], 8.9, BODY, "secondary", limit=BAR_W, tracking=-0.055
        )
        end = self.label(a, y + 65, "Sub-scores")
        if is_left:
            self.flag(0, end, y + 65)
        side = "left" if is_left else "right"
        reference = f"Section {d['details_section']}, {side}"
        self.right(
            b,
            y + 65,
            reference,
            8.2,
            BODY,
            "accent" if d.get("links", {}).get(key) else "secondary",
        )
        self.link(key, b - width(reference, 8.2), y + 65, b)

        def item_label(i, base, label, limit=174):
            self.text(a, base, str(i) + ".", 8.9, BODY, "muted")
            return self.text(a + 12, base, label, 9.5, BODY, "ink", tracking=-0.09, limit=limit)

        if is_left:
            item_label(1, y + 84, section["penalty_label"], 155)
            val = section["penalty"]
            penalty = 'N/A' if val is None else number(f"{val:.1f}") + " penalty" if val else "No penalty"
            self.right(b, y + 84, penalty, 9.2, BOLD, "ink", tracking=-0.12, limit=61)
        for i, item in enumerate(section["items"]):
            base = y + (103 + i * 29 if is_left else 84 + i * 58)
            end = item_label(
                i + (2 if is_left else 1), base, item["label"], 174 if is_left else 105
            )
            self.fraction(b, base, item)
            if not is_left:
                self.flag(i + 1, end, base)
                hint = item["hint"].format(
                    tail_points=d["tail_points"],
                    target=d["target"].lower(),
                    share=d["tail_fraction"],
                )
                self.text(
                    a + 12,
                    base + 14.5,
                    hint,
                    8.8,
                    BODY,
                    "secondary",
                    tracking=-0.04,
                    limit=BAR_W - 12,
                )
            bar_y = base + (7 if is_left else 26)
            self.bar(a, bar_y, item["score"], item["maximum"])

        self.line(a, y + 243, b, color="line", sw=0.7)
        self.label(a, y + 261, "Total")
        self.fraction(b, y + 261, section)
        self.summary_rows.append((key, y + 261))

    def mark(self, x, y, kind):
        # The table key uses the circular markers in the original ROBERT legend.
        self.dot(x, y, MARK_RADIUS, kind, "marker_edge", MARK_STROKE)

    def embed_plot(self, path, x, y, w, h):
        self.c.drawImage(str(path), x, H - y - h, w, h, mask="auto")

    def place_image(self, left, top, max_width, max_height):
        """Fit the entire ROBERT export, including axes, ticks and legend."""
        path = self.base / self.d["plot"]["image"]
        if path.suffix.lower() != ".png":
            raise ValueError("Supply the ROBERT plot as a PNG file.")
        pixel_w, pixel_h = ImageReader(str(path)).getSize()
        scale = min(max_width / pixel_w, max_height / pixel_h)
        w, h = pixel_w * scale, pixel_h * scale
        x, y = left + (max_width - w) / 2, top + (max_height - h) / 2
        self.placed_plot = (x, y, w, h)
        self.embed_plot(path, x, y, w, h)

    def coordinates(self):
        plot = self.d["plot"]
        if plot["type"] != "data":
            raise ValueError("plot.type must be preview, image or data")
        low, high = plot["limits"]
        if not low < high or any(not low <= x <= high for x in plot["ticks"]):
            raise ValueError("Provide two increasing parity plot limits.")
        norm = lambda a: (a - low) / (high - low)
        xt = [(f"{i:g}", norm(i)) for i in plot["ticks"]]
        yt = [(name, 1 - v) for name, v in xt]
        points = {}
        for k in ("cv", "test"):
            points[k] = []
            if len(plot[k]) != self.d[k + "_points"]:
                raise ValueError("Point count does not match the report.")
            for row in plot[k]:
                if len(row) not in (2, 4):
                    raise ValueError("Use [observed, predicted] or add lower and upper bounds.")
                actual, predicted = row[:2]
                lo, hi = row[2:] if len(row) > 2 else (predicted, predicted)
                if not low <= actual <= high or not low <= lo <= predicted <= hi <= high:
                    raise ValueError("Check limits, predictions and intervals.")
                points[k].append((norm(actual), 1 - norm(predicted), 1 - norm(hi), 1 - norm(lo)))
        return xt, yt, points

    def plot(self, x, y, w, h):
        xt, yt, points = self.coordinates()
        for name, f in xt:
            if min(f, 1 - f) * w >= 4:
                self.line(x + f * w, y, x + f * w, y + h, "grid", 0.45)
            self.text(x + f * w, y + h + 11.1, number(name), 7.8, BODY, "secondary", "center")
        for name, f in yt:
            if min(f, 1 - f) * h >= 4:
                self.line(x, y + f * h, x + w, color="grid", sw=0.45)
            self.right(x - 5.8, y + f * h + 2.55, number(name), 7.8, BODY, "secondary")
        self.line(x, y + h, x + w, y, "axis", 0.95, [3.1, 2.4])
        self.box(x, y, w, h, border="axis", sw=FRAME_STROKE)
        for group in ("cv", "test"):
            for a, b, t, u in points[group]:
                if t == u:
                    continue
                xp = x + w * a
                self.line(xp, y + t * h, xp, y + u * h, "whisker", 0.68)
                for end in (t, u):
                    if 0 < end < 1:
                        self.line(xp - 1.45, y + end * h, xp + 1.45, color="whisker", sw=0.68)
        for group in ("cv", "test"):
            for a, b, t, u in points[group]:
                self.mark(x + w * a, y + h * b, group)
        target = self.d["target"].lower()
        self.text(
            x + w / 2, y + h + 24, "Observed " + target, 8.35, BODY, "text", "center", limit=w
        )
        if width("Predicted " + target, 8.35) > h:
            raise ValueError("Use a shorter target name in the axis labels.")
        self.vertical_label(x - 25.3, y + h / 2, "Predicted " + target)

    def vertical_label(self, x, y, caption):
        self.c.saveState()
        self.c.translate(x, H - y)
        self.c.rotate(90)
        self.c.setFillColor(self.color("text"))
        self.c.setFont(BODY, 8.35)
        self.c.drawCentredString(0, 0, caption)
        self.c.restoreState()

    def metrics(self):
        self.text(L, LOWER_TITLE, "Model metrics", 13.4, BOLD, "ink", tracking=-0.38)
        if self.d["plot"]["type"] in ("preview", "image"):
            self.place_image(L, (LOWER_TITLE + 7), COL, 193)
        else:
            self.plot(L + 33, (LOWER_TITLE + 16), COL - 38, 156)
        self.box(L, (LOWER_TITLE + 206), COL, 18.5, "subhead", 3.2)
        columns = [(L + 7, "Set"), (L + 147, "Fit"), (L + 198, "MAE"), (L + COL - 7, "RMSE")]
        for i, (xx, label) in enumerate(columns):
            self.text(xx, (LOWER_TITLE + 218.2), label, 8.4, BOLD, "secondary", "right" if i else "left")
        for i, k in enumerate(["cv", "test"]):
            data = self.d[k]
            y = (LOWER_TITLE + 239) + i * 21
            self.mark(L + 10, y - 3.1, k)
            self.text(L + 19, y, data["label"], 8.75, BODY, "ink", tracking=-0.08, limit=75)
            for col, entry in zip(
                columns[1:],
                [
                    data["fit_name"] + " = " + number(data["fit"]),
                    number(data["mae"]),
                    number(data["rmse"]),
                ],
            ):
                self.right(
                    col[0],
                    y,
                    entry,
                    8.95,
                    BODY,
                    "ink",
                    tracking=-0.08,
                    limit=55 if col[1] == "Fit" else 42,
                )
            self.line(L, y + 7.5 if i == 0 else TABLE_BOTTOM, L + COL)

    def book(self, x, y):
        # A small open-book pictogram with a central crease.
        for direction in [-1, 1]:
            self.path(
                [
                    (x, y - 3.5),
                    (x + 2.7 * direction, y - 4.6),
                    (x + 6 * direction, y - 4.6),
                    (x + 6 * direction, y + 3.4),
                    (x + 2.7 * direction, y + 3.4),
                    (x, y + 4.5),
                ],
                "accent",
                0.94,
                close=True,
            )

    def document_link(self, bottom=TABLE_BOTTOM):
        url = self.d.get("links", {}).get("diagnostic")
        if not url:
            return
        y = bottom - 8
        x = R + 7
        self.book(x + 6, y - 3.2)
        end = self.text(
            x + 19, y, "Read the Docs", 9.1, BOLD, "accent", tracking=-0.1, limit=COL - 47
        )
        self.path([(end + 6, y - 0.5), (end + 12, y - 6.5)], "accent", 0.95)
        self.path([(end + 6.6, y - 6.5), (end + 12, y - 6.5), (end + 12, y - 1.1)], "accent", 0.95)
        self.link("diagnostic", x - 1, y, end + 15)
        self.doc_links.append(url)

    def diagnostics(self):
        self.text(R, LOWER_TITLE, "CV-test split diagnostic", 13.4, BOLD, "ink", tracking=-0.38)
        n = self.d["cv_points"] + self.d["test_points"]
        self.text(
            R,
            (LOWER_TITLE + 18),
            f"Change in CV RMSE after holding out {self.d['test_points']} test points,",
            9.15,
            BODY,
            "text",
            tracking=-0.075,
            limit=COL,
        )
        self.text(
            R,
            (LOWER_TITLE + 31),
            f"compared with CV on all {n} points.",
            9.15,
            BODY,
            "text",
            tracking=-0.075,
            limit=COL,
        )
        self.box(R, (LOWER_TITLE + 43), COL, 19, "subhead", 3.2)
        self.text(R + 7, (LOWER_TITLE + 55.7), "Assessment", 8.4, BOLD, "secondary")
        self.right(R + COL - 103, (LOWER_TITLE + 55.7), "Δ RMSE", 8.4, BOLD, "secondary")
        self.text(RIGHT - 85, (LOWER_TITLE + 55.7), "Reliability", 8.4, BOLD, "secondary")
        link_space = 31.5 if self.d.get('links', {}).get('diagnostic') else 0
        table_top = LOWER_TITLE + 62
        # Keep short diagnostic tables compact, including classification.
        pitch = min(44, (TABLE_BOTTOM - link_space - table_top) / len(self.d['split']))
        bottom = table_top + pitch * len(self.d['split'])
        self.diagnostic_bottom = bottom
        for i, row in enumerate(self.d["split"]):
            self.anchor_row(i, (LOWER_TITLE + 62) + i * pitch)
            mid = (LOWER_TITLE + 62) + (i + 0.5) * pitch
            y = mid + 3.4
            label = row["label"] + (" (1-6)" if i == 0 else "")
            self.text(R + 7, y, label, 9.3, BODY, "ink", tracking=-0.08, limit=104)
            self.right(
                R + COL - 103,
                y,
                number(f"{row['difference_pct']:.1f}%"),
                9.5,
                BOLD,
                "ink",
                tracking=-0.12,
                limit=48,
            )
            status = row["status"]
            self.symbol(RIGHT - 80.5, y - 8.5, status, 0.98)
            self.text(RIGHT - 70.5, y - 5.3, status, 9.0, BOLD, status, tracking=-0.12)
            self.text(
                RIGHT - 70.5, y + 7, ROW_GUIDANCE[status], 8.3, BODY, "secondary", tracking=-0.105
            )
            self.line(R, mid + pitch / 2, RIGHT)
        self.document_link(bottom + link_space)

    def footer(self):
        self.box(L, 718, RIGHT - L, 56, "info", 7)
        self.symbol(L + 17, 734, "info", 1.25)
        self.text(L + 31, 737.5, "Scores are indicative", 10.2, BOLD, "ink", tracking=-0.18)
        self.text(
            L + 31,
            752,
            "Scores guide interpretation of the evaluation; they are not intended as quantitative measures of model quality.",
            9,
            BODY,
            "text",
            limit=RIGHT - L - 40,
            tracking=-0.08,
        )
        self.text(
            L + 31,
            765,
            "A low score does not make a model unusable: assess whether the limitation matters for its intended use.",
            9,
            BODY,
            "text",
            limit=RIGHT - L - 40,
            tracking=-0.08,
        )
        self.line(L, 788, RIGHT)
        p = self.text(L, 802, "Cite ROBERT", 8.05, BOLD, "secondary")
        p = self.text(p + 7, 802, "D. Dalmau and J. V. Alegre-Requena, ", 8.05, BODY, "secondary")
        p = self.text(p, 802, "WIREs Comput. Mol. Sci.", 8.05, ITALIC, "secondary")
        p = self.text(p, 802, " 2024, 14, e1733.", 8.05, BODY, "secondary")
        doi = self.d["robert_doi"]
        x = p + 6
        end = self.text(x, 802, doi, 8.05, BODY, "accent")
        self.link_doi(doi, x, end)
        self.text(L, 815, "CheckML", 8.05, BOLD, "secondary")
        self.text(L + 56, 815, self.d["checkml_reference"], 8.05, BODY, "secondary", limit=398)
        self.right(
            RIGHT, 815, f"Page {self.d['page']} of {self.d['page_count']}", 8.35, BOLD, "secondary"
        )
        if self.d["plot"]["type"] == "preview":
            self.right(
                RIGHT, 802, self.d.get("preview_label", "Design preview"), 7.9, BODY, "muted"
            )

    def link_doi(self, doi, x, end):
        self.c.linkURL(
            "https://doi.org/" + doi, (x, H - 804, end, H - 794), relative=0, thickness=0
        )

    def draw(self):
        self.header()
        self.score_panel(L, "interpolation")
        self.score_panel(R, "boundary")
        self.metrics()
        self.diagnostics()
        self.footer()

