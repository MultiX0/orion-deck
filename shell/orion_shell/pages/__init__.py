"""The pages of the settings window, and what they are made of.

A page is a module in this folder:

    TITLE    the word in the side list
    SIGN     its sign, a name in assets/signs
    NAMES    the choices of config.py it holds; every choice has its control on exactly one page
    WORDS    for the search: {"title of a row": "more words that should find it", ...}, or only a text with words
    build(core) -> Gtk.Widget       the content, without title, margins and scrollbar

and, if it needs them:

    HEADING  the title above the page, when it is longer than the word in the list
    ABOUT    one line below the title
    FILLS    True: the content is as high as the window and scrolls by itself
    FOOT     False: the page has its own way back to the defaults

The window puts the title above the content and "Back to default" below it. When choices change, no matter who changed
them, it calls changed(names) of the widget, if there is one. A page is built when it is opened for the first time.
"""
import importlib
import math
import os
import threading
import traceback

import cairo
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk

from .. import gtk_cairo, tokens as T, ui
from ..config import SCHEMA
from ..core import HOME, say

ORDER = ("look", "wallpaper", "dock", "topbar", "launcher", "quick", "windows", "terminal", "services", "energy", "start", "system")
REST = 140


def load():
    """{name: module} of the pages that are there, in order. A page that is broken is left out, the others still work."""
    found = {}
    for name in ORDER:
        try:
            found[name] = importlib.import_module("." + name, __name__)
        except Exception as problem:
            if getattr(problem, "name", "") != __name__ + "." + name:
                say("settings page %s: %r" % (name, problem))
    return found


def limits(name):
    """(lowest, highest) of a number in config.py."""
    return SCHEMA[name].check(-10 ** 6), SCHEMA[name].check(10 ** 6)


ERRANDS = {}


def beside(work, done):
    """work() in a thread of its own, then done(result) in the window; None: it stumbled. The thread is not told about `done`,
    and `work` must not know a widget: GTK crashes when the last hold on one is let go outside the main thread."""
    def run():
        result = None
        try:
            result = work()
        except Exception:
            traceback.print_exc()
        GLib.idle_add(_back, thread, result)
    thread = threading.Thread(target=run, daemon=True)
    ERRANDS[thread] = done
    thread.start()


def _back(thread, result):
    ERRANDS.pop(thread)(result)
    return False


def inside(widget, kind):
    """Every widget of this kind in and below a widget."""
    found = [widget] if isinstance(widget, kind) else []
    if isinstance(widget, Gtk.Container):
        for child in widget.get_children():
            found += inside(child, kind)
    return found


def depth(part, scroller):
    """How far below the upper end of what scrolls a part of it begins."""
    content = scroller.get_child().get_child()
    return part.translate_coordinates(content, 0, 0)[1] + content.get_allocation().y


