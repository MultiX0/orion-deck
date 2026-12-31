"""Quick settings: the card beside the small signs of the dock.

    quick = Quick(core)
    quick.toggle(), quick.open("network"), quick.close(), quick.is_open
    python3 -m orion_shell.quick [network | bluetooth | keyboard | sound]

One card with several pages. The first has a tile for everything that can be switched (its sign is the switch, its name
opens the page with the details), the sliders, a quiet line about the machine and the way to the other cards. What this
computer does not have is not shown. All facts come from system.py; while the card is closed nothing here runs.
"""
import os
import sys

import cairo
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

from . import gtk_cairo, layer, services, tokens as T, ui  # noqa: E402
from .keyboard import OSK, Keyboard  # noqa: E402
from .pages import beside  # noqa: E402
from .popup import Popup  # noqa: E402
from .system import MISSING, NO_ANSWER, WRONG, shared  # noqa: E402

WIDTH, LEAST, TALLEST = 340, 304, 560
PADDING = 14
TOUCH, CHIP, GAP = 40, 36, 8
FADE = 28

STYLE = """
.orion .quick-tile, .orion .quick-levels { background: rgba(255,255,255,.028); border: 1px solid rgba(255,255,255,.07); border-radius: 12px; }
.orion .quick-tile.on { background: rgba(168,204,216,.075); border-color: rgba(160,210,230,.24); }
.orion button.quick-bare { padding: 0; border-radius: 11px; border-color: transparent; background: transparent; }
.orion button.quick-bare:hover { background: rgba(255,255,255,.035); border-color: transparent; }
.orion button.quick-bare:focus { border-color: rgba(160,210,230,.45); }
.orion button.quick-bare.quiet:hover { background: transparent; }
.orion .quick-chip { background: rgba(255,255,255,.05); border: 1px solid rgba(255,255,255,.07); border-radius: 9px;
  transition: background %(fast)sms %(ease)s, border-color %(fast)sms %(ease)s; }
.orion button:hover .quick-chip { background: rgba(255,255,255,.09); border-color: rgba(255,255,255,.13); }
.orion .quick-chip.on { background: rgba(168,204,216,.20); border-color: rgba(160,210,230,.42); }
.orion button:hover .quick-chip.on { background: rgba(168,204,216,.27); border-color: rgba(160,210,230,.55); }
.orion .quick-row { border: 1px solid transparent; border-radius: 10px; }
.orion .quick-row.on { background: rgba(168,204,216,.075); border-color: rgba(160,210,230,.24); }
.orion .quick-row.open { background: rgba(255,255,255,.028); border-color: rgba(255,255,255,.10); }
.orion .quick-row.on.open { background: rgba(168,204,216,.075); border-color: rgba(160,210,230,.24); }
.orion .quick-row.bad label.muted { color: %(bad)s; }
.orion .quick-row.last { border-top-color: rgba(255,255,255,.07); border-radius: 0 0 10px 10px; margin-top: 4px; padding-top: 4px; }
.orion .quick-row layout { background: transparent; }
.orion entry.quick-secret { padding-right: 4.3em; }
.orion button.quick-see { padding: 4px 9px; }
.orion button.quick-see label { color: %(muted)s; }
.orion button.quick-see:hover label { color: %(text)s; }
.orion .quick-row button.primary:disabled { background: transparent; border-color: rgba(255,255,255,.06); }
.orion .quick-row button.primary:disabled label { color: %(dim)s; }
.orion .quick-levels scale { padding: 8px 6px 8px 4px; }
.orion .quick-levels scale slider { box-shadow: 0 0 0 4px #18181b; }
.orion .quick-levels scale:focus slider { box-shadow: 0 0 0 4px rgba(160,210,230,.6), 0 0 0 3px #18181b; }
.orion scale.muted highlight { background: %(faint)s; }
.orion label.warn { color: %(warn)s; }
"""


def install_style():
    provider = Gtk.CssProvider()
    provider.load_from_data((STYLE % {"fast": T.FAST, "ease": "cubic-bezier(.22,1,.36,1)", "bad": T.BAD, "warn": T.WARN,
                                      "faint": T.FAINT, "dim": T.DIM, "muted": T.MUTED, "text": T.TEXT}).encode())
    Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 11)


# small parts

def wear(widget, name, on):
    """Give a widget a style class, or take it away."""
    style = widget.get_style_context()
    if on != style.has_class(name):
        (style.add_class if on else style.remove_class)(name)


def bare(child, on_click, words, cls="quick-bare"):
    """A button that is only seen under the pointer. words: what it is, for a screen reader."""
    button = Gtk.Button(focus_on_click=False)
    for name in cls.split():
        wear(button, name, True)
    button.add(child)
    button.connect("clicked", lambda _b: on_click())
    button.get_accessible().set_name(words)
    return button


def solid(px, words, on_click, cls=None):
    button = ui.button(words, cls, on_click=on_click)
    button.set_focus_on_click(False)
    button.set_size_request(-1, px(TOUCH))
    return button


def chevron(px, way=1):
    """The small sign for "there is more behind this"."""
    def paint(cr, w, h):
        k = px(100) / 100
        cr.move_to(w / 2 - 2 * k * way, h / 2 - 4 * k)
        cr.line_to(w / 2 + 2 * k * way, h / 2)
        cr.line_to(w / 2 - 2 * k * way, h / 2 + 4 * k)
        cr.set_line_width(1.4 * k)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.set_line_join(cairo.LINE_JOIN_ROUND)
        cr.set_source_rgba(*T.rgba(T.DIM))
        cr.stroke()
    return ui.picture(paint, px(8), px(12))


class Working(Gtk.DrawingArea):
    """A hairline along which a light goes from left to right, again and again, while something is under way."""
    ROUND = 1.5  # seconds

    def __init__(self):
        super().__init__(no_show_all=True)
        self.set_size_request(-1, 1)
        self.at, self._tick = 0, 0
        gtk_cairo.connect_draw(self, self._paint)
        self.connect("map", lambda *_: self._run(True))
        self.connect("unmap", lambda *_: self._run(False))

    def _run(self, on):
        if self._tick:
            self.remove_tick_callback(self._tick)
        self._tick = self.add_tick_callback(self._step) if on and not ui.Motion.reduced else 0

    def _step(self, _widget, clock):
        self.at = clock.get_frame_time() / 1e6 / self.ROUND % 1
        self.queue_draw()
        return True

    def _paint(self, cr):
        w, long = self.get_allocated_width(), self.get_allocated_width() * .4
        left = -long + (w + long) * self.at if self._tick else (w - long) / 2
        light = cairo.LinearGradient(left, 0, left + long, 0)
        for stop, alpha in ((0, 0), (.5, .9), (1, 0)):
            light.add_color_stop_rgba(stop, *T.rgba(T.ACCENT, alpha))
        cr.set_source_rgba(1, 1, 1, .07)
        cr.paint()
        cr.set_source(light)
        cr.paint()
        return True


