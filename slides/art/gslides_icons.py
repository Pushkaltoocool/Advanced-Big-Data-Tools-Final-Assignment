"""Line icons for the Google Slides deck (Slidesgo 'Technology Infographics' palette).

Replaces template clip-art that did not match the slide content.
Writes transparent PNGs to slides/art/gslides/.  Run: python slides/art/gslides_icons.py
"""
import math
from pathlib import Path
from PIL import Image, ImageDraw

OUT = Path(__file__).parent / "gslides"
OUT.mkdir(exist_ok=True)
S = 4                      # supersampling
N = 512 * S                # canvas
NAVY = (47, 69, 92, 255)
DARK = (35, 39, 46, 255)
ORANGE = (242, 163, 101, 255)
GREY = (178, 178, 178, 255)
WHITE = (255, 255, 255, 255)


def canvas():
    im = Image.new("RGBA", (N, N), (0, 0, 0, 0))
    return im, ImageDraw.Draw(im)


def P(*v):                 # 0..512 design units -> canvas px
    return [x * S for x in v]


def save(im, name):
    im.resize((512, 512), Image.LANCZOS).save(OUT / f"{name}.png")


def line(d, pts, c, w):
    d.line(P(*sum(pts, ())), fill=c, width=w * S, joint="curve")
    for x, y in (pts[0], pts[-1]):
        r = w / 2
        d.ellipse(P(x - r, y - r, x + r, y + r), fill=c)


def rrect(d, box, r, outline=None, fill=None, w=14):
    d.rounded_rectangle(P(*box), radius=r * S, outline=outline, fill=fill, width=w * S if outline else 0)


def ell(d, box, outline=None, fill=None, w=14):
    d.ellipse(P(*box), outline=outline, fill=fill, width=w * S if outline else 0)


def arc(d, box, a0, a1, c, w):
    d.arc(P(*box), a0, a1, fill=c, width=w * S)


def arrowhead(d, x, y, ang, c, size=34):
    a = math.radians(ang)
    pts = [(x, y),
           (x - size * math.cos(a - 0.5), y - size * math.sin(a - 0.5)),
           (x - size * math.cos(a + 0.5), y - size * math.sin(a + 0.5))]
    d.polygon([v * S for p in pts for v in p], fill=c)


def dashed_circle(d, c=GREY, w=8):
    for k in range(0, 360, 12):
        arc(d, (20, 20, 492, 492), k, k + 7, c, w)


def cylinder(d, x0, y0, x1, y1, c, w, fill=None):
    h = (x1 - x0) * 0.28
    if fill:
        d.rectangle(P(x0, y0 + h / 2, x1, y1 - h / 2), fill=fill)
        ell(d, (x0, y1 - h, x1, y1), fill=fill)
    ell(d, (x0, y0, x1, y0 + h), outline=c, fill=fill, w=w)
    arc(d, (x0, y1 - h, x1, y1), 0, 180, c, w)
    line(d, [(x0, y0 + h / 2), (x0, y1 - h / 2)], c, w)
    line(d, [(x1, y0 + h / 2), (x1, y1 - h / 2)], c, w)


# ---------- slide 2: problem ring (grey line icons) ----------
def hourglass():
    im, d = canvas()
    line(d, [(140, 70), (372, 70)], GREY, 26)
    line(d, [(140, 442), (372, 442)], GREY, 26)
    line(d, [(165, 70), (165, 140), (256, 256), (165, 372), (165, 442)], GREY, 22)
    line(d, [(347, 70), (347, 140), (256, 256), (347, 372), (347, 442)], GREY, 22)
    d.polygon(P(196, 410, 316, 410, 256, 330), fill=GREY)
    d.polygon(P(205, 150, 307, 150, 256, 215), fill=GREY)
    save(im, "s2_hourglass")


