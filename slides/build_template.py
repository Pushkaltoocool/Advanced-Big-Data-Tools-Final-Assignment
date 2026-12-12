"""Build the InferFlow "Arrivals" slide template: sample layouts plus a sign kit and a board kit.

    python slides/art/make_art.py        # (re)draw the pictograms and radar, if changed
    python slides/build_template.py      # writes slides/InferFlow-slide-template.pptx

The idea: InferFlow is an arrivals hall for LLM traffic. Load lands every minute and GPU replicas
must be cleared before it does. So the slides use airport wayfinding (yellow/black pictogram signs,
Bahnschrift), split-flap tiles for numbers, flight strips for panels and a radar for the forecast.
Status colours follow the replay dashboard: green = capacity / ours, amber = forecast / reactive,
red = late. Delete the two kit pages before presenting.
"""
import os

from pptx.enum.text import MSO_ANCHOR, PP_ALIGN

import build_deck as bd
from build_deck import (ACCENT, ACCENT_LT, BLACK, BLUE, BOARD, CARD, CW, DIM, FLAP_GREEN, INK, LINE, LM,
                        MUTED, PAPER, RED, SOFT, SW, TOP, WARN, WARN_LT, WHITE, YELLOW, RGBColor, art, box,
                        bullets, flap, label, rect, stat, table, text)

OUT = os.path.join(bd.HERE, "InferFlow-slide-template.pptx")
NOTE = "Template sample. Replace the placeholder text; keep one idea per slide."
SALMON = RGBColor(0xFF, 0x7A, 0x5C)


def board(s, x, y, rows, widths, row_h=0.6, size=19, header=None):
    """A split-flap board: rows of (cells..., status_colour)."""
    if header:
        cx = x
        for val, w in zip(header, widths):
            label(s, cx, y - 0.4, w, val, DIM, 12)
            cx += w
    for r, row in enumerate(rows):
        *cells, col = row
        cx = x
        for k, (val, w) in enumerate(zip(cells, widths)):
            flap(s, cx, y + r * (row_h + 0.12), w - 0.06, row_h, str(val).upper(),
                 col if k == len(cells) - 1 else SOFT, size)
            cx += w


