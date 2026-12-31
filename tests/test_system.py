#!/usr/bin/env python3
"""system.py against stand-ins for the services of a computer, on message buses of its own: nothing of this computer is
touched, no screen, no network. Needs dbus-daemon. What needs python3-dbusmock or PipeWire is skipped without them."""
import json
import os
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import time
import unittest
import wave

ROOT = os.path.realpath(tempfile.mkdtemp(prefix="orion-test-"))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "shell"))
from gi.repository import Gio, GLib  # noqa: E402
from orion_shell import system as S  # noqa: E402

os.environ["GIO_USE_VFS"] = "local"
BUS, BUS_RULES = None, """<!DOCTYPE busconfig PUBLIC "-//freedesktop//DTD D-Bus Bus Configuration 1.0//EN"
 "http://www.freedesktop.org/standards/dbus/1.0/busconfig.dtd">
<busconfig><type>session</type><listen>unix:tmpdir=%s</listen><policy context="default"><allow send_destination="*" eavesdrop="true"/>
<allow eavesdrop="true"/><allow own="*"/></policy></busconfig>"""


def setUpModule():
    """One private bus plays both the system's and the session's."""
    global BUS
    if not shutil.which("dbus-daemon"):
        raise unittest.SkipTest("dbus-daemon is missing")
    with open(ROOT + "/bus.conf", "w", encoding="ascii") as file:
        file.write(BUS_RULES % ROOT)
    BUS = subprocess.Popen(["dbus-daemon", "--config-file=" + ROOT + "/bus.conf", "--nofork", "--print-address"], stdout=subprocess.PIPE, text=True)
    BUS.address = BUS.stdout.readline().strip()
    os.environ.update(DBUS_SYSTEM_BUS_ADDRESS=BUS.address, DBUS_SESSION_BUS_ADDRESS=BUS.address, XDG_CONFIG_HOME=ROOT + "/config")
    for kind in (Gio.BusType.SYSTEM, Gio.BusType.SESSION):
        if Gio.bus_get_sync(kind).get_guid() != own_bus().get_guid():
            raise unittest.SkipTest("run this file alone: this process already uses the real bus")


def tearDownModule():
    if BUS:
        for kind in (Gio.BusType.SYSTEM, Gio.BusType.SESSION):
            Gio.bus_get_sync(kind).set_exit_on_close(False)
        BUS.terminate()
        BUS.wait()
        BUS.stdout.close()
    shutil.rmtree(ROOT)


def own_bus(address=None):
    """Another program's connection to the bus."""
    flags = Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION
    return Gio.DBusConnection.new_for_address_sync(address or BUS.address, flags, None, None)


def variant(value):
    """The type a service would use for this value; a Variant stays what it is."""
    if isinstance(value, GLib.Variant):
        return value
    kind = {bool: "b", int: "u", str: "o" if str(value).startswith("/") else "s", bytes: "ay"}[type(value)]
    return GLib.Variant(kind, value)


# a small NetworkManager

NM, ROOT_PATH = S.NM, S.NM_ROOT
RADIO, CABLE, IDLE = ROOT_PATH + "/Devices/1", ROOT_PATH + "/Devices/2", 30
INTERFACES = {name: Gio.DBusNodeInfo.new_for_xml(f'<node><interface name="{name}">{methods}</interface></node>').interfaces[0] for name, methods in {
    S.MANAGER: '<method name="GetManagedObjects"><arg type="a{oa{sa{sv}}}" direction="out"/></method>',
    S.PROPERTIES: '<method name="Set"><arg type="s"/><arg type="s"/><arg type="v"/></method>',
    NM: '<method name="ActivateConnection"><arg type="o"/><arg type="o"/><arg type="o"/><arg type="o" direction="out"/></method>'
        '<method name="AddAndActivateConnection"><arg type="a{sa{sv}}"/><arg type="o"/><arg type="o"/><arg type="o" direction="out"/>'
        '<arg type="o" direction="out"/></method><method name="DeactivateConnection"><arg type="o"/></method>',
    S.AGENTS: '<method name="Register"><arg type="s"/></method><method name="Unregister"/>',
    S.DEVICE: '<method name="Disconnect"/>', S.WIFI: '<method name="RequestScan"><arg type="a{sv}"/></method>',
    S.PROFILE: '<method name="GetSettings"><arg type="a{sa{sv}}" direction="out"/></method><method name="Update"><arg type="a{sa{sv}}"/></method>'
               '<method name="Delete"/>'}.items()}


