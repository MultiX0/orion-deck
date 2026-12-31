#!/usr/bin/env python3
"""Draws the pictures of the login and the lock screen.   make_login_pictures.py FOLDER

login-default.png  1920x1080, no star: the login card already shows one, and on
                   an 800x480 screen a star in the picture would touch the card
lock.png           1920x1080 with the star above the password box
lock-4k.png        the same for screens wider than 1920
user.png           the star as user picture (the greeter shows it 80 px high)
"""
import math
import os
import sys

from PIL import Image, ImageDraw, ImageFilter

STAR = ((128, 2), (153.6, 102.4), (254, 128), (153.6, 153.6), (128, 254), (102.4, 153.6), (2, 128), (102.4, 102.4))
SHEETS = ((.70, .055, .4, (13, 15, 21), (44, 56, 72)),
          (.80, .050, 1.3, (15, 19, 28), (58, 76, 96)),
          (.90, .040, 2.4, (18, 25, 37), (84, 110, 132)))


def star(size, fill=1.0):
    k, m = 8, Image.new("L", (size * 8, size * 8), 0)
    off = (1 - fill) * size * k / 2
    ImageDraw.Draw(m).polygon([(off + x * fill * size * k / 256, off + y * fill * size * k / 256) for x, y in STAR],
                              fill=255)
    return m.resize((size, size), Image.LANCZOS)


def sheets(w, h):
    s, im = 2, Image.new("RGB", (w, h), (9, 9, 11))
    for y0, amp, phase, fill, edge in SHEETS:
        line = [(x * s, (y0 + amp * math.sin(x / w * math.pi * 1.25 + phase)) * h * s) for x in range(-4, w + 5, 4)]
        body, rim = Image.new("L", (w * s, h * s), 0), Image.new("L", (w * s, h * s), 0)
        ImageDraw.Draw(body).polygon(line + [(w * s + 9, h * s + 9), (-9, h * s + 9)], fill=255)
        ImageDraw.Draw(rim).line(line, fill=255, width=max(2, round(h / 540 * s)))
        body, rim = body.resize((w, h), Image.LANCZOS), rim.resize((w, h), Image.LANCZOS)
        lifted = Image.new("L", (w, h), 0)
        lifted.paste(body, (0, -round(h * .012)))
        lifted.paste(255, (0, h - round(h * .012) - 1, w, h))
        shade = lifted.filter(ImageFilter.GaussianBlur(h * .02)).point(lambda v: round(v * .45))
        im.paste((3, 3, 5), (0, 0), shade)
        im.paste(fill, (0, 0), body)
        im.paste(edge, (0, 0), rim.point(lambda v: round(v * .55)))
    return im


def with_star(im):
    w, h = im.size
    size, cx, cy = round(h * .17), w // 2, round(h * .225)
    mark, light = star(size), Image.new("L", (w, h), 0)
    light.paste(mark, (cx - size // 2, cy - size // 2))
    light = light.filter(ImageFilter.GaussianBlur(size * .2)).point(lambda v: round(v * .6))
    im.paste((160, 210, 230), (0, 0), light)
    im.paste((244, 244, 245), (cx - size // 2, cy - size // 2), mark)
    return im


def main():
    folder = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "../system/greeter")
    os.makedirs(folder, exist_ok=True)
    sheets(1920, 1080).save(os.path.join(folder, "login-default.png"), optimize=True)
    with_star(sheets(1920, 1080)).save(os.path.join(folder, "lock.png"), optimize=True)
    with_star(sheets(3840, 2160)).save(os.path.join(folder, "lock-4k.png"), optimize=True)
    user = Image.new("RGBA", (256, 256), (244, 244, 245, 0))
    user.putalpha(star(256, .82))
    user.save(os.path.join(folder, "user.png"), optimize=True)


if __name__ == "__main__":
    main()
