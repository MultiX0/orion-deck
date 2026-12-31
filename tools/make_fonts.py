#!/usr/bin/env python3
"""Makes the three Orion typefaces from their open sources (needs fonttools).

    make_fonts.py SOURCES fonts/        SOURCES holds playfair/, inter/ and dmmono/

Orion Display   Playfair Display, reduced to Latin, for headlines
Orion Sans      Inter with taller lines, for the interface. Some programs cut the feet of g, p and y when a typeface
                keeps its lines as short as Inter does (the Raspberry Pi file manager forgets four pixels per name).
Orion Mono      DM Mono for the terminal and for machine words; its medium weight serves as bold
All three carry the Orion star as a character, U+2726.
"""
import os
import sys

from fontTools.pens.t2CharStringPen import T2CharStringPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont

STAR = [(128, 2), (153.6, 102.4), (254, 128), (153.6, 153.6), (128, 254), (102.4, 153.6), (2, 128), (102.4, 102.4)]
OFL = ("This Font Software is licensed under the SIL Open Font License, Version 1.1. "
       "This license is available with a FAQ at: https://openfontlicense.org")
WEIGHTS = {"Light": 300, "Regular": 400, "Italic": 400, "Medium": 500, "SemiBold": 600, "Bold": 700}


def draw_star(pen, width, size, middle):
    """The star as an outline: `size` units high, centred in `width`, its centre `middle` above the baseline."""
    k = size / 252
    points = [(round(width / 2 + (x - 128) * k), round(middle - (y - 128) * k)) for x, y in STAR]
    pen.moveTo(points[0])
    for p in points[1:]:
        pen.lineTo(p)
    pen.closePath()


def add_star(font, width, size, middle):
    name = "orionstar"
    if name not in font.getGlyphOrder():
        font.setGlyphOrder(font.getGlyphOrder() + [name])
    if "glyf" in font:
        pen = TTGlyphPen(None)
        draw_star(pen, width, size, middle)
        glyph = pen.glyph()
        font["glyf"].glyphs[name] = glyph
        glyph.recalcBounds(font["glyf"])
        left = glyph.xMin
    else:
        top = font["CFF "].cff.topDictIndex[0]
        private = top.FDArray[0].Private if hasattr(top, "FDArray") else top.Private
        pen = T2CharStringPen(width - getattr(private, "nominalWidthX", 0), None)
        draw_star(pen, width, size, middle)
        glyph = pen.getCharString(private, top.GlobalSubrs)
        strings = top.CharStrings
        strings.charStringsIndex.append(glyph)
        strings.charStrings[name] = len(strings.charStringsIndex) - 1
        if name not in top.charset:
            top.charset.append(name)
        if hasattr(top, "FDSelect"):
            top.FDSelect.append(0)
        left = round(width / 2 - 126 * size / 252)
    font["hmtx"].metrics[name] = (width, left)
    for table in font["cmap"].tables:
        if table.isUnicode():
            table.cmap[0x2726] = name


def rename(font, family, style, basis):
    name = font["name"]
    copyright_line = name.getDebugName(0)
    classic = style in ("Regular", "Italic", "Bold")
    file_name = f"{family.replace(' ', '')}-{style}"
    words = {0: copyright_line, 1: family if classic else f"{family} {style}", 2: style if classic else "Regular",
             3: f"1.100;ORION;{file_name}", 4: family if style == "Regular" else f"{family} {style}", 5: "Version 1.100",
             6: file_name, 10: basis, 13: OFL, 14: "https://openfontlicense.org"}
    if not classic:
        words[16], words[17] = family, style
    name.names = []
    for number, text in words.items():
        name.setName(text, number, 3, 1, 0x409)
        name.setName(text.encode("mac_roman", "replace").decode("mac_roman"), number, 1, 0, 0)
    font["head"].fontRevision = 1.1
    os2 = font["OS/2"]
    os2.usWeightClass, os2.achVendID = WEIGHTS[style], "ORIO"
    bits = {"Italic": 1, "Bold": 0b100000}.get(style, 0b1000000)
    os2.fsSelection = (os2.fsSelection & ~0b1100001) | bits
    font["head"].macStyle = {"Italic": 2, "Bold": 1}.get(style, 0)
    if "CFF " in font:
        cff = font["CFF "].cff
        cff.fontNames = [file_name]
        top = cff.topDictIndex[0]
        top.FullName, top.FamilyName, top.Weight = words[4], family, style
    for gone in ("DSIG", "FFTM", "STAT", "meta"):
        if gone in font:
            del font[gone]
    return file_name


def lines(font, up, down):
    """Room above and below the baseline, in parts of the type size, for every system that asks in its own table."""
    em = font["head"].unitsPerEm
    up, down = round(up * em), round(down * em)
    font["hhea"].ascent, font["hhea"].descent, font["hhea"].lineGap = up, -down, 0
    os2 = font["OS/2"]
    os2.sTypoAscender, os2.sTypoDescender, os2.sTypoLineGap = up, -down, 0
    os2.usWinAscent, os2.usWinDescent = up, down


def main(sources, target):
    def make(source, family, style, basis, star, height=None):
        font = TTFont(os.path.join(sources, source))
        em = font["head"].unitsPerEm
        width = font["hmtx"].metrics["a"][0] if family == "Orion Mono" else round(em * star[0])
        add_star(font, width, round(em * star[1]), round(em * star[2]))
        if height:
            lines(font, *height)
        name = rename(font, family, style, basis)
        path = os.path.join(target, name + source[-4:])
        font.save(path)
        print(f"{os.path.basename(path):28s} {os.path.getsize(path) / 1024:6.0f} KB")

    for style in ("Regular", "Medium", "Italic"):
        make(f"playfair/PlayfairDisplay-{style}.ttf", "Orion Display", style,
             "Based on Playfair Display by Claus Eggers Sorensen; reduced to Latin, renamed, one symbol added.", (.72, .60, .34))
    for style in ("Regular", "Italic", "Medium", "SemiBold", "Bold"):
        make(f"inter/Inter-{style}.otf", "Orion Sans", style,
             "Based on Inter by The Inter Project Authors; renamed, taller lines, one symbol added.", (.86, .74, .364), (1.03, .355))
    for source, style in (("Regular", "Regular"), ("Medium", "Bold")):
        make(f"dmmono/DMMono-{source}.ttf", "Orion Mono", style,
             "Based on DM Mono by The DM Mono Project Authors; renamed, the medium weight serves as bold, one symbol added.", (0, .60, .34))


if __name__ == "__main__":
    main(*sys.argv[1:3])
