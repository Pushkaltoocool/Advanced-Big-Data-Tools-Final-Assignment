"""Draw the InferFlow "Arrivals" artwork as SVG and render it to transparent PNGs.

    python slides/art/make_art.py          # writes slides/art/svg/*.svg and slides/art/png/*.png

Identity: an arrivals hall for LLM traffic. Token load "lands" every minute and GPU replicas must
be cleared before it does. So the deck borrows airport wayfinding: solid geometric pictograms on
yellow/black signs, split-flap boards for numbers, flight strips for panels, a radar for the forecast.
Pictograms are drawn on a 100-unit grid, solid fills, no outlines.
Rendering uses Playwright's Chromium.
"""
import math
import os

HERE = os.path.dirname(os.path.abspath(__file__))
SVG_DIR = os.path.join(HERE, "svg")
PNG_DIR = os.path.join(HERE, "png")

BLACK = "#111315"
YELLOW = "#FFC425"
GREEN = "#1F9D6B"
RED = "#E0462F"
RING = "#2C3136"
CUT = "#FFFFFF"   # placeholder colour for knocked-out parts, replaced by the sign background


def svg(body, w=100, h=100, scale=4):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w * scale}" '
            f'height="{h * scale}">{body}</svg>')


# ------------------------------------------------------------------ pictograms (100 x 100, fill = c)
def p_gpu(c):
    pins = "".join(f'<rect x="{x}" y="6" width="7" height="14" rx="2"/><rect x="{x}" y="80" width="7" height="14" rx="2"/>'
                   f'<rect x="6" y="{x}" width="14" height="7" rx="2"/><rect x="80" y="{x}" width="14" height="7" rx="2"/>'
                   for x in (30, 46.5, 63))
    return (f'<g fill="{c}">{pins}<path fill-rule="evenodd" d="M24 18h52a6 6 0 0 1 6 6v52a6 6 0 0 1-6 6H24'
            f'a6 6 0 0 1-6-6V24a6 6 0 0 1 6-6ZM34 34v32h32V34Z"/><rect x="41" y="41" width="18" height="18"/></g>')


def p_arrivals(c):   # landing plane over a runway line
    return (f'<g fill="{c}" transform="rotate(18 50 44)">'
            '<path d="M6 44 L46 41 L60 12 L71 12 L64 41 L86 39 Q98 44 86 49 L64 47 L71 76 L60 76 L46 47 '
            'L6 47 L2 54 L-3 54 L0 45 L-3 36 L2 36 Z"/></g>'
            f'<rect x="4" y="87" width="92" height="8" rx="2" fill="{c}"/>')


def p_radar(c):      # the forecast: rings + sweep + blips
    return (f'<g fill="none" stroke="{c}" stroke-width="6"><circle cx="50" cy="50" r="42"/><circle cx="50" cy="50" r="23"/></g>'
            f'<path d="M50 50 L50 8 A42 42 0 0 1 86 29 Z" fill="{c}"/>'
            f'<circle cx="50" cy="50" r="6" fill="{c}"/><circle cx="71" cy="67" r="6" fill="{c}"/>'
            f'<circle cx="27" cy="33" r="4.5" fill="{c}"/>')


def p_clock(c):      # cold start
    return (f'<circle cx="50" cy="55" r="40" fill="{c}"/><rect x="40" y="3" width="20" height="10" rx="3" fill="{c}"/>'
            f'<path d="M50 55 V30 M50 55 L68 67" stroke="{CUT}" stroke-width="8" stroke-linecap="round"/>')


def p_spark(c):      # the Spark pipeline: eight-arm burst
    arms = "".join(f'<rect x="45" y="5" width="10" height="38" rx="5" transform="rotate({a} 50 50)"/>'
                   for a in range(0, 360, 45))
    return f'<g fill="{c}">{arms}<circle cx="50" cy="50" r="13"/></g>'


def p_storage(c):    # data lake / S3
    return (f'<g fill="{c}"><ellipse cx="50" cy="18" rx="38" ry="12"/>'
            '<path d="M12 26 Q50 44 88 26 V42 Q50 60 12 42 Z"/><path d="M12 50 Q50 68 88 50 V66 Q50 84 12 66 Z"/>'
            '<path d="M12 74 Q50 92 88 74 V80 Q50 98 12 80 Z"/></g>')


def p_coin(c):
    return (f'<circle cx="50" cy="50" r="44" fill="{c}"/>'
            '<text x="50" y="69" text-anchor="middle" font-family="Bahnschrift, Segoe UI, sans-serif" '
            f'font-size="56" font-weight="700" fill="{CUT}">$</text>')


def p_person(c):     # a waiting user
    return (f'<g fill="{c}"><circle cx="50" cy="17" r="12"/>'
            '<path d="M32 33 H68 Q76 33 76 41 V65 H66 V95 H54 V69 H46 V95 H34 V65 H24 V41 Q24 33 32 33 Z"/></g>')


def p_queue(c):      # users queueing
    out = ""
    for i, x in enumerate((6, 38, 70)):
        out += (f'<g fill="{c}" transform="translate({x} 26) scale(0.42)">'
                '<circle cx="30" cy="14" r="13"/><path d="M12 32 H48 Q58 32 58 42 V110 H2 V42 Q2 32 12 32 Z"/></g>')
    return out + f'<rect x="2" y="86" width="96" height="8" rx="2" fill="{c}"/>'


def p_check(c):
    return f'<path d="M12 52 L38 78 L88 20" fill="none" stroke="{c}" stroke-width="14" stroke-linecap="square"/>'


def p_cross(c):
    return f'<path d="M18 18 L82 82 M82 18 L18 82" fill="none" stroke="{c}" stroke-width="14" stroke-linecap="square"/>'