class Page(Gtk.Box):
    """A column of sections. Its controls belong to choices: what a person sets applies at once, and what is changed
    elsewhere, by the command or in the menu of the dock, shows here at once."""

    def __init__(self, core):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.core, self.stage = core, None
        self.controls, self.rows, self.followers = {}, {}, []
        self.held, self.timer, self.hand = {}, 0, None
        self.gone = False
        self.connect("destroy", lambda *_: setattr(self, "gone", True))

    def beside(self, work, done):
        """The same as beside(), for a page: what comes back after its end is dropped."""
        beside(work, lambda result: self.gone or done(result))

    # choices

    def value(self, name):
        return self.held[name] if name in self.held else self.core.config[name]

    def choose(self, name, value):
        if self.stage:
            self.stage.fade()
        self.held.pop(name, None)
        self.core.choose(name, value)
        self.changed({name})

    def drag(self, name, value):
        """A slider sends many values: the pictures follow each of them, the last one is stored when the hand rests."""
        self.held[name] = value
        self.follow()
        if self.timer:
            GLib.source_remove(self.timer)
        self.timer = GLib.timeout_add(REST, self._rested)

    def _rested(self):
        if self.hand:
            return True
        self.timer = 0
        self.let_go()
        return False

    def hold(self, name):
        self.hand = name

    def let_go(self):
        """Store at once what is still held. The window calls it before it closes."""
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0
        held, self.held = self.held, {}
        for name, value in held.items():
            self.core.choose(name, value)

    def changed(self, names):
        for name in names:
            if name in self.controls and name not in self.held:
                self.controls[name].show_value(self.value(name))
        self.follow()

    def follow(self, call=None):
        """follow(call): call() now and after every change. follow(): something changed."""
        if call:
            self.followers.append(call)
        for each in [call] if call else self.followers:
            each()

    # building

    def add(self, *widgets):
        for widget in widgets:
            self.pack_start(widget, False, False, 0)

    def section(self, title, *widgets):
        """A mono line with what belongs to it. The search finds it by this title, too."""
        part = ui.box(True, 10, ui.section(title), *widgets, cls="part")
        part.set_margin_top(26 if self.get_children() else 10 if self.stage else 0)
        self.rows.setdefault(title, part)
        self.add(part)
        return part

    def row(self, title, control=None, note=None):
        """A line of a card. A switch can be turned by pressing anywhere on its line."""
        line = ui.row(title, control, note)
        words = line.get_children()[0].get_children()[0]
        words.set_line_wrap(True)
        words.set_ellipsize(0)
        for part in inside(control, (Gtk.Switch, Gtk.Scale, Gtk.Entry)):
            part.get_accessible().set_name(title)
        self.rows[title] = Tap(line, control) if isinstance(control, Gtk.Switch) else line
        return self.rows[title]

    def action(self, title, words, call, note=""):
        """A line with a button. line.button is the button, line.say(text) changes the words below the title."""
        button = ui.button(words, on_click=call)
        line = self.row(title, button, note or " ")
        below = line.get_children()[0].get_children()[1]

        def tell(text):
            below.set_text(text)
            below.set_no_show_all(not text)
            below.set_visible(bool(text))
        tell(note)
        line.button, line.say = button, tell
        return line

    def bind(self, name, control):
        self.controls[name] = control
        return control

    def switch(self, name, title, note=None):
        return self.row(title, self.bind(name, ui.switch(self.value(name), lambda on: self.choose(name, on))), note)

    def segments(self, name, title, options, note=None):
        return self.row(title, self.bind(name, segments(options, self.value(name), lambda value: self.choose(name, value))), note)

    def slider(self, name, title, words, note=None, automatic=None, step=1, patient=False):
        """words(value) is the text beside the slider. automatic() gives the size that is used while the choice is 0.
        patient: the value is not stored before the slider is let go."""
        low, high = limits(name)
        scale = ui.slider(self.value(name) or automatic(), low, high, lambda value: self.drag(name, value), step, 176, words)
        scale.connect("scroll-event", lambda *_: scale.stop_emission_by_name("scroll-event"))
        if step > 1:
            scale.connect("change-value", lambda _s, _how, to: scale.set_value(max(low, min(high, round(to / step) * step))) or True)
        if patient:
            scale.connect("button-press-event", lambda *_: self.hold(name))
            scale.connect("button-release-event", lambda *_: self.hold(None))
        if not automatic:
            return self.row(title, self.bind(name, scale), note)
        chip = Gtk.ToggleButton(label="Automatic", valign=Gtk.Align.CENTER)
        chip.get_style_context().add_class("chip")
        both = ui.box(False, 10, chip, scale)

        def show(value):
            both.quiet = True
            chip.set_active(not value)
            scale.show_value(value or automatic())
            scale.set_opacity(1 if value else .5)
            both.quiet = False

        def pressed(_chip):
            if not both.quiet:
                self.choose(name, 0 if chip.get_active() else int(scale.get_value()))
        chip.connect("toggled", pressed)
        both.show_value = show
        self.follow(lambda: show(self.value(name)))
        return self.row(title, self.bind(name, both), note)

    def picks(self, name, options, width=92, height=60, columns=5, notes=None):
        """Small drawings to choose from: options = [(value, words, paint)]. notes = {value: line below while it is chosen, or
        a function that gives it}."""
        flow = picks(options, self.value(name), lambda value: self.choose(name, value), width, height, columns)
        for area in inside(flow, Gtk.DrawingArea):
            self.watch(area)
        self.bind(name, flow)
        if not notes:
            return flow
        words = ui.label("", "muted", wrap=True, width=80)

        def tell():
            note = notes[self.value(name)]
            words.set_text(note() if callable(note) else note)
        self.follow(tell)
        return ui.box(True, 10, flow, words)

    def watch(self, area):
        """Paint this picture again when a choice changes, or the picture on the desktop."""
        self.follow(area.queue_draw)
        self.core.backdrop.areas.append(area)
        area.connect("destroy", self.core.backdrop.areas.remove)

    def set_stage(self, paint):
        """The large picture at the top, which stays in sight while the page scrolls: paint(cr, w, h)."""
        self.stage = Stage(paint)
        self.watch(self.stage)
        return self.stage


