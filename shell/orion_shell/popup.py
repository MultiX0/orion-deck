"""A card that floats over the desktop: quick settings, the power menu, the small launcher, volume and brightness.

    card = Popup("orion-quick", width=340)
    card.content.pack_start(widget, False, False, 0)
    card.open(edge="bottom", along=1180, gap=84)      # beside the dock; the middle of the card at 1180 px
    card.open()                                       # in the middle of the screen
    card.toggle(...); card.close()

It is made of two windows. The sheet covers the screen, catches the click beside the card and can darken what is below
(`veil`). The card is only as big as it has to be, so that fading and moving it stays cheap on a small computer at 4K.
All places are counted from the corner of the monitor, whatever bars there are.
"""
import cairo
from gi.repository import Gdk, GLib, Gtk

from . import gtk_cairo, layer, tokens as T, ui

EDGE = 28


class Popup:
    def __init__(self, name, width=340, veil=0.0, keyboard=True, radius=T.R_LARGE, padding=14, on_close=None, catch=True):
        self.name, self.width, self.veil, self.wants_keyboard, self.radius = name, width, veil, keyboard, radius
        self.wide = width
        self.on_close, self.catch = on_close, catch
        self.is_open, self._grab = False, None
        self.window = Gtk.Window(title="Orion")
        self.window.get_style_context().add_class("orion")
        self.window.get_style_context().add_class("clear")
        self.alpha = layer.transparent(self.window)
        self.room = EDGE if self.alpha else 0
        self.sheet = self.sheet_layer = None
        if catch and (self.alpha or veil):
            self.sheet = Gtk.Window(title="Orion")
            layer.transparent(self.sheet)
            self.sheet_layer = layer.attach(self.sheet, name + "-sheet", layer="overlay", edges=("left", "right", "top", "bottom"), reserve=-1)
            gtk_cairo.connect_draw(self.sheet, self._paint_sheet)
            self.sheet.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
            self.sheet.connect("button-press-event", lambda *_: self.close() or True)
        self.layer = layer.attach(self.window, name, layer="overlay", reserve=-1)
        self.layers = [owner for owner in (self.sheet_layer, self.layer) if owner]
        self.window.connect("show", lambda window: window.set_focus(None))  # GTK chooses the first field or button by itself
        self.window.connect("key-press-event", self._key)
        gtk_cairo.connect_draw(self.window, self._paint)
        self.content = ui.box(True, 10)
        self.content.set_border_width(padding)
        self.scroll = ui.scroller(self.content)
        self.scroll.set_propagate_natural_height(True)
        self.scroll.set_size_request(width, -1)
        holder = Gtk.Box()
        for side in ("top", "bottom", "start", "end"):
            getattr(holder, "set_margin_" + side)(self.room)
        holder.pack_start(self.scroll, True, True, 0)
        self.window.add(holder)
        holder.show_all()
        self.motion = ui.Motion(self.window, self._step)

    # opening and closing

    def open(self, edge=None, along=0, gap=12, monitor=None):
        """edge: the side of the screen the card belongs to; None = middle of the screen. monitor: a Gdk.Monitor."""
        display = self.window.get_display()
        self.monitor = monitor or (display.get_monitor(0) if display.get_n_monitors() else None)
        area = self.monitor.get_geometry()
        plug = layer.monitor_name(self.monitor) or ""
        free, room = 8, self.room
        self.wide = wide = min(self.width, area.width - 2 * free)
        self.limit = max(80, area.height - 2 * free - (gap if edge in ("top", "bottom") else 0))
        high = self._fit()
        self.edge, places = edge, {}
        if edge in ("top", "bottom"):
            places["left"] = min(max(free, along - wide / 2), area.width - wide - free) - room
            places[edge] = gap - room
        elif edge in ("left", "right"):
            places["top"] = min(max(free, along - high / 2), area.height - high - free) - room
            places[edge] = gap - room
        self.places = {side: round(v) for side, v in places.items()}
        for owner in self.layers:
            owner.monitor(plug)
        self.layer._margins.clear()
        self.layer._margins.update(self.places)
        self.layer.edges(*self.places)
        self.layer.keyboard("exclusive" if self.wants_keyboard else "none")
        self.is_open = True
        for owner in self.layers:
            if plug:
                owner.window.show()
            else:
                owner._closed = True
        self.motion.value = 0.0 if not ui.Motion.reduced else 1.0
        self._step(self.motion.value)
        self.motion.to(1.0, T.FAST)
        if self.catch and not self.sheet:
            GLib.timeout_add(60, self._grab_pointer)

    def close(self):
        if not self.is_open:
            return
        self.is_open = False
        if self._grab:
            self._grab.ungrab()
            self._grab = None
        self.layer.keyboard("none")
        self.motion.to(0.0, 130, self._gone)

    def _gone(self):
        for owner in self.layers:
            owner.window.hide()
            owner._closed = False
        if self.on_close:
            self.on_close()

    def toggle(self, **place):
        self.close() if self.is_open else self.open(**place)

    def _fit(self):
        """The window is as high as its content, up to the limit; from there on the content scrolls."""
        _, wanted = self.content.get_preferred_height_for_width(self.wide)
        high = min(wanted, self.limit)
        self.scroll.set_size_request(self.wide, high)
        if not layer.is_wayland():
            self.window.resize(1, 1)
        return high

    def refit(self):
        """Call this after the content became bigger or smaller."""
        if self.is_open:
            GLib.idle_add(lambda: self._fit() and False)

    def _grab_pointer(self):
        """X11 without transparency has no sheet: the card itself gets every click."""
        window = self.window.get_window()
        if self.is_open and window:
            self._grab = self.window.get_display().get_default_seat()
            self._grab.grab(window, Gdk.SeatCapabilities.ALL_POINTING | Gdk.SeatCapabilities.KEYBOARD, True, None, None, None)
            self.window.connect("button-press-event", self._outside)
        return False

    def _outside(self, _window, event):
        wide, high = self.window.get_size()
        if not (0 <= event.x < wide and 0 <= event.y < high):
            self.close()
            return True
        return False

    def _key(self, _window, event):
        if event.keyval == Gdk.KEY_Escape:
            self.close()
            return True
        return False

    # drawing

    def _step(self, value):
        self.window.set_opacity(value if self.alpha else 1.0)
        if self.edge and self.alpha:
            self.layer.margins(**{self.edge: self.places[self.edge] - round((1 - value) * 10)})
        if self.sheet and self.veil:
            self.sheet.queue_draw()

    def _paint(self, cr):
        cr.set_operator(cairo.OPERATOR_CLEAR)
        cr.paint()
        cr.set_operator(cairo.OPERATOR_OVER)
        room = self.room
        wide, high = self.window.get_allocated_width() - 2 * room, self.window.get_allocated_height() - 2 * room
        if self.alpha:
            ui.plate(cr, room, room, wide, high, self.radius, alpha=.97)
        else:
            cr.set_source_rgba(*T.rgba(T.BG2))
            cr.paint()
            cr.rectangle(.5, .5, wide - 1, high - 1)
            cr.set_source_rgba(1, 1, 1, .14)
            cr.set_line_width(1)
            cr.stroke()
        return False

    def _paint_sheet(self, cr):
        cr.set_operator(cairo.OPERATOR_SOURCE)
        cr.set_source_rgba(*T.rgba(T.BG, self.veil * self.motion.value))
        cr.paint()
        return True
