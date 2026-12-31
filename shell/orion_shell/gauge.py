"""The battery at the end of the top bar, with the level beside it, and the small card that opens when it is pressed.

Raspberry Pi's bar takes no signs of others. It leaves room at its end, and a small window of our own lies there. How much room
that is, lib/modules/topbar.sh asks here:  python3 -m orion_shell.gauge room
"""
import os
import re
import sys

import cairo
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gio, Gtk  # noqa: E402

from . import gtk_cairo, layer, tokens as T, ui  # noqa: E402
from .popup import Popup  # noqa: E402
from .system import Timer, shared  # noqa: E402

BAR = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "wf-panel-pi", "wf-panel-pi.ini")
BARE = 6  # the room without a battery
END, GAP, NUMBER, AIR = 15, 6, 33, 8  # behind the battery, beside it, "100 %" in the letters of the clock, before it
LETTER, SPACE = 7.62, 2.5
LOW, EMPTY = 20, 10


# the picture

def size(tall):
    """How wide a battery of this height is, without and with its pole."""
    body = round(tall * 1.9)
    return body, body + round(tall / 4)


def battery(cr, x, y, tall, level, charging=False):
    """A battery with its upper left corner at x, y."""
    unit, line = tall / 12, max(1, round(tall / 12))
    body, _ = size(tall)
    cr.set_source_rgba(*T.rgba(T.TEXT, .55))
    ui.rounded(cr, x + line / 2, y + line / 2, body - line, tall - line, 3.4 * unit)
    cr.set_line_width(line)
    cr.stroke()
    pole = round(tall / 3 / 2) * 2
    ui.rounded(cr, x + body + line, y + (tall - pole) / 2, 2 * unit, pole, unit)
    cr.fill()
    inside, high = body - 4 * line, tall - 4 * line
    cr.save()
    ui.rounded(cr, x + 2 * line, y + 2 * line, inside, high, 1.7 * unit)
    cr.clip()
    cr.rectangle(x + 2 * line, y + 2 * line, max(2 * line, round(inside * level / 100)), high)
    cr.set_source_rgba(*T.rgba(T.GOOD if charging else T.TEXT if level > LOW else T.WARN if level > EMPTY else T.BAD))
    cr.fill()
    cr.restore()
    if charging:
        flash(cr, x + body / 2, y + tall / 2, tall * .5)


def flash(cr, x, y, half):
    points = ((.18, -1), (-.62, .18), (-.06, .18), (-.18, 1), (.62, -.18), (.06, -.18))
    for n, (across, down) in enumerate(points):
        (cr.line_to if n else cr.move_to)(x + across * half, y + down * half)
    cr.close_path()
    cr.set_source_rgba(*T.rgba(T.BG))
    cr.set_line_width(half * .5)
    cr.set_line_join(cairo.LINE_JOIN_ROUND)
    cr.stroke_preserve()
    cr.set_source_rgba(*T.rgba(T.TEXT))
    cr.fill()


def on_bar(cr, right, middle, high, state, percent):
    """The sign as it lies in a bar of this height, `right` is the end of the bar. Returns where it begins."""
    level, tall = state.get("level"), high_of(high)
    left = right - END - size(tall)[1]
    battery(cr, left, round(middle - tall / 2), tall, level, state.get("charging"))
    if percent:
        x = left - GAP
        ui.write(cr, "%", x, middle, 12.7, T.MONO, align=1)
        ui.write(cr, str(level), x - LETTER - SPACE, middle, 12.7, T.MONO, align=1)
        return x - (len(str(level)) + 1) * LETTER - SPACE
    return left


def high_of(bar):
    """The height of the battery in a bar, as that of its other signs."""
    return round((bar - 4) * .3) * 2


# the room in the bar

def wide(high, percent):
    return END + size(high_of(high))[1] + (GAP + NUMBER if percent else 0) + AIR


def room(config, there):
    """What the bar has to leave free behind its clock, which has some pixels of air itself."""
    if not (there and config["topbar.enabled"] and config["topbar.battery"]):
        return BARE
    return wide(config["topbar.height"] or 24, config["topbar.percent"]) - 3


def look_at_the_bar():
    """(the room it leaves, the name of its monitor). The room is None when somebody arranged the bar in another way."""
    try:
        with open(BAR, encoding="utf-8", errors="replace") as f:
            text = f.read()
    except OSError:
        return None, ""
    free = re.search(r"^widgets_right *=.*\bclock spacing(\d+) *$", text, re.M)
    monitor = re.search(r"^monitor *= *(\S+) *$", text, re.M)
    return int(free[1]) if free else None, monitor[1] if monitor else ""