class Drawer(Gtk.Layout):
    """Holds something that slides open under a row. It cuts its content off at its own height."""

    def __init__(self, child, width):
        super().__init__(no_show_all=True)
        self.child, self.target = child, 0
        child.set_size_request(width, -1)
        self.put(child, 0, 0)
        child.show_all()
        self.motion = ui.Motion(self, self._step)

    def full(self):
        return self.child.get_preferred_height()[1]

    def rest(self):
        """How much of it is still to come (or to go)."""
        return round(self.full() * self.target) - self.get_size_request()[1] if self.get_visible() else 0

    def slide(self, is_open, closed):
        """closed() is called when it has gone completely."""
        if is_open != bool(self.target):
            self.target = int(is_open)
            if is_open:
                self.set_size_request(-1, round(self.full() * self.motion.value))
                self.show()
            self.motion.to(self.target, T.MEDIUM, lambda: None if self.target else self.hide() or closed())

    def _step(self, value):
        self.set_size_request(-1, round(self.full() * value))


class Push:
    """Moves a list with a finger or with the mouse button held down. Small touch screens are often passed on as a mouse,
    and then GTK's own way does not work."""

    def __init__(self, scroller):
        self.place, self.scroller = scroller.get_vadjustment(), scroller
        scroller.set_kinetic_scrolling(False)
        self.drag = Gtk.GestureDrag(widget=scroller, propagation_phase=Gtk.PropagationPhase.CAPTURE, button=1)
        self.drag.connect("drag-begin", self._begin)
        self.drag.connect("drag-update", self._update)
        self.drag.connect("drag-end", self._end)
        self.motion = ui.Motion(scroller, self.place.set_value)

    def _begin(self, *_):
        self.motion.stop()
        self.start, self.held, self.last = self.place.get_value(), False, [(GLib.get_monotonic_time(), 0)]

    def _update(self, drag, x, y):
        if not self.held and abs(y) > max(8, abs(x)) and self.place.get_upper() > self.place.get_page_size():
            self.held = True
            drag.set_state(Gtk.EventSequenceState.CLAIMED)
        if self.held:
            self.place.set_value(self.start - y)
            self.last = [*self.last[-4:], (GLib.get_monotonic_time(), y)]

    def _end(self, _drag, _x, y):
        if self.held:
            then, was = self.last[0]
            speed = (y - was) / max(1, GLib.get_monotonic_time() - then) * 1e6
            low, high = self.place.get_lower(), self.place.get_upper() - self.place.get_page_size()
            self.motion.value = self.place.get_value()
            self.motion.to(max(low, min(high, self.motion.value - speed * .22)), 600)


class View(Gtk.Overlay):
    """Holds what may be too long for the card: it scrolls, and where it goes on beyond an edge it fades into the card."""

    def __init__(self, card, child):
        super().__init__()
        self.card, self.child, self.scroller = card, child, ui.scroller(child)
        self.scroller.set_propagate_natural_height(True)
        self.scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.EXTERNAL)
        self.push, self.place = Push(self.scroller), self.scroller.get_vadjustment()
        self.add(self.scroller)
        self.edges = [self._edge(Gtk.Align.START), self._edge(Gtk.Align.END)]
        for edge in self.edges:
            self.add_overlay(edge)
            self.set_overlay_pass_through(edge, True)
        for signal in ("changed", "value-changed"):
            self.place.connect(signal, self._look_at_edges)

    def measure(self, room, width, more=0):
        """The height it wants when everything has come to rest. more: what still slides open."""
        self.scroller.set_max_content_height(room)
        return min(room, self.child.get_preferred_height_for_width(width)[1] + more)

    def _look_at_edges(self, place):
        self.edges[0].set_visible(place.get_value() > 1)
        self.edges[1].set_visible(place.get_value() + place.get_page_size() < place.get_upper() - 1)

    def _edge(self, side):
        def paint(cr, w, h):
            lower, y = side == Gtk.Align.END, edge.translate_coordinates(self.card.scroll, 0, 0)[1]
            fade = cairo.LinearGradient(0, h if lower else 0, 0, 0 if lower else h)
            for n in range(5):
                fade.add_color_stop_rgba(n / 4, *self.card.colour(y + (h * (1 - n / 4) if lower else h * n / 4))[:3], (1, .85, .5, .15, 0)[n])
            cr.set_source(fade)
            cr.paint()
        edge = ui.picture(paint, -1, FADE)
        edge.set_valign(side)
        edge.set_no_show_all(True)
        return edge


# what the pages are made of

class Tile(Gtk.Box):
    """Sign and switch on the left, name and state on the right. Without `more` the name switches as well."""

    def __init__(self, px, on_switch, on_more=None):
        super().__init__(no_show_all=True)
        wear(self, "quick-tile", True)
        self.sign = ui.Sign("wifi", px(18), T.MUTED)
        self.chip = ui.box(False, 0)
        self.chip.pack_start(self.sign, True, True, 0)
        wear(self.chip, "quick-chip", True)
        self.chip.set_size_request(px(CHIP), px(CHIP))
        for side in ("top", "bottom", "start"):
            getattr(self.chip, "set_margin_" + side)(GAP - 1)
        self.title, self.words = ui.label(""), ui.label("", "muted small")
        names = ui.box(True, 1, ui.box(False, 4, self.title, *([chevron(px)] if on_more else ())), self.words)
        names.set_valign(Gtk.Align.CENTER)
        names.set_margin_start(10)
        names.set_margin_end(8)
        self.switch = bare(self.chip, on_switch, "", "quick-bare quiet")
        self.pack_start(self.switch, False, False, 0)
        self.name = bare(names, on_more or on_switch, "")
        self.pack_start(self.name, True, True, 0)
        for child in self.get_children():
            child.show_all()

    def put(self, sign, title, words, on):
        self.sign.show_sign(sign, T.TEXT if on else T.MUTED)
        self.title.set_text(title)
        self.words.set_text(words)
        wear(self.chip, "on", on)
        wear(self, "on", on)
        self.switch.get_accessible().set_name(f"{title}: {words}")
        self.name.get_accessible().set_name(title)


