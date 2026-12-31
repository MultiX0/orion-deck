"""The settings window: all Orion settings.

    orion settings [PAGE]          python3 -m orion_shell.settings [PAGE]

There is one window: a second start brings it to the front and opens the page it asks for. The pages are the modules in
pages/, built when they are opened for the first time. This file is what is around them: the list at the side, the
search, the frame of a page with its title and "Back to default", and the Core that the pages work with.
"""
import gc
import os
import sys
import traceback

from .core import ORION, Core, say
from . import pages, rootcall, tokens as T, ui
from .config import SCHEMA, group_of

from gi.repository import Gdk, Gio, GLib, Gtk

APP_ID = "dev.orion.Settings"
NAME = "orion-settings"
SIDE, RAIL, NARROW, LOW = 204, 56, 700, 520
WIDE = 660
OTHER_NAMES = {"keyboard": "quick", "wallpapers": "wallpaper", "bar": "topbar", "theme": "look", "boot": "start", "login": "start",
               "powerbank": "energy", "speed": "energy"}

STYLE = """
.settings .side-head { padding: 0 6px; }
.settings .side list { padding: 0; }
.settings .side row { padding: 0 10px; margin: 0 8px; min-height: 38px; }
.settings .side.rail row { padding: 0; margin: 0 7px; }
.settings .side.low row { min-height: 35px; }
.settings .side undershoot.bottom { background-image: linear-gradient(to top, rgba(15,15,18,1), rgba(15,15,18,0)); background-size: 100%% 36px; background-position: bottom; background-repeat: no-repeat; }
.settings .side entry { padding: 6px 10px; min-height: 20px; background: rgba(255,255,255,.035); }

.settings .tap .row, .settings .hit .row { transition: background %(fast)sms; }
.settings .tap:hover .row, .settings .hit:hover .row { background: rgba(255,255,255,.028); }
.settings .card > .tap .row, .settings .card > .hit .row { border-top-color: rgba(255,255,255,.05); }
.settings .card > .tap:first-child .row, .settings .card > .hit:first-child .row { border-top-color: transparent; }
.settings .card > :first-child, .settings .card > .tap:first-child .row, .settings .card > .hit:first-child .row { border-top-left-radius: 11px; border-top-right-radius: 11px; }
.settings .card > :last-child, .settings .card > .tap:last-child .row, .settings .card > .hit:last-child .row { border-bottom-left-radius: 11px; border-bottom-right-radius: 11px; }
.settings .row:disabled label, .settings .part:disabled label, .settings .card:disabled label { color: %(dim)s; }
.settings scale:disabled highlight { background: %(faint)s; }
.settings scale:disabled slider, .settings switch:disabled slider { background: %(dim)s; }
.settings scale:disabled value { color: %(dim)s; }
.settings .part:disabled .choice { opacity: .45; }
.settings .hit { padding: 0; border: none; border-radius: 0; background: transparent; }

.settings button.chip { padding: 4px 11px; min-height: 18px; border-radius: 8px; }
.settings button.chip label { color: %(muted)s; font-size: %(px13)s; }
.settings button.chip:checked { background: rgba(168,204,216,.12); border-color: rgba(160,210,230,.22); }
.settings button.chip:checked label, .settings button.chip:hover label { color: %(text)s; }
.settings button.quiet { padding: 7px 10px; }
.settings button.quiet label { color: %(muted)s; font-size: %(px13)s; }
.settings button.quiet:hover label { color: %(text)s; }
.settings button.quiet:disabled label { color: %(faint)s; }

.settings flowbox, .settings flowboxchild { padding: 0; margin: 0; }
.settings popover { background: %(raised)s; border: 1px solid rgba(255,255,255,.10); border-radius: 12px; padding: 0; }
.settings popover list row { padding: 5px 8px; border-radius: 8px; transition: background %(fast)sms; }
.settings popover list row:hover, .settings popover list row:focus { background: rgba(168,204,216,.10); }
.settings label.key { background: rgba(255,255,255,.05); border: 1px solid rgba(255,255,255,.12); border-bottom-width: 2px; border-radius: 6px; padding: 3px 8px; font-size: %(px12)s; color: %(muted)s; }
.settings .alone { background: %(card)s; border: 1px solid rgba(255,255,255,.06); border-radius: 12px; }
.settings .part { border-radius: 12px; transition: background %(medium)sms, box-shadow %(medium)sms; }
.settings .part.found { background: rgba(168,204,216,.045); box-shadow: 0 0 0 10px rgba(168,204,216,.045); }
.settings .row { transition: background %(medium)sms; }
.settings .row.found, .settings .tap.found .row { background: rgba(168,204,216,.12); }
.settings .hit.first .row { background: rgba(168,204,216,.07); }

/* where the keyboard is: GTK draws an outline only while the focus is visible, see Window._keys */
.settings button, .settings switch, .settings .choice, .settings .side row { outline: 1px solid rgba(160,210,230,.70); outline-offset: -4px; -gtk-outline-radius: 7px; }
.settings .segments button { outline-offset: -3px; -gtk-outline-radius: 6px; }
.settings switch { outline-offset: 2px; -gtk-outline-radius: 99px; }
.settings button:focus { border-color: rgba(255,255,255,.08); }
.settings button.flat:focus, .settings .hit:focus, .settings .segments button:focus { border-color: transparent; }
.settings button.primary:focus { border-color: rgba(160,210,230,.22); }
.settings .segments button:checked:focus, .settings button.chip:checked:focus { border-color: rgba(160,210,230,.22); }
.settings .choice:checked:focus { border-color: rgba(160,210,230,.55); }
"""


