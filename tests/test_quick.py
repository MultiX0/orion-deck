#!/usr/bin/env python3
"""The card with the quick settings and the volume pill on a screen, against the stand-ins of test_system.py: nothing of
this computer is switched, no program is started. Needs a display (Wayland or X11) and dbus-daemon."""
import gc
import os
import random
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

HOME = os.path.realpath(tempfile.mkdtemp(prefix="orion-test-"))
os.environ.update(HOME=HOME, ORION_CONFIG=HOME + "/orion.json", XDG_CONFIG_HOME=HOME + "/.config", NO_AT_BRIDGE="1")
TESTS = os.path.dirname(os.path.abspath(__file__))
SHELL = os.path.join(os.path.dirname(TESTS), "shell")
sys.path[:0] = [TESTS, SHELL]
import test_system as T  # noqa: E402
if shutil.which("dbus-daemon"):
    T.setUpModule()  # before GTK can ask for the real bus
import gi  # noqa: E402
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402
from orion_shell import layer, overlay, quick as Q, system as S, ui  # noqa: E402
from orion_shell.core import Core  # noqa: E402

SCREEN = Gdk.Display.get_default() is not None


def setUpModule():
    if not SCREEN or not T.BUS:
        raise unittest.SkipTest("no screen" if T.BUS else "dbus-daemon is missing")


def tearDownModule():
    T.tearDownModule()
    shutil.rmtree(HOME)


class Desk(Core):
    """The shell, as far as a card needs it. What it should start is only written down."""

    def __init__(self):
        super().__init__()
        self.asked, self.parts, self.place = [], {}, {}

    def run(self, *command):
        self.asked.append([os.path.basename(command[0]), *command[1:]])
        return True

    def anchor(self, what="quick"):
        return {**super().anchor(what), **self.place}


def network(name="Home", lock="psk", **more):
    asks = S.FAMILY.get(lock, "password")
    return {"key": (name.encode(), asks), "name": name, "asks": asks, "lock": lock, "point": "/", "on": False, "bars": 3, "saved": None, **more}


def device(name, **more):
    return {"path": "/" + name, "name": name, "sign": "keyboard", "on": False, "battery": None, "busy": False, "why": "", **more}


FACTS = {
    "network": {"main": "wifi", "cable": "none", "wifi": "on", "blocked": False, "name": "Home", "bars": 3, "web": "ok", "address": "192.168.1.77",
                "attempt": None},
    "bluetooth": {"on": True, "wanted": None, "devices": [device("Keychron K3")]},
    "audio": {"volume": 42, "muted": False, "output": 1, "outputs": [{"id": 1, "name": "HDMI 1", "sign": "display"}, {"id": 2, "name": "USB", "sign": "speaker-fill"}]},
    "brightness": {"level": 70}, "battery": {"level": 80, "charging": False, "full": False}, "quiet": {"on": False},
    "temperature": {"celsius": 48, "warning": "", "used": 1.9, "total": 7.9},
}


def made_up(kind):
    """A part that listens to nothing: it knows only what say() tells."""
    class MadeUp(kind):
        bar = ""

        def __init__(self):
            S.Part.__init__(self)

        def start(self):
            pass
        stop = cancel = start
    return MadeUp()


def say(**parts):
    """What this computer has: say(audio=None, network={"main": "ethernet"}) changes the usual."""
    for name, changes in parts.items():
        getattr(S.shared, name)._show(changes is not None, {} if changes is None else {**FACTS[name], **changes})


def walk(widget):
    yield widget
    if isinstance(widget, Gtk.Container):
        for child in widget.get_children():
            yield from walk(child)


def memory():
    with open("/proc/self/smaps_rollup", encoding="ascii") as file:
        return next(int(line.split()[1]) for line in file if line.startswith("Pss:")) / 1024


