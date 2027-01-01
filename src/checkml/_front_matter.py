"""CheckML v5 front matter. Present recorded results; never evaluate or score models.

The vector primitives follow the supplied design. The full-report renderer
uses these pages as its opening. Oversized details continue without dropping entries.
"""
from __future__ import annotations

import copy
from datetime import datetime
from io import BytesIO
import json
import math
from pathlib import Path
import re

from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import A4

from checkml import _frontpage_primitives as p
from checkml import _frontpage_details as d


def finite(value):
    try:
        return value is not None and math.isfinite(float(value))
    except (ValueError, TypeError):
        return False


def metric(value):
    return f'{float(value):.3g}' if finite(value) else 'N/A'


def _count(value):
    return int(value) if finite(value) else 0


class ScorePage(p.Page):
    def draw(self):
        original = self.d
        self.d = dict(original, overline='Section A', heading='CheckML scores')
        try:
            if not self.d.get('evaluation_notice'):
                super().draw()
            else:
                self.header()
                top = self.evaluation_banner()
                # Only this optional variant uses a compact, proportionate body.
                scale = (706 - top) / (p.BODY_BOTTOM - p.PANEL_TOP)
                self._compact_body = (scale, (1-scale)*p.W/2, top)
                self.c.saveState()
                try:
                    self.c.translate((1-scale)*p.W/2, p.H*(1-scale)+scale*p.PANEL_TOP-top)
                    self.c.scale(scale, scale)
                    self.score_panel(p.L, 'interpolation')
                    self.score_panel(p.R, 'boundary')
                    self.metrics()
                    self.diagnostics()
                finally:
                    self.c.restoreState()
                    self._compact_body = None
                self.footer()
        finally:
            self.d = original

    def evaluation_banner(self):
        notice = self.d['evaluation_notice']
        text = notice['text']
        emphasis = 'Suggestion:'
        # Reserve the label's extra bold width when wrapping.
        extra = (max(0., p.width(emphasis, 8.2, p.BOLD) - p.width(emphasis, 8.2, p.BODY))
                 if emphasis in text else 0.)
        lines = d.wrap_words(text, p.RIGHT-p.L-28-extra, 8.2, p.BODY, 0)
        top, height = 120, 25 + 10*len(lines)
        self.box(p.L, top, p.RIGHT-p.L, height, '#FFF8DC', 6, '#E7C65E', .65)
        x, y, amber = p.L+13, top+12, '#9A6700'
        self.path([(x-4.4,y+3.55),(x,y-4.05),(x+4.4,y+3.55)], amber, 1, close=True)
        self.path([(x,y-.95),(x,y+.7)], amber, .95)
        self.dot(x,y+2,.55,amber)
        self.text(p.L+25, top+15, notice['title'], 9.5, p.BOLD, amber)
        for index, line in enumerate(lines):
            prefix, label, suffix = line.partition(emphasis)
            baseline = top+29+10*index
            cursor = self.text(p.L+12, baseline, prefix, 8.2, p.BODY, 'text')
            if label:
                cursor = self.text(cursor, baseline, label, 8.2, p.BOLD, 'text')
                self.text(cursor, baseline, suffix, 8.2, p.BODY, 'text')
        self.c.linkURL('https://checkml.readthedocs.io/en/latest/CheckML/user_partitions.html',
                       (p.L, p.H-top-height, p.RIGHT, p.H-top), thickness=0)
        return top+height+9

    def text(self, x, y, s, size=9.5, face=p.BODY, color='text', align='left', tracking=0, limit=None):
        s = str(s).replace('\r', ' ').replace('\n', ' ')
        if limit and p.width(s, size, face, tracking) > limit:
            factor = limit / p.width(s, size, face, tracking)
            size *= factor
            tracking *= factor
        return super().text(x, y, s, size, face, color, align, tracking, limit)

    def header(self):
        self.logo(p.MARGIN - 2.3, 55.3 - 138 * 96 / 330, 138, 138 * 96 / 330)
        self.right(p.RIGHT, 32, self.d['file'], 10.5, p.BOLD, 'ink', tracking=-.15, limit=335)
        self.right(p.RIGHT, 47.5,
                   f"CheckML v{self.d['version']}   ·   {self.d['run_date']}   ·   {self.d['run_time']}",
                   8.7, p.BODY, 'secondary', limit=335)
        self.line(p.MARGIN, 65, p.RIGHT, sw=.8)
        self.label(p.L, 84.5, self.d.get('overline') or 'Section A   /   CheckML score', 'accent')
        title = self.d.get('heading') or self.d['target'] + ' model'
        if not self.d.get('heading') and p.width(title, 21.6, p.BOLD, -.86) > 175:
            title = self.d['target'] if p.width(self.d['target'], 21.6, p.BOLD, -.86) <= 175 else 'Model reliability'
        self.text(p.L - 1, 108.6, title, self.d.get('heading_pt', 21.6), p.BOLD, 'ink', tracking=-.86, limit=175)
        cv, test = self.d['cv_points'], self.d['test_points']
        total = cv + test
        fields = [('Model', self.d['model'], 222), ('Points', total, 285),
                  ('Descriptors', self.d['descriptors'], 342),
                  (self.d.get('training_label', 'CV set'), cv, 432), ('Test set', test, 514)]
        for i, (label, value, x) in enumerate(fields):
            if i:
                self.line(x - 13, 83, x - 13, 108.5)
            self.text(x, 87.5, label, 8.5, p.BODY, 'secondary', limit=76)
            available = fields[i + 1][2] - x - 18 if i < 4 else p.RIGHT - x
            share = round(100 * value / total) if i > 2 and total else 0
            suffix = f'({share}%)' if i > 2 else ''
            needed = p.width(str(value), 11.3, p.BOLD, -.18) + (4 + p.width(suffix, 9.4) if suffix else 0)
            factor = min(1., available / max(needed, 1))
            end = self.text(x, 105.5, value, 11.3 * factor, p.BOLD, 'ink', tracking=-.18 * factor)
            if suffix:
                self.text(end + 4 * factor, 105.5, suffix, 9.4 * factor, p.BODY, 'secondary')

    def symbol(self, x, y, status, s=1):
        if status in ('N/A', 'Unavailable'):
            self.dot(x, y, 4 * s, None, 'muted', 1 * s)
            self.line(x - 1.8 * s, y, x + 1.8 * s, color='muted', sw=1 * s)
        else:
            super().symbol(x, y, status, s)

    def flag(self, row, end, baseline):
        # A custom partition has no split assessment or linked split warnings.
        if not self.d.get('user_defined_set'):
            super().flag(row, end, baseline)

    def link(self, key, left, baseline, right):
        geometry = getattr(self, '_compact_body', None)
        if geometry:
            scale, offset, top = geometry
            left, right = offset+scale*left, offset+scale*right
            baseline = top + scale*(baseline-p.PANEL_TOP)
        if key in ('interpolation', 'boundary'):
            self.c.linkURL('checkml-section-b:' + key,
                           (left, p.H - baseline - 2, right, p.H - baseline + 9), thickness=0)
        else:
            super().link(key, left, baseline, right)

    def link_warning(self, row, left, baseline, right):
        if not getattr(self, '_compact_body', None):
            return super().link_warning(row, left, baseline, right)
        description = (p.GROUP_ACTIONS if row == 0 else p.ACTIONS)['Warning']
        self.c.linkRect(description, f'split-check-{row}',
                        (left, p.H-baseline-3, right+2, p.H-baseline+10), relative=1, thickness=0)

    def anchor_row(self, row, top):
        geometry = getattr(self, '_compact_body', None)
        if not geometry:
            return super().anchor_row(row, top)
        scale, offset, body_top = geometry
        self.c.bookmarkPage(f'split-check-{row}', fit='XYZ', left=offset+scale*(p.R-5),
                            top=p.H-body_top-scale*(top-p.PANEL_TOP)+4, zoom=0)

    def score_panel(self, x, key):
        if key == 'boundary' and self.d.get('classification'):
            self.box(x, p.PANEL_TOP, p.COL, p.PANEL_HEIGHT, 'paper', 8, 'line', .75)
            self.box(x, p.PANEL_TOP, p.COL, 48, 'wash', 8)
            self.text(x + p.PAD, p.PANEL_TOP + 21.5, 'Boundary robustness', 13.4, p.BOLD, 'ink', limit=p.BAR_W)
            self.text(x + p.PAD, p.PANEL_TOP + 36.5, 'Tests of extrapolation', 8.9, p.BODY, 'secondary')
            self.text(x + p.PAD, p.PANEL_TOP + 90, 'Not applicable (classification)', 10, p.BOLD, 'muted', limit=p.BAR_W)
            self.text(x + p.PAD, p.PANEL_TOP + 108, 'Continuous-response boundary tests are not evaluated.',
                      9, p.BODY, 'secondary', limit=p.BAR_W)
            return
        super().score_panel(x, key)
        if self.d.get('_availability_note'):
            # Keep the detailed reason in the setup card; this is a compact cue.
            self.text(x + p.PAD, p.PANEL_TOP + p.PANEL_HEIGHT - 3, 'N/A: see evaluation availability on page 2.',
                      7.3, p.BODY, 'muted', limit=p.BAR_W)

    def place_image(self, left, top, max_width, max_height):
        path = self.d.get('plot', {}).get('image')
        if path and (self.base / path).is_file():
            return super().place_image(left, top, max_width, max_height)
        self.box(left, top + 8, max_width, max_height - 16, 'subhead', 4, 'line')
        self.text(left + max_width / 2, top + max_height / 2, 'Plot unavailable',
                  10, p.BODY, 'muted', 'center', limit=max_width - 20)

    def metrics(self):
        if not self.d.get('classification'):
            return super().metrics()
        self.text(p.L, p.LOWER_TITLE, 'Model metrics', 13.4, p.BOLD, 'ink', tracking=-.38)
        self.place_image(p.L, (p.LOWER_TITLE + 7), p.COL, 193)
        self.box(p.L, (p.LOWER_TITLE + 206), p.COL, 18.5, 'subhead', 3.2)
        columns = [(p.L + 7, 'Set'), (p.L + 147, 'MCC'), (p.L + 198, 'Accuracy'), (p.L + p.COL - 7, 'F1')]
        for i, (x, label) in enumerate(columns):
            self.text(x, (p.LOWER_TITLE + 218.2), label, 8.4, p.BOLD, 'secondary', 'right' if i else 'left')
        for i, key in enumerate(('cv', 'test')):
            y = (p.LOWER_TITLE + 239) + i * 21
            row = self.d[key]
            self.mark(p.L + 10, y - 3.1, key)
            self.text(p.L + 19, y, row['label'], 8.75, p.BODY, 'ink', limit=75)
            for (x, _), value in zip(columns[1:], (row['fit'], row.get('accuracy', 'N/A'), row.get('f1', 'N/A'))):
                self.right(x, y, value, 8.95, p.BODY, 'ink', limit=45)
            self.line(p.L, y + 7.5 if i == 0 else p.TABLE_BOTTOM, p.L + p.COL)

    def diagnostics(self):
        self.text(p.R, p.LOWER_TITLE, 'CV-test split diagnostic', 13.4, p.BOLD, 'ink', tracking=-.38)
        if self.d.get('user_defined_set'):
            self.user_set_diagnostic_notice()
            return
        name = 'MCC' if self.d.get('classification') else 'RMSE'
        self.text(p.R, (p.LOWER_TITLE + 18), f"Change in CV {name} after holding out {self.d['test_points']} test points,",
                  9.15, p.BODY, 'text', tracking=-.075, limit=p.COL)
        self.text(p.R, (p.LOWER_TITLE + 31), f"compared with CV on all {self.d['cv_points'] + self.d['test_points']} points.",
                  9.15, p.BODY, 'text', tracking=-.075, limit=p.COL)
        self.box(p.R, (p.LOWER_TITLE + 43), p.COL, 19, 'subhead', 3.2)
        self.text(p.R + 7, (p.LOWER_TITLE + 55.7), 'Assessment', 8.4, p.BOLD, 'secondary')
        self.right(p.R + p.COL - 103, (p.LOWER_TITLE + 55.7), 'Δ ' + name, 8.4, p.BOLD, 'secondary')
        self.text(p.RIGHT - 85, (p.LOWER_TITLE + 55.7), 'Reliability', 8.4, p.BOLD, 'secondary')
        link_space = 31.5 if self.d.get('links', {}).get('diagnostic') else 0
        table_top = p.LOWER_TITLE + 62
        # Keep short diagnostic tables compact, including classification.
        pitch = min(44, (p.TABLE_BOTTOM - link_space - table_top) / len(self.d['split']))
        bottom = table_top + pitch * len(self.d['split'])
        self.diagnostic_bottom = bottom
        for i, row in enumerate(self.d['split']):
            self.anchor_row(i, (p.LOWER_TITLE + 62) + i * pitch)
            mid = (p.LOWER_TITLE + 62) + (i + .5) * pitch
            y = mid + 3.4
            label = row['label'] + (' (1-6)' if i == 0 else '')
            self.text(p.R + 7, y, label, 9.3, p.BODY, 'ink', tracking=-.08, limit=104)
            value = row.get('difference_pct')
            value = f'{value:.1f}%' if finite(value) else 'unbounded' if row['status'] == 'Warning' else 'N/A'
            self.right(p.R + p.COL - 103, y, value, 9.5, p.BOLD, 'ink', tracking=-.12, limit=48)
            status = row['status']
            self.symbol(p.RIGHT - 80.5, y - 8.5, status, .98)
            self.text(p.RIGHT - 70.5, y - 5.3, status, 9, p.BOLD,
                      status if status in p.COLORS else 'muted', tracking=-.12)
            self.text(p.RIGHT - 70.5, y + 7, p.ROW_GUIDANCE.get(status, 'Unavailable'),
                      8.3, p.BODY, 'secondary', tracking=-.105, limit=74)
            self.line(p.R, mid + pitch / 2, p.RIGHT)
        self.document_link(bottom + link_space)

    def user_set_diagnostic_notice(self):
        """Keep the diagnostic column aligned without interpreting a custom split."""
        top = p.LOWER_TITLE + 15
        self.box(p.R, top, p.COL, p.TABLE_BOTTOM - top, 'subhead', 6, 'line', .65)
        self.symbol(p.R + p.PAD + 4, top + 24, 'N/A', 1)
        self.text(p.R + p.PAD + 16, top + 27, 'NOT APPLICABLE', 8, p.BOLD, 'muted', tracking=.35)
        self.line(p.R + p.PAD, top + 43, p.RIGHT - p.PAD)
        self.text(p.R + p.PAD, top + 79, 'User-defined test set', 11, p.BOLD, 'ink')
        paragraphs = (
            'This diagnostic does not apply to user-defined test sets.',
            'The CV-test partition was specified by the user rather than selected automatically by CheckML.',
        )
        baseline = top + 103
        for paragraph in paragraphs:
            for line in d.wrap_words(paragraph, p.BAR_W, 9.15, p.BODY, 0):
                self.text(p.R + p.PAD, baseline, line, 9.15, p.BODY, 'secondary')
                baseline += 13.5
            baseline += 10
        self.diagnostic_bottom = p.TABLE_BOTTOM