class Desk(Core):
    """The Core of this window. Commands can tell how they ended, and the pages share one picture of the desktop."""
    sheet = None

    def __init__(self):
        super().__init__()
        self._backdrop = None
        self.style()

    def style(self):
        size = self.config["look.size"] / 100
        values = {"text": T.TEXT, "muted": T.MUTED, "dim": T.DIM, "faint": T.FAINT, "raised": T.RAISED, "fast": T.FAST, "medium": T.MEDIUM,
                  "card": T.CARD, "px12": "%.1fpx" % (12 * size), "px13": "%.1fpx" % (13 * size)}
        provider, screen = Gtk.CssProvider(), Gdk.Screen.get_default()
        provider.load_from_data((STYLE % values).encode())
        if Desk.sheet:
            Gtk.StyleContext.remove_provider_for_screen(screen, Desk.sheet)
        Gtk.StyleContext.add_provider_for_screen(screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 11)
        Desk.sheet = provider

    @property
    def backdrop(self):
        if self._backdrop is None:
            self._backdrop = pages.Backdrop(self)
        return self._backdrop

    def orion(self, *words, done=None):
        """The command `orion`. done(worked, lines) is called at its end with what it wrote. False: it is missing."""
        if not os.access(ORION, os.X_OK):
            return False

        def ended(process, result):
            try:
                _, text, _ = process.communicate_utf8_finish(result)
            except GLib.Error as problem:
                text = problem.message
            lines = [line.strip() for line in (text or "").splitlines() if line.strip()]
            worked = process.get_if_exited() and process.get_exit_status() == 0
            if done:
                done(worked, lines)
            elif not worked:
                say(" ".join(words) + ":", *lines[-1:])
        # A session of its own: there is no terminal it could ask in, so a password is asked for in Orion's window
        launcher = Gio.SubprocessLauncher.new(Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_MERGE)
        launcher.setenv("SUDO_ASKPASS", rootcall.ASKPASS, True)
        launcher.setenv("O_WAIT", "20", True)  # a choice made a moment ago may still be on its way: seconds to wait for that
        try:
            process = launcher.spawnv(["setsid", "-w", ORION, *words])
        except GLib.Error as problem:
            say(problem.message)
            return False
        process.communicate_utf8_async(None, None, ended)
        return True

    def choose_all(self, values):
        """Several choices at once: the file is written once, and each group of them is applied once."""
        done = self.config.update(values)
        groups = {}
        for name in done:
            if group_of(name):
                groups[group_of(name)] = name
        for name in groups.values():
            self.choose(name, done[name])


class Column(Gtk.Box):
    """Content in the middle of the window that does not get wider than is good to read."""

    def __init__(self, **options):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, halign=Gtk.Align.CENTER, **options)

    def do_get_preferred_width(self):
        low, _ = Gtk.Box.do_get_preferred_width(self)
        return low, max(low, WIDE)


