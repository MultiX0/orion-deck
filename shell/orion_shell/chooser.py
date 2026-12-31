"""The wallpaper chooser: Orion's pictures and the person's own in one grid. A click puts a picture on the desktop.

    orion wallpapers            its own window            python3 -m orion_shell.chooser
    Chooser(core)               the same as a page of the settings window, see pages/wallpaper.py

The first click shows a picture, another click on the same one, Esc or closing the window keeps it, "Back" returns to the
one from before. Nothing here waits: small pictures come from a helper process, setting and fetching run in threads.
"""
import collections
import gc
import json
import os
import select
import subprocess
import sys
import threading
import time

from .settings import Desk, Pan
from .core import say
from . import gtk_cairo, tokens as T, ui, wallpapers
from .config import SCHEMA, Config
from .pages import Page
from .wallpapers import Stopped, Trouble, megabytes

import cairo
from gi.repository import Gdk, Gio, GLib, Gtk, Pango

APP_ID = "dev.orion.Wallpapers"
IDEAL, RATIO = 300, .6
GAP, BELOW = 20, 18
RING = 4
SIZES = (("4k", "4K"), ("deck", "Deck 800\u00d7480"))
MODES = (("fill", "Fill"), ("fit", "Fit"), ("stretch", "Stretch"), ("center", "Center"), ("tile", "Tile"))
CHANGES = (("never", "Never"), ("login", "At login"), ("hourly", "Every hour"), ("daily", "Every day"))


class Errand:
    """One thing at a time beside the window, then done(result, trouble). Of what is asked for meanwhile only the newest counts."""

    def __init__(self, done):
        self.done, self.next, self.thread = done, None, None

    def do(self, work):
        self.next = work
        if not self.thread:
            self._start()

    def _start(self):
        work, self.next = self.next, None

        def run():
            GLib.idle_add(self._ended, *self._try(work))
        self.thread = threading.Thread(target=run, daemon=True)
        self.thread.start()

    @staticmethod
    def _try(work):
        try:
            return work(), ""
        except Trouble as trouble:
            return None, str(trouble)
        except Exception as problem:
            say("wallpapers: %r" % problem)
            return None, "That did not work."

    def _ended(self, result, trouble):
        self.thread = None
        if self.next:
            self._start()
        elif self.done:
            self.done(result, trouble)
        return False

    def finish(self):
        """The window is about to go: wait for what has begun, and do what was asked for last."""
        if self.thread:
            self.thread.join(10)
        if self.next:
            self._try(self.next)
            self.next = None


class Thumbs:
    """Small pictures, each in exactly the size it has on the screen. A helper process makes them one after the other: a giant
    or a broken file costs the helper at most, never the window."""
    KEEP, PATIENCE, REST = 120, 40, 30  # surfaces in memory; seconds for one picture; seconds until the helper goes

    def __init__(self, arrived):
        self.arrived, self.over = arrived, False
        self.kept, self.sizes = collections.OrderedDict(), {}
        self.queue, self.making, self.helper = [], None, None
        self.since, self.dropped = 0, None
        self.bell = threading.Condition()
        self.thread = threading.Thread(target=self._work, daemon=True)
        self.thread.start()

    @staticmethod
    def key(picture):
        return picture.path, picture.stamp

    def get(self, picture):
        """The surface, or None while it is made. After the window has changed its size it is the old one for a moment."""
        key = self.key(picture)
        if key in self.kept:
            self.kept.move_to_end(key)
        return self.kept.get(key)

    def size(self, picture):
        """(width, height) of the file itself, None while nobody has looked."""
        return self.sizes.get(self.key(picture))

    def broken(self, picture):
        return self.size(picture) == (0, 0)

    def want(self, jobs):
        """[(picture, wide, high)] in pixels, the most urgent first. It replaces what was wanted before."""
        def missing(picture, wide, high):
            surface = self.kept.get(self.key(picture))
            return not (surface and (surface.get_width(), surface.get_height()) == (wide, high)) and not self.broken(picture)
        with self.bell:
            wanted = [(self.key(picture), wide, high) for picture, wide, high in jobs]
            self.queue = [job for job, name in zip(jobs, wanted) if missing(*job) and name != self.making]
            if self.queue and self.making and self.making not in wanted and time.monotonic() - self.since > 1:
                self.dropped = self.making
                self._stop_helper()
            self.bell.notify()

    def close(self):
        with self.bell:
            self.over = True
            self.bell.notify()
        self.kept.clear()
        self._stop_helper()

    def _stop_helper(self):
        helper = self.helper
        if helper:
            helper.kill()

    def _work(self):
        while True:
            with self.bell:
                self.making = None
                while not self.queue and not self.over:
                    if not self.bell.wait(self.REST):
                        self._send_home()
                if self.over:
                    break
                job = self.queue.pop(0)
                self.making, self.since, self.dropped = (self.key(job[0]), *job[1:]), time.monotonic(), None
            GLib.idle_add(self._has_come, job, *self._ask(*job))
        self._send_home()

    def _send_home(self):
        helper, self.helper = self.helper, None
        if helper:
            helper.stdin.close()
            helper.stdout.close()
            try:
                helper.wait(2)
            except subprocess.TimeoutExpired:
                helper.kill()
                helper.wait()

    def _ask(self, picture, wide, high):
        try:
            if not self.helper or self.helper.poll() is not None:
                command, env = wallpapers.program("serve")
                self.helper = subprocess.Popen(command, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                               stderr=subprocess.DEVNULL, bufsize=0)
            job = {"path": picture.path, "stamp": picture.stamp, "wide": wide, "high": high}
            self.helper.stdin.write(json.dumps(job).encode() + b"\n")
            if not select.select([self.helper.stdout], [], [], self.PATIENCE)[0]:
                raise OSError("too slow")
            head = json.loads(self.helper.stdout.readline())
            data = bytearray(head["bytes"])
            rest = memoryview(data)
            while rest:
                count = self.helper.stdout.readinto(rest)
                if not count:
                    raise OSError("cut off")
                rest = rest[count:]
            return data, tuple(head["size"])
        except (OSError, ValueError):
            self._stop_helper()
            self._send_home()
            return b"", None if self.dropped == self.making else (0, 0)

    def _has_come(self, job, data, size):
        picture, wide, high = job
        if self.over or size is None:
            return False
        self.sizes[self.key(picture)] = size
        fresh = self.key(picture) not in self.kept
        if data:
            self.kept[self.key(picture)] = cairo.ImageSurface.create_for_data(data, cairo.FORMAT_RGB24, wide, high, wide * 4)
            while len(self.kept) > self.KEEP:
                self.kept.popitem(last=False)
        self.arrived(picture, fresh)
        return False


