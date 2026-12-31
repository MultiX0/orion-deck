"""The power card: lock, sleep, log out, restart, shut down.

    power = Power(core)
    power.toggle()                               # also .open() .close() .is_open .changed(names)
    power.button()                               # the power key: opens the card; pressed again it shuts down at once
    power.on_close = lambda: ...                 # called when the card has closed

    python3 -m orion_shell.power [button]        # ORION_TEST=1 prints what would be done instead of doing it

What ends the session waits five seconds, and a line runs out meanwhile. Esc, a click beside it or "Cancel" stop it, a second
press does it at once. Everything goes the clean way of the running desktop, and nothing needs root.
"""
import collections
import math
import os
import re
import signal
import socket
import struct
import sys
import time

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402

from . import tokens as T, ui  # noqa: E402
from .popup import Popup  # noqa: E402

SECONDS = 5
Action = collections.namedtuple("Action", "name word sign letter doing")
ACTIONS = [Action("lock", "Lock", "lock", "l", None),
           Action("sleep", "Sleep", "moon-fill", "e", None),
           Action("logout", "Log out", "box-arrow-right", "o", "Logging out"),
           Action("restart", "Restart", "arrow-clockwise", "r", "Restarting"),
           Action("shutdown", "Shut down", "power", "s", "Shutting down")]
SHUTDOWN = ACTIONS[-1]
TREE, SUSPEND, PENDING = "/proc/device-tree/", "chosen/bootloader/suspend-to-ram", "/run/rpi-eeprom-update-pending"


def read(file):
    try:
        with open(file, "rb") as f:
            return f.read()
    except OSError:
        return b""