def segments(options, value, on_change):
    control = ui.segments(options, value, on_change)
    for words in inside(control, Gtk.Label):
        words.set_ellipsize(0)
    return control


def picks(options, value, on_change, width=92, height=60, columns=5):
    flow = ui.picks(options, value, on_change, width, height, columns)
    for child in flow.get_children():
        child.set_can_focus(False)
    for words in inside(flow, Gtk.Label):
        words.set_ellipsize(0)
    none = flow.none = Gtk.RadioButton.new_from_widget(inside(flow, Gtk.RadioButton)[0])
    show_one, known = flow.show_value, {option[0] for option in options}

    def show(value):
        if value in known:
            show_one(value)
        else:
            none.set_active(True)
    flow.show_value = show
    show(value)
    return flow


class Tap(Gtk.EventBox):
    """A line that turns its switch when it is pressed anywhere: a finger needs more than the switch itself."""

    def __init__(self, line, switch):
        super().__init__(visible_window=False)
        self.get_style_context().add_class("tap")
        self.add(line)
        self.add_events(Gdk.EventMask.ENTER_NOTIFY_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK)
        self.connect("enter-notify-event", lambda *_: self.set_state_flags(Gtk.StateFlags.PRELIGHT, False))
        self.connect("leave-notify-event", self._left)
        self.connect("button-release-event", self._released, switch)

    def _left(self, _widget, event):
        if event.detail != Gdk.NotifyType.INFERIOR:
            self.unset_state_flags(Gtk.StateFlags.PRELIGHT)

    def _released(self, _widget, event, switch):
        area = self.get_allocation()
        if event.button == 1 and 0 <= event.x < area.width and 0 <= event.y < area.height and switch.is_sensitive():
            switch.set_active(not switch.get_active())


# the large picture

class Backdrop:
    """The picture on the desktop, for the large previews. It is read in the background and kept for all pages."""

    def __init__(self, core):
        self.core, self.path, self.surface, self.areas, self.cuts = core, None, None, [], {}
        self.load()

    def _file(self):
        """Orion's pictures lie here in a small size; any other one is read from where it is."""
        chosen, deck = self.core.config["wallpaper.file"], os.path.join(HOME, "wallpapers", "deck")
        for path in (os.path.join(deck, os.path.basename(chosen) or "-"), chosen, os.path.join(deck, "01 Bow.png")):
            if os.path.isfile(path):
                return path
        return None

    def load(self):
        path = self._file()
        if path and path != self.path:
            self.path = path
            beside(lambda: self._read(path), lambda surface: self._arrived(path, surface))

    @staticmethod
    def _read(path):
        try:
            return gtk_cairo.pixbuf_surface(GdkPixbuf.Pixbuf.new_from_file_at_scale(path, 1280, -1, True))
        except GLib.Error:
            return None

    def _arrived(self, path, surface):
        if surface and path == self.path:
            self.surface, self.cuts = surface, {}
            for area in self.areas:
                area.queue_draw()

    def paint(self, cr, w, h, place="center", part=1.0, light=.6):
        """The piece of the screen at one of its edges ("bottom", "left", ...), as large as it is there, or smaller."""
        scale = max(1, round(cr.get_target().get_device_scale()[0]))
        key = w, h, place, round(part, 2), light, scale
        if key not in self.cuts:
            if len(self.cuts) > 7:
                self.cuts.clear()
            self.cuts[key] = self._cut(*key)
        cr.set_source_surface(self.cuts[key], 0, 0)
        cr.paint()

    def _cut(self, w, h, place, part, light, scale):
        cut = cairo.ImageSurface(cairo.FORMAT_RGB24, w * scale, h * scale)
        cut.set_device_scale(scale, scale)
        cr = cairo.Context(cut)
        cr.set_source_rgb(*T.rgb("#0c1016"))
        cr.paint()
        if self.surface:
            screen = self.core.monitor().get_geometry()
            part = max(part, w / screen.width, h / screen.height)
            wide, high = screen.width * part, screen.height * part
            x = {"left": 0, "right": w - wide}.get(place, (w - wide) / 2)
            y = {"top": 0, "bottom": h - high}.get(place, (h - high) / 2)
            own = self.surface.get_width(), self.surface.get_height()
            size = max(wide / own[0], high / own[1])
            cr.translate(x + (wide - own[0] * size) / 2, y + (high - own[1] * size) / 2)
            cr.scale(size, size)
            cr.set_source_surface(self.surface, 0, 0)
            cr.paint_with_alpha(light)
        return cut


