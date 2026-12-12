"""Build the InferFlow slide template: sample layouts + a pantry of the cast, marks and colours.

    python slides/art/make_art.py        # (re)draw the mascots and icons first, if changed
    python slides/build_template.py      # writes slides/InferFlow-slide-template.pptx

Theme "InferFlow console": slides borrow the replay dashboard's look (dark app bar, white panels
on a dot grid, green = capacity / ours, amber = forecast / reactive, red = late) and a cast of
flat mascots: Gigi the GPU, Scout the meerkat (our forecaster), the Tokens (traffic) and Sparky (Spark).
Copy anything from the pantry pages; delete them before presenting.
"""
import os

from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN

import build_deck as bd
from build_deck import (ACCENT, ACCENT_LT, BLUE, CARD, CW, DIM, INK, LINE, LM, MUTED, NAVY, PANEL,
                        RED, SH, SOFT, SW, TOP, WARN, WARN_LT, WHITE, RGBColor, art, box, bullets, pill,
                        rect, stat, table, text)

OUT = os.path.join(bd.HERE, "InferFlow-slide-template.pptx")
NOTE = "Template sample. Replace the placeholder text; keep one idea per slide."


def build():
    d = bd.Deck()

    # Title
    s = d.dark(NOTE)
    d.appbar(s, dark=True)
    pill(s, 0.9, 1.3, "Final presentation  ·  Group 03", PANEL, color=DIM, size=12)
    text(s, 0.8, 1.75, 8.0, 1.2, [dict(t="Project name", size=66, bold=True, color=WHITE)])
    text(s, 0.8, 2.95, 7.4, 1.3, [dict(t="One line on what it does and why it matters", size=26, color=SOFT)])
    text(s, 0.8, 4.45, 7.6, 1.2, [dict(t="Names · student IDs", size=17, bold=True, color=SOFT),
                                  dict(t="Course · university · lecturer", size=14, color=DIM, space=6)])
    art(s, "motif", 8.3, 1.1, w=4.6)
    art(s, "tokens_rush", 7.75, 4.15, h=1.7)
    art(s, "scout_binoculars", 9.3, 3.05, h=3.1)
    art(s, "gpu_ready", 11.35, 4.3, h=1.75)
    art(s, "gpu_boot", 11.95, 3.0, h=1.15)

    # Meet the cast
    s = d.slide("Meet the cast", NOTE)
    cast = [("gpu_ready", "Gigi", "A GPU replica. Green when serving, grey while booting, red when overloaded.",
             ACCENT_LT),
            ("scout_binoculars", "Scout", "Our forecaster: a meerkat on lookout for the next spike.", WARN_LT),
            ("tokens", "The Tokens", "The traffic. Calm, rushing, or late and cross about it.",
             RGBColor(0xEC, 0xF1, 0xFF)),
            ("sparky", "Sparky", "The Spark pipeline: ETL, features, MLlib.", RGBColor(0xFF, 0xF4, 0xDC))]
    for i, (a, n, b, f) in enumerate(cast):
        x = LM + i * 3.07
        rect(s, x, TOP + 0.3, 2.85, 4.6, f, None, MSO_SHAPE.ROUNDED_RECTANGLE)
        art(s, a, x + 0.5, TOP + 0.55, h=1.85)
        text(s, x + 0.15, TOP + 2.6, 2.55, 2.2, [dict(t=n, size=20, bold=True),
                                                  dict(t=b, size=14, color=MUTED, space=4)])

    # Section divider
    d.section(1, "Section title goes here", "One line on what this part answers", NOTE,
              [("sparky", 9.2, 1.6, 2.3), ("icon_bucket", 10.9, 3.75, 1.6), ("tokens", 8.6, 4.2, 1.5)])

    # Title + text + callout panel
    s = d.slide("Title and text, with a takeaway panel", NOTE, subtitle="Subtitle: where the numbers come from")
    bullets(s, LM, TOP + 0.3, 7.2, 4.0, ["Body text in Segoe UI, 18–20 pt",
                                          "Keep to one idea per slide",
                                          "Colour = meaning: green ours/capacity, amber forecast/reactive, red late"],
            size=19)
    box(s, LM + 7.6, TOP + 0.3, 4.5, 2.6, "The takeaway", ["One sentence the audience should remember."],
        fill=ACCENT_LT, hsize=20, bsize=16)
    box(s, LM + 7.6, TOP + 3.1, 4.5, 1.8, "A caveat", ["A second, smaller point."], fill=WARN_LT,
        hcolor=WARN, hsize=18, bsize=15)
    art(s, "scout_point", LM + 5.6, TOP + 3.3, h=1.9)

    # Figure panel
    s = d.slide("A chart on a dashboard panel", NOTE, subtitle="Caption: what was measured, on what data")
    rect(s, LM, TOP + 0.1, 8.0, 5.1, CARD, LINE, MSO_SHAPE.ROUNDED_RECTANGLE)
    text(s, LM, TOP + 2.3, 8.0, 0.6, [dict(t="image(s, 'your_figure', ...) places a PNG on this panel",
                                         size=14, color=MUTED, italic=True)], align=PP_ALIGN.CENTER)
    stat(s, LM + 8.4, TOP + 0.1, 3.7, 2.4, "99.98%", "the number that matters")
    stat(s, LM + 8.4, TOP + 2.75, 3.7, 2.4, "27 → 1", "a before → after", color=WARN)

    # Two numbers
    s = d.slide("Two numbers, side by side", NOTE)
    text(s, LM + 0.4, TOP + 0.9, 5.0, 1.6, [dict(t="99.98%", size=80, bold=True, color=ACCENT)])
    text(s, LM + 0.5, TOP + 2.45, 5.0, 0.5, [dict(t="what it means", size=16, color=MUTED)])
    text(s, LM + 6.5, TOP + 0.9, 5.0, 1.6, [dict(t="27", size=80, bold=True, color=RED)])
    art(s, "mark_circle", LM + 5.95, TOP + 0.75, w=2.6)
    text(s, LM + 6.6, TOP + 2.45, 5.0, 0.5, [dict(t="what it means", size=16, color=MUTED)])
    art(s, "gpu_hot", LM + 9.6, TOP + 3.0, h=1.6)
    art(s, "gpu_ready", LM + 2.9, TOP + 3.0, h=1.6)

    # Checklist
    s = d.slide("A ticked-off list", NOTE)
    for i, t in enumerate(["First thing we promised", "Second thing we promised", "Third thing we promised"]):
        y = TOP + 0.4 + i * 1.05
        art(s, "mark_check", LM + 0.1, y + 0.05, h=0.55)
        text(s, LM + 0.8, y, 6.5, 0.9, [dict(t=t, size=22), dict(t="a short detail line", size=13, color=MUTED)])
    art(s, "mark_cross", LM + 0.1, TOP + 3.6, h=0.55)
    text(s, LM + 0.8, TOP + 3.55, 6.5, 0.9, [dict(t="Something we dropped, and why", size=22, color=MUTED)])
    box(s, LM + 7.8, TOP + 0.4, 4.3, 2.4, "Extras", ["Things you did that nobody asked for."], hsize=18, bsize=15)
    art(s, "sparky", LM + 9.2, TOP + 3.1, h=1.8)

    # Table
    s = d.slide("A table on a panel", NOTE)
    table(s, LM, TOP + 0.3, 7.6, [["Policy", "Late (> 2 s)", "≤ 2 s (%)", "Cost (USD)"],
                                  ["Reactive", "27", "99.40", "1.91"],
                                  ["Hybrid (ours)", "1", "99.98", "1.96"]],
          [2.4, 1.6, 1.6, 1.6], size=16, row_h=0.5, hl_rows=(2,), bold_cells={(2, 1), (2, 2)})
    box(s, LM + 8.0, TOP + 0.3, 4.1, 2.0, "Highlight the row", ["you shipped, in green."], fill=ACCENT_LT,
        hsize=18, bsize=15)
    art(s, "tokens_late", LM + 1.0, TOP + 2.6, h=1.8)
    art(s, "mark_arrow", LM + 3.0, TOP + 3.1, w=1.8)
    art(s, "tokens", LM + 5.0, TOP + 2.6, h=1.8)

    # Process flow
    s = d.slide("Four steps, one flow", NOTE)
    steps = [("icon_bucket", "Store", "raw traces in S3"), ("sparky", "Prepare", "Spark ETL + features"),
             ("scout_binoculars", "Forecast", "q0.9 LSTM"), ("gpu_ready", "Scale", "hybrid policy")]
    for i, (a, h, b) in enumerate(steps):
        x = LM + i * 3.1
        rect(s, x, TOP + 0.5, 2.7, 3.9, CARD, LINE, MSO_SHAPE.ROUNDED_RECTANGLE)
        art(s, a, x + 0.6, TOP + 0.75, h=1.5)
        text(s, x + 0.1, TOP + 2.4, 2.5, 1.6, [dict(t=h, size=20, bold=True, color=ACCENT),
                                                dict(t=b, size=15, color=MUTED, space=4)], align=PP_ALIGN.CENTER)
        if i < 3:
            bd.arrow(s, x + 2.75, TOP + 2.45, x + 3.05, TOP + 2.45)

    # Demo (dark)
    s = d.slide("Live demo", NOTE, subtitle="Over to the dashboard: python src/serving/demo.py", dark=True)
    rect(s, LM, TOP + 0.2, 7.6, 4.9, PANEL, None, MSO_SHAPE.ROUNDED_RECTANGLE)
    text(s, LM, TOP + 2.4, 7.6, 0.6, [dict(t="dashboard screenshot here (image(..., frame=False))", size=14,
                                         color=DIM, italic=True)], align=PP_ALIGN.CENTER)
    text(s, LM + 8.0, TOP + 0.3, 4.1, 2.5, [dict(t="What we will show", size=14, bold=True, color=DIM),
                                           dict(t="1. The spike at minute 3", size=17, color=SOFT, space=8),
                                           dict(t="2. Reactive boots too late", size=17, color=SOFT, space=6),
                                           dict(t="3. 27 vs 1 late responses", size=17, color=SOFT, space=6)])
    art(s, "gpu_wave", LM + 9.4, TOP + 3.1, h=1.9)

    # Thank you
    d.part = None
    s = d.dark(NOTE)
    d.appbar(s, dark=True)
    text(s, 0.8, 2.4, 7.0, 1.2, [dict(t="Thank you!", size=60, bold=True, color=WHITE)])
    text(s, 0.8, 3.65, 7.0, 0.6, [dict(t="Questions for the crew?", size=22, color=DIM)])
    art(s, "tokens", 7.3, 3.6, h=1.6)
    art(s, "scout", 8.8, 2.4, h=3.0)
    art(s, "gpu_wave", 10.9, 3.4, h=1.9)
    art(s, "sparky", 11.6, 1.3, h=1.3)

    # Pantry 1: the cast
    s = d.slide("Pantry 1 of 3 · the cast (copy from here; delete pantry pages before presenting)", NOTE)
    cast = ["gpu_ready", "gpu_wave", "gpu_boot", "gpu_hot", "scout", "scout_binoculars", "scout_point",
            "tokens", "tokens_rush", "tokens_late", "sparky"]
    for i, a in enumerate(cast):
        x, y = LM + (i % 6) * 2.0, TOP + 0.2 + (i // 6) * 2.6
        art(s, a, x + 0.1, y, h=1.7)
        text(s, x, y + 1.75, 1.9, 0.4, [dict(t=a, size=11, color=MUTED)], align=PP_ALIGN.CENTER)

    # Pantry 2: marks + icons
    s = d.slide("Pantry 2 of 3 · marks and icons", NOTE)
    marks = [("mark_check", 0.8, None), ("mark_cross", 0.8, None), ("mark_star", 0.8, None),
             ("mark_circle", None, 2.0), ("mark_arrow", None, 1.8), ("mark_underline", None, 2.0)]
    x = LM
    for a, h, w in marks:
        p = art(s, a, x, TOP + 0.4, h=h, w=w)
        x += p.width / 914400 + 0.3
    icons = ["icon_bucket", "icon_cloud", "icon_clock", "icon_chart", "icon_coin", "icon_server"]
    for i, a in enumerate(icons):
        art(s, a, LM + i * 2.0 + 0.1, TOP + 2.0, h=1.5)
        text(s, LM + i * 2.0, TOP + 3.55, 1.9, 0.4, [dict(t=a, size=11, color=MUTED)], align=PP_ALIGN.CENTER)
    art(s, "motif", LM, TOP + 4.1, w=4.2)
    text(s, LM + 4.4, TOP + 4.4, 7.0, 0.8, [dict(
        t="motif: traffic (grey) spikes, capacity (green) steps up late, the forecast (amber) saw it coming",
        size=13, color=MUTED)])

    # Pantry 3: colours + components
    s = d.slide("Pantry 3 of 3 · colours and components", NOTE)
    sw = [("Navy  #0F1419", NAVY, WHITE), ("Panel  #1E262F", PANEL, WHITE), ("Capacity  #238F6B", ACCENT, WHITE),
          ("Forecast  #D07A12", WARN, WHITE), ("Late  #E5534B", RED, WHITE), ("Info  #3B82F6", BLUE, WHITE),
          ("Ink  #17202A", INK, WHITE), ("Muted  #64748B", MUTED, WHITE)]
    for i, (n, c, tc) in enumerate(sw):
        x, y = LM + (i % 4) * 3.07, TOP + 0.2 + (i // 4) * 1.15
        rect(s, x, y, 2.85, 0.95, c, None, MSO_SHAPE.ROUNDED_RECTANGLE)
        text(s, x, y, 2.85, 0.95, [dict(t=n, size=14, bold=True, color=tc)], anchor=MSO_ANCHOR.MIDDLE,
             align=PP_ALIGN.CENTER)
    y = TOP + 2.75
    x = LM
    for label, col in [("Part 1 · Data at scale", RGBColor(0xDE, 0x8A, 0x0B)), ("Part 2 · Forecast → scaling", BLUE),
                       ("Part 3 · Scaling out", RGBColor(0x8B, 0x5C, 0xF6)), ("Part 4 · Real GPUs", ACCENT)]:
        x += pill(s, x, y, label, col, size=12) + 0.25
    box(s, LM, TOP + 3.4, 3.8, 1.8, "Panel (box)", ["White card, hairline border."], hsize=18, bsize=14)
    box(s, LM + 4.1, TOP + 3.4, 3.8, 1.8, "Ours / good", ["fill=ACCENT_LT"], fill=ACCENT_LT, hsize=18, bsize=14)
    stat(s, LM + 8.2, TOP + 3.4, 3.9, 1.8, "+2.16 pp", "stat(...) tile")
    return d


def main():
    d = build()
    d.prs.save(OUT)
    print(f"saved {OUT}  ({d.n} slides)")
    for w in bd.FIT_WARNINGS:
        print("WARN", w)


if __name__ == "__main__":
    main()
