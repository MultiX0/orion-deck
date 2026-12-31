"""The page Terminal: the greeting with the star, the size of the letters, and how much of the wallpaper shows through."""
import shutil

import cairo
from gi.repository import GLib

from .. import tokens as T, ui
from . import Page, big_window, dash, sheet, stamp
from .system import facts

TITLE = "Terminal"
SIGN = "terminal"
NAMES = ("terminal.greeting", "terminal.size", "terminal.opacity")
WORDS = {
    "Greeting": "fastfetch neofetch star welcome message start",
    "Letter size": "font larger smaller text",
    "Opacity": "transparent see through background",
    "Open a terminal": "console shell command line try",
}
TOP = 22
LETTERS, QUIET, FOLDER = "#e4e4e7", "#6e6e78", "#a8ccd8"
PROGRAMS = ("x-terminal-emulator", "lxterminal", "foot", "kitty", "alacritty", "gnome-terminal", "konsole", "xfce4-terminal", "xterm")


def text(page, cr, x, y, h):
    """What a new terminal shows, in its own letters and its own lines."""
    px = page.value("terminal.size") * 96 / 72
    wide, line = ui.layout("0" * 20, px, T.MONO).get_pixel_size()
    cell, row = wide / 20, 0

    def put(column, string, colour=LETTERS):
        ui.write(cr, string, x + column * cell, y + (row + .5) * line, px, T.MONO, colour)
    if page.value("terminal.greeting"):
        ui.star(cr, x + 13 * cell, y + 6 * line, 10 * line)
        name, host, row = GLib.get_user_name(), GLib.get_host_name(), 1
        for column, part, colour in ((28, name, T.TEXT), (28 + len(name), "@", QUIET), (29 + len(name), host, T.TEXT)):
            put(column, part, colour)
        row = 3
        for title, value in facts():
            if y + row * line > h:
                return
            put(28, title, QUIET)
            put(38, value)
            row += 1
        row = max(12, row + 1)
    if y + row * line < h:
        ui.star(cr, x + cell * .75, y + (row + .5) * line, cell * 1.45)
        put(2, "~", FOLDER)
        put(4, "›", QUIET)
        cr.rectangle(round(x + 6 * cell), round(y + row * line), round(cell), round(line))
        cr.set_source_rgb(*T.rgb(LETTERS))
        cr.fill()


def greeting_picture(on):
    def paint(cr, w, h):
        stamp(cr, w, h)
        x, y, wide = 26, 12, w - 52
        sheet(cr, x, y, wide, h, 5, 1, .24, T.BG)
        dash(cr, x + 1, y + 9, wide - 2, 1, .10)
        for n in range(3):
            dash(cr, x + wide - 9 - n * 6, y + 4, 2, 2, .55)
        row = y + 19
        if on:
            ui.star(cr, x + 30, y + 35, 40)
            dash(cr, x + 60, y + 18, 26, 2, .75)
            for n, part in enumerate((.42, .30, .50, .36)):
                dash(cr, x + 60, y + 27 + n * 7, 12, 2, .22)
                dash(cr, x + 77, y + 27 + n * 7, round((wide - 92) * part), 2, .55)
            row = y + 65
        ui.star(cr, x + 12, row, 7)
        cr.rectangle(x + 19, row - 1, 7, 2)
        cr.set_source_rgba(*T.rgba(T.ACCENT, .8))
        cr.fill()
        cr.rectangle(x + 30, row - 4, 4, 8)
        cr.set_source_rgb(*T.rgb(LETTERS))
        cr.fill()
    return paint


def build(core):
    page = Page(core)
    page.tall = True

    def paint(cr, w, h):
        """A new terminal, drawn as large as it is and then made smaller: with letters of the usual size all of it can be seen."""
        config, part, scale = core.config, h / (TOP + 330), page.stage.get_scale_factor()
        core.backdrop.paint(cr, w, h, "right", part, .7)
        full, high = round(w / part), TOP + 330
        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, full * scale, high * scale)
        surface.set_device_scale(scale, scale)
        large = cairo.Context(surface)
        wide = min(752, full - 48)
        left = (full - wide) // 2
        big_window(large, left, TOP, wide, 400, "~", True, config["windows.corners"], config["windows.buttons"], config["windows.shadows"],
                   page.value("terminal.opacity") / 100)
        large.rectangle(left + 1, TOP + 30, wide - 2, 400)
        large.clip()
        text(page, large, left + 10, TOP + 40, high)
        cr.scale(part, part)
        cr.set_source_surface(surface, 0, 0)
        cr.get_source().set_filter(cairo.FILTER_BEST)
        cr.paint()
    page.set_stage(paint)
    page.section("Greeting", page.picks("terminal.greeting", (
        (True, "The star and this machine", greeting_picture(True)), (False, "Empty", greeting_picture(False))), 200, 92, 2))

    def open_one():
        program = next(filter(shutil.which, PROGRAMS), None)
        if not program or not core.run(program):
            look.say("There is no terminal on this system.")
    look = page.action("Open a terminal", "Open", open_one)
    page.section("Letters and background", ui.card(
        page.slider("terminal.size", "Letter size", lambda v: "%d pt" % v),
        page.slider("terminal.opacity", "Opacity", lambda v: "%d %%" % v, "Less lets the wallpaper shine through"), look))
    return page