class Level(Gtk.Box):
    """A slider with its sign in front and its number behind."""

    def __init__(self, px, words, on_change, on_sign=None, on_more=None):
        super().__init__(no_show_all=True)
        self.sign = ui.Sign("volume-up", px(18), T.TEXT)
        lead = ui.box(False, 0)
        lead.pack_start(self.sign, True, True, 0)
        wide = px(CHIP) + 2 * GAP
        lead.set_size_request(wide - 2 if on_sign else wide, px(TOUCH) + 4 - (2 if on_sign else 0))
        self.pack_start(bare(lead, on_sign, words) if on_sign else lead, False, False, 0)
        self.slider = ui.slider(0, 0, 100, on_change, width=80)
        self.slider.set_size_request(80, px(TOUCH))
        self.slider.get_accessible().set_name(words)
        self.pack_start(self.slider, True, True, 0)
        self.number = ui.label("", "mono", align=1)
        self.number.set_width_chars(3)
        self.number.set_margin_start(8)
        self.pack_start(self.number, False, False, 0)
        self.end = ui.box(False, 0)
        if on_more:
            self.end.pack_start(bare(chevron(px), on_more, words + ", more"), True, True, 0)
        self.pack_start(self.end, False, False, 0)
        for child in self.get_children():
            child.show_all()

    def put(self, sign, value, quiet=False):
        self.sign.show_sign(sign, T.MUTED if quiet else T.TEXT)
        self.slider.show_value(value)
        self.number.set_text(str(value))
        wear(self.slider, "muted", quiet)


class Row(Gtk.Overlay):
    """One line of a list: sign, name, a quiet line below it, a small sign at the end, and a drawer that can open under it."""

    def __init__(self, px, on_click):
        super().__init__()
        self.body = ui.box(True, 0, cls="quick-row")
        self.sign, self.end = ui.Sign("wifi", px(18), T.MUTED), ui.Sign("lock-fill", px(12), T.DIM)
        lead = ui.box(False, 0)
        lead.pack_start(self.sign, True, True, 0)
        lead.set_size_request(px(TOUCH), px(TOUCH) + 4)
        self.name, self.note = ui.label(""), ui.label("", "muted small")
        self.note.set_no_show_all(True)
        names = ui.box(True, 1, self.name, self.note)
        names.set_valign(Gtk.Align.CENTER)
        self.end.set_margin_end(12)
        line = ui.box(False, 4, lead)
        line.pack_start(names, True, True, 0)
        line.pack_end(self.end, False, False, 0)
        self.button = bare(line, on_click, "")
        self.body.pack_start(self.button, False, False, 0)
        self.add(self.body)
        self.drawer, self.working = None, Working()
        self.working.set_valign(Gtk.Align.END)
        self.working.set_margin_start(10)
        self.working.set_margin_end(10)
        self.add_overlay(self.working)
        self.set_overlay_pass_through(self.working, True)
        self.show_all()

    def put(self, sign, name, note="", end=None, on=False, bad=False, busy=False):
        self.sign.show_sign(sign, T.TEXT if on else T.MUTED)
        self.name.set_text(name)
        self.note.set_text(note)
        self.note.set_visible(bool(note))
        self.end.set_opacity(1 if end else 0)
        if end:
            self.end.show_sign(end, T.ACCENT if end == "check-lg" else T.DIM)
        wear(self.body, "on", on)
        wear(self.body, "bad", bad)
        self.working.set_visible(busy)
        self.button.get_accessible().set_name(f"{name}, {note}" if note else name)

    def unfold(self, content, width):
        """Show this under the row (None: nothing any more)."""
        if content and (not self.drawer or self.drawer.child is not content):
            if self.drawer:
                self.drawer.destroy()
            self.drawer = Drawer(content, width)
            self.body.pack_start(self.drawer, False, False, 0)
        if self.drawer:
            self.drawer.slide(bool(content), lambda: wear(self.body, "open", False))
        if content:
            wear(self.body, "open", True)


class Page(Gtk.Box):
    """A header (back, title, maybe a switch) over a list, which scrolls when it is too long for the screen."""

    def __init__(self, quick, title, on_switch=None):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=GAP, no_show_all=True)
        self.quick, self.px, self.rows, self.wanted = quick, quick.px, {}, None
        lead = ui.box(False, 0)
        lead.pack_start(chevron(self.px, -1), True, True, 0)
        lead.set_size_request(self.px(TOUCH), self.px(TOUCH))
        self.title = ui.label(title, "headline")
        self.head = ui.box(False, 5, bare(lead, quick.back, "Back"))
        self.head.pack_start(self.title, True, True, 0)
        self.switch = ui.switch(False, on_switch) if on_switch else None
        if self.switch:
            self.switch.set_can_focus(True)
            self.switch.set_margin_end(14)
            self.switch.get_accessible().set_name(title)
            self.head.pack_end(self.switch, False, False, 0)
        self.hint = ui.label("", "muted", wrap=True, width=36)
        self.hint.set_no_show_all(True)
        for side, room in (("start", 12), ("end", 12), ("top", 4), ("bottom", 8)):
            getattr(self.hint, "set_margin_" + side)(room)
        self.list = ui.box(True, 4, self.hint)
        self.view = View(quick.card, self.list)
        self.view.place.connect("changed", self._keep)
        self.pack_start(self.head, False, False, 0)
        self.pack_start(self.view, True, True, 0)
        for child in self.get_children():
            child.show_all()

    def enter(self):
        """The page is about to be seen."""

    def leave(self):
        """Another page takes its place, or the card is closed."""

    def escape(self):
        """The key Esc. True: there was something on this page to be closed first."""
        return False

    def update(self):
        """Show what system.py says now."""

    def tell(self, words):
        """The calm line that stands where a list would be."""
        self.hint.set_text(words)
        self.hint.set_visible(bool(words))

    def show_rows(self, keys, pick):
        """Make the list hold exactly these rows, in this order. pick(key) is called for a click."""
        for key in [key for key in self.rows if key not in keys]:
            self.rows.pop(key).destroy()
        for at, key in enumerate(keys):
            if key not in self.rows:
                self.rows[key] = Row(self.px, lambda key=key: self.quick.settled() and pick(key))
                self.list.pack_start(self.rows[key], False, False, 0)
                wear(self.rows[key].body, "last", key == "tool")
            self.list.reorder_child(self.rows[key], at + 1)

    def inner(self):
        """The width inside of a row."""
        return self.quick.card.wide - 2 * PADDING - 2

    def measure(self, room):
        """The height this page wants when everything has come to rest, and where its list starts to scroll."""
        head = self.head.get_preferred_height()[1] + GAP
        return head + self.view.measure(room - head, self.inner() + 2, sum(row.drawer.rest() for row in self.rows.values() if row.drawer))

    def reveal(self, row):
        """Keep this row in view, with all that slides open in it, until everything has come to rest."""
        def rest():
            if self.wanted is row:
                self._keep()
                self.wanted = None
            return False
        self.wanted = row
        GLib.timeout_add(60 if ui.Motion.reduced else T.MEDIUM + 100, rest)

    def _keep(self, *_):
        if self.wanted and self.wanted.get_parent():
            place = self.wanted.get_allocation()
            self.view.place.clamp_page(place.y - 20, place.y + place.height + 20)

    def make_room(self):
        """The card became higher or lower."""