class Router:
    """NetworkManager with a radio and a socket. It knows the password of every network, asks for a better one like the
    real service does, and fails in the same ways."""
    LOCKS = {"open": 0, "psk": 0x100, "sae": 0x400, "enterprise": 0x200}

    def __init__(self, address=None, pace=5):
        self.bus, self.pace = own_bus(address), pace  # pace: milliseconds for each step on the way
        self.objects, self.exported, self.profiles, self.passwords, self.agents = {}, {}, {}, {}, {}
        self.asked, self.count, self.name, self.way, self.active, self.no_address = [], 0, 0, None, None, set()
        self.export("/org/freedesktop", S.MANAGER)
        self.export(ROOT_PATH + "/AgentManager", S.AGENTS)
        self.add(ROOT_PATH, {NM: {"WirelessEnabled": True, "WirelessHardwareEnabled": True, "Connectivity": 4, "PrimaryConnection": "/"}}, S.PROPERTIES)
        self.add(RADIO, {S.DEVICE: {"DeviceType": 2, "Interface": "wlan0", "State": IDLE, "Managed": True, "ActiveConnection": "/", "Ip4Config": "/"}, S.WIFI: {}})

    def start(self):
        self.name = Gio.bus_own_name_on_connection(self.bus, NM, Gio.BusNameOwnerFlags.NONE, None, None)

    def stop(self):
        Gio.bus_unown_name(self.name)

    def export(self, path, *interfaces):
        self.exported[path] = [self.bus.register_object(path, INTERFACES[name], self._called, None, None) for name in interfaces if name in INTERFACES]

    def add(self, path, faces, *more):
        self.objects[path] = {name: {key: variant(value) for key, value in values.items()} for name, values in faces.items()}
        self.export(path, *faces, *more)
        self.tell("/org/freedesktop", S.MANAGER, "InterfacesAdded", GLib.Variant("(oa{sa{sv}})", (path, self.objects[path])))

    def remove(self, path):
        faces = list(self.objects.pop(path, ()))
        for number in self.exported.pop(path, ()):
            self.bus.unregister_object(number)
        self.tell("/org/freedesktop", S.MANAGER, "InterfacesRemoved", GLib.Variant("(oas)", (path, faces)))

    def put(self, path, interface, **values):
        values = {name: variant(value) for name, value in values.items()}
        self.objects[path][interface].update(values)
        self.tell(path, S.PROPERTIES, "PropertiesChanged", GLib.Variant("(sa{sv}as)", (interface, values, [])))

    def tell(self, path, interface, member, values):
        self.bus.emit_signal(None, path, interface, member, values)

    # what is there

    def point(self, name, strength, lock="open", password=None, **more):
        name = name if isinstance(name, bytes) else name.encode()
        self.count += 1
        path = f"{ROOT_PATH}/AccessPoint/{self.count}"
        self.passwords[name] = password
        self.add(path, {S.POINT: {"Ssid": name, "Strength": GLib.Variant("y", strength), "Mode": 2, "Flags": 1 if lock == "wep" else 0, "WpaFlags": 0,
                                  "RsnFlags": self.LOCKS.get(lock, 0), **more}})
        return path

    def profile(self, name, password=None, used=1, **more):
        """A network that was used before."""
        settings = {"connection": {"id": name, "type": S.RADIO, "timestamp": GLib.Variant("t", used)}, S.RADIO: {"ssid": name.encode()}, **more}
        if password:
            settings[S.LOCK] = {"key-mgmt": "wpa-psk", "psk": password}
        return self._keep({part: {key: variant(value) for key, value in values.items()} for part, values in settings.items()})

    def _keep(self, settings):
        self.count += 1
        path = f"{ROOT_PATH}/Settings/{self.count}"
        self.profiles[path] = settings
        self.add(path, {S.PROFILE: {}})
        return path

    # what is asked

    def _called(self, _bus, sender, path, interface, method, args, request):
        self.asked.append(method)
        answer = getattr(self, "_" + method)(path, sender, *(args.get_child_value(n) for n in range(args.n_children())))
        request.return_value(answer)

    def _GetManagedObjects(self, *_):
        return GLib.Variant("(a{oa{sa{sv}}})", (self.objects,))

    def _Set(self, path, _sender, interface, name, value):
        value = value.get_variant()
        self.put(path, interface.get_string(), **{name.get_string(): value})
        if name.get_string() == "WirelessEnabled":
            self.move(IDLE if value.get_boolean() else 20)

    def _RequestScan(self, *_):
        pass

    def _Register(self, _path, sender, _name):
        self.agents[sender] = True

    def _Unregister(self, _path, sender):
        self.agents.pop(sender, None)

    def _GetSettings(self, path, _sender):
        public = {part: {name: value for name, value in values.items() if name != "psk"} for part, values in self.profiles[path].items()}
        return GLib.Variant("(a{sa{sv}})", (public,))

    def _Update(self, path, _sender, settings):
        self.profiles[path] = S.typed(settings)
        self.tell(path, S.PROFILE, "Updated", None)

    def _Delete(self, path, _sender):
        if self.active and self.active[1] == path:
            self.end()
        self.profiles.pop(path)
        self.remove(path)

    def _AddAndActivateConnection(self, path, sender, settings, device, point):
        profile = self._keep(S.typed(settings))
        return GLib.Variant("(oo)", (profile, *self._ActivateConnection(path, sender, GLib.Variant("o", profile), device, point).unpack()))

    def _ActivateConnection(self, _path, _sender, profile, _device, point):
        self.end()
        self.count += 1
        active, name = f"{ROOT_PATH}/ActiveConnection/{self.count}", bytes(self.profiles[profile.get_string()][S.RADIO]["ssid"].unpack())
        self.add(active, {S.ACTIVE: {"Type": S.RADIO, "Id": self.profiles[profile.get_string()]["connection"]["id"], "SpecificObject": point}})
        self.put(RADIO, S.DEVICE, ActiveConnection=active)
        self.active = active, profile.get_string()
        self.way = self._steps(name, profile.get_string(), point.get_string())
        self._go()
        return GLib.Variant("(o)", (active,))

    def _DeactivateConnection(self, _path, _sender, active):
        if self.active and self.active[0] == active.get_string():
            self.end()

    def _Disconnect(self, *_):
        self.end()

    # the way to a connection

    def move(self, state, reason=0):
        old = self.objects[RADIO][S.DEVICE]["State"].unpack()
        self.put(RADIO, S.DEVICE, State=state)
        self.tell(RADIO, S.DEVICE, "StateChanged", GLib.Variant("(uuu)", (state, old, reason)))

    def end(self):
        if self.way:
            self.way.close()
        self.way = None
        if self.active:
            active, self.active = self.active, None
            self.put(RADIO, S.DEVICE, ActiveConnection="/", Ip4Config="/")
            self.put(ROOT_PATH, NM, PrimaryConnection="/")
            self.move(IDLE)
            self.remove(active[0])

    def _go(self, answer=None):
        way = self.way

        def on(answer=None):
            if way is self.way:
                self._go(answer)
            return False
        try:
            step = way.send(answer)
        except StopIteration as result:
            if result.value == "failed":
                self.end()
            return
        if callable(step):
            step(on)
        else:
            self.move(*step)
            GLib.timeout_add(self.pace, on)

    def _steps(self, name, profile, point):
        for state in (40, 50, 60):
            yield (state,)
        flags = 1
        while self.passwords.get(name) not in (None, self.secret(profile)):
            if self.passwords[name] == "":
                yield 120, 11
                return "failed"
            flags |= 2 if self.secret(profile) else 0
            answer = yield lambda then, flags=flags: self._ask(profile, flags, then)
            if not answer:
                yield 120, 7
                return "failed"
            self.profiles[profile].setdefault(S.LOCK, {}).update(S.typed(answer.get_child_value(0)).get(S.LOCK, {}))
        if point not in self.objects:
            yield 120, 53
            return "failed"
        yield (70,)
        if name in self.no_address:
            yield 120, 5
            return "failed"
        self.count += 1
        address = f"{ROOT_PATH}/IP4Config/{self.count}"
        self.add(address, {S.ADDRESS: {"AddressData": GLib.Variant("aa{sv}", [{"address": GLib.Variant("s", "192.168.1.77"), "prefix": GLib.Variant("u", 24)}])}})
        self.put(RADIO, S.DEVICE, Ip4Config=address)
        yield (90,)
        self.put(ROOT_PATH, NM, PrimaryConnection=self.active[0])
        yield (100,)

    def secret(self, profile):
        value = self.profiles[profile].get(S.LOCK, {}).get("psk")
        return value.unpack() if value else ""

    def _ask(self, profile, flags, then):
        """Ask the programs that offered to know passwords, as the real service does: not us ourselves."""
        def answered(bus, result):
            try:
                then(bus.call_finish(result))
            except GLib.Error as problem:
                self.asked.append(problem.message.split(":")[1])
                then(None)
        if not self.agents:
            return GLib.idle_add(then, None)
        settings = self._GetSettings(profile, "").get_child_value(0)
        args = GLib.Variant.new_tuple(settings, *(GLib.Variant(*v) for v in (("o", profile), ("s", S.LOCK), ("as", []), ("u", flags))))
        self.bus.call(next(iter(self.agents)), ROOT_PATH + "/SecretAgent", S.AGENT, "GetSecrets", args, None, Gio.DBusCallFlags.NONE, 60000, None, answered)


class Case(unittest.TestCase):
    def until(self, true, seconds=6):
        """Let everything run until this is true."""
        end, context = time.monotonic() + seconds, GLib.MainContext.default()
        alarm = GLib.timeout_add(20, lambda: True)
        try:
            while not true():
                self.assertLess(time.monotonic(), end, "it did not happen")
                context.iteration(True)
        finally:
            GLib.source_remove(alarm)

    def rest(self, seconds=.1):
        end = time.monotonic() + seconds
        self.until(lambda: time.monotonic() > end)

    def folder(self, **files):
        """A made-up folder of the kernel: name__file="content"."""
        root = tempfile.mkdtemp(dir=ROOT)
        for name, content in files.items():
            path = os.path.join(root, *name.split("__"))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as file:
                file.write(f"{content}\n")
        return root