def clock_late():
    im, d = canvas()
    ell(d, (70, 90, 400, 420), outline=GREY, w=24)
    line(d, [(235, 255), (235, 160)], GREY, 24)
    line(d, [(235, 255), (305, 300)], GREY, 24)
    ell(d, (330, 60, 470, 200), fill=WHITE)
    ell(d, (340, 70, 460, 190), fill=GREY)
    line(d, [(400, 95), (400, 140)], WHITE, 20)
    ell(d, (389, 155, 411, 177), fill=WHITE)
    save(im, "s2_clock_late")


def magnifier():
    im, d = canvas()
    ell(d, (70, 70, 330, 330), outline=GREY, w=26)
    line(d, [(305, 305), (440, 440)], GREY, 44)
    arc(d, (160, 125, 245, 210), 180, 400, GREY, 20)
    line(d, [(232, 202), (202, 230), (202, 248)], GREY, 20)
    ell(d, (190, 266, 214, 290), fill=GREY)
    save(im, "s2_magnifier")


# ---------- slide 3: pipeline centre ----------
def pipeline():
    im, d = canvas()
    rrect(d, (96, 30, 416, 482), 34, outline=DARK, fill=ORANGE, w=14)
    ell(d, (146, 70, 366, 290), fill=(232, 145, 85, 255))
    cylinder(d, 196, 108, 316, 250, WHITE, 14)
    arc(d, (196, 155, 316, 189), 0, 180, WHITE, 12)
    arc(d, (196, 195, 316, 229), 0, 180, WHITE, 12)
    line(d, [(256, 300), (256, 345)], WHITE, 14)
    arrowhead(d, 256, 362, 90, WHITE, 30)
    for i, h in enumerate([40, 70, 55, 95, 75]):
        x = 166 + i * 38
        d.rectangle(P(x, 445 - h, x + 24, 445), fill=WHITE)
    save(im, "s3_pipeline")


# ---------- slide 6: Spark -> DDP cards (dark line + orange accent) ----------
def df_table():
    im, d = canvas(); dashed_circle(d)
    rrect(d, (120, 140, 392, 372), 14, outline=DARK, w=14)
    d.rectangle(P(127, 147, 385, 200), fill=ORANGE)
    for y in (258, 315):
        line(d, [(120, y), (392, y)], DARK, 10)
    for x in (211, 302):
        line(d, [(x, 140), (x, 372)], DARK, 10)
    save(im, "s6_dataframe")


def stats():
    im, d = canvas(); dashed_circle(d)
    pts = [(x, 360 - 190 * math.exp(-((x - 256) / 62) ** 2)) for x in range(120, 393, 4)]
    line(d, pts, DARK, 14)
    line(d, [(110, 362), (402, 362)], DARK, 12)
    line(d, [(256, 170), (256, 362)], ORANGE, 12)
    line(d, [(194, 300), (318, 300)], ORANGE, 12)
    arrowhead(d, 194, 300, 180, ORANGE, 26)
    arrowhead(d, 318, 300, 0, ORANGE, 26)
    save(im, "s6_stats")


def parquet():
    im, d = canvas(); dashed_circle(d)
    for i, (dx, dy) in enumerate([(60, -40), (30, -10), (0, 20)]):
        x0, y0 = 150 + dx, 150 + dy
        fill = ORANGE if i == 2 else WHITE
        d.polygon(P(x0, y0, x0 + 130, y0, x0 + 170, y0 + 40, x0 + 170, y0 + 200, x0, y0 + 200), fill=fill)
        d.line(P(x0, y0, x0 + 130, y0, x0 + 170, y0 + 40, x0 + 170, y0 + 200, x0, y0 + 200, x0, y0),
               fill=DARK, width=12 * S, joint="curve")
    for k in range(3):
        y = 250 + k * 36
        line(d, [(172, y), (290, y)], DARK, 10)
    save(im, "s6_parquet")