class Pan:
    """Scrolling with a finger. Raspberry Pi OS passes touches on as a mouse, and with a mouse GTK does not scroll: here a
    drag that begins anywhere but on a slider moves the page, and the page runs on a little after it."""

    def __init__(self, scroller):
        self.scroller, self.way = scroller, scroller.get_vadjustment()
        self.motion = ui.Motion(scroller, self.way.set_value)
        self.drag = drag = Gtk.GestureDrag.new(scroller)
        drag.set_button(1)
        drag.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        drag.connect("drag-begin", self._begin)
        drag.connect("drag-update", self._update)
        drag.connect("drag-end", self._end)
        self.active = False

    def _begin(self, drag, _x, _y):
        self.motion.stop()
        self.active, self.start, self.seen = False, self.way.get_value(), []
        event = drag.get_last_event(drag.get_current_sequence())
        below = Gtk.get_event_widget(event) if event else None
        if drag.get_current_sequence() is not None or isinstance(below, (Gtk.Range, Gtk.Entry)) or getattr(below, "drags", False):
            drag.set_state(Gtk.EventSequenceState.DENIED)  # real touch events: GTK scrolls with these by itself

    def _update(self, drag, x, y):
        if not self.active:
            if abs(y) < 10 or abs(y) < abs(x) or self.way.get_upper() <= self.way.get_page_size():
                return
            self.active = True
            self.start += y
            drag.set_state(Gtk.EventSequenceState.CLAIMED)
        self.way.set_value(self.start - y)
        now = GLib.get_monotonic_time() / 1000
        self.seen = [(t, v) for t, v in self.seen if now - t < 90] + [(now, y)]

    def _end(self, _drag, _x, _y):
        if self.active and len(self.seen) > 1:
            (t0, y0), (t1, y1) = self.seen[0], self.seen[-1]
            speed = (y1 - y0) / max(8, t1 - t0)
            if abs(speed) > .15:
                self.motion.value = self.way.get_value()
                self.motion.to(self.motion.value - speed * 260, T.SLOW * 1.6)
        self.active = False