class Machine:
    """What pauses or ends the machine and this person's session. Every call returns at once; done(problem) comes later with
    None or a sentence."""
    LOGIND = "org.freedesktop.login1", "/org/freedesktop/login1", "org.freedesktop.login1.Manager"
    # session managers: (who must be running, who is asked, path, interface, method, arguments)
    MANAGERS = [
        ("org.gnome.SessionManager", "org.gnome.SessionManager", "/org/gnome/SessionManager", "org.gnome.SessionManager",
         "Logout", GLib.Variant("(u)", (1,))),  # GNOME, MATE, Cinnamon, Budgie; 1 = do not ask again
        ("org.kde.ksmserver", "org.kde.Shutdown", "/Shutdown", "org.kde.Shutdown", "logout", None),
        ("org.xfce.SessionManager", "org.xfce.SessionManager", "/org/xfce/SessionManager", "org.xfce.Session.Manager",
         "Logout", GLib.Variant("(bb)", (False, True))),
        ("org.lxqt.session", "org.lxqt.session", "/LXQtSession", "org.lxqt.session", "logout", None)]

    def __init__(self):
        self._sleeps = None

    @property
    def can_sleep(self):
        """logind says yes on every Raspberry Pi, but only some wake up again: those whose bootloader says so, and not while a
        new bootloader waits for the next start. The same rule as Raspberry Pi's own suspend_check."""
        if read(TREE + "model").startswith(b"Raspberry Pi") and (os.path.exists(PENDING) or b"\x01" not in read(TREE + SUSPEND)):
            return False
        if self._sleeps is None:  # asked once; it answers within a few milliseconds
            try:
                answer = Gio.bus_get_sync(Gio.BusType.SYSTEM).call_sync(
                    *self.LOGIND, "CanSuspend", None, None, Gio.DBusCallFlags.NONE, 200, None)
                self._sleeps = answer.unpack() == ("yes",)
            except GLib.Error:
                self._sleeps = False
        return self._sleeps

    @staticmethod
    def _call(bus, name, path, interface, method, arguments, done, patience=25000):
        """One D-Bus call. done(answer, problem): one of them is None."""
        def connected(_source, result):
            try:
                connection = Gio.bus_get_finish(result)
            except GLib.Error as problem:
                return done(None, problem)
            return connection.call(name, path, interface, method, arguments, None, Gio.DBusCallFlags.NONE, patience, None, answered)

        def answered(connection, result):
            try:
                answer = connection.call_finish(result).unpack()
            except GLib.Error as problem:
                return done(None, problem)
            return done(answer, None)
        Gio.bus_get(bus, None, connected)

    def _logind(self, method, done, ask_first):
        """logind does it without a password for the person at the screen. When it wants one after all, for example because
        somebody else is logged in, the card makes room for the question first."""
        def answered(_answer, problem):
            if problem and "InteractiveAuthorizationRequired" in problem.message:
                ask_first()
                self._call(Gio.BusType.SYSTEM, *self.LOGIND, method, GLib.Variant("(b)", (True,)),
                           lambda _answer, problem: done(plain(problem)), patience=GLib.MAXINT)
            else:
                done(plain(problem))
        self._call(Gio.BusType.SYSTEM, *self.LOGIND, method, GLib.Variant("(b)", (False,)), answered)

    def sleep(self, done, ask_first):
        self._logind("Suspend", done, ask_first)

    def restart(self, done, ask_first):
        self._logind("Reboot", done, ask_first)

    def shutdown(self, done, ask_first):
        self._logind("PowerOff", done, ask_first)

    def logout(self, done, _ask_first):
        """labwc and lxsession, the two desktops of Raspberry Pi OS, end cleanly when they are asked with a signal, like
        `labwc -e` does. Others have a session manager, and for the rest logind ends the session."""
        for pid, name in ((os.environ.get("LABWC_PID"), "labwc"), (compositor(), "labwc"),
                          (os.environ.get("_LXSESSION_PID"), "lxsession")):
            if is_mine(pid, name):
                os.kill(int(pid), signal.SIGTERM)
                return done(None)

        def running(answer, _problem):
            for owner, *call in self.MANAGERS:
                if answer and owner in answer[0]:
                    return self._call(Gio.BusType.SESSION, *call,
                                      lambda _answer, problem: self._terminate(done) if problem else done(None))
            return self._terminate(done)
        return self._call(Gio.BusType.SESSION, "org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                          "ListNames", None, running)

    def _terminate(self, done):
        self._call(Gio.BusType.SYSTEM, self.LOGIND[0], self.LOGIND[1] + "/session/auto", "org.freedesktop.login1.Session",
                   "Terminate", None, lambda _answer, problem: done(plain(problem)))


def plain(problem):
    """What a person can read of a D-Bus error; None stays None."""
    if problem is None:
        return None
    name, words = re.match(r"(?:GDBus\.Error:(\S+): )?(.*)", problem.message, re.S).groups()
    if not name or name.endswith((".ServiceUnknown", ".NameHasNoOwner", ".NoReply")):
        return "The system does not answer."
    return words.strip()


def compositor():
    """The process at the other end of the Wayland socket."""
    try:
        with socket.socket(socket.AF_UNIX) as line:
            line.settimeout(.3)
            line.connect(os.path.join(os.environ["XDG_RUNTIME_DIR"], os.environ["WAYLAND_DISPLAY"]))
            return struct.unpack("3i", line.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))[0]
    except (OSError, KeyError):
        return 0


def is_mine(pid, name):
    """Does this process run, belong to this person and have this name? An old number may belong to somebody else by now."""
    try:
        return read("/proc/%d/comm" % int(pid)).strip() == name.encode() and os.stat("/proc/%d" % int(pid)).st_uid == os.getuid()
    except (OSError, TypeError, ValueError):
        return False


def uptime():
    minutes = int(float((read("/proc/uptime").split() or [0])[0]) / 60)
    days, hours, minutes = minutes // 1440, minutes // 60 % 24, minutes % 60
    return "up " + ("%d d %d h" % (days, hours) if days else "%d h %d min" % (hours, minutes) if hours else "%d min" % minutes)


