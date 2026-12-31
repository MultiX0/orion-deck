"""The page Top bar: on or off, its place, its height, and the battery at its end."""
import shutil
import time

from .. import gauge, tokens as T, ui
from ..system import shared
from . import Page, small_bar, stamp, words

TITLE = "Top bar"
SIGN = "window"
NAMES = ("topbar.enabled", "topbar.position", "topbar.height", "topbar.battery", "topbar.percent")
WORDS = {
    "Show the top bar": "panel taskbar menu bar thin on off",
    "Place": "position top bottom edge",
    "Battery": "power bank charge level sign icon",
    "Percentage": "percent number battery left",
    "Height": "size thickness larger smaller",
    "Clock": "time date hour",
}


def time_text(value):
    """The time as the bar writes it."""
    clock = "%H:%M" if value("clock.hours") == "24" else "%-I:%M %p"
    return time.strftime("%a %-d %b  " + clock if value("clock.date") else clock)


def bar(page, cr, w, h):
    """The bar as large as it is on the screen."""
    value, scale = page.value, page.stage.get_scale_factor()
    high, top = value("topbar.height") or 24, value("topbar.position") == "top"
    y = 0 if top else h - high
    cr.rectangle(0, y, w, high)
    cr.set_source_rgba(*T.rgba(T.BG, .84))
    cr.fill()
    cr.rectangle(0, y + high - 1 if top else y, w, 1)
    cr.set_source_rgba(1, 1, 1, .08)
    cr.fill()
    icon, middle = high - 4, y + high // 2
    ui.star(cr, 25, middle, icon * .9)
    if not value("dock.enabled"):
        apps = [app for app in map(page.core.apps.by_id, page.core.apps.pinned(page.core.config)) if app]
        for n, app in enumerate(apps[:5]):
            cr.set_source_surface(page.core.icons.app(app, icon, scale), 48 + n * (icon + 8), y + 2)
            cr.paint()
    end = w - 15
    if shared.battery.available and value("topbar.battery"):
        gauge.on_bar(cr, w, middle, high, shared.battery.state, value("topbar.percent"))
        end = w - gauge.wide(high, value("topbar.percent")) - 6
    x = end - words(cr, time_text(value), end, middle, 12.7, 1, T.MONO)
    for sign in ("volume-up", "wifi"):
        x -= icon + (18 if sign == "volume-up" else 10)
        size = round(icon * .8)
        cr.set_source_surface(ui.sign_surface(sign, size, scale, T.TEXT), x + (icon - size) // 2, middle - size // 2)
        cr.paint_with_alpha(.9)


def place_picture(place):
    def paint(cr, w, h):
        stamp(cr, w, h)
        small_bar(cr, w, h, place, 9)
    return paint


def build(core):
    page = Page(core)
    there = shutil.which("wf-panel-pi") is not None

    def paint(cr, w, h):
        on = there and page.value("topbar.enabled")
        core.backdrop.paint(cr, w, h, page.value("topbar.position"), 1.0, .6 if on else .3)
        if on:
            bar(page, cr, w, h)
        else:
            words(cr, "The top bar is switched off." if there else "There is no such bar on this system.", w / 2, h / 2, align=.5, colour=T.MUTED)
    page.set_stage(paint)

    show = page.switch("topbar.enabled", "Show the top bar", "The star, network, sound and time in a thin line"
                       if there else "It is a part of Raspberry Pi OS, and this is another system.")
    page.add(ui.card(show))
    page.section("Place", page.picks("topbar.position", (
        ("top", "Top", place_picture("top")), ("bottom", "Bottom", place_picture("bottom"))), 200, 64, 2))
    sign = page.switch("topbar.battery", "Battery", " ")
    number = page.switch("topbar.percent", "Percentage", "What is left as a number, beside the sign")
    page.section("Battery", ui.card(sign, number))
    clock = page.action("Clock", "Change", lambda: core.open("look", "Time"))
    page.section("Size and clock", ui.card(
        page.slider("topbar.height", "Height", lambda v: "%d px" % v, automatic=lambda: 24), clock))
    page.follow(lambda: clock.say(time_text(page.value)))

    def fits():
        show.set_sensitive(there)
        for part in page.get_children()[1:]:
            part.set_sensitive(there and page.value("topbar.enabled"))
        number.set_sensitive(page.value("topbar.battery"))
    page.follow(fits)

    def battery():
        """A power bank can be known only some seconds after the start."""
        line = sign.get_child().get_children()[0].get_children()[1]
        line.set_text("The sign at the end of the bar. Press it there for more." if shared.battery.available else
                      "There is none here. An Anker 533 shows up when it is switched on, on the page Power.")
        page.stage.queue_draw()
    shared.battery.connect(battery)
    page.connect("destroy", lambda *_: shared.battery.disconnect(battery))
    battery()
    return page