class Case(T.Case):
    def setUp(self):
        for name in FACTS:
            setattr(S.shared, name, made_up(S.shared.KINDS[name]))
        say(**{name: {} for name in FACTS})
        self.desk = Desk()
        self.quick = Q.Quick(self.desk)
        self.addCleanup(self.finish)

    def instead(self, owner, name, *what):
        """Something else in its place until the end of this test."""
        patch = mock.patch.object(owner, name, *what)
        self.addCleanup(patch.stop)
        return patch.start()

    def finish(self):
        if self.quick.card:
            self.quick.close()
            self.until(lambda: not self.quick.following)
            for window in (self.quick.card.window, self.quick.card.sheet):
                if window:
                    window.destroy()

    def open(self, page="home"):
        self.quick.open(page)
        self.still()
        return self.quick.page

    def still(self):
        """Wait until nothing moves any more."""
        card, quick = self.quick.card, self.quick
        self.until(lambda: not (card.motion._tick or card.glide._tick or quick.fade._tick))
        self.rest(.05)

    def click(self, button):
        self.quick.since = 0
        button.clicked()

    def words(self, widget=None):
        """Everything that can be read."""
        return [w.get_text() for w in walk(widget or self.quick.page) if isinstance(w, Gtk.Label) and w.get_mapped() and w.get_text()]


class FirstPage(Case):
    def test_everything(self):
        page = self.open()
        self.assertEqual(self.words(page.network), ["Wi-Fi", "Home"])
        self.assertEqual(self.words(page.line), ["80 %", "48 °C", "RAM 1.9 / 7.9 GB"])
        self.assertEqual((page.sound.slider.get_value(), page.light.slider.get_value()), (42, 70))

    def test_what_is_not_there_is_not_shown(self):
        say(network=None, bluetooth=None, audio=None, brightness=None, battery=None, quiet=None, temperature={"celsius": None})
        page = self.open()
        self.assertEqual(page.shown, [page.keys] if self.quick.has_keys else [])
        self.assertFalse(page.levels.get_visible())
        self.assertEqual(self.words(page.line), ["RAM 1.9 / 7.9 GB"])
        say(brightness={})
        self.rest(.05)
        self.assertEqual((page.levels.get_visible(), page.sound.get_visible(), page.light.get_visible()), (True, False, True))

    def test_the_tiles_fill_their_rows(self):
        page = self.open()
        self.quick.has_keys = True
        for gone, wide in (((), [1, 1, 1, 1]), (("quiet",), [2, 1, 1]), (("quiet", "bluetooth"), [1, 1]), (("quiet", "bluetooth", "network"), [2])):
            say(**{name: None if name in gone else {} for name in ("network", "bluetooth", "quiet")})
            self.until(lambda: len(page.shown) == len(wide))
            self.assertEqual([page.grid.child_get_property(tile, "width") for tile in page.shown], wide)
            places = {(page.grid.child_get_property(tile, "left-attach"), page.grid.child_get_property(tile, "top-attach")) for tile in page.shown}
            self.assertEqual(len(places), len(wide))

    def test_a_cable_is_shown_as_what_it_is(self):
        say(network={"main": "ethernet", "cable": "on", "wifi": "off", "address": "10.0.0.5"})
        page = self.open()
        self.assertEqual(self.words(page.network), ["Ethernet", "Connected"])
        self.click(page.network.switch)
        self.still()
        self.assertIn("Connected, 10.0.0.5", self.words())

    def test_the_switches(self):
        told = [self.instead(*what) for what in ((S.Network, "set_wifi"), (S.Bluetooth, "set_on"), (S.Quiet, "set_on"), (S.Audio, "mute"))]
        page = self.open()
        for button in (page.network.switch, page.bluetooth.switch, page.quiet.name, page.sound.get_children()[0]):
            self.click(button)
        self.assertEqual([one.call_args_list for one in told], [[mock.call(False)], [mock.call(False)], [mock.call(True)], [mock.call()]])

    def test_a_slider_reports_the_hand_and_nothing_else(self):
        told = self.instead(S.Audio, "set_volume")
        page = self.open()
        say(audio={"volume": 77})
        self.until(lambda: page.sound.slider.get_value() == 77)
        self.assertFalse(told.called)
        page.sound.slider.set_value(60)
        told.assert_called_once_with(60)

    def test_a_warning(self):
        say(temperature={"warning": "Low voltage"})
        page = self.open()
        self.assertEqual([label.get_text() for label in page.facts if label.get_mapped() and label.get_style_context().has_class("warn")], ["Low voltage"])

    def test_services_that_stop_while_somebody_looks(self):
        for name in ("home", "network", "bluetooth", "sound"):
            page = self.open(name)
            say(network=None, bluetooth=None, audio=None)
            self.rest(.05)
            if name != "home":
                self.assertEqual((len(page.rows), len(self.words())), (0, 2), self.words())
            say(network={}, bluetooth={}, audio={})
            self.rest(.05)

    def test_the_foot_leads_on(self):
        page = self.open()
        foot = page.view.child.get_children()[-1]
        for button, word in zip(foot.get_children(), ("wallpapers", "settings", "lock", "power")):
            self.quick.open()
            button.clicked()
            self.assertEqual((self.desk.asked.pop(), self.quick.is_open), (["orion", word], False))