class Sheet(Gtk.Overlay):
    """A page in its frame: title, large picture, content, "Back to default". The picture stops at the upper edge while
    the content goes on below it."""
    GAP = 14

    def __init__(self, core, name, module):
        super().__init__()
        self.core, self.name, self.module = core, name, module
        self.before, self.flash = None, 0
        self.scroller = self.room = self.back = None
        try:
            self.page = module.build(core)
        except Exception:
            traceback.print_exc()
            self.page = ui.label("This page cannot be shown right now.", "muted", wrap=True)
        stage = getattr(self.page, "stage", None)
        self.head = ui.box(True, 4, ui.label(getattr(module, "HEADING", module.TITLE), "title", wrap=True))
        about = getattr(module, "ABOUT", "")
        if about:
            self.head.pack_start(ui.label(about, "muted", wrap=True, width=80), False, False, 0)
        if getattr(module, "FILLS", False):
            self._fill()
        else:
            self._scroll(stage)
        self.show_all()

    def _fill(self):
        """The page scrolls by itself and takes the whole room."""
        column = ui.box(True, 16, self.head)
        column.pack_start(self.page, True, True, 0)
        for side, room in (("start", 24), ("end", 24), ("top", 22)):
            setattr(column.props, "margin_" + side, room)
        self.add(column)

    def _scroll(self, stage):
        column = Column(margin_start=24, margin_end=24, margin_top=22, margin_bottom=20)
        column.pack_start(self.head, False, False, 0)
        if stage:
            self.room = Gtk.Box(margin_top=self.GAP, margin_bottom=self.GAP)
            column.pack_start(self.room, False, False, 0)
        else:
            self.page.set_margin_top(20)
        column.pack_start(self.page, False, False, 0)
        if getattr(self.module, "FOOT", True) and self.module.NAMES:
            column.pack_start(self._foot(), False, False, 0)
        self.scroller = ui.scroller(column)
        self.add(self.scroller)
        self.pan = Pan(self.scroller)
        self.motion = ui.Motion(self.scroller, self.scroller.get_vadjustment().set_value)
        if stage:
            self._pin(stage)

    # the large picture

    def _pin(self, stage):
        self.stage = stage
        fade = ui.picture(self._fade, -1, self.GAP)
        holder = Column(valign=Gtk.Align.START, margin_start=24, margin_end=24)
        ground = ui.picture(lambda cr, w, h: (cr.set_source_rgb(*T.rgb(T.BG)), cr.paint()), -1, self.GAP)
        for part in (ground, stage, fade):
            holder.pack_start(part, False, False, 0)
        self.holder = holder
        for part in (stage, self.room):
            part.set_size_request(-1, 168)
        self.add_overlay(holder)
        self.set_overlay_pass_through(holder, True)
        stage.add_events(Gdk.EventMask.SCROLL_MASK | Gdk.EventMask.SMOOTH_SCROLL_MASK)
        stage.connect("scroll-event", lambda _w, event: self.scroller.event(event))
        self.scroller.get_vadjustment().connect("value-changed", self._place)
        self.room.connect("size-allocate", self._place)
        self.scroller.connect("size-allocate", self._height)

    def _fade(self, cr, w, h):
        import cairo
        shade = cairo.LinearGradient(0, 0, 0, h)
        shade.add_color_stop_rgba(0, *T.rgba(T.BG, 1))
        shade.add_color_stop_rgba(1, *T.rgba(T.BG, 0))
        cr.set_source(shade)
        cr.paint()

    def _height(self, _scroller, area):
        """A part of the window, but large enough to see something and small enough to leave room."""
        tall = getattr(self.page, "tall", False)
        high = int(max(104, min(224 if tall else 176, area.height * (.42 if tall else .30)))) // 4 * 4
        if self.stage.get_size_request()[1] != high:
            GLib.idle_add(lambda: (self.stage.set_size_request(-1, high), self.room.set_size_request(-1, high)) and False)

    def _place(self, *_):
        top = self.room.get_allocation().y - self.GAP - self.scroller.get_vadjustment().get_value()
        top = max(0, int(top))
        if self.holder.get_margin_top() != top:
            self.holder.set_margin_top(top)

    # back to the defaults

    def _foot(self):
        self.back = ui.button("Back to default", "flat quiet", ui.Sign("arrow-counterclockwise", 14, T.MUTED), self.reset)
        self.back.set_halign(Gtk.Align.START)
        self.back.set_margin_top(18)
        self.words = self.back.get_child().get_children()[1]
        self.refresh()
        return self.back

    def refresh(self):
        """The way back is only offered when there is something to go back from, or to undo."""
        if self.back:
            own = any(self.core.config[name] != SCHEMA[name].default for name in self.module.NAMES)
            if own:
                self.before = None
            self.words.set_text("Undo" if self.before else "Back to default")
            self.back.set_sensitive(bool(own or self.before))

    def reset(self):
        names, config = self.module.NAMES, self.core.config
        if hasattr(self.page, "let_go"):
            self.page.let_go()
        if self.before:
            values, self.before = self.before, None
        else:
            values = {name: SCHEMA[name].default for name in names}
            self.before = {name: config[name] for name in names if config[name] != values[name]}
        if getattr(self.page, "stage", None):
            self.page.stage.fade()
        before = self.before
        self.core.choose_all(values)
        self.changed(set(names))
        self.before = before
        self.refresh()

    def changed(self, names):
        if hasattr(self.page, "changed"):
            self.page.changed(names)
        self.refresh()

    # finding a line of the page

    def _span(self, part):
        """Between which values of the scrollbar a part of the page is in sight: (it is at the lower end, at the upper end)."""
        y = pages.depth(part, self.scroller)
        covered = self.stage.get_allocated_height() + 2 * self.GAP if self.room else 0
        return y + part.get_allocated_height() - self.scroller.get_vadjustment().get_page_size(), y - covered

    def in_sight(self, control):
        """GTK scrolls to what the keyboard is on, but it does not know that the large picture covers a part of the page, and
        that the words beside a control belong to it."""
        if self.scroller and control.is_ancestor(self.scroller):
            line = control
            while line is not self.scroller and not line.get_style_context().has_class("row"):
                line = line.get_parent()
            way, (low, high) = self.scroller.get_vadjustment(), self._span(control if line is self.scroller else line)
            way.set_value(min(max(way.get_value(), low + 12), high - 12))

    def go_to(self, title):
        """Bring a line into sight and light it up for a moment. False while it has no size yet."""
        part = getattr(self.page, "rows", {}).get(title)
        if not part or not self.scroller:
            return True
        if not part.get_mapped() or part.get_allocated_height() < 2:
            return False
        way, (low, high) = self.scroller.get_vadjustment(), self._span(part)
        self.motion.value = way.get_value()
        self.motion.to(max(0, min(high - max(16, (high - low) / 3), way.get_upper() - way.get_page_size())), T.SLOW)
        style = part.get_style_context()
        style.add_class("found")
        if self.flash:
            GLib.source_remove(self.flash)
        self.flash = GLib.timeout_add(1300, lambda: (style.remove_class("found"), setattr(self, "flash", 0)) and False)
        return True