# small things

class Words(unittest.TestCase):
    def test_names_from_outside_become_one_harmless_line(self):
        for given, wanted in ((b"Home", "Home"), (b"a\nb\tc", "a b c"), (b"caf\xe9", "caf\ufffd"), ("\u202egnp.exe", "gnp.exe"), (b"\0\0\0", ""),
                              ("  many   spaces ", "many spaces"), ("بيت", "بيت"), ([72, 105], "Hi"), ("a\x1b[31mb", "a[31mb")):
            self.assertEqual(S.readable(given), wanted)

    def test_what_a_network_asks_for(self):
        for flags, wanted in (({}, "open"), ({"Flags": 1}, "wep"), ({"RsnFlags": 0x188}, "psk"), ({"WpaFlags": 0x144, "RsnFlags": 0}, "psk"),
                              ({"RsnFlags": 0x588}, "psk"), ({"RsnFlags": 0x488}, "sae"), ({"RsnFlags": 0x288}, "enterprise"),
                              ({"RsnFlags": 0x2088}, "enterprise"), ({"RsnFlags": 0x888}, "owe"), ({"Flags": 1, "WpaFlags": 0x144}, "psk")):
            self.assertEqual(S.lock_of(flags), wanted, flags)

    def test_the_bars_file_keeps_everything_else(self):
        for text in ("", "[panel]\nposition=top\n", "# mine\n[panel]\na=1\n\n[other]\nb=2\n", "[notify]\ntimeout=5\n", "[notify]\ntimeout=5\n[panel]\na=1\n"):
            quiet = S.with_quiet(text, True)
            self.assertTrue(S.is_quiet(quiet), text)
            self.assertFalse(S.is_quiet(text))
            self.assertEqual(S.with_quiet(quiet, True), quiet)
            self.assertEqual(S.with_quiet(quiet, False), text)
        self.assertEqual(S.with_quiet("[notify]\nlibnotify = true\nlibnotify=false\n", True), "[notify]\nlibnotify=false\n")
        self.assertFalse(S.is_quiet("[panel]\nlibnotify=false\n"))

    def test_names_of_sound_outputs(self):
        for props, name, sign in (({"alsa.card_name": "vc4-hdmi-0"}, "HDMI 1", None), ({"alsa.card_name": "vc4-hdmi-1", "node.name": "hdmi"}, "HDMI 2", "display"),
                                  ({"api.alsa.card.name": "bcm2835 Headphones", "node.description": "bcm2835"}, "Headphone jack", "headphones"),
                                  ({"node.description": "USB Audio Analog Stereo"}, "USB Audio", "speaker-fill"),
                                  ({"node.description": "WH-1000XM4", "node.name": "bluez_output.1"}, "WH-1000XM4", "bluetooth"), ({}, "Sound", "speaker-fill")):
            self.assertEqual(S.output_name(props), name)
            if sign:
                self.assertEqual(S.output_sign(props), sign, props)

    def test_only_different_things_are_told_and_only_once(self):
        part, told = S.Part(), []
        part.connect(lambda: told.append(1))
        for _ in range(3):
            part._show(True, {"a": 1})
        part._show(True, {"a": 2})
        while GLib.MainContext.default().iteration(False):
            pass
        self.assertEqual(told, [1])

    def test_a_timer_can_wait_for_parts_of_a_second(self):
        start, rang = time.monotonic(), []
        S.Timer(lambda: rang.append(time.monotonic())).set(1.2)
        while not rang:
            GLib.MainContext.default().iteration(True)
        self.assertAlmostEqual(rang[0] - start, 1.2, delta=.15)


# network