def bar_runs():
    for number in filter(str.isdigit, os.listdir("/proc")):
        try:
            with open(f"/proc/{number}/comm", encoding="utf-8", errors="replace") as f:
                if f.read().strip() == "wf-panel-pi" and os.stat(f"/proc/{number}").st_uid == os.getuid():
                    return True
        except OSError:
            pass
    return False


class Gauge:
    """It follows the battery and the bar: the sign shows when there is room for it, and the bar is asked for room when not."""

    def __init__(self, shell):
        self.shell, self.window, self.layer, self.card = shell, None, None, None
        self.layers = layer.has_layers()
        self.free, self.plug, self.asked, self.percent, self.over, self.runs = None, "", None, False, False, False
        self.read_soon, self.ask_soon = Timer(self.read), Timer(self.ask)
        self.file = Gio.File.new_for_path(BAR).monitor_file(Gio.FileMonitorFlags.WATCH_MOVES, None)
        self.file.connect("changed", lambda *_: self.read_soon.set(.4))  # the bar needs a moment, too
        shared.battery.connect(self.update)
        self.read()

    def read(self):
        self.free, self.plug = look_at_the_bar()
        self.update()

    def changed(self, names):
        if any(name.startswith(("topbar.", "look.")) for name in names):
            if self.window:
                self.window.destroy()
                self.window = None
            if self.card and any(name.startswith("look.") for name in names):
                self.card.close()
                self.card = None
            self.update()

    def update(self):
        config, high, there = self.shell.config, self.shell.bar_height(), shared.battery.available
        wanted, free = room(config, there), self.free
        possible = free is not None and self.layers
        if possible and there and not self.runs:
            self.runs = bar_runs()
            if not self.runs:
                self.read_soon.set(3)
        self.percent = config["topbar.percent"] and possible and free >= wide(high, True) - 3
        shows = possible and self.runs and wanted != BARE and free >= wide(high, False) - 3
        if shows:
            self.show(high)
        elif self.window:
            self.window.hide()
        if possible and self.runs and config["topbar.enabled"] and free != wanted:
            self.ask_soon.set(4)  # somebody else may be at it
        else:
            self.ask_soon.stop()
        if self.is_open:
            self.card.show_state()

    def ask(self):
        """The installer writes the file of the bar. When that does not help, once is enough."""
        now = self.free, room(self.shell.config, shared.battery.available)
        if now != self.asked:
            self.asked = now
            self.shell.orion("apply", "topbar")

    # the sign

    def show(self, high):
        if not self.window:
            self.window = Gtk.Window(title="Orion")
            for name in ("orion", "clear"):
                self.window.get_style_context().add_class(name)
            layer.transparent(self.window)
            edges = self.shell.config["topbar.position"], "right"
            self.layer = layer.attach(self.window, "orion-battery", edges=edges, reserve=-1, monitor=self.plug)
            events = Gdk.EventMask
            self.window.add_events(events.BUTTON_PRESS_MASK | events.ENTER_NOTIFY_MASK | events.LEAVE_NOTIFY_MASK)
            self.window.connect("button-press-event", self.press)
            self.window.connect("enter-notify-event", lambda *_: self.hover(True))
            self.window.connect("leave-notify-event", lambda *_: self.hover(False))
            gtk_cairo.connect_draw(self.window, self.paint)
        self.window.set_size_request(wide(high, self.percent), high)
        self.window.set_tooltip_text(", ".join(filter(None, (shared.battery.words, shared.battery.time_left))))
        self.window.get_accessible().set_name("Battery, " + shared.battery.words)
        self.window.show()
        self.window.queue_draw()

    def press(self, _window, event):
        if event.type == Gdk.EventType.BUTTON_PRESS:
            self.toggle()
        return True

    def hover(self, over):
        self.over = over
        self.window.queue_draw()

    def paint(self, cr):
        w, h = self.window.get_allocated_width(), self.window.get_allocated_height()
        cr.set_operator(cairo.OPERATOR_CLEAR)
        cr.paint()
        cr.set_operator(cairo.OPERATOR_OVER)
        if self.over or self.is_open:
            cr.set_source_rgba(1, 1, 1, .07)
            ui.rounded(cr, 0, 2, w - END + 7, h - 4, 6)
            cr.fill()
        on_bar(cr, w, h / 2, h, shared.battery.state, self.percent)
        return True

    # the card

    @property
    def is_open(self):
        return bool(self.card and self.card.is_open)

    def open(self):
        if not shared.battery.available:
            return
        shell = self.shell
        if not self.card:
            self.card = Card(shell, self.closed)
        self.card.show_state(anew=True)
        if self.window and self.window.get_visible():
            monitor = layer.monitor_named(self.plug) or shell.monitor()
            along = monitor.get_geometry().width
            self.card.open(shell.config["topbar.position"], along, shell.bar_height() + 8, monitor)
        else:
            self.card.open(**shell.anchor("quick"))
        if self.window:
            self.window.queue_draw()

    def close(self):
        if self.card:
            self.card.close()

    def closed(self):
        if self.window:
            self.window.queue_draw()

    def toggle(self):
        self.close() if self.is_open else self.open()