class OtherPages(Case):
    def test_bluetooth(self):
        say(bluetooth={"devices": [device("Keys", on=True, battery=80), device("Phone", busy=True), device("Ears", why="No answer.")]})
        toggle = self.instead(S.Bluetooth, "toggle_device")
        page = self.open("bluetooth")
        self.assertEqual(self.words(), ["Bluetooth", "Keys", "Connected, 80 %", "Phone", "Connecting", "Ears", "No answer.", "Nothing nearby"])
        self.click(page.rows["/Ears"].button)
        self.still()
        self.assertEqual([word for word in self.words() if word in ("Try again", "Forget")], ["Try again", "Forget"])
        self.click(next(b for b in walk(page.drawer) if isinstance(b, Gtk.Button)))
        toggle.assert_called_once_with("/Ears")

    def test_opened_by_a_question(self):
        ask = {"path": "/Pixel 9", "kind": "same", "code": "042917"}
        say(bluetooth={"devices": [], "near": [device("Pixel 9", busy=True)], "searching": True, "ask": ask})
        if self.quick.card:
            self.quick.changed({"look.size"})
        self.open("bluetooth")
        self.assertIn("042917", self.words())

    def test_a_new_bluetooth_device(self):
        add, answer = self.instead(S.Bluetooth, "add"), self.instead(S.Bluetooth, "answer")
        page = self.open("bluetooth")
        near = [device("Pixel 9", sign="phone-fill"), device("Keys 2")]
        say(bluetooth={"devices": [device("Mouse")], "near": near, "searching": True})
        self.rest(.05)
        self.assertEqual(self.words(), ["Bluetooth", "Mouse", "Nearby", "Pixel 9", "Keys 2"])
        self.click(page.rows["/Pixel 9"].button)
        add.assert_called_once_with("/Pixel 9")
        for kind, code, button in (("same", "042917", "Yes, the same"), ("type", "123456", None), ("pin", "", "Continue"), ("number", "", "Continue")):
            say(bluetooth={"devices": [device("Mouse")], "near": [{**near[0], "busy": True}, near[1]], "ask": {"path": "/Pixel 9", "kind": kind, "code": code}})
            self.still()
            self.assertIn(Q.Code.WORDS[kind], self.words())
            self.assertEqual((code in self.words()) if code else True, True)
            if page.drawer.entry:
                answer.reset_mock()
                page.drawer.done()
                answer.assert_not_called()
                page.drawer.entry.set_text("1234")
            if button:
                page.drawer.done()
                answer.assert_called()
        say(bluetooth={"devices": [device("Mouse"), {**near[0], "on": True}]})
        self.still()
        self.assertEqual((page.drawer, page.chosen), (None, None))

    def test_bluetooth_that_is_off_or_starting(self):
        page = self.open("bluetooth")
        for state, words, on in (({"on": False}, "Bluetooth is off.", False), ({"on": False, "wanted": True}, "Bluetooth is starting.", True),
                                 ({"devices": []}, "Put the device into pairing mode. It appears here.", True)):
            say(bluetooth=state)
            self.rest(.05)
            self.assertIn(words, self.words())
            self.assertEqual(page.switch.get_active(), on)

    def test_sound_outputs(self):
        use = self.instead(S.Audio, "use")
        page = self.open("sound")
        self.click(page.rows[2].button)
        use.assert_called_once_with(2)
        say(audio={"output": 2})
        self.rest(.05)
        self.assertEqual([page.rows[n].body.get_style_context().has_class("on") for n in (1, 2)], [False, True])

    def test_the_on_screen_keyboard(self):
        page = self.open("keyboard")
        self.click(page.rows["tap"].button)
        self.assertEqual(self.desk.asked, [["orion-osk", "tap"]])
        self.assertTrue(page.rows["tap"].body.get_style_context().has_class("on"))