class Networks(Case):
    def setUp(self):
        self.router = Router()
        self.router.point("Home", 82, "psk", "starlight")
        self.router.point("Home", 30, "psk", "starlight")
        self.router.point("Cafe", 48)
        self.router.point("Office", 40, "enterprise", "?")
        self.router.start()
        self.network = S.Network()
        self.network.start()
        self.until(lambda: self.network.state.get("networks"))
        self.addCleanup(self.finish)

    def finish(self):
        self.network.cancel()
        self.network.stop()
        self.router.stop()
        self.until(lambda: not self.network.available)

    def entry(self, name):
        return next((n for n in self.network.state["networks"] if n["name"] == name), None)

    @property
    def attempt(self):
        return self.network.state.get("attempt") or {}

    def test_the_list(self):
        self.assertEqual([(n["name"], n["asks"], n["bars"], n["saved"]) for n in self.network.state["networks"]],
                         [("Home", "password", 3, None), ("Cafe", "open", 2, None), ("Office", "enterprise", 2, None)])
        self.assertEqual((self.network.sign, self.network.words), ("wifi-off", "Not connected"))
        self.router.profile("Cafe")
        self.until(lambda: self.network.state["networks"][0]["name"] == "Cafe")
        self.assertTrue(self.entry("Cafe")["saved"])

    def test_strange_networks(self):
        self.router.point(b"\0\0\0\0", 99)
        self.router.point(b"", 99)
        self.router.point(b"caf\xe9\n\x1b[31m", 70)
        self.router.point("\u202e\u200b", 70)
        self.router.point("x" * 32, 70)
        self.router.point("another device", 70, Mode=1)
        self.router.point("Home", 90)
        self.until(lambda: len(self.network.state["networks"]) == 7)
        names = [n["name"] for n in self.network.state["networks"]]
        self.assertIn("caf\ufffd [31m", names)
        self.assertIn("Unnamed", names)
        self.assertEqual(names.count("Home"), 2)

    def test_open_network(self):
        self.network.join(self.entry("Cafe"))
        self.assertEqual(self.attempt["stage"], "busy")
        self.until(lambda: self.network.state["wifi"] == "on")
        self.assertFalse(self.attempt)
        self.assertEqual((self.network.sign, self.network.words, self.network.state["address"]), ("wifi-2", "Cafe", "192.168.1.77"))
        self.assertTrue(self.entry("Cafe")["on"])
        self.until(lambda: not self.router.agents)
        self.network.leave()
        self.until(lambda: self.network.state["wifi"] == "idle")
        self.assertEqual(self.network.words, "Not connected")

    def test_right_password(self):
        self.network.join(self.entry("Home"), "starlight")
        self.until(lambda: self.network.state["main"] == "wifi")
        self.assertEqual(len(self.router.profiles), 1)
        self.until(lambda: self.entry("Home")["saved"])

    def test_never_a_moment_between_connecting_and_connected(self):
        seen = []
        self.network.connect(lambda: seen.append((self.attempt.get("stage"), self.network.state.get("wifi"))))
        self.network.join(self.entry("Home"), "starlight")
        self.until(lambda: self.network.state["wifi"] == "on")
        self.rest()
        self.assertNotIn((None, "busy"), seen)
        self.assertNotIn((None, "idle"), seen)

    def test_wrong_password_then_the_right_one(self):
        self.network.join(self.entry("Home"), "wrong password")
        self.until(lambda: self.attempt.get("stage") == "ask")
        self.assertEqual(self.attempt["why"], S.WRONG)
        self.network.join(self.entry("Home"), "still wrong")
        self.assertEqual(self.attempt["stage"], "busy")
        self.until(lambda: self.attempt.get("stage") == "ask")
        self.network.join(self.entry("Home"), "starlight")
        self.until(lambda: self.network.state["wifi"] == "on")
        self.assertEqual([self.router.secret(path) for path in self.router.profiles], ["starlight"])

    def test_wrong_password_and_giving_up_leaves_nothing_behind(self):
        self.network.join(self.entry("Home"), "wrong password")
        self.until(lambda: self.attempt.get("stage") == "ask")
        self.network.cancel()
        self.assertFalse(self.attempt)
        self.until(lambda: not self.router.profiles and not self.router.agents and not self.router.active)

    def test_giving_up_before_the_service_answered(self):
        self.network.join(self.entry("Home"), "starlight")
        self.network.cancel()
        self.rest(.3)
        self.assertEqual((self.router.profiles, self.router.agents, self.router.active, self.attempt), ({}, {}, None, {}))

    def test_closing_the_card_while_a_password_is_wanted(self):
        self.network.join(self.entry("Home"), "wrong password")
        self.until(lambda: self.attempt.get("stage") == "ask")
        self.network.stop()
        self.until(lambda: not self.router.profiles and not self.router.agents)
        self.assertEqual((self.attempt["stage"], self.attempt["why"]), ("failed", S.WRONG))
        self.network.start()

    def test_the_card_is_closed_already_when_the_password_turns_out_wrong(self):
        self.network.join(self.entry("Home"), "wrong password")
        self.network.stop()
        self.until(lambda: self.attempt.get("stage") == "failed")
        self.assertEqual(self.attempt["why"], S.WRONG)
        self.until(lambda: not self.router.profiles)
        self.network.start()

    def test_a_network_that_does_not_say_why(self):
        self.router.point("Mute", 50, "psk", "")
        self.until(lambda: self.entry("Mute"))
        self.network.join(self.entry("Mute"), "some password")
        self.until(lambda: self.attempt.get("stage") == "failed")
        self.assertEqual(self.attempt["why"], S.NO_ANSWER)
        self.until(lambda: not self.router.profiles)

    def test_a_network_that_vanishes_on_the_way(self):
        path = self.router.point("Bus", 50)
        self.until(lambda: self.entry("Bus"))
        self.network.join(self.entry("Bus"))
        self.router.remove(path)
        self.until(lambda: self.attempt.get("stage") == "failed")
        self.assertEqual(self.attempt["why"], S.OUT_OF_REACH)
        self.assertIsNone(self.entry("Bus"))
        self.until(lambda: not self.router.profiles)
        self.network.cancel()
        self.assertFalse(self.attempt)

    def test_a_network_without_addresses_keeps_its_right_password(self):
        self.router.no_address.add(b"Home")
        self.network.join(self.entry("Home"), "starlight")
        self.until(lambda: self.attempt.get("stage") == "failed")
        self.assertEqual(self.attempt["why"], S.NO_ADDRESS)
        self.rest()
        self.assertEqual(len(self.router.profiles), 1)

    def test_a_saved_network_whose_password_was_changed(self):
        path = self.router.profile("Home", "the old one", **{"ipv4": {"method": "manual"}})
        self.until(lambda: self.entry("Home")["saved"] == path)
        self.network.join(self.entry("Home"))
        self.until(lambda: self.attempt.get("stage") == "ask")
        self.network.join(self.entry("Home"), "starlight")
        self.until(lambda: self.network.state["wifi"] == "on")
        self.assertEqual(self.router.secret(path), "starlight")

    def test_a_new_password_for_a_saved_network_keeps_its_other_settings(self):
        path = self.router.profile("Home", "the old one", **{"ipv4": {"method": "manual", "route-metric": GLib.Variant("x", 7)}})
        self.until(lambda: self.entry("Home")["saved"] == path)
        self.network.join(self.entry("Home"), "starlight")
        self.until(lambda: self.network.state["wifi"] == "on")
        self.assertEqual(self.router.profiles[path]["ipv4"]["route-metric"].print_(True), "int64 7")
        self.assertEqual(list(self.router.profiles), [path])

    def test_a_saved_network_stays_after_a_failure(self):
        path = self.router.profile("Home", "the old one")
        self.until(lambda: self.entry("Home")["saved"] == path)
        self.network.join(self.entry("Home"))
        self.until(lambda: self.attempt.get("stage") == "ask")
        self.network.cancel()
        self.rest()
        self.assertIn(path, self.router.profiles)

    def test_forgetting(self):
        self.network.join(self.entry("Home"), "starlight")
        self.until(lambda: self.network.state["wifi"] == "on" and self.entry("Home")["saved"])
        self.network.forget(self.entry("Home"))
        self.until(lambda: not self.router.profiles and not self.entry("Home")["saved"] and not self.entry("Home")["on"])

    def test_another_network_while_one_is_on_its_way(self):
        self.router.point("Slow", 60, "psk", "right password")
        self.until(lambda: self.entry("Slow"))
        self.network.join(self.entry("Slow"), "wrong password")
        self.until(lambda: self.attempt.get("stage") == "ask")
        self.network.join(self.entry("Cafe"))
        self.until(lambda: self.network.state["wifi"] == "on")
        self.assertEqual(self.network.words, "Cafe")
        self.rest()
        self.assertEqual(len(self.router.profiles), 1)

    def test_only_the_service_itself_gets_a_password(self):
        self.network.join(self.entry("Home"), "wrong password")
        self.until(lambda: self.attempt.get("stage") == "ask")
        curious, answers = own_bus(), []

        def answered(bus, result):
            with self.assertRaises(GLib.Error) as problem:
                bus.call_finish(result)
            answers.append(problem.exception.message)
        args = GLib.Variant("(a{sa{sv}}osasu)", ({S.RADIO: {"ssid": GLib.Variant("ay", b"Home")}}, "/", S.LOCK, [], 1))
        curious.call(Gio.bus_get_sync(Gio.BusType.SYSTEM).get_unique_name(), ROOT_PATH + "/SecretAgent", S.AGENT, "GetSecrets", args, None, 0, 5000, None, answered)
        self.until(lambda: answers)
        self.assertIn("NoSecrets", answers[0])
        self.assertEqual(self.attempt["stage"], "ask")

    def test_the_service_stops_and_comes_back(self):
        self.network.join(self.entry("Home"), "wrong password")
        self.until(lambda: self.attempt.get("stage") == "ask")
        self.router.stop()
        self.until(lambda: not self.network.available)
        self.assertEqual((self.network.state, self.network.words), ({}, "Not connected"))
        self.router.start()
        self.until(lambda: self.network.available and self.network.state["networks"])
        self.assertFalse(self.attempt)

    def test_switching_wifi_off_and_on(self):
        self.network.join(self.entry("Cafe"))
        self.until(lambda: self.network.state["wifi"] == "on")
        self.router.end()
        self.network.set_wifi(False)
        self.until(lambda: self.network.state["wifi"] == "off")
        self.assertEqual((self.network.state["networks"], self.network.words, self.network.sign), ([], "Off", "wifi-off"))
        self.network.set_wifi(True)
        self.until(lambda: self.network.state["wifi"] == "idle" and self.network.state["networks"])
        self.router.put(ROOT_PATH, NM, WirelessHardwareEnabled=False)
        self.until(lambda: self.network.state["blocked"])
        self.assertEqual(self.network.state["wifi"], "off")

    def test_a_cable(self):
        self.router.add(CABLE, {S.DEVICE: {"DeviceType": 1, "Interface": "eth0", "State": 20, "Managed": True, "ActiveConnection": "/", "Ip4Config": "/"}})
        self.until(lambda: self.network.state["cable"] == "off")
        self.router.put(CABLE, S.DEVICE, State=100)
        self.until(lambda: self.network.state["main"] == "ethernet")
        self.assertEqual((self.network.sign, self.network.words), ("ethernet", "Connected"))
        self.router.put(ROOT_PATH, NM, Connectivity=1)
        self.until(lambda: self.network.words == "No internet")
        self.router.put(ROOT_PATH, NM, Connectivity=2)
        self.until(lambda: self.network.words == "Sign-in needed")

    def test_many_networks_come_and_go(self):
        paths = [self.router.point(f"Net {n}", n % 100, "psk", "x") for n in range(120)]
        self.until(lambda: len(self.network.state["networks"]) == 123)
        told = []
        self.network.connect(lambda: told.append(1))
        for path in paths:
            self.router.put(path, S.POINT, Strength=GLib.Variant("y", 50))
        self.until(lambda: sum(n["bars"] == 2 for n in self.network.state["networks"]) == 122)
        self.assertLess(len(told), 40)
        for path in paths:
            self.router.remove(path)
        self.until(lambda: len(self.network.state["networks"]) == 3)

    def test_the_end_of_an_older_connection_is_not_ours(self):
        self.network.join(self.entry("Home"), "wrong password")
        self.until(lambda: self.attempt.get("stage") == "ask")
        self.network.join(self.entry("Cafe"))
        self.router.move(120, 7)
        self.until(lambda: self.network.state["wifi"] == "on")
        self.assertFalse(self.attempt)

    def test_the_radio_is_switched_off_or_pulled_out_on_the_way(self):
        self.router.pace = 200
        self.network.join(self.entry("Home"), "starlight")
        self.until(lambda: self.network.state["wifi"] == "busy")
        self.router.end()
        self.until(lambda: self.attempt.get("stage") == "failed")
        self.network.join(self.entry("Home"), "starlight")
        self.until(lambda: self.network.state["wifi"] == "busy")
        self.network.set_wifi(False)
        self.assertFalse(self.attempt)
        self.until(lambda: not self.router.profiles)

    def test_it_sleeps_while_no_card_is_open(self):
        self.network.stop()
        self.rest(.1)
        told = []
        self.network.connect(lambda: told.append(1))
        path = self.router.point("Far", 10)
        self.router.put(path, S.POINT, Strength=GLib.Variant("y", 90))
        self.rest(.2)
        self.assertEqual((told, self.network._scanner.source), ([], 0))
        self.network.start()


