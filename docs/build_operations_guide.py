from __future__ import annotations

import html
import re
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    BaseDocTemplate, Frame, KeepTogether, PageBreak, PageTemplate, Paragraph,
    Spacer, Table, TableStyle,
)

SOURCE = Path(__file__).with_name("OPERATIONS_GUIDE.md")
OUTPUT = Path(__file__).with_name("OPERATIONS_GUIDE.pdf")
PAGE_W, PAGE_H = A4
LEFT = RIGHT = 17 * mm
TOP = 19 * mm
BOTTOM = 17 * mm
WIDTH = PAGE_W - LEFT - RIGHT
GREEN = colors.HexColor("#176B45")
DEEP = colors.HexColor("#123E30")
INK = colors.HexColor("#24352D")
MUTED = colors.HexColor("#65766D")
LINE = colors.HexColor("#DCE7DF")
PAPER = colors.HexColor("#F7FAF7")
MINT = colors.HexColor("#EAF4EC")
PALE = colors.HexColor("#FFF7E8")
WHITE = colors.white

FONT_DIR = Path(r"C:\Windows\Fonts")
pdfmetrics.registerFont(TTFont("TimesNewRoman", str(FONT_DIR / "times.ttf")))
pdfmetrics.registerFont(TTFont("TimesNewRoman-Bold", str(FONT_DIR / "timesbd.ttf")))
pdfmetrics.registerFont(TTFont("TimesNewRoman-Italic", str(FONT_DIR / "timesi.ttf")))
pdfmetrics.registerFont(TTFont("TimesNewRoman-BoldItalic", str(FONT_DIR / "timesbi.ttf")))
pdfmetrics.registerFontFamily(
    "TimesNewRoman", normal="TimesNewRoman", bold="TimesNewRoman-Bold",
    italic="TimesNewRoman-Italic", boldItalic="TimesNewRoman-BoldItalic",
)

styles = getSampleStyleSheet()
styles.add(ParagraphStyle(name="GuideTitle", parent=styles["Title"], fontName="TimesNewRoman-Bold", fontSize=14, leading=21, textColor=DEEP, alignment=TA_LEFT, spaceAfter=7, keepWithNext=True))
styles.add(ParagraphStyle(name="GuideSubtitle", parent=styles["Normal"], fontName="TimesNewRoman", fontSize=14, leading=21, textColor=GREEN, alignment=TA_JUSTIFY, spaceAfter=15))
styles.add(ParagraphStyle(name="GuideH1", parent=styles["Heading1"], fontName="TimesNewRoman-Bold", fontSize=16, leading=24, textColor=DEEP, alignment=TA_LEFT, spaceBefore=8, spaceAfter=9, keepWithNext=True))
styles.add(ParagraphStyle(name="GuideH2", parent=styles["Heading2"], fontName="TimesNewRoman-Bold", fontSize=14, leading=21, textColor=GREEN, alignment=TA_LEFT, spaceBefore=11, spaceAfter=6, keepWithNext=True))
styles.add(ParagraphStyle(name="GuideH3", parent=styles["Heading3"], fontName="TimesNewRoman-Bold", fontSize=14, leading=21, textColor=DEEP, alignment=TA_LEFT, spaceBefore=8, spaceAfter=4, keepWithNext=True))
styles.add(ParagraphStyle(name="GuideBody", parent=styles["BodyText"], fontName="TimesNewRoman", fontSize=12, leading=18, textColor=INK, alignment=TA_JUSTIFY, spaceAfter=7))
styles.add(ParagraphStyle(name="GuideBullet", parent=styles["BodyText"], fontName="TimesNewRoman", fontSize=12, leading=18, textColor=INK, alignment=TA_JUSTIFY, leftIndent=15, firstLineIndent=-9, spaceAfter=4))
styles.add(ParagraphStyle(name="GuideSmall", parent=styles["BodyText"], fontName="TimesNewRoman", fontSize=12, leading=18, textColor=MUTED, alignment=TA_JUSTIFY, spaceAfter=5))
styles.add(ParagraphStyle(name="GuideCode", parent=styles["Code"], fontName="TimesNewRoman", fontSize=12, leading=18, textColor=INK, alignment=TA_JUSTIFY, backColor=PAPER, borderColor=LINE, borderWidth=0.5, borderPadding=7, spaceBefore=3, spaceAfter=8))
styles.add(ParagraphStyle(name="TableHead", parent=styles["BodyText"], fontName="TimesNewRoman-Bold", fontSize=12, leading=18, textColor=WHITE, alignment=TA_JUSTIFY))
styles.add(ParagraphStyle(name="TableCell", parent=styles["BodyText"], fontName="TimesNewRoman", fontSize=12, leading=18, textColor=INK, alignment=TA_JUSTIFY))
styles.add(ParagraphStyle(name="Callout", parent=styles["BodyText"], fontName="TimesNewRoman", fontSize=12, leading=18, textColor=INK, alignment=TA_JUSTIFY, leftIndent=8, rightIndent=8, spaceBefore=5, spaceAfter=9, borderColor=GREEN, borderWidth=0.7, borderPadding=7, backColor=MINT))
styles.add(ParagraphStyle(name="FlowNode", parent=styles["BodyText"], fontName="TimesNewRoman-Bold", fontSize=12, leading=18, textColor=DEEP, alignment=TA_CENTER))
styles.add(ParagraphStyle(name="FlowArrow", parent=styles["BodyText"], fontName="TimesNewRoman-Bold", fontSize=12, leading=18, textColor=GREEN, alignment=TA_CENTER))

