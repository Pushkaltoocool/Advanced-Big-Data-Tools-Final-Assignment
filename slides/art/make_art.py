"""Draw the InferFlow mascots and marks as SVG, then render them to transparent PNGs.

    python slides/art/make_art.py          # writes slides/art/svg/*.svg and slides/art/png/*.png

Flat, rounded, soft-colour style (no outlines, blush cheeks, big dot eyes).
Cast:  Gigi the GPU (ready / booting / overloaded / waving),
       Scout the meerkat, our forecaster (standing / binoculars / pointing),
       the Tokens, the traffic (calm / rushing / late),
       Sparky, the Spark pipeline.
Rendering uses Playwright's Chromium (already used for the dashboard screenshots).
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
SVG_DIR = os.path.join(HERE, "svg")
PNG_DIR = os.path.join(HERE, "png")

INK = "#1E2A33"
BLUSH = "#F4A6A6"
WHITE = "#FFFFFF"

# GPU palette by state
GPU = {
    "ready": ("#5CC9A0", "#3FA883", "#E9FAF3"),
    "boot": ("#A9CFC1", "#86B3A3", "#EEF6F2"),
    "hot": ("#F08A7E", "#D96A5E", "#FFF0EC"),
}
SAND, SAND_DK, SAND_LT, PATCH = "#E2B47C", "#C8925A", "#F7E0BD", "#8A5A3C"
TOK = ["#9DB8FF", "#C4B5FD", "#8ED9C9", "#FFC59E"]
AMBER, AMBER_DK, AMBER_LT = "#F5A524", "#DE8A0B", "#FFE3A8"
SKY = "#6AA9FF"


def svg(body, w=200, h=200):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}">'
            f'{body}</svg>')


def eyes(x1, x2, y, r=7, look=0):
    out = ""
    for x in (x1, x2):
        out += f'<circle cx="{x}" cy="{y}" r="{r}" fill="{INK}"/>'
        out += f'<circle cx="{x - r * 0.3 + look}" cy="{y - r * 0.35}" r="{r * 0.36}" fill="{WHITE}"/>'
    return out


def closed_eyes(x1, x2, y, w=8):
    return "".join(f'<path d="M{x - w} {y} Q{x} {y + w * 0.9} {x + w} {y}" stroke="{INK}" '
                   f'stroke-width="3.5" fill="none" stroke-linecap="round"/>' for x in (x1, x2))


def cheeks(x1, x2, y, rx=8, ry=5):
    return "".join(f'<ellipse cx="{x}" cy="{y}" rx="{rx}" ry="{ry}" fill="{BLUSH}" opacity="0.75"/>'
                   for x in (x1, x2))


def smile(x, y, w=9, open_=False):
    if open_:
        return (f'<path d="M{x - w} {y} Q{x} {y + w * 1.6} {x + w} {y} Z" fill="{INK}"/>'
                f'<path d="M{x - w * 0.5} {y + w * 0.75} Q{x} {y + w * 1.25} {x + w * 0.5} {y + w * 0.75}" '
                f'fill="#F08A7E"/>')
    return (f'<path d="M{x - w} {y} Q{x} {y + w} {x + w} {y}" stroke="{INK}" stroke-width="3.5" '
            f'fill="none" stroke-linecap="round"/>')


# ------------------------------------------------------------------ Gigi the GPU
def gpu(state="ready", wave=False):
    body, dark, face = GPU[state]
    s = ""
    # heat-sink fins on top
    for i in range(4):
        s += f'<rect x="{66 + i * 19}" y="36" width="11" height="18" rx="4" fill="{dark}"/>'
    # pins on the sides
    for i in range(3):
        y = 78 + i * 24
        s += f'<rect x="26" y="{y}" width="20" height="10" rx="5" fill="{dark}"/>'
        s += f'<rect x="154" y="{y}" width="20" height="10" rx="5" fill="{dark}"/>'
    # feet
    s += f'<ellipse cx="78" cy="166" rx="15" ry="8" fill="{dark}"/>'
    s += f'<ellipse cx="122" cy="166" rx="15" ry="8" fill="{dark}"/>'
    # body + face plate
    s += f'<rect x="40" y="46" width="120" height="118" rx="30" fill="{body}"/>'
    s += f'<rect x="56" y="64" width="88" height="80" rx="24" fill="{face}"/>'
    if state == "ready":
        s += eyes(84, 116, 98) + cheeks(70, 130, 114) + smile(100, 116, 8, open_=True)
    elif state == "boot":
        s += closed_eyes(84, 116, 98, 7) + cheeks(70, 130, 112)
        s += f'<ellipse cx="100" cy="117" rx="4" ry="3" fill="{INK}"/>'
        # loading bar on the plate
        s += f'<rect x="70" y="128" width="60" height="8" rx="4" fill="{dark}" opacity="0.35"/>'
        s += f'<rect x="70" y="128" width="26" height="8" rx="4" fill="{dark}"/>'
        # Zzz
        s += (f'<text x="150" y="44" font-family="Century Gothic, Segoe UI, sans-serif" font-size="26" '
              f'font-weight="700" fill="{dark}">z</text>'
              f'<text x="166" y="24" font-family="Century Gothic, Segoe UI, sans-serif" font-size="18" '
              f'font-weight="700" fill="{dark}" opacity="0.7">z</text>')
    else:  # hot / overloaded
        for x in (84, 116):  # wide worried eyes
            s += f'<circle cx="{x}" cy="98" r="9" fill="{WHITE}"/><circle cx="{x}" cy="99" r="5.5" fill="{INK}"/>'
        s += (f'<path d="M74 84 L92 90" stroke="{INK}" stroke-width="3.5" stroke-linecap="round"/>'
              f'<path d="M126 84 L108 90" stroke="{INK}" stroke-width="3.5" stroke-linecap="round"/>')
        s += cheeks(70, 130, 116)
        s += (f'<path d="M86 124 q4.5 -6 9 0 t9 0 t9 0" stroke="{INK}" stroke-width="3.5" fill="none" '
              f'stroke-linecap="round"/>')
        # sweat drop + steam
        s += f'<path d="M150 60 q8 12 0 18 q-8 -6 0 -18 Z" fill="{SKY}"/>'
        for i, x in enumerate((72, 100, 128)):
            s += (f'<path d="M{x} 30 q-6 -7 0 -14 q6 -7 0 -14" stroke="#C9D4DE" stroke-width="4" '
                  f'fill="none" stroke-linecap="round" opacity="{0.9 - i * 0.15}"/>')
    if wave:
        s += (f'<path d="M160 96 Q182 84 184 60" stroke="{body}" stroke-width="14" fill="none" '
              f'stroke-linecap="round"/><circle cx="184" cy="56" r="10" fill="{body}"/>')
    return svg(s)


# ------------------------------------------------------------------ Scout the meerkat
def meerkat(pose="stand"):
    s = ""
    # tail
    s += (f'<path d="M128 176 Q168 170 162 132" stroke="{SAND_DK}" stroke-width="10" fill="none" '
          f'stroke-linecap="round"/>')
    # feet + body + belly
    s += f'<ellipse cx="84" cy="184" rx="14" ry="7" fill="{SAND_DK}"/>'
    s += f'<ellipse cx="116" cy="184" rx="14" ry="7" fill="{SAND_DK}"/>'
    s += f'<ellipse cx="100" cy="134" rx="38" ry="50" fill="{SAND}"/>'
    s += f'<ellipse cx="100" cy="142" rx="24" ry="36" fill="{SAND_LT}"/>'
    # ears + head
    s += f'<circle cx="68" cy="56" r="9" fill="{SAND_DK}"/><circle cx="132" cy="56" r="9" fill="{SAND_DK}"/>'
    s += f'<ellipse cx="100" cy="66" rx="36" ry="31" fill="{SAND}"/>'
    s += f'<ellipse cx="100" cy="82" rx="17" ry="12" fill="{SAND_LT}"/>'
    s += f'<ellipse cx="100" cy="76" rx="5.5" ry="4" fill="{INK}"/>'
    s += (f'<path d="M93 84 Q100 90 107 84" stroke="{INK}" stroke-width="3" fill="none" '
          f'stroke-linecap="round"/>')
    if pose == "binoculars":
        # paws holding binoculars over the eyes
        s += f'<ellipse cx="76" cy="84" rx="9" ry="8" fill="{SAND_DK}"/><ellipse cx="124" cy="84" rx="9" ry="8" fill="{SAND_DK}"/>'
        s += f'<rect x="92" y="58" width="16" height="10" rx="4" fill="#2B3540"/>'
        for x in (80, 120):
            s += (f'<circle cx="{x}" cy="62" r="15" fill="#2B3540"/><circle cx="{x}" cy="62" r="10" '
                  f'fill="{SKY}"/><circle cx="{x - 3}" cy="58" r="3.5" fill="{WHITE}" opacity="0.85"/>')
        s += cheeks(68, 132, 80, 7, 4)
    else:
        for x, a in ((86, -12), (114, 12)):
            s += f'<ellipse cx="{x}" cy="62" rx="11" ry="8.5" fill="{PATCH}" transform="rotate({a} {x} 62)"/>'
        s += eyes(86, 114, 62, 5.5)
        s += cheeks(70, 130, 76, 7, 4)
        if pose == "point":
            s += f'<ellipse cx="86" cy="118" rx="9" ry="8" fill="{SAND_DK}"/>'
            s += (f'<path d="M126 112 Q152 100 170 84" stroke="{SAND}" stroke-width="13" fill="none" '
                  f'stroke-linecap="round"/><circle cx="172" cy="82" r="8" fill="{SAND_DK}"/>')
        else:  # stand: paws tucked on chest
            s += f'<ellipse cx="86" cy="116" rx="9" ry="8" fill="{SAND_DK}"/><ellipse cx="114" cy="116" rx="9" ry="8" fill="{SAND_DK}"/>'
    return svg(s)


# ------------------------------------------------------------------ the Tokens
def token(color, mood="calm", x=0, y=0, scale=1.0):
    g = f'<g transform="translate({x} {y}) scale({scale})">'
    g += f'<rect x="0" y="0" width="64" height="52" rx="24" fill="{color}"/>'
    if mood == "late":
        g += (f'<path d="M16 16 L27 21" stroke="{INK}" stroke-width="3" stroke-linecap="round"/>'
              f'<path d="M48 16 L37 21" stroke="{INK}" stroke-width="3" stroke-linecap="round"/>')
        g += eyes(22, 42, 27, 4)
        g += (f'<path d="M24 41 Q32 35 40 41" stroke="{INK}" stroke-width="3" fill="none" '
              f'stroke-linecap="round"/>')
    else:
        g += eyes(22, 42, 24, 4.5) + cheeks(14, 50, 33, 5, 3)
        g += smile(32, 33, 5)
    return g + "</g>"


def tokens(mood="calm"):
    s = ""
    if mood == "rush":
        for i, y in enumerate((70, 100, 130)):
            s += (f'<path d="M{8 + i * 6} {y} H{40 + i * 6}" stroke="#C9D4DE" stroke-width="5" '
                  f'stroke-linecap="round"/>')
    cols = TOK if mood != "late" else ["#F3A6A0", "#F7B7A3", "#F08A7E"]
    pos = [(56, 92), (120, 100), (88, 50)] if mood != "late" else [(40, 100), (100, 104), (160, 98)]
    for i, (x, y) in enumerate(pos):
        s += token(cols[i % len(cols)], "late" if mood == "late" else "calm", x - 32, y - 26 + 20, 1.0)
    if mood == "late":  # little clock above
        s += (f'<circle cx="100" cy="44" r="22" fill="{WHITE}" stroke="#EF5F5F" stroke-width="5"/>'
              f'<path d="M100 32 V44 L109 50" stroke="{INK}" stroke-width="4" fill="none" '
              f'stroke-linecap="round"/>')
    return svg(s)


# ------------------------------------------------------------------ Sparky (Spark pipeline)
def sparky():
    s = (f'<path d="M100 18 C108 70 130 92 182 100 C130 108 108 130 100 182 C92 130 70 108 18 100 '
         f'C70 92 92 70 100 18 Z" fill="{AMBER}"/>'
         f'<circle cx="100" cy="104" r="40" fill="{AMBER_LT}"/>')
    s += eyes(86, 114, 98, 6) + cheeks(76, 124, 112, 6, 4) + smile(100, 112, 7, open_=True)
    s += f'<circle cx="160" cy="40" r="7" fill="{AMBER}"/><circle cx="40" cy="160" r="5" fill="{AMBER}"/>'
    return svg(s)


# ------------------------------------------------------------------ marks + concept icons
def mark(kind):
    st = 'fill="none" stroke-linecap="round" stroke-linejoin="round"'
    if kind == "check":
        return svg(f'<path d="M14 54 L40 82 L88 18" stroke="#2E9E78" stroke-width="12" {st}/>', 100, 100)
    if kind == "cross":
        return svg(f'<path d="M20 20 L80 80 M80 20 L20 80" stroke="#E5534B" stroke-width="12" {st}/>', 100, 100)
    if kind == "star":
        return svg('<path d="M50 8 L62 36 L92 38 L69 58 L76 88 L50 72 L24 88 L31 58 L8 38 L38 36 Z" '
                   f'fill="{AMBER}"/>', 100, 100)
    if kind == "circle":   # hand-drawn ring for highlighting a number
        return svg(f'<path d="M150 14 C240 8 292 40 286 70 C278 108 190 120 110 114 C40 108 8 86 14 58 '
                   f'C20 30 80 12 168 18" stroke="#E5534B" stroke-width="7" {st}/>', 300, 130)
    if kind == "arrow":
        return svg(f'<path d="M12 70 C60 14 130 12 186 40" stroke="{INK}" stroke-width="6" {st}/>'
                   f'<path d="M166 22 L188 41 L162 52" stroke="{INK}" stroke-width="6" {st}/>', 200, 90)
    if kind == "underline":
        return svg(f'<path d="M6 16 C80 6 160 22 294 10" stroke="{AMBER}" stroke-width="9" {st}/>', 300, 30)
    raise ValueError(kind)


def icon(kind):
    if kind == "bucket":     # S3 / data lake
        return svg('<path d="M30 40 L42 162 Q100 180 158 162 L170 40 Z" fill="#F2B45A"/>'
                   '<ellipse cx="100" cy="40" rx="70" ry="20" fill="#F7CE8B"/>'
                   '<ellipse cx="100" cy="40" rx="56" ry="13" fill="#DE8A0B" opacity="0.55"/>'
                   '<path d="M40 92 Q100 110 160 92" stroke="#DE8A0B" stroke-width="6" fill="none"/>')
    if kind == "cloud":
        return svg('<path d="M52 150 Q14 150 16 116 Q18 86 52 86 Q58 46 100 46 Q140 46 150 82 '
                   'Q186 84 186 118 Q186 150 150 150 Z" fill="#CFE2FF"/>'
                   '<path d="M70 120 h60" stroke="#6AA9FF" stroke-width="8" stroke-linecap="round"/>')
    if kind == "clock":      # cold start
        return svg('<circle cx="100" cy="106" r="70" fill="#FFF1D6"/><circle cx="100" cy="106" r="58" fill="#FFFFFF"/>'
                   f'<rect x="88" y="18" width="24" height="18" rx="6" fill="{AMBER}"/>'
                   f'<path d="M100 106 V66 M100 106 L128 122" stroke="{INK}" stroke-width="9" '
                   'stroke-linecap="round"/><circle cx="100" cy="106" r="8" fill="#EF5F5F"/>')
    if kind == "chart":      # forecast chart card
        return svg('<rect x="16" y="30" width="168" height="140" rx="22" fill="#FFFFFF"/>'
                   '<rect x="16" y="30" width="168" height="140" rx="22" fill="none" stroke="#E3E8EE" stroke-width="5"/>'
                   '<path d="M36 140 L70 112 L98 122 L130 80" stroke="#8B98A5" stroke-width="9" fill="none" '
                   'stroke-linecap="round" stroke-linejoin="round"/>'
                   f'<path d="M130 80 L164 56" stroke="{AMBER}" stroke-width="9" stroke-dasharray="4 14" '
                   'fill="none" stroke-linecap="round"/>'
                   '<circle cx="164" cy="56" r="9" fill="#E8A33D"/>')
    if kind == "coin":
        return svg(f'<circle cx="100" cy="108" r="66" fill="{AMBER_DK}"/><circle cx="100" cy="100" r="66" fill="{AMBER}"/>'
                   f'<circle cx="100" cy="100" r="48" fill="{AMBER_LT}"/>'
                   '<text x="100" y="124" text-anchor="middle" font-family="Century Gothic, Segoe UI, sans-serif" '
                   f'font-size="70" font-weight="700" fill="{AMBER_DK}">$</text>')
    if kind == "server":
        out = ""
        for i, c in enumerate(("#5CC9A0", "#5CC9A0", "#A9CFC1")):
            y = 30 + i * 50
            out += (f'<rect x="30" y="{y}" width="140" height="40" rx="12" fill="#2B3540"/>'
                    f'<circle cx="52" cy="{y + 20}" r="7" fill="{c}"/>'
                    f'<rect x="72" y="{y + 15}" width="80" height="10" rx="5" fill="#3E4A57"/>')
        return svg(out)
    raise ValueError(kind)


def motif():
    """The dashboard in one line: traffic spikes, capacity steps up late, the forecast saw it coming."""
    import math
    pts = []
    for i in range(81):
        x = 20 + i * 9.5
        base = 150 - 40 * math.sin(i / 80 * math.pi * 0.9)
        spike = 70 * math.exp(-((i - 34) / 6.0) ** 2)
        wob = 6 * math.sin(i * 1.7) + 4 * math.sin(i * 0.9 + 1)
        pts.append((x, base - spike + wob))
    traffic = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
    fc = " ".join(f"{x:.1f},{y - 14:.1f}" for x, y in pts[18:60])
    s = '<rect x="290" y="10" width="76" height="200" fill="#EF5F5F" opacity="0.16"/>'
    s += f'<polyline points="{traffic}" stroke="#8B98A5" stroke-width="5" fill="none" stroke-linejoin="round"/>'
    s += (f'<polyline points="{fc}" stroke="#E8A33D" stroke-width="5" stroke-dasharray="10 10" fill="none" '
          'stroke-linejoin="round"/>')
    s += ('<path d="M20 120 H366 V40 H780" stroke="#3FB68B" stroke-width="7" fill="none" '
          'stroke-linejoin="round"/>')
    return svg(s, 800, 220)


def bg(dark=False):
    """1920x1080 dot-grid slide background (PNG via PIL)."""
    from PIL import Image, ImageDraw
    fill, dot = ((15, 20, 25), (30, 38, 47)) if dark else ((244, 246, 249), (218, 224, 232))
    im = Image.new("RGB", (1920, 1080), fill)
    d = ImageDraw.Draw(im)
    for y in range(18, 1080, 30):
        for x in range(18, 1920, 30):
            d.ellipse((x - 1.8, y - 1.8, x + 1.8, y + 1.8), fill=dot)
    return im


ART = {
    "motif": motif,
    "gpu_ready": lambda: gpu("ready"),
    "gpu_wave": lambda: gpu("ready", wave=True),
    "gpu_boot": lambda: gpu("boot"),
    "gpu_hot": lambda: gpu("hot"),
    "scout": lambda: meerkat("stand"),
    "scout_binoculars": lambda: meerkat("binoculars"),
    "scout_point": lambda: meerkat("point"),
    "tokens": lambda: tokens("calm"),
    "tokens_rush": lambda: tokens("rush"),
    "tokens_late": lambda: tokens("late"),
    "sparky": sparky,
    **{f"mark_{k}": (lambda k=k: mark(k)) for k in ("check", "cross", "star", "circle", "arrow", "underline")},
    **{f"icon_{k}": (lambda k=k: icon(k)) for k in ("bucket", "cloud", "clock", "chart", "coin", "server")},
}


def main():
    from playwright.sync_api import sync_playwright
    os.makedirs(SVG_DIR, exist_ok=True)
    os.makedirs(PNG_DIR, exist_ok=True)
    with sync_playwright() as p:
        b = p.chromium.launch()
        page = b.new_page(device_scale_factor=4)
        for name, fn in ART.items():
            src = fn()
            with open(os.path.join(SVG_DIR, name + ".svg"), "w", encoding="utf-8") as f:
                f.write(src)
            page.set_content(f'<html><body style="margin:0;background:transparent">{src}</body></html>')
            page.locator("svg").screenshot(path=os.path.join(PNG_DIR, name + ".png"), omit_background=True)
        b.close()
    bg().save(os.path.join(PNG_DIR, "bg_light.png"))
    bg(dark=True).save(os.path.join(PNG_DIR, "bg_dark.png"))
    print(f"{len(ART)} pieces -> {PNG_DIR}")


if __name__ == "__main__":
    main()