class Card(Popup):
    """A row of signs. Below them a hairline that runs out while something waits, and the line that says what."""
    GAP, PAD = 8, 16

    def __init__(self, power):
        super().__init__("orion-power", veil=.6, padding=self.PAD, on_close=lambda: power.on_close())
        self.power, self.shown = power, None
        self.waiting, self.since, self.timer, self.tick, self.busy = None, 0.0, 0, 0, False
        self.down = set()
        self.tiles, self.grid = {}, Gtk.Grid(row_spacing=self.GAP, column_spacing=self.GAP, halign=Gtk.Align.CENTER)
        self.line = ui.picture(self._line, -1, 2)
        self.words = ui.label("")
        self.words.set_line_wrap(True)
        self.words.set_lines(2)
        cancel = ui.button("Cancel", on_click=self.cancel)
        cancel.set_size_request(96, 40)
        foot = ui.box(False, 16)
        foot.pack_start(self.words, True, True, 0)
        foot.pack_end(cancel, False, False, 0)
        self.content.set_spacing(12)
        for part in (self.grid, self.line, foot):
            self.content.pack_start(part, False, False, 0)
        self.content.show_all()
        self.window.connect("key-release-event", lambda _w, event: self.down.discard(event.hardware_keycode))
        self.window.connect("button-press-event", lambda *_: self.stop())
        self.sheet.connect("event", self._beside)

    def _tiles(self, room):
        """One for each thing this machine can do. room: how wide the card can be; a narrow screen gets two rows."""
        size = self.power.core.config["look.size"] / 100
        actions = [a for a in ACTIONS if a.name != "sleep" or self.power.machine.can_sleep]
        if (actions, size, room) == self.shown:
            return
        self.shown, self.tiles = (actions, size, room), {}
        for child in self.grid.get_children():
            child.destroy()
        fits = lambda columns: (room - 2 * self.PAD - (columns - 1) * self.GAP) // columns  # noqa: E731
        columns = len(actions)
        if fits(columns) < ui.layout("Shut down", 14 * size).get_pixel_size()[0] + 28:
            columns = (columns + 1) // 2
        wide = min(round(112 * size), fits(columns))
        for number, action in enumerate(actions):
            inner = ui.box(True, 10, ui.Sign(action.sign, 32), ui.label(action.word, align=.5))
            inner.set_valign(Gtk.Align.CENTER)
            inner.set_margin_top(4)
            tile = self.tiles[action] = Gtk.Button()
            tile.get_style_context().add_class("tile")
            tile.add(inner)
            tile.set_size_request(wide, round(104 * size))
            tile.set_tooltip_text("%s (%s)" % (action.word, action.letter.upper()))
            tile.get_accessible().set_name(action.word)
            tile.connect("clicked", lambda _tile, a=action: self.press(a))
            self.grid.attach(tile, number % columns, number // columns, 1, 1)
        self.grid.show_all()
        self.width = 2 * self.PAD + columns * wide + (columns - 1) * self.GAP

    def show(self):
        monitor = self.power.core.anchor("menu")["monitor"]
        self._tiles(monitor.get_geometry().width - 16)
        self.busy = False
        self.down.clear()
        self.stop()
        if not self.is_open:
            self.open(monitor=monitor)
        self.window.set_focus(None)
        self.layer.keyboard("exclusive")  # X11 gives the keys only to a window that is there

    # waiting

    def press(self, action):
        """A sign was pressed, by hand or by its letter."""
        if self.busy or not self.is_open:
            return
        if not action.doing:
            self.act(action)
        elif self.waiting is not action:
            self.wait(action)
        elif time.monotonic() - self.since > .35:
            self.act(action)

    def wait(self, action):
        self.stop()
        self.waiting, self.since = action, time.monotonic()
        self.light(action)
        self.timer = GLib.timeout_add(SECONDS * 1000, self._time_is_up)
        self.tick = self.line.add_tick_callback(self._count)
        self._count()

    def _time_is_up(self):
        self.timer = 0
        self.act(self.waiting)
        return False

    def _left(self):
        return max(0.0, SECONDS - (time.monotonic() - self.since)) if self.waiting else 0.0

    def _count(self, *_):
        words = "%s in %d" % (self.waiting.doing, max(1, math.ceil(self._left())))
        if self.words.get_text() != words:
            self.say(words)
            if ui.Motion.reduced:
                self.line.queue_draw()
        if not ui.Motion.reduced:
            self.line.queue_draw()
        return True

    def stop(self):
        """Nothing waits any more. True when something did."""
        waited, self.waiting = self.waiting, None
        self.light(None)
        if self.timer:
            GLib.source_remove(self.timer)
        if self.tick:
            self.line.remove_tick_callback(self.tick)
        self.timer = self.tick = 0
        if not self.busy:
            self.say(uptime(), quiet=True)
        self.line.queue_draw()
        return waited is not None

    def light(self, action):
        for other, tile in self.tiles.items():
            style = tile.get_style_context()
            style.add_class("on") if other is action else style.remove_class("on")

    def say(self, words, quiet=False):
        self.words.set_text(words)
        style = self.words.get_style_context()
        style.add_class("mono") if quiet else style.remove_class("mono")

    def cancel(self):
        if not self.stop():
            self.close()

    def close(self):
        """Closed by somebody else, it does not go on counting in secret."""
        self.stop()
        super().close()

    def act(self, action):
        self.stop()
        self.busy = True
        if action.doing:
            self.light(action)
            self.say(action.doing)
        else:
            self.close()

        def done(problem):
            if problem:
                self.show()
                self.say("Could not %s. %s" % (action.word.lower(), problem))
            elif action.name == "logout":
                self.close()
        self.power.do(action.name, done, self.close)

    # hands

    def _beside(self, _sheet, event):
        """A click beside the card first stops what waits; the next one closes the card."""
        if event.type != Gdk.EventType.BUTTON_PRESS or not self.stop():
            return False
        self.layer.keyboard("exclusive")  # X11 has just brought the sheet in front of the card
        return True

    def _key(self, _window, event):
        again = event.hardware_keycode in self.down
        self.down.add(event.hardware_keycode)
        if again and event.keyval not in (Gdk.KEY_Left, Gdk.KEY_Right, Gdk.KEY_Up, Gdk.KEY_Down):
            return True
        if event.keyval == Gdk.KEY_Escape:
            self.cancel()
            return True
        letter = chr(Gdk.keyval_to_unicode(event.keyval) or 0).lower()
        for action in self.tiles:
            if letter == action.letter and not event.state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.MOD1_MASK):
                self.tiles[action].grab_focus()
                self.press(action)
                return True
        if event.keyval in (Gdk.KEY_Left, Gdk.KEY_Right, Gdk.KEY_Up, Gdk.KEY_Down) and not self.window.get_focus():
            next(iter(self.tiles.values())).grab_focus()
            return True
        return False

    def _line(self, cr, wide, high):
        cr.rectangle(0, high - 1, wide, 1)
        cr.set_source_rgba(1, 1, 1, .07)
        cr.fill()
        if self.waiting:
            left = math.ceil(self._left()) if ui.Motion.reduced else self._left()
            cr.rectangle(0, 0, wide * left / SECONDS, high)
            cr.set_source_rgba(*T.rgba(T.ACCENT))
            cr.fill()