class Stage(Gtk.DrawingArea):
    """Shows what the choices of a page look like. A new choice comes as a soft change from one picture to the next."""

    def __init__(self, paint):
        super().__init__()
        self.content, self.before = paint, None
        self.motion = ui.Motion(self, lambda _value: self.queue_draw(), 1.0)
        gtk_cairo.connect_draw(self, self._paint)

    def picture(self):
        """The whole picture as a surface in the pixels of the screen."""
        w, h, scale = self.get_allocated_width(), self.get_allocated_height(), self.get_scale_factor()
        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, w * scale, h * scale)
        surface.set_device_scale(scale, scale)
        cr = cairo.Context(surface)
        cr.set_source_rgb(*T.rgb(T.BG))
        cr.paint()
        ui.rounded(cr, 0, 0, w, h, T.R_CARD)
        cr.clip()
        cr.save()
        self.content(cr, w, h)
        cr.restore()
        ui.rounded(cr, .5, .5, w - 1, h - 1, T.R_CARD - .5)
        cr.set_source_rgba(1, 1, 1, .10)
        cr.set_line_width(1)
        cr.stroke()
        return surface

    def fade(self):
        """Call this before a change: the picture of now goes while the new one comes."""
        if self.get_mapped() and not ui.Motion.reduced:
            self.before = self.picture()
            self.motion.value = 0.0
            self.motion.to(1.0, T.MEDIUM, self._faded)

    def _faded(self):
        self.before = None

    def _paint(self, cr):
        cr.set_source_surface(self.picture(), 0, 0)
        cr.paint()
        if self.before and self.motion.value < 1:
            cr.set_source_surface(self.before, 0, 0)
            cr.paint_with_alpha(1 - self.motion.value)
        return True


# small drawings: a desktop the size of a stamp, and what can stand on it

TILE = (.80, .86, .90, .62)


def _wave(cr, w, h, edge):
    cr.move_to(w * edge, -1)
    cr.curve_to(w * (edge + .17), h * .32, w * (edge - .10), h * .58, w * (edge + .05), h + 1)


def gate(cr, x, y, w, h, r):
    """A path that is round at the top only: the pictures on the cards, and the windows of labwc."""
    r = min(r, w / 2, h)
    cr.new_sub_path()
    cr.move_to(x, y + h)
    if r > 0:
        cr.arc(x + r, y + r, r, math.pi, 1.5 * math.pi)
        cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    else:
        cr.line_to(x, y)
        cr.line_to(x + w, y)
    cr.line_to(x + w, y + h)
    cr.close_path()