# the others, against python3-dbusmock

def mock(template, **settings):
    """Another program that plays a service with a template of python3-dbusmock."""
    try:
        import dbusmock  # noqa: F401
    except ImportError:
        raise unittest.SkipTest("python3-dbusmock is missing") from None
    words = [sys.executable, "-m", "dbusmock", "--template", template, "-p", json.dumps(settings)]
    process = subprocess.Popen(words, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return process


class Mocked(Case):
    def ask(self, name, path, interface, method, kinds="()", *values):
        return self.bus.call_sync(name, path, interface, method, GLib.Variant(kinds, values), None, 0, 5000, None)

    def there(self, name):
        return self.ask("org.freedesktop.DBus", "/", "org.freedesktop.DBus", "NameHasOwner", "(s)", name).unpack()[0]

    def play(self, name, template, **settings):
        self.bus = own_bus()
        process = mock(template, **settings)

        def finish():
            process.terminate()
            process.wait()
        self.addCleanup(finish)
        self.until(lambda: self.there(name))
        return process


class BluetoothMocked(Mocked):
    MOCK = "org.bluez.Mock"

    def setUp(self):
        self.service = self.play("org.bluez", "bluez5")
        self.ask("org.bluez", "/org/bluez", self.MOCK, "AddAdapter", "(ss)", "hci0", "deck")
        for address, name in (("11:22:33:44:55:66", "WH-1000XM4"), ("11:22:33:44:55:77", "Keys\n\u202e"), ("11:22:33:44:55:88", "Stranger")):
            self.ask("org.bluez", "/org/bluez", self.MOCK, "AddDevice", "(sss)", "hci0", address, name)
        for address, icon in (("11:22:33:44:55:66", "audio-headset"), ("11:22:33:44:55:77", "input-keyboard")):
            self.tell(address, S.NEIGHBOUR, Paired=GLib.Variant("b", True), Icon=GLib.Variant("s", icon))
        self.folder_ = self.folder(rfkill0__type="bluetooth")
        S.Bluetooth.RADIOS, S.Bluetooth.RFKILL = self.folder_, self.folder_ + "/switch"
        open(S.Bluetooth.RFKILL, "wb").close()
        self.part = S.Bluetooth()
        self.until(lambda: len(self.part.state.get("devices", ())) == 2)

    @staticmethod
    def path(address):
        return "/org/bluez/hci0/dev_" + address.replace(":", "_")

    def tell(self, address, interface, **values):
        path = self.path(address) if ":" in address else "/org/bluez/" + address
        self.ask("org.bluez", path, "org.freedesktop.DBus.Mock", "UpdateProperties", "(sa{sv})", interface, values)

    def switch(self):
        with open(S.Bluetooth.RFKILL, "rb") as file:
            return struct.unpack("IBBBB", file.read())[1:4]

    def test_devices_that_were_added(self):
        self.assertEqual([(d["name"], d["sign"], d["on"]) for d in self.part.state["devices"]],
                         [("Keys", "keyboard", False), ("WH-1000XM4", "headphones", False)])
        self.assertEqual(self.part.words, "On")

    def test_connecting_and_disconnecting(self):
        path = self.path("11:22:33:44:55:66")
        self.part.toggle_device(path)
        self.assertTrue(next(d for d in self.part.state["devices"] if d["path"] == path)["busy"])
        self.until(lambda: self.part.connected and not self.part.connected[0]["busy"])
        self.assertEqual((self.part.words, self.part.state["devices"][0]["name"]), ("WH-1000XM4", "WH-1000XM4"))
        self.part.toggle_device(path)
        self.until(lambda: not self.part.connected)
        self.assertEqual(self.part.state["devices"][1]["why"], "")

    def near(self):
        return [d["name"] for d in self.part.state["near"]]

    def test_searching(self):
        self.ask("org.bluez", "/org/bluez/hci0", S.ADAPTER, "SetDiscoveryFilter", "(a{sv})", {})
        self.tell("11:22:33:44:55:88", S.NEIGHBOUR, RSSI=GLib.Variant("n", -50))
        self.assertEqual(self.near(), [])
        self.part.start()
        self.until(lambda: self.near() == ["Stranger"])
        self.until(lambda: self.part.mirror.get("/org/bluez/hci0", S.ADAPTER).get("Discovering"))
        self.part.stop()
        self.until(lambda: not self.part.mirror.get("/org/bluez/hci0", S.ADAPTER).get("Discovering"))
        self.assertEqual(self.near(), [])

    def test_adding(self):
        path = self.path("11:22:33:44:55:88")
        self.tell("11:22:33:44:55:88", S.NEIGHBOUR, RSSI=GLib.Variant("n", -50))
        self.part.start()
        self.until(lambda: self.near() == ["Stranger"])
        self.part.add(path)
        self.assertTrue(self.part.state["near"][0]["busy"])
        self.until(lambda: any(d["name"] == "Stranger" and d["on"] for d in self.part.state["devices"]))
        self.assertEqual((self.near(), self.part.mirror.get(path, S.NEIGHBOUR)["Trusted"]), ([], True))
        self.part.remove(path)
        self.until(lambda: len(self.part.state["devices"]) == 2)

    def test_the_questions_of_an_agent(self):
        path, told = self.path("11:22:33:44:55:88"), []
        self.ask("org.bluez", path, "org.freedesktop.DBus.Mock", "AddMethod", "(sssss)", S.NEIGHBOUR, "Pair", "", "", "import time; time.sleep(0)")
        self.part.start()
        self.part._new = path
        self.part._look()

        class Request:
            def return_value(self, value):
                told.append(value.unpack() if value else ())

            def return_dbus_error(self, name, _words):
                told.append(name)
        def ask(method, form, *values, sender=None):
            self.part._question(None, sender or self.part.mirror.owner, "", "", method, GLib.Variant(form, values), Request())
        ask("RequestConfirmation", "(ou)", path, 42917)
        self.assertEqual((self.part.state["ask"], told), ({"path": path, "kind": "same", "code": "042917"}, []))
        self.part.answer()
        ask("RequestPinCode", "(o)", path)
        self.part.answer("0000")
        ask("RequestPasskey", "(o)", path)
        self.part.answer("001234")
        ask("DisplayPasskey", "(ouq)", path, 7, 0)
        self.assertEqual(self.part.state["ask"]["code"], "000007")
        self.assertEqual(told, [(), ("0000",), (1234,), ()])
        ask("RequestConfirmation", "(ou)", path, 1, sender=":1.99999")
        ask("RequestConfirmation", "(ou)", self.path("11:22:33:44:55:66"), 1)
        self.assertEqual(told[4:], ["org.bluez.Error.Rejected"] * 2)
        ask("RequestConfirmation", "(ou)", path, 1)
        self.part.cancel()
        self.assertEqual((told[6:], self.part.state["ask"]), (["org.bluez.Error.Rejected"], None))

    def test_a_device_that_does_not_answer(self):
        path = self.path("11:22:33:44:55:66")
        self.ask("org.bluez", path, "org.freedesktop.DBus.Mock", "AddMethod", "(sssss)", S.NEIGHBOUR, "Connect", "", "",
                 'raise dbus.exceptions.DBusException("br-connection-page-timeout", name="org.bluez.Error.Failed")')
        self.part.toggle_device(path)
        self.until(lambda: any(d["why"] for d in self.part.state["devices"]))
        device = next(d for d in self.part.state["devices"] if d["path"] == path)
        self.assertEqual((device["why"], device["busy"]), ("No answer. Is it switched on and near?", False))
        self.part.stop()
        self.assertFalse(any(d["why"] for d in self.part.state["devices"]))

    def test_switching(self):
        self.part.set_on(False)
        self.assertEqual(self.part.state["wanted"], False)
        self.until(lambda: not self.part.state["on"] and self.part.state["wanted"] is None)
        self.assertEqual((self.part.words, self.switch()), ("Off", (2, 3, 1)))
        self.part.set_on(True)
        self.assertEqual(self.switch(), (2, 3, 0))
        self.until(lambda: self.part.state["on"] and self.part.state["wanted"] is None)

    def test_a_radio_that_is_gone_while_it_is_blocked(self):
        self.ask("org.bluez", "/", "org.freedesktop.DBus.Mock", "RemoveObject", "(s)", "/org/bluez/hci0")
        for address in ("11:22:33:44:55:66", "11:22:33:44:55:77", "11:22:33:44:55:88"):
            self.ask("org.bluez", "/", "org.freedesktop.DBus.Mock", "RemoveObject", "(s)", self.path(address))
        self.bus.emit_signal(None, "/", S.MANAGER, "InterfacesRemoved", GLib.Variant("(oas)", ("/org/bluez/hci0", [S.ADAPTER])))
        self.part.mirror.refresh()
        self.until(lambda: not self.part.state.get("on"))
        self.assertTrue(self.part.available)
        self.part.set_on(True)
        self.assertEqual(self.part.words, "Starting")
        self.rest(.2)
        self.ask("org.bluez", "/org/bluez", self.MOCK, "AddAdapter", "(ss)", "hci0", "deck")
        self.part.mirror.refresh()
        self.until(lambda: self.part.state.get("on") and self.part.state["wanted"] is None)

    def test_the_service_stops(self):
        self.service.terminate()
        self.until(lambda: not self.part.available)
        self.assertEqual((self.part.state, self.part.words, self.part.connected), ({}, "Off", []))


class Light(Mocked):
    def setUp(self):
        self.files = S.Brightness.FOLDER = self.folder(**{"10-0045__type": "raw", "10-0045__max_brightness": 255, "10-0045__brightness": 128,
                                                          "10-0045__actual_brightness": 128})
        self.file = self.files + "/10-0045/brightness"

    def value(self):
        with open(self.file, encoding="ascii") as file:
            return int(file.read())

    def test_without_logind_the_file_itself(self):
        part = S.Brightness()
        self.until(lambda: part.available)
        self.assertEqual(part.state["level"], 50)
        part.set_level(100)
        self.assertEqual(part.state["level"], 100)
        self.until(lambda: self.value() == 255)
        for wanted in (95, 90):
            part.step(-5)
            self.assertEqual(part.state["level"], wanted)
        part.set_level(0)
        self.assertEqual(part.state["level"], part.LOWEST)
        self.until(lambda: self.value() == 13)

    def test_a_change_from_outside(self):
        part = S.Brightness()
        self.until(lambda: part.available)
        with open(self.file, "w", encoding="ascii") as file:
            file.write("255\n")
        self.until(lambda: part.state["level"] == 100)

    def test_with_logind(self):
        self.play("org.freedesktop.login1", "logind")
        session = "/org/freedesktop/login1/session/auto"
        self.ask("org.freedesktop.login1", "/org/freedesktop/login1", "org.freedesktop.DBus.Mock", "AddObject", "(ssa{sv}a(ssss))", session,
                 "org.freedesktop.login1.Session", {}, [("SetBrightness", "ssu", "", f"""
import os
with open('{self.files}/new', 'w') as file:
    file.write(str(args[2]))
os.chmod('{self.files}/new', 0o444)
os.replace('{self.files}/new', '{self.file}')""")])
        os.chmod(self.file, 0o444)
        part = S.Brightness()
        self.until(lambda: part.available)
        for level in range(10, 81):
            part.set_level(level)
        self.until(lambda: self.value() == round(255 * .8))
        self.rest(.5)
        self.assertEqual(part.state["level"], 80)

    def test_a_screen_without_light(self):
        S.Brightness.FOLDER = self.folder()
        part = S.Brightness()
        self.rest()
        part.step(5)
        part.set_level(50)
        self.assertEqual((part.available, part.state), (False, {}))


class Batteries(Mocked):
    def test_the_files_of_the_kernel(self):
        S.Battery.FOLDER = self.folder(AC__type="Mains", BAT0__type="Battery", BAT0__capacity=80, BAT0__status="Discharging",
                                       mouse__type="Battery", mouse__scope="Device", mouse__capacity=3)
        part = S.Battery()
        self.assertEqual((part.state, part.sign, part.words), ({"level": 80, "charging": False, "full": False}, "battery-full", "80 %"))
        for level, status, sign, words in ((45, "Discharging", "battery-half", "45 %"), (7, "Discharging", "battery", "7 %"),
                                           (7, "Charging", "battery-charging", "7 %, charging"), (100, "Full", "battery-full", "100 %")):
            for name, value in (("capacity", level), ("status", status)):
                with open(f"{part.FOLDER}/BAT0/{name}", "w", encoding="ascii") as file:
                    file.write(str(value))
            part.start()
            self.assertEqual((part.sign, part.words), (sign, words))
        part._timer.stop()

    def test_a_computer_without_battery(self):
        for files in ({}, {"AC__type": "Mains"}, {"mouse__type": "Battery", "mouse__scope": "Device", "mouse__capacity": 3},
                      {"BAT0__type": "Battery", "BAT0__present": 0}, {"BAT0__type": "Battery", "BAT0__capacity": "?"}):
            S.Battery.FOLDER = self.folder(**files)
            part = S.Battery()
            self.assertEqual((part.available, part.state, part.words), (False, {}, ""))

    def test_the_power_bank_of_a_raspberry_pi(self):
        S.Battery.FOLDER, place = self.folder(AC__type="Mains"), self.folder() + "/bank.json"
        self.addCleanup(setattr, S.Battery, "BANK", S.Battery.BANK)
        S.Battery.BANK = place
        part = S.Battery()
        self.assertEqual((part.available, part.words), (False, ""))
        for text, sign, words in (('{"left": 64, "word": "", "hours": 5.1}', "battery-half", "64 %"),
                                  ('{"left": 96, "word": "about"}', "battery-full", "about 96 %"),
                                  ('{"left": 12, "word": ""}', "battery", "12 %"),
                                  ('{"left": 400, "word": "<b>"}', "battery-full", "100 %")):
            with open(place, "w", encoding="ascii") as file:
                file.write(text)
            part.start()
            self.assertEqual((part.available, part.sign, part.words), (True, sign, words))
        for text in ('{"state": "steady", "volts": 5.02}', "", "[]", "null", '{"left": "x", "word": ""}'):
            with open(place, "w", encoding="ascii") as file:
                file.write(text)
            part.start()
            self.assertEqual((part.available, part.words), (False, ""), text)
        part._timer.stop()

    def test_upower(self):
        service = self.play("org.freedesktop.UPower", "upower")

        def tell(state, percent):
            self.ask("org.freedesktop.UPower", "/org/freedesktop/UPower", "org.freedesktop.DBus.Mock", "SetupDisplayDevice", "(uuddddxxbsu)",
                     2, state, percent, 50.0, 80.0, 5.0, 3600, 0, True, "battery", 1)
        tell(2, 63.4)
        S.Battery.FOLDER = self.folder(BAT0__type="Battery", BAT0__capacity=11, BAT0__status="Discharging")
        part = S.Battery()
        self.assertEqual(part.state["level"], 11)
        self.until(lambda: part.state["level"] == 63)
        self.assertFalse(part.state["charging"])
        tell(1, 64.0)
        self.until(lambda: part.words == "64 %, charging")
        service.terminate()
        self.until(lambda: part.state["level"] == 11)
        part._timer.stop()


class Heat(Case):
    def test_temperature_and_memory(self):
        S.Temperature.ZONES = self.folder(thermal_zone0__type="gpu", thermal_zone0__temp=90000, thermal_zone1__type="cpu-thermal", thermal_zone1__temp=48300)
        S.Temperature.MEMORY = self.folder(meminfo="MemTotal:  8388608 kB\nMemAvailable:  5242880 kB") + "/meminfo"
        part = S.Temperature()
        part.start()
        self.assertEqual((part.words, part.state["used"], part.state["total"]), ("48 °C", 3.0, 8.0))
        part.stop()
        self.assertEqual(part._timer.source, 0)

    def test_nothing_to_measure(self):
        S.Temperature.ZONES, S.Temperature.MEMORY = self.folder(), "/nowhere"
        part = S.Temperature()
        part.start()
        self.assertEqual((part.available, part.words), (False, ""))
        part.stop()

    def test_a_weak_power_supply(self):
        tools = self.folder(vcgencmd="#!/bin/sh\necho throttled=0x50005")
        os.chmod(tools + "/vcgencmd", 0o755)
        before = os.environ["PATH"]
        self.addCleanup(os.environ.update, PATH=before)
        os.environ["PATH"] = tools + ":" + before
        part = S.Temperature()
        part.start()
        self.until(lambda: part.words == "Low voltage")
        part.stop()


class ClockCase(Case):
    def test_the_time(self):
        part = S.Clock()
        now = time.localtime()
        self.assertIn(part.state["24"], (time.strftime("%H:%M", now), time.strftime("%H:%M")))
        self.assertTrue(part.state["day"].startswith(time.strftime("%A, ")))


class QuietCase(Case):
    """Do not disturb, with somebody who plays Raspberry Pi's bar: it answers to its name and shows messages when it may."""
    quiet = None

    def setUp(self):
        QuietCase.quiet = self.quiet or S.Quiet()
        self.bus, self.bar = Gio.bus_get_sync(Gio.BusType.SESSION), own_bus()
        self.names = [Gio.bus_own_name_on_connection(self.bar, "com.raspberrypi.wfpanelpi", 0, None, None),
                      Gio.bus_own_name_on_connection(self.bar, S.NOTES, Gio.BusNameOwnerFlags.ALLOW_REPLACEMENT, None, None)]
        self.until(lambda: self.quiet.available)

    def tearDown(self):
        self.quiet.set_on(False)
        for name in self.names:
            Gio.bus_unown_name(name)
        self.rest()

    def owner(self):
        return own_bus().call_sync("org.freedesktop.DBus", "/", "org.freedesktop.DBus", "GetNameOwner", GLib.Variant("(s)", (S.NOTES,)), None, 0, 5000, None).unpack()[0]

    def test_on_and_off(self):
        self.assertFalse(self.quiet.state["on"])
        self.quiet.set_on(True)
        self.assertTrue(self.quiet.state["on"])
        with open(self.quiet.file, encoding="utf-8") as file:
            self.assertEqual(file.read(), "[notify]\nlibnotify=false\n")
        Gio.bus_unown_name(self.names.pop())
        self.until(lambda: self.owner() == self.bus.get_unique_name())
        answers, args = [], GLib.Variant("(susssasa{sv}i)", ("mail", 0, "", "A message", "with words", [], {}, -1))
        own_bus().call(S.NOTES, "/org/freedesktop/Notifications", S.NOTES, "Notify", args, None, 0, 5000, None,
                       lambda bus, result: answers.append(bus.call_finish(result).unpack()))
        self.until(lambda: answers)
        self.quiet.set_on(False)
        self.assertFalse(self.quiet.state["on"])
        with self.assertRaises(GLib.Error):
            self.owner()

    def test_the_file_is_the_truth(self):
        for words, on in (("[panel]\nposition=top\n[notify]\nlibnotify=false\n", True), ("[panel]\nposition=top\n", False)):
            with open(self.quiet.file, "w", encoding="utf-8") as file:
                file.write(words)
            self.until(lambda: self.quiet.state["on"] == on)
        os.remove(self.quiet.file)
        self.quiet.set_on(True)
        os.remove(self.quiet.file)
        self.until(lambda: not self.quiet.state["on"])

    def test_no_bar_no_switch(self):
        for name in self.names:
            Gio.bus_unown_name(name)
        self.names = []
        self.until(lambda: not self.quiet.available)


# sound, with a real PipeWire of its own

@unittest.skipUnless(all(shutil.which(name) for name in ("pipewire", "wireplumber", "pw-dump", "wpctl")), "PipeWire is missing")
class Sound(Case):
    SINKS = """context.objects = [ %s ]"""
    SINK = """{ factory = adapter args = { factory.name = support.null-audio-sink node.name = "%s" node.description = "%s"
                media.class = Audio/Sink audio.position = [ FL FR ] monitor.channel-volumes = false } }"""

    @classmethod
    def setUpClass(cls):
        cls.home = tempfile.mkdtemp(dir=ROOT)
        os.chmod(cls.home, 0o700)
        os.makedirs(cls.home + "/config/pipewire/pipewire.conf.d")
        with open(cls.home + "/config/pipewire/pipewire.conf.d/sinks.conf", "w", encoding="ascii") as file:
            file.write(cls.SINKS % " ".join(cls.SINK % names for names in (("one", "Speakers"), ("two", "Headphones"))))
        cls.before = {name: os.environ.get(name) for name in ("XDG_RUNTIME_DIR", "XDG_STATE_HOME", "PIPEWIRE_RUNTIME_DIR")}
        os.environ.update(XDG_RUNTIME_DIR=cls.home, XDG_STATE_HOME=cls.home + "/state", PIPEWIRE_RUNTIME_DIR=cls.home)

    @classmethod
    def tearDownClass(cls):
        for name, value in cls.before.items():
            os.environ.update({name: value}) if value is not None else os.environ.pop(name)

    def setUp(self):
        self.programs = []
        self.up()
        self.audio = S.Audio()
        self.until(lambda: len(self.audio.state.get("outputs", ())) == 2, 15)
        with wave.open(self.home + "/silence.wav", "wb") as file:
            file.setparams((2, 2, 48000, 0, "NONE", ""))
            file.writeframes(bytes(48000))
        for name in ("one", "two"):
            subprocess.run(["pw-cat", "--playback", "--target", name, self.home + "/silence.wav"], check=True, stderr=subprocess.DEVNULL)

    def tearDown(self):
        self.audio._retry.stop()
        self.down()
        self.until(lambda: not self.audio.available)
        self.audio._retry.stop()

    def up(self):
        for name in ("pipewire", "wireplumber"):
            self.programs.append(subprocess.Popen([name], env={**os.environ, "XDG_CONFIG_HOME": self.home + "/config"},
                                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
            self.rest(.4)

    def down(self):
        while self.programs:
            program = self.programs.pop()
            program.terminate()
            program.wait()

    def outside(self, *words):
        subprocess.run(["wpctl", *words], check=True)

    def names(self):
        return {output["name"]: output["id"] for output in self.audio.state["outputs"]}

    def test_sound(self):
        audio = self.audio
        self.assertEqual(set(self.names()), {"Speakers", "Headphones"})
        audio.set_volume(42)
        self.assertEqual((audio.state["volume"], audio.words), (42, "42 %"))
        self.rest(.8)
        self.assertEqual(audio.state["volume"], 42)
        self.outside("set-volume", str(audio.state["output"]), "0.77")
        self.until(lambda: audio.state["volume"] == 77)
        self.assertEqual(audio.sign, "volume-up")
        self.outside("set-mute", str(audio.state["output"]), "1")
        self.until(lambda: audio.state["muted"])
        self.assertEqual((audio.sign, audio.words), ("volume-mute", "Muted"))
        audio.step(5)
        self.assertEqual((audio.state["volume"], audio.state["muted"]), (80, False))
        self.rest(.8)
        self.assertEqual((audio.state["volume"], audio.state["muted"]), (80, False))
        for _ in range(40):
            audio.step(-5)
        self.assertEqual(audio.state["volume"], 0)
        self.rest(1)
        self.assertEqual(audio.state["volume"], 0)

    def test_choosing_the_output(self):
        audio, names = self.audio, self.names()
        audio.use(names["Speakers"])
        self.rest(.8)
        self.assertEqual(audio.state["output"], names["Speakers"])
        self.outside("set-default", str(names["Headphones"]))
        self.until(lambda: audio.state["output"] == names["Headphones"])

    def test_the_service_is_restarted(self):
        seen = []
        self.audio.connect(lambda: seen.append(self.audio.available))
        self.down()
        self.until(lambda: not self.audio.available)
        self.audio.set_volume(10)
        self.audio.step(5)
        self.up()
        self.audio.start()
        self.until(lambda: self.audio.available, 10)
        self.assertIn(False, seen)

    def test_the_follower_ends_with_us(self):
        code = ("import sys,os; sys.path.insert(0, sys.argv[1]); from orion_shell import system as S; from gi.repository import GLib\n"
                "a = S.Audio(); GLib.timeout_add(700, lambda: print(a._source.get_identifier(), flush=True)); GLib.MainLoop().run()")
        program = subprocess.Popen([sys.executable, "-c", code, sys.path[0]], stdout=subprocess.PIPE, text=True)
        number = program.stdout.readline().strip()
        self.assertTrue(os.path.exists(f"/proc/{number}"))
        program.send_signal(signal.SIGKILL)
        program.wait()
        program.stdout.close()

        def gone():
            words = S.read(f"/proc/{number}/stat")
            return not words or words.rsplit(")", 1)[1].split()[0] == "Z"
        self.until(gone)


class Signs(Case):
    def test_the_signs_of_the_dock(self):
        told = []
        status = S.Status(lambda: told.append(status.signs()))
        shared = S.shared
        for part in (shared.network, shared.bluetooth, shared.audio, shared.battery, shared.quiet):
            self.assertIsInstance(part.sign, str)
        self.rest()
        shared.network._show(True, {"main": "wifi", "wifi": "on", "bars": 2, "name": "Home", "web": "ok"})
        self.until(lambda: told and "wifi-2" in told[-1])
        shared.bluetooth._show(True, {"on": True, "wanted": None, "devices": [{"on": True, "name": "Mouse"}]})
        self.until(lambda: "bluetooth" in told[-1])
        count = len(told)
        shared.network._show(True, {"main": "wifi", "wifi": "on", "bars": 2, "name": "Another", "web": "ok"})
        self.rest()
        self.assertEqual(len(told), count)


if __name__ == "__main__":
    unittest.main()
