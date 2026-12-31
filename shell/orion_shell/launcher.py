"""The app launcher: the whole screen under a dark veil ("full"), or a card beside the star ("panel").

    launcher = Launcher(core)                    # builds nothing yet
    launcher.prepare()                           # builds it while nobody waits, so that the first opening is instant too
    launcher.toggle()                            # also .open() .close() .is_open
    launcher.changed({"launcher.style"})         # names of choices that have a new value
    launcher.apps_changed()                      # programs were installed or removed
    launcher.count("chromium")                   # this program was started somewhere else, for example by the dock
    launcher.on_start, launcher.on_close         # called with the name of a started program, and when it has closed

    python3 -m orion_shell.launcher [full | panel]

Programs and categories are drawn on two areas of their own instead of a widget for each of them, so opening and
scrolling cost the same with 20 and with 200 programs. It also lets a finger push them: Raspberry Pi OS hands touches
to programs as mouse events, and GTK moves its own scrolled windows only for real touches.
"""
import filecmp
import json
import math
import os
import shutil
import sys
import tempfile
import time

import cairo
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango  # noqa: E402

from . import gtk_cairo, layer, tokens as T, ui  # noqa: E402
from .apps import short_id  # noqa: E402
from .popup import Popup  # noqa: E402

HIDDEN = "\0hidden"
ENTER = (Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_ISO_Enter)
ARROWS = {Gdk.KEY_Left: (-1, 0), Gdk.KEY_Right: (1, 0), Gdk.KEY_Up: (0, -1), Gdk.KEY_Down: (0, 1),
          Gdk.KEY_KP_Left: (-1, 0), Gdk.KEY_KP_Right: (1, 0), Gdk.KEY_KP_Up: (0, -1), Gdk.KEY_KP_Down: (0, 1)}


class Memory:
    """What is started often and what the person has hidden: ~/.local/state/orion/apps.json

    Every start counts one point, and points lose half of their worth in ten days. So the first places follow the
    person's days, and what was used a lot last year makes room by itself."""
    HALF = 10 * 86400

    def __init__(self, file=None):
        state = os.environ.get("XDG_STATE_HOME") or os.path.join(os.path.expanduser("~"), ".local", "state")
        self.file = file or os.path.join(state, "orion", "apps.json")
        self.used, self.hidden = {}, []
        try:
            with open(self.file, encoding="utf-8") as f:
                data = json.load(f)
            self.hidden = [name for name in data.get("hidden", ()) if isinstance(name, str)]
            for name, (points, when) in data.get("used", {}).items():
                if 0 < points < 1e6:
                    self.used[name] = float(points), float(when)
        except (OSError, ValueError, TypeError, AttributeError):
            pass

    def points(self, name):
        points, when = self.used.get(name, (0.0, 0.0))
        return points * .5 ** (max(0.0, time.time() - when) / self.HALF)

    def often(self):
        """Names in the order of use, without those that have faded away."""
        worth = {name: self.points(name) for name in self.used}
        return sorted((name for name in worth if worth[name] > .1), key=lambda name: (-worth[name], name))

    def count(self, name):
        self.used[name] = self.points(name) + 1, time.time()
        self.save()

    def hide(self, name, on=True):
        self.hidden = [n for n in self.hidden if n != name] + ([name] if on else [])
        self.save()

    def save(self):
        """Only starts and hiding come here, so the card of the Pi is written to a few times a day."""
        data = {"used": {name: [round(self.used[name][0], 3), int(self.used[name][1])] for name in self.often()},
                "hidden": self.hidden}
        try:
            os.makedirs(os.path.dirname(self.file), exist_ok=True)
            handle, temp = tempfile.mkstemp(dir=os.path.dirname(self.file), prefix=".apps-")
            with os.fdopen(handle, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)
            os.replace(temp, self.file)
        except OSError:
            pass