def _checklist_layout(data):
    specs = [(p.L + 17, 'report', 'PDF report', data['report_name'], 135),
             (p.L + 188, 'methods', 'Methods document', data['methods_name'], 175),
             (p.L + 393, 'data', 'Input dataset', data['file'], 95)]
    lines = [d.wrap_words(filename, available, 8.65, p.BODY, -.08)
             for _, _, _, filename, available in specs]
    extra = []
    for filename in data.get('reproduction_files', []):
        extra.extend(d.wrap_words('Required model file: ' + filename, d.FULL - 44, 8.2, p.BODY, 0))
    height = max(106, 79 + max(map(len, lines)) * 11.3 + len(extra) * 11 + 10) + d.checklist_intro()[1]
    return specs, lines, extra, max(320, 774 - height)


class DetailsPage(d.DetailsLayout, ScorePage):
    def setup(self):
        self.card(p.L, 'Evaluation setup', self.d['problem'] + '   ·   ' + self.d['file'])
        fields = [d.wrap_words(self.d[key], p.COL / 2 - 2 * p.PAD, 9.65, p.BOLD, -.12)
                  for key in ('target_field', 'id_field')]
        y = d.CARD_TOP + 48 + (self.card_h - 48) / 2 - 4.3 if max(map(len, fields)) == 1 and not self.d.get('_availability_note') else d.CARD_TOP + 65
        for x, label, key in ((p.L + p.PAD, 'Target', 'target_field'),
                               (p.L + p.COL / 2 + p.PAD, 'Name / ID', 'id_field')):
            self.text(x, y, label, 8.55, p.BODY, 'secondary')
            lines = fields[0 if key == 'target_field' else 1]
            leading = min(11.5, max(4, (self.card_h - 78) / max(1, len(lines))))
            for i, line in enumerate(lines):
                self.text(x, y + 14 + i * leading, line, min(9.65, leading), p.BOLD, 'ink',
                          tracking=-.12, limit=p.COL / 2 - 2 * p.PAD)
        note = self.d.get('_availability_note')
        if note:
            lines = d.wrap_words('Availability: ' + note, p.BAR_W, 8.2, p.BODY, 0)
            top = y + 22 + max(map(len, fields)) * 11.5
            leading = min(10.2, max(4, (d.CARD_TOP + self.card_h - 8 - top) / max(1, len(lines))))
            for i, line in enumerate(lines):
                self.text(p.L + p.PAD, top + i * leading, line, min(8.2, leading), p.BODY, 'muted', limit=p.BAR_W)
        elif max(map(len, fields)) == 1:
            center = d.CARD_TOP + 48 + (self.card_h - 48) / 2
            self.line(p.L + p.COL / 2, center - 12, p.L + p.COL / 2, center + 11.5)

    def warning_intro(self):
        end = self.text(p.L, self.title_y, 'Warnings', 13.4, p.BOLD, 'ink', tracking=-.38)
        tally = self.d.get('_warning_totals', self.tally)
        summary = '   ·   '.join(f'{tally[key]} {key.lower()}' for key in ('Severe', 'Moderate') if tally.get(key))
        if summary:
            self.text(end + 12, self.title_y - .5, summary, 9.05, p.BODY, 'secondary', tracking=-.05, limit=270)
        if not self.layouts:
            message = 'See the warning tables on the other details pages.' if summary else 'No warnings were reported.'
            self.text(p.L, self.top + 13, message, 9.45, p.BODY, 'text', limit=d.FULL)
        if self.d['warnings_url']:
            self.docs_link(p.RIGHT - 32 - p.width('Read the Docs', 9.1, p.BOLD, -.1), self.title_y - .45)

    def checklist(self):
        if self.d.get('_continuation'):
            if self.d.get('_continues'):
                self.text(p.L, 781, 'Warnings and parameters continue on the next page.', 7.7, p.BODY, 'muted', limit=d.FULL)
            return
        specs, lines, extra, top = _checklist_layout(self.d)
        if self.d.get('_continues'):
            self.text(p.L, top - 5, 'Warnings and parameters continue on the next page.', 7.7, p.BODY, 'muted', limit=d.FULL)
        a = p.L + 31
        self.box(p.L, top, d.FULL, 57.5+d.checklist_intro()[1], 'info', 7)
        self.symbol(p.L + 17, top + 16, 'info', 1.25)
        intro, intro_extra = d.checklist_intro()
        self.text(a, top+19.5, d.CHECKLIST_TITLE, 10.2, p.BOLD, 'ink', tracking=-.18)
        for offset, line, bullet in intro:
            if bullet:
                self.text(p.L+17, top+offset, '•', 9.25, p.BODY, 'text', 'center')
            self.text(p.L+25, top+offset, line, 9.25, p.BODY, 'text', tracking=-.08, limit=d.FULL-37)
        for (x, key, caption, filename, available), wrapped in zip(specs, lines):
            self.check_widget(x, top + 71.1 + intro_extra, 'include_' + key + f'_{self.d["page"]}', 'Include ' + filename)
            self.text(x + 16, top + 74.5 + intro_extra, caption, 9, p.BOLD, 'ink', limit=available)
            for i, line in enumerate(wrapped):
                self.text(x + 16, top + 88.7 + intro_extra + 11.3 * i, line, 8.65, p.BODY, 'secondary', limit=available)
        y = top + 88.7 + intro_extra + max(map(len, lines)) * 11.3
        for line in extra:
            self.text(a, y, line, 8.2, p.BODY, 'text', limit=d.FULL - 44)
            y += 11


