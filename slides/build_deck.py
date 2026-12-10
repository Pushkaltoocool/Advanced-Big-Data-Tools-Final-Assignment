"""Build the InferFlow final-presentation deck (16:9, python-pptx).

    python slides/build_deck.py            # writes slides/InferFlow_final.pptx

All numbers come from paper/inferflow.tex (and the serving measurements listed in
the task brief). Closed-loop replay results are not available yet and appear as
the visible placeholder [[REPLAY]]; individual contributions appear as [[CONTRIB]].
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
INK = RGBColor(0x1F, 0x29, 0x37)      # dark text
MUTED = RGBColor(0x6B, 0x72, 0x80)    # secondary text
ACCENT = RGBColor(0x0E, 0x74, 0x90)   # teal accent (consistent)
ACCENT_LT = RGBColor(0xE0, 0xF2, 0xF7)
WARN = RGBColor(0xD5, 0x5E, 0x00)     # orange, matches figure palette
WARN_LT = RGBColor(0xFD, 0xEE, 0xE3)
CARD = RGBColor(0xF3, 0xF4, 0xF6)
LINE = RGBColor(0xD1, 0xD5, 0xDB)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
PLACEHOLDER = RGBColor(0xC0, 0x1C, 0x28)
FONT = "Calibri"

SW, SH = 13.333, 7.5
LM = 0.6                 # left margin
CW = SW - 2 * LM         # content width
TOP = 1.55               # content top

FIT_WARNINGS = []


# ---------------------------------------------------------------- text-fit check
def _est_height(paras, w_in):
    """Rough rendered height (in) of paragraphs in a box of width w_in (Calibri)."""
    usable = max(w_in - 0.2, 0.1) * 72.0  # points, minus default insets
    h = 0.1
    for text, size in paras:
        cpl = max(int(usable / (size * 0.50)), 1)   # avg Calibri glyph ~0.5 em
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
        _run(p, t_disp, size, pd.get("bold", False), pd.get("color", INK), pd.get("italic", False))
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
    rect(slide, x, y, w, h, fill, line, MSO_SHAPE.ROUNDED_RECTANGLE)
    paras = [dict(t=head, size=hsize, bold=True, color=hcolor)]
    for i, b in enumerate(body if isinstance(body, list) else [body]):
        paras.append(dict(t=b, size=bsize, color=INK, space=4))
    text(slide, x + 0.08, y + 0.08, w - 0.16, h - 0.16, paras, align=align, tag=f"box '{head[:25]}'")


def stat(slide, x, y, w, h, big, small, color=ACCENT, fill=None, bigsize=36, smallsize=14):
    rect(slide, x, y, w, h, fill or (ACCENT_LT if color == ACCENT else WARN_LT), None,
         MSO_SHAPE.ROUNDED_RECTANGLE)
    text(slide, x + 0.1, y + 0.1, w - 0.2, h - 0.2,
         [dict(t=big, size=bigsize, bold=True, color=color),
          dict(t=small, size=smallsize, color=INK, space=2)],
         align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE, tag=f"stat '{big}'")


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


def image(slide, name, x, y, w, h, align="center"):
    """Insert figures/<name>.png scaled to fit inside the box, aspect preserved."""
    path = os.path.join(FIG, name + ".png")
    pic = slide.shapes.add_picture(path, Inches(x), Inches(y))
    iw, ih = pic.width, pic.height
    scale = min(Inches(w) / iw, Inches(h) / ih)
    pic.width, pic.height = int(iw * scale), int(ih * scale)
    dx = (Inches(w) - pic.width) // 2 if align == "center" else 0
    pic.left = Inches(x) + dx
    pic.top = Inches(y) + (Inches(h) - pic.height) // 2
    return pic


def table(slide, x, y, w, rows, col_w, size=13, row_h=0.34, header_fill=ACCENT,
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
                cell.fill.fore_color.rgb = WHITE if i % 2 else CARD
            tf = cell.text_frame
            tf.word_wrap = True
            p = tf.paragraphs[0]
            p.alignment = PP_ALIGN.LEFT if (j == 0 and align_first_left) else PP_ALIGN.CENTER
            val = str(rows[i][j])
            is_bold = i == 0 or (i, j) in bold_cells
            col = WHITE if i == 0 else (ACCENT if (i, j) in bold_cells else INK)
            _run(p, val, size, bold=is_bold, color=col)
            cwi = w * col_w[j] / tot
            if _est_height([(val, size)], cwi + 0.08) > row_h + 0.05:
                FIT_WARNINGS.append(f"table cell '{val}' wraps (col {cwi:.2f}in)")
    return gt


# ---------------------------------------------------------------- slide frame
class Deck:
    def __init__(self):
        self.prs = Presentation()
        self.prs.slide_width = Inches(SW)
        self.prs.slide_height = Inches(SH)
        self.blank = self.prs.slide_layouts[6]
        self.n = 0

    def slide(self, title, notes, subtitle=None):
        s = self.prs.slides.add_slide(self.blank)
        self.n += 1
        rect(s, 0, 0, SW, 0.09, ACCENT)                         # top accent band
        rect(s, LM, 0.42, 0.09, 0.78, ACCENT)                   # title marker
        text(s, LM + 0.2, 0.3, CW - 0.2, 1.0, [dict(t=title, size=26, bold=True)],
             anchor=MSO_ANCHOR.MIDDLE, tag=f"title {self.n}")
        if subtitle:
            text(s, LM + 0.2, 1.25, CW - 0.2, 0.4, [dict(t=subtitle, size=14, color=MUTED)],
                 tag=f"subtitle {self.n}")
        # footer
        line = s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(LM), Inches(7.02),
                                      Inches(SW - LM), Inches(7.02))
        line.line.color.rgb = LINE
        line.line.width = Pt(0.75)
        text(s, LM, 7.05, 8, 0.35,
             [dict(t="InferFlow  ·  Group 03  ·  Advanced Big Data Tools", size=11, color=MUTED)])
        text(s, SW - LM - 1.5, 7.05, 1.5, 0.35, [dict(t=str(self.n), size=11, color=MUTED, bold=True)],
             align=PP_ALIGN.RIGHT)
        s.notes_slide.notes_text_frame.text = notes.strip()
        return s


# ---------------------------------------------------------------- slides
def build():
    d = Deck()

    # 1 ── Title ---------------------------------------------------------------
    s = d.prs.slides.add_slide(d.blank)
    d.n += 1
    rect(s, 0, 0, SW, SH, WHITE)
    rect(s, 0, 0, 0.35, SH, ACCENT)
    text(s, 1.0, 1.25, 11.3, 0.5, [dict(t="FINAL PRESENTATION  ·  GROUP 03", size=16, bold=True,
                                        color=ACCENT)])
    text(s, 1.0, 1.75, 11.3, 1.15, [dict(t="InferFlow", size=60, bold=True)])
    text(s, 1.0, 2.95, 11.3, 1.2,
         [dict(t="Forecasting LLM token load with Spark to autoscale GPU replicas", size=30,
               color=INK)])
    rect(s, 1.0, 4.3, 2.0, 0.06, ACCENT)
    text(s, 1.0, 4.55, 11.3, 1.9, [
        dict(t="Pushkal Vashist (202608447)  ·  Lee Si Jie Joden (202608439)", size=20, bold=True),
        dict(t="Advanced Big Data Tools  ·  Woosong University  ·  Dr. Nadeem Iqbal", size=18,
             color=MUTED, space=6),
        dict(t=REPO, size=14, color=ACCENT, space=10),
    ])
    text(s, SW - 2.1, 7.05, 1.5, 0.35, [dict(t="1", size=11, color=MUTED, bold=True)], align=PP_ALIGN.RIGHT)
    s.notes_slide.notes_text_frame.text = (
        "Good morning. We are Group 03, Pushkal Vashist and Lee Si Jie Joden. Our project is InferFlow: "
        "we use Spark on AWS EMR to forecast the token load of large language model services, and we use "
        "those forecasts to decide how many GPU replicas to run. In the next twenty minutes we will show the "
        "research gap, the distributed pipeline, our forecasting results, the scaling study on EMR, real GPU "
        "serving measurements, and the one finding we think matters most: a more accurate forecast does not "
        "automatically give a better autoscaler. Everything is reproducible from the repository linked here.")

    # 2 ── Problem + research gap ----------------------------------------------
    s = d.slide(
        "A GPU replica is always one cold start late — and no public study tests what the forecast does to autoscaling",
        """
