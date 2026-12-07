"""InferFlow AWS solution architecture (AWS reference-architecture style).

python src/figures/architecture.py figures/architecture.png
"""
import os
import sys

import diagrams
import matplotlib.pyplot as plt
from matplotlib.offsetbox import AnnotationBbox, OffsetImage
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch
from PIL import Image

ICON = os.path.abspath(os.path.join(os.path.dirname(diagrams.__file__), "..", "resources", "aws"))
OUT = sys.argv[1] if len(sys.argv) > 1 else "figures/architecture.png"
BG, INK, BLUE, GREY, PLAN = "#FCF1FC", "#13005D", "#147EBA", "#232F3E", "#7A6CC4"
DPI = 150

fig = plt.figure(figsize=(16, 9), dpi=DPI)
ax = fig.add_axes([0, 0, 1, 1]); ax.set_xlim(0, 160); ax.set_ylim(0, 90); ax.axis("off")
fig.patch.set_facecolor(BG)
S = 4.6  # icon half-size in data units (15 px per unit)


def icon(path, x, y, px=138):
    im = Image.open(os.path.join(ICON, path)).convert("RGBA")
    ax.add_artist(AnnotationBbox(OffsetImage(im, zoom=px / im.height * 72 / DPI), (x, y), frameon=False))


def node(path, x, y, name, role, n=None, planned=False):
    icon(path, x, y)
    ax.text(x, y - S - 1.4, name, ha="center", va="top", fontsize=12, color=GREY, fontweight="bold")
    ax.text(x, y - S - 4.0, role, ha="center", va="top", fontsize=10.5, color=GREY, style="italic", linespacing=1.2)
    if n is not None:
        badge(n, x + S + 2.2, y + S + 0.6)
    if planned:
        ax.add_patch(FancyBboxPatch((x - 10.6, y - 16), 21.2, 24, boxstyle="round,pad=0,rounding_size=1.2",
                                    fill=False, ec=PLAN, lw=1.5, ls=(0, (4, 3))))


def badge(n, x, y):
    ax.add_patch(FancyBboxPatch((x - 1.7, y - 1.7), 3.4, 3.4, boxstyle="round,pad=0,rounding_size=0.5", fc=BLUE, ec="none"))
    ax.text(x, y, str(n), ha="center", va="center", color="white", fontsize=13, fontweight="bold")


def arrow(p, q, dashed=False, label=None, lpos=0.5, loff=(0, 1.4)):
    ax.add_patch(FancyArrowPatch(p, q, arrowstyle="-|>", mutation_scale=15, lw=1.5, shrinkA=0, shrinkB=0,
                                 color=PLAN if dashed else GREY, ls=(0, (5, 4)) if dashed else "-"))
    if label:
        x = p[0] + (q[0] - p[0]) * lpos + loff[0]; y = p[1] + (q[1] - p[1]) * lpos + loff[1]
        ax.text(x, y, label, ha="center", va="bottom", fontsize=9.5, color=GREY, style="italic")


def box(x, y, w, h, label, dashed=False):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="square,pad=0", fill=False, ec=GREY, lw=1.6,
                                ls=(0, (5, 4)) if dashed else "-"))
    ax.text(x + 1.5, y + h - 2.4, label, va="center", fontsize=13.5, color=GREY, fontweight="bold")


# columns / rows
C = [47, 72, 97, 122, 147]
R1, R2 = 60, 25

# ---- public traces -----------------------------------------------------------------------------
box(2, 12, 29, 64, "public LLM traces")
badge(1, 27.3, 73.6)
icon("general/users.png", 16.5, 62, px=110)
ax.text(16.5, 55.3, "LLM service users", ha="center", fontsize=10.5, color=GREY)
ax.text(16.5, 46, "BurstGPT v2.0", ha="center", fontsize=11.5, color=GREY, fontweight="bold")
ax.text(16.5, 43.6, "5.29M requests · 121 days", ha="center", va="top", fontsize=10.5, color=GREY)
ax.text(16.5, 35, "Azure LLM Inference 2024", ha="center", fontsize=11.5, color=GREY, fontweight="bold")
ax.text(16.5, 32.6, "44.11M requests · 2 × 1 week", ha="center", va="top", fontsize=10.5, color=GREY)
ax.text(16.5, 21, "2.0 GB CSV\n49.4M requests", ha="center", va="center", fontsize=12, color=INK, fontweight="bold", linespacing=1.3)

# ---- AWS cloud -----------------------------------------------------------------------------------
box(35, 5, 123, 81, "AWS Cloud · ap-northeast-2 (Seoul)")

node("storage/simple-storage-service-s3.png", C[0], R1, "Amazon S3", "raw traces (CSV)", n=2)
node("analytics/emr.png", C[1], R1, "Amazon EMR", "Spark ETL: 60 s buckets,\nlags + rolling features", n=3)
node("storage/simple-storage-service-s3.png", C[2], R1, "Amazon S3", "curated Parquet:\nseries + features")
node("analytics/emr.png", C[3], R1, "Spark MLlib on EMR", "LR · RF · GBT\nvs. persistence", n=4)
node("compute/ec2.png", C[4], R1, "EC2 g5.xlarge (A10G)", "GPU profiling: tokens/s,\nTTFT, P95 · final", n=8, planned=True)

node("management/cloudwatch.png", C[1], R2, "EMR logs · Cost Explorer", "step timings, Spark UI,\n$ per run", n=7)
node("ml/deep-learning-amis.png", C[2], R2, "LSTM (PyTorch)", "60-min look-back\nCPU today, GPU final", n=5)
node("storage/simple-storage-service-s3.png", C[3], R2, "Amazon S3", "forecasts, metrics,\nbenchmark reports")
node("management/auto-scaling.png", C[4], R2, "Autoscaling simulator", "forecast → GPU replicas;\nSLO + cost per policy", n=6)

g = S + 1.2  # gap from icon centre to arrow end
arrow((31.5, R1), (C[0] - g, R1), label="download", lpos=0.45, loff=(0, 2.0))
for a, b in zip(C[:3], C[1:4]):
    arrow((a + g, R1), (b - g, R1))
arrow((C[1], R1 - 11.5), (C[1], R2 + g))           # EMR -> logs
arrow((C[2], R1 - 11.5), (C[2], R2 + g))           # Parquet -> LSTM
arrow((C[3], R1 - 11.5), (C[3], R2 + g))           # MLlib -> results
arrow((C[2] + g, R2), (C[3] - g, R2))              # LSTM -> results
arrow((C[3] + g, R2), (C[4] - g, R2))              # results -> simulator
arrow((C[4], R1 - 15.8), (C[4], R2 + g), dashed=True)   # GPU capacity -> simulator

ax.text(C[0], R2 + 3, "EMR cluster", ha="center", fontsize=11.5, color=GREY, fontweight="bold")
ax.text(C[0], R2 + 0.6, "1 m5.xlarge primary\n+ 1 / 2 / 4 m5.xlarge\nspot workers\nidle auto-terminate", ha="center",
        va="top", fontsize=10.5, color=GREY, linespacing=1.3)

ax.plot([118, 122.5], [9.2, 9.2], color=PLAN, lw=1.5, ls=(0, (4, 3)))
ax.text(123.5, 9.2, "planned for the final review", va="center", fontsize=10, color=PLAN, style="italic")

os.makedirs(os.path.dirname(OUT) or ".", exist_ok=True)
fig.savefig(OUT, facecolor=BG)
print("wrote", OUT)