class Shape(Case):
    def test_the_edge_beside_the_dock_never_moves(self):
        self.quick.prepare()
        card, seen = self.quick.card, set()
        if not card.alpha:
            self.skipTest("the windows of this desktop cannot be transparent")
        glide = card.glide.step
        for edge, rest in (("bottom", lambda: card.tall - card.high - card.top), ("top", lambda: card.top)):
            self.desk.place = {"edge": edge}
            self.open()
            card.glide.step = lambda value, rest=rest: (glide(value), seen.add((rest(), card.high)))
            for name in ("network", "home", "bluetooth", "sound", "home"):
                self.quick.go(name)
                self.still()
            self.assertEqual({place for place, _high in seen}, {0})
            self.assertGreater(len({high for _place, high in seen}), 8)
            self.assertEqual(card.window.get_allocated_height(), card.tall + 2 * card.room)
            self.quick.close()

    def test_a_long_list_stays_on_the_screen(self):
        say(network={"networks": [network(f"Network {n}", bars=n % 3 + 1) for n in range(60)], "searching": False})
        page = self.open("network")
        card, place = self.quick.card, page.view.place
        self.assertLessEqual(card.high + card.gap + 8, card.monitor.get_geometry().height)
        self.assertEqual([edge.get_visible() for edge in page.view.edges], [False, True])
        place.set_value(place.get_upper())
        self.assertEqual([edge.get_visible() for edge in page.view.edges], [True, False])

    def test_no_word_is_cut(self):
        nets = [network("Home", on=True), network("Cafe", "open"), network("Office", "enterprise")]
        for size in (80, 100, 130, 160):
            self.desk.config.own["look.size"] = size
            self.desk.look()
            self.quick.changed({"look.size"})
            say(network={"networks": nets, "searching": False}, battery={"charging": True})
            for name in ("home", *Q.Quick.PAGES):
                for label in walk(self.open(name)):
                    if isinstance(label, Gtk.Label) and label.get_mapped():
                        self.assertFalse(label.get_layout().is_ellipsized(), (size, name, label.get_text()))

    def test_another_size_of_everything(self):
        self.open("network")
        old, wide = self.quick.card, self.quick.card.wide
        self.desk.config.own["look.size"] = 130
        self.quick.changed({"look.size"})
        self.assertFalse(self.quick.is_open or self.quick.following)
        self.assertIsNone(old.window.get_window())
        self.open()
        self.assertEqual(self.quick.card.wide, round(wide * 1.3))

    def test_another_screen(self):
        self.open("network")
        self.quick._place_again()
        self.still()
        self.assertTrue(self.quick.is_open)
        self.assertIs(self.quick.page, self.quick.pages["network"])

    @unittest.skipUnless(SCREEN and layer.is_wayland(), "Wayland")
    def test_it_makes_room_for_the_on_screen_keyboard(self):
        self.open("bluetooth")
        card, screen = self.quick.card, self.quick.card.monitor.get_geometry()
        keys = Gtk.Window()
        keys.set_size_request(-1, 160)
        self.addCleanup(keys.destroy)
        layer.attach(keys, "test-keys", edges=("left", "right", "bottom"), reserve=160)
        before = card.places["bottom"]
        keys.show()
        self.quick._keys_changed(True, True)
        self.until(lambda: card.places["bottom"] != before)
        self.still()
        self.assertLessEqual(card.high, screen.height - 160 - 16)
        self.assertEqual(card.layer._reserve, 0)
        keys.hide()
        self.quick._keys_changed(True, False)
        self.still()
        self.assertEqual((card.places["bottom"], card.layer._reserve), (before, -1))

    def test_opened_and_closed_all_the_time(self):
        card, dice = None, random.Random(7)
        for _ in range(60):
            self.quick.toggle()
            if self.quick.is_open and dice.random() < .5:
                self.quick.go(dice.choice(list(Q.Quick.PAGES)))
            self.rest(dice.choice((0, .01, .05, .2)))
            self.assertIs(self.quick.card, card or self.quick.card)
            card = self.quick.card
        self.quick.close()
        self.until(lambda: not self.quick.following)
        self.assertFalse(card.window.get_mapped() or card.sheet and card.sheet.get_mapped())
        self.assertIs(self.quick.page, self.quick.pages["home"])
        self.open()
        self.assertEqual((self.quick.is_open, card.window.get_opacity(), self.quick.page.get_opacity()), (True, 1, 1))

    def test_it_keeps_nothing(self):
        def rounds(count):
            for n in range(count):
                self.quick.open()
                self.rest(.03)
                self.quick.go(("network", "bluetooth", "keyboard", "sound")[n % 4])
                self.rest(.03)
                self.quick.close()
                self.until(lambda: not self.quick.following)
            gc.collect()
            return memory(), len(Gtk.Window.list_toplevels()), len(os.listdir("/proc/self/fd"))
        rounds(20)
        before, after = rounds(5), rounds(50)
        self.assertLess(after[0] - before[0], 1.5)
        self.assertEqual(after[1:], before[1:])


