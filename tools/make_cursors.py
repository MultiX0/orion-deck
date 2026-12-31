#!/usr/bin/env python3
"""Draws the mouse pointers theme/icons/Orion/cursors: near-black with a white edge, so that they show on every ground.

    python3 tools/make_cursors.py            needs rsvg-convert and Pillow
    python3 tools/make_cursors.py sheet.png  also writes a picture of all of them

Everything is drawn in a box of 32 units; a pointer of nominal size 24 is 32 pixels wide.
"""
import io
import math
import os
import struct
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "theme", "icons", "Orion", "cursors")
SIZES = (24, 32, 48, 64)
STAR = "M128 2L153.6 102.4L254 128L153.6 153.6L128 254L102.4 153.6L2 128L102.4 102.4Z"
INK, EDGE = "#0c0c10", "#f4f4f5"


def shape(d, width=1.7, fill=INK):
    """A filled form with the white edge around it."""
    return (f'<path d="{d}" fill="{EDGE}" stroke="{EDGE}" stroke-width="{2 * width}" stroke-linejoin="round"/>'
            f'<path d="{d}" fill="{fill}" stroke="{fill}" stroke-width=".5" stroke-linejoin="round"/>')


def lines(d, thick=2.1, edge=1.5):
    """Strokes with the white edge around them."""
    common = f'd="{d}" fill="none" stroke-linecap="round" stroke-linejoin="round"'
    return (f'<path {common} stroke="{EDGE}" stroke-width="{thick + 2 * edge}"/>'
            f'<path {common} stroke="{INK}" stroke-width="{thick}"/>')


def hand(fingers, palm):
    """A hand out of rounded strokes: first everything in white and wider, then in ink, then the gaps."""
    white = "".join(f'<path d="{d}" stroke-width="{w + 3.2}"/>' for d, w in fingers)
    ink = "".join(f'<path d="{d}" stroke-width="{w}"/>' for d, w in fingers)
    return (f'<g fill="none" stroke-linecap="round" stroke-linejoin="round"><g stroke="{EDGE}">{white}'
            f'<path d="{palm}" fill="{EDGE}" stroke-width="3.200"/></g><g stroke="{INK}">{ink}<path d="{palm}" fill="{INK}" stroke-width=".4"/></g></g>')


def star(cx, cy, size, light=1.0, glow=0.0):
    k = size / 256
    halo = f'<circle cx="{cx}" cy="{cy}" r="{size * .72:g}" fill="url(#g)" opacity="{glow:g}"/>' if glow else ""
    place = f'transform="translate({cx - 128 * k:g} {cy - 128 * k:g}) scale({k:g})"'
    return (halo + f'<path d="{STAR}" {place} fill="{INK}" stroke="{INK}" stroke-width="{2.6 / k:g}" stroke-linejoin="round"/>'
            f'<path d="{STAR}" {place} fill="{EDGE}" fill-opacity="{light:g}"/>')


def turned(body, degrees):
    return f'<g transform="rotate({degrees} 16 16)">{body}</g>'


ARROW = shape("M6 4.500L24 15.100L15.400 17.500L12 25.900Z")
PALM = "M9.800 16.500L24 17.400L23.400 22.500C22.800 26.300 20.800 28 17.500 28H15.500C12.900 28 11.200 27 9.800 24.800L7.800 20.500Z"
POINT = hand([("M12.400 6.400V17", 3.7), ("M16.500 13V17.500", 3.7), ("M20.300 13.900V18", 3.6), ("M23.300 15.600V19", 3.2), ("M7.600 17.200L11 21.500", 3.4)], PALM)
OPEN = hand([("M10.300 10.200L11.200 17.500", 3.5), ("M14.300 7V16.500", 3.6), ("M18.500 7.600L18.300 17", 3.6), ("M22.600 10.600L22 18", 3.4), ("M6 17L10.500 22", 3.4)], PALM)
SHUT = hand([("M10.900 14.200V18", 3.5), ("M14.600 12.800V17.500", 3.6), ("M18.400 13V17.500", 3.6), ("M22 14.500V18.500", 3.4), ("M8 18.500L10.500 22", 3.2)], PALM)
BOTH = "M4.500 16L10.300 10.800V14.500H21.700V10.800L27.500 16L21.700 21.200V17.500H10.300V21.200Z"
DOUBLE = shape(BOTH, 1.6)
SPLIT = shape("M3.500 16L8.900 11.200V14.700H12.500V17.300H8.900V20.800Z M28.500 16L23.100 11.200V14.700H19.500V17.300H23.100V20.800Z", 1.5) + shape("M14.700 7H17.300V25H14.700Z", 1.5)
MOVE = shape("M16 3.500L20.400 8.400H17.400V14.600H23.600V11.600L28.500 16L23.600 20.400V17.400H17.400V23.600H20.400L16 28.500L11.600 23.600H14.600V17.400H8.400V20.400L3.500 16L8.400 11.600V14.600H14.600V8.400H11.600Z", 1.5)
BEAM = lines("M12.200 6.200C14.600 6.200 16 6.800 16 8.600C16 6.800 17.400 6.200 19.800 6.200M16 8V24M12.200 25.800C14.600 25.800 16 25.200 16 23.400C16 25.200 17.400 25.800 19.800 25.800", 1.7, 1.4)
ZOOM = ('<circle cx="14" cy="14" r="7.800" fill="#0c0c10" fill-opacity=".28"/>'
        + lines("M14 6.200A7.800 7.800 0 1 1 13.990 6.200ZM19.800 19.800L26 26", 2.2, 1.5))