class Password(Gtk.Box):
    """What slides open under a network that wants a password."""

    def __init__(self, page, network, on_join, on_cancel):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=GAP)
        self.set_border_width(GAP)
        self.set_margin_top(4 - GAP)
        self.network, self.on_join, self.least = network, on_join, {"psk": 8, "wep": 5}.get(network["lock"], 1)
        self.entry = Gtk.Entry(visibility=False, input_purpose=Gtk.InputPurpose.PASSWORD, input_hints=Gtk.InputHints.NO_SPELLCHECK,
                               placeholder_text="Password", max_length=64 if network["lock"] == "psk" else 0, width_chars=4, invisible_char="•")
        wear(self.entry, "quick-secret", True)
        self.entry.set_size_request(-1, page.px(TOUCH))
        self.entry.connect("changed", lambda _e: self.join.set_sensitive(self.fits()))
        self.entry.connect("activate", lambda _e: self.done())
        self.see = ui.button("Show", "flat quick-see", on_click=self.reveal)
        self.see.set_focus_on_click(False)
        self.see.set_halign(Gtk.Align.END)
        self.see.set_valign(Gtk.Align.CENTER)
        self.see.set_margin_end(3)
        field = Gtk.Overlay()
        field.add(self.entry)
        field.add_overlay(self.see)
        line = ui.box(False, GAP)
        line.pack_start(field, True, True, 0)
        if page.quick.has_keys:
            keys = ui.button(None, "round", ui.Sign("keyboard", page.px(18), T.MUTED), page.quick.toggle_keys, "On-screen keyboard")
            keys.set_focus_on_click(False)
            keys.set_size_request(page.px(TOUCH), page.px(TOUCH))
            line.pack_end(keys, False, False, 0)
        self.join = solid(page.px, "Connect", self.done, "primary")
        self.join.set_sensitive(False)
        ends = ui.box(False, GAP)
        ends.set_homogeneous(True)
        ends.pack_start(solid(page.px, "Cancel", on_cancel), True, True, 0)
        ends.pack_start(self.join, True, True, 0)
        self.pack_start(line, False, False, 0)
        self.pack_start(ends, False, False, 0)

    def fits(self):
        return self.entry.get_sensitive() and len(self.entry.get_text().encode()) >= self.least

    def reveal(self):
        seen = not self.entry.get_visibility()
        self.entry.set_visibility(seen)
        self.see.get_child().get_children()[0].set_text("Hide" if seen else "Show")

    def done(self):
        if self.fits():
            self.on_join(self.network, self.entry.get_text())

    def wait(self, busy):
        """While it connects nothing can be typed; after a failure the old try is marked, so that typing replaces it."""
        if busy == self.entry.get_sensitive():
            self.entry.set_sensitive(not busy)
            self.see.set_sensitive(not busy)
            self.join.set_sensitive(self.fits())
            if not busy:
                self.entry.grab_focus()


class NetworkPage(Page):
    def __init__(self, quick):
        super().__init__(quick, "Wi-Fi", shared.network.set_wifi)
        self.known, self.chosen, self.drawer = {}, None, None

    def enter(self):
        self.known = {}
        shared.network.start()

    def leave(self):
        self.fold()
        if (shared.network.state.get("attempt") or {}).get("stage") != "busy":
            shared.network.cancel()
        shared.network.stop()

    def escape(self):
        return bool(self.chosen) and (self.give_up() or True)

    def make_room(self):
        if self.chosen in self.rows:
            self.reveal(self.rows[self.chosen])

    def update(self):
        state = shared.network.state
        if not state:  # NetworkManager stopped
            self.show_rows([], None)
            self.switch.hide()
            return self.tell("The network service is not running.")
        air, attempt = state["wifi"], state["attempt"]
        self.title.set_text("Network" if air == "none" else "Wi-Fi")
        self.switch.set_visible(air != "none")
        self.switch.set_sensitive(not state["blocked"])
        self.switch.show_value(air not in ("none", "off"))
        now = {network["key"]: network for network in state.get("networks", ())}
        if self.chosen in self.known and self.chosen not in now:
            now[self.chosen] = {**self.known[self.chosen], "bars": 0, "on": False}
        order = [key for key in self.known if key in now]
        order += [key for key in now if key not in self.known]
        self.known = {key: now[key] for key in order}
        cable = ["cable"] if state["cable"] not in ("none", "off") or air == "none" else []
        self.show_rows(cable + order + (["tool"] if self.quick.network_tool() else []), self.pick)
        if cable:
            on = state["cable"] == "on"
            self.rows["cable"].put("ethernet", "Ethernet", {"on": self.connected(state, "ethernet"), "busy": "Connecting", "off": "No cable"}
                                   .get(state["cable"], "Not connected"), on=on, busy=state["cable"] == "busy")
            wear(self.rows["cable"].button, "quiet", True)
        for key, network in self.known.items():
            mine = attempt if attempt and attempt["key"] == key else {}
            stage, busy = mine.get("stage"), air == "busy" and network["name"] == state["name"] and not mine
            wants = stage == "ask" or stage == "failed" and network["asks"] == "password" and mine["why"] in (WRONG, NO_ANSWER, MISSING)
            note = "Connecting" if stage == "busy" or busy else mine.get("why") or (MISSING if stage == "ask" else "") or \
                (self.connected(state, "wifi") if network["on"] else "Out of reach" if not network["bars"] else "Saved" if network["saved"] else "")
            self.rows[key].put(("wifi-off", "wifi-1", "wifi-2", "wifi")[network["bars"]], network["name"], note,
                               None if network["asks"] == "open" else "lock-fill", network["on"], stage in ("ask", "failed") and bool(mine["why"]),
                               stage == "busy" or busy)
            if wants and self.chosen != key:
                self.ask(network)
            if self.chosen == key and self.drawer:
                self.drawer.wait(stage == "busy")
                if network["on"] and not mine:
                    self.fold()
                elif not note:
                    self.rows[key].note.set_text("Enter the password")
                    self.rows[key].note.show()
        if "tool" in self.rows:
            self.rows["tool"].put("sliders", "Network settings", end="arrow-up-right")
        self.tell("Wi-Fi is blocked by a key of this computer." if state["blocked"] else "Wi-Fi is off." if air == "off" else "" if order or air == "none"
                  else "Looking for networks" if state.get("searching") else "No network in reach.")

    @staticmethod
    def connected(state, kind):
        if state["main"] != kind:
            return "Connected"
        return {"none": "Connected, no internet", "sign in": "Connected, sign-in needed"}.get(state["web"]) or \
            (f"Connected, {state['address']}" if state["address"] else "Connected")

    # what a click does

    def pick(self, key):
        if key == "tool":
            return self.quick.tool(self.quick.network_tool())
        network = self.known.get(key)
        if not network:
            return
        if self.chosen == key:
            return self.give_up()
        self.fold()
        if network["on"]:
            self.unfold(key, self.actions(network))
        elif network["saved"] or network["asks"] == "open":
            shared.network.join(network)
        elif network["asks"] == "password":
            self.ask(network)
        elif self.quick.network_tool():
            return self.quick.tool([*self.quick.network_tool(), "--create", "--type=802-11-wireless"])
        self.quick.update()

    def ask(self, network):
        self.fold()
        self.drawer = Password(self, network, shared.network.join, self.give_up)
        self.unfold(network["key"], self.drawer)
        self.drawer.entry.grab_focus()

    def actions(self, network):
        def then(call, *args):
            def done():
                call(*args)
                self.fold()
                self.quick.update()
            return done
        both = ui.box(False, GAP)
        both.set_homogeneous(True)
        both.set_border_width(GAP)
        both.set_margin_top(4 - GAP)
        both.pack_start(solid(self.px, "Disconnect", then(shared.network.leave)), True, True, 0)
        if network["saved"]:
            both.pack_start(solid(self.px, "Forget", then(shared.network.forget, network)), True, True, 0)
        return both

    def unfold(self, key, content):
        self.chosen = key
        self.rows[key].unfold(content, self.inner())
        self.reveal(self.rows[key])

    def fold(self):
        if self.chosen in self.rows:
            self.rows[self.chosen].unfold(None, 0)
        if self.drawer:
            self.drawer.entry.set_text("")
            self.quick.card.window.set_focus(None)
        self.chosen = self.drawer = None

    def give_up(self):
        self.fold()
        shared.network.cancel()
        self.quick.update()