def distributor():
    im, d = canvas(); dashed_circle(d)
    rrect(d, (196, 100, 316, 180), 14, outline=DARK, fill=ORANGE, w=12)
    line(d, [(256, 180), (256, 240)], DARK, 12)
    line(d, [(146, 240), (366, 240)], DARK, 12)
    for x in (146, 256, 366):
        line(d, [(x, 240), (x, 290)], DARK, 12)
        rrect(d, (x - 46, 300, x + 46, 380), 12, outline=DARK, w=12)
        line(d, [(x - 22, 340), (x + 22, 340)], DARK, 10)
    save(im, "s6_distributor")


def ddp():
    im, d = canvas(); dashed_circle(d)
    for x0 in (110, 290):
        rrect(d, (x0, 190, x0 + 112, 302), 12, outline=DARK, w=12)
        rrect(d, (x0 + 30, 220, x0 + 82, 272), 6, fill=ORANGE)
        for k in range(3):
            o = 28 + k * 28
            line(d, [(x0 + o, 172), (x0 + o, 190)], DARK, 8)
            line(d, [(x0 + o, 302), (x0 + o, 320)], DARK, 8)
    arc(d, (180, 100, 332, 230), 200, 340, DARK, 12)
    arrowhead(d, 318, 140, 30, DARK, 30)
    arc(d, (180, 262, 332, 392), 20, 160, DARK, 12)
    arrowhead(d, 194, 352, 210, DARK, 30)
    save(im, "s6_ddp")


# ---------- slide 16: platforms ----------
def cloud():
    im, d = canvas()
    for box in [(110, 210, 250, 350), (180, 140, 340, 300), (280, 200, 410, 330)]:
        ell(d, box, fill=DARK)
    d.rectangle(P(180, 270, 345, 350), fill=DARK)
    for box in [(124, 224, 236, 336), (194, 154, 326, 286), (294, 214, 396, 316)]:
        ell(d, box, fill=WHITE)
    d.rectangle(P(180, 280, 345, 336), fill=WHITE)
    d.rectangle(P(178, 336, 350, 350), fill=DARK)
    for i, x in enumerate((205, 256, 307)):
        line(d, [(x, 350), (x, 400)], ORANGE if i == 1 else DARK, 12)
        ell(d, (x - 16, 396, x + 16, 428), outline=DARK, w=10)
    save(im, "s16_cloud")


def gpu_card():
    im, d = canvas()
    rrect(d, (80, 150, 432, 340), 18, outline=DARK, w=14)
    ell(d, (120, 180, 250, 310), outline=DARK, w=12)
    ell(d, (170, 230, 200, 260), fill=ORANGE)
    ell(d, (262, 180, 392, 310), outline=DARK, w=12)
    ell(d, (312, 230, 342, 260), fill=ORANGE)
    for k in range(6):
        x = 120 + k * 40
        line(d, [(x, 340), (x, 372)], DARK, 12)
    line(d, [(60, 150), (60, 360)], DARK, 12)
    save(im, "s16_gpu")


def laptop():
    im, d = canvas()
    rrect(d, (120, 130, 392, 320), 14, outline=DARK, w=14)
    d.rectangle(P(150, 160, 362, 290), fill=ORANGE)
    d.polygon(P(70, 340, 442, 340, 412, 380, 100, 380), fill=DARK)
    save(im, "s16_laptop")


def server_stack():
    im, d = canvas()
    for i in range(3):
        y = 120 + i * 100
        rrect(d, (130, y, 382, y + 80), 12, outline=DARK, w=14)
        ell(d, (160, y + 28, 184, y + 52), fill=ORANGE)
        line(d, [(220, y + 40), (340, y + 40)], DARK, 12)
    save(im, "s16_servers")


if __name__ == "__main__":
    for f in (hourglass, clock_late, magnifier, pipeline, df_table, stats, parquet,
              distributor, ddp, cloud, gpu_card, laptop, server_stack):
        f()
    print(sorted(p.name for p in OUT.glob("*.png")))
