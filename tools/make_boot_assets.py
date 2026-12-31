#!/usr/bin/env python3
"""Draw the pictures of the Orion boot screen.

    python3 tools/make_boot_assets.py [output folder]     (default: system/plymouth/orion)

Needs python3-cairo and python3-pil (both are on Raspberry Pi OS). The result is
always the same: the noise that hides colour steps in the glow is seeded.

One set of pictures is made for every star size, so the star is never scaled on
screen and its edges stay sharp on a 5 inch panel and on a 4K monitor.
"""
import math
import os
import random
import sys

import cairo
from PIL import Image, ImageDraw, ImageFont

STAR_SIZES = (64, 96, 128, 160, 240, 320, 480)
GLOW_SIZES = (64, 96, 128, 160, 240)
GLOW_FACTOR = 2.75
GLOW_COLOUR = (160, 210, 230)
WHITE = (244, 244, 245)
WORD_EM = 0.74
GLOW_PEAK = 0.42

# The Orion star in a 256 x 256 box
STAR = ((128, 2), (153.6, 102.4), (254, 128), (153.6, 153.6),
        (128, 254), (102.4, 153.6), (2, 128), (102.4, 102.4))


def surface(w, h):
    s = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
    c = cairo.Context(s)
    c.set_antialias(cairo.ANTIALIAS_BEST)
    return s, c


def save_white(s, path):
    """Save the shape as white pixels with the drawn opacity (straight alpha)."""
    w, h = s.get_width(), s.get_height()
    s.flush()
    alpha = Image.frombuffer("RGBA", (w, h), bytes(s.get_data()), "raw", "BGRA",
                             s.get_stride(), 1).getchannel("A")
    out = Image.new("RGBA", (w, h), WHITE + (0,))
    out.putalpha(alpha)
    out.save(path, optimize=True)


def star(size, path):
    s, c = surface(size, size)
    c.scale(size / 256.0, size / 256.0)
    c.move_to(*STAR[0])
    for p in STAR[1:]:
        c.line_to(*p)
    c.close_path()
    c.set_source_rgb(1, 1, 1)
    c.fill()
    save_white(s, path)


def dot(size, path):
    s, c = surface(size, size)
    c.arc(size / 2.0, size / 2.0, size / 2.0 - 0.5, 0, 2 * math.pi)
    c.set_source_rgb(1, 1, 1)
    c.fill()
    save_white(s, path)


def lock(size, path):
    s, c = surface(size, size)
    c.scale(size / 24.0, size / 24.0)
    c.set_source_rgb(1, 1, 1)
    c.set_line_width(1.8)
    c.new_path()
    c.move_to(7.6, 11)
    c.line_to(7.6, 7.6)
    c.arc(12, 7.6, 4.4, math.pi, 0)
    c.line_to(16.4, 11)
    c.stroke()
    x, y, w, h, r = 4.5, 10.6, 15.0, 10.9, 2.6
    c.new_sub_path()
    c.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    c.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    c.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    c.arc(x + r, y + r, r, math.pi, 1.5 * math.pi)
    c.close_path()
    c.fill()
    save_white(s, path)


def blurred_star(grid, star_size, sigma):
    """The star, blurred, as a list of rows with numbers 0..1 (no 8 bit steps)."""
    s, c = surface(grid, grid)
    c.translate((grid - star_size) / 2.0, (grid - star_size) / 2.0)
    c.scale(star_size / 256.0, star_size / 256.0)
    c.move_to(*STAR[0])
    for p in STAR[1:]:
        c.line_to(*p)
    c.close_path()
    c.fill()
    s.flush()
    raw, stride = bytes(s.get_data()), s.get_stride()
    rows = [[raw[y * stride + x * 4 + 3] / 255.0 for x in range(grid)] for y in range(grid)]
    reach = int(sigma * 3.2)
    k = [math.exp(-0.5 * (i / sigma) ** 2) for i in range(-reach, reach + 1)]
    total = sum(k)
    k = [v / total for v in k]
    for _ in range(2):
        done = []
        for row in rows:
            pad = [0.0] * reach + row + [0.0] * reach
            done.append([sum(map(float.__mul__, k, pad[x:x + 2 * reach + 1])) for x in range(grid)])
        rows = [list(col) for col in zip(*done)]
    return rows