class Code(Gtk.Box):
    """What slides open under a new device that wants a code: to compare, to type there, or to type here."""
    WORDS = {"same": "Does the other device show this code?", "type": "Type this code on the other device, then Enter.",
             "pin": "Enter the code of the device. Often it is 0000 or 1234.", "number": "Enter the code the other device shows."}

    def __init__(self, page, ask):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=GAP)
        self.set_border_width(GAP)
        self.set_margin_top(4 - GAP)
        self.ask, self.entry = ask, None
        words = ui.label(self.WORDS[ask["kind"]], "muted small", wrap=True, width=34)
        words.set_margin_start(6)
        self.pack_start(words, False, False, 0)
        if ask["code"]:
            code = ui.label(ask["code"], "headline mono")
            code.set_halign(Gtk.Align.CENTER)
            self.pack_start(code, False, False, 4)
        ends = ui.box(False, GAP)
        ends.set_homogeneous(True)
        ends.pack_start(solid(page.px, "Cancel", shared.bluetooth.cancel), True, True, 0)
        if ask["kind"] in ("pin", "number"):
            self.entry = Gtk.Entry(max_length=16 if ask["kind"] == "pin" else 6, width_chars=4, input_hints=Gtk.InputHints.NO_SPELLCHECK, placeholder_text="Code")
            self.entry.set_size_request(-1, page.px(TOUCH))
            self.entry.connect("activate", lambda _e: self.done())
            line = ui.box(False, GAP)
            line.pack_start(self.entry, True, True, 0)
            if page.quick.has_keys:
                keys = ui.button(None, "round", ui.Sign("keyboard", page.px(18), T.MUTED), page.quick.toggle_keys, "On-screen keyboard")
                keys.set_focus_on_click(False)
                keys.set_size_request(page.px(TOUCH), page.px(TOUCH))
                line.pack_end(keys, False, False, 0)
            self.pack_start(line, False, False, 0)
        if ask["kind"] != "type":
            ends.pack_start(solid(page.px, "Yes, the same" if ask["kind"] == "same" else "Continue", self.done, "primary"), True, True, 0)
        self.pack_start(ends, False, False, 0)

    def done(self):
        if not self.entry:
            shared.bluetooth.answer()
        elif self.entry.get_text().strip():
            shared.bluetooth.answer(self.entry.get_text().strip())


class BluetoothPage(Page):
    """What was added stands first, a click connects it. Below it is what is near, a click adds it."""

    def __init__(self, quick):
        super().__init__(quick, "Bluetooth", self.turn)
        self.service, self.trouble, self.gone = None, "", False
        self.connect("destroy", lambda *_: setattr(self, "gone", True))
        self.chosen = self.drawer = None
        self.near = ui.label("", "section")
        self.near.set_no_show_all(True)
        for side, room in (("start", 12), ("top", 10), ("bottom", 4)):
            getattr(self.near, "set_margin_" + side)(room)
        self.list.pack_start(self.near, False, False, 0)

    def turn(self, on):
        """The switch. While the service itself is off it starts that first, which needs the password."""
        if shared.bluetooth.state or not on:
            return shared.bluetooth.set_on(on)

        def done(worked, words):
            if worked:
                shared.bluetooth.set_on(True)
            if not self.gone:
                self.trouble = "" if worked else words
                self.update()
        self.trouble = ""
        return services.switch(self.service, True, done)

    def enter(self):
        self.trouble = ""
        shared.bluetooth.start()
        beside(lambda: services.find("bluetooth"), self.found)

    def found(self, service):
        if not self.gone:
            self.service = service
            self.update()

    def leave(self):
        self.fold()
        shared.bluetooth.stop()

    def escape(self):
        if not self.chosen:
            return False
        if isinstance(self.drawer, Code):
            shared.bluetooth.cancel()
        self.fold()
        return True

    def make_room(self):
        if self.chosen in self.rows:
            self.reveal(self.rows[self.chosen])

    def update(self):
        state = shared.bluetooth.state
        on = bool(state.get("on"))
        self.switch.set_visible(bool(state) or bool(self.service))
        self.switch.show_value(on if state.get("wanted") is None else state["wanted"])
        devices = {device["path"]: device for device in state["devices"]} if on else {}
        near = {device["path"]: device for device in state.get("near", ())} if on else {}
        order = [[key for key in self.rows if key in part] + [key for key in part if key not in self.rows] for part in (devices, near)]
        if self.chosen and self.chosen not in devices and self.chosen not in near:
            self.fold()
        self.known, self.new = devices, near
        self.show_rows(order[0] + order[1], self.pick)
        self.list.reorder_child(self.near, len(order[0]) + 1)
        self.near.set_visible(on)
        self.near.set_text("Nearby" if near else "Searching" if state.get("searching") else "Nothing nearby")
        for path, device in (*devices.items(), *near.items()):
            charge = f", {device['battery']} %" if device["battery"] is not None else ""
            note = ("Disconnecting" if device["on"] else "Adding" if path in near else "Connecting") if device["busy"] else \
                device["why"] or ("Connected" + charge if device["on"] else "")
            self.rows[path].put(device["sign"], device["name"], note, "plus-lg" if path in near and not device["busy"] else None,
                                on=device["on"], bad=bool(device["why"]), busy=device["busy"])
        ask = state.get("ask") if on else None
        if ask and ask["path"] in self.rows:
            if not isinstance(self.drawer, Code) or self.drawer.ask != ask:
                self.unfold(ask["path"], Code(self, ask))
                if self.drawer.entry:
                    self.drawer.entry.grab_focus()
        elif isinstance(self.drawer, Code):
            self.fold()
        self.tell("" if devices or near else "Put the device into pairing mode. It appears here." if on else "Bluetooth is starting." if state.get("wanted") else
                  "Bluetooth is off." if state else self.trouble or
                  ("The Bluetooth service is off." if self.service else "This computer has no Bluetooth service."))

    def pick(self, key):
        if key in self.new:
            return shared.bluetooth.add(key)
        device = self.known.get(key)
        if not device or device["busy"]:
            return None
        if self.chosen == key:
            return self.fold()
        self.fold()
        if device["on"] or device["why"]:
            self.unfold(key, self.actions(device))
        else:
            shared.bluetooth.toggle_device(key)
        return None

    def actions(self, device):
        def then(call):
            def done():
                self.fold()
                call(device["path"])
            return done
        both = ui.box(False, GAP)
        both.set_homogeneous(True)
        both.set_border_width(GAP)
        both.set_margin_top(4 - GAP)
        both.pack_start(solid(self.px, "Disconnect" if device["on"] else "Try again", then(shared.bluetooth.toggle_device)), True, True, 0)
        both.pack_start(solid(self.px, "Forget", then(shared.bluetooth.remove)), True, True, 0)
        return both

    def unfold(self, key, content):
        self.fold()
        self.chosen, self.drawer = key, content
        content.show_all()
        self.rows[key].unfold(content, self.inner())
        self.reveal(self.rows[key])

    def fold(self):
        if self.chosen in self.rows:
            self.rows[self.chosen].unfold(None, 0)
            self.quick.card.window.set_focus(None)
        self.chosen = self.drawer = None


