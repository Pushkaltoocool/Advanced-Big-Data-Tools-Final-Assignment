"""InferFlow full system architecture, as built (AWS reference-architecture style).

    python src/figures/architecture_full.py            # writes figures/architecture_full.png (+ .html)

Laid out in HTML/SVG and rendered with Playwright's Chromium. Icons are the AWS Architecture Icons
and other icons bundled with the `diagrams` package. Every box and arrow is something that ran:
see README sections (a)-(g2) and aws/, serving_box/, src/serving/.
"""
import base64
import os

import diagrams

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RES = os.path.abspath(os.path.join(os.path.dirname(diagrams.__file__), "..", "resources"))
OUT = os.path.join(ROOT, "figures", "architecture_full")
W, H = 2600, 1760

INK, GREY, BLUE, ORANGE, RED, GREEN = "#232F3E", "#545B64", "#147EBA", "#E07B00", "#D13212", "#1D8102"


def uri(rel):
    with open(os.path.join(RES, rel), "rb") as f:
        return "data:image/png;base64," + base64.b64encode(f.read()).decode()


HTML, SVG = [], []


def box(x, y, w, h, label, color="#879196", dash=False, fill="none", tag=None, label_color=None, lw=2):
    style = f"left:{x}px;top:{y}px;width:{w}px;height:{h}px;border:{lw}px {'dashed' if dash else 'solid'} {color};background:{fill}"
    HTML.append(f'<div class="box" style="{style}"></div>')
    if tag:   # black tag with an icon, like "AWS Cloud"
        HTML.append(f'<div class="tag" style="left:{x}px;top:{y}px;background:{tag}">{label}</div>')
    elif label:
        HTML.append(f'<div class="glabel" style="left:{x + 12}px;top:{y + 8}px;color:{label_color or color}">{label}</div>')


def node(icon, cx, cy, title, sub="", size=96, width=250):
    HTML.append(f'<img src="{uri(icon)}" style="position:absolute;left:{cx - size / 2}px;top:{cy - size / 2}px;'
                f'width:{size}px;height:{size}px">')
    HTML.append(f'<div class="nlabel" style="left:{cx - width / 2}px;top:{cy + size / 2 + 8}px;width:{width}px">'
                f'<b>{title}</b><br><span>{sub}</span></div>')


def chip(x, y, w, h, n, txt, color=ORANGE):
    HTML.append(f'<div class="chip" style="left:{x}px;top:{y}px;width:{w}px;height:{h}px;border-color:{color}">'
                f'<i style="background:{color}">{n}</i>{txt}</div>')


def note(x, y, w, txt, size=15, color=GREY, align="left", weight=400):
    HTML.append(f'<div class="note" style="left:{x}px;top:{y}px;width:{w}px;font-size:{size}px;color:{color};'
                f'text-align:{align};font-weight:{weight}">{txt}</div>')


def arrow(pts, label=None, lx=None, ly=None, n=None, color=INK, dash=False, lw=220):
    d = " ".join(f"{x},{y}" for x, y in pts)
    SVG.append(f'<polyline points="{d}" fill="none" stroke="{color}" stroke-width="2.6" '
               f'{"stroke-dasharray=\"8 6\"" if dash else ""} marker-end="url(#a)"/>')
    if label:
        badge = f'<i>{n}</i>' if n else ""
        HTML.append(f'<div class="alabel" style="left:{lx}px;top:{ly}px;max-width:{lw}px">{badge}{label}</div>')


# ---------------------------------------------------------------------------------------------- layout
HTML.append(f'<div class="title" style="left:40px;top:28px">InferFlow: system architecture, as built</div>')
note(40, 74, 1900, "Forecast per-minute LLM token load with Spark, then add GPU replicas one cold start before the "
                   "traffic arrives. Numbers are from the runs reported in the paper (Dec 2026).", 18)

# public traces ("systems of record")
box(40, 120, 340, 480, "Public LLM traces", color="#000", tag="#000")
node("onprem/vcs/github.png", 210, 235, "BurstGPT v2.0", "10.6M requests, 121 days")
node("aws/general/generic-database.png", 210, 455, "Azure LLM Inference 2024", "code 16.8M + conversation 27.3M")

# AWS cloud + region
box(430, 120, 2130, 1015, "AWS Cloud", color=INK, tag=INK, lw=2)
box(468, 172, 2060, 935, "Region ap-northeast-2 (Seoul)", color=BLUE, dash=True)

# lane 1: data lake + Spark on EMR + observability
box(500, 222, 2000, 425, "Big-data pipeline", color="#AAB7B8", fill="#FAFBFB", label_color=GREY)
node("aws/storage/simple-storage-service-s3.png", 640, 370, "Data lake: raw", "Amazon S3 raw/<br>54.7M requests (CSV)")
box(805, 258, 865, 370, "Amazon EMR 7.12, Spark 3.5.6", color=ORANGE, dash=True)
node("aws/analytics/emr.png", 915, 370, "Primary node", "m5.xlarge<br>Spark driver", width=190)
node("aws/compute/ec2-spot-instance.png", 1125, 370, "Core workers", "1 to 6 x m5.xlarge<br>spot or on-demand", width=200)
steps = ["Unify schema, verify row counts", "60 s buckets, zero-filled grid", "41 token-aware features",
         "Chronological 70/15/15 split", "MLlib LR, RF, GBT + baselines"]
