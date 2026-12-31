"""The page Dock: style, place, hiding, shape and programs. The picture at the top is painted by the dock itself."""
import fcntl
import math
import os

import cairo
from gi.repository import Gdk, GLib, Gtk

from .. import gtk_cairo, layer, tokens as T, ui
from ..apps import short_id
from ..dock import STAR, TRASH, Dock, Signs, automatic_size
from ..dock_view import STYLE, DockView, Item, Spring
from ..pipe import pipe_path
from . import Page, dash, pointer, segments, sheet, small_dock, small_window, stamp, words

TITLE = "Dock"
SIGN = "window-dock"
NAMES = tuple("dock." + name for name in (
    "enabled style position hide size magnify opacity corners gap pinned running frames labels mark launcher trash keyboard "
    "status clock power screen").split())
WORDS = {
    "Show the dock": "taskbar panel app bar on off",
    "Style": "floating shelf bar islands minimal mac",
    "Place": "position bottom top left right side edge",
    "Hiding": "hide automatic autohide cover full screen maximised",
    "Icon size": "larger smaller big small height",
    "Magnify": "zoom grow bigger under the pointer animation",
    "Opacity": "transparent see through solid",
    "Corners": "round radius square",
    "Distance to the edge": "gap margin floating",
    "Programs": "pin pinned favourites add remove order apps icons",
    "Open programs too": "running windows task list",
    "Logos on tiles": "frame icons programs background",
    "Names": "label tooltip words",
    "Mark for open programs": "line dot indicator running",
    "Star": "launcher menu start button",
    "Wastebasket": "trash bin delete",
    "Keyboard button": "on-screen touch osk",
    "Network, sound and battery": "status signs wifi volume tray",
    "Clock": "time date hour",
    "Power button": "shut down restart",
    "Screen": "monitor display output hdmi second",
}

STYLES = (("floating", "Floating"), ("shelf", "Shelf"), ("bar", "Bar"), ("islands", "Islands"), ("minimal", "Minimal"))
PLACES = (("bottom", "Bottom"), ("top", "Top"), ("left", "Left"), ("right", "Right"))
HIDING = (("auto", "Automatic"), ("never", "Stays"), ("covered", "Makes room"), ("always", "Hides"))
SOMETIMES = (("auto", "Automatic"), ("on", "On"), ("off", "Off"))
STYLE_NOTES = {
    "floating": "One plate that floats a little above the edge.",
    "shelf": "One plate that stands on the edge of the screen.",
    "bar": "Over the whole edge: the star at one end, programs in the middle, signs at the other end.",
    "islands": "Three plates: the star, the programs and the signs.",
    "minimal": "Only the icons, no plate behind them.",
}


# the preview

class Model(Dock):
    """What the dock would show. All of its rules come from the dock itself; it has no windows and answers no clicks."""

    def __init__(self, page):
        self.page, self.core = page, page.core
        self.shell = self.config = self
        self.keyboard, self.keyboard_on, self.trash_full = True, False, False
        self.monitor = self.core.monitor
        self.painter = Signs(self)
        self.view = Painting(self)

    def __getitem__(self, name):
        return self.page.value(name)

    @property
    def own(self):
        return {**self.core.config.own, **self.page.held}

    @property
    def icons(self):
        return self.core.icons

    def status_signs(self):
        return ["wifi", "volume-up", "battery-half"]

    def items(self, count):
        apps = self.core.apps
        kept = [app for app in map(apps.by_id, apps.pinned(self)) if app] or apps.visible
        items = []
        if self["dock.launcher"]:
            items.append(Item(STAR, "Apps", lambda size, scale: self.icons.named("start-here", size, scale), group=0))
        for n, app in enumerate(kept[:count]):
            item = Item(short_id(app), app.get_display_name(), self._picture(app))
            item.windows, item.active = (2, 1, 0)[min(n, 2)], n == 1
            items.append(item)
        if self["dock.trash"]:
            items.append(Item(TRASH, "Wastebasket", lambda size, scale: self.icons.named("user-trash", size, scale)))
        signs = self._sign_items()
        if items and self["dock.style"] not in ("bar", "islands"):
            items.append(Item("line:signs"))
        return items + signs