class KeyboardPage(Page):
    CHOICES = (("off", "Off", "Never opens by itself"), ("tap", "Automatic", "Opens with every text field"),
               ("button", "By button", "Opens only from the dock"))

    def __init__(self, quick):
        super().__init__(quick, "On-screen keyboard")

    def update(self):
        self.show_rows([key for key, _name, _note in self.CHOICES], self.quick.set_keys)
        for key, name, note in self.CHOICES:
            chosen = key == self.quick.keys_mode
            self.rows[key].put("keyboard-fill" if chosen and key != "off" else "keyboard", name, note, "check-lg" if chosen else None, chosen)


class SoundPage(Page):
    def __init__(self, quick):
        super().__init__(quick, "Sound output")

    def update(self):
        state = shared.audio.state
        self.show_rows([output["id"] for output in state.get("outputs", ())], shared.audio.use)
        for output in state.get("outputs", ()):
            chosen = output["id"] == state["output"]
            self.rows[output["id"]].put(output["sign"], output["name"], "", "check-lg" if chosen else None, chosen)
        self.tell("" if state else "There is no sound output.")


class Home(Gtk.Box):
    """The first page: tiles, sliders, facts, and the way to everything else."""

    def __init__(self, quick):
        super().__init__(no_show_all=True)
        self.quick, px = quick, quick.px
        self.grid, self.shown = Gtk.Grid(column_spacing=GAP, row_spacing=GAP, column_homogeneous=True), []
        go = lambda name: lambda: quick.go(name)  # noqa: E731
        self.network = Tile(px, self.switch_network, go("network"))
        self.bluetooth = Tile(px, lambda: shared.bluetooth.set_on(not shared.bluetooth.state["on"]), go("bluetooth"))
        self.keys = Tile(px, lambda: quick.set_keys("tap" if quick.keys_mode == "off" else "off"), go("keyboard"))
        self.quiet = Tile(px, lambda: shared.quiet.set_on(not shared.quiet.state["on"]))
        self.sound = Level(px, "Volume", shared.audio.set_volume, shared.audio.mute, go("sound"))
        self.light = Level(px, "Brightness", shared.brightness.set_level)
        self.levels = ui.box(True, 0, self.sound, self.light, cls="quick-levels")
        self.levels.set_no_show_all(True)
        self.facts = [ui.label("", "mono", align=at) for at in (0, .5, 1)]
        self.line = ui.box(False, 8)
        self.line.set_margin_start(4)
        self.line.set_margin_end(4)
        for fact in self.facts:
            fact.set_no_show_all(True)
            self.line.pack_start(fact, True, True, 0)
        foot = ui.box(False, GAP)
        foot.set_homogeneous(True)
        for sign, word, tip in (("images", "wallpapers", "Wallpapers"), ("gear", "settings", "Settings"), ("lock", "lock", "Lock the screen"),
                                ("power", "power", "Power")):
            button = ui.button(None, "quick-foot", ui.Sign(sign, px(18), T.TEXT), lambda word=word: quick.hand_over(word), tip)
            button.set_focus_on_click(False)
            button.set_size_request(-1, px(TOUCH))
            foot.pack_start(button, True, True, 0)
        self.view = View(quick.card, ui.box(True, 12, self.grid, self.levels, self.line, foot))
        self.pack_start(self.view, True, True, 0)
        self.view.show_all()

    def enter(self):
        pass

    leave = escape = make_room = enter

    def switch_network(self):
        state = shared.network.state
        if state["main"] == "ethernet" or state["wifi"] == "none" or state["blocked"]:
            self.quick.go("network")
        else:
            shared.network.set_wifi(state["wifi"] == "off")

    def update(self):
        network, bluetooth, audio, light, quiet = shared.network, shared.bluetooth, shared.audio, shared.brightness, shared.quiet
        there = [(self.network, network.available), (self.bluetooth, bluetooth.available), (self.keys, self.quick.has_keys), (self.quiet, quiet.available)]
        self.lay_out([tile for tile, is_there in there if is_there])
        if network.available:
            state = network.state
            cable = state["main"] == "ethernet" or state["wifi"] == "none"
            sign = "ethernet" if cable else "wifi" if state["wifi"] == "idle" and not state["main"] else network.sign
            self.network.put(sign, "Ethernet" if cable else "Network" if state["main"] == "other" else "Wi-Fi", network.words,
                             bool(state["main"]) if cable else state["wifi"] != "off")
        if bluetooth.available:
            wanted = bluetooth.state["wanted"]
            self.bluetooth.put("bluetooth", "Bluetooth", bluetooth.words, bluetooth.state["on"] if wanted is None else wanted)
        mode = self.quick.keys_mode
        self.keys.put("keyboard" if mode == "off" else "keyboard-fill", "Keyboard", dict((key, name) for key, name, _ in KeyboardPage.CHOICES)[mode], mode != "off")
        if quiet.available:
            self.quiet.put("moon-fill", "Quiet", quiet.words, quiet.state["on"])
        self.sound.set_visible(audio.available)
        self.light.set_visible(light.available)
        self.levels.set_visible(audio.available or light.available)
        several = audio.available and len(audio.state["outputs"]) > 1
        for level in (self.sound, self.light):
            level.end.set_size_request(self.quick.px(28 if several else 12), -1)
        for button in self.sound.end.get_children():
            button.set_visible(several)
        if audio.available:
            self.sound.put(audio.sign, audio.state["volume"], audio.state["muted"])
        if light.available:
            self.light.put(light.sign, light.state["level"])
        self.tell_facts()

    def lay_out(self, tiles):
        """Two in a row; when one is left over, the first has a row to itself."""
        if tiles == self.shown:
            return
        for tile in self.shown:
            self.grid.remove(tile)
        self.shown, odd = tiles, len(tiles) % 2
        for n, tile in enumerate(tiles):
            place = n + odd if n else 0
            self.grid.attach(tile, place % 2, place // 2, 2 if odd and not n else 1, 1)
            tile.show()
        self.grid.set_visible(bool(tiles))

    def tell_facts(self):
        state, facts = shared.temperature.state, []
        if shared.battery.available:
            facts.append(shared.battery.words)
        if shared.temperature.words:
            facts.append(shared.temperature.words)
        if state.get("total"):
            facts.append(f"RAM {state['used']} / {state['total']} GB")
        places = {0: (), 1: (1,), 2: (0, 2), 3: (0, 1, 2)}[len(facts)]
        for n, label in enumerate(self.facts):
            label.set_visible(n in places)
            if n in places:
                words = facts[places.index(n)]
                label.set_text(words)
                wear(label, "warn", bool(state.get("warning")) and words == state["warning"])
        self.line.set_visible(bool(facts))

    def measure(self, room):
        return self.view.measure(room, self.quick.card.wide - 2 * PADDING)


class Card(Popup):
    """A Popup whose height glides. Its window always is as tall as the card may ever become, and the plate moves inside of
    it: a window on Wayland takes a new size in two steps, and between them the content would jump for one picture."""

    def __init__(self, quick, width):
        super().__init__("orion-quick", width, padding=PADDING, on_close=quick.closed)
        self.quick, self.high, self.top, self.beside_keys = quick, 0, 0, False
        self.edge, self.along, self.gap, self.tall = None, 0, 0, 0
        self.holder, self.glide = self.scroll.get_parent(), ui.Motion(self.window, self._glide)
        self.window.set_name("orion-quick")
        if self.alpha:
            self.scroll.set_valign(Gtk.Align.START)
            self.scroll.set_propagate_natural_height(False)
            self.scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.EXTERNAL)
        if self.sheet:
            self.sheet.connect("size-allocate", self._room_beside_keys)

    def open(self, edge=None, along=0, gap=12, monitor=None):
        self.edge, self.along, self.gap, self.beside_keys, self.tall = edge, along, gap, False, 0
        self.is_open = False
        for owner in (self.layer, *([self.sheet_layer] if self.sheet else [])):
            owner.reserve(-1)
        super().open(edge, along, gap, monitor)
        self.window.set_focus(None)

    def _fit(self):
        most = min(self.limit, self.tall or self.quick.px(TALLEST))
        high = self.quick.measure(most)
        if not self.alpha:
            return super()._fit()
        if not self.tall:
            self.tall = most
            self.holder.set_size_request(self.wide, most)
            self.glide.stop()
        if self.is_open:
            self.glide.to(high, T.MEDIUM)
        else:
            self.glide.value = high
            self._glide(high)
        return self.tall

    def refit(self):
        if self.is_open:
            self._fit()

    def _glide(self, value):
        """The plate stays at the edge the card belongs to; at a side of the screen it grows from its middle."""
        self.high, free = round(value), self.tall - round(value)
        if self.edge in ("left", "right"):
            start = min(max(8, self.along - self.tall / 2), self.monitor.get_geometry().height - self.tall - 8)
            self.top = round(min(max(0, self.along - start - self.high / 2), free))
        else:
            self.top = free if self.edge == "bottom" else 0 if self.edge == "top" else free // 2
        self.scroll.set_margin_top(self.top)
        self.scroll.set_size_request(self.wide, self.high)
        gtk_cairo.set_input_region(self.window, [(self.room, self.room + self.top, self.wide, self.high)])
        self.window.queue_draw()

    def _paint(self, cr):
        if not self.alpha:
            return super()._paint(cr)
        cr.set_operator(cairo.OPERATOR_CLEAR)
        cr.paint()
        cr.set_operator(cairo.OPERATOR_OVER)
        ui.plate(cr, self.room, self.room + self.top, self.wide, self.high, self.radius, alpha=1)
        return False

    def colour(self, y):
        """The colour of the plate, y pixels below its upper edge."""
        if not self.alpha:
            return T.rgba(T.BG2)
        part = min(1, max(0, y / max(1, self.high)))
        return [a + (b - a) * part for a, b in zip(T.rgba("#17171d"), T.rgba("#0c0c0f"))]

    def _key(self, window, event):
        if event.keyval == Gdk.KEY_Escape and (self.quick.page.escape() or self.quick.back()):
            return True
        return super()._key(window, event)

    # The on-screen keyboard. A window that ignores all others covers it, and then nothing could be typed. So as long as it
    # is open the card gives way like an ordinary panel, and the sheet behind it tells how much room is left.

    def avoid_keys(self, there):
        if self.sheet and self.is_open and there != self.beside_keys:
            self.beside_keys = there
            self.sheet_layer.reserve(0 if there else -1)
            if not there:
                self._stand(-1, self.gap, self.tall)

    def _room_beside_keys(self, _sheet, area):
        if self.beside_keys and self.is_open and area.height > 80:
            screen = self.monitor.get_geometry()
            taken = screen.width - area.width if self.edge in ("left", "right") else screen.height - area.height
            if taken:
                self._stand(0, max(8, self.gap - taken), area.height - 16)

    def _stand(self, zone, gap, limit):
        self.limit = limit
        self.layer.reserve(zone)
        if self.edge:
            self.places[self.edge] = gap - self.room
            self.layer.margins(**{self.edge: gap - self.room})
        self.quick.page.make_room()
        self.refit()


