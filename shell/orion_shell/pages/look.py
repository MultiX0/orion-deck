"""The page Look: Orion or the look from before, the size of everything, movement, and how the time reads."""
import time

from .. import tokens as T, ui
from . import Page, dash, gate, small_bar, small_dock, small_window

TITLE = "Look"
SIGN = "palette-fill"
NAMES = ("look.theme", "look.size", "look.motion", "clock.hours", "clock.date")
WORDS = {
    "Theme": "look dark light before old style colours icons",
    "Size": "larger smaller letters text scale zoom small big",
    "Movement": "motion animation reduced effects",
    "Time": "clock hour 12 24 am pm",
    "Date": "clock day weekday month",
}


def orion_picture(page):
    """The whole screen in small, with the wallpaper, the bar and the dock as they are chosen."""
    def paint(cr, w, h):
        gate(cr, 0, 0, w, h, 11)
        cr.clip()
        page.core.backdrop.paint(cr, w, h, "center", 0, 1.0)
        value = page.core.config
        low = h - (34 if value["dock.enabled"] and value["dock.position"] == "bottom" else 14)
        small_window(cr, round(w * .09), 24, round(w * .38), low - 24, 5, 4)
        if value["topbar.enabled"]:
            small_bar(cr, w, h, value["topbar.position"], 9)
        if value["dock.enabled"]:
            small_dock(cr, w, h, value["dock.style"], value["dock.position"], 5 if value["dock.position"] in ("top", "bottom") else 4)
    return paint


def before(cr, w, h):
    """A light desktop with a light bar. It is dimmed, because a white picture would glare in this window."""
    gate(cr, 0, 0, w, h, 11)
    cr.clip()
    for x, y, wide, high, colour in ((0, 0, w, h, "#818a94"), (0, h * .62, w, h, "#707982")):
        cr.rectangle(x, y, wide, high)
        cr.set_source_rgb(*T.rgb(colour))
        cr.fill()
    cr.rectangle(0, 0, w, 11)
    cr.set_source_rgb(*T.rgb("#c3c7cc"))
    cr.fill()

    def mark(x, y, wide, high, alpha=.55, r=1):
        ui.rounded(cr, x, y, wide, high, r)
        cr.set_source_rgba(*T.rgba("#2b3036", alpha))
        cr.fill()
    for n in range(4):
        mark(7 + n * 11, 3, 6, 5, .60 if n == 0 else .42)
    for x, wide in ((w - 24, 17), (w - 34, 5), (w - 43, 5)):
        mark(x, 4, wide, 3)
    x, y, wide, high = round(w * .09), 28, round(w * .52), h - 46
    for n in range(5):
        ui.rounded(cr, x - n, y - n + 2, wide + 2 * n, high + 2 * n, 4 + n)
        cr.set_source_rgba(0, 0, 0, .05)
        cr.fill()
    ui.rounded(cr, x, y, wide, high, 4)
    cr.set_source_rgb(*T.rgb("#cfd2d6"))
    cr.fill()
    cr.rectangle(x + 1, y + 11, wide - 2, high - 12)
    cr.set_source_rgb(*T.rgb("#b9bdc3"))
    cr.fill()
    for n in range(3):
        mark(x + wide - 10 - n * 8, y + 4, 4, 4)
    for n, part in enumerate((.52, .68, .38, .60, .47)):
        if y + 21 + n * 9 < y + high - 6:
            mark(x + 10, y + 19 + n * 9, round((wide - 20) * part), 2, .32)


def build(core):
    page = Page(core)
    page.section("Theme", page.picks("look.theme", (
        ("orion", "Orion", orion_picture(page)), ("system", "The look from before", before)), 220, 140, 2, {
            "orion": "Programs, menus, icons and the frames of windows wear the dark look of Orion.",
            "system": "Programs, menus and icons look as they did before Orion. The dock and what opens from it stay."}))
    page.section("Size and movement", ui.card(
        page.slider("look.size", "Size", lambda v: "%d %%" % v, "Letters and controls, everywhere", step=5, patient=True),
        page.segments("look.motion", "Movement", (("full", "Full"), ("reduced", "Reduced")), "Reduced: nothing slides or grows")))
    day = time.strftime("%a %-d %b")
    page.section("Clock", ui.card(
        page.segments("clock.hours", "Time", (("24", "14:30"), ("12", "2:30 PM"))),
        page.switch("clock.date", "Date", "%s beside the time" % day)))
    return page