class Sliding(Gtk.DrawingArea):
    """Something longer than its place, drawn by hand. A finger or the mouse pushes it and it runs out softly, the wheel
    turns it, a short press picks, a long or a right one asks for the menu. It stops at the ends without a bounce."""
    SLIP, LONG = 9, 450  # pixels before a press becomes a push; milliseconds before it asks for a menu
    RUN, GO = 4.2, 15
    MENU = False
    WHEEL = {Gdk.ScrollDirection.UP: (0, -1), Gdk.ScrollDirection.DOWN: (0, 1),
             Gdk.ScrollDirection.LEFT: (-1, 0), Gdk.ScrollDirection.RIGHT: (1, 0)}

    def __init__(self, upright):
        super().__init__()
        self.upright, self.wide, self.high, self.strength = upright, 1, 1, 1.0
        self.fades, self.notch = (24, 24), 90
        self.at = self.goal = self.wish = self.end = 0.0
        self.hover = self.pressed = -1
        self._down, self._pushing, self._trail = None, False, []
        self._rate = self._tick = self._last = self._long = 0
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK | Gdk.EventMask.SCROLL_MASK |
                        Gdk.EventMask.SMOOTH_SCROLL_MASK | Gdk.EventMask.POINTER_MOTION_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK)
        for signal, call in (("button-press-event", self._press), ("button-release-event", self._release),
                             ("motion-notify-event", self._motion), ("leave-notify-event", self._leave),
                             ("scroll-event", lambda _area, event: self.scroll(event)), ("size-allocate", self._sized)):
            self.connect(signal, call)
        gtk_cairo.connect_draw(self, self._paint)

    # what the two kinds do in their own way
    def find(self, x, y):
        """Number of the thing at this place, or -1."""

    def draw(self, cr, start, stop):
        """Paint what lies between these two places of the window."""

    def pick(self, number):
        pass

    def ask(self, number, event):
        pass

    def miss(self):
        """A short press beside everything."""

    def sized(self):
        pass

    def rest(self, place):
        """The best place to stop, near this one."""
        return place

    # where it stands
    @property
    def length(self):
        return self.high if self.upright else self.wide

    def jump(self, place):
        self.halt()
        self.at = self.goal = self.wish = max(0.0, min(self.end, place))
        self.queue_draw()

    def go(self, place, rate=GO):
        self.goal = self.wish = max(0.0, min(self.end, place))
        self._rate = rate
        if ui.Motion.reduced or not self.get_mapped():
            if self.goal != self.at:
                self.jump(self.goal)
                self.moved()
        elif not self._tick and self.goal != self.at:
            self._last = 0
            self._tick = self.add_tick_callback(self._step)

    def halt(self):
        if self._tick:
            self.remove_tick_callback(self._tick)
            self._tick = 0
        self.goal = self.wish = self.at

    def moved(self):
        """It has moved, by a hand or by itself."""
        self.queue_draw()

    def _step(self, _area, clock):
        now = clock.get_frame_time()
        passed, self._last = min(.05, (now - self._last) / 1e6) if self._last else 1 / 60, now
        self.at += (self.goal - self.at) * (1 - math.exp(-self._rate * passed))
        if abs(self.goal - self.at) < .5:
            self.at, self._tick = self.goal, 0
        self.moved()
        return bool(self._tick)

    def _sized(self, _area, box):
        if (box.width, box.height) != (self.wide, self.high):
            self.wide, self.high = box.width, box.height
            self.sized()

    # drawing
    def ink(self, cr, red, green, blue, alpha=1.0):
        """A colour, as strong as the window is just now. Painting everything lighter is far cheaper than fading a finished
        picture of the whole screen: at 1920 x 1080 a frame of the fade costs no more than any other."""
        cr.set_source_rgba(red, green, blue, alpha * self.strength)

    def snap(self, value):
        """The nearest whole pixel of the screen: there pictures and letters stay sharp."""
        scale = self.get_scale_factor()
        return round(value * scale) / scale

    def _paint(self, cr):
        length, (near, far) = self.length, self.fades
        first, last = min(1.0, self.at / near), min(1.0, (self.end - self.at) / far)
        self._part(cr, near if first else 0, length - (far if last else 0))
        if first:
            self._part(cr, 0, near, (1 - first, 1))
        if last:
            self._part(cr, length - far, length, (1, 1 - last))
        return True

    def _part(self, cr, start, stop, fade=None):
        cr.save()
        cr.rectangle(*((0, start, self.wide, stop - start) if self.upright else (start, 0, stop - start, self.high)))
        cr.clip()
        if fade:
            cr.push_group()
        self.draw(cr, start, stop)
        if fade:
            cr.pop_group_to_source()
            mask = cairo.LinearGradient(*((0, start, 0, stop) if self.upright else (start, 0, stop, 0)))
            mask.add_color_stop_rgba(0, 0, 0, 0, fade[0])
            mask.add_color_stop_rgba(1, 0, 0, 0, fade[1])
            cr.mask(mask)
        cr.restore()

    # pointer and finger
    def _press(self, _area, event):
        if event.type != Gdk.EventType.BUTTON_PRESS:  # GTK also reports the second one of a double click
            return True
        number = self.find(event.x, event.y)
        if event.button == 3 and number >= 0:
            self._rest()
            self.ask(number, event)
        if event.button != 1:
            return True
        running = abs(self.goal - self.at) > 4
        if running:
            self.halt()
        self._down, self._pushing, self._trail = (event.x, event.y, number, running), False, []
        if number >= 0 and not running:
            self.pressed = number
            if self.MENU:
                self._long = GLib.timeout_add(self.LONG, self._held, number, event.copy())
        self.queue_draw()
        return True

    def _held(self, number, event):
        self._long = 0
        self._rest()
        self.ask(number, event)
        return False

    def _rest(self):
        """No press, no push, nothing lit."""
        if self._long:
            GLib.source_remove(self._long)
        self._down, self._pushing, self._long, self.pressed, self.hover = None, False, 0, -1, -1
        self.queue_draw()

    def _motion(self, _area, event):
        place = event.y if self.upright else event.x
        if self._down and not self._pushing and math.hypot(event.x - self._down[0], event.y - self._down[1]) > self.SLIP:
            number = self._down[2]
            self._rest()
            self._down, self._pushing, self._from = (event.x, event.y, number, True), True, place
        if self._pushing:
            self.at = self.goal = max(0.0, min(self.end, self.at + self._from - place))
            self._trail = [(t, way) for t, way in self._trail if event.time - t < 90] + [(event.time, self._from - place)]
            self._from = place
            self.moved()
        elif not self._down:
            self.point(self.find(event.x, event.y))
        return True

    def point(self, number):
        """The pointer is over this one."""
        if number != self.hover:
            self.hover = number
            self.queue_draw()

    def _leave(self, _area, _event):
        if not self._down:
            self.point(-1)

    def _release(self, _area, event):
        if event.button != 1 or not self._down:
            return True
        (_, _, number, running), pushed = self._down, self._pushing
        trail = [(t, way) for t, way in self._trail if event.time - t < 90]
        lit = self.hover
        self._rest()
        if pushed:
            speed = 0
            if len(trail) > 1 and event.time > trail[0][0]:
                speed = sum(way for _, way in trail[1:]) / (event.time - trail[0][0]) * 1000
            fast = abs(speed) > 80
            self.go(self.rest(self.at + speed / self.RUN * fast), self.RUN if fast else self.GO)
        elif running:
            self.go(self.rest(self.at))
        elif number == self.find(event.x, event.y):
            self.point(lit)
            self.pick(number) if number >= 0 else self.miss()
        return True

    def scroll(self, event):
        """The wheel, or two fingers on a touch pad."""
        if not self.end or event.get_pointer_emulated():
            return False
        _, across, down = event.get_scroll_deltas()
        click = 1.5 if layer.is_wayland() else 1.0  # what GTK reports for one click of the wheel
        if event.direction in self.WHEEL:
            (across, down), click = self.WHEEL[event.direction], 1.0
        turn = down if self.upright else down or across
        device = event.get_source_device()
        if turn and device and device.get_source() == Gdk.InputSource.TOUCHPAD:
            self.go(self.goal + turn * 40, 30)
        elif turn:
            wish = self.wish + turn / click * self.notch
            self.go(self.rest(wish))
            self.wish = max(0.0, min(self.end, wish))
        elif event.is_scroll_stop_event():
            self.go(self.rest(self.goal), self.RUN)
        self.point(-1)
        return True


class Program:
    """One place among the programs. Its name is set in type and its icon is drawn when they are first needed."""
    __slots__ = "app", "key", "name", "note", "text", "side", "picture"

    def __init__(self, app, note):
        self.app, self.key, self.note = app, short_id(app), note
        self.name = " ".join((app.get_display_name() or app.get_name() or self.key).split())
        self.text = self.side = self.picture = None


