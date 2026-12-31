"""The shapes of the Orion icon set: app tiles, folders, files and plain signs. Signs come from Bootstrap Icons (MIT)."""
import os
import re

STAR = "M128 2L153.6 102.4L254 128L153.6 153.6L128 254L102.4 153.6L2 128L102.4 102.4Z"
SIGNS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "signs")
LIBRARY = os.environ.get("ORION_SIGN_LIBRARY")
used = set()


def glyph(name, paths=None):
    """The inner paths of a 16-box sign, or only some of them (by number)."""
    used.add(name)
    path = os.path.join(SIGNS, name + ".svg")
    if not os.path.exists(path) and LIBRARY and os.path.exists(os.path.join(LIBRARY, name + ".svg")):
        os.makedirs(SIGNS, exist_ok=True)
        with open(os.path.join(LIBRARY, name + ".svg"), "rb") as source, open(path, "wb") as target:
            target.write(source.read())
    with open(path, encoding="utf-8") as f:
        body = re.sub(r"^.*?<svg[^>]*>|</svg>\s*$", "", f.read(), flags=re.S)
    body = re.sub(r"\s*\n\s*", "", body)
    if paths is not None:
        body = "".join(re.findall(r"<path[^>]*/>", body)[i] for i in paths)
    return body


def place(name, cx, cy, size, fill="#f4f4f5", opacity=1, extra=""):
    """A sign (or the star) centred on cx, cy."""
    k, box, body = (size / 256, 256, f'<path d="{STAR}"/>') if name == "star" else (size / 16, 16, glyph(name))
    o = f' opacity="{opacity:g}"' if opacity != 1 else ""
    return f'<g fill="{fill}"{o} transform="translate({cx - box * k / 2:g} {cy - box * k / 2:g}) scale({k:g})"{extra}>{body}</g>'


def svg(body, defs="", box=64, size=None):
    size = size or box
    d = f"<defs>{defs}</defs>" if defs else ""
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 {box} {box}">{d}{body}</svg>\n'


def tile(name, size=30, fill="url(#s)"):
    """An app of the system: a dark plate made of two sheets with a lit edge, and a white sign on it (None: only the plate)."""
    defs = ('<linearGradient id="p" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#23262e"/><stop offset="1" stop-color="#111217"/></linearGradient>'
            '<linearGradient id="q" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#33475c"/><stop offset="1" stop-color="#1b2633"/></linearGradient>'
            '<linearGradient id="e" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff" stop-opacity=".34"/><stop offset=".5" stop-color="#fff" stop-opacity=".12"/><stop offset="1" stop-color="#fff" stop-opacity=".07"/></linearGradient>'
            '<linearGradient id="l" x1="0" y1="1" x2="1" y2="0"><stop offset="0" stop-color="#a8ccd8" stop-opacity=".05"/><stop offset="1" stop-color="#a8ccd8" stop-opacity=".6"/></linearGradient>'
            '<linearGradient id="s" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#f4f4f5"/><stop offset="1" stop-color="#cfdde3"/></linearGradient>'
            '<clipPath id="c"><rect x="4" y="4" width="56" height="56" rx="14"/></clipPath>')
    return svg('<rect x="4" y="4" width="56" height="56" rx="14" fill="url(#p)"/>'
               '<g clip-path="url(#c)"><path d="M60 4V34C44 36 28 46 18 60H4V4Z" fill="url(#q)" opacity=".55"/><path d="M60 34C44 36 28 46 18 60" fill="none" stroke="url(#l)" stroke-width="1"/></g>'
               '<rect x="4.5" y="4.5" width="55" height="55" rx="13.5" fill="none" stroke="url(#e)"/>'
               + (place(name, 32, 32, size, fill) if name else ""), defs)


def folder(name=None, size=17, open_=False):
    """A folder of cold slate: the back with its tab, the front sheet with a lit edge, a quiet sign on it."""
    defs = ('<linearGradient id="b" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#2c3d4e"/><stop offset="1" stop-color="#1e2a37"/></linearGradient>'
            '<linearGradient id="f" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#4c6579"/><stop offset="1" stop-color="#31465a"/></linearGradient>'
            '<linearGradient id="t" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#cfe4ec" stop-opacity=".85"/><stop offset="1" stop-color="#cfe4ec" stop-opacity=".25"/></linearGradient>')
    front = "M4 28.5A4.5 4.5 0 0 1 8.500 24H55.500A4.500 4.500 0 0 1 60 28.500V49A5 5 0 0 1 55 54H9A5 5 0 0 1 4 49Z"
    edge = "M4.600 28.500A4 4 0 0 1 8.600 24.500H55.400A4 4 0 0 1 59.400 28.500"
    if open_:
        front = "M9.500 30A4.500 4.500 0 0 1 13.800 26.800H60.500A3 3 0 0 1 63.300 30.900L57.500 50.600A4.800 4.800 0 0 1 52.900 54H7.500A3.500 3.500 0 0 1 4.100 49.600Z"
        edge = "M10 30.200A4 4 0 0 1 13.900 27.300H60.400"
    body = ('<path d="M4 15A5 5 0 0 1 9 10H22.300A5 5 0 0 1 25.900 11.500L29.600 15.300A4 4 0 0 0 32.400 16.500H55A5 5 0 0 1 60 21.500V48H4Z" fill="url(#b)"/>'
            f'<path d="{front}" fill="url(#f)"/><path d="{edge}" fill="none" stroke="url(#t)" stroke-width="1"/>')
    if name:
        body += place(name, 32 + (1 if open_ else 0), 39.500, size * (1.25 if name == "star" else 1), "#e6f0f4", .92)
    return svg(body, defs)