def build():
    d = bd.Deck()

    # 1 Title: arrivals board
    s = d.dark(NOTE)
    d.counter(s)
    art(s, "sign_arrivals", 0.9, 0.95, h=0.75)
    label(s, 1.8, 1.15, 6.0, "Final presentation  ·  Group 00", YELLOW, 15)
    text(s, 0.8, 1.75, 7.0, 1.32, [dict(t="Project", size=72, bold=True, color=WHITE)])
    text(s, 0.8, 3.1, 6.2, 1.3, [dict(t="One line on what it does and why it matters", size=24, color=SOFT)])
    text(s, 0.8, 4.65, 6.6, 1.0, [dict(t="Names · student IDs", size=15, bold=True, color=SOFT),
                                  dict(t="Course · university · lecturer", size=13, color=DIM, space=6)])
    label(s, 7.35, 1.15, 5.4, "Arrivals  ·  what lands in this talk", YELLOW, 15)
    board(s, 7.35, 2.05, [("01", "The problem", "Boarding", YELLOW), ("02", "The method", "On time", FLAP_GREEN),
                          ("03", "The result", "Landed", FLAP_GREEN), ("04", "Questions", "Gate open", SALMON)],
          (1.05, 2.75, 1.6), header=("No", "Flight", "Status"))

    # 2 Sector divider
    d.section(1, "Sector title goes here", "One line on what this part answers", NOTE)

    # 3 Flight strips + text
    s = d.slide("Text with flight-strip panels", NOTE, subtitle="Subtitle: where the numbers come from")
    bullets(s, LM, TOP + 0.3, 6.6, 4.2, ["Body text in Bahnschrift, 18–20 pt",
                                          "One idea per slide; the title states the finding",
                                          "Colour = meaning: green ours / capacity, amber forecast / reactive, red late"],
            size=19)
    box(s, LM + 7.0, TOP + 0.3, 5.1, 1.55, "Cleared", ["Green strip: what worked, our method."], fill=ACCENT_LT,
        hsize=18, bsize=15)
    box(s, LM + 7.0, TOP + 2.0, 5.1, 1.55, "Holding", ["Amber strip: the baseline, a caveat, the forecast."],
        fill=WARN_LT, hcolor=WARN, hsize=18, bsize=15)
    box(s, LM + 7.0, TOP + 3.7, 5.1, 1.55, "Diverted", ["Red strip: what failed and why."], hcolor=RED,
        hsize=18, bsize=15)

    # 4 Figure + flap stats
    s = d.slide("A figure with split-flap numbers", NOTE, subtitle="Caption: what was measured, on what data")
    rect(s, LM, TOP + 0.1, 8.0, 5.1, CARD, LINE)
    text(s, LM, TOP + 2.3, 8.0, 0.6, [dict(t="image(s, 'your_figure', ...) puts a PNG on this panel", size=14,
                                         color=MUTED, italic=True)], align=PP_ALIGN.CENTER)
    stat(s, LM + 8.4, TOP + 0.1, 3.7, 1.6, "99.98%", "the number that matters")
    stat(s, LM + 8.4, TOP + 1.85, 3.7, 1.6, "27 → 1", "before → after", color=WARN)
    stat(s, LM + 8.4, TOP + 3.6, 3.7, 1.6, "131 s", "a cost, a delay, a risk", color=RED)

    # 5 Status board (results as an arrivals board)
    s = d.slide("Results as a status board", NOTE)
    board(s, LM, TOP + 0.7, [("Reactive", "27", "1.91", "Late", SALMON), ("Hybrid", "1", "1.96", "On time", FLAP_GREEN),
                             ("Oracle", "0", "—", "Reference", DIM)],
          (3.2, 1.8, 1.8, 2.4), row_h=0.75, size=24, header=("Policy", "Late", "USD", "Status"))
    box(s, LM + 9.4, TOP + 0.3, 2.7, 3.0, "Read it as", ["one row per policy, status last, colour = verdict"],
        hsize=17, bsize=14)

    # 6 Flight path (a process)
    s = d.slide("Four steps on one flight path", NOTE)
    steps = [("storage", "Store", "raw traces in S3"), ("spark", "Prepare", "Spark ETL + features"),
             ("radar", "Forecast", "q0.9 LSTM"), ("gpu", "Scale", "hybrid policy")]
    rect(s, LM + 0.6, TOP + 1.15, CW - 1.2, 0.05, INK)
    for i, (p, h, b) in enumerate(steps):
        x = LM + i * 3.1
        art(s, f"sign_{p}", x + 0.75, TOP + 0.4, h=1.5)
        label(s, x, TOP + 2.1, 3.0, f"{i + 1:02d}  ·  {h}", INK, 18, PP_ALIGN.CENTER)
        text(s, x, TOP + 2.5, 3.0, 0.8, [dict(t=b, size=16, color=MUTED)], align=PP_ALIGN.CENTER)
    box(s, LM, TOP + 3.6, CW, 1.4, "Why this order", ["Each step only uses data from before the minute it predicts."],
        hsize=17, bsize=15)

    # 7 Checks
    s = d.slide("Checks before departure", NOTE)
    for i, (t, ok) in enumerate([("First thing we promised", True), ("Second thing we promised", True),
                                 ("Third thing we promised", True), ("Something we dropped, and why", False)]):
        y = TOP + 0.3 + i * 1.1
        art(s, "picto_check_green" if ok else "picto_cross_red", LM + 0.1, y + 0.08, h=0.6)
        text(s, LM + 0.9, y, 6.8, 0.95, [dict(t=t, size=22, color=INK if ok else MUTED),
                                         dict(t="a short detail line", size=13, color=MUTED)])
    box(s, LM + 8.0, TOP + 0.3, 4.1, 2.4, "Extra", ["Something you did that nobody asked for."], hcolor=BLUE,
        hsize=18, bsize=15)

    # 8 Table
    s = d.slide("A table, black header, cleared row in green", NOTE)
    table(s, LM, TOP + 0.3, 8.0, [["Policy", "Late (> 2 s)", "≤ 2 s (%)", "Cost (USD)"],
                                  ["Reactive", "27", "99.40", "1.91"], ["Hybrid (ours)", "1", "99.98", "1.96"]],
          [2.6, 1.8, 1.8, 1.8], size=16, row_h=0.5, hl_rows=(2,), bold_cells={(2, 1), (2, 2)})
    art(s, "sign_warning", LM + 8.5, TOP + 0.3, h=1.0)
    text(s, LM + 9.6, TOP + 0.3, 2.5, 1.2, [dict(t="Say what the reader should compare.", size=15, color=MUTED)])

    # 9 Demo (dark)
    s = d.slide("Live demo", NOTE, subtitle="Over to the dashboard", dark=True)
    rect(s, LM, TOP + 0.2, 7.6, 4.9, BOARD)
    text(s, LM, TOP + 2.4, 7.6, 0.6, [dict(t="screenshot here: image(..., frame=False)", size=14, color=DIM,
                                         italic=True)], align=PP_ALIGN.CENTER)
    label(s, LM + 8.0, TOP + 0.3, 4.1, "Now boarding", YELLOW, 16)
    board(s, LM + 8.0, TOP + 0.9, [("1", "The spike", YELLOW), ("2", "The late GPU", SALMON),
                                   ("3", "27 vs 1", FLAP_GREEN)], (0.6, 3.4), row_h=0.6, size=18)

    # 10 Thank you
    s = d.dark(NOTE)
    d.counter(s)
    art(s, "sign_arrivals", 0.9, 1.5, h=1.1)
    for k, ch in enumerate("QUESTIONS?"):
        flap(s, 0.9 + k * 0.78, 3.0, 0.7, 1.1, ch, YELLOW, 54, PP_ALIGN.CENTER)
    label(s, 0.9, 4.35, 8.0, "Thank you  ·  all replicas landed", SOFT, 20)
    art(s, "radar_scope", 9.0, 3.4, h=3.6)

    # 11 Sign kit
    d.part = None
    s = d.slide("Kit 1 of 2 · wayfinding signs (copy from here; delete kit pages before presenting)", NOTE)
    names = ["gpu", "arrivals", "radar", "clock", "spark", "storage", "coin", "person", "queue", "check", "cross",
             "warning", "arrow", "server", "up"]
    for i, n in enumerate(names):
        x, y = LM + (i % 8) * 1.52, TOP + 0.15 + (i // 8) * 1.55
        art(s, f"sign_{n}", x + 0.2, y, h=1.0)
        label(s, x, y + 1.02, 1.4, n, MUTED, 10, PP_ALIGN.CENTER)
    for i, n in enumerate(["gpu", "radar", "arrivals", "clock"]):
        art(s, f"sign_dark_{n}", LM + 9.3 + (i % 2) * 1.3, TOP + 3.3 + (i // 2) * 1.0, h=0.85)
    for i, n in enumerate(["picto_check_green", "picto_cross_red", "picto_queue", "picto_radar", "picto_clock"]):
        art(s, n, LM + 0.2 + i * 1.3, TOP + 3.55, h=0.85)
    art(s, "radar_scope", LM + 6.85, TOP + 3.15, h=2.1)

    # 12 Board kit
    s = d.slide("Kit 2 of 2 · boards, strips and colours", NOTE)
    for k, ch in enumerate("ON TIME"):
        flap(s, LM + k * 0.5, TOP + 0.2, 0.45, 0.7, ch, FLAP_GREEN, 30, PP_ALIGN.CENTER)
    for k, ch in enumerate("LATE"):
        flap(s, LM + 4.0 + k * 0.5, TOP + 0.2, 0.45, 0.7, ch, SALMON, 30, PP_ALIGN.CENTER)
    stat(s, LM + 6.4, TOP + 0.1, 2.6, 1.5, "+2.16 pp", "stat(...) tile")
    stat(s, LM + 9.3, TOP + 0.1, 2.8, 1.5, "147 s", "color=WARN", color=WARN)
    sw = [("Sign black  #111315", BLACK, WHITE), ("Board  #1E2125", BOARD, WHITE), ("Yellow  #FFC425", YELLOW, INK),
          ("Cleared  #1F9D6B", ACCENT, WHITE), ("Amber  #B87408", WARN, WHITE), ("Late  #E0462F", RED, WHITE),
          ("Info  #2F6FDE", BLUE, WHITE), ("Hall floor  #F1EFE9", PAPER, INK)]
    for i, (n, c, tc) in enumerate(sw):
        x, y = LM + (i % 4) * 3.07, TOP + 1.9 + (i // 4) * 0.85
        rect(s, x, y, 2.9, 0.7, c, LINE if c == PAPER else None)
        label(s, x + 0.1, y + 0.2, 2.7, n, tc, 12)
    for i, (h, f, hc) in enumerate([("Strip", CARD, ACCENT), ("Cleared", ACCENT_LT, ACCENT), ("Holding", WARN_LT, WARN),
                                    ("Diverted", CARD, RED)]):
        box(s, LM + i * 3.07, TOP + 3.75, 2.9, 1.4, h, ["box(..., fill, hcolor)"], fill=f, hcolor=hc, hsize=17,
            bsize=13)
    return d


def main():
    d = build()
    d.prs.save(OUT)
    print(f"saved {OUT}  ({d.n} slides)")
    for w in bd.FIT_WARNINGS:
        print("WARN", w)


if __name__ == "__main__":
    main()