class Power:
    def __init__(self, core):
        self.core, self.card, self.machine = core, None, Machine()
        self.on_close = lambda: None

    @property
    def is_open(self):
        return self.card is not None and self.card.is_open

    def open(self):
        if not self.is_open:
            self.card = self.card or Card(self)
            self.card.show()

    def close(self):
        if self.is_open:
            self.card.close()

    def toggle(self):
        self.close() if self.is_open else self.open()

    def button(self):
        """The power key. A second press while the card is open shuts down at once: that is how a machine with a dark screen
        is switched off. Only the Raspberry Pi 500 has this key among the others, and there it waits like the sign does."""
        if not self.is_open:
            self.open()
        elif read(TREE + "model").startswith(b"Raspberry Pi 500") and self.card.waiting is not SHUTDOWN:
            self.card.press(SHUTDOWN)
        elif not self.card.busy:
            self.card.act(SHUTDOWN)

    def changed(self, _names):
        """The next opening looks at the choices itself."""

    def do(self, name, done, ask_first):
        if os.environ.get("ORION_TEST") == "1":
            print("power:", name, flush=True)
            done(None)
        elif name == "lock":
            done(None if self.core.orion("lock") else "Orion's command is missing.")
        else:
            getattr(self.machine, name)(done, ask_first)


def main(argv):
    from .core import Core
    power = Power(Core())
    power.on_close = Gtk.main_quit
    GLib.idle_add(power.button if argv[:1] == ["button"] else power.open)
    Gtk.main()


if __name__ == "__main__":
    main(sys.argv[1:])
