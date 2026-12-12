"""Build the InferFlow final-presentation deck (16:9, python-pptx).

    python slides/build_deck.py            # writes slides/InferFlow_final.pptx

All numbers come from paper/inferflow.tex (and the serving measurements listed in
the task brief). Closed-loop replay results are not available yet and appear as
the individual contributions on the last slide.
The script runs a rough text-fit check and exits non-zero if any text box is
likely to overflow its bounds.
"""
import math
import os
import sys

from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Emu, Inches, Pt

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
FIG = os.path.join(ROOT, "figures")
OUT = os.path.join(HERE, "InferFlow_final.pptx")
REPO = "https://github.com/Pushkaltoocool/Advanced-Big-Data-Tools-Final-Assignment"

# ---------------------------------------------------------------- style
# Theme "Arrivals": InferFlow is an arrivals hall for LLM traffic. Token load lands every minute and
# GPU replicas must be cleared before it does. The slides borrow airport wayfinding: yellow/black
# pictogram signs (slides/art/make_art.py), split-flap tiles for the numbers that matter, panels cut
# like air-traffic flight strips, a radar scope for the forecast. Type: Bahnschrift (DIN-style signage).
# Status colours follow the dashboard: green = capacity / ours, amber = forecast / reactive, red = late.
INK = RGBColor(0x11, 0x13, 0x15)      # sign black, body text
MUTED = RGBColor(0x5F, 0x64, 0x6B)
ACCENT = RGBColor(0x1F, 0x9D, 0x6B)   # cleared / capacity green
ACCENT_LT = RGBColor(0xE1, 0xF2, 0xE9)
WARN = RGBColor(0xB8, 0x74, 0x08)     # amber for text on light backgrounds
WARN_LT = RGBColor(0xFF, 0xF0, 0xC7)
YELLOW = RGBColor(0xFF, 0xC4, 0x25)   # wayfinding yellow
RED = RGBColor(0xE0, 0x46, 0x2F)
BLUE = RGBColor(0x2F, 0x6F, 0xDE)
CARD = RGBColor(0xFF, 0xFF, 0xFF)     # flight strip
ROW_ALT = RGBColor(0xF6, 0xF4, 0xEF)
LINE = RGBColor(0xD6, 0xD2, 0xC8)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
PAPER = RGBColor(0xF1, 0xEF, 0xE9)    # hall floor (light slides)
BLACK = RGBColor(0x11, 0x13, 0x15)    # dark slides
BOARD = RGBColor(0x1E, 0x21, 0x25)    # split-flap tile
FLAP_GREEN = RGBColor(0x3D, 0xDC, 0x97)
DIM = RGBColor(0x9A, 0xA0, 0xA6)
SOFT = RGBColor(0xEC, 0xEA, 0xE4)
PLACEHOLDER = RGBColor(0xC0, 0x1C, 0x28)
FONT = "Bahnschrift"
LABEL = "Bahnschrift Condensed"
ART = os.path.join(HERE, "art", "png")

SW, SH = 13.333, 7.5
LM = 0.6                 # left margin
CW = SW - 2 * LM         # content width
TOP = 1.55               # content top

FIT_WARNINGS = []


# ---------------------------------------------------------------- text-fit check
def _est_height(paras, w_in):
    """Rough rendered height (in) of paragraphs in a box of width w_in (Bahnschrift)."""
    usable = max(w_in - 0.2, 0.1) * 72.0  # points, minus default insets
    h = 0.1
    for text, size in paras:
        cpl = max(int(usable / (size * 0.53)), 1)   # avg Bahnschrift glyph < 0.53 em
        lines = 0
        for seg in text.split("\n"):
            lines += max(1, math.ceil(len(seg) / cpl))
        h += lines * size * 1.2 / 72.0
    return h


def _check(where, paras, w, h):
    need = _est_height(paras, w)
    if need > h + 0.02:
        FIT_WARNINGS.append(f"{where}: needs ~{need:.2f}in, box {h:.2f}in")


# ---------------------------------------------------------------- primitives
def _run(p, text, size, bold=False, color=INK, italic=False, font=FONT):
    r = p.add_run()
    r.text = text
    f = r.font
    f.size = Pt(size)
    f.bold = bold
    f.italic = italic
    f.name = font
    f.color.rgb = PLACEHOLDER if "[[" in text else color
    return r


def text(slide, x, y, w, h, paras, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP, tag=""):
    """paras: list of dicts {t, size, bold, color, italic, space, bullet}."""
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.auto_size = None
    tf.vertical_anchor = anchor
    for side in ("margin_left", "margin_right"):
        setattr(tf, side, Inches(0.1))
    tf.margin_top = tf.margin_bottom = Inches(0.05)
    est = []
    for i, pd in enumerate(paras):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        if pd.get("space"):
            p.space_before = Pt(pd["space"])
        t = pd["t"]
        size = pd.get("size", 18)
        if pd.get("bullet"):
            _run(p, "■  ", size * 0.6, color=pd.get("bcolor", ACCENT))
            t_disp = t
        else:
            t_disp = t
        _run(p, t_disp, size, pd.get("bold", False), pd.get("color", INK), pd.get("italic", False),
             pd.get("font", FONT))
        est.append(((" " * 4 if pd.get("bullet") else "") + t, size))
        if pd.get("space"):
            est.append(("", pd["space"] * 0.6))
    _check(tag or f"text '{paras[0]['t'][:30]}'", est, w, h)
    return tb


def bullets(slide, x, y, w, h, items, size=20, gap=10, color=INK, tag=""):
    paras = [dict(t=it, size=size, bullet=True, color=color, space=(gap if i else 0))
             for i, it in enumerate(items)]
    return text(slide, x, y, w, h, paras, tag=tag)


def rect(slide, x, y, w, h, fill, line=None, shape=MSO_SHAPE.RECTANGLE):
    s = slide.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    s.fill.solid()
    s.fill.fore_color.rgb = fill
    if line is None:
        s.line.fill.background()
    else:
        s.line.color.rgb = line
        s.line.width = Pt(1)
    s.shadow.inherit = False
    if shape == MSO_SHAPE.ROUNDED_RECTANGLE:
        s.adjustments[0] = 0.08
    return s


def box(slide, x, y, w, h, head, body, fill=CARD, hcolor=ACCENT, hsize=17, bsize=14,
        line=None, align=PP_ALIGN.LEFT):
    """A flight strip: square panel, hairline rule, colour-coded bar on the left edge."""
    rect(slide, x, y, w, h, fill, line or LINE)
    rect(slide, x, y, 0.09, h, hcolor)
    paras = [dict(t=head, size=hsize, bold=True, color=INK if hcolor in (ACCENT, WARN) else hcolor)]
    for i, b in enumerate(body if isinstance(body, list) else [body]):
        paras.append(dict(t=b, size=bsize, color=INK, space=4))
    text(slide, x + 0.14, y + 0.08, w - 0.2, h - 0.16, paras, align=align, tag=f"box '{head[:25]}'")


def stat(slide, x, y, w, h, big, small, color=ACCENT, fill=None, bigsize=36, smallsize=14):
    """A split-flap tile: the number on a dark flap (split line through it), caption underneath."""
    flap_col = {ACCENT: FLAP_GREEN, WARN: YELLOW, RED: RGBColor(0xFF, 0x7A, 0x5C)}.get(color, WHITE)
    rect(slide, x, y, w, h, BOARD)
    fh = min(h * 0.58, bigsize / 72 * 1.55 + 0.12)
    rect(slide, x, y + 0.04 + fh / 2, w, 0.018, BLACK)          # the split, behind the number
    text(slide, x + 0.05, y + 0.04, w - 0.1, fh, [dict(t=big, size=bigsize, bold=True, color=flap_col)],
         align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE, tag=f"stat '{big}'")
    text(slide, x + 0.1, y + fh + 0.02, w - 0.2, h - fh - 0.06,
         [dict(t=small, size=smallsize, color=SOFT)], align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE,
         tag=f"stat caption '{big}'")


def arrow(slide, x1, y1, x2, y2, color=MUTED):
    c = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1),
                                   Inches(x2), Inches(y2))
    c.line.color.rgb = color
    c.line.width = Pt(2.25)
    ln = c.line._get_or_add_ln()
    tail = ln.makeelement("{http://schemas.openxmlformats.org/drawingml/2006/main}tailEnd",
                          {"type": "triangle", "w": "med", "len": "med"})
    ln.append(tail)
    return c


