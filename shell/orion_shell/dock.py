"""The Orion dock: which programs and signs it holds and what a click does. How it looks and moves is dock_view.py."""
import os

from gi.repository import Gdk, Gio, GLib, Gtk

from . import gtk_cairo, layer, tokens as T, ui
from .apps import short_id
from .core import say
from .dock_view import DockView, Item
from .keyboard import Keyboard

STAR, KEYS, QUICK, CLOCK, POWER, TRASH = "orion:star", "orion:keyboard", "orion:quick", "orion:clock", "orion:power", "orion:trash"
KEYBOARD_WORDS = (("off", "Off"), ("tap", "Automatic, with every text field"), ("button", "Only with this button"))


def automatic_size(height):
    """Icons that suit the screen: 36 px on the 480 lines of a small display, 48 on 800, 58 on 1080, at most 88."""
    return int(min(88, 36 + max(0, height - 480) * 3 / 80)) // 2 * 2


class Signs:
    """The things at the end of the dock that draw themselves: keyboard button, quick settings, clock, power."""

    def __init__(self, dock):
        self.dock = dock

    # sizes follow the thickness of the dock
    def _unit(self, view):
        return max(16, min(26, round(view.thick * 0.30)))

    def button_length(self, view):
        return max(38, round(view.thick * 0.62))

    def quick_length(self, view):
        unit, count = self._unit(view), len(self.dock.signs())
        return max(self.button_length(view), count * unit + (count - 1) * round(unit * 0.55) + round(unit * 1.2))

    def clock_length(self, view):
        if not view.flat:
            return round(view.thick * 0.72)
        return max(layout.get_pixel_size()[0] for layout in self._clock(view)) + 20

    def _wash(self, cr, x, y, w, h, hovered, on=False):
        """The quiet plate behind a sign under the pointer, or of something that is switched on."""
        if not hovered and not on:
            return
        view = self.dock.view
        deep = round(view.thick * 0.66) // 2 * 2
        if view.flat:
            x, y, w, h = x + 2, y + (h - deep) / 2, w - 4, deep
        else:
            x, y, w, h = x + (w - deep) / 2, y + 2, deep, h - 4
        ui.rounded(cr, round(x) + .5, round(y) + .5, round(w) - 1, round(h) - 1, T.R_BUTTON)
        cr.set_source_rgba(*(T.rgba(T.ACCENT, .17 if hovered else .12) if on else (1, 1, 1, .055)))
        cr.fill_preserve()
        cr.set_source_rgba(*((160 / 255, 210 / 255, 230 / 255, .32) if on else (1, 1, 1, .08)))
        cr.set_line_width(1)
        cr.stroke()

    def _sign(self, cr, name, x, y, size, colour):
        scale = self.dock.view.get_scale_factor()
        surface = ui.sign_surface(name, size, scale, colour)
        cr.set_source_surface(surface, round((x - size / 2) * scale) / scale, round((y - size / 2) * scale) / scale)
        cr.paint()

    def paint_keyboard(self, cr, x, y, w, h, hovered):
        on = self.dock.keyboard_on
        self._wash(cr, x, y, w, h, hovered, on)
        self._sign(cr, "keyboard-fill" if on else "keyboard", x + w / 2, y + h / 2, self._unit(self.dock.view) + 2,
                   T.TEXT if on or hovered else T.MUTED)

    def paint_quick(self, cr, x, y, w, h, hovered):
        view = self.dock.view
        self._wash(cr, x, y, w, h, hovered)
        unit, names = self._unit(view), self.dock.signs()
        step = unit + round(unit * 0.55)
        first = -(len(names) - 1) * step / 2
        for n, name in enumerate(names):
            way = first + n * step
            self._sign(cr, name, x + w / 2 + (way if view.flat else 0), y + h / 2 + (0 if view.flat else way), unit, T.TEXT)

    def paint_power(self, cr, x, y, w, h, hovered):
        self._wash(cr, x, y, w, h, hovered)
        self._sign(cr, "power", x + w / 2, y + h / 2, self._unit(self.dock.view), T.TEXT if hovered else T.MUTED)

    def _clock(self, view):
        now = GLib.DateTime.new_now_local()
        config = self.dock.shell.config
        hours = "%H:%M" if config["clock.hours"] == "24" else "%-I:%M"
        size = max(13, min(20, round(view.thick * 0.235)))
        rows = [ui.layout(now.format(hours), size, T.MONO, 500)]
        if config["clock.date"] and view.thick >= 46:
            rows.append(ui.layout(now.format("%-d %b"), max(10, round(size * 0.74)), T.SANS))
        return rows

    def paint_clock(self, cr, x, y, w, h, hovered):
        self._wash(cr, x, y, w, h, hovered)
        rows = self._clock(self.dock.view)
        sizes = [row.get_pixel_size() for row in rows]
        at = y + (h - sum(high for _, high in sizes)) / 2
        for row, (wide, high), colour in zip(rows, sizes, (T.TEXT, T.MUTED)):
            cr.set_source_rgba(*T.rgba(colour))
            gtk_cairo.text(cr, row, round(x + (w - wide) / 2), round(at))
            at += high