class Search(Gtk.Overlay):
    """What the words in the search field find: lines of pages, best first. The pages do not have to be built for it."""

    def __init__(self, modules, choose):
        super().__init__()
        self.modules, self.choose, self.hits = modules, choose, []
        self.index = []
        for name, module in modules.items():
            words = getattr(module, "WORDS", "")
            lines = words if isinstance(words, dict) else {}
            page = " ".join([module.TITLE, getattr(module, "HEADING", ""), getattr(module, "ABOUT", ""),
                             words if isinstance(words, str) else "" if lines else " ".join(words)])
            self.index.append((name, None, module.TITLE, page))
            self.index += [(name, title, title, more) for title, more in lines.items()]
        self.field = Gtk.Box()
        self.list = ui.box(True, 0)
        column = Column(margin_start=24, margin_end=24, margin_top=22, margin_bottom=24)
        column.set_spacing(16)
        for part in (ui.label("Search", "title"), self.field, self.list):
            column.pack_start(part, False, False, 0)
        self.scroller = ui.scroller(column)
        self.pan = Pan(self.scroller)
        self.add(self.scroller)
        self.show_all()

    def find(self, text):
        words, rows = text.casefold().split(), []
        for order, (name, line, title, more) in enumerate(self.index):
            low, rest = title.casefold(), (more + " " + self.modules[name].TITLE).casefold()
            score = 0
            for word in words:
                rank = (6 if low.startswith(word) else 5 if " " + word in low else 3 if word in low else
                        2 if " " + word in " " + rest else 1 if len(word) > 2 and word in rest else 0)
                if not rank:
                    break
                score += rank
            else:
                rows.append((-score - (line is None), order, name, line, title))
        return [row[2:] for row in sorted(rows)][:9] if words else []

    def show(self, text):
        for child in self.list.get_children():
            child.destroy()
        self.hits = self.find(text)
        if not self.hits:
            self.list.add(ui.label("Nothing here is called that. Try another word, such as \"size\" or \"keyboard\"."
                                   if text.strip() else "Type what you want to change.", "muted", wrap=True, width=60))
        else:
            rows = []
            for name, line, title in self.hits:
                module = self.modules[name]
                control = ui.label(module.TITLE if line else "Page", "muted")
                row = ui.row(title, control)
                sign = ui.Sign(module.SIGN, 16, T.MUTED)
                row.pack_start(sign, False, False, 0)
                row.reorder_child(sign, 0)
                button = Gtk.Button()
                button.get_style_context().add_class("hit")
                button.add(row)
                button.connect("clicked", lambda _b, n=name, l=line: self.choose(n, l))
                rows.append(button)
            rows[0].get_style_context().add_class("first")
            self.list.add(ui.card(*rows))
        self.list.show_all()


