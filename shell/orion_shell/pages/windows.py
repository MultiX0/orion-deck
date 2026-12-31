"""The page Windows: the side of the buttons, the corners and the shadows of the window frames."""
import shutil

from .. import tokens as T, ui
from . import Page, big_window, dash, gate, stamp, words

TITLE = "Windows"
SIGN = "window-stack"
NAMES = ("windows.buttons", "windows.corners", "windows.shadows")
WORDS = {
    "Buttons": "close minimise maximise side left right title bar",
    "Corners": "round radius square edges",
    "Radius": "round corners pixels exact",
    "Shadows": "depth drop shadow flat",
}
CORNERS = ((0, "Square"), (6, "A little"), (10, "Orion"), (16, "Round"), (24, "Very round"))


def buttons_picture(page, side):
    """The upper edge of a window, large enough to see its three buttons."""
    def paint(cr, w, h):
        stamp(cr, w, h)
        big_window(cr, 22, 18, w - 44, h, "", True, page.value("windows.corners"), side, page.value("windows.shadows"))
    return paint


def corner_picture(radius):
    """One corner of a window, twice as large as it is."""
    def paint(cr, w, h):
        stamp(cr, w, h)
        gate(cr, 24.5, 14.5, w * 2, h * 2, radius * 1.5)
        cr.set_source_rgb(*T.rgb("#0c0c0f"))
        cr.fill_preserve()
        cr.set_source_rgba(1, 1, 1, .34)
        cr.set_line_width(1.5)
        cr.stroke()
    return paint


def build(core):
    page = Page(core)
    there = shutil.which("labwc") is not None

    def paint(cr, w, h):
        core.backdrop.paint(cr, w, h, "left", 1.0, .6 if there else .3)
        corners, side, shadows = page.value("windows.corners"), page.value("windows.buttons"), page.value("windows.shadows")
        if not there:
            words(cr, "The windows of this desktop belong to another program.", w / 2, h / 2, align=.5, colour=T.MUTED)
            return
        wide = round(min(360, w * .56))
        left = round((w - wide - 90) / 2)
        big_window(cr, left + 90, 18, wide, h - 48, "Pictures", False, corners, side, shadows)
        big_window(cr, left, 40, wide, h - 48 if h > 150 else h - 40, "Letters", True, corners, side, shadows)
        for n, part in enumerate((.46, .72, .64, .30)):
            if 92 + n * 14 < h - 14:
                dash(cr, left + 22, 90 + n * 14, round((wide - 44) * part), 3, .13)
    page.set_stage(paint)
    if not there:
        page.add(ui.label("Orion sets the frames of windows on Raspberry Pi OS, with the window manager labwc.", "muted", wrap=True, width=80))
    page.section("Buttons", page.picks("windows.buttons", (
        ("right", "At the right", buttons_picture(page, "right")), ("left", "At the left", buttons_picture(page, "left"))), 200, 64, 2))

    drawings = page.picks("windows.corners", [(radius, name, corner_picture(radius)) for radius, name in CORNERS])
    exact = page.slider("windows.corners", "Radius", lambda v: "%d px" % v)
    scale = page.controls["windows.corners"]

    class Both:
        """Two controls of one choice: the drawings, and the slider for everything between them."""
        @staticmethod
        def show_value(value):
            scale.show_value(value)
            drawings.show_value(value)
    page.bind("windows.corners", Both)
    page.section("Corners", drawings, ui.card(exact, page.switch("windows.shadows", "Shadows", "Parts a window from what lies behind it")))

    def fits():
        for part in page.get_children()[0 if there else 1:]:
            part.set_sensitive(there)
    page.follow(fits)
    return page