def badge(body):
    """A small sign beside the arrow."""
    return ARROW + f'<g transform="translate(15.500 15.500) scale(.5)">{body}</g>'


def upward(degrees):
    return turned(shape("M16 5L23 12.800H18V27H14V12.800H9Z", 1.6), degrees)


def beat(n, of):
    """The waiting star: its light comes and goes, it never turns."""
    return (1 - math.cos(2 * math.pi * n / of)) / 2


FRAMES = 14
CURSORS = {
    "default": (ARROW, 6, 4.5, "left_ptr arrow top_left_arrow left_arrow X_cursor x-cursor"),
    "right_ptr": (f'<g transform="translate(32 0) scale(-1 1)">{ARROW}</g>', 26, 4.5, "draft_large draft_small"),
    "pointer": (POINT, 12.4, 5, "hand hand1 hand2 pointing_hand pointer-hand e29285e634086352946a0e7090d73106 9d800788f1b08800ae810202380a0822"),
    "grab": (OPEN, 16, 15, "openhand 5aca4d189052212118709018842178c0"),
    "grabbing": (SHUT, 16, 17, "closedhand dnd-ask 208530c400c041818281048008011002"),
    "text": (BEAM, 16, 16, "xterm ibeam"),
    "vertical-text": (turned(BEAM, 90), 16, 16, ""),
    "crosshair": (lines("M16 5V13M16 19V27M5 16H13M19 16H27", 1.7, 1.4), 16, 16, "cross cross_reverse diamond_cross tcross color-picker"),
    "cell": (shape("M14 7.500H18V14H24.500V18H18V24.500H14V18H7.500V14H14Z", 1.6), 16, 16, "plus"),
    "move": (MOVE, 16, 16, "fleur size_all all-scroll dnd-move 4498f0e0c1937ffe01fd06f973665830 9081237383d90e509aa00f00170e968f fcf21c00b30f7e3f83fe0dfd12e71cff"),
    "ew-resize": (DOUBLE, 16, 16, "e-resize w-resize h_double_arrow sb_h_double_arrow size_hor size-hor left_side right_side 028006030e0e7ebffc7f7070c0600140"),
    "ns-resize": (turned(DOUBLE, 90), 16, 16, "n-resize s-resize v_double_arrow sb_v_double_arrow double_arrow size_ver size-ver top_side bottom_side base_arrow_up base_arrow_down based_arrow_up based_arrow_down 00008160000006810000408080010102"),
    "nwse-resize": (turned(DOUBLE, 45), 16, 16, "nw-resize se-resize bd_double_arrow size_fdiag size-fdiag top_left_corner bottom_right_corner c7088f0f3e6c8088236ef8e1e3e70000"),
    "nesw-resize": (turned(DOUBLE, -45), 16, 16, "ne-resize sw-resize fd_double_arrow size_bdiag size-bdiag top_right_corner bottom_left_corner fcf1c3c7cd4491d801f1e1c78f100000"),
    "col-resize": (SPLIT, 16, 16, "split_h 14fef782d02440884392942c11205230 043a9f68147c53184671403ffa811cc5"),
    "row-resize": (turned(SPLIT, 90), 16, 16, "split_v 2870a09082c103050810ffdffffe0204 c07385c7190e701020ff7ffffd08103c"),
    "not-allowed": (lines("M16 7A9 9 0 1 1 15.990 7ZM9.800 9.800L22.200 22.200", 2.3, 1.5), 16, 16, "forbidden crossed_circle circle pirate"),
    "no-drop": (badge(lines("M16 5A11 11 0 1 1 15.990 5ZM8.400 8.400L23.600 23.600", 4.2, 2.6)), 6, 4.5, "dnd-no-drop dnd-none 03b6e0fcb3499374a867c041f52298f0"),
    "copy": (badge(lines("M16 6V26M6 16H26", 4.6, 2.8)), 6, 4.5, "dnd-copy 1081e37283d90000800003c07f3ef6bf 6407b0e94181790501fd1e167b474872 b66166c04f8c3109214a4fbd64a50fc8"),
    "alias": (badge(lines("M7 25L24 8M12 7H25V20", 4.4, 2.8)), 6, 4.5, "link dnd-link 640fb0e74195791501fd1ed57b41487f a2a266d0498c3104214a47bd64ab0fc8 3085a0e285430894940527032f8b26df"),
    "context-menu": (badge(lines("M6 8H26M6 16H26M6 24H26", 4, 2.6)), 6, 4.5, ""),
    "help": (badge(lines("M9.500 11C9.500 3 22.500 3 22.500 11C22.500 16 16 15.500 16 20.500M16 27.500V27.600", 4.2, 2.8)), 6, 4.5, "question_arrow whats_this left_ptr_help d9ce0ab605698f320427677b458ad60b 5c6cd98b3f3ebcb1f9c7f1c204630408"),
    "zoom-in": (ZOOM + '<path d="M14 10.800V17.200M10.800 14H17.200" stroke="#f4f4f5" stroke-width="1.800" stroke-linecap="round"/>', 14, 14, ""),
    "zoom-out": (ZOOM + '<path d="M10.800 14H17.200" stroke="#f4f4f5" stroke-width="1.800" stroke-linecap="round"/>', 14, 14, ""),
    "up_arrow": (upward(0), 16, 5, "sb_up_arrow center_ptr"),
    "sb_down_arrow": (upward(180), 16, 27, "down-arrow"),
    "sb_left_arrow": (upward(-90), 5, 16, "left-arrow"),
    "sb_right_arrow": (upward(90), 27, 16, "right-arrow"),
    "wait": ([star(16, 16, 20 + 3 * beat(n, FRAMES), .45 + .55 * beat(n, FRAMES), .15 + .85 * beat(n, FRAMES)) for n in range(FRAMES)], 16, 16, "watch"),
    "progress": ([ARROW + star(23, 23, 11 + 2 * beat(n, FRAMES), .45 + .55 * beat(n, FRAMES), .1 + .8 * beat(n, FRAMES)) for n in range(FRAMES)], 6, 4.5,
                 "left_ptr_watch half-busy 00000000000000020006000e7e9ffc3f 08e8e1c95fe2fc01f976f1e063a24ccd 3ecb610c1bf2410f44200f48c40d3599"),
}
DEFS = ('<defs><radialGradient id="g"><stop offset="0" stop-color="#a0d2e6" stop-opacity=".5"/><stop offset="1" stop-color="#a0d2e6" stop-opacity="0"/></radialGradient>'
        '<filter id="s" x="-20%" y="-20%" width="140%" height="150%"><feGaussianBlur in="SourceAlpha" stdDeviation="1"/><feOffset dy="1"/>'
        '<feComponentTransfer><feFuncA type="linear" slope=".45"/></feComponentTransfer><feMerge><feMergeNode/><feMergeNode in="SourceGraphic"/></feMerge></filter></defs>')