def glow_field():
    """Light around the star on a small grid: a tight and a wide blur, zero at the border."""
    grid = int(round(64 * GLOW_FACTOR / 2.0)) * 2
    tight = blurred_star(grid, 64, 6.5)
    wide = blurred_star(grid, 64, 19.0)
    top_t = max(map(max, tight))
    top_w = max(map(max, wide))
    half = grid / 2.0
    field = []
    for y in range(grid):
        row = []
        for x in range(grid):
            r = min(1.0, math.hypot(x + 0.5 - half, y + 0.5 - half) / half)
            edge = 1.0 - r * r
            row.append((0.45 * tight[y][x] / top_t + 0.55 * wide[y][x] / top_w) * edge)
        field.append(row)
    return field


def glow(star_size, field, path):
    size = int(round(star_size * GLOW_FACTOR / 2.0)) * 2
    grid = len(field)
    rnd = random.Random(star_size)
    step = grid / float(size)
    data = bytearray(size * size)
    for j in range(size):
        v = min(max((j + 0.5) * step - 0.5, 0.0), grid - 1.001)
        y0 = int(v)
        fy = v - y0
        up, low = field[y0], field[y0 + 1]
        for i in range(size):
            u = min(max((i + 0.5) * step - 0.5, 0.0), grid - 1.001)
            x0 = int(u)
            fx = u - x0
            a = (up[x0] * (1 - fx) + up[x0 + 1] * fx) * (1 - fy) + \
                (low[x0] * (1 - fx) + low[x0 + 1] * fx) * fy
            a *= GLOW_PEAK * 255.0
            if a > 0.02:
                # noise of one step: no visible rings on a dark screen
                data[j * size + i] = max(0, min(255, int(a + rnd.random())))
    out = Image.new("RGBA", (size, size), GLOW_COLOUR + (0,))
    out.putalpha(Image.frombytes("L", (size, size), bytes(data)))
    out.save(path, optimize=True)


def text_size(star_size):
    """Height of the text beside this star, the same rule as font_size () in the script."""
    return 13 if star_size <= 64 else max(16, int(star_size * 0.092))


def word(star_size, out):
    """The word beside the star, as on the wallpaper: "Ori" upright, "on" in italics. All pictures of one size have the
    same box, so the script puts them on the same place: word-N-0 ... word-N-4 one letter each, word-N the whole word."""
    fonts = os.path.join(os.path.dirname(os.path.abspath(__file__)), "../fonts/OrionDisplay-%s.ttf")
    k = 4
    em = star_size * WORD_EM * k
    upright, slanted = (ImageFont.truetype(fonts % style, int(round(em))) for style in ("Regular", "Italic"))
    pad = int(em * 0.12)
    x, spots = pad, []
    for text, font in (("Ori", upright), ("on", slanted)):
        spots += [(letter, font, x + font.getlength(text[:n + 1]) - font.getlength(letter)) for n, letter in enumerate(text)]
        x += font.getlength(text)
    wide = (int(x + pad) // (2 * k) + 1) * 2 * k
    cap = -upright.getbbox("O", anchor="ls")[1]
    high = (int(cap * 1.7) // (2 * k) + 1) * 2 * k
    base = (high + cap) // 2
    whole = Image.new("L", (wide, high), 0)
    for n, (letter, font, at) in enumerate(spots):
        one = Image.new("L", (wide, high), 0)
        ImageDraw.Draw(one).text((at, base), letter, 255, font=font, anchor="ls")
        whole = Image.composite(Image.new("L", whole.size, 255), whole, one)
        save_mask(one.resize((wide // k, high // k), Image.LANCZOS), os.path.join(out, "word-%d-%d.png" % (star_size, n)))
    save_mask(whole.resize((wide // k, high // k), Image.LANCZOS), os.path.join(out, "word-%d.png" % star_size))


def save_mask(mask, path):
    picture = Image.new("RGBA", mask.size, WHITE + (0,))
    picture.putalpha(mask)
    picture.save(path, optimize=True)


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(here, "../system/plymouth/orion")
    os.makedirs(out, exist_ok=True)
    for n in STAR_SIZES:
        star(n, os.path.join(out, "star-%d.png" % n))
        dot(int(round(text_size(n) * 0.5)), os.path.join(out, "dot-%d.png" % n))
        word(n, out)
        lock(int(round(text_size(n) * 1.25)), os.path.join(out, "lock-%d.png" % n))
    field = glow_field()
    for n in GLOW_SIZES:
        glow(n, field, os.path.join(out, "glow-%d.png" % n))
    Image.new("RGBA", (4, 4), WHITE + (255,)).save(os.path.join(out, "white.png"))
    total = sum(os.path.getsize(os.path.join(out, f)) for f in os.listdir(out)
                if f.endswith(".png"))
    print("%d pictures, %d kB" % (len([f for f in os.listdir(out) if f.endswith(".png")]),
                                  total // 1024))


if __name__ == "__main__":
    main()