class Programs(Sliding):
    """The programs: a grid with the names below the icons, or a list with the names beside them."""
    GAP = 21
    HEAD = 34
    PEEK = 12
    MENU = True

    def __init__(self, board, listed):
        super().__init__(upright=True)
        self.board, self.listed = board, listed
        self.shown, self.lead, self.rows = [], 0, []
        self.heads, self.stops = [], []
        self.chosen = -1
        self.columns, self.icon, self.cell, self.above, self.size = 1, 48, (150, 110), 8, 1.0
        self.bar = ui.Motion(self, lambda _value: self.queue_draw())
        self._bar_timer = 0
        self.get_accessible().set_name("Programs")
        self.connect("unmap", lambda *_: self._bar_gone())

    # sizes
    def fit(self, wide, high, icon, size):
        """wide, high: the room between the margins; size: 1.0 = normal letters."""
        self.icon, self.size = icon, size
        if self.listed:
            least = max(40, 22 * size + 18)
            self.columns, body = 1, icon
            self.cell = wide, int(min(1.2 * least, high / (max(1, int(high / least - .5)) + .5)))
        else:
            wanted = icon + 88 * size
            self.columns = max(2, min(8, int(wide / wanted)))
            body = icon + 4 + 2 * ui.layout("Orion", 13 * size).get_pixel_size()[1]
            room, air = high - self.GAP - self.PEEK + body / 2, 8 + 24 * min(1.0, max(0.0, (high - 340) / 460))
            rows = max(1, int(room / (body + air) - .5))
            self.cell = int(min(wide / self.columns, wanted * 1.12)), int(max(body + 8, min(body * 1.45, room / (rows + .5))))
        self.above = (self.cell[1] - body) // 2
        self.fades, self.notch = (max(6, self.above), 28), self.cell[1] * (2 if self.listed else 1)

    @property
    def content(self):
        """Width of the grid: header and foot line up with it."""
        return self.cell[0] * self.columns

    @property
    def left(self):
        return (self.wide - self.content) // 2

    def sized(self):
        self._reach()
        self.queue_draw()

    def _reach(self):
        """The last place to stop: a row begins at the top edge there as well, so no name is ever cut at rest."""
        full = self.rows[-1][0] + self.cell[1] if self.rows else 0
        self.end = float(self._top_for(full)) if full > self.high else 0.0
        self.jump(self.goal)

    def _top_for(self, bottom):
        """The first row that can stand at the top edge while everything down to `bottom` is in sight."""
        return next((y for y in self.stops if bottom - y <= self.high - self.PEEK / 2), self.stops[-1])

    def rest(self, place):
        return min(self.stops, key=lambda y: abs(y - place), default=0)

    def show_programs(self, programs, lead=0, chosen=-1, heads=()):
        """The first `lead` programs stand apart in rows of their own. heads: [(number of its first program, words), ...]
        cuts all of them into parts, each below a line with its name."""
        self.shown, self.lead, self.chosen, self.hover, self.pressed = programs, lead, chosen, -1, -1
        self.rows, self.heads, self.stops, y = [], [], [], 0
        starts = [start for start, _ in heads] or ([0, lead] if lead else [0])
        head = round(self.HEAD * self.size) if heads else 0
        for number, (start, stop) in enumerate(zip(starts, [*starts[1:], len(programs)])):
            if heads:
                self.heads.append((y, ui.layout(heads[number][1], 13 * self.size)))
            elif start:
                y += self.GAP
            for first in range(start, stop, self.columns):
                top = first == start and head
                self.stops.append(y)
                self.rows.append((y + top, first, min(self.columns, stop - first)))
                y += top + self.cell[1]
        self.lead = 0 if heads else lead
        self.goal = 0
        self._reach()

    def place(self, number):
        """(x, y, width, height) of a program in the window as it stands now."""
        for y, first, count in self.rows:
            if first <= number < first + count:
                return self.left + (number - first) * self.cell[0], y - self.snap(self.at), *self.cell
        return None

    def find(self, x, y):
        column = int((x - self.left) // self.cell[0])
        for top, first, count in self.rows:
            if 0 <= y + self.at - top < self.cell[1] and 0 <= column < count:
                return first + column
        return -1

    # keys
    def step(self, across, down):
        """One place in this direction. Moves on from the first one when nothing is chosen yet."""
        if not self.shown:
            return
        if self.chosen < 0:
            return self.choose(0)
        row = next(n for n, (_, first, count) in enumerate(self.rows) if first <= self.chosen < first + count)
        column = self.chosen - self.rows[row][1]
        if down:
            _, first, count = self.rows[max(0, min(len(self.rows) - 1, row + down))]
            self.choose(first + min(column, count - 1))
        else:
            self.choose(max(0, min(len(self.shown) - 1, self.chosen + across)))

    def choose(self, number):
        self.chosen = number
        if number >= 0:
            self.hover = -1
            self.get_accessible().set_name(self.shown[number].name)
            row = next(n for n, (_, first, count) in enumerate(self.rows) if first <= number < first + count)
            y = self.rows[row][0]
            if self.stops[row] < self.goal:
                self.go(self.stops[row])
            elif y + self.cell[1] - self.goal > self.high - self.PEEK / 2:
                self.go(self._top_for(y + self.cell[1]))
        self.queue_draw()

    # moving
    def moved(self):
        super().moved()
        if self.end and self.get_mapped():
            self.bar.stop()
            self.bar.value = 1.0
            if self._bar_timer:
                GLib.source_remove(self._bar_timer)
            self._bar_timer = GLib.timeout_add(700, self._bar_gone)

    def _bar_gone(self):
        if self._bar_timer:
            GLib.source_remove(self._bar_timer)
        self._bar_timer = 0
        self.bar.to(0.0, T.MEDIUM)
        return False

    # drawing
    def draw(self, cr, start, stop):
        at, (wide, high) = self.snap(self.at), self.cell
        for y, first, count in self.rows:
            if start - high < y - at < stop:
                for number in range(first, first + count):
                    self._cell(cr, number, self.left + (number - first) * wide, y - at)
        for y, text in self.heads:
            w, h = text.get_pixel_size()
            y += round(self.HEAD * self.size / 2) - at
            if start - h < y < stop + h:
                x = self.left + (self.INSET if self.listed else 10)
                self.ink(cr, *T.rgb(T.MUTED))
                gtk_cairo.text(cr, text, x, y - h // 2)
                cr.rectangle(x + w + 14, y, max(0, self.left + self.content - 8 - x - w - 14), 1)
                self.ink(cr, 1, 1, 1, .07)
                cr.fill()
        if self.lead and self.lead < len(self.shown):
            y = self.rows[math.ceil(self.lead / self.columns)][0] - self.GAP / 2 - at
            cr.rectangle(self.left + 4, math.floor(y), self.content - 8, 1)
            self.ink(cr, 1, 1, 1, .07)
            cr.fill()
        if self.end and self.bar.value > 0:
            long = max(36, self.high * self.high / (self.end + self.high))
            ui.rounded(cr, min(self.wide - 4, self.left + self.content + 6), 4 + (self.high - 8 - long) * self.at / self.end, 3, long, 1.5)
            self.ink(cr, 1, 1, 1, .22 * self.bar.value)
            cr.fill()

    def _cell(self, cr, number, x, y):
        program, (wide, high), icon = self.shown[number], self.cell, self.icon
        if number in (self.chosen, self.hover, self.pressed):
            wash, edge = (T.rgba(T.ACCENT, .12), (.63, .82, .9, .34)) if number == self.chosen else ((1, 1, 1, .045), (1, 1, 1, .075))
            across, down, radius = (0, 0, T.R_BUTTON) if self.listed else (4, 2, T.R_CARD)
            ui.rounded(cr, x + across, y + down, wide - 2 * across, high - 2 * down, radius)
            self.ink(cr, *wash[:3], wash[3] + .05 * (number == self.pressed))
            cr.fill()
            ui.rounded(cr, x + across + .5, y + down + .5, wide - 2 * across - 1, high - 2 * down - 1, radius - .5)
            self.ink(cr, *edge)
            cr.set_line_width(1)
            cr.stroke()
        at = (x + self.INSET, y + (high - icon) // 2) if self.listed else (x + (wide - icon) // 2, y + self.above)
        picture = self.board.picture(program)
        if picture:
            cr.set_source_surface(picture, *at)
            cr.paint_with_alpha(self.strength)
        else:
            ui.rounded(cr, *(v + icon / 16 for v in at), icon * .875, icon * .875, icon * .2)
            self.ink(cr, 1, 1, 1, .05)
            cr.fill()
        if program.text is None:
            self._set(program)
        self.ink(cr, *T.rgb(T.TEXT))
        if not self.listed:
            return gtk_cairo.text(cr, program.text, x + 10, y + self.above + icon + 4)
        gtk_cairo.text(cr, program.text, x + self.words_at, y + (high - program.text.get_pixel_size()[1]) // 2)
        if program.side and not self.board.group and not self.heads:
            w, h = program.side.get_pixel_size()
            self.ink(cr, *T.rgb(T.MUTED))
            gtk_cairo.text(cr, program.side, x + wide - 14 - w, y + (high - h) // 2)
        return None

    INSET = 12

    @property
    def words_at(self):
        """Where the names start in the list."""
        return self.INSET + self.icon + 14

    def _set(self, program):
        """Set the name in type: two lines in the grid, one in the list with the category at the end of the line."""
        wide = self.cell[0]
        if self.listed:
            program.side = ui.layout(program.note, 12 * self.size)
            program.text = self._line(program.name, 14 * self.size, wide - self.words_at - 14 - program.side.get_pixel_size()[0] - 14)
            return
        program.text = ui.layout(program.name, 13 * self.size)
        program.text.set_width((wide - 20) * Pango.SCALE)
        program.text.set_alignment(Pango.Alignment.CENTER)
        program.text.set_wrap(Pango.WrapMode.WORD_CHAR)
        program.text.set_height(-2)
        program.text.set_ellipsize(Pango.EllipsizeMode.END)

    @staticmethod
    def _line(string, size, room):
        """One line; it only gets a width when it has to be cut, so that Arabic and Hebrew names also start at the icon."""
        words = ui.layout(string, size)
        return words if words.get_pixel_size()[0] <= room else ui.layout(string, size, width=max(20, room))

    # answers
    def pick(self, number):
        self.board.start(self.shown[number])

    def ask(self, number, event):
        self.board.menu(number, event)

    def miss(self):
        self.board.beside()


class Words(Sliding):
    """The categories as quiet words in one line. A hairline under the chosen one glides along."""
    PAD = 14

    def __init__(self, on_pick, on_miss, inset=0):
        super().__init__(upright=False)
        self.on_pick, self.miss, self.items, self.chosen, self.quiet = on_pick, on_miss, [], "", False
        self.inset = inset
        self.middle, self.size, self.places = True, 1.0, []
        self.line = [0.0, 0.0]
        self.motion = ui.Motion(self, self._glide)
        self.set_can_focus(True)
        self.notch = 120
        self.get_accessible().set_name("Categories")
        for signal in ("focus-in-event", "focus-out-event"):
            self.connect(signal, lambda *_: self.queue_draw())

    def fit(self, size, middle):
        self.size, self.middle = size, middle
        self.set_size_request(-1, 40)
        self.show_words([(key, string) for key, string, _ in self.items])

    def show_words(self, words):
        """[(key, words), ...]"""
        self.items = [(key, string, ui.layout(string, 14 * self.size)) for key, string in words]
        self.sized()

    def sized(self):
        """The first letter stands at the left edge. In the full style a short line stands in the middle, and one that
        nearly fits is made to fit exactly, so that the last letter stands at the right edge."""
        widths, pad, x = [text.get_pixel_size()[0] for _, _, text in self.items], self.PAD, self.inset
        gaps = max(1, len(widths) - 1)
        if self.middle:
            fits = (self.wide - 2 * x - sum(widths)) / gaps / 2
            if .7 * self.PAD < fits < 1.5 * self.PAD:
                pad = fits
            elif fits > pad:
                x = (self.wide - sum(widths) - 2 * pad * gaps) // 2
        full = round(sum(widths) + 2 * pad * gaps) + 2 * self.inset
        self.places = []
        for wide in widths:
            self.places.append((x, wide, pad))
            x += wide + 2 * pad
        self.end = max(0.0, full - self.wide)
        self._put(now=True)

    def choose(self, key, now=False):
        self.chosen = key
        self._put(now)

    def _put(self, now=False):
        """The hairline goes to the chosen word, and the word into view."""
        x, wide = next((place[:2] for (key, *_), place in zip(self.items, self.places) if key == self.chosen), (0, 0))
        self._from, self._to = list(self.line), (x, wide)
        self.motion.stop()
        self.motion.value = 0.0
        self.motion.to(1.0, 0 if now or not self._from[1] else T.MEDIUM)
        middle = x + wide / 2 - self.wide / 2
        self.jump(middle) if now else self.go(middle)

    def _glide(self, value):
        self.line = [a + (b - a) * value for a, b in zip(self._from, self._to)]
        self.queue_draw()

    def step(self, way):
        keys = [key for key, *_ in self.items]
        place = keys.index(self.chosen) + way if self.chosen in keys else 0
        if 0 <= place < len(keys):
            self.on_pick(keys[place])

    def find(self, x, y):
        x += self.at
        return next((n for n, (start, wide, pad) in enumerate(self.places) if start - pad <= x < start + wide + pad), -1)

    def pick(self, number):
        self.on_pick(self.items[number][0])

    def draw(self, cr, start, stop):
        at, faint = self.snap(self.at), .4 if self.quiet else 1.0
        for number, ((key, _, text), (x, _, _)) in enumerate(zip(self.items, self.places)):
            lit = number == self.hover or (key == self.chosen and not self.quiet)
            self.ink(cr, *T.rgba(T.TEXT if lit else T.MUTED, 1.0 if number == self.hover else faint))
            gtk_cairo.text(cr, text, self.snap(x) - at, (self.high - text.get_pixel_size()[1]) // 2)
        if self.quiet or not self.items:
            return
        x, wide = self.line
        cr.rectangle(self.snap(x) - at, self.high - 7, self.snap(wide), 1)
        self.ink(cr, *T.rgb(T.ACCENT))
        cr.fill()
        if self.has_focus():
            ui.rounded(cr, self.snap(x) - at - 9.5, 4.5, self.snap(wide) + 19, self.high - 9, 7.5)
            self.ink(cr, .63, .82, .9, .45)
            cr.set_line_width(1)
            cr.stroke()


def face(size, scale):
    """The person's own picture ~/.face as a square with soft corners. None when there is none or it cannot be read."""
    file, given = os.path.join(os.path.expanduser("~"), ".face"), "/etc/skel/.face"
    try:
        if os.path.exists(given) and filecmp.cmp(file, given, shallow=False):
            return None  # Debian's sign, which every new account gets
        info = GdkPixbuf.Pixbuf.get_file_info(file)
        if not info[0]:
            return None
        grow = size * scale / min(info[1], info[2])
        picture = GdkPixbuf.Pixbuf.new_from_file_at_scale(file, math.ceil(info[1] * grow), math.ceil(info[2] * grow), False)
        picture = gtk_cairo.pixbuf_surface(picture.apply_embedded_orientation() or picture, scale)
    except (GLib.Error, OSError, ZeroDivisionError):
        return None
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, size * scale, size * scale)
    surface.set_device_scale(scale, scale)
    cr = cairo.Context(surface)
    ui.rounded(cr, 0, 0, size, size, T.R_BUTTON)
    cr.set_source_surface(picture, (size - picture.get_width() / scale) / 2, (size - picture.get_height() / scale) / 2)
    cr.fill()
    ui.rounded(cr, .5, .5, size - 1, size - 1, T.R_BUTTON - .5)
    cr.set_source_rgba(1, 1, 1, .14)
    cr.set_line_width(1)
    cr.stroke()
    return surface


class Board:
    """What both styles show: search, categories, programs, and a foot line with the person and four doors."""
    HANG = 13
    #                                           so that the signs themselves line up with the grid

    def __init__(self, launcher, window, full):
        self.launcher, self.core, self.memory, self.window, self.full = launcher, launcher.core, launcher.memory, window, full
        self.seen, self.programs, self.groups, self.group, self.command = None, {}, [], "", ""
        self.steering = False
        self.scale, self.filler, self.drawn, self.person = 1, 0, 0, None
        self.list = Programs(self, listed=not full)
        self.words = Words(self.enter, self.beside, 10 if full else 14)
        self.field, looking = self._search()
        self.head = ui.box(False, 16)
        if full:
            name = ui.label("Orion", "headline")
            name.set_margin_start(self.HANG)
            shut = ui.button(None, "flat round", ui.Sign("x-lg", 14, T.MUTED), on_click=self.leave, tip="Close")
            shut.set_size_request(44, 40)
            shut.set_valign(Gtk.Align.CENTER)
            self.head.pack_start(name, False, False, 0)
            self.head.set_center_widget(looking)
            self.head.pack_end(shut, False, False, 0)
        else:
            self.head.pack_start(looking, True, True, 0)
        self.none = self._nothing()
        self.pages = Gtk.Stack(vexpand=True, hexpand=True)
        self.pages.add_named(self.list, "programs")
        self.pages.add_named(self.none, "none")
        self.foot = self._foot()
        self.root = ui.box(True, 0, self.head, self.words)
        self.root.pack_start(self.pages, True, True, 0)
        self.root.pack_start(self.foot, False, False, 0)
        self.root.show_all()
        self.link = self.core.icons.theme.connect("changed", lambda *_: self.forget())
        self.listen(window)

    def listen(self, window):
        """The wheel turns the programs wherever the pointer stands, for example still on the star that opened this."""
        window.add_events(Gdk.EventMask.SCROLL_MASK | Gdk.EventMask.SMOOTH_SCROLL_MASK)
        window.connect("scroll-event", lambda _w, event: self.list.scroll(event))

    def destroy(self):
        self.core.icons.theme.disconnect(self.link)
        if self.filler:
            GLib.source_remove(self.filler)

    # parts

    def _search(self):
        field = Gtk.Entry(placeholder_text="Search programs")
        field.get_accessible().set_name("Search programs")
        room = Gtk.CssProvider()
        room.load_from_data(b"entry { padding-left: 40px; padding-right: 36px; }")
        field.get_style_context().add_provider(room, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 20)
        field.connect("changed", lambda *_: self.fill())
        glass = ui.Sign("search", 15, T.MUTED)
        glass.set_halign(Gtk.Align.START)
        glass.set_margin_start(14)
        self.wipe = ui.button(None, "flat round", ui.Sign("x-lg", 11, T.MUTED), on_click=self.clear, tip="Clear")
        self.wipe.set_halign(Gtk.Align.END)
        self.wipe.set_valign(Gtk.Align.CENTER)
        self.wipe.set_can_focus(False)
        self.wipe.show_all()
        self.wipe.set_no_show_all(True)
        both = Gtk.Overlay()
        both.add(field)
        both.add_overlay(glass)
        both.add_overlay(self.wipe)
        both.set_overlay_pass_through(glass, True)
        return field, both

    def _nothing(self):
        """The page for an empty result: one sentence, and the way to run what was typed."""
        self.sentence, self.run_words = ui.label("", "headline", align=.5), ui.label("")
        self.run = Gtk.Button(halign=Gtk.Align.CENTER)
        self.run.get_style_context().add_class("primary")
        self.run.add(ui.box(False, 10, ui.Sign("terminal", 16), self.run_words))
        self.run.connect("clicked", lambda *_: self.run_text())
        page = ui.box(True, 16, self.sentence, self.run)
        page.set_valign(Gtk.Align.START)
        page.set_margin_start(16)
        page.set_margin_end(16)
        return page

    def _foot(self):
        self.owner = ui.box(False)
        self.notice = ui.label("", "muted", align=.5)
        doors = ui.box(False, 4)
        for sign, word in (("images", "Wallpapers"), ("gear", "Settings"), ("lock", "Lock"), ("power", "Power")):
            door = ui.button(None, "flat round", ui.Sign(sign, 18), on_click=lambda w=word: self.go_to(w.lower()), tip=word)
            door.set_size_request(44, 44)
            doors.pack_start(door, False, False, 0)
        foot = ui.box(False, 16, self.owner)
        foot.pack_start(self.notice, True, True, 0)
        foot.pack_end(doors, False, False, 0)
        return foot

    def _owner(self):
        """The person's picture and name; without a picture the plain star."""
        try:
            stamp = os.stat(os.path.join(os.path.expanduser("~"), ".face")).st_mtime
        except OSError:
            stamp = 0
        person = GLib.get_real_name(), stamp, self.scale, self.list.icon
        if person == self.person:
            return
        self.person, picture = person, face(32, self.scale)
        side = 2 * Programs.INSET + self.list.icon if self.list.listed else 32 if picture else 20

        def paint(cr, w, h):
            if picture:
                cr.set_source_surface(picture, (w - 32) // 2, (h - 32) // 2)
                cr.paint()
            else:
                ui.star(cr, w / 2, h / 2, 20)
        name = ui.label(person[0] if person[0] not in ("", "Unknown") else GLib.get_user_name())
        name.set_margin_start(self.list.words_at - side if self.list.listed else 12 if picture else 10)
        for child in self.owner.get_children():
            child.destroy()
        for child in (ui.picture(paint, side, 32), name):
            self.owner.pack_start(child, False, False, 0)
        self.owner.set_margin_start(self.HANG if self.full else 0)
        self.owner.show_all()

    # sizes

    def fit(self, wide, high, scale, tight=False):
        """Everything for a place of this size. tight: the on-screen keyboard is out, only search and programs stay."""
        size, own = self.core.config["look.size"] / 100, self.core.config["launcher.icons"]
        before = self.scale, self.list.icon, self.list.cell, self.list.size
        self.scale = scale
        self.words.set_visible(not tight)
        self.foot.set_visible(not tight)
        self.field.set_size_request(-1, 40)
        if self.full:
            room = min(wide * .6, high)
            icon = own or round((48 if room < 600 else 64 if room < 1000 else 72 if room < 1400 else 96) * size / 4) * 4
            grow = max(0.0, min(1.0, (high - 480) / 600))
            self.words.fit(size, middle=True)
            for part, above, below in ((self.head, 8 + 48 * grow, 8 * tight), (self.words, 16 * grow, 16 * grow),
                                       (self.foot, 12 * grow, 8 + 32 * grow)):
                part.set_margin_top(round(above / 4) * 4)
                part.set_margin_bottom(round(below / 4) * 4)
            room = high - self.around()
            self.list.fit(wide - 2 * max(24, round(wide * .05 / 4) * 4), room, icon, size)
            edge = (wide - self.list.content) // 2 + 4
            for part, out in ((self.head, self.HANG), (self.words, self.words.inset), (self.foot, self.HANG)):
                part.set_margin_start(edge - out)
                part.set_margin_end(edge - out)
            self.field.set_size_request(max(160, min(round(400 + 60 * grow), wide - 2 * edge - 232)), 40)
        else:
            self.words.fit(size, middle=False)
            self.head.set_margin_bottom(8 * tight)
            self.words.set_margin_top(4)
            self.foot.set_margin_top(4)
            room = high - self.around()
            self.list.fit(wide, room, min(own, 40) if own else round(28 * size / 2) * 2, size)
        self.none.set_margin_top(round(max(8, room * .24 - 20)))
        if before != (self.scale, self.list.icon, self.list.cell, self.list.size):
            self.forget()

    def around(self):
        """Height of everything above and below the programs."""
        return sum(part.get_preferred_height()[1] for part in (self.head, self.words, self.foot) if part.get_visible())

    def forget(self):
        """Names and icons have to be drawn again: another size, scale or icon theme."""
        for program in self.programs.values():
            program.text = program.side = program.picture = None
        self.load()

    def fade(self, strength):
        """0 = not there, 1 = there. Only the small parts are faded as pictures; see Sliding.ink()."""
        self.list.strength = self.words.strength = strength
        for part in (self.head, self.none, self.foot):
            part.set_opacity(strength)
        self.window.queue_draw()

    # content

    def gather(self):
        """Take over the installed programs. Nothing to do as long as they are the same."""
        apps = self.core.apps
        if self.seen is not apps.visible:
            self.seen = apps.visible
            self.groups = [(name, [Program(app, name) for app in members]) for name, _, members in apps.groups()]
            self.programs = {program.key: program for _, members in self.groups for program in members}
            self.load()

    def _categories(self):
        hidden = set(self.memory.hidden)
        words = [("", "All")] + [(name, name) for name, members in self.groups if any(p.key not in hidden for p in members)]
        return words + ([(HIDDEN, "Hidden")] if hidden & set(self.programs) else [])

    def reset(self):
        """As it looks when it opens: everything, from the start."""
        self.gather()
        self._owner()
        self.tell("")
        self.group = ""
        self.words.show_words(self._categories())
        self.words.choose("", now=True)
        self.field.set_text("")
        self.fill()

    def refresh(self):
        """Programs came or went, or one was hidden: show the same place again."""
        at = self.list.at
        self.gather()
        words = self._categories()
        if self.group not in [key for key, _ in words]:
            self.group = ""
        self.words.show_words(words)
        self.words.choose(self.group, now=True)
        self.fill()
        self.list.jump(at)

    def enter(self, group):
        """A category was picked."""
        self.group = group
        self.words.choose(group)
        if self.field.get_text():
            self.field.set_text("")
        else:
            self.fill()

    def fill(self):
        """Show what the search field and the category ask for."""
        text, points = " ".join(self.field.get_text().split()), self.memory.points
        heads = []
        shown, lead = [p for p in self.programs.values() if (p.key in self.memory.hidden) == (self.group == HIDDEN and not text)], 0
        if text:
            place = {short_id(app): n for n, app in enumerate(self.core.apps.search(text))}
            shown = sorted((p for p in shown if p.key in place), key=lambda p: place[p.key])
            low = text.casefold()
            shown.sort(key=lambda p: -points(p.key) if " " + low in " " + p.name.casefold() else 1)
        elif self.group in ("", HIDDEN):
            shown.sort(key=lambda p: p.name.casefold())
            if not self.group:
                block = 5 if self.list.listed else self.list.columns
                often = [self.programs[key] for key in self.memory.often() if self.programs.get(key) in shown][:block]
                if self.core.config["launcher.order"] == "categories":
                    parts = [("Often used", often if self.list.listed or len(often) == block else [])]
                    parts += [(name, [p for p in shown if p.note == name]) for name, _ in self.groups]
                    shown = []
                    for name, members in parts:
                        if members:
                            heads.append((len(shown), name))
                            shown += members
                else:
                    shown = often + [p for p in shown if p not in often]
                    lead = len(often) if self.list.listed or len(often) == block else 0
        else:
            shown = [p for p in shown if p.note == self.group]
        self.steering = False
        self.wipe.set_visible(bool(self.field.get_text()))
        if self.words.quiet != bool(text):
            self.words.quiet = bool(text)
            self.words.queue_draw()
        self.list.show_programs(shown, lead, 0 if text and shown else -1, heads)
        self.command = "" if shown else self._runs(text)
        if not shown:
            self.sentence.set_text("No program is called %s" % text if text else "There is nothing here")
            self.run_words.set_text("Run %s" % self.command)
            self.run.set_visible(bool(self.command))
        self.pages.set_visible_child_name("programs" if shown else "none")

    @staticmethod
    def _runs(text):
        """What Enter runs when no program is called like that: only something that is on the PATH."""
        first = text.split(" ")[0]
        return text if first and "/" not in first and shutil.which(first) else ""

    # icons

    def picture(self, program):
        if program.picture is None:
            self.load()
        return program.picture

    def load(self):
        """Icons are drawn from vector files, a few milliseconds each. They come one after another while nothing else is
        to do, those on the screen first, so that nobody ever waits for them."""
        if not self.filler:
            self.filler = GLib.idle_add(self._load)

    def _load(self):
        now, size = time.monotonic(), self.list.icon
        if now > self.drawn + .08:
            self.drawn = now
            self.list.queue_draw()
        for program in (*self.list.shown[:self.list.columns * 8], *self.programs.values()):
            if program.picture is None:
                program.picture = self.core.icons.app(program.app, size, self.scale)
                if time.monotonic() > now + .01:
                    return True
        self.list.queue_draw()
        self.filler = 0
        return False

    # doing something

    def leave(self):
        self.launcher.close()

    def go_to(self, place):
        self.leave()
        self.core.orion(place)

    def beside(self):
        """A click where nothing is: over the whole screen it closes, in a card it does not matter."""
        if self.full:
            self.leave()

    def clear(self):
        self.field.set_text("")
        self.window.set_focus(None)

    def tell(self, words):
        """Something went wrong: a line in the foot says so."""
        self.notice.set_text(words)
        self.notice.set_tooltip_text(words or None)

    def start(self, program, action=None, moment=Gdk.CURRENT_TIME):
        if not self.launcher.is_open:
            return
        try:
            self.core.apps.launch(program.app, action=action, time=moment)
        except (GLib.Error, TypeError) as problem:
            return self.tell("%s did not start: %s" % (program.name, getattr(problem, "message", "its file is damaged")))
        self.launcher.count(program.key)
        self.launcher.on_start(program.key)
        self.leave()

    def run_text(self):
        """A command typed by hand runs in the terminal, which stays open to show what it said."""
        if not self.command or not self.launcher.is_open:
            return
        words = "sh", "-c", self.command + "; exec ${SHELL:-/bin/sh}"
        for terminal in (("lxterminal", "-e"), ("x-terminal-emulator", "-e"), ("foot",), ("konsole", "-e"),
                         ("gnome-terminal", "--"), ("xfce4-terminal", "-x"), ("xterm", "-e")):
            if shutil.which(terminal[0]) and self.core.run(*terminal, *words):
                return self.leave()
        self.tell("There is no terminal to run it in")

    # the menu of a program

    def menu(self, number, event=None):
        program, now = self.list.shown[number], event.get_time() if event else Gtk.get_current_event_time()
        apps, config, hidden = self.core.apps, self.core.config, program.key in self.memory.hidden
        kept = program.key in apps.pinned(config)
        rows = [("Open", lambda: self.start(program, moment=now))]
        rows += [(program.app.get_action_name(a), lambda a=a: self.start(program, a, now)) for a in program.app.list_actions()]
        rows += [None, ("Remove from the dock" if kept else "Keep in the dock", lambda: apps.pin(config, program.key, not kept)),
                 ("Show again" if hidden else "Hide", lambda: self.hide(program, not hidden))]
        menu = Gtk.Menu()
        menu.get_style_context().add_class("orion")
        menu.set_reserve_toggle_size(False)
        for row in rows:
            entry = Gtk.MenuItem(label=row[0]) if row else Gtk.SeparatorMenuItem()
            if row:
                entry.connect("activate", lambda _e, call=row[1]: call())
            menu.append(entry)
        menu.attach_to_widget(self.list)
        menu.show_all()
        self.list.pressed = number
        self.list.queue_draw()

        def closed(_menu):
            self.list.pressed = -1
            self.list.queue_draw()
            GLib.idle_add(menu.destroy)
        menu.connect("deactivate", closed)
        if event and event.button == 3:
            return menu.popup_at_pointer(event)
        if event:
            def swallow(_menu, _event):
                menu.disconnect(first)
                return True
            first = menu.connect("button-release-event", swallow)
        x, y, wide, high = self.list.place(number)
        place = Gdk.Rectangle()
        place.x, place.y, place.width, place.height = (int(v) for v in (x + wide * .3, y + high * .3, wide * .4, high * .4))
        return menu.popup_at_rect(self.list.get_window(), place, Gdk.Gravity.SOUTH_EAST, Gdk.Gravity.NORTH_WEST, event)

    @staticmethod
    def drop_menu():
        """The launcher closes. A menu that stayed open would swallow the first click of the next time."""
        menu = Gtk.grab_get_current()
        if isinstance(menu, Gtk.MenuShell):
            menu.deactivate()

    def hide(self, program, on):
        self.memory.hide(program.key, on)
        self.refresh()

    # keys

    def key(self, event):
        """Every key of the window comes here first. True = it is done."""
        key, focus = event.keyval, self.window.get_focus()
        held = event.state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.MOD1_MASK | Gdk.ModifierType.SUPER_MASK)
        if key == Gdk.KEY_Escape:
            self.clear() if self.field.get_text() else self.leave()
            return True
        if focus not in (None, self.field, self.words):
            if key in ARROWS and ARROWS[key][1] < 0:
                self.window.set_focus(None)
                return True
            return self._type(event, held)
        if key in ENTER:
            if self.command:
                self.run_text()
            elif self.list.chosen >= 0:
                self.start(self.list.shown[self.list.chosen], moment=event.time)
            return True
        if key == Gdk.KEY_Menu or (key == Gdk.KEY_F10 and event.state & Gdk.ModifierType.SHIFT_MASK):
            if self.list.chosen >= 0:
                self.menu(self.list.chosen)
            return True
        if key in ARROWS and not held:
            across, down = ARROWS[key]
            if focus is self.words and across:
                self.words.step(across)
                return True
            if focus is self.words:
                self.window.set_focus(None)
            if across and self.field.get_text() and not self.steering:
                return False
            self.steering = True
            self.list.step(across, down)
            return True
        if key in (Gdk.KEY_Page_Down, Gdk.KEY_Page_Up, Gdk.KEY_KP_Page_Down, Gdk.KEY_KP_Page_Up):
            rows = max(1, int(self.list.high / self.list.cell[1]))
            self.list.step(0, rows if key in (Gdk.KEY_Page_Down, Gdk.KEY_KP_Page_Down) else -rows)
            return True
        if key in (Gdk.KEY_Home, Gdk.KEY_End) and self.list.shown and (self.steering or not self.field.get_text()):
            self.list.choose(0 if key == Gdk.KEY_Home else len(self.list.shown) - 1)
            return True
        return self._type(event, held)

    def _type(self, event, held):
        """Letters go to the search field wherever the focus is."""
        if self.field.has_focus():
            return False
        letter = Gdk.keyval_to_unicode(event.keyval)
        dead = (Gdk.keyval_name(event.keyval) or "").startswith(("dead_", "Multi_key"))
        paste = held == Gdk.ModifierType.CONTROL_MASK and event.keyval in (Gdk.KEY_v, Gdk.KEY_V)
        if paste or (not held and (letter > 32 and letter != 127 or dead or (event.keyval == Gdk.KEY_BackSpace and self.field.get_text()))):
            self.field.grab_focus_without_selecting()
            self.field.set_position(-1)
            return self.window.propagate_key_event(event)
        return False


class Typing:
    """Is the on-screen keyboard out? The launcher ignores the room that bars reserve and would cover it, so it has to make
    room as long as the keyboard is there: changed(out)."""

    def __init__(self, changed):
        self.out, self.changed, self.proxy = False, changed, None
        Gio.DBusProxy.new_for_bus(Gio.BusType.SESSION, Gio.DBusProxyFlags.DO_NOT_AUTO_START, None, "sm.puri.OSK0",
                                  "/sm/puri/OSK0", "sm.puri.OSK0", None, self._ready)

    def _ready(self, _source, result):
        try:
            self.proxy = Gio.DBusProxy.new_for_bus_finish(result)
        except GLib.Error:
            return
        for signal in ("g-properties-changed", "notify::g-name-owner"):
            self.proxy.connect(signal, self._look)
        self._look()

    def _look(self, *_):
        value = self.proxy.get_cached_property("Visible") if self.proxy.get_name_owner() else None
        out = bool(value and value.unpack())
        if out != self.out:
            self.out = out
            self.changed(out)


class Full:
    """The launcher over the whole screen: the wallpaper shows faintly through a dark veil."""
    VEIL, DENSE = .92, .985

    def __init__(self, launcher):
        self.launcher, self.is_open, self.size, self.settling = launcher, False, None, 0
        self.window = Gtk.Window(title="Orion")
        for name in ("orion", "clear"):
            self.window.get_style_context().add_class(name)
        self.alpha = layer.transparent(self.window)
        self.layer = layer.attach(self.window, "orion-launcher", layer="overlay", edges=("left", "right", "top", "bottom"), reserve=-1)
        if self.layer.kind == "plain":
            self.window.fullscreen()
        gtk_cairo.connect_draw(self.window, self._paint)
        self.window.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
        self.window.connect("key-press-event", lambda _w, event: self.board.key(event))
        self.window.connect("button-press-event", self._beside)
        self.window.connect("size-allocate", self._sized)
        self.window.connect("show", lambda window: window.set_focus(None))  # GTK gives the focus to the search field, and
        #                                                                         that would call the on-screen keyboard
        self.window.connect("notify::scale-factor", lambda *_: self.size and self._fit(*self.size))
        self.board = Board(launcher, self.window, full=True)
        self.window.add(self.board.root)
        self.motion = ui.Motion(self.window, lambda value: self.board.fade(value if self.alpha else 1.0))

    def destroy(self):
        self.motion.stop()
        if self.settling:
            GLib.source_remove(self.settling)
        self.board.destroy()
        self.window.destroy()

    def _fit(self, wide, high):
        self.size = wide, high
        self.board.fit(wide, high, self.window.get_scale_factor(), tight=self.launcher.typing.out and high < 420)
        self.board.fill()

    def make_room(self, typing):
        """The desktop shrinks windows that respect the space of others, and labwc keeps them above the keyboard."""
        self.layer.reserve(0 if typing else -1)

    def _sized(self, _window, _box):
        """Another screen size while it is open, or the on-screen keyboard has come: fit again once the window has settled."""
        if not self.settling:
            self.settling = GLib.idle_add(self._settle)

    def _settle(self):
        self.settling, box = 0, self.window.get_allocation()
        if self.window.get_mapped() and self.size != (box.width, box.height):
            self._fit(box.width, box.height)
        return False

    def _beside(self, _window, event):
        """A click where nothing is closes. A finger that just missed the search field or a door does not."""
        head, foot = self.board.head.get_allocation(), self.board.foot
        if event.y < head.y + head.height:
            self.board.field.grab_focus_without_selecting()
        elif not foot.get_visible() or event.y < foot.get_allocation().y:
            self.close()
        return True

    def prepare(self, place):
        area = place["monitor"].get_geometry()
        self.size = area.width, area.height
        self.board.fit(area.width, area.height, place["monitor"].get_scale_factor())
        self.board.reset()

    def show(self, place):
        self.prepare(place)
        self.make_room(self.launcher.typing.out)
        plug = layer.monitor_name(place["monitor"]) or ""
        self.layer.monitor(plug)
        self.layer.keyboard("exclusive")
        gtk_cairo.set_input_region(self.window, None)
        if self.layer.kind == "x11":
            self.window.resize(*self.size)
        self.is_open = True
        if plug:
            self.window.show()
        else:
            self.layer._closed = True
        self.layer.keyboard("exclusive")  # X11 gives the keys only to a window that is there
        self.motion.to(1.0, T.FAST if self.alpha else 0)

    def close(self):
        if self.is_open:
            self.is_open = False
            self.board.drop_menu()
            self.layer.keyboard("none")
            gtk_cairo.set_input_region(self.window, [])
            self.motion.to(0.0, 130 if self.alpha else 0, self._gone)

    def _gone(self):
        self.window.hide()
        self.layer._closed = False
        self.launcher.on_close()

    def _paint(self, cr):
        high, board = self.window.get_allocated_height(), self.board
        cr.set_operator(cairo.OPERATOR_SOURCE)
        cr.set_source_rgba(*T.rgba(T.BG))
        if self.alpha:
            pages, veil = board.pages.get_allocation(), cairo.LinearGradient(0, 0, 0, high)
            for y, part in ((pages.y, self.DENSE), (pages.y + 60, self.VEIL),
                            (pages.y + pages.height - 60, self.VEIL), (pages.y + pages.height, self.DENSE)):
                veil.add_color_stop_rgba(y / high, *T.rgba(T.BG, part * self.motion.value))
            cr.set_source(veil)
        cr.paint()
        cr.set_operator(cairo.OPERATOR_OVER)
        return False


class Panel(Popup):
    """The same as a card beside the star."""
    WIDE, HIGH, PAD, FREE = 400, 560, 12, 8

    def __init__(self, launcher):
        super().__init__("orion-launcher", width=self.WIDE, padding=self.PAD, on_close=lambda: launcher.on_close())
        self.launcher, self.free, self.normal, self.screen = launcher, None, None, self.window.get_screen()
        self.link = self.screen.connect("monitors-changed", lambda *_: GLib.timeout_add(500, self._again) and None)
        self.board = Board(launcher, self.window, full=False)
        self.content.pack_start(self.board.root, True, True, 0)
        if self.sheet:
            self.sheet.connect("size-allocate", self._sized)
            self.board.listen(self.sheet)

    def destroy(self):
        self.is_open = False
        self.screen.disconnect(self.link)
        self.motion.stop()
        self.board.destroy()
        for window in filter(None, (self.sheet, self.window)):
            window.destroy()

    def _again(self):
        """The screen has another size. The dock has found its new place meanwhile, and the card goes there."""
        if self.is_open:
            self.show(self.launcher.core.anchor("menu"))
        return False

    def _measure(self, limit, tight=False):
        """limit: the greatest height the card can have."""
        area, scale = self.place["monitor"].get_geometry(), self.place["monitor"].get_scale_factor()
        wide, high = (min(self.WIDE, area.width - 2 * self.FREE) - 2 * self.PAD, min(self.HIGH, limit) - 2 * self.PAD)
        self.board.fit(wide, high, scale, tight)
        self.board.pages.set_size_request(-1, max(88, high - self.board.around()))

    def prepare(self, place):
        self.place = place
        beside = place["gap"] if place["edge"] in ("top", "bottom") else 0
        self._measure(place["monitor"].get_geometry().height - 2 * self.FREE - beside)
        self.board.reset()
        self.refit()

    def show(self, place):
        self.prepare(place)
        self.open(**place)
        self.normal, self.free = (dict(self.places), self.limit), None
        self.layer.keyboard("exclusive")
        self.make_room(self.launcher.typing.out)

    def close(self):
        if self.is_open:
            self.board.drop_menu()
        super().close()

    def make_room(self, typing):
        """While the on-screen keyboard is out, the sheet only covers what is free above it, and the card follows it."""
        if self.sheet:
            self.sheet_layer.reserve(0 if typing else -1)

    def _sized(self, _sheet, box):
        if self.is_open and self.free != (box.width, box.height):
            self.free = box.width, box.height
            GLib.idle_add(self._follow)

    def _follow(self):
        typing, (places, limit) = self.launcher.typing.out, self.normal
        if not self.is_open or (not typing and places == self.places):
            return False
        if typing:
            near = {side: self.FREE - self.room for side in places if side == self.edge or side == "top"}
            places, limit = {**places, **near}, self.free[1] - 2 * self.FREE
        self.places, self.limit = places, limit
        self.layer.margins(**places)
        self.layer.reserve(0 if typing else -1)
        self._measure(limit, tight=typing and limit < 420)
        self.board.fill()
        self._fit()
        return False

    def _key(self, _window, event):
        return self.board.key(event)


class Launcher:
    def __init__(self, core):
        self.core, self.view, self.typing, self._memory = core, None, None, None
        self.on_start, self.on_close = lambda name: None, lambda: None

    @property
    def memory(self):
        if self._memory is None:
            self._memory = Memory()
        return self._memory

    @property
    def is_open(self):
        return self.view is not None and self.view.is_open

    def _build(self):
        self.typing = self.typing or Typing(lambda out: self.view and self.view.make_room(out))
        if self.view is None:
            self.view = (Full if self.core.config["launcher.style"] == "full" else Panel)(self)
        return self.view

    def prepare(self):
        """Everything that takes time, without showing anything."""
        if not self.is_open:
            self._build().prepare(self.core.anchor("menu"))

    def open(self):
        if not self.is_open:
            self._build().show(self.core.anchor("menu"))

    def close(self):
        if self.is_open:
            self.view.close()

    def toggle(self):
        self.close() if self.is_open else self.open()

    def count(self, name):
        self.memory.count(name)

    def apps_changed(self):
        if self.view:
            self.view.board.refresh()

    def changed(self, names):
        if self.view and "launcher.style" in names:
            was_open = self.is_open
            self.view.destroy()
            self.view = None
            GLib.idle_add(self.prepare)
            if was_open:
                self.on_close()
        elif self.view and names & {"launcher.icons", "look.size"}:
            self.view.prepare(self.core.anchor("menu"))


def main(argv):
    from .core import Core
    core = Core()
    if argv and argv[0] in ("full", "panel"):
        core.config.own["launcher.style"] = argv[0]
    launcher = Launcher(core)
    core.apps_changed, launcher.on_close = launcher.apps_changed, Gtk.main_quit
    GLib.idle_add(launcher.open)
    Gtk.main()


if __name__ == "__main__":
    main(sys.argv[1:])