class Dock:
    def __init__(self, shell):
        self.shell, self.view = shell, None
        self.painter = Signs(self)
        self.groups, self.waiting, self.timer, self.stay, self.minute = {}, 0, 0, 0, 0
        self.keyboard_on, self.keyboard_open, self.trash_full = False, False, False
        self.keyboard = self._keyboard()
        self.trash = Gio.File.new_for_path(os.path.join(GLib.get_user_data_dir(), "Trash", "files"))
        self.trash_monitor = None
        if layer.is_wayland():
            from .toplevels import Toplevels
        else:
            from .toplevels_x11 import Toplevels
        self.windows = Toplevels(self._window_event)
        self.windows.attach()
        Gdk.Screen.get_default().connect("monitors-changed", lambda *_: GLib.timeout_add(400, self._screens) and None)
        self.build()

    def _keyboard(self):
        try:
            return Keyboard(self._keyboard_changed)
        except GLib.Error as problem:
            say("on-screen keyboard:", problem.message)
            return None

    # building

    def style(self):
        config = self.shell.config
        height = self.shell.monitor().get_geometry().height
        size = config["dock.size"] or automatic_size(height)
        gap = config["dock.gap"]
        if height < 600 and "dock.gap" not in config.own:
            gap = 6
        pad = max(5, round(size / 6))
        return dict(shape=config["dock.style"], icon=size, pad=pad, gap=max(4, round(size / 6)), float=gap, islands=max(8, gap),
                    radius=min(config["dock.corners"], (size + 2 * pad) // 2), zoom=1 + config["dock.magnify"] / 100,
                    opacity=config["dock.opacity"] / 100, mark=config["dock.mark"], labels=config["dock.labels"])

    def build(self):
        """A new window for the dock: at the start, and when its edge or its monitor changes."""
        config = self.shell.config
        if self.view:
            self.view.destroy()
        self.view = None
        if not config["dock.enabled"]:
            return
        seat = Gdk.Display.get_default().get_default_seat()
        finger = bool(seat and seat.get_capabilities() & Gdk.SeatCapabilities.TOUCH)
        screen = config["dock.screen"]
        self.edge = config["dock.position"]
        view = self.view = DockView(self.edge, self.style(), 8 if finger else 3, "" if screen == "first" else screen)
        view.on_click, view.on_menu, view.on_order, view.on_remove = self.click, self.menu, self.order, lambda key: self.pin(key, False)
        view.on_inside, view.on_edge, view.on_size, view.on_scroll = self._inside, self._touched, self.reserve, self.scroll
        view.show()
        self.reserve()
        self._watch_trash()
        self.rebuild(animate=False)
        self.update_hiding()
        self._tick()

    def changed(self, names):
        if names & {"dock.enabled", "dock.position", "dock.screen"}:
            return self.build()
        if not self.view:
            return None
        if any(n.startswith("dock.") for n in names):
            self.view.restyle(**self.style())
            self._watch_trash()
            self.rebuild()
            self.reserve()
            self.update_hiding()
        elif any(n.startswith(("clock.", "topbar.", "look.")) for n in names):
            self.view.restyle(**self.style())
            self.rebuild()
        return None

    def _screens(self):
        if self.view:
            self.view.restyle(**self.style())
            self.reserve()
            self.update_hiding()
        return False

    def way_of_hiding(self):
        way = self.shell.config["dock.hide"]
        if way == "auto":
            return "covered" if self.shell.monitor().get_geometry().height < 600 else "never"
        return way

    def reserve(self):
        """Room for the dock, so that new windows end above it. A maximised window gets all of the screen where the dock hides."""
        if self.view:
            way = self.way_of_hiding()
            room = way == "never" or way == "covered" and not self._in_the_way()
            self.view.layer.reserve(self.view.reserved() if room else 0)

    def shows(self, name):
        """Signs and clock: "auto" = only while the bar at the top, which has them too, is switched off."""
        value = self.shell.config[name]
        return value == "on" or value == "auto" and not self.shell.config["topbar.enabled"]

    def signs(self):
        """The signs in the quick settings button."""
        if not self.shows("dock.status"):
            return ["sliders"]
        return self.shell.status_signs() or ["sliders"]

    # items

    def key(self, window):
        app = self.shell.apps.match(window.app_id, window.title)
        return short_id(app) if app else "window:" + window.app_id

    def rebuild(self, animate=True):
        if not self.view:
            return
        shell, config = self.shell, self.shell.config
        groups = {}
        for window in self.windows.windows:
            if window.parent is None:
                groups.setdefault(self.key(window), []).append(window)
        self.groups = groups
        items, shown = [], []
        if config["dock.launcher"]:
            items.append(Item(STAR, "Apps", lambda size, scale: shell.icons.named("start-here", size, scale), group=0))
        for name in shell.apps.pinned(config):
            app = shell.apps.by_id(name)
            if app and short_id(app) not in shown:
                shown.append(short_id(app))
                items.append(Item(short_id(app), app.get_display_name(), self._picture(app), movable=True))
        others = [key for key in groups if key not in shown] if config["dock.running"] else []
        if others and shown:
            items.append(Item("line:running"))
        for key in others:
            app = None if key.startswith("window:") else shell.apps.by_id(key)
            first = groups[key][0]
            items.append(Item(key, app.get_display_name() if app else first.app_id or first.title, self._picture(app, first.app_id)))
        if config["dock.trash"]:
            name = "user-trash-full" if self.trash_full else "user-trash"
            items.append(Item(TRASH + name, "Wastebasket", lambda size, scale: shell.icons.named(name, size, scale)))
        signs = self._sign_items()
        if signs and config["dock.style"] not in ("bar", "islands"):
            items.append(Item("line:signs"))
        for item in items:
            mine = groups.get(item.key, ())
            item.windows, item.active = len(mine), any(w.activated for w in mine)
        self.view.set_items(items + signs, animate)

    def _picture(self, app, app_id=""):
        return lambda size, scale: self.shell.icons.app(app, size, scale, app_id, self.shell.config["dock.frames"])

    def _sign_items(self):
        config, painter, items = self.shell.config, self.painter, []
        if config["dock.keyboard"] and self.keyboard:
            items.append(Item(KEYS, "On-screen keyboard: " + ("on" if self.keyboard_on else "off"), group=2,
                              paint=painter.paint_keyboard, measure=painter.button_length))
        items.append(Item(QUICK, "Quick settings", group=2, paint=painter.paint_quick, measure=painter.quick_length))
        if self.shows("dock.clock"):
            items.append(Item(CLOCK, GLib.DateTime.new_now_local().format("%A, %-d %B"), group=2,
                              paint=painter.paint_clock, measure=painter.clock_length))
        if config["dock.power"]:
            items.append(Item(POWER, "Power", group=2, paint=painter.paint_power, measure=painter.button_length))
        return items

    def refresh_signs(self):
        """Network, sound or battery changed: other signs, maybe another width."""
        if self.view:
            self.view._fit()
            self.view.changed()

    def _keyboard_changed(self, is_on, is_open):
        different, self.keyboard_on, self.keyboard_open = is_on != self.keyboard_on, is_on, is_open
        if self.view and different:
            self.rebuild()
        self.update_hiding()

    def _tick(self):
        """The clock: wakes up once a minute, right after it began."""
        if self.minute:
            GLib.source_remove(self.minute)
        self.minute = 0
        if self.view and self.shows("dock.clock"):
            self.view.changed()
        now = GLib.DateTime.new_now_local()
        self.minute = GLib.timeout_add(int((60 - now.get_seconds()) * 1000) + 40, self._minute)

    def _minute(self):
        self.minute = 0
        self._tick()
        return False

    # the wastebasket

    def _watch_trash(self):
        wanted = self.shell.config["dock.trash"]
        if wanted and not self.trash_monitor and os.path.isdir(self.trash.get_path()):
            try:
                self.trash_monitor = self.trash.monitor_directory(Gio.FileMonitorFlags.NONE, None)
                self.trash_monitor.connect("changed", lambda *_: self._look_at_trash())
            except GLib.Error:
                pass
        elif not wanted and self.trash_monitor:
            self.trash_monitor.cancel()
            self.trash_monitor = None
        self._look_at_trash(False)

    def _look_at_trash(self, show=True):
        try:
            with os.scandir(self.trash.get_path()) as entries:
                full = next(entries, None) is not None
        except OSError:
            full = False
        if full != self.trash_full:
            self.trash_full = full
            if show:
                self.rebuild(animate=False)

    def _empty_trash(self):
        ask = Gtk.MessageDialog(message_type=Gtk.MessageType.QUESTION, text="Empty the wastebasket?",
                                secondary_text="Everything in it is deleted for good.")
        ask.add_button("Keep", Gtk.ResponseType.CANCEL)
        ask.add_button("Empty", Gtk.ResponseType.OK).get_style_context().add_class("destructive-action")
        ask.connect("response", lambda box, answer: (box.destroy(), answer == Gtk.ResponseType.OK and self.shell.run("gio", "trash", "--empty")))
        ask.show()

    # windows

    def _window_event(self, kind, _window, fields):
        if kind == "changed" and fields <= {"title"}:
            return
        if not self.waiting:
            self.waiting = GLib.idle_add(self._windows_changed)

    def _windows_changed(self):
        self.waiting = 0
        if self.shell.config["dock.trash"] and not self.trash_monitor:
            self._watch_trash()
        self.rebuild()
        self.update_hiding()
        return False

    # what a click does

    def click(self, item, event):
        key, button = item.key, event.button
        if key == STAR:
            return self.shell.call("menu")
        if key == QUICK or key == CLOCK:
            return self.shell.call("quick")
        if key == POWER:
            return self.shell.call("power")
        if key == KEYS:
            return self.keyboard.press()
        if key.startswith(TRASH):
            return self.shell.run("gio", "open", "trash:///")
        mine = self.groups.get(key, [])
        app = None if key.startswith("window:") else self.shell.apps.by_id(key)
        if mine and button == 1:
            active = [w for w in mine if w.activated]
            if not active:
                mine[-1].activate()
            elif len(mine) == 1:
                mine[0].minimize()
            else:
                mine[(mine.index(active[0]) + 1) % len(mine)].activate()
        elif app:
            self.launch(app, event.time)
        return None

    def scroll(self, item, turn):
        if item.key == QUICK:
            self.shell.call("volume", ["down" if turn > 0 else "up"])

    def launch(self, app, time, action=None):
        try:
            self.shell.apps.launch(app, action=action, time=time)
        except GLib.Error as problem:
            say("cannot start %s: %s" % (short_id(app), problem.message))
            return
        if self.view and not self.groups.get(short_id(app)):
            self.view.pulse(short_id(app))

    def order(self, keys):
        self.shell.config.set("dock.pinned", keys)
        self.rebuild()

    def pin(self, name, on):
        self.shell.apps.pin(self.shell.config, name, on)
        self.rebuild()

    # menus

    def menu(self, item, event):
        rows, now, key = [], event.get_time(), item.key
        if key == KEYS:
            mode = self.keyboard.mode()
            for value, words in KEYBOARD_WORDS:
                rows.append((words, lambda v=value: self.shell.orion("keyboard", v), value == mode))
        elif key in (STAR, QUICK, CLOCK, POWER):
            rows = [("Dock settings", lambda: self.shell.orion("settings", "dock"), None),
                    ("Wallpapers", lambda: self.shell.orion("wallpapers"), None),
                    ("All settings", lambda: self.shell.orion("settings"), None)]
        elif key.startswith(TRASH):
            rows = [("Open", lambda: self.shell.run("gio", "open", "trash:///"), None)]
            if self.trash_full:
                rows += [("Empty the wastebasket", self._empty_trash, None)]
        else:
            rows = self._program_rows(item, now)
        if rows:
            self._show_menu(item, event, rows)

    def _program_rows(self, item, now):
        mine = self.groups.get(item.key, [])
        app = None if item.key.startswith("window:") else self.shell.apps.by_id(item.key)
        rows = [((w.title or item.label), w.activate, bool(w.activated)) for w in mine] if len(mine) > 1 else []
        if app:
            if rows:
                rows.append(None)
            rows.append(("New window" if mine else "Open", lambda: self.launch(app, now), None))
            for action in app.list_actions():
                rows.append((app.get_action_name(action), lambda a=action: self.launch(app, now, a), None))
            name = short_id(app)
            kept = name in self.shell.apps.pinned(self.shell.config)
            rows += [None, ("Remove from the dock" if kept else "Keep in the dock", lambda: self.pin(name, not kept), None)]
        if mine:
            rows.append(("Close" if len(mine) == 1 else "Close all", lambda: [w.close() for w in mine], None))
        return rows

    def _show_menu(self, item, event, rows):
        menu = Gtk.Menu()
        for row in rows:
            if row is None:
                menu.append(Gtk.SeparatorMenuItem())
                continue
            words, call, chosen = row
            if chosen is None:
                entry = Gtk.MenuItem(label=words)
            else:
                entry = Gtk.CheckMenuItem(label=words, active=chosen, draw_as_radio=True)
            entry.get_child().set_ellipsize(3)
            entry.get_child().set_max_width_chars(36)
            entry.connect("activate", lambda _e, c=call: c())
            menu.append(entry)
        menu.attach_to_widget(self.view)
        menu.show_all()
        self.view.menu_opened(menu)
        near, far = {"bottom": (Gdk.Gravity.NORTH, Gdk.Gravity.SOUTH), "top": (Gdk.Gravity.SOUTH, Gdk.Gravity.NORTH),
                     "left": (Gdk.Gravity.EAST, Gdk.Gravity.WEST), "right": (Gdk.Gravity.WEST, Gdk.Gravity.EAST)}[self.edge]
        menu.popup_at_rect(self.view.get_window(), self.view.item_rect(item), near, far, event)

    # hiding

    def _in_the_way(self):
        way = self.way_of_hiding()
        if way != "covered":
            return way == "always"
        if self.keyboard_open:
            return True
        window = self.view.get_window()
        here = layer.monitor_name(self.view.get_display().get_monitor_at_window(window)) if window else None
        return any((w.maximized or w.fullscreen) and not w.minimized and (not here or not w.outputs or here in w.outputs)
                   for w in self.windows.windows)

    def update_hiding(self, delay=350):
        if not self.view:
            return
        busy = self.view.inside or self.view.menu_open or self.view.dragged or self.shell.card_open()
        hide = self._in_the_way() and not busy
        self.reserve()
        self._hide_later(hide, max(delay, self.stay - GLib.get_monotonic_time() // 1000) if hide else delay)

    def _inside(self, inside):
        self.update_hiding(350 if not inside else 110)

    def _touched(self):
        """The edge was tapped. A finger does not hover, so the dock stays long enough for the next tap."""
        self.stay = GLib.get_monotonic_time() // 1000 + 3000
        self._hide_later(False, 0)

    def _hide_later(self, hidden, delay):
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0
        if bool(self.view.hiding.target) != hidden:
            self.timer = GLib.timeout_add(delay, self._hide_now, hidden)

    def _hide_now(self, hidden):
        self.timer = 0
        if self.view:
            self.view.set_hidden(hidden)
        return False

    # where a card opens

    def place_of(self, what):
        """{"edge", "along", "gap"} beside the star or the quick settings, or None when the dock is not there."""
        if not self.view or not self.view.get_mapped():
            return None
        key = STAR if what == "menu" else QUICK
        for item, start, end in self.view.places()[0]:
            if item.key == key:
                config, view = self.shell.config, self.view
                bar = self.shell.bar_height() if config["topbar.enabled"] else 0
                beside = bar if config["topbar.position"] == self.edge else 0
                above = bar if not view.flat and config["topbar.position"] == "top" else 0
                return {"edge": self.edge, "along": (start + end) / 2 + above, "gap": view.reserved(8) + beside}
        return None