def stamp(cr, w, h, radius=11):
    """The ground: dark slate with two sheets and their lit edges, like the wallpaper Bow."""
    gate(cr, 0, 0, w, h, radius)
    cr.clip()
    ground = cairo.LinearGradient(0, 0, w, h)
    ground.add_color_stop_rgb(0, *T.rgb("#17202b"))
    ground.add_color_stop_rgb(1, *T.rgb("#0c0f14"))
    cr.set_source(ground)
    cr.paint()
    cr.set_line_width(1)
    for edge, colour in ((.60, "#1c2937"), (.33, "#243447")):
        _wave(cr, w, h, edge)
        cr.line_to(-1, h + 1)
        cr.line_to(-1, -1)
        cr.close_path()
        cr.set_source_rgb(*T.rgb(colour))
        cr.fill()
        _wave(cr, w, h, edge)
        cr.set_source_rgba(1, 1, 1, .10)
        cr.stroke()


def sheet(cr, x, y, w, h, r, alpha=.94, edge=.24, colour="#0a0a0d"):
    """A dark plate with a hairline, for the dock, bars and cards of a small drawing."""
    ui.rounded(cr, x, y, w, h, r)
    cr.set_source_rgba(*T.rgba(colour, alpha))
    cr.fill()
    ui.rounded(cr, x + .5, y + .5, w - 1, h - 1, r - .5)
    cr.set_source_rgba(1, 1, 1, edge)
    cr.set_line_width(1)
    cr.stroke()


def tile(cr, x, y, size, colour=TILE):
    ui.rounded(cr, x, y, size, size, size * .28)
    cr.set_source_rgba(*colour)
    cr.fill()


def dash(cr, x, y, w, h=2, alpha=.5):
    cr.rectangle(x, y, w, h)
    cr.set_source_rgba(1, 1, 1, alpha)
    cr.fill()


def words(cr, string, x, y, size=13, align=0.0, family=T.SANS, colour=T.TEXT, alpha=1.0, weight=400, spacing=0.0, width=None):
    """ui.write() on whole pixels, so that small letters are sharp in the middle of something, too."""
    wide, high = ui.layout(string, size, family, weight, spacing, width).get_pixel_size()
    ui.write(cr, string, round(x - wide * align), round(y - high / 2) + high / 2, size, family, colour, alpha, weight, 0, spacing, width)
    return wide


def pointer(cr, x, y, size=11):
    """The arrow of a mouse, its tip at x, y."""
    k = size / 16
    cr.move_to(x, y)
    for px, py in ((0, 15), (3.6, 11.6), (6, 17), (8.6, 15.8), (6.2, 10.6), (11, 10.6)):
        cr.line_to(x + px * k, y + py * k)
    cr.close_path()
    cr.set_source_rgb(*T.rgb(T.TEXT))
    cr.fill_preserve()
    cr.set_source_rgb(*T.rgb(T.BG))
    cr.set_line_width(1)
    cr.stroke()


def small_window(cr, x, y, w, h, r=4, lines=3):
    """A window with its title line, three marks for its buttons and a few lines of text."""
    sheet(cr, x, y, w, h, r, .98, .22, "#14161b")
    dash(cr, x + 1, y + 8, w - 2, 1, .10)
    for n in range(3):
        dash(cr, x + w - 8 - n * 5, y + 4, 2, 2, .55)
    for n, part in zip(range(lines), (.52, .68, .38, .60)):
        dash(cr, x + 8, y + 15 + n * 6, round((w - 16) * part), 2, .16)


BUTTONS = {"right": ("minimise", "maximise", "close"), "left": ("close", "minimise", "maximise")}