class Painting(DockView):
    """The dock's own drawing, on a piece of a picture instead of on the edge of the screen."""
    SIZES = (24, 32, 40, 48, 64, 80, 96, 128, 160, 192)

    def __init__(self, model):
        Gtk.Window.__init__(self)
        self.model, self.part = model, 1.0
        self.wanted, self.items, self.leaving = {}, [], []
        self.composited = self.redraw_all = True
        self.pointer, self.strength, self.hiding = Spring(0.0, 24, .05), Spring(1.0, 20), Spring(0.0, 17)
        self.label_alpha = Spring(1.0, 24)
        self.hovered = self.pressed = self.dragged = self.labelled = self._label = self._frame = None
        self.finger = self.inside = self.menu_open = False
        self.wide, self.high, self.frames = 1, 1, 0

    def prepare(self, wide, high):
        """Fill the dock for a picture of this size, and draw everything smaller when it is too high for it."""
        model, style = self.model, self.model.style()
        self.edge, self.wanted = model["dock.position"], {**STYLE, **style}
        self._measure(style["icon"], style["gap"])
        if self.flat:
            self.part = min(1.0, high / (self.top + (40 if style["labels"] else 12)))
        else:
            self.part = min(1.0, high / (self.cell * 5 + 2 * style["pad"] + 2 * style["float"] + 60))
        self.wide, self.high = wide / self.part, high / self.part
        grow = (self.style["zoom"] - 1) * self.style["reach"] * self.cell
        for count in range(8, 0, -1):
            self.items, self._frame = model.items(count), None
            if sum(map(self._width, self.items)) + 2 * style["pad"] + 2 * style["islands"] + grow + 24 < self._length():
                break

    def rest(self):
        """The item that is shown as if the pointer were on it, and its place."""
        rows = [(item, (a + b) / 2) for item, a, b in self.places()[0] if item.picture]
        return rows[min(3 if self.flat else 2, len(rows) - 1)] if rows else (None, 0)

    def _picture(self, item, size):
        """Exact sizes only while everything rests: a moving slider would have each icon drawn again for each step."""
        scale, icon = self.get_scale_factor(), self.style["icon"]
        exact = self.part == 1 and size <= icon + .01 and not self.model.page.held
        base = icon if exact else next((n for n in self.SIZES if n > size + .02), self.SIZES[-1])
        if (base, scale) not in item.pictures:
            item.pictures[(base, scale)] = item.picture(base, scale)
        return item.pictures[(base, scale)], base


class Preview:
    """Keeps the painting alive: the icons follow the pointer, and without one they stay as if it were on the third one."""

    def __init__(self, page):
        self.page, self.view = page, Model(page).view
        self.size, self.tick, self.last, self.here = None, 0, 0, False
        page.follow(self.fresh)
        area = self.area = page.set_stage(self.paint)
        area.add_events(Gdk.EventMask.POINTER_MOTION_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK)
        area.connect("motion-notify-event", self._moved)
        area.connect("leave-notify-event", self._left)
        area.connect("destroy", lambda *_: self.view.destroy())

    def fresh(self):
        self.size = None

    def paint(self, cr, w, h):
        view, on = self.view, self.page.value("dock.enabled")
        if self.size != (w, h):
            self.size = w, h
            view.prepare(w, h)
            if not self.here:
                self._rest(jump=True)
        self.page.core.backdrop.paint(cr, w, h, view.edge, view.part, .6 if on else .3)
        if not on:
            words(cr, "The dock is switched off.", w / 2, h / 2, align=.5, colour=T.MUTED)
            return
        scale = self.area.get_scale_factor()
        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, w * scale, h * scale)
        surface.set_device_scale(scale, scale)
        inner = cairo.Context(surface)
        inner.scale(view.part, view.part)
        view._frame = None
        view._paint(inner)
        cr.set_source_surface(surface, 0, 0)
        cr.paint()

    def _rest(self, jump=False):
        view = self.view
        item, place = view.rest()
        view.hovered, view.labelled, view.label_alpha.target = None, item, self._names()
        view.pointer.target = place
        if jump:
            view.pointer.jump(place)
            view.label_alpha.jump(view.label_alpha.target)

    def _names(self):
        """In a dock that is drawn much smaller nobody could read a name."""
        return float(self.view.wanted["labels"] and self.view.part > .6)

    def _moved(self, _area, event):
        view = self.view
        x, y = event.x / view.part, event.y / view.part
        along = x if view.flat else y
        depth = {"bottom": view.high - y, "top": y, "left": x, "right": view.wide - x}[view.edge]
        rows, view._frame = view.places()[0], None
        self.here = bool(rows) and rows[0][1] - 20 < along < rows[-1][2] + 20 and depth < view.top + 20
        if self.here:
            item = view.hovered = view.item_at(along)
            view.pointer.target = along
            view.labelled = item or view.labelled
            view.label_alpha.target = self._names() if item else 0.0
        else:
            self._rest()
        self._run()
        return False

    def _left(self, *_):
        self.here = False
        self._rest()
        self._run()

    def _run(self):
        if ui.Motion.reduced:
            for spring in (self.view.pointer, self.view.label_alpha):
                spring.jump(spring.target)
            self.area.queue_draw()
        elif not self.tick:
            self.last, self.tick = 0, self.area.add_tick_callback(self._step)

    def _step(self, _area, clock):
        now = clock.get_frame_time()
        dt, self.last = min((now - self.last) / 1e6, .05) if self.last else 1 / 60, now
        moving = [spring.step(dt) for spring in (self.view.pointer, self.view.label_alpha)]
        self.area.queue_draw()
        self.tick = self.tick if any(moving) else 0
        return any(moving)


