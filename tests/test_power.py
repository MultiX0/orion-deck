#!/usr/bin/env python3
"""The power card, and what it asks for, against stand-ins for logind and the session managers on a message bus of its own.
This computer is not switched off, nobody is logged out. Needs dbus-daemon; the card needs a display and is skipped without."""
import contextlib
import io
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest import mock

ROOT, BUS = os.path.realpath(tempfile.mkdtemp(prefix="orion-test-")), None
if shutil.which("dbus-daemon"):
    # one private bus plays both the system's and the session's, from before GTK connects to the real one; it starts no programs
    with open(ROOT + "/bus.conf", "w", encoding="ascii") as rules:
        rules.write("""<!DOCTYPE busconfig PUBLIC "-//freedesktop//DTD D-Bus Bus Configuration 1.0//EN"
 "http://www.freedesktop.org/standards/dbus/1.0/busconfig.dtd">
<busconfig><type>session</type><listen>unix:tmpdir=%s</listen><policy context="default"><allow send_destination="*" eavesdrop="true"/>
<allow eavesdrop="true"/><allow own="*"/></policy></busconfig>""" % ROOT)
    BUS = subprocess.Popen(["dbus-daemon", "--config-file=" + ROOT + "/bus.conf", "--nofork", "--print-address"],
                           stdout=subprocess.PIPE, text=True)
    BUS.address = BUS.stdout.readline().strip()
    os.environ.update(DBUS_SYSTEM_BUS_ADDRESS=BUS.address, DBUS_SESSION_BUS_ADDRESS=BUS.address, NO_AT_BRIDGE="1", GIO_USE_VFS="local")

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "shell"))
import gi  # noqa: E402
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402
from orion_shell import power as P, ui  # noqa: E402

SCREEN = Gdk.Display.get_default() is not None
DENIED, ASK = "org.freedesktop.DBus.Error.AccessDenied", "org.freedesktop.DBus.Error.InteractiveAuthorizationRequired"
LOGIND, MANAGER, SESSION = "org.freedesktop.login1", "org.freedesktop.login1.Manager", "org.freedesktop.login1.Session"
REAL_COMPOSITOR = P.compositor


def tearDownModule():
    if BUS:
        for kind in (Gio.BusType.SYSTEM, Gio.BusType.SESSION):
            Gio.bus_get_sync(kind).set_exit_on_close(False)
        BUS.terminate()
        BUS.wait()
        BUS.stdout.close()
    shutil.rmtree(ROOT)


def own_bus():
    """Another program's connection to the bus."""
    flags = Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION
    return Gio.DBusConnection.new_for_address_sync(BUS.address, flags, None, None)


def until(true, seconds=4):
    """Let the main loop run until this is so."""
    end = time.monotonic() + seconds
    while not true() and time.monotonic() < end:
        GLib.MainContext.default().iteration(False) or time.sleep(.002)
    return true()


def run(seconds):
    until(lambda: False, seconds)


class Service:
    """A program on the bus that writes down what it is asked. refuse: {method: name of the error}"""
    def __init__(self, name, path, interface, methods, answer=None, refuse=None):
        self.name, self.bus, self.asked, self.answer, self.refuse = name, own_bus(), [], answer or {}, refuse or {}
        for where, face, calls in ((path, interface, methods), (path + "/session/auto", SESSION, '<method name="Terminate"/>')):
            info = Gio.DBusNodeInfo.new_for_xml('<node><interface name="%s">%s</interface></node>' % (face, calls)).interfaces[0]
            self.bus.register_object(where, info, self._called, None, None)
        self._request("RequestName", GLib.Variant("(su)", (name, 0)))

    def _request(self, method, arguments):
        self.bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", method, arguments, None,
                           Gio.DBusCallFlags.NONE, 2000, None)

    def _called(self, _bus, _sender, _path, _interface, method, arguments, call):
        self.asked.append((method, *arguments.unpack()))
        if method in self.refuse and not (self.refuse[method] == ASK and arguments.unpack() == (True,)):
            call.return_dbus_error(self.refuse[method], "Not like this")
        else:
            call.return_value(GLib.Variant("(s)", (self.answer[method],)) if method in self.answer else None)

    def stop(self):
        self._request("ReleaseName", GLib.Variant("(s)", (self.name,)))
        self.bus.close_sync(None)


def logind(sleeps="yes", refuse=None):
    switch = "".join('<method name="%s"><arg type="b"/></method>' % name for name in ("PowerOff", "Reboot", "Suspend"))
    return Service(LOGIND, "/org/freedesktop/login1", MANAGER,
                   switch + '<method name="CanSuspend"><arg type="s" direction="out"/></method>', {"CanSuspend": sleeps}, refuse)