def big_window(cr, x, y, w, h, title, active=True, corners=10, side="right", shadows=True, body=1.0):
    """A window as it is on the screen, drawn like the window frames of theme/Orion. Its inside starts 30 px below y.
    body: how solid the inside is."""
    if shadows:
        for n in range(12 if active else 8):
            ui.rounded(cr, x - 2 * n, y - 2 * n + 6, w + 4 * n, h + 4 * n, corners + 2 * n)
            cr.set_source_rgba(0, 0, 0, .042)
            cr.fill()
    cr.save()
    gate(cr, x, y, w, h, corners)
    cr.clip()
    for top, high, colour, alpha in ((y, 30, "#0c0c0f", 1.0), (y + 30, h - 30, T.BG if body < 1 else T.BG2, body)):
        cr.rectangle(x, top, w, high)
        cr.set_source_rgba(*T.rgba(colour, alpha))
        cr.fill()
    cr.restore()
    gate(cr, x + .5, y + .5, w - 1, h - 1, max(0, corners - .5))
    cr.set_source_rgb(*T.rgb("#2f2f38" if active else "#212128"))
    cr.set_line_width(1)
    cr.stroke()
    words(cr, title, x + w / 2, y + 15, 13.3, .5, colour="#e6e6ea" if active else T.DIM, weight=500)
    cr.set_source_rgb(*T.rgb("#b9b9c2" if active else "#55555f"))
    for n, sign in enumerate(BUTTONS[side]):
        middle, at = round(x + (20 + 28 * n if side == "left" else w - 76 + 28 * n)), round(y + 15)
        if sign == "minimise":
            cr.rectangle(middle - 5, at, 10, 1)
            cr.fill()
        elif sign == "maximise":
            cr.rectangle(middle - 4.5, at - 4.5, 9, 9)
            cr.stroke()
        else:
            for way in (1, -1):
                cr.move_to(middle - 4.5, at - 4.5 * way)
                cr.line_to(middle + 4.5, at + 4.5 * way)
            cr.set_line_width(1.2)
            cr.stroke()
            cr.set_line_width(1)


def small_dock(cr, w, h, style="floating", place="bottom", count=4, alpha=.94, shift=0.0):
    """The dock in a few strokes, in any of its styles and places. shift moves it out over the edge."""
    flat = place in ("top", "bottom")
    long, size, gap, pad, between = (w if flat else h), 7, 3, 4, 4
    if style == "islands" and long < 70:
        count, pad, between = min(count, 2), 3, 3
    away = {"shelf": 0, "bar": 0, "minimal": 4}.get(style, 5) - shift

    def rect(along, depth, length, thick):
        if place == "bottom":
            return along, h - depth - thick, length, thick
        if place == "top":
            return along, depth, length, thick
        return (depth if place == "left" else w - depth - thick), along, thick, length

    lengths = [size, count * size + (count - 1) * gap, size]
    if style in ("bar", "islands"):
        plates = [n + 2 * pad for n in lengths]
        if style == "bar":
            starts, ends = [0, (long - plates[1]) / 2, long - plates[2]], [(-6, long + 12)]
        else:
            start = (long - sum(plates) - 2 * between) / 2
            starts = [start, start + plates[0] + between, start + plates[0] + plates[1] + 2 * between]
            ends = list(zip(starts, plates))
        places = [start + pad for start in starts]
    else:
        full = sum(lengths[:2]) + gap
        start = (long - full) / 2
        places, ends = [start, start + size + gap], [(start - pad, full + 2 * pad)]
    behind = 8 if style in ("shelf", "bar") else 0
    if style != "minimal":
        for start, length in ends:
            x, y, a, b = rect(start, away - behind, length, size + 2 * pad + behind)
            sheet(cr, round(x), round(y), round(a), round(b), 0 if style == "bar" else 5, alpha)
    depth = away + pad
    x, y, _, _ = rect(places[0], depth, size, size)
    ui.star(cr, round(x) + size / 2, round(y) + size / 2, size + 2)
    for n in range(count):
        x, y, _, _ = rect(places[1] + n * (size + gap), depth, size, size)
        tile(cr, round(x), round(y), size)
    if len(places) > 2:
        x, y, _, _ = rect(places[2], depth, size, size)
        for at in (1, 4):
            dash(cr, round(x), round(y) + at, size, 1.5, .6)


def small_bar(cr, w, h, place="top", thick=6):
    """The thin bar in a few strokes: the star at the left, signs and the clock at the right."""
    y = 0 if place == "top" else h - thick
    cr.rectangle(0, y, w, thick)
    cr.set_source_rgba(*T.rgba(T.BG, .94))
    cr.fill()
    dash(cr, 0, thick if place == "top" else y - 1, w, 1, .20)
    ui.star(cr, 8, y + thick / 2, 7)
    for x, length in ((w - 14, 9), (w - 19, 2), (w - 23, 2)):
        dash(cr, x, y + thick / 2 - 1, length, 2, .6)