def image(slide, name, x, y, w, h, align="center", frame=True):
    """Insert figures/<name>.png scaled to fit inside the box, aspect preserved, on a white panel."""
    path = os.path.join(FIG, name + ".png")
    pic = slide.shapes.add_picture(path, Inches(x), Inches(y))
    iw, ih = pic.width, pic.height
    scale = min(Inches(w) / iw, Inches(h) / ih)
    pic.width, pic.height = int(iw * scale), int(ih * scale)
    dx = (Inches(w) - pic.width) // 2 if align == "center" else 0
    pic.left = Inches(x) + dx
    pic.top = Inches(y) + (Inches(h) - pic.height) // 2
    if frame:
        pad = Inches(0.06)
        card = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, pic.left - pad, pic.top - pad,
                                      pic.width + 2 * pad, pic.height + 2 * pad)
        card.adjustments[0] = 0.02
        card.fill.solid()
        card.fill.fore_color.rgb = WHITE
        card.line.color.rgb = LINE
        card.line.width = Pt(1)
        card.shadow.inherit = False
        tree = slide.shapes._spTree
        tree.remove(card._element)
        tree.insert(list(tree).index(pic._element), card._element)
    return pic


def art(slide, name, x, y, h=None, w=None):
    """Place a pictogram / sign / radar from slides/art/png (transparent PNG)."""
    path = os.path.join(ART, name + ".png")
    kw = {}
    if h is not None:
        kw["height"] = Inches(h)
    if w is not None:
        kw["width"] = Inches(w)
    return slide.shapes.add_picture(path, Inches(x), Inches(y), **kw)


def background(slide, dark=False):
    bg = slide.background.fill
    bg.solid()
    bg.fore_color.rgb = BLACK if dark else PAPER


def flap(slide, x, y, w, h, label, color=YELLOW, size=18, align=PP_ALIGN.LEFT):
    """One split-flap cell: dark tile, condensed caps, a hairline split across the middle."""
    rect(slide, x, y, w, h, BOARD)
    rect(slide, x, y + h / 2 - 0.008, w, 0.016, BLACK)          # the split, behind the characters
    text(slide, x + 0.02, y, w - 0.04, h, [dict(t=label, size=size, bold=True, color=color, font=LABEL)],
         align=align, anchor=MSO_ANCHOR.MIDDLE)


def label(slide, x, y, w, t, color=MUTED, size=12, align=PP_ALIGN.LEFT):
    """Condensed all-caps wayfinding label."""
    return text(slide, x, y - 0.03, w, 0.38, [dict(t=t.upper(), size=size, bold=True, color=color, font=LABEL)],
                align=align, anchor=MSO_ANCHOR.MIDDLE)


def table(slide, x, y, w, rows, col_w, size=13, row_h=0.34, header_fill=BLACK,
          bold_cells=(), hl_rows=(), align_first_left=True, hl_fill=ACCENT_LT):
    nr, nc = len(rows), len(rows[0])
    gt = slide.shapes.add_table(nr, nc, Inches(x), Inches(y), Inches(w), Inches(row_h * nr))
    tbl = gt.table
    tbl.first_row = True
    tot = sum(col_w)
    for j, cw in enumerate(col_w):
        tbl.columns[j].width = Inches(w * cw / tot)
    for i in range(nr):
        tbl.rows[i].height = Inches(row_h)
        for j in range(nc):
            cell = tbl.cell(i, j)
            cell.margin_left = cell.margin_right = Inches(0.06)
            cell.margin_top = cell.margin_bottom = Inches(0.02)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.fill.solid()
            if i == 0:
                cell.fill.fore_color.rgb = header_fill
            elif i in hl_rows:
                cell.fill.fore_color.rgb = hl_fill
            else:
                cell.fill.fore_color.rgb = WHITE if i % 2 else ROW_ALT
            tf = cell.text_frame
            tf.word_wrap = True
            p = tf.paragraphs[0]
            p.alignment = PP_ALIGN.LEFT if (j == 0 and align_first_left) else PP_ALIGN.CENTER
            val = str(rows[i][j])
            is_bold = i == 0 or (i, j) in bold_cells
            col = YELLOW if i == 0 else (ACCENT if (i, j) in bold_cells else INK)
            _run(p, val, size, bold=is_bold, color=col)
            cwi = w * col_w[j] / tot
            if _est_height([(val, size)], cwi + 0.08) > row_h + 0.05:
                FIT_WARNINGS.append(f"table cell '{val}' wraps (col {cwi:.2f}in)")
    return gt


# ---------------------------------------------------------------- slide frame
PARTS = {   # sector -> (label, pictogram)
    1: ("Sector 1 · Data at scale", "storage"),
    2: ("Sector 2 · Forecast → scaling", "radar"),
    3: ("Sector 3 · Scaling out", "server"),
    4: ("Sector 4 · Real GPUs", "gpu"),
    5: ("Wrap-up", "check"),
}


class Deck:
    def __init__(self):
        self.prs = Presentation()
        self.prs.slide_width = Inches(SW)
        self.prs.slide_height = Inches(SH)
        self.blank = self.prs.slide_layouts[6]
        self.n = 0
        self.part = None
        self.sections = []

    def counter(self, s):
        """Slide number as two split-flap digits, top right."""
        for k, ch in enumerate(f"{self.n:02d}"):
            flap(s, SW - 1.02 + k * 0.35, 0.18, 0.32, 0.44, ch, YELLOW, 20, PP_ALIGN.CENTER)

    def slide(self, title, notes, subtitle=None, dark=False):
        s = self.prs.slides.add_slide(self.blank)
        self.n += 1
        background(s, dark=dark)
        if self.part:
            name, picto = PARTS[self.part]
            art(s, f"sign_{picto}" if not dark else f"sign_dark_{picto}", LM - 0.1, 0.22, h=0.34)
            label(s, LM + 0.3, 0.23, 7.0, name, DIM if dark else MUTED)
        self.counter(s)
        text(s, LM - 0.1, 0.48, CW - 0.6, 0.9, [dict(t=title, size=24, bold=True, color=WHITE if dark else INK)],
             anchor=MSO_ANCHOR.MIDDLE, tag=f"title {self.n}")
        if subtitle:
            text(s, LM - 0.1, 1.25, CW, 0.3, [dict(t=subtitle, size=13, color=DIM if dark else MUTED)],
                 tag=f"subtitle {self.n}")
        rect(s, LM - 0.05, 7.08, CW + 0.1, 0.012, DIM if dark else LINE)
        label(s, LM - 0.1, 7.1, 8, "InferFlow  ·  Group 03  ·  Advanced Big Data Tools", DIM if dark else MUTED, 10)
        s.notes_slide.notes_text_frame.text = notes.strip()
        return s

    def dark(self, notes):
        s = self.prs.slides.add_slide(self.blank)
        self.n += 1
        background(s, dark=True)
        s.notes_slide.notes_text_frame.text = notes.strip()
        return s

    def section(self, part, title, sub, notes):
        """Sector divider: big wayfinding sign, title, and the radar scope."""
        self.part = part
        s = self.dark(notes)
        self.sections.append(self.n)
        self.counter(s)
        name, picto = PARTS[part]
        art(s, f"sign_{picto}", 0.9, 1.45, h=1.15)
        label(s, 0.85, 2.85, 6.0, name.split(" · ")[0], YELLOW, 16)
        text(s, 0.8, 3.2, 6.6, 2.15, [dict(t=title, size=40, bold=True, color=WHITE)], tag=f"section {part}")
        text(s, 0.8, 5.4, 6.4, 0.9, [dict(t=sub, size=17, color=DIM)], tag=f"section sub {part}")
        art(s, "radar_scope", 7.55, 0.95, h=5.6)
        return s