Why is this a problem? Two properties make LLM serving harder to autoscale than a normal web service.
First, the work of a request is its prompt and output tokens, so GPU demand follows token load, not the
request count. Second, a new replica must start a server process and load gigabytes of weights before it
can serve; on our own GPUs vLLM takes about 69 seconds. A reactive autoscaler sizes the fleet from the load
it sees now, so it is always one cold start late. Scaling has to act on a forecast.
The gap: published LLM autoscalers either react to observed token load, or forecast inside a proprietary
platform. We found no public study that compares distributed big-data learners with a deep sequence model
on public LLM token traces under a leakage-free split, that asks what the forecast's loss function does to
the autoscaling outcome, or that reports the cost of running such a pipeline at scale. Those three points are
exactly what InferFlow addresses.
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

    # 3 ── Pipeline + data -------------------------------------------------------
    s = d.slide(
        "One PySpark pipeline turns 54.7M public LLM requests into token-load series",
        """
This is the data path. The raw traces are BurstGPT and the Azure LLM Inference 2024 traces, 54.7 million
requests in total, stored unchanged in S3. One PySpark script runs both on a laptop in local mode and on EMR.
Step one unifies both trace families to one schema and verifies row counts. Step two buckets requests into
60-second intervals and zero-fills empty minutes from a generated grid, so a lag of k really means k minutes.
Step three builds 41 token-aware features: lags, rolling mean, standard deviation and maximum, time of day,
and the load one day earlier; we also keep 16 request-only features for an ablation. From there, MLlib models
train directly on the Spark DataFrames, and the LSTM path leaves Spark through Parquet. All data-parallel work
is DataFrames; Catalyst compiles it into RDD stages partitioned across executors.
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
        box(s, x, y0, bw, 1.45, h, b.split("\n"), fill=ACCENT_LT if i in (1, 2, 3, 4) else CARD,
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
    stat(s, LM + 7.9, 3.75, 4.2, 1.2, "54.7M", "public LLM requests (2 trace families)")
    stat(s, LM + 7.9, 5.1, 4.2, 1.2, "194,400", "per-minute buckets from 49.4M requests",
         bigsize=32)

    # 4 ── Split + baselines -----------------------------------------------------
    s = d.slide(
        "A strictly chronological 70/15/15 split keeps the test window unseen",
        """
To avoid leakage we split each series strictly by time: the first 70 percent of minutes for training, the
next 15 percent for validation, and the last 15 percent for testing. Every window feature looks backwards
only, so no test information reaches training. The forecast target is the token load h minutes ahead, where
h equals the replica cold start: three minutes in the main experiments and six as a sensitivity check.
We compare five families. Persistence copies the current minute; that is exactly what a reactive autoscaler
assumes. Seasonal naive uses the same minute one day earlier. Then three Spark MLlib models, linear
regression, random forest and gradient-boosted trees, each with a raw and a log target, and a request-only
GBT ablation. Finally a two-layer PyTorch LSTM with a 30-minute look-back. One caveat: BurstGPT's test
window is a regime shift, about 3 thousand tokens per minute versus 15 thousand in training.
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
        t="Baselines (grey) vs. learned models (blue). Metrics: MAE, RMSE, coverage, spike under-prediction.",
        size=14, color=MUTED, italic=True)])

    # 5 ── Distributed LSTM --------------------------------------------------------
    s = d.slide(
        "Spark builds the LSTM sequences; TorchDistributor trains them with PyTorch DDP",
        """
Here is how the LSTM runs distributed. PyTorch is an external library, so Spark prepares its input and the two
systems meet at a Parquet boundary. First, Spark builds one DataFrame row per training sequence: lag and lead
window functions produce the 30-step look-back and the label. One aggregation computes the mean and standard
deviation on the training split only, and the normalised rows are written as Parquet shards partitioned by
split. Then TorchDistributor starts N PyTorch processes, under Spark barrier mode on a cluster. Each rank
reads its own subset of shards, wraps the same LSTM in DistributedDataParallel, and gradients are all-reduced
with the gloo backend. Ranks take equal numbers of steps per epoch and the learning rate is scaled by the
square root of N. On our Windows laptop torchrun does not work, so we launched the same training function with
torch multiprocessing spawn; on Linux and EMR it runs under TorchDistributor.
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
    box(s, LM, y0 + 2.85, 6.0, 2.0, "Model", [
        "2-layer LSTM, 64 hidden, dropout 0.1, 64–32–1 head (53,825 params)",
        "Inputs: log1p tokens, requests, input/output tokens, time of day",
        "AdamW, lr 2×10⁻³, 30 epochs, best validation epoch kept",
    ], hsize=18, bsize=14)
    box(s, LM + 6.3, y0 + 2.85, 5.8, 2.0, "Where it ran", [
        "Laptop (Windows): ranks via torch.multiprocessing.spawn — torchrun unsupported on Windows PyTorch",
        "Same training function under TorchDistributor on Linux / EMR",
        "Spark sequence preparation: 37.2 s",
    ], hsize=18, bsize=14)

    # 6 ── MAE / RMSE table ----------------------------------------------------
    s = d.slide(
        "No single model wins on MAE — RF, LR and the LSTM trade places across traces",
        """
This is the accuracy table at a three-minute horizon: test MAE over RMSE. BurstGPT is in tokens per minute,
Azure in thousands of tokens per minute. MLlib numbers come from the four-worker EMR run, the LSTM from the
laptop. No single model wins everywhere. On BurstGPT the log-target random forest has the lowest MAE, 2,365
versus 2,800 for persistence, and the mean LSTM is second at 2,441. On Azure code, RF, LR and the LSTM are
within 1.2 percent of each other, about 16 percent below persistence. On Azure conversation only log-target
linear regression beats persistence; trees extrapolate poorly there. Token-aware features matter: GBT with
token features has 21, 1.4 and 60 percent lower MAE than the request-only ablation. Note the last row: the
quantile LSTM has a much higher MAE on purpose. Keep that in mind for the next slides.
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
This figure is the Azure code test window: the actual token load in dark, the mean LSTM forecast, and the 0.9
quantile LSTM forecast. The mean LSTM follows the level well; that is why its MAE is competitive. But a model
trained on squared or absolute error estimates the conditional mean or median, so it under-predicts about half
of the minutes, and most of the spikes. Its coverage, the share of minutes where the forecast is at least the
actual load, is only 49.2 percent, and it under-predicts 70.3 percent of spike minutes. On BurstGPT it is
worse: every MLlib model under-predicts at least 94.7 percent of spike minutes. The quantile LSTM covers 91.4
percent of minutes here and misses only 15.2 percent of spikes. The shaded hour is the window we replay on
real GPUs later.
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
These under-predictions decide the autoscaling outcome. We simulate BurstGPT with a capacity of 20 thousand
tokens per minute per replica. Reactive scaling, which just uses the current load, meets the SLO in 97.7
percent of minutes. Every predictive autoscaler driven by a mean forecast is worse than reactive: the LSTM
reaches 95.6, log-target GBT 95.5, log-target LR 96.0, and the log-target random forest only 93.9 percent.
And that random forest is the model with the best MAE on this trace. So the forecast that wins the accuracy
table produces the worst autoscaler. That is the central observation of the project: for capacity planning,
being right on average is the wrong objective, because the cost of a miss is asymmetric. Running short for a
minute builds a queue; a little extra capacity is cheap.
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
Our fix has two parts. First, capacity-oriented forecasting: we train the same LSTM with the pinball loss for
tau equals 0.9. Its minimiser is the conditional 0.9 quantile. Because quantiles commute with any strictly
increasing transform, we can apply the loss in the log-and-standardised space and invert it back to tokens per
minute. Second, the hybrid policy: take the maximum of the reactive replica count and the quantile-based count.
These are the five policies we compare: reactive with 20 percent headroom, LSTM mean with the same headroom,
q0.9 without extra headroom because the quantile already carries the margin, the hybrid, and an oracle that
knows the future. The key property: because the hybrid always has at least as many replicas as reactive, by
induction on the queue its backlog is never larger. It cannot miss a minute that reactive scaling meets. The
forecast can only add capacity early.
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
        "The hybrid policy beats reactive scaling on all three traces for 1.6–4.8% more replica-hours",
        """
Here are the simulation results. Each panel plots SLO attainment against cost relative to reactive scaling, for
Azure code, Azure conversation and BurstGPT. The hybrid improves SLO attainment over reactive on every trace:
plus 0.47 percentage points on BurstGPT, plus 2.16 on Azure code and plus 0.93 on Azure conversation, for 4.8,
1.6 and 2.6 percent more replica-hours. It also cuts the 99th-percentile queueing delay, from 92.3 to 67.7
seconds on BurstGPT and from 3.4 seconds to zero on Azure code. The other policies are inconsistent: the mean
forecast is the best on Azure conversation but the worst on BurstGPT, and q0.9 alone is cheaper than reactive on
Azure but falls below it on Azure conversation. Only the hybrid is never below reactive, exactly as the
monotonicity argument guarantees.
""")
    image(s, "policies", LM, TOP - 0.05, CW, 3.55)
    cards = [("+0.47 pp", "BurstGPT: 98.16 vs 97.68%, +4.8% replica-h"),
             ("+2.16 pp", "Azure code: 99.61 vs 97.45%, +1.6% replica-h"),
             ("+0.93 pp", "Azure conv.: 99.46 vs 98.53%, +2.6% replica-h")]
    cwid = (CW - 2 * 0.3) / 3
    for i, (b, sm) in enumerate(cards):
        stat(s, LM + i * (cwid + 0.3), TOP + 3.55, cwid, 1.3, b, sm, bigsize=28, smallsize=13)
    text(s, LM, TOP + 4.9, CW, 0.45, [dict(
        t="Hybrid also cuts p99 queueing delay: 92.3 → 67.7 s (BurstGPT), 3.4 → 0 s (Azure code).",
        size=14, color=MUTED, italic=True)], align=PP_ALIGN.CENTER)

    # 11 ── Robustness: 248 windows + horizon ------------------------------------------
    s = d.slide(
        "Hybrid was never below reactive in 248 one-hour windows, and the gap grows at h = 6",
        """
Is that just one lucky test window? We split the Azure code test set into 248 one-hour windows. In none of them
was the hybrid worse than reactive, and it was better by 1.06 percentage points on average. The chart shows the
horizon sensitivity on Azure code. With a six-minute horizon, standing for a slower cold start, reactive scaling
drops from 97.5 to 96.0 percent, while the hybrid still reaches 98.8 percent: a gap of 2.78 points, for only 1.7
percent more replica-hours. The longer the cold start, the more a forecast is worth. The oracle shows what is
still left on the table: 100 percent SLO with 112.5 replica-hours instead of 134.1. So better forecasts could
still cut cost, but the hybrid already gives the safety property.
""", subtitle="Azure code test set")
    image(s, "horizon", LM, TOP + 0.15, 6.4, 5.2)
    stat(s, LM + 6.7, TOP + 0.2, 5.4, 1.5, "248 / 248", "one-hour windows with hybrid ≥ reactive (mean +1.06 pp)")
    stat(s, LM + 6.7, TOP + 1.9, 5.4, 1.5, "+2.78 pp", "at h = 6 min: 98.76 vs 95.98% for +1.7% replica-hours")
    stat(s, LM + 6.7, TOP + 3.6, 5.4, 1.5, "112.5 vs 134.1", "oracle vs hybrid replica-hours at 100% SLO → headroom left",
         color=MUTED, fill=CARD, bigsize=30)

    # 12 ── EMR scaling ---------------------------------------------------------------
    s = d.slide(
        "Spark scales out on EMR: near-linear ETL, 3.1× to 18.9× end-to-end speedup at 6 workers",
        """
Now the big-data side. We ran the pipeline on EMR 7.12 with Spark 3.5.6 in Seoul, one m5.xlarge primary and one
to six m5.xlarge workers, over all 54.7 million requests, one run per worker count. Two tasks: a per-request model
that predicts each request's output tokens, about 38 million training rows, and a per-second series with 21.2
million buckets. ETL throughput grows almost linearly, from about a third of a million rows per second on one worker
to 1.32 million on five and 1.53 million on six. The per-second task reaches 3.09 times at six workers; its
aggregation stage scales least. The per-request task is superlinear: 10.4 times at three workers, 16.2 at five and 18.9 at six.
Efficiency, speedup divided by workers, is 0.52 for per-second at six workers but above 3 for per-request, and the
bigger clusters were not more expensive: at on-demand prices the per-request run costs 2.45 dollars on one worker and
45 cents on six, because it finishes nineteen times sooner. The next slide shows, from the Spark UI, why one worker is so slow.
""", subtitle="EMR 7.12 · Spark 3.5.6 · m5.xlarge (2 × 2-core, 4.5 GB executors) · ap-northeast-2 · 54.7M requests · one run each")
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
        t="Cost = (p + 1) nodes × T × 0.284 USD/h (EC2 + EMR, on-demand, Seoul) · throughput at p = 6: ~67k rows/s",
        size=12, color=MUTED, italic=True)])

    # 12b ── Spark UI evidence -------------------------------------------------------------
    s = d.slide(
        "Spark UI shows why: on one worker the job does 4.3× more work, spilling and collecting garbage",
        """
We did not want to leave the superlinear speedup as a guess, so we pulled every run's metrics from EMR's
off-cluster Spark History Server, which keeps the Spark UI of terminated clusters, plus CloudWatch CPU. On the left,
total executor time for the per-request task: 57 thousand seconds on one worker against about 13 thousand on three
to six. A quarter of the one-worker task time is JVM garbage collection, and it even needs 3.7 times the CPU time,
which is consistent with cached partitions being evicted and recomputed during GBT's many passes. On the right is the
actual Spark UI page of the stage that caches the 38 million training rows on one worker: 5.1 gigabytes spilled from
memory and 2 gigabytes to disk. From five workers on there is no spill at all. So the superlinear speedup is memory
pressure on a single worker, now measured, not better parallelism. The per-second task is the opposite case: its total
work is constant, so its sub-linear efficiency comes from serial driver-side work.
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
53.2 to 39.3 seconds, 1.62 times faster at four processes. More important for us: test MAE stays between 455 and
453 thousand tokens per minute, a change of under 0.6 percent, and RMSE also stays flat. So data-parallel training
preserves prediction quality. The speedup is sub-linear for two honest reasons: the model is small, about 54
thousand parameters, so gradient all-reduce is a large share of each step, and on the laptop all ranks share one
eight-thread CPU. On a cluster with one rank per node the compute would not be shared. Sequence preparation in Spark
took 37.2 seconds.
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
        "Spark runs on AWS; serving a 9B model needs a real GPU — the laptop cannot meet the SLO",
        """
We used three platforms, and this slide states the hardware for each. The Spark pipeline ran on AWS EMR: m5.xlarge
nodes, two executors of two cores and 4.5 gigabytes per worker, Spark 3.5.6 on EMR 7.12 in Seoul. The same script
ran locally on the laptop, an Intel i7-1185G7 with Iris Xe integrated graphics, where we also trained the LSTMs.
For serving we used a local workstation with two AMD Radeon AI PRO R9700 GPUs, 32 gigabytes each, and a Ryzen 9
9950X3D. The chart on the right is why: serving Qwen3.5-9B on the laptop gives under two output tokens per second at
any concurrency, with a first token after 14 to 24 seconds, so its capacity at our SLO is zero. Prediction quality
does not depend on where training runs: the DDP runs gave 455 to 453 thousand MAE at one, two and four processes.
""")
    plats = [
        ("AWS EMR (Spark)", ["m5.xlarge primary + 1–6 m5.xlarge workers",
                             "2 executors × 2 cores × 4.5 GB",
                             "EMR 7.12 · Spark 3.5.6 · ap-northeast-2"], ACCENT_LT, ACCENT),
        ("Laptop", ["Intel i7-1185G7 CPU · Iris Xe iGPU",
                    "Spark local[8]; LSTM + DDP training",
                    "Qwen3.5-9B: 1.46 / 1.63 tok/s → 0 capacity at SLO"], CARD, INK),
        ("Local GPU server", ["2 × AMD Radeon AI PRO R9700 32 GB",
                              "AMD Ryzen 9 9950X3D",
                              "llama.cpp + vLLM serving, real cold starts"], WARN_LT, WARN),
    ]
    for i, (h, b, f, hc) in enumerate(plats):
        box(s, LM, TOP + 0.1 + i * 1.62, 6.6, 1.48, h, b, fill=f, hcolor=hc, hsize=17, bsize=14)
    image(s, "serving_hw", LM + 6.9, TOP + 0.05, 5.2, 3.9)
    text(s, LM + 6.9, TOP + 3.95, 5.2, 0.4, [dict(t="Laptop: < 2 output tok/s at any concurrency",
                                                  size=13, italic=True, color=MUTED)], align=PP_ALIGN.CENTER)
    stat(s, LM + 6.9, TOP + 4.4, 5.2, 0.95, "MAE 455k / 453k / 453k",
         "DDP at 1 / 2 / 4 procs — quality preserved", bigsize=20, smallsize=13)

    # 15 ── GPU serving ----------------------------------------------------------------------
    s = d.slide(
        "Real GPU serving: vLLM has 3× the capacity, but a ~70 s cold start makes forecasting essential",
        """
These are our measured serving profiles for Qwen3.5-9B on one R9700, with 256 input and 64 output tokens. The SLO is
a p95 time to first token of at most 2 seconds and a p95 time per output token of at most 0.1 seconds; capacity is
the highest token rate that still meets it in a concurrency sweep. llama.cpp with the Q4_K_M quantisation gives 78.9
output tokens per second for a single stream and a capacity of 62,040 tokens per minute; it cold-starts in 0.8
seconds with a warm page cache and 3.3 seconds with the cache dropped. vLLM in BF16 is slower per stream, 38.1 tokens
per second, but batches much better: 193,784 tokens per minute at the SLO, about three times llama.cpp. The price is a
cold start of about 69 seconds warm and about 79 seconds with a dropped cache. That is exactly the situation where a
reactive autoscaler is late and a forecast pays off.
""", subtitle="Qwen3.5-9B on one AMD Radeon AI PRO R9700 32 GB · 256 in / 64 out tokens · SLO: p95 TTFT ≤ 2 s, p95 TPOT ≤ 0.1 s")
    table(s, LM, TOP + 0.3, CW, [
        ["Hardware", "Engine", "Out tok/s", "p95 TTFT (s)", "Cap. at SLO (tok/min)",
         "Cold start warm / dropped"],
        ["i7-1185G7 CPU", "llama.cpp", "1.46", "24.2", "0", "—"],
        ["Iris Xe iGPU", "llama.cpp (Vulkan)", "1.63", "14.2", "0", "—"],
        ["R9700 32 GB", "llama.cpp Q4_K_M", "78.9", "0.19", "62,040", "0.8 s / 3.3 s"],
        ["R9700 32 GB", "vLLM BF16", "38.1", "0.11", "193,784", "~69 s / ~79 s"],
    ], [1.6, 1.9, 1.7, 1.3, 2.3, 2.6], size=14, row_h=0.5, hl_rows=(3, 4),
        bold_cells={(3, 2), (4, 4), (3, 5)})
    stat(s, LM, TOP + 3.15, 3.8, 2.1, "78.9 tok/s", "llama.cpp single stream; cold start 0.8 s", bigsize=32)
    stat(s, LM + 4.15, TOP + 3.15, 3.8, 2.1, "3.1×", "vLLM capacity at SLO vs llama.cpp (193,784 vs 62,040 tok/min)",
         bigsize=36)
    stat(s, LM + 8.3, TOP + 3.15, 3.8, 2.1, "~69 s", "vLLM cold start (warm cache); ~79 s dropped cache",
         color=WARN, bigsize=36)

    # 16 ── Closed-loop replay ------------------------------------------------------------------
    s = d.slide(
        "Closed-loop replay on two R9700 GPUs tests the policies with real cold starts",
        """
Simulation assumes a capacity and a cold start, so we also test the policies against real ones. Each replica is a
server process pinned to one R9700; starting a replica launches the process and waits for its health endpoint, so
every cold start, including weight loading and warm-up, is real. The controller replays a 60-minute ramp of the Azure
code test window, the shaded hour from the forecast figure, in real time. Each minute it sends that minute's requests,
scaled to the measured capacity, to the least-loaded ready replica, asks the policy for the replica count three minutes
ahead, and starts replicas or, after five minutes of lower demand, drains and stops them. Results: [[REPLAY]] — the lead
fills in the measured p95 TTFT, SLO attainment and replica-minutes for reactive, online q0.9 LSTM and hybrid, and the
one-line interpretation of whether the simulated ordering holds.
""", subtitle="60-min Azure code ramp · Qwen3.5-9B · engine: [[REPLAY]]")
    bullets(s, LM, TOP + 0.3, 5.4, 4.2, [
        "Replica = server process pinned to one GPU; ready when health endpoint answers",
        "Replays the shaded hour of the Azure code test window in real time",
        "Least-loaded routing; policy decides replicas 3 min ahead",
        "Scale down only after 5 min of lower demand (drain, then stop)",
    ], size=17, gap=12)
    table(s, LM + 5.8, TOP + 0.3, 6.3, [
        ["Policy", "p95 TTFT (s)", "SLO attainment (%)", "Replica-min"],
        ["Reactive", "[[REPLAY]]", "[[REPLAY]]", "[[REPLAY]]"],
        ["LSTM q0.9 (online)", "[[REPLAY]]", "[[REPLAY]]", "[[REPLAY]]"],
        ["Hybrid", "[[REPLAY]]", "[[REPLAY]]", "[[REPLAY]]"],
    ], [1.9, 1.4, 1.7, 1.3], size=14, row_h=0.6, hl_rows=(3,))
    box(s, LM + 5.8, TOP + 2.95, 6.3, 2.3, "Result", [
        "[[REPLAY]] measured cold start; does hybrid ≥ reactive hold with real replicas?",
    ], fill=WARN_LT, hcolor=WARN, hsize=18, bsize=16)

    # 17 ── Live demo ------------------------------------------------------------------------------
    s = d.slide(
        "Live demo: the dashboard shows load, capacity and forecast minute by minute",
        """
Now a short live demo. The replay controller writes its state every trace minute, and a small FastAPI dashboard reads
those files and draws them. Watch three things. First, the top chart: the actual token load, the capacity of the ready
replicas, and the forecast. With reactive scaling you will see capacity follow load with a delay; with the hybrid the
capacity rises before the ramp. Second, the replica count, including replicas that are still cold-starting. Third,
the p95 time to first token against the 2-second SLO line; the KPI tiles show the share of minutes within the SLO and
the worst p95. If the live GPU run is not available in the room, we show the recorded run from the same files.
""")
    box(s, LM, TOP + 0.2, 5.5, 2.3, "Run it", [
        "python src/serving/dashboard.py --dir out/serving --port 8050",
        "open http://127.0.0.1:8050",
    ], hsize=20, bsize=16)
    bullets(s, LM, TOP + 2.8, 5.5, 2.4, [
        "Reads out/serving/live_*.json, written every trace minute",
        "Fallback: recorded run from the same files",
    ], size=16, gap=10)
    # mock dashboard panels
    px, pw = LM + 5.9, 6.2
    rect(s, px, TOP + 0.2, pw, 5.05, CARD, LINE, MSO_SHAPE.ROUNDED_RECTANGLE)
    panels = [("Token load vs capacity vs forecast", ACCENT), ("Replicas (ready / starting)", INK),
              ("p95 TTFT vs 2 s SLO", WARN)]
    for i, (lab, col) in enumerate(panels):
        yy = TOP + 0.4 + i * 1.6
        rect(s, px + 0.2, yy, pw - 0.4, 1.4, WHITE, LINE)
        rect(s, px + 0.2, yy, 0.08, 1.4, col)
        text(s, px + 0.4, yy + 0.05, pw - 0.7, 0.45, [dict(t=lab, size=16, bold=True, color=col)])
        text(s, px + 0.4, yy + 0.55, pw - 0.7, 0.75,
             [dict(t=["what to watch: capacity rises before the ramp with hybrid",
                      "includes replicas still cold-starting",
                      "KPI tiles: % minutes within SLO, worst p95"][i], size=14, color=MUTED)])

    # 18 ── Key insight -----------------------------------------------------------------------------
    s = d.slide(
        "Accuracy ≠ autoscaling quality: mean forecasts under-predict spikes; quantile + hybrid fixes it",
        """
If you remember one thing from this talk, it is this slide. Forecast accuracy and autoscaling quality diverge. A model
trained to be right on average under-predicts the spikes, and spikes are exactly where an autoscaler fails. On BurstGPT
the model with the best MAE gave the worst autoscaler, and every mean-forecast autoscaler was worse than simply reacting.
The fix is to change the objective, not the model: train the same LSTM for the 0.9 quantile with the pinball loss, and
take the maximum with the reactive rule. Its MAE is worse on purpose, but the resulting policy is provably never below
reactive scaling and in our simulation it improved SLO attainment on all three traces for a few percent more
replica-hours. Evaluate forecasts by the decision they drive, not only by MAE.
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
    rect(s, LM, TOP + 4.15, CW, 1.1, ACCENT)
    text(s, LM, TOP + 4.15, CW, 1.1, [dict(
        t="Judge a forecast by the scaling decision it drives, not only by its MAE.", size=22, bold=True,
        color=WHITE)], align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)

    # 19 ── Limitations ----------------------------------------------------------------------------
    s = d.slide(
        "Limitations: the statistics come from simulation; the GPU replay validates the mechanism",
        """
We want to be clear about what our results do and do not show. The real-GPU replay covers one one-hour window and at
most two replicas, so it validates the mechanism; the statistics come from simulation. The simulator is a fluid queue
with a fixed per-replica capacity in tokens per minute and a cold start equal to the forecast horizon; it ignores that
prefill and decode tokens cost differently and ignores request-level batching. The Azure traces cover one week each, so
their test sets are only 1,296 minutes, and BurstGPT's test window carries much less load than its training window.
Finally, the EMR numbers are one run per configuration on spot or on-demand workers, and the explanation of the
superlinear per-request speedup is an interpretation, not a measurement.
""")
    lims = [
        ("Replay scope", "One 1-hour window, ≤ 2 replicas → validates mechanism, not statistics"),
        ("Simulator", "Fluid queue, fixed tokens/min capacity, cold start = horizon; prefill = decode cost; no batching effects"),
        ("Data", "Azure: 1 week each → 1,296 test minutes; BurstGPT test window = regime shift (3.0k vs 14.9k tok/min)"),
        ("EMR", "One run per configuration (spot/on-demand); superlinear speedup explanation not instrumented"),
    ]
    for i, (h, b) in enumerate(lims):
        cx = LM + (i % 2) * 6.15
        cy = TOP + 0.2 + (i // 2) * 2.6
        box(s, cx, cy, 5.95, 2.4, h, b, hsize=20, bsize=17)

    # 20 ── Conclusion --------------------------------------------------------------------------------
    s = d.slide(
        "Conclusion: Spark + PyTorch forecast token load at scale, and the quantile hybrid makes it safe to act on",
        """
To conclude. InferFlow forecasts LLM token load from 54.7 million public requests with a Spark pipeline on AWS EMR and
uses the forecasts to autoscale GPU replicas. Spark DataFrames carry the data-parallel ETL, feature engineering and
MLlib training, and scale from 3.1 to 18.9 times end to end; TorchDistributor connects them to PyTorch DDP without loss
of accuracy. Our main finding is that accuracy and autoscaling quality diverge, and that a 0.9-quantile LSTM combined
with the reactive rule gives a policy that is never below reactive scaling and improved SLO attainment by 0.47 to 2.16
points. Real GPU measurements confirm that cold starts on the order of a minute are real. Future work: a longer replay
with more replicas, a capacity model that separates prefill and decode, and choosing the quantile from the SLO target.
""")
    bullets(s, LM, TOP + 0.2, 7.3, 4.0, [
        "Spark DataFrames: ETL, features, MLlib on 54.7M requests; 3.1×–18.9× on EMR",
        "TorchDistributor → PyTorch DDP: 1.62× at 4 procs, MAE unchanged",
        "Mean forecasts under-predict spikes; quantile + hybrid: +0.47 to +2.16 pp SLO",
        "Real GPUs: vLLM cold start ~69 s → forecasting is necessary",
    ], size=19, gap=14)
    box(s, LM + 7.7, TOP + 0.2, 4.4, 4.0, "Future work", [
        "Longer real-GPU replay with more replicas",
        "Capacity model separating prefill and decode tokens",
        "Choose the quantile from the SLO target",
    ], fill=ACCENT_LT, hsize=20, bsize=16)
    text(s, LM, TOP + 4.5, CW, 0.6, [dict(t=REPO, size=16, color=ACCENT, bold=True)], align=PP_ALIGN.CENTER)

    # 21 ── Contributions + Q&A -------------------------------------------------------------------------
    s = d.slide(
        "Individual contributions — and thank you",
        """
Finally, our individual contributions. [[CONTRIB]] — each of us summarises in one or two sentences what we built:
the Spark pipeline and EMR runs, the models and the distributed LSTM, the simulator and policies, the GPU serving and
replay, and the paper. All code, the EMR scripts, result files and reproduction steps are in the repository on screen.
Thank you for listening; we are happy to take questions.
""")
    for i, name in enumerate(["Pushkal Vashist (202608447)", "Lee Si Jie Joden (202608439)"]):
        box(s, LM + i * 6.15, TOP + 0.2, 5.95, 3.0, name, ["[[CONTRIB]]"], hsize=22, bsize=18)
    rect(s, LM, TOP + 3.5, CW, 1.7, ACCENT_LT, None, MSO_SHAPE.ROUNDED_RECTANGLE)
    text(s, LM, TOP + 3.55, CW, 1.6, [
        dict(t="Thank you — questions?", size=30, bold=True, color=ACCENT),
        dict(t="Code, EMR scripts, results, reproduction steps: " + REPO, size=15, space=6),
    ], align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)

    return d


def main():
    d = build()
    os.makedirs(HERE, exist_ok=True)
    d.prs.save(OUT)
    # verify: reload, count slides, every slide has notes, shapes inside slide bounds
    prs = Presentation(OUT)
    problems = []
    W, H = prs.slide_width, prs.slide_height
    for i, sl in enumerate(prs.slides, 1):
        notes = sl.notes_slide.notes_text_frame.text if sl.has_notes_slide else ""
        if len(notes.split()) < 40:
            problems.append(f"slide {i}: speaker notes too short")
        for sh in sl.shapes:
            if sh.left < 0 or sh.top < 0 or sh.left + sh.width > W + Emu(10) or sh.top + sh.height > H + Emu(10):
                problems.append(f"slide {i}: shape '{sh.name}' outside slide bounds")
    words = sum(len(sl.notes_slide.notes_text_frame.text.split()) for sl in prs.slides)
    print(f"saved {OUT}")
    print(f"slides: {len(prs.slides)}  speaker-note words: {words} (~{words / 130:.0f} min at 130 wpm)")
    for i, sl in enumerate(prs.slides, 1):
        title = next((sh.text_frame.text for sh in sl.shapes if sh.has_text_frame and sh.text_frame.text
                      and sh.top < Emu(Inches(1.3)) and len(sh.text_frame.text) > 12), "")
        print(f"{i:2d}. {title}")
    for w in FIT_WARNINGS + problems:
        print("WARN", w)
    if FIT_WARNINGS or problems:
        sys.exit(1)


if __name__ == "__main__":
    main()