def process(name):
    """A program with this name that only waits."""
    shutil.copy(shutil.which("sleep"), os.path.join(ROOT, name))
    return subprocess.Popen([os.path.join(ROOT, name), "30"])


@unittest.skipUnless(BUS, "dbus-daemon is missing")
class Asked(unittest.TestCase):
    """What the machine and the session are asked for."""
    @classmethod
    def setUpClass(cls):
        for kind in (Gio.BusType.SYSTEM, Gio.BusType.SESSION):
            if Gio.bus_get_sync(kind).get_guid() != own_bus().get_guid():
                raise unittest.SkipTest("run this file alone: this process already uses the real bus")

    def setUp(self):
        self.machine, self.answers, self.room = P.Machine(), [], []
        for change in (mock.patch.object(P, "TREE", ROOT + "/tree/"), mock.patch.object(P, "PENDING", ROOT + "/pending"),
                       mock.patch.object(P, "compositor", lambda: 0),
                       mock.patch.dict(os.environ, {"LABWC_PID": "", "_LXSESSION_PID": ""})):
            change.start()
            self.addCleanup(change.stop)

    def service(self, service):
        self.addCleanup(service.stop)
        return service

    def ask(self, name):
        self.answers.clear()
        getattr(self.machine, name)(self.answers.append, lambda: self.room.append(name))
        self.assertTrue(until(lambda: self.answers), name + " got no answer")
        return self.answers[0]

    def test_logind_does_it(self):
        system = self.service(logind())
        for name, method in (("shutdown", "PowerOff"), ("restart", "Reboot"), ("sleep", "Suspend")):
            self.assertIsNone(self.ask(name))
            self.assertEqual(system.asked.pop(), (method, False))
        self.assertEqual((system.asked, self.room), ([], []))

    def test_a_password_is_asked_for_after_the_card_has_made_room(self):
        system = self.service(logind(refuse={"PowerOff": ASK}))
        self.assertIsNone(self.ask("shutdown"))
        self.assertEqual((system.asked, self.room), ([("PowerOff", False), ("PowerOff", True)], ["shutdown"]))

    def test_problems_come_back_as_a_sentence(self):
        self.assertEqual(self.ask("restart"), "The system does not answer.")
        self.service(logind(refuse={"Reboot": DENIED}))
        self.assertEqual(self.ask("restart"), "Not like this")
        self.assertIsNone(P.plain(None))

    def test_sleep_is_only_offered_when_the_machine_can(self):
        self.assertFalse(P.Machine().can_sleep)
        for answer in ("yes", "no", "na", "challenge"):
            system = logind(answer)
            machine, seen = P.Machine(), []
            thread = GLib.Thread.new(None, lambda: seen.append(machine.can_sleep))
            self.assertTrue(until(lambda: seen))
            thread.join()
            self.assertEqual((seen, system.asked), ([answer == "yes"], [("CanSuspend",)]))
            self.assertEqual(machine.can_sleep, answer == "yes")
            system.stop()

    def test_a_raspberry_pi_sleeps_only_when_it_wakes_up_again(self):
        os.makedirs(P.TREE + os.path.dirname(P.SUSPEND), exist_ok=True)
        self.addCleanup(shutil.rmtree, ROOT + "/tree")
        machine = P.Machine()
        machine._sleeps = True

        def put(file, content):
            with open(file, "wb") as f:
                f.write(content)
        self.assertTrue(machine.can_sleep)
        put(P.TREE + "model", b"Raspberry Pi 5 Model B Rev 1.0\0")
        self.assertFalse(machine.can_sleep)
        put(P.TREE + P.SUSPEND, b"\0\0\0\0")
        self.assertFalse(machine.can_sleep)
        put(P.TREE + P.SUSPEND, b"\0\0\0\1")
        self.assertTrue(machine.can_sleep)
        put(P.PENDING, b"")
        self.addCleanup(os.remove, P.PENDING)
        self.assertFalse(machine.can_sleep)

    def test_the_two_desktops_of_the_pi_end_with_a_signal(self):
        system = self.service(logind())
        for variable, name in (("LABWC_PID", "labwc"), ("_LXSESSION_PID", "lxsession")):
            desktop = process(name)
            self.addCleanup(desktop.wait)
            until(lambda: P.is_mine(desktop.pid, name))
            with mock.patch.dict(os.environ, {variable: str(desktop.pid)}):
                self.assertIsNone(self.ask("logout"))
            self.assertEqual(desktop.wait(3), -signal.SIGTERM)
        self.assertEqual(system.asked, [])

    def test_nothing_else_is_ever_ended(self):
        """The number of a desktop that is gone may belong to another program by now."""
        system, other = self.service(logind()), process("other")
        self.addCleanup(lambda: (other.kill(), other.wait()))
        for pid in (other.pid, 1, 0, -1, 99999999, "", "x"):
            with mock.patch.dict(os.environ, {"LABWC_PID": str(pid), "_LXSESSION_PID": str(pid)}):
                self.assertIsNone(self.ask("logout"))
        self.assertIsNone(other.poll())
        self.assertEqual(system.asked, [("Terminate",)] * 7)

    def test_session_managers_are_asked_first(self):
        kde = '<method name="logout"/>'
        for name, path, face, methods, call in (
                ("org.gnome.SessionManager", "/org/gnome/SessionManager", "org.gnome.SessionManager",
                 '<method name="Logout"><arg type="u"/></method>', ("Logout", 1)),
                ("org.xfce.SessionManager", "/org/xfce/SessionManager", "org.xfce.Session.Manager",
                 '<method name="Logout"><arg type="b"/><arg type="b"/></method>', ("Logout", False, True)),
                ("org.lxqt.session", "/LXQtSession", "org.lxqt.session", kde, ("logout",))):
            manager = Service(name, path, face, methods)
            self.assertIsNone(self.ask("logout"), name)
            self.assertEqual(manager.asked, [call])
            manager.stop()
        running, shutdown = Service("org.kde.ksmserver", "/x", "x.y", ""), Service("org.kde.Shutdown", "/Shutdown", "org.kde.Shutdown", kde)
        self.assertIsNone(self.ask("logout"))
        self.assertEqual((running.asked, shutdown.asked), ([], [("logout",)]))
        running.stop()
        shutdown.stop()

    def test_when_the_session_manager_refuses_logind_ends_the_session(self):
        system = self.service(logind())
        self.service(Service("org.gnome.SessionManager", "/org/gnome/SessionManager", "org.gnome.SessionManager",
                             '<method name="Logout"><arg type="u"/></method>', refuse={"Logout": DENIED}))
        self.assertIsNone(self.ask("logout"))
        self.assertEqual(system.asked, [("Terminate",)])

    def test_the_compositor_is_the_one_that_listens(self):
        code = "import socket, sys, time; s = socket.socket(socket.AF_UNIX); s.bind(sys.argv[1]); s.listen(); print(flush=True); time.sleep(30)"
        desktop = subprocess.Popen([sys.executable, "-c", code, ROOT + "/wayland-t"], stdout=subprocess.PIPE)
        self.addCleanup(lambda: (desktop.kill(), desktop.wait(), desktop.stdout.close()))
        desktop.stdout.readline()
        with mock.patch.dict(os.environ, {"XDG_RUNTIME_DIR": ROOT, "WAYLAND_DISPLAY": "wayland-t"}):
            self.assertEqual(REAL_COMPOSITOR(), desktop.pid)
        with mock.patch.dict(os.environ, {"XDG_RUNTIME_DIR": ROOT, "WAYLAND_DISPLAY": "not-there"}):
            self.assertEqual(REAL_COMPOSITOR(), 0)