class Passwords(Case):
    """From the click on a network to the connection, with a router that knows its passwords."""
    network = None

    def setUp(self):
        super().setUp()
        Passwords.network = S.shared.network = self.network or S.Network()
        self.router = T.Router(pace=20)
        for name, strength, lock in (("Home", 80, "psk"), ("Cafe", 60, "open"), ("Office", 40, "enterprise")):
            self.router.point(name, strength, lock, "starlight" if lock == "psk" else None)
        self.router.start()
        self.addCleanup(self.router.stop)
        self.list = self.open("network")
        self.until(lambda: len(self.list.known) == 3)
        self.still()

    def row(self, name):
        return next(self.list.rows[key] for key, known in self.list.known.items() if known["name"] == name)

    def pick(self, name):
        self.click(self.row(name).button)

    def note(self, name):
        return self.row(name).note.get_text() if self.row(name).note.get_visible() else ""

    def type(self, words):
        self.list.drawer.entry.set_text(words)
        self.list.drawer.join.clicked()

    def test_a_wrong_password_and_the_right_one(self):
        self.pick("Home")
        drawer = self.list.drawer
        self.assertEqual(self.note("Home"), "Enter the password")
        drawer.entry.set_text("short")
        self.assertFalse(drawer.join.get_sensitive())
        drawer.entry.activate()
        self.rest(.05)
        self.assertNotIn("AddAndActivateConnection", self.router.asked)
        self.type("not this one")
        self.until(lambda: self.note("Home") == S.WRONG)
        self.assertTrue(drawer is self.list.drawer and drawer.entry.get_sensitive())
        self.type("starlight")
        self.until(lambda: self.note("Home").startswith("Connected"))
        self.until(lambda: not self.list.chosen)
        self.assertEqual(drawer.entry.get_text(), "")
        self.still()
        self.assertFalse(self.row("Home").body.get_style_context().has_class("open"))

    def test_open_and_saved_networks_need_no_words(self):
        self.pick("Cafe")
        self.until(lambda: self.note("Cafe").startswith("Connected"))
        self.assertIsNone(self.list.chosen)
        self.router.profile("Home", "starlight")
        self.until(lambda: self.note("Home") == "Saved")
        self.pick("Home")
        self.until(lambda: self.note("Home").startswith("Connected"))
        self.assertIsNone(self.list.drawer)

    def test_a_saved_password_that_became_wrong(self):
        self.router.profile("Home", "old password")
        self.until(lambda: self.note("Home") == "Saved")
        self.pick("Home")
        self.until(lambda: self.list.drawer)
        self.assertEqual(self.note("Home"), S.WRONG)
        self.type("starlight")
        self.until(lambda: self.note("Home").startswith("Connected"))

    def test_disconnect_and_forget(self):
        self.pick("Cafe")
        self.until(lambda: self.note("Cafe").startswith("Connected"))
        self.pick("Cafe")
        leave, forget = [w for w in walk(self.row("Cafe").drawer) if isinstance(w, Gtk.Button)]
        leave.clicked()
        self.until(lambda: self.note("Cafe") == "Saved")
        self.pick("Cafe")
        self.until(lambda: self.note("Cafe").startswith("Connected"))
        self.pick("Cafe")
        forget = [w for w in walk(self.row("Cafe").drawer) if isinstance(w, Gtk.Button)][1]
        forget.clicked()
        self.until(lambda: self.note("Cafe") == "")
        self.assertFalse(self.router.profiles)

    def test_company_networks_open_the_tool_of_the_system(self):
        self.instead(Q.Quick, "network_tool", lambda self: ["editor"])
        self.pick("Office")
        self.assertEqual((self.desk.asked, self.quick.is_open), ([["editor", "--create", "--type=802-11-wireless"]], False))

    def test_a_network_that_vanishes_while_somebody_types(self):
        self.pick("Home")
        self.list.drawer.entry.set_text("starli")
        path = next(path for path, faces in self.router.objects.items() if faces.get(S.POINT, {}).get("Ssid") and
                    bytes(faces[S.POINT]["Ssid"].unpack()) == b"Home")
        self.router.remove(path)
        self.until(lambda: self.note("Home") == "Out of reach")
        self.assertEqual(self.list.drawer.entry.get_text(), "starli")
        self.list.give_up()
        self.until(lambda: len(self.list.known) == 2)

    def test_the_key_escape_goes_back_step_by_step(self):
        event = Gdk.Event.new(Gdk.EventType.KEY_PRESS)
        event.keyval = Gdk.KEY_Escape
        press = lambda: self.quick.card._key(self.quick.card.window, event.key)  # noqa: E731
        self.pick("Home")
        press()
        self.assertEqual((self.list.chosen, self.quick.page), (None, self.list))
        press()
        self.assertEqual((self.quick.page, self.quick.is_open), (self.quick.pages["home"], True))
        press()
        self.assertFalse(self.quick.is_open)

    def test_what_is_open_is_given_up_with_the_card(self):
        self.pick("Home")
        drawer = self.list.drawer
        drawer.entry.set_text("starlight")
        self.quick.close()
        self.until(lambda: not self.quick.following)
        self.assertEqual((drawer.entry.get_text(), self.list.drawer, S.shared.network.state["attempt"]), ("", None, None))
        self.assertNotIn("networks", S.shared.network.state)

    def test_the_rows_keep_their_places(self):
        names = [known["name"] for known in self.list.known.values()]
        self.router.point("Office", 99, "enterprise")
        self.router.point("Another", 99, "psk", "x" * 8)
        self.until(lambda: len(self.list.known) == 4)
        self.assertEqual([known["name"] for known in self.list.known.values()], [*names, "Another"])

    def test_a_double_click_picks_nothing(self):
        self.quick.go("home")
        self.quick.pages["home"].network.name.clicked()
        self.until(lambda: self.list.rows)
        next(iter(self.list.rows.values())).button.clicked()
        self.assertIsNone(self.list.chosen)
        self.assertNotIn("ActivateConnection", self.router.asked)