class Window:
    def __init__(self, app, core):
        self.core, self.modules = core, pages.load()
        core.open = self.open
        self.sheets, self.current, self.narrow, self.form, self.waiting, self.closed = {}, None, False, None, 0, False
        self.win = ui.app_window(app, "Orion Settings", 860, 580)
        self.win.get_style_context().add_class("settings")
        self.win.set_size_request(480, 320)
        self.entry = Gtk.SearchEntry(placeholder_text="Search", width_chars=6)
        self.entry.connect("changed", self._typed)
        self.entry.connect("stop-search", lambda _e: self.entry.set_text("") or self.list.grab_focus())
        self.entry.connect("activate", lambda _e: self.search.hits and self.found(*self.search.hits[0][:2]))
        self.entry.connect("key-press-event", self._out_of_search)
        self.presses = Gtk.GestureMultiPress.new(self.win)
        self.presses.set_button(0)
        self.presses.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        self.presses.connect("pressed", lambda *_: self._keys(False))
        self.win.connect("key-press-event", self._key)
        self.win.connect("set-focus", self._focused)
        self.win.connect("size-allocate", self._resized)
        self.win.connect("delete-event", self._closing)
        core.config.watch(self._changed)
        screen = self.win.get_screen()
        eye = screen.connect("monitors-changed", lambda *_: GLib.timeout_add(500, self._changed, ()))
        self.win.connect("destroy", lambda *_: screen.disconnect(eye))
        self.build()

    # building

    def build(self):
        self.stack = Gtk.Stack(hhomogeneous=False, vhomogeneous=False, transition_duration=T.FAST)
        self.search = Search(self.modules, self.found)
        self.stack.add_named(self.search, "search")
        self.body = ui.box()
        self.body.pack_start(self._side(), False, False, 0)
        self.body.pack_start(self.stack, True, True, 0)
        self.win.add(self.body)
        self.sheets, self.form = {}, None
        if self.win.get_mapped():
            self._adapt(self.win.get_allocated_width(), self.win.get_allocated_height())
        else:
            self._adapt(860, 580)
        self.body.show_all()

    def _side(self):
        self.star = ui.star_mark(24)
        self.name = ui.label("Orion", "headline")
        self.beside = Gtk.Box()
        self.head = ui.box(False, 10, self.star, self.name, cls="side-head")
        self.head.pack_start(self.beside, True, True, 0)
        self.field = Gtk.Box()
        self.finder = ui.button(cls="flat round", icon=ui.Sign("search", 17, T.MUTED), on_click=self.ask, tip="Search")
        self.top = ui.box(True, 12, self.head, self.field, self.finder)
        self.list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.BROWSE)
        self.titles, self.lines = [], {}
        for name, module in self.modules.items():
            sign, words = ui.Sign(module.SIGN, 17, T.MUTED), ui.label(module.TITLE)
            row = Gtk.ListBoxRow()
            row.name = name
            row.add(ui.box(False, 12, sign, words))
            row.get_accessible().set_name(module.TITLE)
            row.connect("state-flags-changed", lambda r, _f, s=sign: s.show_sign(colour=T.TEXT if r.get_state_flags() & (
                Gtk.StateFlags.SELECTED | Gtk.StateFlags.PRELIGHT) else T.MUTED))
            self.list.add(row)
            self.titles.append(words)
            self.lines[name] = row
        self.list.connect("row-selected", lambda _l, row: row and self.open(row.name))
        self.list.connect("key-press-event", self._out_of_list)
        self.side = ui.box(True, 0, self.top, cls="side")
        self.way = ui.scroller(self.list)
        self.side.pack_start(self.way, True, True, 0)
        return self.side

    def _form(self, width, high):
        """(only signs, all lines closer together) for a window of this size."""
        size = self.core.config["look.size"] / 100
        return width < NARROW * size, high < LOW * size

    def _adapt(self, width, high):
        """A narrow window gets a list of signs only, and in a low one all pages are in sight, too."""
        form = self._form(width, high)
        if form == self.form:
            return False
        self.form = narrow, low = form
        self.narrow = narrow
        self.side.set_size_request(RAIL if narrow else round(SIDE * self.core.config["look.size"] / 100), -1)
        for parts, there in ((self.titles, not narrow), ((self.name, self.field), not narrow and not low), ((self.beside,), low and not narrow),
                             ((self.head,), not (narrow and low)), ((self.finder,), narrow)):
            for part in parts:
                part.set_no_show_all(not there)
                part.show_all() if there else part.hide()
        style = self.side.get_style_context()
        for name, there in (("rail", narrow), ("low", low)):
            style.add_class(name) if there else style.remove_class(name)
        self.head.set_halign(Gtk.Align.CENTER if narrow else Gtk.Align.FILL)
        self.top.set_border_width(8 if narrow or low else 10)
        for row in self.lines.values():
            row.get_child().set_halign(Gtk.Align.CENTER if narrow else Gtk.Align.FILL)
            row.set_tooltip_text(self.modules[row.name].TITLE if narrow else None)
        old = self.entry.get_parent()
        if old:
            old.remove(self.entry)
        (self.search.field if narrow else self.beside if low else self.field).pack_start(self.entry, True, True, 0)
        self.entry.show()
        return False

    def _resized(self, _window, area):
        if not self.waiting and self.form != self._form(area.width, area.height):
            def later():
                self.waiting = 0
                return self._adapt(self.win.get_allocated_width(), self.win.get_allocated_height())
            self.waiting = GLib.idle_add(later, priority=GLib.PRIORITY_HIGH_IDLE)

    def _in_sight(self, row):
        """In a very small window the list scrolls: the chosen line is always in sight."""
        if not self.closed and row.get_mapped():
            area = row.get_allocation()
            self.way.get_vadjustment().clamp_page(area.y, area.y + area.height)
        return False

    # pages

    def open(self, name, line=None):
        name = OTHER_NAMES.get(name, name)
        if name not in self.modules:
            return
        if name not in self.sheets:
            self.sheets[name] = Sheet(self.core, name, self.modules[name])
            self.stack.add_named(self.sheets[name], name)
        self.current = name
        if self.entry.get_text():
            self.entry.set_text("")
        self.stack.set_transition_type(Gtk.StackTransitionType.NONE if ui.Motion.reduced else Gtk.StackTransitionType.CROSSFADE)
        self.stack.set_visible_child_name(name)
        self.list.select_row(self.lines[name])
        GLib.timeout_add(60, self._in_sight, self.lines[name])
        if line:
            self.tries = 40
            GLib.timeout_add(30, self._show_line, name, line)

    def _show_line(self, name, line):
        """A new page first has to get its size, and that takes longer on a small computer."""
        self.tries -= 1
        return not self.closed and self.current == name and self.tries > 0 and not self.sheets[name].go_to(line)

    def _changed(self, names):
        """Something was chosen, here or elsewhere."""
        if self.closed:
            return
        if any(name.startswith("look.") for name in names):
            self.core.look()
        if "wallpaper.file" in names and self.core._backdrop:
            self.core.backdrop.load()
        if "look.size" in names:
            self._restyle()
        for sheet in self.sheets.values():
            sheet.changed(names)

    def _restyle(self):
        """Another size of everything: the window is built again around the same page, at the same place."""
        self.core.style()
        self._let_go()
        name, sheet = self.current, self.sheets.get(self.current)
        place = sheet.scroller.get_vadjustment().get_value() if sheet and sheet.scroller else 0
        self.entry.get_parent().remove(self.entry)
        self.body.destroy()
        self.build()
        self.open(name)
        if place:
            way = self.sheets[name].scroller.get_vadjustment()
            GLib.timeout_add(60, way.set_value, place)

    # search

    def ask(self):
        """Start a search."""
        if self.narrow:
            self.stack.set_visible_child_name("search")
            self.search.show("")
        self.entry.grab_focus()

    def _typed(self, _entry):
        text = self.entry.get_text()
        if text.strip():
            self.search.show(text)
            self.stack.set_visible_child_name("search")
        elif self.current and not (self.narrow and self.entry.has_focus()):
            self.stack.set_visible_child_name(self.current)

    def found(self, name, line):
        self.open(name, line)
        self.lines[name].grab_focus()

    def _out_of_search(self, _entry, event):
        """From the field to what it found."""
        if event.keyval in (Gdk.KEY_Down, Gdk.KEY_Tab) and self.search.hits and self.stack.get_visible_child() is self.search:
            return self.search.list.child_focus(Gtk.DirectionType.TAB_FORWARD)
        return False

    # keys and closing

    def _keys(self, used):
        """Where the keyboard is shows while the keys are used, and not after a press. Raspberry Pi OS has a GTK that would
        hide it again with the next drawing, unless this setting says always."""
        Gtk.Settings.get_default().props.gtk_visible_focus = Gtk.PolicyType.ALWAYS if used else Gtk.PolicyType.AUTOMATIC
        if self.win.get_focus_visible() != used:
            self.win.set_focus_visible(used)
            self.win.queue_draw()

    def _focused(self, _window, control):
        sheet = self.stack.get_visible_child()
        if control and self.win.get_focus_visible() and isinstance(sheet, Sheet):
            sheet.in_sight(control)

    def _out_of_list(self, _list, event):
        """GTK would walk through all the pages with the Tab key. Here it leaves the list, like Return and the right arrow."""
        if event.keyval in (Gdk.KEY_Tab, Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_Right):
            return self.stack.get_visible_child().child_focus(Gtk.DirectionType.TAB_FORWARD)
        if event.keyval == Gdk.KEY_ISO_Left_Tab:
            (self.finder if self.narrow else self.entry).grab_focus()
            return True
        return False

    def _key(self, _window, event):
        self._keys(True)
        control = event.state & Gdk.ModifierType.CONTROL_MASK
        if control and event.keyval in (Gdk.KEY_f, Gdk.KEY_F):
            self.ask()
            return True
        if control and event.keyval in (Gdk.KEY_w, Gdk.KEY_q, Gdk.KEY_W, Gdk.KEY_Q):
            self.win.close()
            return True
        if event.keyval == Gdk.KEY_Escape and self.stack.get_visible_child_name() == "search":
            self.entry.set_text("")
            self.stack.set_visible_child_name(self.current)
            self.lines[self.current].grab_focus()
            return True
        letter = chr(Gdk.keyval_to_unicode(event.keyval))
        typing = isinstance(self.win.get_focus(), Gtk.Entry)
        if letter > " " and letter.isprintable() and not typing and not event.state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.MOD1_MASK):
            self.ask()
            self.entry.set_text(letter)
            self.entry.set_position(-1)
            return True
        return False

    def _let_go(self):
        """The pages are about to end: what their sliders still hold is stored."""
        for sheet in self.sheets.values():
            if hasattr(sheet.page, "let_go"):
                sheet.page.let_go()

    def _closing(self, *_):
        self.closed = True
        self._let_go()
        self.core.flush()
        return False


