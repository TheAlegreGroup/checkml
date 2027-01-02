"""Small PDF probe using the same pip-installed renderer and report fonts."""
from io import BytesIO


def render_probe(text):
    from reportlab.pdfgen.canvas import Canvas
    from ._frontpage_primitives import BODY, init_fonts

    init_fonts()
    stream = BytesIO()
    page = Canvas(stream)
    page.setFont(BODY, 12)
    page.drawString(40, 800, text)
    page.save()
    return stream.getvalue()
