# tools/lab/pictures.py — draws the test pictures into lab/pictures/. We made them, so the right answers are certain.
import math
import os

from PIL import Image, ImageDraw, ImageFont

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../lab/pictures")
INK = "#1b2330"


def font(n):
    return ImageFont.load_default(size=n)


def new(w=800, h=600, c="#ffffff"):
    im = Image.new("RGB", (w, h), c)
    return im, ImageDraw.Draw(im)


def arrow(d, x1, y1, x2, y2):
    d.line((x1, y1, x2, y2), fill=INK, width=6)
    a = math.atan2(y2 - y1, x2 - x1)
    d.polygon([(x2, y2)] + [(x2 - 22 * math.cos(a + s), y2 - 22 * math.sin(a + s)) for s in (0.45, -0.45)], fill=INK)


def receipt():
    im, d = new(500, 640, "#fbfaf4")
    d.text((250, 50), "CORNER BAKERY", font=font(34), fill=INK, anchor="mm")
    for i, (a, b) in enumerate([("Sourdough loaf", "4.20"), ("Cinnamon bun x2", "5.60"), ("Flat white", "3.40"), ("Oat milk", "0.40"), ("Carrier bag", "0.75")]):
        d.text((40, 130 + i * 50), a, font=font(26), fill=INK)
        d.text((460, 130 + i * 50), b, font=font(26), fill=INK, anchor="ra")
    d.line((40, 400, 460, 400), fill=INK, width=3)
    for y, a, b, n in ((430, "TOTAL", "14.35", 34), (500, "Cash", "20.00", 26), (550, "Change", "5.65", 26)):
        d.text((40, y), a, font=font(n), fill=INK)
        d.text((460, y), b, font=font(n), fill=INK, anchor="ra")
    return im


def clock():
    im, d = new(600, 600)
    d.ellipse((40, 40, 560, 560), outline=INK, width=12)
    at = lambda deg, r: (300 + r * math.sin(math.radians(deg)), 300 - r * math.cos(math.radians(deg)))
    for h in range(1, 13):
        d.text(at(h * 30, 215), str(h), font=font(44), fill=INK, anchor="mm")
    d.line((300, 300, *at(4 * 30 + 20, 120)), fill=INK, width=16)
    d.line((300, 300, *at(240, 180)), fill=INK, width=8)
    d.ellipse((286, 286, 314, 314), fill=INK)
    return im


def shapes():
    im, d = new()
    red, blue, green = "#d62f2f", "#2f62d6", "#2f9e55"
    for x, y in ((90, 90), (300, 140), (520, 80), (700, 210), (160, 400), (430, 330), (640, 500)):
        d.ellipse((x - 42, y - 42, x + 42, y + 42), fill=red)
    for x, y in ((200, 240), (560, 380), (330, 500)):
        d.rectangle((x - 40, y - 40, x + 40, y + 40), fill=red)
    for x, y, c in ((420, 200, blue), (80, 260, green), (720, 360, blue), (260, 330, green), (500, 520, blue)):
        d.ellipse((x - 42, y - 42, x + 42, y + 42), fill=c)
    return im


def chart():
    im, d = new()
    d.text((400, 45), "Sales by month", font=font(34), fill=INK, anchor="mm")
    d.line((80, 500, 760, 500), fill=INK, width=4)
    for i, (m, v) in enumerate((("Jan", 310), ("Feb", 240), ("Mar", 150), ("Apr", 185), ("May", 390), ("Jun", 275))):
        x = 110 + i * 108
        d.rectangle((x, 500 - v, x + 70, 500), fill="#4f7fd9")
        d.text((x + 35, 530), m, font=font(28), fill=INK, anchor="mm")
    return im


def sign():
    im, d = new(600, 600, "#cfd8e3")
    d.rounded_rectangle((60, 60, 540, 540), 30, fill="#ffffff", outline="#1d4fa3", width=12)
    for y, s, n in ((140, "PERMIT HOLDERS ONLY", 38), (230, "Mon - Sat", 46), (300, "8 am - 6 pm", 46), (420, "Free at all other times", 36)):
        d.text((300, y), s, font=font(n), fill="#1d4fa3", anchor="mm")
    return im


def route():
    im, d = new()
    spots = {"start": (110, 480), "A": (110, 120), "B": (400, 120), "C": (690, 120), "D": (690, 480), "E": (400, 480)}
    path = ((110, 480), (260, 300), (400, 300), (540, 300), (690, 480))
    for p, q in zip(path, path[1:]):
        s = math.hypot(q[0] - p[0], q[1] - p[1])
        ux, uy = (q[0] - p[0]) / s, (q[1] - p[1]) / s
        arrow(d, p[0] + ux * 48, p[1] + uy * 48, q[0] - ux * (52 if q == path[-1] else 6), q[1] - uy * (52 if q == path[-1] else 6))
    for k, (x, y) in spots.items():
        if k == "start":
            d.rectangle((x - 40, y - 40, x + 40, y + 40), fill="#2f9e55")
        else:
            d.ellipse((x - 42, y - 42, x + 42, y + 42), outline=INK, width=5, fill="#ffffff")
            d.text((x, y), k, font=font(44), fill=INK, anchor="mm")
    return im


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    for f in (receipt, clock, shapes, chart, sign, route):
        f().save(os.path.join(OUT, f.__name__ + ".png"), optimize=True)
    print("6 pictures in lab/pictures")