@unittest.skipUnless(SCREEN, "no display")
class Card(unittest.TestCase):
    """The card with a machine that only writes down what it is told."""
    def setUp(self):
        self.done, self.problem, self.closed = [], None, 0
        self.core = SimpleNamespace(config={"look.size": 100}, orion=lambda *words: self.done.append(words) or True,
                                    anchor=lambda what: {"monitor": Gdk.Display.get_default().get_monitor(0)})
        ui.install_style()
        self.power = P.Power(self.core)
        self.power.machine = SimpleNamespace(can_sleep=False, **{name: self.told(name) for name in ("sleep", "logout", "restart", "shutdown")})
        self.power.on_close = lambda: setattr(self, "closed", self.closed + 1)
        os.environ.pop("ORION_TEST", None)
        change = mock.patch.object(P, "TREE", ROOT + "/none/")
        change.start()
        self.addCleanup(change.stop)
        self.addCleanup(self.leave)

    def told(self, name):
        return lambda done, _ask: self.done.append(name) or done(self.problem)

    def leave(self):
        self.power.close()
        if self.power.card:
            until(lambda: not self.power.card.window.get_mapped())
            self.power.card.window.destroy()
            self.power.card.sheet.destroy()

    def open(self):
        self.power.open()
        self.assertTrue(until(lambda: self.power.card.motion.value == 1))
        return self.power.card

    def key(self, name, up=True):
        card, code = self.power.card, Gdk.keyval_from_name(name)
        card._key(card.window, SimpleNamespace(keyval=code, hardware_keycode=code, state=Gdk.ModifierType(0)))
        if up:
            card.down.discard(code)

    def later(self):
        """Longer than a double click."""
        self.power.card.since -= 1

    def test_letters(self):
        for letter, words, name in (("o", "Logging out in 5", "logout"), ("R", "Restarting in 5", "restart"), ("s", "Shutting down in 5", "shutdown")):
            card = self.open()
            self.key(letter)
            self.assertEqual((card.waiting.name, card.words.get_text(), self.done), (name, words, []))
            self.later()
            self.key(letter)
            self.assertEqual((card.waiting, self.done), (None, [name]))
            self.done.clear()
            self.power.close()
        card = self.open()
        self.key("l")
        self.assertEqual((self.done, card.is_open), ([("lock",)], False))

    def test_a_double_click_and_a_held_key_are_one_press(self):
        card = self.open()
        shutdown = card.tiles[P.SHUTDOWN]
        shutdown.clicked()
        shutdown.clicked()
        self.assertEqual((card.waiting, self.done), (P.SHUTDOWN, []))
        card.stop()
        self.key("s", up=False)
        self.later()
        for _ in range(20):
            self.key("s", up=False)
        self.assertEqual((card.waiting, self.done), (P.SHUTDOWN, []))

    def test_escape_first_stops_then_closes(self):
        card = self.open()
        self.key("s")
        self.key("Escape")
        self.assertEqual((card.waiting, card.timer, card.tick, card.is_open), (None, 0, 0, True))
        self.assertTrue(card.words.get_text().startswith("up "))
        self.key("Escape")
        self.assertFalse(card.is_open)
        self.assertTrue(until(lambda: self.closed == 1))
        self.assertEqual(self.done, [])

    def test_time_runs_out(self):
        with mock.patch.object(P, "SECONDS", 1):
            card = self.open()
            self.key("s")
            self.key("r")
            self.assertTrue(until(lambda: self.done))
        run(.3)
        self.assertEqual((self.done, card.words.get_text()), (["restart"], "Restarting"))

    def test_closed_means_stopped(self):
        with mock.patch.object(P, "SECONDS", 1):
            self.open()
            self.key("s")
            self.power.close()
            run(1.3)
        self.assertEqual((self.done, self.closed), ([], 1))

    def test_the_power_key(self):
        self.power.button()
        self.assertTrue(self.power.is_open)
        self.assertEqual(self.done, [])
        self.power.button()
        self.power.button()
        self.assertEqual(self.done, ["shutdown"])

    def test_the_power_key_among_other_keys_waits(self):
        os.makedirs(P.TREE)
        self.addCleanup(shutil.rmtree, P.TREE)
        with open(P.TREE + "model", "w", encoding="ascii") as file:
            file.write("Raspberry Pi 500 Rev 1.0")
        for _ in range(2):
            self.power.button()
        self.assertEqual((self.power.card.waiting, self.done), (P.SHUTDOWN, []))

    def test_a_problem_is_told_and_it_can_be_tried_again(self):
        card = self.open()
        self.problem = "Another person is logged in."
        self.power.button()
        self.assertEqual(card.words.get_text(), "Could not shut down. Another person is logged in.")
        self.assertTrue(card.is_open)
        self.problem = None
        self.power.button()
        self.assertEqual((self.done, card.words.get_text()), (["shutdown"] * 2, "Shutting down"))

    def test_sleep_closes_the_card_and_brings_it_back_when_that_fails(self):
        self.power.machine.can_sleep = True
        card = self.open()
        self.assertEqual(len(card.tiles), 5)
        self.key("e")
        self.assertEqual((self.done, card.is_open), (["sleep"], False))
        self.problem = "Not now."
        self.open()
        self.key("e")
        self.assertEqual((card.is_open, card.words.get_text()), (True, "Could not sleep. Not now."))

    def test_the_signs_fit_on_every_screen(self):
        card = self.open()
        for asleep in (False, True):
            self.power.machine.can_sleep = asleep
            for size in (80, 100, 130, 160):
                self.core.config["look.size"] = size
                ui.install_style(size)
                for screen in (480, 600, 720, 800, 1280, 3840):
                    card._tiles(screen - 16)
                    self.assertLessEqual(card.width, screen - 16, (asleep, size, screen))
                    self.assertLessEqual(card.content.get_preferred_width()[0], card.width, (asleep, size, screen))
        ui.install_style()

    def test_test_mode_only_talks(self):
        self.open()
        words = io.StringIO()
        with mock.patch.dict(os.environ, {"ORION_TEST": "1"}), contextlib.redirect_stdout(words):
            self.power.button()
        self.assertEqual((self.done, words.getvalue()), ([], "power: shutdown\n"))

    def test_opened_and_closed_in_a_hurry(self):
        for n in range(40):
            self.power.toggle()
            run(.004 * (n % 5))
        self.assertFalse(self.power.is_open)
        self.assertTrue(until(lambda: not self.power.card.window.get_mapped()))
        self.assertEqual((self.power.card.timer, self.power.card.tick, self.done), (0, 0, []))


if __name__ == "__main__":
    unittest.main()