def inline(text: str) -> str:
    value = html.escape(text, quote=False)
    value = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", value)
    value = re.sub(r"`(.+?)`", r'<font name="TimesNewRoman">\1</font>', value)
    value = re.sub(r"\*(.+?)\*", r"<i>\1</i>", value)
    value = re.sub(r"\[(.+?)\]\((https?://[^)]+)\)", r"\1 (\2)", value)
    return value


def P(text: str, style: str = "GuideBody") -> Paragraph:
    return Paragraph(inline(text), styles[style])


def table_flow(lines: list[str]):
    parsed = []
    for line in lines:
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if cells and all(re.fullmatch(r":?-{3,}:?", cell.replace(" ", "")) for cell in cells):
            continue
        parsed.append(cells)
    if len(parsed) < 2:
        return []
    cols = max(map(len, parsed))
    parsed = [row + [""] * (cols - len(row)) for row in parsed]
    data = [[Paragraph(inline(x), styles["TableHead"]) for x in parsed[0]]]
    for row in parsed[1:]:
        data.append([Paragraph(inline(x), styles["TableCell"]) for x in row])
    if cols == 1:
        widths = [WIDTH]
    elif cols == 2:
        widths = [WIDTH * 0.34, WIDTH * 0.66]
    elif cols == 3:
        widths = [WIDTH * 0.24, WIDTH * 0.37, WIDTH * 0.39]
    else:
        widths = [WIDTH / cols] * cols
    t = Table(data, colWidths=widths, repeatRows=1, hAlign="LEFT")
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), DEEP),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [WHITE, PAPER]),
        ("GRID", (0, 0), (-1, -1), 0.4, LINE),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    return [t, Spacer(1, 6)]


def workflow_flow(lines: list[str]):
    definitions = {}
    for line in lines:
        for node, label in re.findall(r'\b([A-Z])\s*[\[\{]([^\]\}]+)[\]\}]', line):
            definitions[node] = label.strip().strip('"')
    ordered = [definitions[key] for key in "ABCDEFGH" if key in definitions]
    if len(ordered) < 8:
        return [P(" ".join(lines), "GuideCode")]
    story = [P("Workflow at a glance", "GuideH3")]
    node_width = (WIDTH - 3 * 17) / 4
    arrow_width = 17
    def card(label, shade):
        t = Table([[Paragraph(inline(label), styles["FlowNode"])]], colWidths=[node_width])
        t.setStyle(TableStyle([
            ("BACKGROUND", (0,0), (-1,-1), shade),
            ("BOX", (0,0), (-1,-1), 0.7, GREEN if shade == MINT else LINE),
            ("VALIGN", (0,0), (-1,-1), "MIDDLE"),
            ("LEFTPADDING", (0,0), (-1,-1), 4),
            ("RIGHTPADDING", (0,0), (-1,-1), 4),
            ("TOPPADDING", (0,0), (-1,-1), 7),
            ("BOTTOMPADDING", (0,0), (-1,-1), 7),
        ]))
        return t
    first = []
    for index, label in enumerate(ordered[:4]):
        if index:
            first.append(Paragraph("-&gt;", styles["FlowArrow"]))
        first.append(card(label, MINT if index in (0, 3) else PAPER))
    first_widths = [node_width if i % 2 == 0 else arrow_width for i in range(7)]
    row1 = Table([first], colWidths=first_widths, hAlign="LEFT")
    row1.setStyle(TableStyle([("VALIGN", (0,0), (-1,-1), "MIDDLE"), ("LEFTPADDING",(0,0),(-1,-1),0), ("RIGHTPADDING",(0,0),(-1,-1),0), ("TOPPADDING",(0,0),(-1,-1),2), ("BOTTOMPADDING",(0,0),(-1,-1),2)]))
    story.extend([row1, Spacer(1, 5), P("Continue at the right end of the next row, then follow the arrows back to the left.", "GuideSmall")])
    second = []
    reversed_nodes = list(reversed(ordered[4:8]))
    for index, label in enumerate(reversed_nodes):
        if index:
            second.append(Paragraph("&lt;-", styles["FlowArrow"]))
        second.append(card(label, MINT if index in (0, 3) else PAPER))
    row2 = Table([second], colWidths=first_widths, hAlign="LEFT")
    row2.setStyle(TableStyle([("VALIGN", (0,0), (-1,-1), "MIDDLE"), ("LEFTPADDING",(0,0),(-1,-1),0), ("RIGHTPADDING",(0,0),(-1,-1),0), ("TOPPADDING",(0,0),(-1,-1),2), ("BOTTOMPADDING",(0,0),(-1,-1),2)]))
    story.append(row2)
    return story