def _detail_sheets(data):
    """Paginate complete wrapped strings, preserving warning severity and order."""
    unique_warnings = {(row['severity'], row['message'], row.get('section', ''))
                       for group in data['groups'] for row in group['warnings']}
    totals = {severity: sum(row[0] == severity for row in unique_warnings) for severity in ('Severe', 'Moderate')}
    params = []
    for key, value in data['hyperparameters'].items():
        params.extend(d.wrap_words(f'{key} = {value}', p.BAR_W, 9.1, p.BODY, -.05))
    rows = [(group['label'], dict(row, _lines=d.wrap_words(row['message'], d.TEXT_WIDTH)))
            for group in data['groups'] for row in group['warnings']]
    sheets = []
    while params or rows or not sheets:
        sheet = copy.deepcopy(data)
        sheet['_warning_totals'] = totals
        sheet['_parameter_lines'], params = params[:12], params[12:]
        sheet['groups'] = []
        _, _, _, check_top = _checklist_layout(sheet)
        if sheets:
            sheet['_continuation'] = True
            check_top = 792
        sheet['_check_top'] = check_top
        field_lines = max(len(d.wrap_words(sheet[key], p.COL / 2 - 2 * p.PAD, 9.65, p.BOLD, -.12))
                          for key in ('target_field', 'id_field'))
        note_lines = len(d.wrap_words('Availability: ' + sheet['_availability_note'], p.BAR_W, 8.2, p.BODY, 0)) if sheet.get('_availability_note') else 0
        sheet['_setup_height'] = min(380, max(92, 76 + field_lines * 11.5 + (note_lines * 10.2 + 16 if note_lines else 0)))
        card_height = max(sheet['_setup_height'], 62 + len(sheet['_parameter_lines']) * 13.4)
        available = check_top - 18 - (d.CARD_TOP + card_height + 42)
        previous = None
        while rows:
            label, row = rows[0]
            header = d.TABLE_HEAD + (d.GROUP_GAP if previous else 0) if label != previous else 0
            size = 18 + (len(row['_lines']) - 1) * 12
            if header + size > available:
                if sheet['groups']:
                    break
                count = max(1, int((available - header - 18) / 12) + 1)
                first, rest = row['_lines'][:count], row['_lines'][count:]
                row = dict(row, _lines=first)
                if rest:
                    rows[0] = (label, dict(rows[0][1], _lines=rest))
                else:
                    rows.pop(0)
                sheet['groups'].append(dict(label=label, warnings=[row]))
                break
            rows.pop(0)
            if label != previous:
                sheet['groups'].append(dict(label=label, warnings=[]))
            sheet['groups'][-1]['warnings'].append(row)
            available -= header + size
            previous = label
        sheet['heading'] = 'Evaluation details' if not sheets else 'Evaluation details (continued)'
        sheet['_continues'] = bool(params or rows)
        sheet['overline'] = 'Section A'
        sheet['training_label'] = 'Training (CV)'
        sheets.append(sheet)
    return sheets