def picture(body, pixels):
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32" width="{pixels}" height="{pixels}">{DEFS}<g filter="url(#s)">{body}</g></svg>'
    png = subprocess.run(["rsvg-convert", "-w", str(pixels), "-h", str(pixels)], input=svg.encode(), capture_output=True, check=True).stdout
    return Image.open(io.BytesIO(png)).convert("RGBA")


def chunk(size, image, x, y, delay):
    """One picture of an Xcursor file: 36 bytes of header, then premultiplied ARGB in little endian."""
    raw = bytearray()
    for r, g, b, a in image.getdata():
        raw += bytes((b * a // 255, g * a // 255, r * a // 255, a))
    return struct.pack("<9I", 36, 0xfffd0002, size, 1, image.width, image.height, x, y, delay) + bytes(raw)


def cursor(name):
    drawing, x, y, _ = CURSORS[name]
    moving = isinstance(drawing, list)
    chunks = []
    for size in SIZES[:3] if moving else SIZES:
        pixels = round(size * 32 / 24)
        spot = [min(pixels - 1, int(v * pixels / 32)) for v in (x, y)]
        for frame in drawing if moving else [drawing]:
            chunks.append((size, chunk(size, picture(frame, pixels), *spot, 90 if moving else 0)))
    place = 16 + 12 * len(chunks)
    table = b""
    for size, data in chunks:
        table += struct.pack("<3I", 0xfffd0002, size, place)
        place += len(data)
    return b"Xcur" + struct.pack("<3I", 16, 0x10000, len(chunks)) + table + b"".join(d for _, d in chunks)


def main():
    os.makedirs(OUT, exist_ok=True)
    with ThreadPoolExecutor(8) as pool:
        files = dict(zip(CURSORS, pool.map(cursor, CURSORS)))
    names = set()
    for name, data in files.items():
        for each in [name] + CURSORS[name][3].split():
            if each in names:
                raise SystemExit(f"named twice: {each}")
            names.add(each)
            with open(os.path.join(OUT, each), "wb") as f:
                f.write(data)
    for old in os.listdir(OUT):
        if old not in names:
            os.unlink(os.path.join(OUT, old))
    print(len(files), "pointers,", len(names), "names")
    if len(sys.argv) > 1:
        sheet = Image.new("RGB", (10 * 74, math.ceil(len(CURSORS) / 10) * 74 * 2), "#101116")
        half = sheet.height // 2
        sheet.paste("#d8dde2", (0, half, sheet.width, sheet.height))
        for i, name in enumerate(CURSORS):
            drawing = CURSORS[name][0]
            image = picture(drawing[FRAMES // 2] if isinstance(drawing, list) else drawing, 64)
            for top in (0, half):
                sheet.paste(image, (i % 10 * 74 + 5, top + i // 10 * 74 + 5), image)
        sheet.save(sys.argv[1])


if __name__ == "__main__":
    main()