class GuideDoc(BaseDocTemplate):
    def __init__(self, filename):
        super().__init__(str(filename), pagesize=A4, leftMargin=LEFT, rightMargin=RIGHT, topMargin=TOP, bottomMargin=BOTTOM,
                         title="PocketPerks Operations Guide", author="PocketPerks")
        frame = Frame(LEFT, BOTTOM, WIDTH, PAGE_H - TOP - BOTTOM, id="normal", leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
        self.addPageTemplates([PageTemplate(id="guide", frames=frame, onPage=self.decorate)])

    def decorate(self, canvas, doc):
        canvas.saveState()
        canvas.setFillColor(DEEP)
        canvas.rect(0, PAGE_H - 12*mm, PAGE_W, 12*mm, fill=1, stroke=0)
        canvas.setFillColor(WHITE)
        canvas.setFont("TimesNewRoman-Bold", 9)
        canvas.drawString(LEFT, PAGE_H - 8*mm, "POCKETPERKS")
        canvas.setFont("TimesNewRoman", 8)
        canvas.drawRightString(PAGE_W - RIGHT, PAGE_H - 8*mm, "OPERATIONS GUIDE | REVIEW DRAFT")
        canvas.setStrokeColor(LINE)
        canvas.line(LEFT, 12*mm, PAGE_W - RIGHT, 12*mm)
        canvas.setFillColor(MUTED)
        canvas.setFont("TimesNewRoman", 8)
        canvas.drawString(LEFT, 8*mm, "Internal operating reference | 18 November 2026")
        canvas.drawRightString(PAGE_W - RIGHT, 8*mm, str(doc.page))
        canvas.restoreState()


def build_story(markdown: str):
    lines = markdown.splitlines()
    story = []
    i = 0
    title_seen = False
    while i < len(lines):
        line = lines[i].strip()
        if not line or line == "---":
            i += 1
            continue
        if line == "<!-- pagebreak -->":
            story.append(PageBreak())
            i += 1
            continue
        if line.startswith("```mermaid"):
            i += 1
            block = []
            while i < len(lines) and not lines[i].strip().startswith("```"):
                block.append(lines[i])
                i += 1
            i += 1
            story.extend(workflow_flow(block))
            story.append(Spacer(1, 8))
            continue
        if line.startswith("```"):
            i += 1
            block = []
            while i < len(lines) and not lines[i].strip().startswith("```"):
                block.append(lines[i])
                i += 1
            i += 1
            story.append(Paragraph("<br/>".join(html.escape(x, quote=False) for x in block), styles["GuideCode"]))
            continue
        if line.startswith("|"):
            block = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                block.append(lines[i].strip())
                i += 1
            story.extend(table_flow(block))
            continue
        if line.startswith("> "):
            block = []
            while i < len(lines) and lines[i].strip().startswith("> "):
                block.append(lines[i].strip()[2:])
                i += 1
            story.append(Paragraph(inline(" ".join(block)), styles["Callout"]))
            continue
        if line.startswith("# "):
            if title_seen:
                story.append(Paragraph(inline(line[2:]), styles["GuideH1"]))
            else:
                story.extend([Spacer(1, 38*mm), Paragraph(inline(line[2:]), styles["GuideTitle"]), Spacer(1, 4)])
                title_seen = True
            i += 1
            continue
        if line.startswith("## "):
            title = line[3:]
            # Give each major section a fresh start only if the previous page is already mostly full.
            story.append(Paragraph(inline(title), styles["GuideH1"]))
            i += 1
            continue
        if line.startswith("### "):
            story.append(Paragraph(inline(line[4:]), styles["GuideH2"]))
            i += 1
            continue
        if line.startswith("#### "):
            story.append(Paragraph(inline(line[5:]), styles["GuideH3"]))
            i += 1
            continue
        if line.startswith("- "):
            story.append(Paragraph("- " + inline(line[2:]), styles["GuideBullet"]))
            i += 1
            continue
        if re.match(r"\d+\. ", line):
            m = re.match(r"(\d+)\. (.*)", line)
            story.append(Paragraph(m.group(1) + ". " + inline(m.group(2)), styles["GuideBullet"]))
            i += 1
            continue
        block = [line]
        i += 1
        while i < len(lines):
            nxt = lines[i].strip()
            if not nxt or nxt.startswith(("#", "- ", "> ", "|", "```")) or re.match(r"\d+\. ", nxt):
                break
            block.append(nxt)
            i += 1
        story.append(P(" ".join(block)))
    return story


def main():
    source_text = SOURCE.read_text(encoding="utf-8-sig")
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    GuideDoc(OUTPUT).build(build_story(source_text))
    print(f"Created {OUTPUT} from {SOURCE}")


if __name__ == "__main__":
    main()