for i, t in enumerate(steps):
    chip(1262, 300 + i * 58, 390, 46, i + 1, t)
note(820, 590, 840, "Launched from the laptop with aws/emr_benchmark.sh; 3 repeats at 3 and 6 workers", 14)
node("aws/storage/simple-storage-service-s3-bucket-with-objects.png", 1805, 370, "Data lake: curated",
     "Amazon S3 out/<br>Parquet series, features,<br>metrics, predictions")
box(1985, 258, 495, 370, "Observability", color="#AAB7B8", label_color=GREY)
node("aws/management/cloudwatch.png", 2185, 380, "Amazon CloudWatch", "executor CPU, memory", width=210)
node("onprem/analytics/spark.png", 2385, 380, "Spark History Server", "persistent UI: stages,<br>GC, spill", width=190)

# lane 2: GPU serving on EC2
box(500, 665, 2000, 412, "GPU serving on Amazon EC2 (default VPC)", color="#AAB7B8", fill="#FAFBFB", label_color=GREY)
node("aws/compute/ec2-ami.png", 640, 815, "Golden image", "AMI inferflow-qwen35-9b<br>vLLM + model weights")
box(790, 705, 1110, 345, "Security group inferflow-gpu: ports 22, 8000, 8080 open to the operator IP only",
    color=RED, dash=True)
node("aws/compute/ec2-instance.png", 950, 830, "Replica 1 (always on)", "g6.2xlarge on-demand<br>NVIDIA L4 24 GB")
node("aws/compute/ec2-spot-instance.png", 1290, 830, "Replica 2", "g6.2xlarge persistent spot<br>NVIDIA L4 24 GB")
node("aws/compute/ec2-spot-instance.png", 1630, 830, "Replica 3", "g6.2xlarge persistent spot<br>NVIDIA L4 24 GB")
note(810, 985, 1070, "Each VM serves Qwen3.5-9B with vLLM (FP8) on :8000, OpenAI-compatible API. "
                     "Capacity at the SLO 80,344 tok/min; VM cold start 131 to 136 s; a spot VM restarted minutes "
                     "after a stop took 480 s or failed (no capacity).", 14, align="center")
node("aws/security/single-sign-on.png", 2150, 830, "IAM Identity Center", "SSO profile for the CLI", width=210)
node("aws/security/identity-and-access-management-iam-role.png", 2370, 830, "IAM roles", "EMR default roles,<br>instance profile", width=200)

# operator laptop
box(430, 1185, 1600, 545, "Operator laptop (Windows, i7-1185G7, 8 threads)", color="#000", tag="#000")
LY = 1335
node("onprem/analytics/spark.png", 560, LY, "Spark local[8]", "same PySpark script", width=200)
node("programming/language/python.png", 830, LY, "LSTM forecaster", "mean (MSE) or q0.9 (pinball);<br>TorchDistributor DDP, 1 to 4 procs", width=250)
node("programming/language/python.png", 1100, LY, "Autoscaling simulator", "fluid queue, 248 one-hour<br>windows, 3 traces", width=240)
node("aws/compute/ec2-auto-scaling.png", 1370, LY, "replay.py controller", "every trace minute:<br>max(reactive, q0.9) replicas", width=250)
node("programming/language/python.png", 1640, LY, "loadgen.py", "capacity sweep:<br>p95 TTFT &le; 2 s", width=220)
node("programming/framework/fastapi.png", 1905, LY, "Dashboard, demo.py", "FastAPI + Chart.js<br>live view and playback", width=220)
arrow([(612, LY), (776, LY)], "series", 655, LY - 34)
arrow([(884, LY), (1046, LY)], "forecasts", 920, LY - 34)
arrow([(1154, LY), (1316, LY)], "policy, q", 1190, LY - 34)
arrow([(1588, LY), (1424, LY)], "capacity", 1468, LY - 34)

note(470, 1560, 820, "<b>Outputs:</b> model_azure_code_lstm_q90_h3.pt, simulator tables, replay_*.json and "
                     "live_*.json, paper and deck figures", 15)

# on-prem GPU server
box(2080, 1185, 480, 545, "On-prem GPU server", color="#000", tag="#000")
node("onprem/compute/server.png", 2205, LY, "2 x Radeon AI PRO R9700", "32 GB each, Ryzen 9 9950X3D", width=220)
node("onprem/container/docker.png", 2440, LY, "vLLM BF16 in Docker", "one container per GPU", width=200)
note(2100, 1500, 440, "Capacity 193,784 tok/min per GPU (2.4x an L4); cold start about 69 s; every policy met the SLO",
     14, align="center")