def to_front(window):
    """Bring a window before the others. On Wayland it may not do that by itself, but the list of windows can do it."""
    window.present_with_time(Gtk.get_current_event_time() or Gdk.CURRENT_TIME)

    def ask():
        from . import layer
        if window.get_mapped() and not window.is_active() and layer.is_wayland():
            from .toplevels import Toplevels

            def told(kind, _window, _fields):
                if kind == "ready":
                    for one in desk.windows:
                        if one.app_id == NAME:
                            one.activate()
            desk = Toplevels(told)
            desk.attach()
            GLib.timeout_add(1500, lambda: desk.detach() and False)
        return False
    GLib.timeout_add(120, ask)


def tidy_here():
    """Python clears away what is left over in whichever thread is busy, and GTK crashes when a widget ends in any but this one. So
    this process does it by itself, now and then."""
    gc.freeze()
    gc.disable()
    GLib.timeout_add_seconds(10, _tidy)


def _tidy():
    if gc.get_count()[0] > 1000:
        gc.collect()
    return True


class Settings(Gtk.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self.window = None

    def do_startup(self):
        Gtk.Application.do_startup(self)
        tidy_here()

    def do_command_line(self, line):
        wanted = [word.lower() for word in line.get_arguments()[1:]]
        known = next((OTHER_NAMES.get(word, word) for word in wanted if OTHER_NAMES.get(word, word) in pages.ORDER), None)
        if not self.window or self.window.closed:
            self.window = Window(self, Desk())
            self.window.open(known or "look")
            self.window.lines[self.window.current].grab_focus()
            self.window.win.present()
        else:
            if known:
                self.window.open(known)
            to_front(self.window.win)
        if wanted and not known:
            say("there is no page %s, the pages are:" % " ".join(wanted), *self.window.modules)
        return 0


def main():
    GLib.set_prgname(NAME)  # Wayland takes the class from here
    Gdk.set_program_class(NAME)  # and X11 from here
    GLib.set_application_name("Orion Settings")
    if not Gtk.init_check(None)[0]:
        say("the settings need a screen")
        return 4
    return Settings().run(sys.argv)


if __name__ == "__main__":
    sys.exit(main())