def p_warning(c):
    return (f'<path d="M50 9 L93 87 H7 Z" fill="{c}" stroke="{c}" stroke-width="7" stroke-linejoin="round"/>'
            f'<rect x="45" y="36" width="10" height="28" fill="{CUT}"/><rect x="45" y="70" width="10" height="10" fill="{CUT}"/>')


def p_arrow(c):
    return f'<path d="M6 40 H56 V16 L94 50 L56 84 V60 H6 Z" fill="{c}"/>'


def p_server(c):
    out = ""
    for i in range(3):
        y = 9 + i * 29
        out += (f'<rect x="8" y="{y}" width="84" height="23" rx="4" fill="{c}"/>'
                f'<circle cx="23" cy="{y + 11.5}" r="5" fill="{CUT}"/>'
                f'<rect x="38" y="{y + 9}" width="40" height="5" rx="2" fill="{CUT}"/>')
    return out


def p_up(c):         # scale up
    return (f'<g fill="{c}"><rect x="6" y="62" width="20" height="32"/><rect x="34" y="46" width="20" height="48"/>'
            '<rect x="62" y="30" width="20" height="64"/><path d="M56 20 L90 4 L86 40 Z"/></g>')


PICTOS = {"gpu": p_gpu, "arrivals": p_arrivals, "radar": p_radar, "clock": p_clock, "spark": p_spark,
          "storage": p_storage, "coin": p_coin, "person": p_person, "queue": p_queue, "check": p_check,
          "cross": p_cross, "warning": p_warning, "arrow": p_arrow, "server": p_server, "up": p_up}


def glyph(name, color, cut):
    return PICTOS[name](color).replace(CUT, cut)


def sign(name, bg, fg):
    """Wayfinding sign: rounded square with the pictogram inset."""
    return svg(f'<rect width="100" height="100" rx="12" fill="{bg}"/>'
               f'<g transform="translate(17 17) scale(0.66)">{glyph(name, fg, bg)}</g>')


def plain(name, fg, cut="#F1EFE9"):
    return svg(glyph(name, fg, cut))


# ------------------------------------------------------------------ radar scope (section dividers)
def radar_scope():
    s = ('<defs><radialGradient id="g" cx="0.5" cy="0.5" r="0.5"><stop offset="0" stop-color="#1B1F23"/>'
         '<stop offset="1" stop-color="#121417"/></radialGradient>'
         f'<linearGradient id="sw" x1="0" y1="1" x2="1" y2="0"><stop offset="0" stop-color="{YELLOW}" stop-opacity="0"/>'
         f'<stop offset="1" stop-color="{YELLOW}" stop-opacity="0.5"/></linearGradient></defs>')
    s += '<circle cx="300" cy="300" r="292" fill="url(#g)"/>'
    for r in (292, 220, 148, 76):
        s += f'<circle cx="300" cy="300" r="{r}" fill="none" stroke="{RING}" stroke-width="3"/>'
    for a in range(0, 360, 30):
        x, y = 300 + 292 * math.cos(math.radians(a)), 300 + 292 * math.sin(math.radians(a))
        s += f'<line x1="300" y1="300" x2="{x:.1f}" y2="{y:.1f}" stroke="{RING}" stroke-width="1.5"/>'
    a0, a1 = math.radians(-80), math.radians(-30)
    x0, y0 = 300 + 292 * math.cos(a0), 300 + 292 * math.sin(a0)
    x1, y1 = 300 + 292 * math.cos(a1), 300 + 292 * math.sin(a1)
    s += f'<path d="M300 300 L{x0:.1f} {y0:.1f} A292 292 0 0 1 {x1:.1f} {y1:.1f} Z" fill="url(#sw)"/>'
    s += f'<line x1="300" y1="300" x2="{x1:.1f}" y2="{y1:.1f}" stroke="{YELLOW}" stroke-width="5"/>'
    for (r, a, col, rad) in ((232, -42, YELLOW, 13), (168, -60, YELLOW, 9), (118, 200, GREEN, 9),
                             (252, 120, "#5B636B", 8), (92, 60, "#5B636B", 7), (200, 160, RED, 10)):
        x, y = 300 + r * math.cos(math.radians(a)), 300 + r * math.sin(math.radians(a))
        s += f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{rad * 2.3}" fill="{col}" opacity="0.18"/>'
        s += f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{rad}" fill="{col}"/>'
    s += f'<circle cx="300" cy="300" r="8" fill="{YELLOW}"/>'
    return svg(s, 600, 600, scale=2)


def main():
    from playwright.sync_api import sync_playwright
    os.makedirs(SVG_DIR, exist_ok=True)
    os.makedirs(PNG_DIR, exist_ok=True)
    art = {"radar_scope": radar_scope()}
    for n in PICTOS:
        art[f"sign_{n}"] = sign(n, YELLOW, BLACK)        # yellow wayfinding sign
        art[f"sign_dark_{n}"] = sign(n, BLACK, YELLOW)   # black sign, yellow glyph
        art[f"picto_{n}"] = plain(n, BLACK)
    art["picto_check_green"] = plain("check", GREEN)
    art["picto_cross_red"] = plain("cross", RED)
    with sync_playwright() as p:
        b = p.chromium.launch()
        page = b.new_page()
        for name, src in art.items():
            with open(os.path.join(SVG_DIR, name + ".svg"), "w", encoding="utf-8") as f:
                f.write(src)
            page.set_content(f'<html><body style="margin:0;background:transparent">{src}</body></html>')
            page.locator("svg").screenshot(path=os.path.join(PNG_DIR, name + ".png"), omit_background=True)
        b.close()
    print(f"{len(art)} pieces -> {PNG_DIR}")


if __name__ == "__main__":
    main()