class Card(Popup):
    """How much is left and for how long. For a power bank also the place to set the number on its display."""

    def __init__(self, shell, closed):
        self.shell, self.scale_of = shell, shell.config["look.size"] / 100
        super().__init__("orion-battery-card", self.px(308), padding=self.px(16), on_close=closed)
        self.typed = ""
        self.sign = ui.picture(self.draw, *self.sign_size())
        self.sign.set_valign(Gtk.Align.CENTER)
        self.level, self.time = ui.label("", "title"), ui.label("", "muted")
        words = ui.box(True, 0, self.level, self.time)
        words.set_valign(Gtk.Align.CENTER)
        gear = ui.button(icon=ui.Sign("gear", self.px(16), T.MUTED), cls="flat round", on_click=self.settings, tip="Settings")
        gear.set_valign(Gtk.Align.START)
        head = ui.box(False, self.px(14), self.sign, words)
        head.pack_end(gear, False, False, 0)
        self.question = ui.label("", "muted", wrap=True, width=40)
        self.scale = ui.slider(100, 0, 100, self.turned, 1, self.px(170))
        less, more = (ui.button(icon=ui.Sign(sign, self.px(14)), cls="round", on_click=lambda by=by: self.step(by), tip=tip)
                      for sign, by, tip in (("dash-lg", -1, "Less"), ("plus-lg", 1, "More")))
        line = ui.box(False, self.px(8), less)
        line.pack_start(self.scale, True, True, 0)
        line.pack_end(more, False, False, 0)
        self.words = ui.label("", align=.5)
        self.use = ui.button(icon=self.words, cls="primary", on_click=self.set)
        self.bank = ui.box(True, self.px(12), Gtk.Separator(), self.question, line, self.use)
        self.content.set_spacing(self.px(14))
        for part in (head, self.bank):
            self.content.pack_start(part, False, False, 0)
            part.show_all()
        self.window.connect("key-press-event", self.pressed)

    def px(self, pixels):
        return round(pixels * self.scale_of)

    def sign_size(self):
        tall = self.px(13) * 2
        return size(tall)[1], tall

    def draw(self, cr, _w, h):
        state, tall = shared.battery.state, self.sign_size()[1]
        battery(cr, 0, (h - tall) // 2, tall, state.get("level"), state.get("charging"))

    def show_state(self, anew=False):
        """anew: the card is about to open, so the slider starts from what is known."""
        part = shared.battery
        state = part.state
        level, word = state.get("level"), state.get("word", "")
        self.level.set_text((word[:1].upper() + word[1:] + f" {level} %").strip())
        time = part.time_left
        self.time.set_text("Charging" if state.get("charging") else time[:1].upper() + time[1:] + " left" if time else "")
        self.time.set_visible(bool(self.time.get_text()))
        self.bank.set_visible(bool(state.get("bank")))
        self.question.set_text("Orion counts this by itself. If the display of the power bank shows another number, set it here.")
        if anew:
            self.typed = ""
            self.scale.show_value(level)
            self.turned(int(self.scale.get_value()))
        self.sign.queue_draw()
        self.refit()

    def turned(self, percent):
        self.words.set_text(f"Set {percent} %")

    def step(self, by):
        self.typed = ""
        self.scale.set_value(self.scale.get_value() + by)

    def pressed(self, _window, event):
        """The number can be typed as well."""
        key = Gdk.keyval_name(event.keyval) or ""
        digit = key.removeprefix("KP_")
        if not self.bank.get_visible():
            return False
        if len(digit) == 1 and digit in "0123456789":
            self.typed = self.typed + digit if int(self.typed + digit) <= 100 else digit
            self.scale.set_value(int(self.typed))
        elif key in ("Up", "Right", "Down", "Left"):
            self.step(1 if key in ("Up", "Right") else -1)
        elif key in ("Return", "KP_Enter") and not isinstance(self.window.get_focus(), Gtk.Button):
            self.set()
        else:
            return False
        return True

    def set(self):
        if shared.battery.set_level(int(self.scale.get_value())):
            self.close()
        else:
            self.question.set_text("That did not work. Is the power bank still switched on in the settings, on the page Power?")

    def settings(self):
        self.close()
        self.shell.orion("settings", "topbar")


def main(words):
    if words != ["room"]:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    from .config import Config
    print(room(Config(), shared.battery.available))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