def sheet(name=None, size=21, letters=None, fill="#cfe4ec"):
    """A file: a dark sheet with a folded corner, and a sign or a few letters for what is in it."""
    defs = ('<linearGradient id="p" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#444c59"/><stop offset="1" stop-color="#2c323c"/></linearGradient>'
            '<linearGradient id="k" x1="0" y1="1" x2="1" y2="0"><stop offset="0" stop-color="#8fa6b6"/><stop offset="1" stop-color="#566878"/></linearGradient>')
    body = ('<path d="M12 9A5 5 0 0 1 17 4H39L52 17V55A5 5 0 0 1 47 60H17A5 5 0 0 1 12 55Z" fill="url(#p)"/>'
            '<path d="M12.500 9A4.500 4.500 0 0 1 17 4.500H38.800L51.500 17.200V55A4.500 4.500 0 0 1 47 59.500H17A4.500 4.500 0 0 1 12.500 55Z" fill="none" stroke="#fff" stroke-opacity=".16"/>'
            '<path d="M39 4V13A4 4 0 0 0 43 17H52Z" fill="url(#k)"/>')
    if name:
        body += place(name, 32, 37, size, fill)
    if letters:
        body += f'<path d="{letters}" fill="{fill}"/>'
    return svg(body, defs)


def sign(name, size=16, fill="#e9edf0", box=16, opacity=1):
    """A plain sign for bars, buttons and menus."""
    return svg(place(name, box / 2, box / 2, size, fill, opacity), box=box)


def layered(*layers, box=16, fill="#e9edf0"):
    """Signs on top of each other, each with its own brightness; a level is shown by what is lit."""
    body = ""
    for layer in layers:
        name, light = layer[0], layer[1]
        if name == "wifi-dot":
            inner = glyph("wifi-1")
            inner = re.sub(r'd="[^"]*?(M9\.06 12\.44|m-1\.98[^"]*|M9\.06)', r'd="\1', inner)
            inner = '<path d="M9.060 12.440c.196-.196.198-.52-.040-.660A2 2 0 0 0 8 11.500a2 2 0 0 0-1.020.280c-.238.140-.236.464-.040.660l.706.706a.5.5 0 0 0 .707 0l.707-.707z"/>'
        else:
            inner = glyph(name, layer[2] if len(layer) > 2 else None)
        body += f'<g fill="{fill}"' + (f' opacity="{light:g}"' if light != 1 else "") + f">{inner}</g>"
    return svg(body, box=box)


def corner(name, fill, box=16):
    """A small sign in the lower right corner, laid over another icon by the bar."""
    return svg('<rect x="7.500" y="7.500" width="8.500" height="8.500" rx="2.400" fill="#0c0c0f"/>' + place(name, 11.75, 11.75, 7, fill), box=box)


def word_sign(outline, box=64, fill="#e9edf0"):
    """One letter or number as a sign, in a thin frame."""
    return svg('<rect x="8" y="12" width="48" height="40" rx="9" fill="none" stroke="#e9edf0" stroke-opacity=".5" stroke-width="3"/>'
               f'<g transform="translate(0 -5.500)"><path d="{outline}" fill="{fill}"/></g>', box=box)


def emblem(name, fill="#f4f4f5", box=16):
    """The small plate that sits on the corner of a file or folder."""
    return svg('<rect x="1" y="1" width="14" height="14" rx="4.500" fill="#101116" stroke="#fff" stroke-opacity=".22" stroke-width=".8"/>'
               + place(name, 8, 8, 10 if name == "star" else 8.500, fill), box=box)


def logo(box=64, size=60):
    """The star for menus and bars: white and flat, with a dark hair around it that only shows on a light ground."""
    k = size / 256
    return svg(f'<path d="{STAR}" transform="translate({box / 2 - 128 * k:g} {box / 2 - 128 * k:g}) scale({k:g})" fill="none" '
               'stroke="#0c0c0f" stroke-opacity=".62" stroke-width="13" stroke-linejoin="round"/>' + place("star", box / 2, box / 2, size - 2), box=box)


def symbolic_star(box=16):
    """The star as a symbolic icon: takes the colour of the text around it."""
    return svg(place("star", box / 2, box / 2, box - 1, "#bebebe"), box=box)


def mark(box=64, size=60, glow=False):
    """The star itself: white, flat, never in a frame."""
    defs = body = ""
    if glow:
        defs = '<radialGradient id="g"><stop offset="0" stop-color="#a0d2e6" stop-opacity=".38"/><stop offset=".45" stop-color="#a0d2e6" stop-opacity=".12"/><stop offset="1" stop-color="#a0d2e6" stop-opacity="0"/></radialGradient>'
        body = f'<circle cx="{box / 2}" cy="{box / 2}" r="{box / 2}" fill="url(#g)"/>'
    return svg(body + place("star", box / 2, box / 2, size), defs, box)
