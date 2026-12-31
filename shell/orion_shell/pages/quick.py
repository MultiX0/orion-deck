"""The page Quick settings and keyboard. The choice for the on-screen keyboard is kept by bin/orion-osk, not in config.py."""
import os

from gi.repository import Gio, GLib

from .. import tokens as T, ui
from ..keyboard import OSK, Keyboard
from . import Page, dash, picks, sheet, small_dock, stamp, tile

TITLE = "Keyboard"
HEADING = "Quick settings and keyboard"
SIGN = "keyboard"
NAMES = ()
WORDS = {
    "On-screen keyboard": "squeekboard touch osk virtual pop up type off automatic button",
    "Quick settings": "wifi network bluetooth sound volume brightness battery card",
    "Keys": "shortcuts hotkeys super control alt lock launcher shut down",
}
MODES = {
    "off": ("Off", "It never comes by itself."),
    "tap": ("Automatic", "It comes with every text field you tap and goes when you are done."),
    "button": ("Only with the button", "It only comes when you press the keyboard button in the dock."),
}
SYSTEM = "/etc/xdg/autostart/squeekboard.desktop"
KEYS = (("Open the launcher", ("Super",)), ("Lock the screen", ("Ctrl", "Alt", "L")), ("Shut down, restart, sign out", ("Ctrl", "Alt", "Del")))


def mode():
    """off | tap | button, or "system": Orion has not been asked to look after the keyboard yet."""
    if not os.path.exists(Keyboard.ENTRY) and os.path.exists(SYSTEM):
        return "system"
    return Keyboard.mode(Keyboard)


def keyboard(cr, x, y, w, h):
    """The on-screen keyboard: four rows of keys on a dark ground."""
    cr.rectangle(x, y, w, h)
    cr.set_source_rgb(*T.rgb("#0c0c0f"))
    cr.fill()
    dash(cr, x, y, w, 1, .20)
    rows, pad, gap = (10, 9, 9, 5), 4, 2
    high = (h - 2 * pad - 3 * gap) / 4
    for row, count in enumerate(rows):
        wide = min((w - 2 * pad - 9 * gap) / 10, 16)
        widths = [wide] * count if row < 3 else [wide * 1.6, wide, wide * 4 + gap * 3, wide, wide * 1.6]
        at = x + (w - sum(widths) - gap * (len(widths) - 1)) / 2
        for each in widths:
            ui.rounded(cr, at, y + pad + row * (high + gap), each, high, 1.5)
            cr.set_source_rgba(1, 1, 1, .17)
            cr.fill()
            at += each + gap


def mode_picture(way):
    def paint(cr, w, h):
        stamp(cr, w, h)
        wide, x, y = round(w * .66), round(w * .17), 12
        sheet(cr, x, y, wide, h if way == "tap" else 46, 5, .98, .22, "#14161b")
        dash(cr, x + 10, y + 11, round(wide * .32), 2, .30)
        ui.rounded(cr, x + 9.5, y + 18.5, wide - 19, 14, 3.5)
        cr.set_source_rgb(*T.rgb(T.BG))
        cr.fill_preserve()
        cr.set_source_rgba(*((160 / 255, 210 / 255, 230 / 255, .75) if way == "tap" else (1, 1, 1, .22)))
        cr.set_line_width(1)
        cr.stroke()
        if way == "tap":
            dash(cr, x + 14, y + 22, 1, 8, .9)
            keyboard(cr, 0, h - 38, w, 38)
            return
        if way == "off":
            small_dock(cr, w, h, "floating", "bottom", 4)
            return
        left, top = round(w / 2) - 41, h - 22
        sheet(cr, left, top, 82, 17, 5)
        ui.star(cr, left + 8.5, top + 8.5, 9)
        for n in range(4):
            tile(cr, left + 15 + n * 10, top + 5, 7)
        dash(cr, left + 56, top + 4, 1, 9, .2)
        ui.rounded(cr, left + 60.5, top + 3.5, 17, 10, 3)
        cr.set_source_rgba(*T.rgba(T.ACCENT, .16))
        cr.fill_preserve()
        cr.set_source_rgba(160 / 255, 210 / 255, 230 / 255, .85)
        cr.set_line_width(1)
        cr.stroke()
        for n in range(4):
            dash(cr, left + 63 + n * 3, top + 6, 2, 1.5, .9)
        dash(cr, left + 65, top + 9.5, 8, 1.5, .9)
    return paint


def caps(keys):
    """Keys as they look on a keyboard."""
    line = ui.box(False, 5)
    for key in keys:
        line.pack_start(ui.label(key, "key", align=.5), False, False, 0)
    return line


def build(core):
    page = Page(core)
    there = os.path.exists("/usr/bin/squeekboard")
    words = ui.label("", "muted", wrap=True, width=80)

    def show(now=None, trouble=""):
        now, in_dock = now or mode(), core.config["dock.keyboard"]
        choice.show_value(now)
        words.set_text(trouble or ("This system has no on-screen keyboard that Orion can steer." if not there else
                                   "Raspberry Pi OS decides so far: with a touch screen it comes by itself." if now == "system" else
                                   MODES[now][1] + (" The keyboard button in the dock switches it on." if now == "off" and in_dock else "")))
        button.set_visible(there and now == "button" and not in_dock)

    def chosen(wanted):
        show(wanted)
        try:
            process = Gio.Subprocess.new([OSK, wanted], Gio.SubprocessFlags.STDOUT_SILENCE | Gio.SubprocessFlags.STDERR_PIPE)
        except GLib.Error:
            show(None, "The keyboard could not be reached.")
            return

        def ended(process, result):
            try:
                _, _, said = process.communicate_utf8_finish(result)
            except GLib.Error as problem:
                said = problem.message
            if not page.gone and not (process.get_if_exited() and process.get_exit_status() == 0):
                lines = [line.strip() for line in (said or "").splitlines() if line.strip()]
                show(None, lines[-1].removeprefix("orion-osk: ") if lines else "That did not work.")
        process.communicate_utf8_async(None, None, ended)

    choice = picks([(key, name, mode_picture(key)) for key, (name, _) in MODES.items()], None, chosen, 150, 84, 3)
    choice.set_sensitive(there)
    button = page.action("The keyboard button is not in the dock", "Show it", lambda: core.choose("dock.keyboard", True))
    button.set_no_show_all(True)
    button.foreach(lambda part: part.show_all())
    button.get_style_context().add_class("alone")
    page.section("On-screen keyboard", choice, words, button)

    entries = Gio.File.new_for_path(Keyboard.ENTRY).monitor_file(Gio.FileMonitorFlags.WATCH_MOVES, None)
    entries.connect("changed", lambda *_: show())
    page.connect("destroy", lambda *_: entries.cancel())
    page.follow(show)

    def ended(worked, _lines):
        if not page.gone:
            look.say("Network, sound, brightness and battery in one card. The signs at the end of the dock open it, too."
                     if worked else "The card belongs to the dock, and the dock is not running.")
    look = page.action("Open quick settings", "Open", lambda: core.orion("quick", done=ended) or ended(False, []))
    ended(True, [])
    page.section("Quick settings", ui.card(look))
    page.section("Keys", ui.card(*(page.row(title, caps(keys)) for title, keys in KEYS)))
    return page