def plan(width, count, line):
    """(columns, width of a picture, its height, height of everything) for a grid of this width."""
    columns = max(2 if width >= 360 else 1, min(5, round((width + GAP) / (IDEAL + GAP))))
    wide = max(40, (width - GAP * (columns - 1)) // columns)
    high = round(wide * RATIO)
    rows = -(-count // columns)
    return columns, wide, high, max(0, rows * (high + line + BELOW) - BELOW)


class Grid(Gtk.DrawingArea):
    """Pictures in exact columns. The widget is as high as all of them, but only what is in sight is drawn and made. The item
    None is the empty frame that adds a picture."""

    def __init__(self, chooser, name):
        super().__init__(can_focus=True, has_tooltip=True)
        self.chooser, self.items = chooser, []
        self.size = chooser.core.config["look.size"] / 100
        self.line = round(30 * self.size)
        self.columns, self.wide, self.high = 2, 100, 60
        self.over = self.down = None
        self.near = False
        self.cursor, self.keys = 0, False
        self.was = None
        self.turn = ui.Motion(self, lambda _value: self._again(self.was, self.chooser.now and self.chooser.now.name), 1.0)
        self.young, self.clock = {}, 0
        self.get_accessible().set_name(name)
        self.add_events(Gdk.EventMask.POINTER_MOTION_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK | Gdk.EventMask.KEY_PRESS_MASK)
        self.press = Gtk.GestureMultiPress.new(self)
        self.press.set_button(0)
        self.press.connect("pressed", self._pressed)
        self.press.connect("released", self._released)
        self.press.connect("cancel", lambda *_: self._hold(None))
        self.connect("motion-notify-event", lambda _w, event: self._hover(self.at(event.x, event.y), True))
        self.connect("leave-notify-event", lambda *_: self._hover(None, False))
        self.connect("key-press-event", self._key)
        self.connect("query-tooltip", self._tip)
        self.connect("focus-in-event", self._focus)
        self.connect("focus-out-event", self._focus)
        gtk_cairo.connect_draw(self, self._paint)

    # places

    def do_get_request_mode(self):
        return Gtk.SizeRequestMode.HEIGHT_FOR_WIDTH

    def do_get_preferred_width(self):
        return 200, 600

    def do_get_preferred_height_for_width(self, width):
        height = plan(width, len(self.items), self.line)[3]
        return height, height

    def do_size_allocate(self, area):
        self.columns, self.wide, self.high, _ = plan(area.width, len(self.items), self.line)
        Gtk.DrawingArea.do_size_allocate(self, area)

    @property
    def step(self):
        return self.high + self.line + BELOW

    def place(self, i):
        """The upper left corner of a picture. The last column ends exactly at the right edge."""
        spare = self.get_allocated_width() - self.wide
        return round(i % self.columns * spare / max(1, self.columns - 1)), i // self.columns * self.step

    def at(self, x, y):
        """Which one is there? None between them."""
        if x < 0 or y < 0 or y % self.step >= self.high + self.line:
            return None
        first = int(y // self.step) * self.columns
        return next((i for i in range(first, min(first + self.columns, len(self.items)))
                     if 0 <= x - self.place(i)[0] < self.wide), None)

    def seen(self, top, bottom):
        """The numbers of the pictures between two heights."""
        first, last = int(max(0, top) // self.step), int(max(-1, bottom) // self.step)
        return range(first * self.columns, min(len(self.items), (last + 1) * self.columns))

    def index(self, name):
        return next((i for i, picture in enumerate(self.items) if picture and picture.name == name), None)

    def show(self, items):
        """Another list. The cursor stays with its picture."""
        old = self.items[self.cursor] if self.cursor < len(self.items) else None
        self.items = items
        self.cursor = (self.index(old.name) if old else None) or min(self.cursor, max(0, len(items) - 1))
        self.over = self.down = None
        self.queue_resize()
        self.queue_draw()

    def _again(self, *names):
        for name in names:
            i = self.index(name) if name else None
            if i is not None:
                self.draw_one(i)

    def draw_one(self, i):
        if i is not None:
            x, y = self.place(i)
            self.queue_draw_area(x - 1, y - 1, self.wide + 2, self.high + self.line + 2)

    # what the pictures do

    def turned(self, was):
        """Another picture is on the desktop: its ring comes while the old one goes."""
        self.was = was
        self.turn.value = 0.0
        self.turn.to(1.0, T.MEDIUM)

    def came(self, picture, fresh):
        """The small picture is there."""
        i = self.index(picture.name)
        if i is None:
            return
        if fresh and not ui.Motion.reduced and self.get_mapped():
            self.young[picture.name] = GLib.get_monotonic_time()
            self.clock = self.clock or self.add_tick_callback(self._grow)
        self.draw_one(i)

    def _grow(self, *_):
        self._again(*self.young)
        now = GLib.get_monotonic_time()
        self.young = {name: start for name, start in self.young.items() if now - start < 220_000}
        self.clock = self.clock if self.young else 0
        return bool(self.young)

    def _focus(self, *_):
        """Came the focus here by a key? GTK's own mark for that does not last on a widget that draws itself."""
        event = Gtk.get_current_event()
        self.keys = bool(event) and event.type == Gdk.EventType.KEY_PRESS
        self.draw_one(self.cursor)
        return False

    # the hand

    def _hover(self, i, near):
        self.near = near
        if i != self.over:
            for each in (self.over, i):
                self.draw_one(each)
            self.over = i
        return False

    def moved(self):
        """It was scrolled: something else is below the pointer now, and nobody tells."""
        if self.near:
            mouse = self.get_display().get_default_seat().get_pointer()
            self._hover(self.at(*self.get_window().get_device_position(mouse)[1:3]), True)

    def _hold(self, i):
        for each in {self.down, i}:
            self.draw_one(each)
        self.down = i

    def _pressed(self, press, _count, x, y):
        i, button = self.at(x, y), press.get_current_button()
        self.keys = False
        self.draw_one(self.cursor)
        self.grab_focus()
        if i is None:
            return
        if button == 1:
            self._hold(i)
        elif button == 3 and self.items[i]:
            self.chooser.menu(self.items[i], press.get_last_event(None))
        self.cursor = i

    def _released(self, press, _count, x, y):
        i, self.down = self.down, None
        self.draw_one(i)
        if i is not None and i == self.at(x, y) and press.get_current_button() == 1:
            self.chooser.pick(self.items[i])

    def _tip(self, _widget, x, y, _keyboard, tip):
        """The whole name when there is no room for it."""
        i = self.at(x, y)
        picture = self.items[i] if i is not None and i < len(self.items) else None
        if not picture or ui.layout(picture.title, 13 * self.size).get_pixel_size()[0] < self.wide - 84:
            return False
        tip.set_text(wallpapers.readable(picture.name))
        return True

    # the keys

    def _key(self, _widget, event):
        key, last = event.keyval, len(self.items) - 1
        page = max(1, int(self.chooser.way.get_page_size() // self.step)) * self.columns
        ways = {Gdk.KEY_Left: -1, Gdk.KEY_Right: 1, Gdk.KEY_Up: -self.columns, Gdk.KEY_Down: self.columns, Gdk.KEY_Page_Up: -page,
                Gdk.KEY_Page_Down: page, Gdk.KEY_Home: -len(self.items), Gdk.KEY_End: len(self.items)}
        if not self.items:
            return False
        self.keys = True
        self.draw_one(self.cursor)
        if key in (Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_space):
            self.chooser.pick(self.items[self.cursor])
            return True
        if key == Gdk.KEY_Menu and self.items[self.cursor]:
            self.chooser.menu(self.items[self.cursor], event)
            return True
        if key not in ways:
            return False
        to = self.cursor + ways[key]
        if key in (Gdk.KEY_Up, Gdk.KEY_Down) and not 0 <= to <= last:
            if key == Gdk.KEY_Down and self.cursor // self.columns < last // self.columns:
                to = last
            else:
                return self.chooser.leave(self, 1 if key == Gdk.KEY_Down else -1)
        self.go(max(0, min(last, to)))
        return True

    def go(self, i):
        self.draw_one(self.cursor)
        self.cursor = i
        self.draw_one(i)
        self.chooser.reveal(self, i)

    # drawing

    def _paint(self, cr):
        _, top, _, bottom = cr.clip_extents()
        for i in self.seen(top, bottom - .01):
            x, y = self.place(i)
            self._picture(cr, i, x, y) if self.items[i] else self._frame(cr, i, x, y)
        return True

    def _picture(self, cr, i, x, y):
        picture, w, h, room = self.items[i], self.wide, self.high, self.chooser
        chosen = room.now is not None and picture.name == room.now.name
        ring = self.turn.value if chosen else 1 - self.turn.value if picture.name == self.was else 0
        surface, broken, hover = room.thumbs.get(picture), room.thumbs.broken(picture), i == self.over
        born = self.young.get(picture.name)
        light = ui.ease((GLib.get_monotonic_time() - born) / 220_000) if born else 1
        free = RING * ring
        box = x + free, y + free, w - 2 * free, h - 2 * free
        part = room.part(picture)
        cr.save()
        ui.rounded(cr, *box, T.R_CARD - free * .75)
        cr.clip()
        cr.set_source_rgb(*T.rgb(T.CARD if broken else picture.colour or T.RAISED))
        cr.paint()
        if surface:
            cr.save()
            cr.translate(x, y)
            cr.scale(w / surface.get_width(), h / surface.get_height())
            cr.set_source_surface(surface, 0, 0)
            cr.paint_with_alpha(light)
            cr.restore()
        if i == self.down or hover:
            cr.set_source_rgba(*((0, 0, 0, .16) if i == self.down else (1, 1, 1, .05)))
            cr.paint()
        if part is not None:
            cr.set_source_rgba(0, 0, 0, .55)
            cr.rectangle(x, y + h - free - 4, w, 4)
            cr.fill()
            cr.set_source_rgb(*T.rgb(T.ACCENT))
            cr.rectangle(x + free, y + h - free - 4, (w - 2 * free) * part, 4)
            cr.fill()
        cr.restore()
        if broken:
            cr.set_source_surface(ui.sign_surface("image", 22, self.get_scale_factor(), T.FAINT), x + w / 2 - 11, y + h / 2 - 11)
            cr.paint()
        self._edge(cr, *box, T.R_CARD - free * .75, .28 if hover else .09)
        if ring:
            self._edge(cr, x, y, w, h, T.R_CARD, .9 * ring, 1.5, T.ACCENT)
        self._keyboard(cr, i, x, y)
        self._words(cr, picture, x, y + h + self.line / 2 + 1, ring, hover, broken)

    def _words(self, cr, picture, x, middle, ring, hover, broken):
        room, right, taken = self.chooser, x + self.wide, 0
        size, small = 13 * self.size, 11 * self.size
        mark, sign = room.mark(picture)
        if sign:
            cr.set_source_surface(ui.sign_surface(sign, 15, self.get_scale_factor(), T.MUTED), right - 16, round(middle - 7.5))
            cr.paint()
            taken = 24
        elif mark:
            taken = 12 + ui.write(cr, mark, right - 1, middle, small, T.MONO, T.MUTED, align=1, spacing=.3)[0]
        if ring:
            cr.new_path()
            cr.arc(x + 4, middle, 2.5, 0, 7)
            cr.set_source_rgba(*T.rgba(T.ACCENT, ring))
            cr.fill()
        colour = T.DIM if broken else T.TEXT if ring > .5 or hover else T.MUTED
        words = ui.layout(picture.title, size, width=self.wide - taken - 14)
        if Pango.find_base_dir(picture.title, -1) == Pango.Direction.RTL:
            words.set_alignment(Pango.Alignment.RIGHT)
        cr.set_source_rgba(*T.rgba(colour))
        gtk_cairo.text(cr, words, x + 1 + 12 * ring, middle - words.get_pixel_size()[1] / 2)

    def _frame(self, cr, i, x, y):
        """The empty frame that adds a picture."""
        w, h, hover = self.wide, self.high, i == self.over
        if hover:
            ui.rounded(cr, x, y, w, h, T.R_CARD)
            cr.set_source_rgba(1, 1, 1, .03 if i != self.down else .06)
            cr.fill()
        cr.save()
        cr.set_dash((5, 5))
        self._edge(cr, x, y, w, h, T.R_CARD, .34 if hover else .20)
        cr.restore()
        cr.set_source_surface(ui.sign_surface("plus-lg", 20, self.get_scale_factor(), T.TEXT if hover else T.MUTED), x + w // 2 - 10, y + h // 2 - 10)
        cr.paint()
        self._keyboard(cr, i, x, y)
        ui.write(cr, "Add pictures", x + 1, y + h + self.line / 2 + 1, 13 * self.size, colour=T.TEXT if hover else T.MUTED, width=w)

    def _keyboard(self, cr, i, x, y):
        """Where the keys are; not after a click."""
        if i == self.cursor and self.keys and self.has_focus():
            self._edge(cr, x, y, self.wide, self.high, T.R_CARD, 1, 2, T.ACCENT)

    @staticmethod
    def _edge(cr, x, y, w, h, r, alpha, line=1, colour="#ffffff"):
        ui.rounded(cr, x + line / 2, y + line / 2, w - line, h - line, r - line / 2)
        cr.set_source_rgba(*T.rgba(colour, alpha))
        cr.set_line_width(line)
        cr.stroke()


class Options(Page):
    """What is chosen less often: how a picture fills the screen, the change by itself, the folder."""

    def __init__(self, chooser):
        super().__init__(chooser.core)
        self.chooser = chooser
        self.section("How it fills the screen", self.picks("wallpaper.mode", [(mode, words, self._screen(mode)) for mode, words in MODES], 84, 74))
        self.path = ui.label("", "muted")
        self.path.set_ellipsize(1)
        words = ui.box(True, 2, ui.label("Folder"), self.path)
        folder = ui.box(False, 16, cls="row")
        folder.pack_start(words, True, True, 0)
        for button in (ui.button("Change", on_click=chooser.choose_folder), ui.button("Open", on_click=chooser.open_folder)):
            button.set_valign(Gtk.Align.CENTER)
            folder.pack_end(button, False, False, 0)
        folder.set_spacing(8)
        rows = ui.card(self.segments("wallpaper.change", "Change by itself", CHANGES, "Each time another one of the pictures below."), folder)
        rows.set_margin_top(16)
        self.add(rows)
        self.back = ui.button("Back to default", "flat quiet", ui.Sign("arrow-counterclockwise", 14, T.MUTED), self.reset)
        self.back.set_halign(Gtk.Align.START)
        self.back.set_margin_top(8)
        self.add(self.back)
        self.follow(self._facts)

    NAMES = ("wallpaper.mode", "wallpaper.change", "wallpaper.folder")

    def _facts(self):
        config = self.core.config
        self.path.set_text(wallpapers.readable(short(wallpapers.folder(config))))
        self.back.set_sensitive(any(config[name] != SCHEMA[name].default for name in self.NAMES))

    def choose(self, name, value):
        super().choose(name, value)
        if name == "wallpaper.mode":
            self.chooser.again()

    def reset(self):
        self.core.config.unset(*self.NAMES)
        self.changed(self.NAMES)
        self.chooser.again()
        self.chooser.load()

    def _screen(self, mode):
        """A small screen, and on it a picture of another shape than the screen: only then the ways look different."""
        def paint(cr, w, h):
            wide = min(96, w - 24)
            high = round(wide * RATIO)
            x, y = (w - wide) // 2, h - high - 2
            across, up = {"fill": (wide, wide), "fit": (high, high), "stretch": (wide, high)}.get(mode, (wide / 3, wide / 3))
            spots = [(x + n * across, y + m * up) for n in range(3) for m in range(2)] if mode == "tile" else [
                (x + (wide - across) / 2, y + (high - up) / 2)]
            cr.save()
            ui.rounded(cr, x, y, wide, high, 4)
            cr.clip()
            cr.set_source_rgb(*T.rgb(T.BG))
            cr.paint()
            for left, top in spots:
                cr.save()
                cr.translate(left, top)
                cr.scale(across, up)
                sample(cr)
                cr.restore()
            cr.restore()
            Grid._edge(cr, x, y, wide, high, 4, .26)
        return paint


def sample(cr):
    """A square picture of 1 x 1: the star above two dunes."""
    cr.rectangle(0, 0, 1, 1)
    cr.clip()
    sky = cairo.LinearGradient(0, 0, 0, 1)
    sky.add_color_stop_rgb(0, *T.rgb("#2b3d55"))
    sky.add_color_stop_rgb(1, *T.rgb("#5d7d9d"))
    cr.set_source(sky)
    cr.paint()
    for colour, left, middle, right in (("#3c5571", .74, .58, .70), ("#1c2938", .70, .80, .62)):
        cr.move_to(0, left)
        cr.curve_to(.3, middle, .6, middle + .12, 1, right)
        cr.line_to(1, 1)
        cr.line_to(0, 1)
        cr.close_path()
        cr.set_source_rgb(*T.rgb(colour))
        cr.fill()
    ui.star(cr, .5, .42, .30)


def short(path):
    """/home/pi/Pictures/Wallpapers -> ~/Pictures/Wallpapers"""
    home = os.path.expanduser("~")
    return "~" + path[len(home):] if path.startswith(home + os.sep) else path


class Chooser(Gtk.Overlay):
    """The whole of it. `edge` is the margin at the sides, `title` a heading in the first line, kept() is called when the person
    has decided."""

    def __init__(self, core, title=None, edge=0, kept=None):
        super().__init__()
        self.core, self.config, self.kept = core, core.config, kept
        self.now = self.before = None
        self.clicked, self.place = None, ""
        self.trouble = self.note = ""
        self.fate, self.above = "", False
        self.all = False
        self.fetching, self.fetcher, self.halt, self.done, self.refused = None, None, None, (0, 1), set()
        self.gone, self.opening, self.quiet, self.clocks, self.monitors = False, True, 0, {}, []
        self.wanted = self.target = None
        self.thumbs = Thumbs(self._arrived)
        self.desk, self.lists, self.copies = Errand(self._was_put), Errand(self._listed), Errand(self._added)
        self._build(title, edge)
        self.connect("destroy", self._gone)
        self.load()

    # building

    def _build(self, title, edge):
        filters = ui.segments([("all", "All"), ("orion", "Orion"), ("yours", "Yours")], "all", self._filter)
        self.size = ui.segments(SIZES, self.config["wallpaper.set"], self._size)
        self.toggle = Gtk.ToggleButton()
        self.toggle.get_style_context().add_class("round")
        self.toggle.add(ui.Sign("sliders", 16, T.TEXT))
        self.toggle.connect("toggled", self._options)
        self._named(self.toggle, "Options")
        folder = ui.button(cls="round", icon=ui.Sign("folder2-open", 16), on_click=self.open_folder, tip="Open folder")
        plus = ui.button(cls="round", icon=ui.Sign("plus-lg", 16), on_click=self.choose_files, tip="Add pictures")
        left, right = ui.box(False, 20), ui.box(False, 8, self.size, self.toggle, folder, plus)
        for button in (self.toggle, folder, plus):
            button.set_valign(Gtk.Align.CENTER)
        if title:
            left.pack_start(ui.label(title, "title"), False, False, 0)
        left.pack_start(filters, False, False, 0)
        for part in (left, right):
            part.set_valign(Gtk.Align.CENTER)
        self.bar = ui.box(False, 12)
        self.bar.pack_start(left, False, False, 0)
        self.bar.pack_end(right, False, False, 0)
        self.sides = left, right
        self.bar.connect("size-allocate", self._fold)

        self.options = Options(self)
        self.drawer = Gtk.Revealer(transition_type=Gtk.RevealerTransitionType.SLIDE_DOWN)
        inner = ui.box(True, 0, self.options)
        inner.set_margin_top(8)
        inner.set_margin_bottom(22)
        self.drawer.add(inner)

        self.orion, self.yours = Grid(self, "Pictures of Orion"), Grid(self, "Your pictures")
        self.more_words = ui.label("", "mono")
        self.more = ui.button("Get all in 4K", "flat quiet", ui.Sign("cloud-arrow-down", 15, T.MUTED), self._all)
        bare = Gtk.CssProvider()
        bare.load_from_data(b"button { padding-right: 0; border-right: none; border-color: transparent; background: none; }")
        self.more.get_style_context().add_provider(bare, Gtk.STYLE_PROVIDER_PRIORITY_USER)
        self.head_orion = self._head("Orion", self.more_words, self.more)
        self.head_yours = self._head("Your pictures")
        self.hint = ui.label("", "muted", wrap=True, width=90)
        self.hint.set_margin_bottom(14)
        self.content = ui.box(True, 0, self.drawer, self.head_orion, self.orion, self.head_yours, self.hint, self.yours)
        for side in ("start", "end"):
            setattr(self.content.props, "margin_" + side, edge)
            setattr(self.bar.props, "margin_" + side, edge)
        self.content.set_margin_bottom(76)
        self.scroller = ui.scroller(self.content)
        self.way = self.scroller.get_vadjustment()
        self.scroller.get_child().set_focus_vadjustment(Gtk.Adjustment())
        self.options.set_focus_vadjustment(self.way)
        self.motion = ui.Motion(self.scroller, self.way.set_value)
        self.pan = Pan(self.scroller)
        self.eye = self.way.connect("value-changed", self._moved)
        self.scroller.connect("size-allocate", lambda *_: self._soon())
        self.content.connect("size-allocate", lambda *_: self._soon())
        self.shade = ui.picture(self._shade, -1, 16)
        self.shade.set_valign(Gtk.Align.START)
        room = Gtk.Overlay()
        room.add(self.scroller)
        room.add_overlay(self.shade)
        room.set_overlay_pass_through(self.shade, True)
        column = ui.box(True, 14, self.bar)
        column.pack_start(room, True, True, 0)
        self.add(column)
        self._line()
        self.drag_dest_set(Gtk.DestDefaults.ALL, [], Gdk.DragAction.COPY)
        self.drag_dest_add_uri_targets()
        self.connect("drag-data-received", self._dropped)
        self.connect("drag-motion", lambda *_: self._above(True))
        self.connect("drag-leave", lambda *_: self._above(False))
        self.show_all()
        self.refresh()

    @staticmethod
    def _named(button, name):
        button.set_tooltip_text(name)
        button.get_accessible().set_name(name)

    def _head(self, words, *right):
        head = ui.box(False, 10)
        head.pack_start(ui.section(words), True, True, 0)
        for part in reversed(right):
            head.pack_end(part, False, False, 0)
        head.set_size_request(-1, 32)
        head.set_margin_bottom(4)
        return head

    def _line(self):
        """The line at the lower edge: what just happened, and the way back."""
        self.words, self.count = ui.label("", wrap=True, width=60), ui.label("", "mono")
        self.stop = ui.button("Stop", "flat", on_click=self._halt)
        self.back = ui.button("Back", on_click=self.go_back)
        self.keeper = ui.button("Keep", "primary", on_click=self.keep)
        self.close = ui.button(cls="flat round", icon=ui.Sign("x-lg", 13, T.MUTED), on_click=self._hush, tip="Close")
        inside = ui.box(False, 10, self.words, self.count, self.stop, self.back, self.keeper, self.close, margin=7)
        self.words.set_margin_start(9)
        panel = ui.box(cls="panel")
        panel.add(inside)
        for part in (self.count, self.stop, self.back, self.keeper, self.close):
            part.set_no_show_all(True)
            part.set_valign(Gtk.Align.CENTER)
            if isinstance(part, Gtk.Button):
                part.get_child().show_all()
        self.pill = Gtk.Revealer(transition_type=Gtk.RevealerTransitionType.SLIDE_UP, halign=Gtk.Align.CENTER, valign=Gtk.Align.END)
        self.pill.set_margin_bottom(16)
        self.pill.add(panel)
        self.add_overlay(self.pill)

    def _fold(self, bar, area):
        """Two lines when one is too narrow for whole words."""
        need = sum(part.get_preferred_width()[1] for part in self.sides) + 24
        way = Gtk.Orientation.VERTICAL if need > area.width else Gtk.Orientation.HORIZONTAL
        if way != bar.get_orientation():
            GLib.idle_add(lambda: bar.set_orientation(way), priority=GLib.PRIORITY_HIGH_IDLE)

    def _clock(self, name, wait, call, *args):
        """Call it once, so many ms from now. Another one of the same name takes its place, and none outlives the window."""
        def ring():
            del self.clocks[name]
            call(*args)
            return False
        if name in self.clocks:
            GLib.source_remove(self.clocks[name])
        self.clocks[name] = GLib.timeout_add(wait, ring)

    # the list

    def load(self, go_to=None):
        """Read the folder again, beside the window."""
        self.wanted = go_to or self.wanted
        file = self.config.file

        def read():
            config = Config(file)
            return wallpapers.pictures(config), wallpapers.current(config), wallpapers.places(config)
        self.lists.do(read)

    def _listed(self, result, trouble):
        if not result:
            self._tell(trouble)
            return
        found, now, places = result
        self.target, self.wanted = self.wanted, None
        first = not self.orion.items and not self.yours.items
        ours, own = [p for p in found if p.ours], [p for p in found if not p.ours]
        self.orion.show(ours)
        self.yours.show([None] + own)
        self._set_now(now, quiet=first)
        if first or not self.before:
            self.before = now
        if first and now:
            for grid in (self.orion, self.yours):
                grid.cursor = grid.index(now.name) or 0
        self.hint.set_text(f"Every picture in {wallpapers.readable(short(self.place_now()))} shows up here by itself. You can also drop files on this window.")
        self._watch(places)
        self._filter(None)
        self.refresh()
        self._soon()

    def place_now(self):
        return wallpapers.folder(self.config)

    def _watch(self, places):
        """New files in the folder appear while the window is open."""
        if [place for place, _ in self.monitors] == places:
            return
        for _, monitor in self.monitors:
            monitor.cancel()
        self.monitors = []
        for place in places:
            try:
                monitor = Gio.File.new_for_path(place).monitor_directory(Gio.FileMonitorFlags.WATCH_MOVES, None)
            except GLib.Error:
                break
            monitor.connect("changed", self._stirred)
            self.monitors.append((place, monitor))

    def _stirred(self, _monitor, file, *_):
        if not (file.get_basename() or "").startswith("."):
            self._clock("read", 350, self.load)

    def _filter(self, what):
        if what:
            self.shown = what
            self.motion.stop()
            self.way.set_value(0)
        what = getattr(self, "shown", "all")
        own = len(self.yours.items) > 1
        for part, on in ((self.head_orion, what != "yours"), (self.orion, what != "yours"), (self.head_yours, what != "orion"),
                         (self.yours, what != "orion"), (self.hint, what != "orion" and not own)):
            part.set_no_show_all(not on)
            part.set_visible(on)
        self.head_yours.set_margin_top(22 if what == "all" else 0)

    # sight

    def _moved(self, _way):
        self.shade.queue_draw()
        for grid in (self.orion, self.yours):
            grid.moved()
        self.look()

    def _shade(self, cr, w, h):
        """The pictures fade away below the first line instead of being cut off there."""
        fade = cairo.LinearGradient(0, 0, 0, h)
        fade.add_color_stop_rgba(0, *T.rgba(T.BG, min(1, self.way.get_value() / 32)))
        fade.add_color_stop_rgba(1, *T.rgba(T.BG, 0))
        cr.set_source(fade)
        cr.paint()

    def _soon(self):
        """After everything has its new place, before it is drawn."""
        if not self.quiet:
            self.quiet = GLib.idle_add(self._now, priority=GLib.PRIORITY_HIGH_IDLE + 15)

    def _now(self):
        self.quiet = 0
        if self.gone or self.orion.get_allocated_width() < 10 or not self.orion.items:
            return False
        if self.target:
            name, self.target = self.target, None
            self.opening = False
            self._show_named(name)
        elif self.opening:
            self.opening = False
            if self.now:
                self._show_named(self.now.name, jump=True)
        self.look()
        return False

    def _show_named(self, name, jump=False):
        for grid in (self.orion, self.yours):
            i = grid.index(name)
            if i is not None and grid.get_visible():
                grid.cursor = i
                if jump and i < grid.columns and grid is self.orion:
                    return
                self.reveal(grid, i, jump)

    def top_of(self, grid):
        place = grid.translate_coordinates(self.content, 0, 0)
        return place[1] if place else 0

    def reveal(self, grid, i, jump=False):
        """Scroll as little as it takes to see a picture whole; jump: at once, and to the middle."""
        top, page = self.top_of(grid) + grid.place(i)[1], self.way.get_page_size()
        value, height = self.way.get_value(), grid.high + grid.line
        low = 64 if self.pill.get_reveal_child() else 8
        if jump:
            to = top - (page - height) / 2
        elif top - 40 < value:
            to = top - 40
        elif top + height + low > value + page:
            to = min(top - 8, top + height + low - page)
        else:
            return
        to = max(0, min(to, self.way.get_upper() - page))
        self.motion.value = value
        self.motion.to(to, 0 if jump else T.MEDIUM)

    def look(self):
        """Ask for the small pictures that are in sight, then for those one page further."""
        if self.gone:
            return
        value, page = self.way.get_value(), self.way.get_page_size()
        near, far, scale = [], [], self.get_scale_factor()
        for grid in (self.orion, self.yours):
            if not grid.get_visible() or not grid.items:
                continue
            top, size = value - self.top_of(grid), (grid.wide * scale, grid.high * scale)
            sight, next_page = grid.seen(top, top + page), grid.seen(top + page, top + 2 * page)
            near += [(grid.items[i], *size) for i in sight if grid.items[i]]
            far += [(grid.items[i], *size) for i in [*next_page, *grid.seen(top - page, top)] if grid.items[i] and i not in sight]
        near.sort(key=lambda job: job[0].stamp[1] > 12_000_000)
        self.thumbs.want(near + far[:self.thumbs.KEEP - len(near)])

    def _arrived(self, picture, fresh):
        for grid in (self.orion, self.yours):
            grid.came(picture, fresh)

    # choosing

    def pick(self, picture):
        if picture is None:
            self.choose_files()
        elif self.thumbs.broken(picture):
            self._tell(f"{picture.title} cannot be read as a picture.")
        elif self.now and picture.name == self.now.name == self.clicked:
            self.keep()
        else:
            self.clicked = picture.name
            self.put(picture)

    def put(self, picture):
        """The window follows at once, the desktop a moment later."""
        self.trouble, self.note, self.fate = "", "", "is on your desktop"
        self.refused.discard(picture.name)
        self._set_now(picture)
        file = self.config.file
        self.desk.do(lambda: wallpapers.show(picture, Config(file)))
        self._clock("still", 700, self._still)
        if self.fetching and not self.all and self.fetching.name != picture.name:
            self.halt.set()
        self._fetch()
        self.refresh()

    def _still(self):
        """A giant has to be made smaller first, or the desktop is busy: say so instead of something that is not true yet."""
        if self.desk.thread:
            self.fate = "is being prepared"
            self.refresh()

    def _was_put(self, there, trouble):
        self.fate = "is on your desktop" if there else "appears with the next login"
        if trouble:
            self._tell(trouble)
            self.load()
        else:
            self.refresh()

    def again(self):
        """The same picture in another way or size."""
        if self.now:
            self.put(self.now)

    def _set_now(self, picture, quiet=False):
        was, self.now = self.now, picture
        if (was and was.name) == (picture and picture.name):
            return
        for grid in (self.orion, self.yours):
            if quiet:
                grid.queue_draw()
            else:
                grid.turned(was and was.name)

    def go_back(self):
        self.clicked = None
        self.put(self.before)
        self.back.has_focus() and self.orion.grab_focus()

    def keep(self):
        self.before, self.clicked, self.note = self.now, None, ""
        self.refresh()
        if self.kept:
            self.kept()

    def leave(self, grid, way):
        """The arrow keys go from one grid to the other. False: to whatever is above."""
        other = self.yours if grid is self.orion else self.orion
        if (way > 0) != (grid is self.orion) or not other.get_visible() or not other.items:
            return way > 0
        column = grid.cursor % grid.columns
        last = (len(other.items) - 1) // other.columns * other.columns
        other.grab_focus()
        other.go(min(column if way > 0 else last + column, len(other.items) - 1))
        return True

    # 4K

    def _size(self, size):
        self.core.choose("wallpaper.set", size)
        self.refused.clear()
        self.all = self.all and size == "4k"
        if size != "4k" and self.fetching:
            self.halt.set()
        self.again()

    def lacking(self):
        return [picture for picture in self.orion.items if not picture.big]

    def _all(self):
        self.all = not self.all
        if self.all:
            self.refused.clear()
        elif self.fetching:
            self.refused.add(self.fetching.name)
            self.halt.set()
        self._fetch()
        self.refresh()

    def _halt(self):
        """Stop what is just coming; the small picture stays."""
        if self.fetching:
            self.refused.add(self.fetching.name)
            self.halt.set()

    def _fetch(self):
        """One 4K picture at a time: the one on the desktop first, then the others when all were asked for."""
        if self.fetching or self.gone or self.config["wallpaper.set"] != "4k":
            return
        now = self.now
        picture = now if now and now.lacks("4k") and now.name not in self.refused else next(iter(self.lacking()), None) if self.all else None
        if not picture:
            self.all = False
            return
        self.fetching, self.halt, self.done = picture, threading.Event(), (0, picture.size)
        file, halt = self.config.file, self.halt

        def progress(done, total):
            self.done = done, total

        def run():
            trouble = ""
            try:
                wallpapers.fetch(picture, Config(file), progress, halt)
            except Trouble as problem:
                trouble = str(problem)
            except Stopped:
                trouble = None
            except Exception as problem:
                say("wallpapers: %r" % problem)
                trouble = "The picture could not be fetched."
            GLib.idle_add(self._fetched, picture, trouble)
        self.fetcher = threading.Thread(target=run, daemon=True)
        self.fetcher.start()
        self._clock("progress", 120, self._progress)

    def part(self, picture):
        """How much of its 4K version has come, from 0 to 1; None when it is not on its way."""
        if self.fetching and self.fetching.name == picture.name:
            return self.done[0] / max(1, self.done[1])
        return None

    def _progress(self):
        if self.fetching:
            self.orion.draw_one(self.orion.index(self.fetching.name))
            self.refresh()
            self._clock("progress", 120, self._progress)

    def _fetched(self, picture, trouble):
        self.fetching = None
        if self.gone:
            return False
        if trouble:
            self.all = False
            self.refused.add(picture.name)
        elif trouble == "":
            for each in [self.now, *self.orion.items]:
                if each and each.name == picture.name:
                    each.big = picture.big
            if self.now and self.now.name == picture.name:
                self.again()
                if self.now.name == (self.before and self.before.name) and not self.all:
                    self._tell("", f"{picture.title} is on your desktop in 4K")
        self._fetch()
        self.orion.draw_one(self.orion.index(picture.name))
        if trouble:
            here = self.now and self.now.name == picture.name
            self._tell(f"{picture.title} stays in 800\u00d7480 for now. {trouble}" if here else trouble)
        else:
            self.refresh()
        return False

    def mark(self, picture):
        """(short word, sign) at the right of a title."""
        if picture.ours:
            if self.config["wallpaper.set"] != "4k":
                return "", ""
            part = self.part(picture)
            if part is not None:
                return f"{part * 100:.0f} %", ""
            return ("4K", "") if picture.big else ("", "cloud")
        size = self.thumbs.size(picture)
        return ("\u00d7".join(map(str, size)), "") if size and min(size) > 0 else ("", "")

    # words

    def _tell(self, trouble="", note=""):
        self.trouble, self.note = trouble or "", note
        self.refresh()
        if note:
            self._clock("forget", 3500, self._forget, note)

    def _forget(self, note):
        if self.note == note:
            self.note = ""
            self.refresh()

    def _hush(self):
        self.trouble = self.note = ""
        self.refresh()

    def refresh(self):
        """What the line at the lower edge and the heading of Orion's pictures say."""
        changed = bool(self.now and self.before and self.now.name != self.before.name)
        coming = self.fetching if self.fetching and self.now and self.fetching.name == self.now.name else None
        text = "Let go to add" if self.above else self.trouble or self.note
        if not text and changed:
            text = f"{self.now.title} {self.fate}"
        elif not text and coming and not self.all:
            text = f"{coming.title} in 4K"
        if text:
            self.words.set_text(text)
            if coming:
                self.count.set_text(f"4K  {megabytes(self.done[0])[:-3]} of {megabytes(self.done[1])}")
            if self.before:
                title = self.before.title
                self.back.get_child().get_children()[0].set_text("Back to " + (title if len(title) < 18 else title[:16].rstrip() + "\u2026"))
            quiet = self.above or bool(self.note and not self.trouble)
            plain = not self.trouble and not quiet
            for part, on in ((self.count, coming and plain), (self.stop, coming and plain and not self.all), (self.back, changed and not quiet),
                             (self.keeper, changed and plain), (self.close, self.trouble and not self.above)):
                part.set_visible(bool(on))
            self.words.set_margin_end(9 if quiet else 0)
        self.pill.set_transition_duration(0 if ui.Motion.reduced else T.MEDIUM)
        self.pill.set_reveal_child(bool(text))
        missing = self.lacking() if self.config["wallpaper.set"] == "4k" else []
        self.more_words.set_visible(self.all)
        self.more.set_visible(bool(missing))
        if missing:
            rest = sum(picture.size for picture in missing)
            if self.all:
                came = self.done[0] if self.fetching else 0
                self.more_words.set_text(f"{len(self.orion.items) - len(missing)} of {len(self.orion.items)}   {megabytes(max(0, rest - came))} to go")
            every = len(missing) == len(self.orion.items)
            self.more.get_child().get_children()[1].set_text("Stop" if self.all else f"Get {'all' if every else 'the others'} in 4K, {megabytes(rest)}")
            self.more.get_child().get_children()[0].show_sign("x-lg" if self.all else "cloud-arrow-down")

    # files

    def open_folder(self):
        place = self.place_now()
        try:
            os.makedirs(place, exist_ok=True)
        except OSError as problem:
            self._tell(f"The folder cannot be made: {problem.strerror}.")
            return
        if not self.core.run("xdg-open", place):
            self._tell(f"There is no file manager here. The folder is {short(place)}")

    def _dialog(self, title, action, button, done):
        dialog = Gtk.FileChooserNative.new(title, self.get_toplevel(), action, button, "Cancel")

        def answered(_dialog, answer):
            if answer == Gtk.ResponseType.ACCEPT:
                done(dialog.get_filenames())
            dialog.destroy()
            self.dialog = None
        dialog.connect("response", answered)
        self.dialog = dialog  # GTK does not hold it
        return dialog

    def choose_files(self):
        dialog = self._dialog("Add pictures", Gtk.FileChooserAction.OPEN, "Add", self.add_files)
        dialog.set_select_multiple(True)
        images = Gtk.FileFilter()
        images.set_name("Pictures")
        images.add_mime_type("image/*")
        dialog.add_filter(images)
        start = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DOWNLOAD)
        if start and os.path.isdir(start):
            dialog.set_current_folder(start)
        dialog.show()

    def choose_folder(self):
        dialog = self._dialog("Folder with your pictures", Gtk.FileChooserAction.SELECT_FOLDER, "Choose", self._folder)
        dialog.set_current_folder(self.place_now())
        dialog.show()

    def _folder(self, names):
        if names:
            usual = os.path.join(wallpapers.pictures_home(), "Wallpapers")
            self.options.choose("wallpaper.folder", "" if names[0] == usual else names[0])
            self.load()

    def _above(self, on):
        """Files are held above the window, or they are gone again."""
        if on != self.above:
            self.above = on
            self.refresh()
        return False

    def _dropped(self, _widget, _context, _x, _y, data, _info, _time):
        files = [Gio.File.new_for_uri(uri).get_path() for uri in data.get_uris() or ()]
        if any(files):
            self.add_files([file for file in files if file])
        else:
            self._tell("Only files from this computer can be added.")

    def add_files(self, files):
        file = self.config.file
        self.note = "Copying"
        self.refresh()
        self.copies.do(lambda: wallpapers.add(files, Config(file)))

    def _added(self, result, trouble):
        names, refused = result or ([], 0)
        left = "" if not refused else "One file is no picture." if refused == 1 else f"{refused} files are no pictures."
        many = "One picture added" if len(names) == 1 else f"{len(names)} pictures added" if names else ""
        self._tell(trouble or (left if not names else ""), many + (". " + left if left and many else ""))
        if names:
            if getattr(self, "shown", "all") == "orion":
                self._filter("yours")
            self.load(go_to=names[0])

    def menu(self, picture, event):
        """A right click on one of the person's own pictures."""
        if picture.ours or os.path.isabs(picture.name):
            return
        menu = Gtk.Menu(reserve_toggle_size=False)
        menu.get_style_context().add_class("orion")
        for words, act in (("Show on the desktop", lambda: self.pick(picture)), ("Open its folder", lambda: self.core.run("xdg-open", os.path.dirname(picture.path))),
                           ("Move to the wastebasket", lambda: self.throw_away(picture))):
            item = Gtk.MenuItem(label=words)
            item.connect("activate", lambda _i, a=act: a())
            menu.append(item)
        menu.attach_to_widget(self, None)
        menu.connect("deactivate", lambda m: GLib.idle_add(m.destroy) and None)
        menu.show_all()
        menu.popup_at_pointer(event) if event and event.type != Gdk.EventType.KEY_PRESS else menu.popup_at_widget(
            self.yours, Gdk.Gravity.CENTER, Gdk.Gravity.CENTER, event)

    def throw_away(self, picture):
        try:
            Gio.File.new_for_path(picture.path).trash(None)
        except GLib.Error as problem:
            self._tell(f"{picture.title} could not be moved to the wastebasket. ({problem.message})")
            return
        if self.now and self.now.name == picture.name:
            other = self.before if self.before and self.before.name != picture.name else next(iter(self.orion.items), None)
            if other:
                self.put(other)
        if self.before and self.before.name == picture.name:
            self.before = self.now
        self._tell("", f"{picture.title} is in the wastebasket")
        self.load()

    # from outside

    def changed(self, names):
        """Choices were changed, here or elsewhere."""
        if self.gone:
            return
        self.options.changed([name for name in names if name in Options.NAMES])
        if "wallpaper.set" in names:
            self.size.show_value(self.config["wallpaper.set"])
            self.orion.queue_draw()
        if {"wallpaper.file", "wallpaper.folder"} & set(names):
            self.load()
        self.refresh()

    def _options(self, button):
        self.drawer.set_transition_duration(0 if ui.Motion.reduced else T.MEDIUM)
        self.drawer.set_reveal_child(button.get_active())
        if button.get_active():
            self.options.follow()
            self.motion.value = self.way.get_value()
            self.motion.to(0, T.MEDIUM)

    def let_go(self):
        """Before the window closes: finish what was asked for."""
        self.copies.finish()
        self.desk.finish()
        if self.fetching:
            late = self.now if self.now and self.now.name == self.fetching.name else None
            self.halt.set()
            self.fetcher.join(3)
            if late:
                command, env = wallpapers.program("set", late.name)
                subprocess.Popen(command, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            self.fetching = None

    def _gone(self, *_):
        """What still runs ends, and nothing of the window stays in memory."""
        if self.gone:
            return
        self.gone = True
        if self.halt:
            self.halt.set()
        errands = self.desk, self.lists, self.copies
        for errand in errands:
            errand.done = None
        self.thumbs.close()
        for source in (self.quiet, *self.clocks.values()):
            if source:
                GLib.source_remove(source)
        self.motion.stop()
        for _, monitor in self.monitors:
            monitor.cancel()
        self.monitors.clear()
        self.way.disconnect(self.eye)
        self.content.destroy()
        if gc.isenabled():  # Python clears the rest away in whichever thread is busy, and GTK crashes in any but this one
            gc.disable()
            GLib.timeout_add(200, self._tidy, [work.thread for work in (*errands, self.thumbs) if work.thread] + [self.fetcher] * bool(self.fetcher))

    @staticmethod
    def _tidy(threads):
        if any(thread.is_alive() for thread in threads):
            return True
        gc.collect()
        gc.enable()
        return False


class App(Gtk.Application):
    """The chooser as a window of its own. A second start brings the first one to the front."""

    def __init__(self):
        super().__init__(application_id=APP_ID)
        self.window = self.roomy = None

    def do_activate(self):
        if self.window:
            self._front()
            return
        core = Desk()
        monitor = Gdk.Display.get_default().get_monitor(0)
        area = monitor.get_workarea()
        self.window = ui.app_window(self, "Wallpapers", max(760, min(1360, area.width - 240)), max(460, min(900, area.height - 90)), "orion-wallpapers")
        self.window.get_style_context().add_class("settings")
        self.window.set_size_request(400, 320)
        self.chooser = Chooser(core, "Wallpaper", 24, self.window.close)
        self.chooser.set_margin_top(18)
        self.window.add(self.chooser)
        self.window.connect("delete-event", self._closing)
        self.window.connect("key-press-event", self._key)
        self.window.get_screen().connect("monitors-changed", lambda *_: GLib.timeout_add(400, self._fit) and None)
        core.config.watch(self._changed)
        self.core = core
        self.chooser.orion.grab_focus()
        self.window.present()

    def _fit(self):
        """A smaller screen was plugged in: the desktop leaves the window as it is, with its buttons out of reach."""
        window, place = self.window, self.window.get_window()
        monitor = window.get_display().get_monitor_at_window(place) if place else None
        if monitor:
            area, (wide, high) = monitor.get_workarea(), self.roomy or window.get_size()
            fits = wide <= area.width and high <= area.height
            if not fits and not window.is_maximized():
                self.roomy = wide, high
                window.maximize()
            elif fits and self.roomy:
                self.roomy = None
                window.unmaximize()
        return False

    def _changed(self, names):
        if any(name.startswith("look.") for name in names):
            self.core.look()
            self.core.style()
        self.chooser.changed(names)

    def _key(self, window, event):
        control = event.state & Gdk.ModifierType.CONTROL_MASK
        if event.keyval == Gdk.KEY_Escape or control and event.keyval in (Gdk.KEY_w, Gdk.KEY_W, Gdk.KEY_q, Gdk.KEY_Q):
            window.close()
            return True
        return False

    def _closing(self, window, _event):
        window.hide()
        Gdk.Display.get_default().flush()
        self.chooser.let_go()
        self.core.flush()
        return False

    def _front(self):
        """A window may not come forward by itself on Wayland; the list of windows can bring it."""
        self.window.present_with_time(Gtk.get_current_event_time() or Gdk.CURRENT_TIME)
        GLib.timeout_add(120, self._really)

    def _really(self):
        from . import layer
        if not self.window.is_active() and layer.is_wayland():
            from .toplevels import Toplevels
            own = Toplevels(lambda *_: None)
            own.attach()
            for window in own.windows:
                if window.app_id == APP_ID:
                    window.activate()
        return False


def main():
    GLib.set_prgname(APP_ID)
    GLib.set_application_name("Wallpapers")
    if not Gtk.init_check(None)[0]:
        say("the wallpaper chooser needs a screen")
        return 4
    return App().run(sys.argv[:1])


if __name__ == "__main__":
    sys.exit(main())