class FrontMatter:
    def __init__(self, data, details):
        p.init_fonts()
        self.data = copy.deepcopy(data)
        self.details = {**copy.deepcopy(data), **copy.deepcopy(details)}
        self.sheets = _detail_sheets(self.details)
        self.count = 1 + len(self.sheets)

    def placeholders(self):
        return '<div style="height:1pt; page-break-after:always;"></div>' * self.count

    def render(self, page_count):
        stream = BytesIO()
        c = canvas.Canvas(stream, pagesize=A4, pageCompression=1)
        c.setTitle('CheckML | ' + self.data['target'] + ' | ' + self.data['file'])
        c.setAuthor('CheckML')
        first = dict(self.data, page=1, page_count=page_count)
        ScorePage(c, first, Path.cwd(), p.COLORS).draw()
        c.showPage()
        for i, sheet in enumerate(self.sheets, 2):
            sheet = dict(sheet, page=i, page_count=page_count)
            DetailsPage(c, sheet, Path.cwd(), p.COLORS).draw()
            c.showPage()
        c.save()
        return stream.getvalue()

    def replace(self, pdf):
        """Replace reserved pages; copy later pages, annotations, and their layout intact."""
        import pymupdf
        with pymupdf.open(stream=pdf, filetype='pdf') as body:
            with pymupdf.open(stream=self.render(len(body)), filetype='pdf') as front:
                with pymupdf.open() as output:
                    output.insert_pdf(front, widgets=True)
                    output.insert_pdf(body, from_page=self.count, widgets=True)
                    output.set_metadata(body.metadata)
                    for page in output:
                        for link in page.get_links():
                            if str(link.get('uri', '')).startswith('checkml-section-b:'):
                                area = str(link['uri']).split(':', 1)[1]
                                page.update_link({'kind': pymupdf.LINK_GOTO, 'xref': link['xref'], 'from': link['from'],
                                                  'page': self.count, 'to': pymupdf.Point(56 if area == 'interpolation' else 320, 60)})
                    output.set_toc([[1, 'A. CheckML score', 1], [1, 'Evaluation details', 2], *body.get_toc()])
                    return output.tobytes(garbage=4, deflate=True)