# the programs

class Programs(Gtk.DrawingArea):
    """The programs of the dock in their order. Drag one to another place, or choose it and use the buttons below."""
    WIDE, HIGH, ICON, ADD = 78, 86, 44, "orion:add"
    drags = True

    def __init__(self, page, on_choose, on_add):
        super().__init__(can_focus=True)
        self.page, self.on_choose, self.on_add = page, on_choose, on_add
        self.order, self.at, self.programs = [], {}, {}
        self.chosen = self._mark = self.under = self.pressed = self.dragged = None
        self.columns, self.cell, self.tick, self.last = 7, self.WIDE, 0, 0
        self.set_size_request(-1, self.HIGH)
        self.get_accessible().set_name("Programs in the dock")
        self.add_events(Gdk.EventMask.POINTER_MOTION_MASK | Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK |
                        Gdk.EventMask.LEAVE_NOTIFY_MASK | Gdk.EventMask.KEY_PRESS_MASK | Gdk.EventMask.FOCUS_CHANGE_MASK)
        for signal, call in (("button-press-event", self._press), ("motion-notify-event", self._move), ("key-press-event", self._key),
                             ("button-release-event", self._release), ("leave-notify-event", self._leave),
                             ("focus-in-event", self._focus), ("focus-out-event", lambda *_: self.queue_draw()),
                             ("size-allocate", self._sized)):
            self.connect(signal, call)
        gtk_cairo.connect_draw(self, self._paint)
        self.set_has_tooltip(True)
        self.connect("query-tooltip", self._tip)

    def _tip(self, _area, x, y, _keyboard, tip):
        """The whole name of a program whose name is cut."""
        name = self._find(x, y)
        if name not in self.programs or self.dragged:
            return False
        title, box = self.programs[name].get_display_name(), self.box(name)
        if ui.layout(title, 11.5).get_pixel_size()[0] <= box.width - 14:
            return False
        tip.set_text(title)
        tip.set_tip_area(box)
        return True

    def fill(self):
        """The programs as they are chosen. What is not installed any more keeps its place in the file but is not shown."""
        apps = self.page.core.apps
        self.programs = {}
        for name in apps.pinned(self.page.core.config):
            app = apps.by_id(name)
            if app:
                self.programs.setdefault(short_id(app), app)
        self.order = list(self.programs)
        if self.chosen not in self.order:
            self.chosen = None
        self._arrange()
        self.on_choose(self.chosen)

    # places

    def _sized(self, _area, box):
        columns = max(3, box.width // self.WIDE)
        self.cell = box.width / columns
        if columns != self.columns or not self.at:
            self.columns = columns
            self._arrange(jump=True)

    def _arrange(self, jump=False):
        rows = (len(self.order) + self.columns) // self.columns
        if self.get_size_request()[1] != rows * self.HIGH:
            GLib.idle_add(lambda: self.set_size_request(-1, rows * self.HIGH) and False)
        for n, name in enumerate(self.order + [self.ADD]):
            if jump or ui.Motion.reduced or name not in self.at:
                self.at[name] = self.spot(n)
        if not self.tick:
            self.last, self.tick = 0, self.add_tick_callback(self._step)
        self.queue_draw()

    def spot(self, n):
        return n % self.columns * 1.0, n // self.columns * 1.0

    def _step(self, _area, clock):
        now = clock.get_frame_time()
        dt, self.last = min((now - self.last) / 1e6, .05) if self.last else 1 / 60, now
        near, moving = math.exp(-16 * dt), False
        for n, name in enumerate(self.order + [self.ADD]):
            (x, y), (to_x, to_y) = self.at.get(name, self.spot(n)), self.spot(n)
            if name != self.dragged and (abs(x - to_x) > .003 or abs(y - to_y) > .003):
                self.at[name], moving = (to_x + (x - to_x) * near, to_y + (y - to_y) * near), True
            elif name != self.dragged:
                self.at[name] = to_x, to_y
        self.queue_draw()
        self.tick = self.tick if moving else 0
        return moving

    def _find(self, x, y):
        n = int(y // self.HIGH) * self.columns + int(x // self.cell)
        names = self.order + [self.ADD]
        return names[n] if 0 <= x < self.cell * self.columns and 0 <= n < len(names) else None

    def box(self, name):
        """Where a tile is, as a Gdk.Rectangle: the list of programs opens beside it."""
        box, (x, y) = Gdk.Rectangle(), self.at[name]
        box.x, box.y, box.width, box.height = int(x * self.cell), int(y * self.HIGH), int(self.cell), self.HIGH
        return box

    # pointer and keys

    def _press(self, _area, event):
        if event.button == 1 and event.type == Gdk.EventType.BUTTON_PRESS:
            self.pressed, self.start = self._find(event.x, event.y), (event.x, event.y)
            self.grab_focus()
        return True

    def _move(self, _area, event):
        under = self._find(event.x, event.y)
        if self.pressed and self.pressed != self.ADD and not self.dragged and \
                math.hypot(event.x - self.start[0], event.y - self.start[1]) > 8:
            self.dragged = self.chosen = self.pressed
            self.on_choose(self.chosen)
            x, y = self.at[self.dragged]
            self.hold = self.start[0] - x * self.cell, self.start[1] - y * self.HIGH
        if self.dragged:
            rows = self.get_allocated_height() / self.HIGH
            self.at[self.dragged] = (max(0, min(self.columns - 1, (event.x - self.hold[0]) / self.cell)),
                                     max(0, min(rows - 1, (event.y - self.hold[1]) / self.HIGH)))
            column = max(0, min(self.columns - 1, int(event.x // self.cell)))
            n = max(0, min(len(self.order) - 1, max(0, int(event.y // self.HIGH)) * self.columns + column))
            if self.order.index(self.dragged) != n:
                self.order.remove(self.dragged)
                self.order.insert(n, self.dragged)
                self._arrange()
            self.queue_draw()
        elif under != self.under:
            self.under = under
            self.queue_draw()
        return True

    def _release(self, _area, event):
        pressed, dragged, self.pressed, self.dragged = self.pressed, self.dragged, None, None
        if dragged:
            self.store()
            self._arrange()
        elif pressed and pressed == self._find(event.x, event.y):
            self._take(pressed)
        return True

    def _leave(self, *_):
        self.under = None
        self.queue_draw()

    def _take(self, name):
        if name == self.ADD:
            self.on_add(self.box(name))
        else:
            self.chosen = None if name == self.chosen and not self.has_visible_focus() else name
            self.on_choose(self.chosen)
        self.queue_draw()

    def _focus(self, *_):
        self.queue_draw()
        return False

    def _key(self, _area, event):
        names, key = self.order + [self.ADD], event.keyval
        at = names.index(self.mark) if self.mark in names else 0
        way = {Gdk.KEY_Left: -1, Gdk.KEY_Right: 1, Gdk.KEY_Up: -self.columns, Gdk.KEY_Down: self.columns}.get(key)
        if way:
            if event.state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.SHIFT_MASK) and self.chosen:
                self.shift(-1 if way < 0 else 1)
                return True
            if not 0 <= at + way < len(names):
                return abs(way) == 1
            self._mark = names[at + way]
            self.chosen = None if self._mark == self.ADD else self._mark
            self.on_choose(self.chosen)
        elif key in (Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_space):
            self._take(names[at])
        elif key in (Gdk.KEY_Delete, Gdk.KEY_BackSpace) and self.chosen:
            self.remove()
        else:
            return False
        self.queue_draw()
        return True

    @property
    def mark(self):
        """Where the keyboard is."""
        return self.chosen or self._mark

    # changes

    def store(self, order=None):
        order = self.order if order is None else order
        gone = [name for name in self.page.core.apps.pinned(self.page.core.config) if name not in self.programs]
        self.page.choose("dock.pinned", order + gone)

    def shift(self, way):
        n = self.order.index(self.chosen) + way
        if 0 <= n < len(self.order):
            order = [name for name in self.order if name != self.chosen]
            order.insert(n, self.chosen)
            self.store(order)

    def remove(self):
        n = self.order.index(self.chosen)
        rest = [name for name in self.order if name != self.chosen]
        self.chosen = rest[min(n, len(rest) - 1)] if rest else None
        self.store(rest)

    # painting

    def _paint(self, cr):
        names = [name for name in self.order + [self.ADD] if name in self.at and name != self.dragged]
        cr.push_group()
        for name in names + ([self.dragged] if self.dragged else []):
            x, y = self.at[name]
            self._tile(cr, name, round(x * self.cell), round(y * self.HIGH))
        cr.pop_group_to_source()
        cr.paint_with_alpha(1 if self.is_sensitive() else .4)
        return True

    def _tile(self, cr, name, x, y):
        wide, add, scale = round(self.cell), name == self.ADD, self.get_scale_factor()
        chosen, held = name == self.chosen, name == self.dragged
        keys = self.has_visible_focus() and name == (self.mark or (self.order + [self.ADD])[0])
        if chosen or held or keys or name == self.under:
            ui.rounded(cr, x + 2.5, y + 2.5, wide - 5, self.HIGH - 5, T.R_BUTTON)
            cr.set_source_rgba(*(T.rgba(T.RAISED, .96) if held else T.rgba(T.ACCENT, .08) if chosen else (1, 1, 1, .035)))
            cr.fill_preserve()
            cr.set_source_rgba(*((160 / 255, 210 / 255, 230 / 255, .9 if keys else .5) if chosen or keys else (1, 1, 1, .08)))
            cr.set_line_width(1)
            cr.stroke()
        left, top = x + (wide - self.ICON) // 2, y + 10
        if add:
            ui.rounded(cr, left + 2.5, top + 2.5, self.ICON - 5, self.ICON - 5, 11)
            cr.set_source_rgba(1, 1, 1, .20 if name == self.under else .12)
            cr.set_line_width(1)
            cr.stroke()
            cr.set_source_surface(ui.sign_surface("plus-lg", 16, scale, T.TEXT), left + (self.ICON - 16) / 2, top + (self.ICON - 16) / 2)
            title = "Add"
        else:
            app = self.programs[name]
            cr.set_source_surface(self.page.core.icons.app(app, self.ICON, scale, frame=self.page.value("dock.frames")), left, top)
            title = app.get_display_name()
        cr.paint()
        words(cr, title, x + wide / 2, y + 68, 11.5, .5, colour=T.TEXT if chosen or name == self.under else T.MUTED,
              width=min(wide - 14, ui.layout(title, 11.5).get_pixel_size()[0] + 1))


class Chooser(Gtk.Popover):
    """All programs in a list with a search field. A press puts one into the dock or takes it out."""

    def __init__(self, strip, toggle):
        super().__init__(relative_to=strip)
        self.strip, self.apps, self.ranks = strip, strip.page.core.apps, None
        self.entry = Gtk.SearchEntry(placeholder_text="Search programs")
        self.list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        for app in self.apps.visible:
            self.list.add(self._row(app))
        self.list.set_filter_func(lambda row: self.ranks is None or row.name in self.ranks)
        self.list.set_sort_func(lambda a, b: 0 if self.ranks is None else self.ranks.get(a.name, 999) - self.ranks.get(b.name, 999))
        self.list.set_placeholder(self._nothing())
        self.list.connect("row-activated", lambda _l, row: (toggle(row.name), self.fresh()))
        self.entry.connect("search-changed", self._search)
        self.entry.connect("stop-search", lambda _e: self.popdown())
        self.entry.connect("activate", lambda _e: self._first())
        self.scroller = ui.scroller(self.list)
        content = ui.box(True, 8, self.entry, self.scroller, margin=10)
        content.show_all()
        self.add(content)
        self.fresh()

    @staticmethod
    def _nothing():
        words = ui.label("There is no such program.", "muted", align=.5)
        words.set_margin_top(20)
        words.show()
        return words

    def _row(self, app):
        icons, scale = self.strip.page.core.icons, self.strip.get_scale_factor()

        def paint(cr, _w, h):
            cr.set_source_surface(icons.app(app, 26, scale), 0, (h - 26) // 2)
            cr.paint()
        row = Gtk.ListBoxRow()
        row.name, row.check = short_id(app), ui.Sign("check-lg", 14, T.ACCENT)
        line = ui.box(False, 10, ui.picture(paint, 26, 28), ui.label(app.get_display_name()))
        line.pack_end(row.check, False, False, 4)
        row.add(line)
        return row

    def fresh(self):
        for row in self.list.get_children():
            row.check.set_opacity(1 if row.name in self.strip.order else 0)

    def _search(self, _entry):
        text = self.entry.get_text().strip()
        self.ranks = {short_id(app): n for n, app in enumerate(self.apps.search(text))} if text else None
        self.list.invalidate_sort()
        self.list.invalidate_filter()

    def _first(self):
        row = next((row for row in self.list.get_children() if row.get_child_visible()), None)
        if row and self.ranks is not None:
            row.activate()

    def open(self, box):
        """Above or below the programs, where there is more room; beside them when the window is too low for that."""
        window = self.strip.get_toplevel()
        whole = window.get_allocated_height()
        above = self.strip.translate_coordinates(window, box.x, box.y)[1]
        below = whole - above - box.height
        if max(above, below) > 260:
            self.set_position(Gtk.PositionType.TOP if above > below else Gtk.PositionType.BOTTOM)
            self.scroller.set_size_request(270, min(300, max(above, below) - 100))
        else:
            self.set_position(Gtk.PositionType.RIGHT)
            self.scroller.set_size_request(270, min(300, whole - 120))
        self.set_pointing_to(box)
        self.entry.set_text("")
        self.fresh()
        self.popup()
        self.entry.grab_focus()


def programs(page):
    """The strip with the line below it that belongs to the chosen program."""
    title = ui.label("", "muted", wrap=True, width=60)
    left = ui.button(cls="flat round", icon=ui.Sign("arrow-left", 16), on_click=lambda: strip.shift(-1), tip="One place to the left")
    right = ui.button(cls="flat round", icon=ui.Sign("arrow-right", 16), on_click=lambda: strip.shift(1), tip="One place to the right")
    remove = ui.button("Remove", "flat", on_click=lambda: strip.remove())
    standard = ui.button("Standard set", "flat quiet", on_click=lambda: page.choose("dock.pinned", ["auto"]))
    chooser = []

    def chosen(name):
        kept = strip.order
        title.set_text(strip.programs[name].get_display_name() if name else
                       "Drag a program to another place, or choose it to do more." if kept else "No programs yet.")
        for button in (left, right, remove):
            button.set_visible(bool(name))
        left.set_sensitive(bool(name) and kept.index(name) > 0)
        right.set_sensitive(bool(name) and kept.index(name) < len(kept) - 1)
        standard.set_visible(not name and page.core.config["dock.pinned"] != ["auto"])

    def toggle(name):
        strip.store([n for n in strip.order if n != name] if name in strip.order else strip.order + [name])

    def add(box):
        if not chooser:
            chooser.append(Chooser(strip, toggle))
        chooser[0].open(box)

    strip = Programs(page, chosen, add)
    strip.show_value = lambda _value: strip.fill()
    page.bind("dock.pinned", strip)
    foot = ui.box(False, 4)
    foot.pack_start(title, True, True, 0)
    for button in (left, right, remove, standard):
        button.set_no_show_all(True)
        button.get_child().show_all()
        foot.pack_start(button, False, False, 0)
    foot.set_size_request(-1, 38)
    strip.fill()
    return ui.box(True, 6, strip, foot, cls="row")


# small drawings

def style_picture(page, name):
    def paint(cr, w, h):
        stamp(cr, w, h)
        place = page.value("dock.position")
        small_dock(cr, w, h, name, place, 4 if place in ("top", "bottom") else 3)
    return paint


def place_picture(page, name):
    def paint(cr, w, h):
        stamp(cr, w, h)
        small_dock(cr, w, h, page.value("dock.style"), name, 3)
    return paint


def hiding_picture(page, way):
    """never: a full window ends beside the dock. covered: it goes over it. always: the pointer calls the dock to the empty
    desktop. auto: a small screen where it is covered and a large one where it is not."""
    def room(cr, w, h, style, place):
        strip = {"shelf": 16, "bar": 16, "minimal": 14}.get(style, 21)
        x, y = strip if place == "left" else 0, strip if place == "top" else 0
        wide, high = w - (strip if place in ("left", "right") else 0), h - (strip if place in ("top", "bottom") else 0)
        small_window(cr, x, y, wide, high, 0, 3 if high > 40 else 2)

    def paint(cr, w, h):
        style, place = page.value("dock.style"), page.value("dock.position")
        stamp(cr, w, h)
        if way == "auto":
            cr.rectangle(0, 0, w, h)
            cr.set_source_rgba(*T.rgba(T.BG2, .82))
            cr.fill()
            gap = round((w - 44 - 68) / 3)
            for x, wide, high, covered in ((gap, 44, 26, True), (2 * gap + 44, 68, 42, False)):
                y = 10 + 42 - high
                cr.save()
                ui.rounded(cr, x, y, wide, high, 3)
                cr.clip()
                cr.translate(x, y)
                stamp(cr, wide, high, 3)
                small_window(cr, 0, 0, wide, high if covered else high - 11, 0, 1 if covered else 2)
                if not covered:
                    sheet(cr, wide / 2 - 14, high - 9, 28, 7, 2.5, .94, .34)
                    for n in range(4):
                        dash(cr, wide / 2 - 10 + n * 6, high - 7, 3, 3, .7)
                cr.restore()
                ui.rounded(cr, x + .5, y + .5, wide - 1, high - 1, 3)
                cr.set_source_rgba(1, 1, 1, .34)
                cr.set_line_width(1)
                cr.stroke()
        elif way == "never":
            room(cr, w, h, style, place)
            small_dock(cr, w, h, style, place, 3)
        elif way == "covered":
            small_window(cr, -1, -1, w + 2, h + 2, 0, 4)
            small_dock(cr, w, h, style, place, 3, .94, 16)
        else:
            small_dock(cr, w, h, style, place, 3, .94, 14)
            tip = {"bottom": (w / 2 + 30, h - 12), "top": (w / 2 + 30, 1), "left": (2, h / 2 + 14), "right": (w - 8, h / 2 + 14)}[place]
            pointer(cr, *tip)
    return paint


class Screens(Gtk.Box):
    """The connected screens as a choice. Only there when there is something to choose."""

    def __init__(self, page):
        super().__init__(valign=Gtk.Align.CENTER)
        self.page = page
        display = Gdk.Display.get_default()
        self.calls = [display.connect(signal, self._soon) for signal in ("monitor-added", "monitor-removed")]
        self.connect("destroy", lambda *_: [display.disconnect(call) for call in self.calls])
        self.on_fill = lambda some: None

    def _soon(self, *_):
        """A new monitor knows its name and its size a moment later."""
        GLib.timeout_add(500, lambda: not self.page.gone and self.fill())

    def fill(self):
        display, chosen = Gdk.Display.get_default(), self.page.value("dock.screen")
        names = [layer.monitor_name(display.get_monitor(n)) for n in range(display.get_n_monitors())]
        options = [("first", "The first")] + [(name, name) for name in names if name]
        if chosen not in dict(options):
            options.append((chosen, chosen + ", not connected"))
        for child in self.get_children():
            child.destroy()
        control = segments(options, chosen, lambda value: self.page.choose("dock.screen", value))
        control.show_all()
        self.pack_start(control, False, False, 0)
        self.on_fill(len(names) > 1 or chosen != "first")
        return False

    def show_value(self, _value):
        self.fill()


def shell_runs():
    """The process of the dock holds this lock as long as it lives."""
    try:
        handle = os.open(pipe_path("orion-shell.lock"), os.O_RDWR | os.O_CLOEXEC)
    except OSError:
        return False
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return False
    except OSError:
        return True
    finally:
        os.close(handle)


def build(core):
    page = Page(core)
    Preview(page)

    def show_dock(on):
        page.choose("dock.enabled", on)
        if on and not shell_runs():
            core.orion("dock", "on")
    page.add(ui.card(page.row("Show the dock", page.bind("dock.enabled", ui.switch(page.value("dock.enabled"), show_dock)))))

    page.section("Style", page.picks("dock.style", [(v, words, style_picture(page, v)) for v, words in STYLES], notes=STYLE_NOTES))
    page.section("Place", page.picks("dock.position", [(v, words, place_picture(page, v)) for v, words in PLACES], columns=4))

    def by_itself():
        small = core.monitor().get_geometry().height < 600
        return "Small screens hide it behind full windows, large ones keep it in sight. Here it %s." % ("hides" if small else "stays")
    page.section("Hiding", page.picks("dock.hide", [(v, words, hiding_picture(page, v)) for v, words in HIDING], columns=4, notes={
        "auto": by_itself,
        "never": "The dock is always there. Full windows end beside it.",
        "covered": "Full windows cover the dock. Move the pointer to the edge, or tap there, to see it again.",
        "always": "The dock stays out of sight until the pointer or a finger is at the edge."}))

    def pixels(value):
        return "%d px" % value

    def percent(value):
        return "%d %%" % value
    page.section("Size and shape", ui.card(
        page.slider("dock.size", "Icon size", pixels, automatic=lambda: automatic_size(core.monitor().get_geometry().height)),
        page.slider("dock.magnify", "Magnify", lambda v: percent(v) if v else "off", "Icons grow under the pointer"),
        page.slider("dock.opacity", "Opacity", percent),
        page.slider("dock.corners", "Corners", pixels),
        page.slider("dock.gap", "Distance to the edge", pixels)))

    page.section("Programs", ui.card(
        programs(page),
        page.switch("dock.running", "Open programs too", "Programs that run but have no place of their own"),
        page.switch("dock.frames", "Logos on tiles", "Programs without an Orion icon stand on a dark tile"),
        page.switch("dock.labels", "Names", "Shown above the icon under the pointer"),
        page.segments("dock.mark", "Mark for open programs", (("line", "Line"), ("dot", "Dot"), ("none", "None")))))

    page.section("Also in the dock", ui.card(
        page.switch("dock.launcher", "Star", "Opens the launcher"),
        page.switch("dock.trash", "Wastebasket", "Otherwise it lies on the desktop"),
        page.switch("dock.keyboard", "Keyboard button", "Switches the on-screen keyboard on and off"),
        page.segments("dock.status", "Network, sound and battery", SOMETIMES, "Automatic: only while the top bar is off"),
        page.segments("dock.clock", "Clock", SOMETIMES, "Automatic: only while the top bar is off"),
        page.switch("dock.power", "Power button")))

    screens = page.bind("dock.screen", Screens(page))
    where = page.section("Screen", ui.card(page.row("The dock is on", screens)))
    where.set_no_show_all(True)
    where.get_children()[0].show()
    where.get_children()[1].show_all()
    screens.on_fill = where.set_visible
    screens.fill()

    parts = page.get_children()[1:]

    def fits():
        """What a style does not have cannot be set while it is chosen."""
        style, on = page.value("dock.style"), page.value("dock.enabled")
        for part in parts:
            part.set_sensitive(on)
        for title, without in (("Magnify", ("bar",)), ("Opacity", ("minimal",)), ("Corners", ("bar", "minimal")),
                               ("Distance to the edge", ("shelf", "bar"))):
            page.rows[title].set_sensitive(style not in without)
    page.follow(fits)
    return page