class Quick:
    PAGES = {"network": NetworkPage, "bluetooth": BluetoothPage, "keyboard": KeyboardPage, "sound": SoundPage}
    styled = False

    def __init__(self, core):
        self.core, self.card, self.page, self.pages, self.ended = core, None, None, {}, None
        self.keys, self.keys_mode, self.keys_open, self.keys_mine, self.has_keys, self.following = None, "off", False, False, False, False

    # opening and closing

    @property
    def is_open(self):
        return bool(self.card and self.card.is_open)

    def toggle(self):
        self.close() if self.is_open else self.open()

    def prepare(self):
        """Build the card while nobody waits, so that the first click opens it at once."""
        if not self.card:
            self._build()
            self.go("home", still=True)

    def open(self, page="home"):
        self.prepare()
        self._follow(True)
        if self.is_open:
            return self.go(page)
        self.go(page, still=True)
        self.card.open(**self.core.anchor("quick"))
        if self.keys_open:
            self.card.avoid_keys(True)

    def close(self):
        if self.card:
            self.card.close()

    def closed(self):
        """The card has faded out."""
        if self.keys_mine:
            self.keys_mine = False
            self.core.run(OSK, "hide")
        self.go("home", still=True)
        self._follow(False)
        if self.ended:
            self.ended()

    def changed(self, names):
        """Choices of the person that changed. With another size of everything the card is made anew the next time."""
        if "look.size" in names and self.card:
            card = self.card
            if self.following:
                self.closed()
            self.card, self.page, self.pages = None, None, {}
            for window in (card.window, card.sheet):
                if window:
                    window.destroy()

    # making

    def px(self, size):
        return round(size * self.core.config["look.size"] / 100)

    def _build(self):
        if not Quick.styled:
            install_style()
            Quick.styled = True
        self.card = Card(self, max(LEAST, self.px(WIDTH)))
        self.stage, self.floor = Gtk.Overlay(), Gtk.Box()
        self.stage.add(self.floor)
        self.stage.show_all()
        self.card.content.pack_start(self.stage, True, True, 0)
        self.fade, self.leaving, self.since = ui.Motion(self.card.window, self._fade, 1.0), None, 0
        self.has_keys = layer.is_wayland() and bool(GLib.find_program_in_path("squeekboard"))  # it cannot run on X11
        if self.has_keys and not self.keys:
            try:
                self.keys = Keyboard(self._keys_changed)
            except GLib.Error:
                self.has_keys = False
        self.asked = [shared.audio, shared.brightness, shared.battery, shared.temperature]
        screen = self.card.window.get_screen()
        link = screen.connect("monitors-changed", lambda *_: GLib.timeout_add(400, self._place_again))
        self.card.window.connect("destroy", lambda *_: screen.disconnect(link))

    def _follow(self, on):
        """Listen to the system only while somebody can see it."""
        if on == self.following:
            return
        self.following = on
        for part in self.asked:
            part.start() if on else part.stop()
        for part in (*self.asked, shared.network, shared.bluetooth, shared.quiet):
            part.connect(self.update) if on else part.disconnect(self.update)
        if on and self.keys:
            self.keys_mode = self.keys.mode()

    def _place_again(self):
        if self.is_open:
            self.card.open(**self.core.anchor("quick"))
            if self.keys_open:
                self.card.avoid_keys(True)
        return False

    # pages

    def go(self, name, still=False):
        page = self.pages.get(name)
        if not page:
            page = self.pages[name] = Home(self) if name == "home" else self.PAGES[name](self)
            self.stage.add_overlay(page)
        if page is self.page:
            return
        self._left()
        self.leaving, self.page, self.since = self.page, page, GLib.get_monotonic_time()
        if self.leaving:
            self.leaving.leave()
        page.enter()
        page.update()
        page.show()
        self.stage.reorder_overlay(page, -1)
        self.card.window.set_focus(None)
        self.fade.value = 1.0 if still else 0.0
        self._fade(self.fade.value)
        if still:
            self._left()
        else:
            self.fade.to(1.0, T.MEDIUM, self._left)
            self.card.refit()

    def _fade(self, value):
        """One page goes while the other comes. Evenly: the curve of the movements would be over in three pictures."""
        value = 1 - (1 - value) ** (1 / 3.6)
        self.page.set_opacity(value)
        if self.leaving:
            self.leaving.set_opacity(max(0, 1 - 2 * value))

    def _left(self):
        self.fade.stop()
        if self.leaving:
            self.leaving.hide()
            self.leaving = None

    def settled(self):
        """The second half of a double click belongs to the page before."""
        return GLib.get_monotonic_time() - self.since > 350000

    def back(self):
        """One page back. False when this is the first one already."""
        if self.page is self.pages.get("home"):
            return False
        self.go("home")
        return True

    def update(self):
        if self.page:
            self.page.update()
            self.card.refit()

    def measure(self, limit):
        wanted = self.page.measure(limit - 2 * PADDING)
        self.floor.set_size_request(-1, wanted)
        return wanted + 2 * PADDING

    # other programs

    def hand_over(self, word):
        self.close()
        self.core.orion(word)

    def tool(self, command):
        self.close()
        self.core.run(*command)

    def _desktop_tool(self, programs, page):
        desktop = os.environ.get("XDG_CURRENT_DESKTOP", "")
        if "GNOME" in desktop:
            programs = (("gnome-control-center", page[0]), *programs)
        if "KDE" in desktop:
            programs = (("systemsettings", page[1]), *programs)
        return next((list(command) for command in programs if GLib.find_program_in_path(command[0])), None)

    def network_tool(self):
        return self._desktop_tool((("lp-connection-editor",), ("nm-connection-editor",)), ("wifi", "kcm_networkmanagement"))

    # the on-screen keyboard

    def _keys_changed(self, _is_on, is_open):
        self.keys_open = is_open
        if self.keys:
            self.keys_mode = self.keys.mode()
        if self.card and self.is_open:
            self.card.avoid_keys(is_open)
            self.update()

    def set_keys(self, mode):
        self.keys_mode = mode
        self.core.run(OSK, mode)
        self.update()

    def toggle_keys(self):
        """The button beside a password. What it opened is closed again with the card."""
        self.keys_mine = not self.keys_open
        self.core.run(OSK, "show" if self.keys_mine else "hide")


def main():
    from .core import Core
    quick = Quick(Core())
    quick.ended = Gtk.main_quit
    quick.open(sys.argv[1] if len(sys.argv) > 1 and sys.argv[1] in Quick.PAGES else "home")
    Gtk.main()


if __name__ == "__main__":
    main()
