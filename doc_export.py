"""Turn a lecture summary dict (see summarizer.py) into a PDF or a Word document.

Both functions return bytes, so they plug straight into st.download_button.
Nothing is written to disk.
"""
import io
import os
from datetime import datetime
from xml.sax.saxutils import escape

ACCENT = "#5B49E0"   # same violet as the app

# A Unicode font is optional. If one of these exists, non-Latin text (accents, etc.) renders.
_FONT_CANDIDATES = [
    ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    ("C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/arialbd.ttf"),
]


def _register_fonts():
    """Return (regular, bold, unicode_ok)."""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    for regular, bold in _FONT_CANDIDATES:
        if os.path.exists(regular) and os.path.exists(bold):
            try:
                pdfmetrics.registerFont(TTFont("LectureSans", regular))
                pdfmetrics.registerFont(TTFont("LectureSans-Bold", bold))
                pdfmetrics.registerFontFamily(    # lets <b>...</b> pick the bold file
                    "LectureSans", normal="LectureSans", bold="LectureSans-Bold",
                    italic="LectureSans", boldItalic="LectureSans-Bold",
                )
                return "LectureSans", "LectureSans-Bold", True
            except Exception:
                pass
    return "Helvetica", "Helvetica-Bold", False


def _clean(text, unicode_ok: bool) -> str:
    """Escape for ReportLab's mini-HTML. Built-in fonts only know Latin-1/cp1252, so anything
    else would print as a black box; replace it with '?' instead."""
    text = str(text or "")
    if not unicode_ok:
        text = text.encode("cp1252", errors="replace").decode("cp1252")
    return escape(text)


# ------------------------------------------------------------
# PDF
# ------------------------------------------------------------
def build_pdf(summary: dict, file_name: str = "", transcript: str = "", include_transcript: bool = False) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import (
        HRFlowable, ListFlowable, ListItem, PageBreak, Paragraph, SimpleDocTemplate, Spacer,
    )

    font, bold, uni = _register_fonts()
    c = lambda t: _clean(t, uni)
    accent = colors.HexColor(ACCENT)
    ink = colors.HexColor("#18243A")
    muted = colors.HexColor("#5F6B85")

    st_title = ParagraphStyle("t", fontName=bold, fontSize=22, leading=27, textColor=ink, spaceAfter=4, alignment=TA_LEFT)
    st_meta = ParagraphStyle("m", fontName=font, fontSize=9, leading=12, textColor=muted, spaceAfter=10)
    st_h = ParagraphStyle("h", fontName=bold, fontSize=13.5, leading=17, textColor=accent, spaceBefore=14, spaceAfter=6)
    st_h2 = ParagraphStyle("h2", fontName=bold, fontSize=11.5, leading=15, textColor=ink, spaceBefore=8, spaceAfter=3)
    st_body = ParagraphStyle("b", fontName=font, fontSize=10.5, leading=15, textColor=ink, spaceAfter=4)
    st_item = ParagraphStyle("i", parent=st_body, spaceAfter=2)

    def bullets(items, numbered=False):
        return ListFlowable(
            [ListItem(Paragraph(c(x), st_item), leftIndent=14) for x in items],
            bulletType="1" if numbered else "bullet",
            bulletFontName=font, bulletFontSize=9 if not numbered else 10.5,
            bulletColor=accent, leftIndent=14,
            start=None if numbered else "•",
        )

    story = [Paragraph(c(summary.get("title") or "Lecture summary"), st_title)]
    meta = datetime.now().strftime("%d %b %Y")
    if file_name:
        meta = f"{file_name}  ·  {meta}"
    story += [
        Paragraph(c(meta), st_meta),
        HRFlowable(width="100%", thickness=1.2, color=accent, spaceAfter=6),
    ]

    if summary.get("overview"):
        story += [Paragraph("Overview", st_h), Paragraph(c(summary["overview"]), st_body)]
    if summary.get("key_points"):
        story += [Paragraph("Key points", st_h), bullets(summary["key_points"])]
    if summary.get("topics"):
        story.append(Paragraph("Topic breakdown", st_h))
        for t in summary["topics"]:
            story += [Paragraph(c(t.get("heading", "")), st_h2), bullets(t.get("points", []))]
    if summary.get("key_terms"):
        story.append(Paragraph("Key terms", st_h))
        for k in summary["key_terms"]:
            story.append(Paragraph(f"<b>{c(k.get('term', ''))}</b> — {c(k.get('definition', ''))}", st_body))
    if summary.get("revision_questions"):
        story += [Paragraph("Revision questions", st_h), bullets(summary["revision_questions"], numbered=True)]

    if include_transcript and transcript.strip():
        story += [PageBreak(), Paragraph("Full transcript", st_h)]
        for para in [p for p in transcript.split("\n\n") if p.strip()] or [transcript]:
            story.append(Paragraph(c(para), st_body))

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont(font, 8)
        canvas.setFillColor(muted)
        canvas.drawString(20 * mm, 10 * mm, "Generated by Lecture AI")
        canvas.drawRightString(A4[0] - 20 * mm, 10 * mm, f"Page {doc.page}")
        canvas.restoreState()

    buf = io.BytesIO()
    SimpleDocTemplate(
        buf, pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm, topMargin=18 * mm, bottomMargin=18 * mm,
        title=str(summary.get("title") or "Lecture summary"), author="Lecture AI",
    ).build(story, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()


# ------------------------------------------------------------
# Word (.docx)
# ------------------------------------------------------------
def build_docx(summary: dict, file_name: str = "", transcript: str = "", include_transcript: bool = False) -> bytes:
    from docx import Document
    from docx.shared import Pt, RGBColor

    doc = Document()
    doc.styles["Normal"].font.name = "Calibri"
    doc.styles["Normal"].font.size = Pt(11)

    doc.add_heading(summary.get("title") or "Lecture summary", level=0)
    meta = datetime.now().strftime("%d %b %Y")
    if file_name:
        meta = f"{file_name}  ·  {meta}"
    p = doc.add_paragraph(meta)
    p.runs[0].font.color.rgb = RGBColor(0x5F, 0x6B, 0x85)
    p.runs[0].font.size = Pt(9)

    if summary.get("overview"):
        doc.add_heading("Overview", level=1)
        doc.add_paragraph(summary["overview"])
    if summary.get("key_points"):
        doc.add_heading("Key points", level=1)
        for x in summary["key_points"]:
            doc.add_paragraph(x, style="List Bullet")
    if summary.get("topics"):
        doc.add_heading("Topic breakdown", level=1)
        for t in summary["topics"]:
            doc.add_heading(t.get("heading", ""), level=2)
            for x in t.get("points", []):
                doc.add_paragraph(x, style="List Bullet")
    if summary.get("key_terms"):
        doc.add_heading("Key terms", level=1)
        for k in summary["key_terms"]:
            para = doc.add_paragraph()
            para.add_run(k.get("term", "")).bold = True
            para.add_run(f" — {k.get('definition', '')}")
    if summary.get("revision_questions"):
        doc.add_heading("Revision questions", level=1)
        for q in summary["revision_questions"]:
            doc.add_paragraph(q, style="List Number")

    if include_transcript and transcript.strip():
        doc.add_page_break()
        doc.add_heading("Full transcript", level=1)
        for para in [p for p in transcript.split("\n\n") if p.strip()] or [transcript]:
            doc.add_paragraph(para)

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