# ---------------------------------------------------------------- slides
def build():
    d = Deck()

    # 1 ── Title: an arrivals board -------------------------------------------------------
    s = d.dark("")
    d.counter(s)
    art(s, "sign_arrivals", 0.9, 0.95, h=0.75)
    label(s, 1.8, 1.15, 6.0, "Final presentation  ·  Group 03", YELLOW, 15)
    text(s, 0.8, 1.75, 7.0, 1.32, [dict(t="InferFlow", size=72, bold=True, color=WHITE)])
    text(s, 0.8, 3.1, 6.2, 1.3,
         [dict(t="Forecasting LLM token load with Spark to autoscale GPU replicas", size=24, color=SOFT)])
    text(s, 0.8, 4.65, 6.6, 1.6, [
        dict(t="Pushkal Vashist (202608447)  ·  Lee Si Jie Joden (202608439)", size=15, bold=True, color=SOFT),
        dict(t="Advanced Big Data Tools  ·  Woosong University  ·  Dr. Nadeem Iqbal", size=13,
             color=DIM, space=6),
        dict(t=REPO, size=11, color=YELLOW, space=8),
    ])
    bx, bw = 7.35, 5.4
    label(s, bx, 1.15, bw, "Arrivals  ·  token load  ·  AWS L4 replay", YELLOW, 15)
    widths = (1.05, 2.75, 1.5)
    rows = [("Min", "Flight", "Status", DIM),
            ("03", "Traffic spike", "Landing", YELLOW),
            ("02", "GPU 2 · hybrid", "Ready", FLAP_GREEN),
            ("05", "GPU 2 · reactive", "Late", RGBColor(0xFF, 0x7A, 0x5C)),
            ("60", "Late replies", "27 → 1", WHITE)]
    for r, (a, b, c, col) in enumerate(rows):
        y = 1.65 + r * 0.72
        x = bx
        for k, (val, w) in enumerate(zip((a, b, c), widths)):
            if r == 0:
                label(s, x, y + 0.2, w, val, DIM, 12)
            else:
                flap(s, x, y, w - 0.06, 0.6, val.upper(), col if k == 2 else SOFT, 19)
            x += w
    label(s, bx, 5.4, bw, "Reactive scaling asks when the load is already here.", DIM, 13)
    label(s, bx, 5.75, bw, "InferFlow asks one cold start before it lands.", YELLOW, 13)
    s.notes_slide.notes_text_frame.text = (
        "Good morning. We are Group 03, Pushkal Vashist and Lee Si Jie Joden. Our project is InferFlow: "
        "we use Spark on AWS EMR to forecast the token load of large language model services, and use "
        "those forecasts to decide how many GPU replicas to run. We will cover the research gap, the "
        "distributed pipeline, forecasting results, the EMR scaling study, real GPU serving, and our main "
        "finding: a more accurate forecast does not automatically give a better autoscaler. Everything is "
        "reproducible from the repository linked here.")

    # 2 ── Problem + research gap ----------------------------------------------
    s = d.slide(
        "A GPU replica is always one cold start late — and no public study tests what the forecast does to autoscaling",
        """
Two properties make LLM serving harder to autoscale than a normal web service. First, a request's work is
its prompt and output tokens, so GPU demand follows token load, not request count. Second, a new replica
must start a server and load gigabytes of weights before it can serve; on our GPUs vLLM takes about 69
seconds. A reactive autoscaler sizes the fleet from current load, so it is always one cold start late.
Scaling has to act on a forecast.
The gap: published LLM autoscalers either react to observed token load or forecast inside a proprietary
platform. We found no public study that compares distributed big-data learners with a deep sequence model
on public token traces under a leakage-free split, that asks what the forecast's loss function does to
autoscaling, or that reports what such a pipeline costs at scale. InferFlow addresses all three.
""", subtitle="Problem (left) and research gap (right)")
    box(s, LM, TOP + 0.15, 5.6, 5.0, "The problem", [
        "GPU demand follows tokens (prefill + decode), not request count.",
        "A new replica needs a cold start: process start + weight loading (vLLM on our GPU: ~69 s).",
        "Reactive scaling sizes the fleet from current load → always one cold start late.",
        "⇒ Autoscaling must act on a forecast ≥ one cold start ahead.",
    ], hsize=20, bsize=17)
    box(s, LM + 5.9, TOP + 0.15, 6.2, 5.0, "Research gap: no public study that…", [
        "① compares distributed big-data learners (Spark MLlib) with a deep sequence model on public LLM token traces under a leakage-free split;",
        "② examines what the forecast's loss function does to the autoscaling outcome;",
        "③ reports what such a pipeline costs to run at scale.",
        "Prior work: reactive token-aware scaling, or forecasting inside proprietary platforms.",
    ], fill=ACCENT_LT, hsize=20, bsize=17)
    art(s, "picto_clock", LM + 4.55, TOP + 3.85, h=1.05)
    art(s, "picto_radar", LM + 10.75, TOP + 3.85, h=1.05)

    # ── Part 1 ──────────────────────────────────────────────────────────────────────
    d.section(1, "From 54.7M requests to token-load series",
              "Spark ETL on S3 and EMR, a leakage-free split, and a distributed LSTM",
              "Part one: how we turn the raw public traces into training data at scale.")

    # 3 ── Pipeline + data -------------------------------------------------------
    s = d.slide(
        "One PySpark pipeline turns 54.7M public LLM requests into token-load series",
        """
The raw traces are BurstGPT and the Azure LLM Inference 2024 traces, 54.7 million requests, stored
unchanged in S3. One PySpark script runs both on a laptop and on EMR. Step one unifies both trace families
to one schema and verifies row counts. Step two buckets requests into 60-second intervals and zero-fills
empty minutes, so a lag of k really means k minutes. Step three builds 41 token-aware features: lags,
rolling statistics, time of day, and the load one day earlier; plus 16 request-only features for an
ablation. MLlib models train directly on the DataFrames, and the LSTM path leaves Spark through Parquet.
All data-parallel work is DataFrames, which Catalyst compiles into RDD stages across executors.
""")
    steps = [
        ("Amazon S3", "raw CSV traces\n54.7M requests"),
        ("Spark ETL", "unified schema\nrow counts verified"),
        ("Aggregate", "60 s buckets\nzero-filled grid"),
        ("Features", "41 token-aware\n(16 request-only)"),
        ("Models", "MLlib LR/RF/GBT\nLSTM via Parquet"),
        ("Autoscaler", "simulator +\nGPU replay"),
    ]
    bw, gap, y0 = 1.72, 0.36, TOP + 0.1
    for i, (h, b) in enumerate(steps):
        x = LM + i * (bw + gap)
        box(s, x, y0, bw, 1.5, h, b.split("\n"), fill=ACCENT_LT if i in (1, 2, 3, 4) else CARD,
            hsize=16, bsize=13, align=PP_ALIGN.CENTER)
        if i < len(steps) - 1:
            arrow(s, x + bw + 0.03, y0 + 0.72, x + bw + gap - 0.03, y0 + 0.72)
    text(s, LM, y0 + 1.5, CW, 0.4, [dict(
        t="Same script: laptop local[8]  ↔  AWS EMR. All data-parallel work = Spark DataFrames (Catalyst → RDD stages).",
        size=14, color=MUTED, italic=True)], align=PP_ALIGN.CENTER)
    table(s, LM, 3.75, 7.6, [
        ["Trace", "Series", "Requests", "Span"],
        ["BurstGPT v2, files 1–2", "burstgpt", "5,288,173", "121 days"],
        ["BurstGPT v2, file 3", "burstgpt_late", "5,344,021", "d. 225–335"],
        ["Azure LLM 2024, code", "azure_code", "16,803,695", "1 week"],
        ["Azure LLM 2024, conv.", "azure_conv", "27,303,999", "1 week"],
        ["Total", "", "54,739,888", ""],
    ], [2.6, 1.6, 1.5, 1.3], size=14, row_h=0.42, hl_rows=(5,), bold_cells={(5, 2)})
    stat(s, LM + 7.9, 3.75, 4.2, 1.2, "54.7M", "public LLM requests (2 trace families)", bigsize=32, smallsize=13)
    stat(s, LM + 7.9, 5.1, 4.2, 1.2, "194,400", "per-minute buckets from 49.4M requests",
         bigsize=32, smallsize=13)

    # 4 ── Split + baselines -----------------------------------------------------
    s = d.slide(
        "A strictly chronological 70/15/15 split keeps the test window unseen",
        """
To avoid leakage we split each series strictly by time: 70 percent of minutes for training, 15 for
validation, the last 15 for testing. Every feature looks backwards only. The target is the token load h
minutes ahead, where h equals the cold start: three minutes in the main experiments, six as a sensitivity check.
We compare five families. Persistence copies the current minute, exactly what a reactive autoscaler
assumes. Seasonal naive uses the same minute one day earlier. Three Spark MLlib models, linear regression,
random forest and gradient-boosted trees, each with a raw and a log target, plus a request-only GBT
ablation. And a two-layer PyTorch LSTM with a 30-minute look-back. One caveat: BurstGPT's test window is a
regime shift, about 3 thousand tokens per minute versus 15 thousand in training.
""")
    y0 = TOP + 0.2
    segs = [(0.70, "Train 70%", ACCENT), (0.15, "Val 15%", RGBColor(0x5B, 0xA4, 0xBC)),
            (0.15, "Test 15%", WARN)]
    x = LM
    for frac, lab, col in segs:
        wseg = CW * frac
        r = rect(s, x, y0, wseg - 0.04, 0.75, col)
        text(s, x, y0, wseg - 0.04, 0.75, [dict(t=lab, size=20, bold=True, color=WHITE)],
             align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
        x += wseg
    arrow(s, LM, y0 + 1.0, LM + CW, y0 + 1.0, color=INK)
    text(s, LM, y0 + 1.05, CW, 0.6, [dict(
        t="time →   split per series by timestamp · features look backwards only · target = tokens at t + h (h = 3 min; 6 min check)",
        size=14, color=MUTED)])
    cols = [
        ("Persistence", "ŷ(t+h) = y(t)\nwhat reactive scaling assumes"),
        ("Seasonal naive", "ŷ(t+h) = y(t+h−1440)\nsame minute, one day earlier"),
        ("Spark MLlib", "LR · RF (60 trees) · GBT (60 rounds)\nraw + log1p target; request-only GBT ablation"),
        ("PyTorch LSTM", "2 layers × 64, 30-min look-back\n53,825 params; MSE or pinball q0.9"),
    ]
    bw = (CW - 3 * 0.25) / 4
    for i, (h, b) in enumerate(cols):
        box(s, LM + i * (bw + 0.25), y0 + 1.75, bw, 2.45, h, b.split("\n"), hsize=19, bsize=15,
            fill=CARD if i < 2 else ACCENT_LT)
    text(s, LM, y0 + 4.35, CW, 0.45, [dict(
        t="Baselines (grey) vs. learned models (green bar). Metrics: MAE, RMSE, coverage, spike under-prediction.",
        size=14, color=MUTED, italic=True)])

    # 5 ── Distributed LSTM --------------------------------------------------------
    s = d.slide(
        "Spark builds the LSTM sequences; TorchDistributor trains them with PyTorch DDP",
        """
PyTorch is an external library, so Spark prepares its input and the two systems meet at a Parquet
boundary. Spark builds one DataFrame row per training sequence: lag and lead window functions produce the
30-step look-back and the label. One aggregation computes mean and standard deviation on the training split
only, and the normalised rows are written as Parquet shards partitioned by split. Then TorchDistributor
starts N PyTorch processes, in Spark barrier mode on a cluster. Each rank reads its own shards, wraps the
LSTM in DistributedDataParallel, and gradients are all-reduced with gloo; the learning rate is scaled by the
square root of N. On our Windows laptop torchrun does not work, so we launched the same training function
with torch multiprocessing spawn; on Linux and EMR it runs under TorchDistributor.
""")
    steps = [
        ("Spark DataFrame", "lag / lead window functions → 30-step look-back + label"),
        ("Train-only stats", "one aggregation: mean & std on the training split"),
        ("Parquet shards", "normalised rows, partitioned by split"),
        ("TorchDistributor", "starts N processes (Spark barrier mode on a cluster)"),
        ("PyTorch DDP", "each rank reads its shards; gloo all-reduce; lr × √N"),
    ]
    gap, y0 = 0.35, TOP + 0.2
    bw = (CW - 4 * gap) / 5
    for i, (h, b) in enumerate(steps):
        x = LM + i * (bw + gap)
        box(s, x, y0, bw, 2.1, h, b, fill=ACCENT_LT if i < 3 else WARN_LT,
            hcolor=ACCENT if i < 3 else WARN, hsize=15, bsize=14, align=PP_ALIGN.CENTER)
        if i < len(steps) - 1:
            arrow(s, x + bw + 0.04, y0 + 1.05, x + bw + gap - 0.04, y0 + 1.05)
    text(s, LM, y0 + 2.2, 3 * bw + 2 * gap, 0.4, [dict(t="SPARK (data-parallel)", size=14, bold=True,
                                                         color=ACCENT)], align=PP_ALIGN.CENTER)
    text(s, LM + 3 * (bw + gap), y0 + 2.2, 2 * bw + gap, 0.4,
         [dict(t="PYTORCH (external library)", size=14, bold=True, color=WARN)], align=PP_ALIGN.CENTER)
    box(s, LM, y0 + 2.85, 6.0, 2.1, "Model", [
        "2-layer LSTM, 64 hidden, dropout 0.1, 64–32–1 head (53,825 params)",
        "Inputs: log1p tokens, requests, input/output tokens, time of day",
        "AdamW, lr 2×10⁻³, 30 epochs, best validation epoch kept",
    ], hsize=18, bsize=14)
    box(s, LM + 6.3, y0 + 2.85, 5.8, 2.1, "Where it ran", [
        "Laptop (Windows): ranks via torch.multiprocessing.spawn — torchrun unsupported on Windows PyTorch",
        "Same training function under TorchDistributor on Linux / EMR",
        "Spark sequence preparation: 37.2 s",
    ], hsize=18, bsize=14)

    # ── Part 2 ──────────────────────────────────────────────────────────────────────
    d.section(2, "Forecasts that make good scaling decisions",
              "Accuracy tables, spike misses, and the quantile + hybrid fix",
              "Part two: which forecast is best, and the more important question, which one scales best.")

    # 6 ── MAE / RMSE table ----------------------------------------------------
    s = d.slide(
        "No single model wins on MAE — RF, LR and the LSTM trade places across traces",
        """
This is test MAE over RMSE at a three-minute horizon: BurstGPT in tokens per minute, Azure in thousands.
MLlib numbers come from the four-worker EMR run, the LSTM from the laptop. No single model wins everywhere.
On BurstGPT the log-target random forest has the lowest MAE, 2,365 versus 2,800 for persistence, with the
mean LSTM second at 2,441. On Azure code, RF, LR and the LSTM are within 1.2 percent of each other, about 16
percent below persistence. On Azure conversation only log-target linear regression beats persistence.
Token-aware features matter: GBT with them has 21, 1.4 and 60 percent lower MAE than the request-only
ablation. And note the last row: the quantile LSTM's MAE is much higher on purpose.
""", subtitle="Test MAE / RMSE, h = 3 min. BurstGPT in tokens/min; Azure in 10³ tokens/min. Best MAE per trace highlighted.")
    rows = [
        ["Model", "BurstGPT", "Azure code", "Azure conv."],
        ["Persistence", "2,800 / 11,595", "553.4 / 782.9", "259.4 / 329.0"],
        ["Seasonal naive", "4,155 / 13,569", "723.8 / 1,018.0", "1,698.3 / 1,973.4"],
        ["MLlib LR", "3,331 / 10,994", "465.5 / 649.4", "280.0 / 351.4"],
        ["MLlib RF", "3,434 / 11,260", "460.7 / 648.6", "489.7 / 599.4"],
        ["MLlib GBT", "3,420 / 11,726", "591.1 / 837.7", "616.2 / 729.7"],
        ["GBT, request-only", "4,333 / 13,646", "599.5 / 844.7", "1,559.9 / 1,926.0"],
        ["LR, log target", "2,955 / 14,839", "598.4 / 855.4", "236.6 / 298.7"],
        ["RF, log target", "2,365 / 9,674", "468.6 / 659.8", "470.4 / 579.5"],
        ["GBT, log target", "2,559 / 14,665", "550.6 / 781.3", "420.0 / 524.8"],
        ["LSTM (MSE)", "2,441 / 10,261", "466.0 / 647.9", "339.8 / 413.2"],
        ["LSTM q0.9 (pinball)", "4,857 / 13,798", "888.0 / 1,161.3", "553.8 / 635.3"],
    ]
    table(s, LM, TOP + 0.25, 8.4, rows, [2.3, 2.0, 2.0, 2.1], size=14, row_h=0.405,
          bold_cells={(8, 1), (4, 2), (7, 3)}, hl_rows=(10,))
    bullets(s, LM + 8.7, TOP + 0.25, 3.4, 4.9, [
        "BurstGPT: RF-log best (2,365); LSTM 2nd (2,441)",
        "Azure code: RF, LR, LSTM within 1.2%, ~16% below persistence",
        "Azure conv.: only LR-log beats persistence",
        "Token-aware features: GBT MAE −21.1% / −1.4% / −60.5% vs request-only",
    ], size=16, gap=12)

    # 7 ── Mean forecasts under-predict spikes -----------------------------------
    s = d.slide(
        "Mean forecasts track the level but miss the spikes an autoscaler must cover",
        """
This is the Azure code test window: actual token load in dark, the mean LSTM forecast, and the
0.9-quantile LSTM forecast. The mean LSTM follows the level well, which is why its MAE is competitive. But a
model trained on squared or absolute error estimates the conditional mean or median, so it under-predicts
about half the minutes and most spikes. Its coverage, the share of minutes where the forecast is at least
the actual load, is only 49.2 percent, and it under-predicts 70.3 percent of spike minutes. On BurstGPT
every MLlib model under-predicts at least 94.7 percent of spike minutes. The quantile LSTM covers 91.4
percent of minutes and misses only 15.2 percent of spikes. The shaded hour is the window we later replay
on real GPUs.
""")
    image(s, "forecast_q90", LM, TOP, 8.6, 5.3)
    stat(s, LM + 8.85, TOP + 0.1, 3.25, 1.55, "49.2%", "coverage of the mean LSTM (Azure code)",
         color=WARN)
    stat(s, LM + 8.85, TOP + 1.8, 3.25, 1.55, "70.3%", "of spike minutes under-predicted by the mean LSTM",
         color=WARN)
    stat(s, LM + 8.85, TOP + 3.5, 3.25, 1.55, "15.2%", "spike minutes missed by the q0.9 LSTM (coverage 91.4%)")

    # 8 ── Lower MAE != better autoscaling (native chart) -------------------------
    s = d.slide(
        "Lower MAE did not give better autoscaling: the best-MAE model gives the worst SLO",
        """
These under-predictions decide the autoscaling outcome. We simulate BurstGPT with 20 thousand tokens per
minute per replica. Reactive scaling meets the SLO in 97.7 percent of minutes. Every autoscaler driven by a
mean forecast does worse: the LSTM 95.6, log-target GBT 95.5, log-target LR 96.0, and the log-target random
forest only 93.9 percent. That random forest has the best MAE on this trace. So the forecast that wins the
accuracy table produces the worst autoscaler. That is our central observation: for capacity planning, being
right on average is the wrong objective, because a miss is asymmetric. Running short for a minute builds a
queue; a little extra capacity is cheap.
""", subtitle="BurstGPT simulation, 20k tokens/min per replica: SLO attainment (% of minutes)")
    cd = CategoryChartData()
    cats = ["Reactive", "LSTM mean", "GBT (log)", "LR (log)", "RF (log)\nbest MAE"]
    vals = [97.7, 95.6, 95.5, 96.0, 93.9]
    cd.categories = cats
    cd.add_series("SLO attainment (%)", vals)
    gf = s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(LM), Inches(TOP + 0.3),
                            Inches(8.0), Inches(5.0), cd)
    ch = gf.chart
    ch.has_legend = False
    ch.font.size = Pt(14)
    ch.font.name = FONT
    va = ch.value_axis
    va.minimum_scale, va.maximum_scale, va.major_unit = 92, 99, 1
    va.has_major_gridlines = True
    va.major_gridlines.format.line.color.rgb = LINE
    va.tick_labels.font.size = Pt(13)
    va.tick_labels.font.color.rgb = MUTED
    ch.category_axis.tick_labels.font.size = Pt(14)
    plot = ch.plots[0]
    plot.gap_width = 70
    plot.has_data_labels = True
    dl = plot.data_labels
    dl.number_format = '0.0"%"'
    dl.number_format_is_linked = False
    dl.position = XL_LABEL_POSITION.OUTSIDE_END
    dl.font.size = Pt(16)
    dl.font.bold = True
    ser = plot.series[0]
    for i in range(len(vals)):
        pt = ser.points[i]
        pt.format.fill.solid()
        pt.format.fill.fore_color.rgb = ACCENT if i == 0 else WARN
    stat(s, LM + 8.4, TOP + 0.4, 3.7, 1.9, "−2.1 pp", "LSTM-mean autoscaler vs reactive (95.6 vs 97.7%)",
         color=WARN)
    stat(s, LM + 8.4, TOP + 2.55, 3.7, 1.9, "2,365", "RF-log: best BurstGPT MAE → worst SLO (93.9%)",
         color=WARN)
    text(s, LM + 8.4, TOP + 4.6, 3.7, 0.8, [dict(
        t="Under-provisioning is asymmetric: a short minute builds a queue.", size=14, italic=True,
        color=MUTED)])

    # 9 ── The fix: quantile + hybrid ------------------------------------------------
    s = d.slide(
        "The fix: forecast the 0.9 quantile, then never scale below the reactive rule",
        """
Our fix has two parts. First, we train the same LSTM with the pinball loss for tau equals 0.9, whose
minimiser is the conditional 0.9 quantile. Because quantiles commute with strictly increasing transforms, we
can apply the loss in the log-standardised space and invert it back to tokens per minute. Second, the hybrid
policy takes the maximum of the reactive replica count and the quantile-based count. We compare five
policies: reactive with 20 percent headroom, LSTM mean with the same headroom, q0.9 without extra headroom,
the hybrid, and an oracle that knows the future. Because the hybrid always has at least as many replicas as
reactive, by induction on the queue its backlog is never larger. It cannot miss a minute that reactive
meets; the forecast can only add capacity early.
""")
    box(s, LM, TOP + 0.15, 5.7, 2.35, "① Pinball loss, τ = 0.9", [
        "ℓτ(z, ẑ) = max(τ(z−ẑ), (τ−1)(z−ẑ))",
        "Minimiser = conditional 0.9-quantile; quantiles commute with log1p + standardisation.",
    ], fill=ACCENT_LT, hsize=20, bsize=16)
    box(s, LM, TOP + 2.75, 5.7, 2.5, "② Hybrid policy", [
        "r_hyb = max( r_react , ⌈ q̂0.9 / c ⌉ )",
        "r_hyb ≥ r_react every minute ⇒ backlog B_hyb ≤ B_react (induction on the queue).",
        "Never below reactive — the forecast can only add capacity early.",
    ], fill=WARN_LT, hcolor=WARN, hsize=20, bsize=16)
    table(s, LM + 6.0, TOP + 0.15, 6.1, [
        ["Policy", "Replicas for minute t + h"],
        ["Reactive", "⌈ 1.2 · y(t) / c ⌉"],
        ["LSTM mean", "⌈ 1.2 · ŷ(t+h) / c ⌉"],
        ["LSTM q0.9", "⌈ q̂0.9(t+h) / c ⌉  (no extra headroom)"],
        ["Hybrid", "max(reactive, q0.9)"],
        ["Oracle", "⌈ y(t+h) / c ⌉  (knows the future)"],
    ], [1.6, 4.5], size=15, row_h=0.5, hl_rows=(4,))
    text(s, LM + 6.0, TOP + 3.3, 6.1, 1.9, [
        dict(t="Simulator: fluid queue", size=16, bold=True, color=ACCENT),
        dict(t="B(t) = max(0, B(t−1) + y(t) − r(t)·c);  minute meets SLO if B(t) = 0.", size=15,
             space=4),
        dict(t="Trace scaled so the test-window peak needs 12 replicas; cost = replica-hours.", size=15,
             space=4),
    ])

    # 10 ── Simulation results --------------------------------------------------------
    s = d.slide(
        "The hybrid beats reactive on all three traces; the quantile q sets the price of the SLO",
        """
Each panel plots SLO attainment against cost relative to reactive scaling, the black diamond. The hybrid at
q 0.9 improves on reactive on every trace: plus 0.47 points on BurstGPT, 2.16 on Azure code and 0.93 on Azure
conversation, for a few percent more replica-hours. We also swept the quantile from 0.5 to 0.99. Each trace
gives a monotone frontier: the higher the quantile, the higher the SLO and the cost, so q is the knob that
prices the SLO. Picking q on the first half of the test data chose 0.5 on two traces, and that failed on the
second half: under drift, a fixed high quantile with the reactive floor is the safer choice.
""")
    image(s, "quantile_sweep", LM, TOP - 0.05, CW, 3.55)
    cards = [("+0.47 pp", "BurstGPT: 98.16 vs 97.68%, +4.8% replica-h"),
             ("+2.16 pp", "Azure code: 99.61 vs 97.45%, +1.6% replica-h"),
             ("+0.93 pp", "Azure conv.: 99.46 vs 98.53%, +2.6% replica-h")]
    cwid = (CW - 2 * 0.3) / 3
    for i, (b, sm) in enumerate(cards):
        stat(s, LM + i * (cwid + 0.3), TOP + 3.55, cwid, 1.3, b, sm, bigsize=28, smallsize=13)
    text(s, LM, TOP + 4.9, CW, 0.45, [dict(
        t="Higher q: higher SLO and cost. Tuning q on drifting data failed; keep a fixed high q.",
        size=14, color=MUTED, italic=True)], align=PP_ALIGN.CENTER)

    # 11 ── Robustness: 248 windows + horizon ------------------------------------------
    s = d.slide(
        "Hybrid was never below reactive in 248 one-hour windows, and the gap grows at h = 6",
        """
Is that one lucky window? We split the Azure code test set into 248 one-hour windows. In none was the
hybrid worse than reactive, and it was better by 1.06 points on average. The chart shows horizon
sensitivity. With a six-minute horizon, standing for a slower cold start, reactive drops from 97.5 to 96.0
percent, while the hybrid still reaches 98.8: a gap of 2.78 points for 1.7 percent more replica-hours. The
longer the cold start, the more a forecast is worth. The oracle shows what is left: 100 percent SLO with
112.5 replica-hours instead of 134.1. Better forecasts could still cut cost, but the hybrid already gives
the safety property.
""", subtitle="Azure code test set")
    image(s, "horizon", LM, TOP + 0.15, 6.4, 5.2)
    stat(s, LM + 6.7, TOP + 0.2, 5.4, 1.5, "248 / 248", "one-hour windows with hybrid ≥ reactive (mean +1.06 pp)")
    stat(s, LM + 6.7, TOP + 1.9, 5.4, 1.5, "+2.78 pp", "at h = 6 min: 98.76 vs 95.98% for +1.7% replica-hours")
    stat(s, LM + 6.7, TOP + 3.6, 5.4, 1.5, "112.5 vs 134.1", "oracle vs hybrid replica-hours at 100% SLO → headroom left",
         color=MUTED, fill=CARD, bigsize=30)

    # ── Part 3 ──────────────────────────────────────────────────────────────────────
    d.section(3, "Scaling out: Spark on EMR, PyTorch DDP",
              "Speedup, what the Spark UI shows, and three platforms",
              "Part three: how the pipeline and the training scale with more machines, and what that costs.")

    # 12 ── EMR scaling ---------------------------------------------------------------
    s = d.slide(
        "Spark scales out on EMR: near-linear ETL, 3.1× to 18.9× end-to-end speedup at 6 workers",
        """
Now the big-data side. We ran on EMR 7.12 in Seoul with one to six m5.xlarge workers, over all 54.7
million requests; at three and six workers we ran each task three times. Two tasks: a per-request model
predicting each request's output tokens, about 38 million training rows, and a per-second series with 21.2
million buckets. ETL throughput grows almost linearly, to 1.53 million rows per second on six workers. The
per-second task reaches 3.09 times at six workers, an efficiency of 0.52; its aggregation stage scales least.
The per-request task is superlinear: 10.4 times at three workers and 18.9 at six. Bigger clusters were not
more expensive: at on-demand prices the per-request run costs 2.45 dollars on one worker and 45 cents on six,
because it finishes nineteen times sooner. Repeats vary by under 5 percent at three workers and 0.5 at six.
""", subtitle="EMR 7.12 · Spark 3.5.6 · m5.xlarge (2 × 2-core, 4.5 GB executors) · 54.7M requests · p = 3, 6: 3 runs each")
    image(s, "emr_scaling", LM, TOP + 0.15, CW, 2.95)
    table(s, LM, TOP + 3.2, CW, [
        ["Workers p", "Per-request T (s)", "S", "E = S/p", "Cost (USD)", "Per-second T (s)", "S", "E = S/p", "Cost (USD)"],
        ["1", "15,510", "1.00", "1.00", "2.45", "2,537", "1.00", "1.00", "0.40"],
        ["3", "1,496", "10.37", "3.46", "0.47", "1,203", "2.11", "0.70", "0.38"],
        ["4", "1,129", "13.73", "3.43", "0.45", "960", "2.64", "0.66", "0.38"],
        ["5", "960", "16.15", "3.23", "0.46", "863", "2.94", "0.59", "0.41"],
        ["6", "819", "18.95", "3.16", "0.45", "821", "3.09", "0.52", "0.45"],
    ], [1.0, 1.7, 0.9, 1.0, 1.1, 1.7, 0.9, 1.0, 1.1], size=13, row_h=0.3, bold_cells={(5, 2), (5, 6)})
    text(s, LM, TOP + 5.1, CW, 0.35, [dict(
        t="Cost = (p+1) × T × 0.284 USD/h · 3 runs: p = 3 per-request 1,484 ± 58 s, p = 6 823 ± 4 s · 1.53M rows/s ETL",
        size=12, color=MUTED, italic=True)])

    # 12b ── Spark UI evidence -------------------------------------------------------------
    s = d.slide(
        "Spark UI shows why: on one worker the job does 4.3× more work, spilling and collecting garbage",
        """
To explain the superlinear speedup we pulled every run's metrics from EMR's persistent Spark History
Server, plus CloudWatch CPU. On the left, total executor time for the per-request task: 57 thousand seconds
on one worker against about 13 thousand on three to six. A quarter of the one-worker task time is garbage
collection, and it needs 3.7 times the CPU time, consistent with cached partitions being evicted and
recomputed during GBT's many passes. On the right, the Spark UI stage that caches the 38 million training
rows on one worker: 5.1 gigabytes spilled from memory and 2 to disk. From five workers on there is no
spill. So the superlinear speedup is memory pressure on one worker, not better parallelism. The per-second
task's total work is constant, so its sub-linear efficiency comes from serial driver-side work.
""", subtitle="Per-request task · metrics from EMR persistent Spark History Server + CloudWatch · all runs")
    image(s, "emr_resources", LM, TOP + 0.1, 5.6, 4.1)
    pic = s.shapes.add_picture(os.path.join(ROOT, "figures", "evidence", "sparkui_req_w1_stages_stage_id_24_attempt_0.png"),
                               Inches(LM + 5.9), Inches(TOP + 0.1))
    pic.crop_right, pic.crop_bottom = 0.6, 0.735
    pic.width, pic.height = Inches(6.2), int(Inches(6.2) * (1200 * 0.265) / (1600 * 0.4))
    text(s, LM + 5.9, TOP + 0.15 + pic.height / 914400, 6.2, 0.35, [dict(
        t="Spark UI, 1 worker, stage 24 (cache 38M training rows)", size=12, color=MUTED, italic=True)])
    table(s, LM, TOP + 4.35, CW, [
        ["Workers", "1", "3", "4", "5", "6"],
        ["Executor work (ks)", "57.2", "13.3", "13.4", "13.2", "12.9"],
        ["GC share / disk spill", "25% / 2.5 GB", "15% / 2.5 GB", "12% / 0.2 GB", "11% / 0", "11% / 0"],
    ], [2.4, 1.6, 1.6, 1.6, 1.6, 1.6], size=13, row_h=0.32, bold_cells={(1, 1), (2, 1)})

    # 13 ── DDP --------------------------------------------------------------------------
    s = d.slide(
        "Data-parallel LSTM training is 1.62× faster at 4 processes with unchanged accuracy",
        """
This is the distributed LSTM on Azure code with one, two and four DDP processes. Training time falls from 63.8 to
53.2 to 39.3 seconds, 1.62 times faster at four processes. More importantly, test MAE stays between 455 and
453 thousand tokens per minute, under 0.6 percent change, and RMSE stays flat, so data-parallel training
preserves quality. The speedup is sub-linear for two reasons: the model is small, about 54 thousand
parameters, so all-reduce is a large share of each step, and on the laptop all ranks share one eight-thread
CPU. On a cluster with one rank per node, compute would not be shared.
""", subtitle="Azure code · laptop (i7-1185G7, 8 threads) · gloo backend")
    image(s, "ddp_scaling", LM, TOP + 0.15, 6.4, 5.2)
    table(s, LM + 6.7, TOP + 0.3, 5.4, [
        ["Procs", "Train (s)", "Speedup", "MAE (10³)", "RMSE (10³)"],
        ["1", "63.8", "1.00", "455.2", "643.7"],
        ["2", "53.2", "1.20", "453.1", "634.7"],
        ["4", "39.3", "1.62", "452.9", "636.3"],
    ], [0.8, 1.1, 1.1, 1.2, 1.2], size=14, row_h=0.48, bold_cells={(3, 2)})
    bullets(s, LM + 6.7, TOP + 2.5, 5.4, 2.8, [
        "MAE changes < 0.6% (455k → 453k): quality preserved",
        "Sub-linear: 53,825-param model; all ranks share one 8-thread CPU",
        "Spark sequence preparation: 37.2 s",
    ], size=17, gap=12)

    # 14 ── Hardware: AWS vs local -------------------------------------------------------
    s = d.slide(
        "Three platforms: AWS (EMR + L4 GPU), a local R9700 server, a laptop that cannot meet the SLO",
        """
We used three platforms. The Spark pipeline ran on AWS EMR in Seoul, on m5.xlarge workers with Spark 3.5.6.
The same script ran on the laptop, where we also trained the LSTMs. For serving we used AWS L4 GPUs and a
local server with two AMD R9700s. The laptop cannot serve a 9B model within our SLO at all: under two output
tokens per second. Where training runs does not change quality: DDP kept MAE at 453 to 455 thousand, and the
L4 trains the BurstGPT LSTM eight times faster than a desktop CPU with the same accuracy.
""")
    plats = [
        ("AWS (Seoul)", ["EMR 7.12 · Spark 3.5.6: 1–6 m5.xlarge workers",
                         "GPU: g6.2xlarge, NVIDIA L4 24 GB (spot)",
                         "LSTM on L4 (cuDNN): 8× faster than Ryzen CPU"], ACCENT_LT, ACCENT),
        ("Laptop", ["Intel i7-1185G7 CPU · Iris Xe iGPU",
                    "Spark local[8]; LSTM + DDP training",
                    "Qwen3.5-9B: 1.46 / 1.63 tok/s → 0 capacity at SLO"], CARD, INK),
        ("Local GPU server", ["2 × AMD Radeon AI PRO R9700 32 GB",
                              "AMD Ryzen 9 9950X3D",
                              "vLLM serving · LSTM: 1.7× vs CPU, same MAE"], WARN_LT, WARN),
    ]
    for i, (h, b, f, hc) in enumerate(plats):
        box(s, LM, TOP + 0.1 + i * 1.62, 6.6, 1.48, h, b, fill=f, hcolor=hc, hsize=17, bsize=14)
    image(s, "serving_hw", LM + 6.9, TOP + 0.05, 5.2, 3.9)
    text(s, LM + 6.9, TOP + 3.95, 5.2, 0.4, [dict(t="Laptop: < 2 output tok/s at any concurrency",
                                                  size=13, italic=True, color=MUTED)], align=PP_ALIGN.CENTER)
    stat(s, LM + 6.9, TOP + 4.4, 5.2, 0.95, "MAE 455k / 453k / 453k",
         "DDP at 1 / 2 / 4 procs — quality preserved", bigsize=20, smallsize=13)

    # ── Part 4 ──────────────────────────────────────────────────────────────────────
    d.section(4, "Real GPUs: serving, cold starts, the cloud replay",
              "vLLM capacity, a prefill/decode model, and the controller on AWS L4",
              "Part four: we leave the simulator and put the controller in front of real GPUs.")

    # 15 ── GPU serving ----------------------------------------------------------------------
    s = d.slide(
        "Real GPU serving, local vs AWS: the R9700 has 2.4× an AWS L4's capacity; cold starts are 1–2.5 min",
        """
These are measured serving profiles for Qwen3.5-9B. Capacity is the highest token rate that still meets the
SLO: p95 time to first token at most 2 seconds and p95 time per output token at most 0.1 seconds. On one
R9700, vLLM reaches 194 thousand tokens per minute but needs 69 seconds to cold-start. An AWS L4 reaches 80
thousand in FP8, 41 percent of the R9700, or 12 cents per million tokens at the spot price. Starting a stopped
VM took 147 seconds, and one start failed for lack of spot capacity: in the cloud, cold starts are longer and
not guaranteed.
""", subtitle="Qwen3.5-9B · laptop 256/64, GPUs 512/128 in/out tokens · SLO: p95 TTFT ≤ 2 s, p95 TPOT ≤ 0.1 s")
    table(s, LM, TOP + 0.3, CW, [
        ["Hardware", "Engine", "Out tok/s", "p95 TTFT (s)", "Cap. at SLO (tok/min)",
         "Cold start"],
        ["i7-1185G7 CPU (laptop)", "llama.cpp", "1.46", "24.2", "0", "—"],
        ["Iris Xe iGPU (laptop)", "llama.cpp (Vulkan)", "1.63", "14.2", "0", "—"],
        ["R9700 32 GB (local)", "llama.cpp Q4_K_M", "78.9", "0.19", "62,040", "0.8 s"],
        ["R9700 32 GB (local)", "vLLM BF16", "38.1", "0.11", "193,784", "~69 s"],
        ["AWS L4 24 GB (g6.2xlarge)", "vLLM FP8", "23.9", "0.13", "80,344", "53–66 s; VM 147 s"],
    ], [2.4, 1.9, 1.4, 1.4, 2.2, 2.1], size=13, row_h=0.44, hl_rows=(4, 5),
        bold_cells={(4, 4), (5, 4), (5, 5)})
    stat(s, LM, TOP + 3.15, 3.8, 2.1, "2.4×", "R9700 vLLM capacity vs AWS L4 (193,784 vs 80,344 tok/min)", bigsize=36)
    stat(s, LM + 4.15, TOP + 3.15, 3.8, 2.1, "$0.12", "per million tokens at the SLO on AWS L4 spot ($0.58/h; $0.25 on-demand)",
         bigsize=36)
    stat(s, LM + 8.3, TOP + 3.15, 3.8, 2.1, "147 s", "AWS VM cold start; next start failed (no spot capacity)",
         color=WARN, bigsize=36)

    # 16 ── Capacity model (prefill / decode) -------------------------------------------------
    s = d.slide(
        "Capacity is not one number: prompt and output tokens cost differently on a GPU",
        """
Our simulator, like token-aware autoscalers, treats a replica's capacity as one number of tokens per
minute. On a GPU, prompt tokens are processed in parallel, output tokens one step at a time. So we measured an
L4's capacity at the SLO on a grid of prompt and output lengths. It ranges from 24 thousand to 199 thousand
tokens per minute. A model with per-prompt-token, per-output-token and an interaction cost fits it with a
median error of 5 percent; without the interaction term the error is 34 percent. With one capacity measured
at 512 in and 128 out, Azure code would get twice the replicas it needs, and BurstGPT 20 percent too few.
""", subtitle="AWS L4 · vLLM FP8 · Qwen3.5-9B · capacity at the SLO for 4 prompt × 3 output lengths")
    image(s, "capacity_model", LM, TOP + 0.05, 6.6, 4.5)
    text(s, LM, TOP + 4.6, 6.6, 0.6, [dict(t="t = c0 + a·in + b·out + d·in·out  (replica-seconds per request at the SLO)",
                                           size=13, italic=True, color=MUTED)], align=PP_ALIGN.CENTER)
    stat(s, LM + 6.9, TOP + 0.1, 5.2, 1.6, "5%", "median error of the fit (34% without the in·out term)")
    stat(s, LM + 6.9, TOP + 1.85, 5.2, 1.6, "2.06×", "over-provisioning of Azure code (2,549 in / 22 out) by one 512/128 capacity",
         color=WARN, fill=WARN_LT)
    stat(s, LM + 6.9, TOP + 3.6, 5.2, 1.6, "−20%", "too few replicas for BurstGPT under the same rule; check off-grid: 151k measured vs 167k",
         color=WARN, fill=WARN_LT)

    # 17 ── Cloud replay on AWS L4 ---------------------------------------------------------------
    s = d.slide(
        "On real AWS GPUs the hybrid cut late requests from 27 to 1 for 2.6% more cost",
        """
Simulation assumes a capacity and a cold start, so we replayed an hour of Azure code in real time against
real VMs: three g6.2xlarge instances with NVIDIA L4 GPUs, one on-demand and two spot, using the capacity
measured at this trace's request shape. Each new replica is a VM start: 131 to 136 seconds. At minute zero
the hybrid's forecast asked for a second VM and it served from minute two. Reactive scaling asked at minute
three, and until its VM was ready the 95th-percentile time to first token reached 3.1 seconds. Over the
hour, 27 requests were late under reactive scaling and one under the hybrid, for 2.6 percent more cost. On
our local R9700s with 70-second cold starts every policy met the SLO. And restarting a just-stopped VM took
up to eight minutes, so scale-in should prefer replicas that come back fast.
""", subtitle="3 × g6.2xlarge (NVIDIA L4) · vLLM FP8 · Qwen3.5-9B · 60-min Azure code window · 4,536 requests")
    image(s, "replay_aws_l4", LM, TOP + 0.0, 7.6, 3.95)
    table(s, LM + 7.8, TOP + 0.1, 4.3, [
        ["", "Reactive", "Hybrid"],
        ["Late (> 2 s)", "27", "1"],
        ["≤ 2 s (%)", "99.40", "99.98"],
        ["p95 / max TTFT (s)", "1.34 / 3.9", "1.22 / 2.0"],
        ["2nd VM asked", "min 3", "min 0"],
        ["Replica-min", "131", "134"],
        ["Billed (USD)", "1.91", "1.96"],
    ], [1.9, 1.2, 1.2], size=13, row_h=0.44, hl_rows=(1,))
    box(s, LM, TOP + 4.05, 12.1, 1.2, "Cloud cold starts", [
        "VM start 131–136 s · restart of a VM stopped minutes earlier: 480 s (spot request still marked for stop) or > 9 min "
        "· local R9700 (69–70 s, 2 GPUs): every policy met the SLO",
    ], fill=WARN_LT, hcolor=WARN, hsize=16, bsize=13)

    # 18 ── Live demo ------------------------------------------------------------------------------
    s = d.slide(
        "Demo: the forecast starts the GPU before the spike; reacting starts it too late",
        """
Let me switch to the dashboard. This plays back our two real runs on AWS L4 GPUs, one minute of trace per
half second: reacting to load on the left, our hybrid on the right, same traffic. The top chart is traffic in
grey against the capacity that is actually serving, in green; the dashed line is capacity including a GPU
that is still booting. The bottom chart is how long users wait for the first word, against the 2 second
target. Watch minute 3. Reactive sees the load go up and asks for a second GPU, but a cloud GPU takes over
two minutes to boot, so it only serves from minute 5, and in between waits go above 3 seconds; the red
shading marks those minutes. The hybrid saw it coming in the forecast and had the GPU ready before the
traffic needed it. At the end: 27 late responses against 1, for about 2 percent more GPU-minutes.
""", subtitle="Playback of the recorded AWS g6.2xlarge (NVIDIA L4) runs · python src/serving/demo.py", dark=True)
    image(s, "evidence/dashboard_aws_l4_minute8", LM, TOP + 0.05, CW, 5.25, frame=False)

    d.part = 5

    # 19 ── Key insight -----------------------------------------------------------------------------
    s = d.slide(
        "Accuracy ≠ autoscaling quality: mean forecasts under-predict spikes; quantile + hybrid fixes it",
        """
If you remember one thing, it is this slide. Forecast accuracy and autoscaling quality diverge. A model
trained to be right on average under-predicts spikes, and spikes are exactly where an autoscaler fails. On
BurstGPT the best-MAE model gave the worst autoscaler, and every mean-forecast autoscaler was worse than
simply reacting. The fix changes the objective, not the model: train the same LSTM for the 0.9 quantile and
take the maximum with the reactive rule. Its MAE is worse on purpose, but the policy is provably never below
reactive and in simulation improved SLO attainment on all three traces for a few percent more replica-hours.
Evaluate forecasts by the decision they drive, not only by MAE.
""")
    cols = [
        ("Mean forecast", WARN, WARN_LT, ["Best MAE on BurstGPT (RF-log 2,365)",
                                          "… but worst SLO: 93.9% < reactive 97.7%",
                                          "Misses 70.3% of spikes (LSTM, Azure code)"]),
        ("Quantile + hybrid", ACCENT, ACCENT_LT, ["Pinball loss, τ = 0.9; higher MAE by design",
                                                  "max(reactive, q0.9): never below reactive",
                                                  "+0.47 to +2.16 pp SLO for +1.6–4.8% replica-h"]),
    ]
    for i, (h, hc, f, b) in enumerate(cols):
        box(s, LM + i * 6.25, TOP + 0.25, 5.85, 3.6, h, b, fill=f, hcolor=hc, hsize=24, bsize=18)
    arrow(s, LM + 5.9, TOP + 2.05, LM + 6.2, TOP + 2.05, color=INK)
    art(s, "picto_queue", LM + 4.4, TOP + 2.45, h=1.15)
    art(s, "sign_radar", LM + 10.55, TOP + 2.45, h=1.15)
    rect(s, LM, TOP + 4.15, CW, 1.1, ACCENT)
    text(s, LM, TOP + 4.15, CW, 1.1, [dict(
        t="Judge a forecast by the scaling decision it drives, not only by its MAE.", size=22, bold=True,
        color=WHITE)], align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)

    # 20 ── Limitations ----------------------------------------------------------------------------
    s = d.slide(
        "Limitations: the statistics come from simulation; the replays are one hour per policy",
        """
What our results do and do not show. The replays cover one hour per policy on each platform, so the
statistics still come from simulation. The simulator uses a fixed capacity per replica; our capacity model
shows that is an approximation, but it is not yet inside the simulator. The Azure test sets are only 1,296
minutes, and BurstGPT's test window carries much less load than training. And the superlinear EMR speedup is
explained by Spark history metrics, not isolated by a controlled experiment.
""")
    lims = [
        ("Replay scope", "One hour per policy: 2 × R9700 and 3 × AWS L4 → mechanism and one cloud result, not statistics"),
        ("Simulator", "Fluid queue, fixed tokens/min capacity, cold start = horizon; capacity model not yet inside"),
        ("Data", "Azure: 1 week each → 1,296 test minutes; BurstGPT test window = regime shift (3.0k vs 14.9k tok/min)"),
        ("EMR", "Repeats only at 3 and 6 workers (spot/on-demand); superlinear cause measured (GC, spill, CPU time), not isolated"),
    ]
    for i, (h, b) in enumerate(lims):
        cx = LM + (i % 2) * 6.15
        cy = TOP + 0.2 + (i // 2) * 2.6
        box(s, cx, cy, 5.95, 2.4, h, b, hsize=20, bsize=17)

    # 21 ── Conclusion --------------------------------------------------------------------------------
    s = d.slide(
        "Conclusion: Spark + PyTorch forecast token load at scale, and the quantile hybrid makes it safe to act on",
        """
To conclude. InferFlow forecasts LLM token load from 54.7 million public requests with a Spark pipeline on AWS EMR and
uses the forecasts to autoscale GPU replicas. Spark DataFrames carry the ETL, feature engineering and MLlib
training, and scale 3.1 to 18.9 times end to end; TorchDistributor connects them to PyTorch DDP without loss
of accuracy. Our main finding: accuracy and autoscaling quality diverge, and a 0.9-quantile LSTM combined with
the reactive rule is never below reactive scaling and improved SLO attainment by 0.47 to 2.16 points; the
quantile sets the price of the SLO. On real AWS GPUs the hybrid cut late requests from 27 to 1 for 2.6 percent
more cost. Next: put the prefill/decode capacity model inside the autoscaler, and replay longer.
""")
    bullets(s, LM, TOP + 0.2, 7.3, 4.0, [
        "Spark DataFrames: ETL, features, MLlib on 54.7M requests; 3.1×–18.9× on EMR",
        "TorchDistributor → PyTorch DDP: 1.62× at 4 procs, MAE unchanged",
        "Mean forecasts under-predict spikes; quantile + hybrid: +0.47 to +2.16 pp SLO",
        "AWS L4 replay: late requests 27 → 1 (+2.6% cost); VM cold start 131–136 s",
    ], size=19, gap=14)
    box(s, LM + 7.7, TOP + 0.2, 4.4, 4.0, "Future work", [
        "Use the prefill/decode capacity model in the autoscaler",
        "Scale in replicas that can return fast",
        "Longer cloud replays, larger fleets",
    ], fill=ACCENT_LT, hsize=20, bsize=16)
    text(s, LM, TOP + 4.5, CW, 0.6, [dict(t=REPO, size=16, color=ACCENT, bold=True)], align=PP_ALIGN.CENTER)

    # 22 ── Contributions + Q&A -------------------------------------------------------------------------
    s = d.slide(
        "Individual contributions — and thank you",
        """
Finally, our individual contributions. Pushkal built the Spark pipeline and ran the EMR scale-out study, trained
the LSTMs including the distributed version, wrote the simulator and the hybrid policy, and ran the GPU serving,
replay and AWS experiments. Joden reviewed the forecasting literature, chose the baselines, designed the features
and the split, ran and checked the EMR accuracy run, and analysed the spike errors. Everything is in the repository.
Thank you for listening; we are happy to take questions.
""")
    contrib = [("Pushkal Vashist (202608447)", ["Spark pipeline + EMR scale-out, Spark UI / cost",
                                                 "LSTM (mean, q0.9) + TorchDistributor DDP",
                                                 "Simulator, hybrid policy, GPU serving, replay, AWS L4"]),
               ("Lee Si Jie Joden (202608439)", ["Forecasting literature, baseline selection",
                                                 "Feature + split design; EMR accuracy run",
                                                 "Spike-error analysis; forecasting-results draft"])]
    for i, (name, items) in enumerate(contrib):
        box(s, LM + i * 6.15, TOP + 0.2, 5.95, 3.0, name, items, hsize=22, bsize=19)
    rect(s, LM, TOP + 3.45, CW, 1.75, BLACK)
    art(s, "sign_arrivals", LM + 0.3, TOP + 3.75, h=1.15)
    for k, ch in enumerate("QUESTIONS?"):
        flap(s, LM + 1.75 + k * 0.52, TOP + 3.65, 0.47, 0.78, ch, YELLOW, 36, PP_ALIGN.CENTER)
    label(s, LM + 1.75, TOP + 4.5, 7.5, "Thank you  ·  all replicas landed", SOFT, 15)
    text(s, LM + 7.15, TOP + 3.65, CW - 7.3, 1.4, [
        dict(t="Code, EMR scripts, results, reproduction steps:", size=13, color=SOFT),
        dict(t=REPO, size=12, color=YELLOW, space=4),
    ], anchor=MSO_ANCHOR.MIDDLE)

    return d


def main():
    d = build()
    sections = set(d.sections)
    os.makedirs(HERE, exist_ok=True)
    d.prs.save(OUT)
    # verify: reload, count slides, every slide has notes, shapes inside slide bounds
    prs = Presentation(OUT)
    problems = []
    W, H = prs.slide_width, prs.slide_height
    for i, sl in enumerate(prs.slides, 1):
        notes = sl.notes_slide.notes_text_frame.text if sl.has_notes_slide else ""
        if len(notes.split()) < 40 and i not in sections:
            problems.append(f"slide {i}: speaker notes too short")
        for sh in sl.shapes:
            if sh.left < 0 or sh.top < 0 or sh.left + sh.width > W + Emu(10) or sh.top + sh.height > H + Emu(10):
                problems.append(f"slide {i}: shape '{sh.name}' outside slide bounds")
    words = sum(len(sl.notes_slide.notes_text_frame.text.split()) for sl in prs.slides)
    print(f"saved {OUT}")
    print(f"slides: {len(prs.slides)}  speaker-note words: {words} (~{words / 130:.0f} min at 130 wpm)")
    for i, sl in enumerate(prs.slides, 1):
        title = next((sh.text_frame.text for sh in sl.shapes if sh.has_text_frame and sh.text_frame.text
                      and Emu(Inches(0.4)) < sh.top < Emu(Inches(1.3)) and len(sh.text_frame.text) > 12), "")
        print(f"{i:2d}. {title}")
    for w in FIT_WARNINGS + problems:
        print("WARN", w)
    if FIT_WARNINGS or problems:
        sys.exit(1)


if __name__ == "__main__":
    main()