class Pill(Case):
    def setUp(self):
        super().setUp()
        self.pill = overlay.Overlay(self.desk)
        self.steps = []
        for part in (S.Audio, S.Brightness):
            self.instead(part, "step", lambda part, by: self.steps.append(by))
        self.addCleanup(lambda: self.pill.card and self.pill.card.window.destroy())

    def test_it_comes_and_goes(self):
        self.pill.key("volume", "up")
        self.assertEqual((self.pill.is_open, self.steps, self.pill.number.get_text()), (True, [overlay.STEP], "42"))
        window, start = self.pill.card.window, time.monotonic()
        self.assertEqual((self.pill.card.sheet, self.pill.card.wants_keyboard), (None, False))
        self.until(lambda: not self.pill.is_open)
        self.assertAlmostEqual(time.monotonic() - start, overlay.STAYS, delta=.2)
        self.until(lambda: not window.get_mapped())
        self.pill.key("brightness", "down")
        self.assertEqual((self.pill.card.window, self.steps, self.pill.number.get_text()), (window, [5, -5], "70"))

    def test_a_key_that_is_held_down(self):
        for n in range(30):
            self.pill.key("volume", "up")
            say(audio={"volume": 43 + n})
            self.rest(.05)
        self.assertEqual((len(self.steps), self.pill.is_open, self.pill.number.get_text()), (30, True, "72"))

    def test_it_stays_away_while_the_card_shows_the_same(self):
        self.desk.parts["quick"] = self.quick
        self.open()
        self.pill.key("volume", "up")
        self.assertEqual((self.steps, self.pill.is_open), ([5], False))

    def test_a_computer_without_sound(self):
        say(audio=None)
        self.pill.key("volume", "mute")
        self.assertFalse(self.pill.is_open)
        self.until(lambda: self.pill.is_open)
        self.assertEqual(self.words(self.pill.card.window), ["No sound output"])

    def test_nonsense(self):
        for what, way in (("volume", "loud"), ("light", "up"), ("", "")):
            self.pill.key(what, way)
        self.assertEqual((self.steps, self.pill.is_open), ([], False))

    def test_another_size_of_everything(self):
        self.pill.key("volume", "up")
        self.pill.changed({"look.size"})
        self.pill.key("volume", "up")
        self.assertTrue(self.pill.is_open)


class Alone(Case):
    def test_each_part_runs_by_itself_and_complains_about_nothing(self):
        here = {**os.environ, "PIPEWIRE_RUNTIME_DIR": HOME}
        for command, seconds in (("quick network", 3), ("overlay volume up", 8)):
            alone = subprocess.Popen([sys.executable, "-X", "dev", "-W", "ignore::DeprecationWarning", "-m", *f"orion_shell.{command}".split()],
                                     cwd=SHELL, env=here, stderr=subprocess.PIPE, text=True)
            try:
                self.assertEqual((alone.wait(seconds), command[:7]), (0, "overlay"))
            except subprocess.TimeoutExpired:
                alone.terminate()
                self.assertEqual(command[:5], "quick")
            self.assertEqual(alone.communicate()[1], "")


if __name__ == "__main__":
    unittest.main(warnings="ignore")  # GTK 3 calls half of itself deprecated
