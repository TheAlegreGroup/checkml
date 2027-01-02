"""Complete v5 report presentation, using recorded results and native plots.

The fixed layouts come from the supplied design. Missing values and long text
are handled here; no estimator is fitted and no assessment score is recomputed.
"""
from __future__ import annotations

import copy
from html.parser import HTMLParser
from io import BytesIO
from pathlib import Path
import re
from urllib.parse import unquote

from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from checkml import _frontpage_primitives as p
from checkml import _report_analysis_layout as analysis_layout
from checkml import _report_findings_layout as findings_layout
from checkml import _report_reference_layout as reference_layout
from checkml._front_matter import ScorePage, DetailsPage, finite, metric
from checkml._frontpage_details import wrap_words

PLOT_WIDTH = p.COL - 2 * p.PAD
PLOT_HEIGHT = 207
MONO = reference_layout.MONO
FULL = p.RIGHT - p.L


class Missing(float):
    def __new__(cls, value=None):
        return super().__new__(cls, float('nan'))

    def __format__(self, spec):
        return 'N/A'

    def __str__(self):
        return 'N/A'


def number(value):
    return float(value) if finite(value) else Missing()


class TextExtractor(HTMLParser):
    """Keep report text and local images, without executing embedded markup."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts, self.images = [], []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ('style', 'script', 'svg'):
            self.skip += 1
        if tag in ('p', 'br', 'tr', 'li', 'div'):
            self.parts.append('\n')
        if tag == 'img':
            path = dict(attrs).get('src', '')
            if path.startswith('file:///'):
                path = unquote(path[8:])
                if not re.match(r'^[A-Za-z]:', path):
                    path = '/' + path
            if path and not re.match(r'^https?://|^data:', path):
                self.images.append(path)

    def handle_endtag(self, tag):
        if tag in ('style', 'script', 'svg'):
            self.skip = max(0, self.skip - 1)
        if tag in ('p', 'tr', 'li', 'div'):
            self.parts.append('\n')

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)

    @property
    def lines(self):
        return [re.sub(r'\s+', ' ', line).strip() for line in ''.join(self.parts).splitlines() if line.strip()]


def text_lines(markup):
    parser = TextExtractor()
    parser.feed(str(markup))
    return parser.lines


class FullPage(ScorePage):
    def text(self, x, y, s, size=9.5, face=p.BODY, color='text', align='left', tracking=0, limit=None):
        value = str(s).replace('\r', ' ').replace('\n', ' ')
        available = limit if limit and limit > 0 else None
        natural = p.width(value, size, face, tracking)
        if available and natural > available and size * available / natural < 7.1:
            key = (self.d.get('_section', ''), value)
            overflow = self.d.get('_overflow')
            if overflow is not None and key not in overflow:
                overflow.append(key)
            value = 'See continuation'
        return super().text(x, y, value, size, face, color, align, tracking, available)

    def picture_file(self, path, x, top, max_width, max_height, *, cap=True):
        slot = max_width
        allowed = min(max_width, PLOT_WIDTH) if cap else max_width
        height = min(max_height, PLOT_HEIGHT) if cap else max_height
        path = self.base / path if path else None
        if path is not None and path.is_file():
            iw, ih = ImageReader(str(path)).getSize()
            scale = min(allowed / iw, height / ih)
            w, h = iw * scale, ih * scale
            left, y = x + (slot - w) / 2, top + (max_height - h) / 2
            self.embed_plot(path, left, y, w, h)
            return left, y, w, h
        self.text(x + slot / 2, top + max_height / 2, 'Plot unavailable', 9, p.BODY, 'muted', 'center', limit=slot)
        return x + (slot - allowed) / 2, top, allowed, height


class AnalysisPage(analysis_layout.AnalysisLayout, FullPage):
    def picture(self, name, x, top, max_height, max_width=analysis_layout.INNER):
        bounds = self.picture_file(self.b['plots'].get(name), x, top, max_width, max_height)
        self.pictures.append((name, *bounds))

    def mini_score(self, x, y, item):
        value, maximum = item['score'], item['maximum']
        left, top = x + analysis_layout.INNER - 38 - analysis_layout.TRACK, y - 3.15 - analysis_layout.THICK / 2
        self.box(left, top, analysis_layout.TRACK, analysis_layout.THICK, 'track', analysis_layout.THICK / 2)
        if finite(value) and value > 0:
            extent = analysis_layout.TRACK * value / maximum
            self.box(left, top, extent, analysis_layout.THICK, 'fill', min(analysis_layout.THICK, extent) / 2)
        self.fraction(x + analysis_layout.INNER, y, item)

    def baselines(self):
        original = self.d['interpolation']['penalty']
        self.d['interpolation']['penalty'] = number(original)
        super().baselines()

    def stability(self):
        if not self.d.get('classification'):
            return super().stability()
        x = analysis_layout.LEFT
        self.test_title(x, 197, '6', 'Prediction stability', 'I6', self.d['interpolation']['items'][4])
        self.measures(x, [
            ('Test disagreement', str(self.b['stability']['test_disagreement']) + '%'),
            ('CV disagreement', str(self.b['stability']['cv_disagreement']) + '%'),
            ('MCC coefficient of variation', str(self.b['stability']['mcc_cv_pct']) + '%')])
        for i, (name, title) in enumerate((('test', 'Test set'), ('train', 'Training (CV)'))):
            y = 271 + i * 226
            self.plot_title(x, y, title)
            self.picture(name, x, y + 26, 190.5)

    def interpolation(self):
        if not self.d.get('classification'):
            result = super().interpolation()
            if self.b.get('near_zero_training_gap'):
                self.text(analysis_layout.LEFT, 658,
                          'Training error is approximately zero; see warnings.',
                          7.5, p.BODY, 'muted', limit=analysis_layout.INNER)
            return result
        rows = [
            [('MCC (CV)', self.d['cv']['fit'])], [('MCC (test)', self.d['test']['fit'])],
            [('Absolute ΔMCC (train / CV)', str(self.b['classification_gap']))],
            [('Absolute ΔMCC (CV / test)', str(self.b['classification_cv_test_gap']))]]
        x = analysis_layout.LEFT
        for i, body in enumerate(rows):
            top = [analysis_layout.HALF, 531.5, 609.5, 666.5][i]
            self.test_title(x, top + 19, str(i + 2), self.d['interpolation']['items'][i]['label'],
                            'I' + str(i + 2), self.d['interpolation']['items'][i])
            for j, (label, value) in enumerate(body):
                self.kv(x, top + 37 + j * 16, label, value)
            if i < 3:
                self.line(x, [531.5, 609.5, 666.5][i], x + analysis_layout.INNER, sw=.62)

    def right_one(self):
        if not self.d.get('classification'):
            return super().right_one()
        self.text(analysis_layout.BOUND, 206, 'Not applicable (classification)', 10, p.BOLD, 'muted', limit=PLOT_WIDTH)

    def leverage(self):
        if not self.d.get('classification'):
            reason = self.b.get('leverage_unavailable_reason')
            if reason:
                x = analysis_layout.BOUND
                self.test_title(x, 197, '3', 'Applicability domain', 'B3', self.d['boundary']['items'][2])
                self.measures(x, [('Status', 'N/A'), ('Leverage score', 'N/A'),
                                  ('Boundary robustness total', 'N/A')])
                for top, title in ((271, 'Leverage assessment'), (497, 'Williams plot')):
                    self.plot_title(x, top, title)
                    self.box(x, top + 26, analysis_layout.INNER, 190.5, 'wash', 3, 'line', .6)
                    lines = ['Not assessed.'] + wrap_words(
                        'The reference descriptor design is rank-saturated. '
                        'Leverage does not support a meaningful assessment in this regime.',
                        analysis_layout.INNER - 22, 9.1, p.BODY, 0)
                    for i, line in enumerate(lines):
                        self.text(x + 11, top + 87 + i * 13, line, 9.1,
                                  p.BOLD if i == 0 else p.BODY, 'muted')
                return
            return super().leverage()
        self.text(analysis_layout.BOUND, 206, 'Not applicable (classification)', 10, p.BOLD, 'muted', limit=PLOT_WIDTH)


class FindingsPage(findings_layout.FindingsLayout, FullPage):
    def picture(self, key, x, top, max_w, max_h):
        bounds = self.picture_file(self.a['plots'].get(key), x, top, max_w, max_h)
        self.pictures.append((key, *bounds))

    def histogram(self):
        self.main_panel(509, 'Class distribution' if self.d.get('classification') else self.d['target'] + ' histogram',
                         'Distribution of all observations in the evaluated dataset.')
        self.picture('distribution', p.L + p.PAD, 187, FULL - 2 * p.PAD, 311)

    def intervals(self):
        if self.d.get('classification') or not self.a.get('_distribution_available', True) or self.total <= 0:
            self.section_title(p.L, 536, 'Distribution summary', '')
            message = self.a.get('_distribution_text') or 'The four equal-width interval counts were not recorded.'
            for i, line in enumerate(wrap_words(message, FULL, 9.3, p.BODY, 0)[:9]):
                self.text(p.L, 562 + i * 13, line, 9.3, p.BODY, 'text', limit=FULL)
            if len(wrap_words(message, FULL, 9.3, p.BODY, 0)) > 9:
                self.d['_overflow'].append(('C', message))
            return
        return super().intervals()

    def equation_frame(self):
        if self.a.get('_linear'):
            if self.a.get('_more_descriptors'):
                self.main_panel(336, 'Linear model equation (continued)',
                                'First six terms shown; remaining coefficients appear under Additional model descriptors.')
                self.line(p.W / 2, 188, p.W / 2, 323, sw=.65)
                return
            return super().equation_frame()
        subtitle = ('First six descriptors shown; the complete list appears under Additional model descriptors.'
                    if self.a.get('_more_descriptors') else 'The recorded estimator has no linear equation in this report.')
        self.main_panel(336, 'Model descriptors', subtitle)
        self.line(p.W / 2, 188, p.W / 2, 323, sw=.65)

    def equation(self, standard):
        if self.a.get('_linear'):
            return super().equation(standard)
        names = self.a.get('_descriptors', [])
        selected = names[:3] if standard else names[3:6]
        x = (p.L if standard else p.R) + p.PAD
        for i, name in enumerate(selected):
            self.text(x + 7, 211 + i * 30, name, 10, p.BODY, 'ink', limit=PLOT_WIDTH - 14)
        if not names and standard:
            self.text(x + 7, 211, 'Descriptor list not recorded.', 9.3, p.BODY, 'muted', limit=PLOT_WIDTH)

    def errors(self):
        if not self.d.get('classification'):
            return super().errors()
        self.main_panel(509, 'Outlier analysis', 'Not applicable to classification.')
        self.text(p.L + p.PAD, 220, 'Continuous-response residual outlier analysis is not evaluated.',
                  10, p.BODY, 'muted', limit=FULL - 2 * p.PAD)

    def outlier_table(self):
        if self.d.get('classification'):
            return
        if not self.a.get('_outliers_available', True):
            self.section_title(p.L, 536, 'Flagged points', '')
            self.text(p.L, 562, 'Outlier counts were not recorded.', 9.5, p.BODY, 'muted')
            return
        return super().outlier_table()

    def guidance(self):
        if not self.note:
            return super().guidance()
        full = self.note['text']
        # The complete note is retained in a continuation when it exceeds the fixed footer.
        if len(wrap_words(full, FULL - 60, 9.3, p.BODY, 0)) > 2:
            self.d['_overflow'].append((self.sec, full))
            self.note = dict(self.note, text='See the additional recorded details for the complete note.')
        return super().guidance()


class ReferencePage(reference_layout.ReferenceLayout, FullPage):
    def prepare(self):
        super().prepare()
        self.index = self.d['_reference_index']

    def glossary(self):
        original = self.ref['abbreviations']
        ordered = sorted(original.items(), key=lambda row: row[0].lower())
        self.ref['abbreviations'] = dict(ordered[:24])
        for key, value in ordered[24:]:
            self.d['_overflow'].append(('I', key + ': ' + value))
        try:
            return super().glossary()
        finally:
            self.ref['abbreviations'] = original

    def jump(self, x, y, caption, target, right=False):
        # Page labels are based on the actual layout, including continuation sheets.
        page = self.d.get('_targets', {}).get(target)
        if page:
            caption = re.sub(r'Page \d+', 'Page ' + str(page), caption)
        return super().jump(x, y, caption, target, right)

    def command(self, x, y, w, k):
        line = self.d['commands'][k]
        if p.width(line, 9.55, MONO) > w - 39:
            self.d['_overflow'].append((self.d['_section'], line))
            line = 'See the complete command in the additional recorded details.'
        original = self.d['commands'][k]
        self.d['commands'][k] = line
        try:
            return super().command(x, y, w, k)
        finally:
            self.d['commands'][k] = original

    def screening(self):
        if self.d.get('_eval_only', True):
            return super().screening()
        self.box(p.L, 128, FULL, 51, 'wash', 8, 'line', .75)
        self.title(reference_layout.LEFT, 149.5, 'F. Model screening')
        self.text(reference_layout.LEFT, 165, 'Recorded model screening is shown in its own report section.',
                  9.1, p.BODY, 'secondary', limit=reference_layout.INNER)

    def advice(self):
        for card in self.ref['advice']:
            if len(wrap_words(card['description'], p.COL - 2 * p.PAD, 9.3, p.BODY, -.07)) > 4:
                self.d['_overflow'].append(('Miscellaneous', card['description']))
                card['description'] = 'See the additional recorded details for the complete guidance.'
        return super().advice()

    def description(self, x, y, label, span=FULL):
        # Reference captions remain compact, with full long values moved to a readable continuation.
        return self.text(x, y, label, 9.3, p.BODY, 'text', tracking=-.07, limit=span)


class FullDetails(DetailsPage):
    def warning_row(self, y, row, lines, section_title):
        end = super().warning_row(y, row, lines, section_title)
        match = re.match(r'B\.(\d)', row.get('section', ''))
        target = ('I' if section_title == 'Interpolation' else 'B') + match[1] if match else 'section-' + row.get('section', '')
        if target in self.d['_anchors']:
            x = p.RIGHT - 27
            self.c.linkRect('Open the corresponding report section', target,
                            (x - 24, p.H - end, x + 24, p.H - y), thickness=0)
        return end


def _flow_pages(section, title, lines, images=()):
    # Planning measures text before the first PDF canvas is rendered.
    p.init_fonts()
    pages, rows, used = [], [], 0
    for line in lines:
        mono = bool(re.search(r'\b(?:pip install|conda install|robert --|checkml --|python -m)', line))
        size = 8.6 if mono else 9.4
        wrapped = wrap_words(line, FULL - 2 * p.PAD, size, MONO if mono else p.BODY, 0)
        for text in wrapped:
            if used + 13 > 574:
                pages.append(dict(kind='flow', section=section, title=title, rows=rows))
                rows, used = [], 0
            rows.append((text, size, MONO if mono else p.BODY))
            used += 13
        rows.append(('', 9.4, p.BODY))
        used += 6
    if rows or not pages:
        pages.append(dict(kind='flow', section=section, title=title, rows=rows))
    for start in range(0, len(images), 2):
        pages.append(dict(kind='images', section=section, title=title, images=list(images[start:start + 2])))
    return pages


def _draw_flow(c, data, spec, base):
    page = FullPage(c, data, base, p.COLORS)
    page.header()
    page.box(p.L, 128, FULL, 646, 'paper', 8, 'line', .75)
    if spec['kind'] == 'images':
        for i, path in enumerate(spec['images']):
            page.picture_file(path, p.L + p.PAD, 150 + 285 * i, FULL - 2 * p.PAD, 250)
    else:
        y = 152
        for text, size, face in spec['rows']:
            if text:
                page.text(p.L + p.PAD, y, text, size, face, 'ink', limit=FULL - 2 * p.PAD)
                y += 13
            else:
                y += 6
    page.line(p.L, 788, p.RIGHT)
    page.text(p.L, 806, 'CheckML v' + data['version'], 8.35, p.BOLD, 'secondary')
    page.right(p.RIGHT, 806, f"Page {data['page']} of {data['page_count']}", 8.35, p.BOLD, 'secondary')


class FullReport:
    """Render all report sections with shared fonts, geometry and navigation."""
    def __init__(self, front, analysis, findings, reference, *, extras=(), base=None):
        self.front, self.analysis, self.findings, self.reference = front, analysis, findings, reference
        self.data, self.details, self.count = front.data, front.details, front.count
        self.base = Path(base or Path.cwd())
        self.extras = list(extras)
        self.body = [dict(kind='B', index=0, section='B', title='Prediction quality'),
                     dict(kind='B', index=1, section='B', title='Stability & leverage'),
                     *[dict(kind='CDE', section=sec, title=findings_layout.TITLES[sec]) for sec in 'CDE']]
        # Additional screening and external-prediction sections remain in the report.
        self.body.extend(spec for spec in self.extras if spec['section'] == 'F')
        self.body.extend([dict(kind='reference', index=8, section='G', title='Reproduce the run'),
                          dict(kind='reference', index=9, section='H & I', title='Model reference')])
        self.body.extend(spec for spec in self.extras if spec['section'] not in ('F', 'Miscellaneous'))
        self.body.append(dict(kind='reference', index=10, section='Miscellaneous', title='Using the model'))
        self.body.extend(spec for spec in self.extras if spec['section'] == 'Miscellaneous')

    def placeholders(self):
        return self.front.placeholders()

    def _render(self, overflow_pages=()):
        p.init_fonts()
        stream = BytesIO()
        c = canvas.Canvas(stream, pagesize=(p.W, p.H), pageCompression=1)
        c.setTitle('CheckML | ' + self.data['target'] + ' | ' + self.data['file'])
        c.setAuthor('CheckML')
        specs = [*self.body, *overflow_pages]
        total = self.front.count + len(specs)
        overflow = []
        targets = {'details': 2}
        for i, spec in enumerate(specs, self.front.count + 1):
            targets.setdefault('section-' + spec['section'], i)
        anchors = {'details', 'I1', 'I2', 'I3', 'I4', 'I5', 'I6', 'B1', 'B2', 'B3',
                   *targets, 'section-H', 'section-I'}
        ScorePage(c, dict(self.data, page=1, page_count=total), self.base, p.COLORS).draw()
        c.showPage()
        for i, sheet in enumerate(self.front.sheets, 2):
            if i == 2:
                c.bookmarkPage('details')
            FullDetails(c, dict(sheet, page=i, page_count=total, _anchors=anchors), self.base, p.COLORS).draw()
            c.showPage()
        bookmarked = set()
        for page_number, spec in enumerate(specs, self.front.count + 1):
            section = spec['section']
            anchor = 'section-' + section
            if anchor not in bookmarked:
                c.bookmarkPage(anchor)
                c.addOutlineEntry(section + '. ' + spec['title'], anchor)
                bookmarked.add(anchor)
            if section == 'H & I':
                c.bookmarkPage('section-H')
                c.bookmarkPage('section-I')
            data = copy.deepcopy(self.data)
            data.update(page=page_number, page_count=total, heading=spec['title'], heading_pt=20.15,
                        overline='Section B' if section == 'B' else
                        section if section == 'Miscellaneous' else 'Sections ' + section if section == 'H & I' else 'Section ' + section,
                        _section=section, _overflow=overflow)
            if spec['kind'] == 'B':
                # Classification has no boundary tests, but older warning records
                # may still link to their locations. Keep those links resolvable.
                if data.get('classification'):
                    for target in ('B1', 'B2', 'B3'):
                        if target not in bookmarked:
                            c.bookmarkPage(target)
                            bookmarked.add(target)
                data['analysis'] = self.analysis
                for panel in ('interpolation', 'boundary'):
                    data[panel]['penalty'] = number(data[panel].get('penalty')) if panel == 'interpolation' else Missing()
                AnalysisPage(c, data, self.base, p.COLORS).draw(spec['index'])
            elif spec['kind'] == 'CDE':
                data.update(report_part=section, analysis_cde=self.findings,
                            warnings_url=self.details['warnings_url'], train_label='Training (CV)')
                FindingsPage(c, data, self.base, p.COLORS).draw()
            elif spec['kind'] == 'reference':
                if spec['index'] == 8 and self.reference.get('_eval_only', True):
                    data['overline'] = 'Sections F & G'
                descriptors = self.findings.get('_descriptors', [row['descriptor'] for row in self.findings['equation']['terms']])
                data.update(ref=copy.deepcopy(self.reference), setup=self.details,
                            terms=descriptors[:6], descriptor_count=len(descriptors),
                            commands=list(self.reference['_commands']), combined=True,
                            _reference_index=spec['index'], _targets=targets, _eval_only=self.reference.get('_eval_only', True))
                ReferencePage(c, data, self.base, p.COLORS).draw()
            else:
                _draw_flow(c, data, spec, self.base)
            c.showPage()
        c.save()
        return stream.getvalue(), overflow

    def render_full(self):
        pdf, overflow = self._render()
        if overflow:
            extra = []
            for section in dict.fromkeys(item[0] for item in overflow):
                extra.extend(_flow_pages(section, 'Additional recorded details',
                                         [text for code, text in overflow if code == section]))
            pdf, _ = self._render(extra)
        # Resolve the front-page Section B links to the actual section start.
        import pymupdf
        with pymupdf.open(stream=pdf, filetype='pdf') as doc:
            for page in doc:
                for link in page.get_links():
                    if str(link.get('uri', '')).startswith('checkml-section-b:'):
                        page.update_link({'kind': pymupdf.LINK_GOTO, 'xref': link['xref'],
                                          'from': link['from'], 'page': self.front.count,
                                          'to': pymupdf.Point(31, 65)})
            return doc.tobytes(garbage=4, deflate=True)


def _active_lines(lines, suffix):
    result, active = [], True
    for line in lines:
        if '------- ' in line and ('No PFI' in line or 'with PFI' in line):
            active = ('No PFI' in line) if suffix == 'No PFI' else ('with PFI' in line)
        if active:
            result.append(line)
    return result


def _equations(lines, descriptors):
    values = {}
    for i, line in enumerate(lines[:-1]):
        if 'o  Linear model equation' in line:
            key = 'original' if 'original units' in line else 'standardized'
            text = lines[i + 1].strip().lstrip('- ')
            match = re.search(r'y\s*=\s*([+-]?[\d.eE+-]+)', text)
            if not match:
                continue
            coefficients = []
            for name in descriptors:
                label = 'z(' + name + ')' if key == 'standardized' else name
                found = re.search(r'([+-]?)\s*([\d.]+(?:[eE][+-]?\d+)?)\*' + re.escape(label) + r'(?=\s*[+-]|\s*$)', text)
                coefficients.append((('-' if found[1] == '-' else '') + found[2]) if found else None)
            if all(value is not None for value in coefficients):
                values[key] = (match[1], coefficients)
    if not all(key in values for key in ('standardized', 'original')):
        return None
    return dict(intercept={key: values[key][0] for key in values}, terms=[
        dict(descriptor=name, **{key: values[key][1][i] for key in values}) for i, name in enumerate(descriptors)])


def from_report(front, owner, scores, warnings, kind, suffix, suffix_title, params, logs, sections):
    """Prepare display data exclusively from saved report artifacts and summaries."""
    from robert._internal._provenance import _literal
    from robert._internal._metrics import score_protocol_available
    from robert._version import ROBERT_VERSION
    record = params.iloc[0].to_dict()
    get = lambda key: scores.get(f'{key}_{suffix}')
    val = lambda key: number(get(key))
    calibrated = score_protocol_available(scores, suffix)
    pts = lambda key: number(get(key)) if calibrated else Missing()
    lines = _active_lines(logs.get('PREDICT', []), suffix)
    raw = ''.join(lines)
    descriptors = list(_literal(record.get('X_descriptors'), []))
    def image(prefix, module='PREDICT', exclude=()):
        choices = [str(path.resolve()) for path in Path(module).rglob(prefix + '*.png')
                   if owner.matches_suffix(str(path), suffix_title) and not any(word in path.name for word in exclude)]
        selected = owner._filter_by_model(choices)
        return selected[0] if selected else ''
    analysis = dict(documentation='https://checkml.readthedocs.io/en/latest/CheckML/overview.html',
                    baseline_warning=('No meaningful gain over the constant baseline.'
                                      if warnings.get(f'ymean_baseline_{suffix}') == 'failed' else
                                      'The model likely has serious flaws.'
                                      if finite(get('flawed_mod_score')) and get('flawed_mod_score') < 0 else ''),
                    cv_protocol=front.data['cv']['label'], cv_scaled_rmse_pct=val('scaled_rmse_cv'),
                    test_scaled_rmse_pct=val('scaled_rmse_test'),
                    validation_to_train_rmse=(Missing() if get('near_zero_training_gap') else val('factor_trainfit')),
                    near_zero_training_gap=bool(get('near_zero_training_gap')),
                    leverage_unavailable_reason=get('leverage_unavailable_reason'),
                    test_to_cv_scaled_rmse=val('factor_scaled_rmse'), classification_gap=val('diff_trainfit'),
                    classification_cv_test_gap=val('diff_mcc'), leverage_scaled_rmse_pct=val('scaled_rmse_ad'),
                    folds=[dict(which=side, score_parts=[pts('sorted_cv_' + side + '_score'), pts('spearman_score_' + side), pts('degradation_score_' + side)],
                                scaled_rmse_pct=val('scaled_rmse_' + side), beyond_training_pct=number(float(get('crossing_' + side)) * 100) if finite(get('crossing_' + side)) else Missing(),
                                spearman=val('spearman_' + side), prediction_sd_ratio=val('spread_ratio_' + side),
                                range_ratio=val('range_ratio_' + side), degradation=val('degradation_ratio_' + side)) for side in ('high', 'low')],
                    stability=dict(test_4sd=val('cv_4sd'), test_y_range_pct=number(float(get('cv_range_cov')) * 100) if finite(get('cv_range_cov')) else Missing(),
                                   cv_4sd=val('cv_4sd_train'), cv_y_range_pct=number(float(get('cv_range_cov_train')) * 100) if finite(get('cv_range_cov_train')) else Missing(),
                                   rmse_cv_pct=val('rmse_cv_pct'), symmetric_rmse_ratio=val('absol_rmse_50_ratio'),
                                   spearman_low_half=val('spearman_50_low'), spearman_high_half=val('spearman_50_high'),
                                   test_disagreement=val('clas_disagree_a'), cv_disagreement=val('clas_disagree_b'), mcc_cv_pct=val('mcc_cv_pct')),
                    plots=dict(baselines=image('VERIFY_tests', 'VERIFY'), high=image('Results_boundary_high'), low=image('Results_boundary_low'),
                               test=image('CV_variability', exclude=('CV_variability_boundary', 'CV_variability_cv')),
                               train=image('CV_variability_cv'), domain=image('Results_boundary_ad'), williams=image('Results_boundary_williams')))
    counts = re.search(r'Q1:\s*(\d+),?\s*Q2:\s*(\d+),?\s*Q3:\s*(\d+),?\s*Q4:\s*(\d+)', raw)
    equation = _equations(lines, descriptors)
    empty_equation = dict(intercept=dict(standardized='0', original='0'), terms=[
        dict(descriptor=name, standardized='0', original='0') for name in descriptors])
    pair = re.search(r'up to r =\s*([-\d.]+) or R2 =\s*([\d.]+), for (.*?) and (.*?)\)', raw)
    outliers = dict(limit=10, filter='PFI filter' if suffix == 'PFI' else 'Standard descriptor filter (no PFI)')
    found_outliers = False
    for key, label in (('cv', 'Train'), ('test', 'Test')):
        match = re.search(r'\b' + label + r':\s*(\d+) outliers out of (\d+) datapoints', raw)
        rows = []
        if match:
            found_outliers = True
            tail = raw[match.end():]
            for line in tail.splitlines()[1:]:
                point = re.search(r'^\s*-\s+(.*?)\s*\(([-+\d.eE]+) SDs\)', line)
                if not point:
                    if line.strip():
                        break
                    continue
                rows.append(dict(id=point[1], error_sd=number(point[2])))
        outliers[key] = dict(count=int(match[1]) if match else 0, points=rows)
    notes = {}
    for section, title in [('C', 'Distribution assessment'), ('D', 'Descriptor assessment'), ('E', 'Outlier assessment')]:
        entries = [(severity, text) for severity in ('Severe', 'Moderate')
                   for text in warnings.get(f'{severity.lower()}_warnings_{suffix}', [])
                   if re.search(r'\bSection\s+' + section + r'\b', str(text), re.I)]
        if entries:
            notes[section] = dict(severity=entries[0][0], title=title, text=' '.join(str(text) for _, text in entries))
    findings = dict(plots=dict(distribution=image('y_distribution'), shap=image('SHAP'), pfi=image('PFI'),
                               correlations=image('Pearson'), outliers=image('Outliers')),
                    interval_counts=list(map(int, counts.groups())) if counts else [0] * 4,
                    _distribution_available=bool(counts), _distribution_text=' '.join(text_lines(warnings.get(f'y_dist_info_{suffix}', ''))),
                    equation=copy.deepcopy(equation or empty_equation), _linear=equation is not None,
                    _descriptors=descriptors, _more_descriptors=len(descriptors) > 6,
                    _outliers_available=found_outliers, outliers=outliers, notes=notes,
                    strongest_pair=dict(descriptors=[pair[3], pair[4]], r=float(pair[1]), r_squared=float(pair[2])) if pair else None)
    context = getattr(owner, 'report_run_context', {})
    command = context.get('command') or 'Command not recorded; use the archived input and model configuration.'
    install = 'pip install checkml==' + front.data['version']
    if not owner.eval_only:
        install += ' robert==' + ROBERT_VERSION
    reference = dict(run=dict(python=context.get('python', 'Not recorded'), operating_system=context.get('os', 'Not recorded'),
                              seconds=context.get('seconds', 'Not recorded'), processor_count=None, install=install, evaluate=command),
                     _commands=[install, command, 'robert --predict --csv_test FILENAME.csv'], _eval_only=owner.eval_only,
                     options={key: str(record.get(key, 'N/A')) for key in ('kfold', 'repeat_kfolds', 'type', 'seed', 'split', 'error_type')},
                     abbreviations={}, advice=[dict(title='Improve data coverage', subtitle='Distribution of y',
                                                   description='Adding meaningful observations throughout the response range can improve model coverage. Review the recorded distribution before collecting new data.', section='C'),
                                              dict(title='Review the descriptors', subtitle='Feature importance',
                                                   description='Use the recorded SHAP and PFI analyses to assess whether adding, replacing or removing descriptors improves predictions.', section='D')],
                     prediction=dict(command='robert --predict --csv_test FILENAME.csv', folder='PREDICT/csv_test',
                                     outputs=[['Standard filter (no PFI)', 'FILENAME_MODEL_No_PFI.csv'], ['PFI filter', 'FILENAME_MODEL_PFI.csv']]),
                     links=dict(command='https://checkml.readthedocs.io/en/latest/CheckML/checkml_command_line.html',
                                settings='https://checkml.readthedocs.io/en/latest/CheckML/repro.html#transparency-section',
                                predict='https://robert.readthedocs.io/en/latest/Modules/predict.html'))
    from checkml.report_utils import get_col_text
    for index in range(1, 4):
        for line in text_lines(get_col_text('abbrev_' + str(index))):
            if ':' in line:
                key, value = line.split(':', 1)
                if key.strip() not in ('Q2', 'R2'):
                    reference['abbreviations'][key.strip()] = value.strip()
    extras = []
    for section in ('F', 'J'):
        markup = sections.get(section)
        if markup and (section != 'F' or not owner.eval_only):
            parser = TextExtractor()
            parser.feed(markup)
            # Legacy HTML includes small heading icons alongside scientific
            # figures. Those icons are replaced by the shared vector headings.
            plots = [path for path in dict.fromkeys(parser.images)
                     if not Path(path).resolve().is_relative_to(p.ASSETS.resolve())]
            extras.extend(_flow_pages(section, 'Model screening' if section == 'F' else 'New predictions', parser.lines, plots))
    if len(descriptors) > 6:
        lines_more = []
        for i, name in enumerate(descriptors):
            if equation:
                row = equation['terms'][i]
                lines_more.append(f"{name}: standardized coefficient {row['standardized']}; original-unit coefficient {row['original']}")
            else:
                lines_more.append(name)
        extras.extend(_flow_pages('D', 'Additional model descriptors', lines_more))
        findings['equation']['terms'] = findings['equation']['terms'][:6]
    if '--aqme' in command or any(word in str(sections.get('G', '')) for word in ('AQME', 'xTB', 'CREST')):
        extras.extend(_flow_pages('G', 'Additional reproduction instructions', text_lines(sections.get('G', ''))))
    return FullReport(front, analysis, findings, reference, extras=extras)