def _params(record):
    from robert._internal._provenance import _literal
    from checkml.methods_report import _parameter_text
    value = record.get('params')
    try:
        value = json.loads(value) if isinstance(value, str) else value
    except ValueError:
        value = _literal(value, {})
    if isinstance(value, dict) and value.get('__robert_safe_params__'):
        encoded = value.get('params', {})
        if isinstance(encoded, dict) and encoded.get('kind') == 'dict':
            # Display typed values without deserializing custom objects or
            # exposing codec fields as estimator hyperparameters.
            return {str(k): _parameter_text({'__robert_safe_params__': 2, 'params': v})
                    for k, v in encoded.get('items', [])}
        value = encoded
    return {str(k): _parameter_text(v) if isinstance(v, dict) and v else repr(v)
            for k, v in value.items()} if isinstance(value, dict) else {}


def from_report(owner, scores, warnings, kind, suffix, suffix_title, params, logs):
    """Map the recorded assessment to presentation fields without changing scores."""
    from robert._internal._metrics import score_protocol_available
    from robert._internal._provenance import _literal
    from checkml._version import __version__
    record = params.iloc[0].to_dict()
    get = lambda key: scores.get(f'{key}_{suffix}')
    calibrated = score_protocol_available(scores, suffix)
    score = lambda key: float(get(key)) if calibrated and finite(get(key)) else None
    model = str(record.get('model', scores.get('ML_model', 'N/A')))
    aliases = {'RandomForestRegressor': 'RF', 'RandomForestClassifier': 'RF',
               'HistGradientBoostingRegressor': 'HGB', 'HistGradientBoostingClassifier': 'HGB',
               'LinearRegression': 'MVL', 'GaussianProcessRegressor': 'GP', 'GaussianProcessClassifier': 'GP',
               'MLPRegressor': 'NN', 'MLPClassifier': 'NN', 'LogisticRegression': 'LOGISTIC',
               'GradientBoostingRegressor': 'GB', 'GradientBoostingClassifier': 'GB',
               'AdaBoostRegressor': 'ADAB', 'AdaBoostClassifier': 'ADAB'}
    label = model if len(model) <= 8 else aliases.get(model, 'Custom')
    target = str(record.get('y', 'Target'))
    descriptors = _literal(record.get('X_descriptors'), [])
    now = datetime.now()
    plot = next(iter(owner._filter_by_model([
        str(path.resolve()) for path in Path('PREDICT').glob('Results_*.png')
        if owner.matches_suffix(str(path), suffix_title) and 'Results_boundary' not in path.name])), None)
    user_defined_set = bool(get('user_defined_set'))
    split = []
    if not user_defined_set:
        _, _, checks = owner.cv_test_diagnostic(scores, suffix, kind)
        split = [dict(label=label, status=row[0], difference_pct=get('full_cv_diff_' + key))
                 for (key, label), row in zip((('cv', 'Interpolation'), ('high', 'Higher y values'),
                                               ('low', 'Lower y values'), ('ad', 'Descriptor space')), checks)]
    if kind == 'clas':
        split = split[:1]
    data = dict(file=Path(str(owner.args.csv_name)).name or 'Dataset', run_date=now.strftime('%d %b %Y'),
                run_time=now.strftime('%H:%M:%S'), version=__version__, section='A', details_section='B',
                model=label, target=target[:1].upper() + target[1:], cv_points=_count(get('cv_points')),
                test_points=_count(get('test_points')), descriptors=len(descriptors),
                tail_fraction='20%', tail_points=_count(get('boundary_points')) or max(4, round(.2 * _count(get('total_points')))),
                split=split, user_defined_set=user_defined_set,
                plot=dict(type='image', image=plot), classification=kind == 'clas',
                robert_doi='10.1002/wcms.1733', checkml_reference='Citation pending',
                links=dict(interpolation='section-b', boundary='section-b',
                           diagnostic='https://checkml.readthedocs.io/en/latest/CheckML/cv_test_split.html'))
    from checkml._split_protocol import evaluation_notice
    notice = evaluation_notice(scores, suffix, kind)
    if notice:
        data['evaluation_notice'] = notice
    data['interpolation'] = dict(title='Interpolation', subtitle='Predictions within the training range',
        score=score('interp_score'), maximum=10, penalty_label='Comparison with flawed models',
        penalty=score('flawed_mod_score'), items=[dict(label=name, score=score(key), maximum=2) for key, name in (
            ('cv_score_combined', 'CV predictions'), ('test_score_combined', 'Test set predictions'),
            ('train_val_gap_score', 'Training vs. validation gap'),
            ('diff_mcc_score' if kind == 'clas' else 'diff_scaled_rmse_score', 'CV vs. test consistency'),
            ('cv_sd_score', 'Prediction stability'))])
    data['boundary'] = dict(title='Boundary robustness', subtitle='Tests of extrapolation', score=score('extrap_score'), maximum=10,
        items=[dict(label=name, hint=hint, score=score(key), maximum=maximum) for key, name, hint, maximum in (
            ('boundary_high_score', 'Higher y values', 'Held out the {tail_points} highest {target} values ({share}).', 4),
            ('boundary_low_score', 'Lower y values', 'Held out the {tail_points} lowest {target} values ({share}).', 4),
            ('applicability_domain_score', 'Descriptor space', 'Held out the points with the highest leverage.', 2))])
    # Read the same summary block already used by the legacy report for MAE/accuracy/F1.
    active = False
    metric_lines = {}
    for line in logs.get('PREDICT', []):
        if 'o  Summary of results' in line:
            active = ('No_PFI:' in line) if suffix == 'No PFI' else ('No_PFI:' not in line)
        if active and re.search(r'-\s+\d+x \d+-fold CV\s*:', line):
            metric_lines['cv'] = line
        if active and re.search(r'-\s+Test\s*:', line):
            metric_lines['test'] = line
    for group in ('cv', 'test'):
        parsed = {key.lower().strip('.').replace(' ', ''): value for key, value in re.findall(r'([A-Za-z0-9.]+(?:\s+score)?)\s*=\s*([^,\s]+)', metric_lines.get(group, ''))}
        data[group] = dict(label=str(get('cv_type') or 'CV').replace('x ', ' × ') if group == 'cv' else 'Test set',
            fit_name='MCC' if kind == 'clas' else 'Q²' if group == 'cv' else 'R²',
            fit=metric(get('r2_' + group)), mae=metric(parsed.get('mae')), rmse=metric(get('rmse_' + group)),
            accuracy=metric(parsed.get('accur') or parsed.get('accuracy')), f1=metric(parsed.get('f1') or parsed.get('f1score')))
    reason = get('score_unavailable_details')
    if reason:
        data['_availability_note'] = str(reason)
    groups = {'Interpolation': [], 'Boundary robustness': []}
    for severity in ('severe', 'moderate'):
        for warning in warnings.get(f'{severity}_warnings_{suffix}', []):
            text = str(warning)
            reference = re.search(r'\bsections?\s+([A-Z](?:\.\d+[a-z]?)?)', text, re.I)
            section = reference[1].upper() if reference else '—'
            lower = text.lower()
            boundary = ('boundary robustness' in lower or 'extrapolat' in lower or
                        re.search(r'\bsection\s+b\.[12][abc]\b|\bsection\s+b\.3,\s*right\b', lower))
            areas = ['Interpolation', 'Boundary robustness'] if boundary and 'interpolation' in lower else ['Boundary robustness' if boundary else 'Interpolation']
            message = re.sub(r'\s*\(\s*(?:see\s+)?sections?\s+[^)]*\)', '', text, flags=re.I).strip()
            for area in areas:
                groups[area].append(dict(severity=severity.capitalize(), message=message, section=section))
    estimator = re.sub(r'\s*\(' + re.escape(model) + r'\)$', '', owner._summary_model_label(params, kind))
    details = dict(problem='Classification' if kind == 'clas' else 'Regression', target_field=target,
                   id_field=str(record.get('names', 'N/A')), estimator=estimator, hyperparameters=_params(record),
                   groups=[dict(label=label, warnings=rows) for label, rows in groups.items()],
                   warnings_url='https://checkml.readthedocs.io/en/latest/CheckML/warnings.html',
                   report_name=owner.report_pdf_name, methods_name=Path(owner.report_pdf_name).stem + '_methods.docx',
                   reproduction_files=[Path(name).name for name in dict.fromkeys(getattr(owner, 'report_reproduction_files', []))])
    return FrontMatter(data, details)