# audience + results
node("aws/general/users.png", 205, 1335, "Audience", "watches the demo", width=200)
box(40, 1560, 340, 170, "", color="#AAB7B8", fill="#F2F8F2")
note(56, 1572, 315, "<b>Results at a glance</b><br>EMR: 3.1x to 18.9x at 6 workers<br>DDP: 1.62x at 4 processes, same MAE"
                    "<br>Hybrid vs reactive: +0.47 to +2.16 pp SLO<br>AWS replay: 27 to 1 late replies, +2.6% cost",
     15, INK)

# ---------------------------------------------------------------------------------------------- flows
arrow([(262, 235), (400, 235), (400, 370), (586, 370)], "download,<br>aws s3 cp", 300, 262, n=1)
arrow([(262, 455), (400, 455), (400, 370)])
arrow([(690, 370), (861, 370)], "read raw/", 712, 336, n=2)
arrow([(967, 370), (1071, 370)], "tasks", 992, 336)
arrow([(1670, 370), (1751, 370)], "write", 1676, 336, n=3)
arrow([(1237, 258), (1237, 240), (2185, 240), (2185, 326)], "metrics, event logs", 1700, 210, n=4, lw=260)
arrow([(1855, 400), (1945, 400), (1945, 1182)], "aws s3 sync<br>out/ to laptop", 1957, 1142, n=5)
arrow([(330, 600), (330, 1255), (560, 1255), (560, 1281)], "local copy for<br>laptop runs", 342, 1150)
arrow([(1370, 1281), (1370, 1053)], "start / stop VMs (EC2 API);<br>replay trace requests, TTFT", 1105, 1142, n=6, lw=260)
arrow([(1640, 1281), (1640, 1053)], "capacity sweep<br>at the SLO", 1652, 1142, n=7)
arrow([(690, 815), (786, 815)], "bake,<br>clone", 700, 760)
arrow([(1350, 1452), (1350, 1640), (2077, 1640)], "proc backend: docker run / rm per replica, same requests",
      1420, 1606, n=8, lw=600)
arrow([(1390, 1452), (1390, 1500), (1905, 1500), (1905, 1456)], "live_*.json, replay_*.json", 1540, 1466, n=9)
arrow([(262, 1335), (427, 1335)], "demo", 312, 1300)

svg = (f'<svg width="{W}" height="{H}" style="position:absolute;left:0;top:0;z-index:1"><defs><marker id="a" '
       f'viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
       f'<path d="M0,0 L10,5 L0,10 z" fill="{INK}"/></marker></defs>{"".join(SVG)}</svg>')
CSS = f"""
body{{margin:0}} #c{{position:relative;width:{W}px;height:{H}px;background:#fff;font-family:'Segoe UI',Arial,sans-serif;color:{INK}}}
.box{{position:absolute;box-sizing:border-box;border-radius:2px;z-index:0}}
.tag,.glabel,.nlabel,.chip,.note,.alabel,.title,img{{z-index:2}}
.tag{{position:absolute;color:#fff;font-weight:700;font-size:19px;padding:7px 14px}}
.glabel{{position:absolute;font-weight:700;font-size:18px}}
.nlabel{{position:absolute;text-align:center;font-size:15px;line-height:1.25;color:{GREY}}}
.nlabel b{{color:{INK};font-size:17px}}
.chip{{position:absolute;box-sizing:border-box;border:2px solid;border-radius:6px;background:#fff;font-size:16px;
  display:flex;align-items:center;padding-left:6px}}
.chip i{{font-style:normal;color:#fff;font-weight:700;border-radius:50%;width:24px;height:24px;display:inline-flex;
  align-items:center;justify-content:center;margin-right:10px;font-size:14px;flex:none}}
.note{{position:absolute;line-height:1.35}}
.alabel{{position:absolute;font-size:14px;line-height:1.25;color:{INK};background:rgba(255,255,255,.92);padding:1px 4px}}
.alabel i{{font-style:normal;background:{BLUE};color:#fff;border-radius:50%;display:inline-flex;width:22px;height:22px;
  align-items:center;justify-content:center;font-weight:700;margin-right:6px;font-size:13px}}
.title{{position:absolute;font-size:34px;font-weight:700}}
"""


def main():
    doc = f'<!DOCTYPE html><html><head><meta charset="utf-8"><style>{CSS}</style></head><body><div id="c">' \
          f'{svg}{"".join(HTML)}</div></body></html>'
    with open(OUT + ".html", "w", encoding="utf-8") as f:
        f.write(doc)
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": W, "height": H}, device_scale_factor=1.5)
        pg.set_content(doc)
        pg.locator("#c").screenshot(path=OUT + ".png")
        b.close()
    print("wrote", OUT + ".png")


if __name__ == "__main__":
    main()
