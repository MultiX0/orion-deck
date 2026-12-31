"""System state: network, Bluetooth, sound, brightness, battery, temperature, the clock, do not disturb.

There is no widget in here. The dock takes its small signs from it, quick settings and the volume pill all the rest:

    from .system import shared
    audio = shared.audio            # each part exists once and is made when somebody asks for it
    audio.connect(draw)             # draw() after every change
    audio.available                 # False: this computer has none, or its service is not there. Both can change
    audio.state                     # {"volume": 42, "muted": False, "output": 51, "outputs": [...]}
    audio.sign, audio.words         # "volume-up" (a picture in assets/signs), "42 %"
    audio.set_volume(40)            # returns at once; the answer is the next change

Changes come as signals of the system, so all of this sleeps while nothing happens. What nobody reports (the networks in
reach, the temperature) is asked between start() and stop(), while a card shows it.

    python3 -m orion_shell.system   # prints every change, to see what a computer tells
"""
import ctypes
import errno
import glob
import json
import os
import struct
import sys
import time
import unicodedata

from gi.repository import Gio, GLib


class Part:
    sign = "sliders"
    words = ""

    def __init__(self):
        self.available, self.state = False, {}
        self._calls, self._soon = [], 0

    def connect(self, call):
        self._calls.append(call)

    def disconnect(self, call):
        if call in self._calls:
            self._calls.remove(call)

    def start(self):
        """A card that shows this part is open."""

    def stop(self):
        """It is closed again."""

    def _show(self, available, state):
        """The new truth. The calls come once in a round of the main loop, and only when something is different."""
        if (available, state) != (self.available, self.state):
            self.available, self.state = available, state
            self._tell()

    def _tell(self, *_):
        def now():
            self._soon = 0
            for call in list(self._calls):
                call()
            return False
        if not self._soon:
            self._soon = GLib.idle_add(now, priority=GLib.PRIORITY_HIGH_IDLE)


class Timer:
    """Calls once after some seconds. set() again starts anew, and in the call itself it goes on for ever."""

    def __init__(self, call):
        self.call, self.source = call, 0

    def set(self, seconds):
        self.stop()
        whole = isinstance(seconds, int)
        self.source = GLib.timeout_add_seconds(seconds, self._ring) if whole else GLib.timeout_add(int(seconds * 1000), self._ring)

    def stop(self):
        if self.source:
            GLib.source_remove(self.source)
            self.source = 0

    def _ring(self):
        self.source = 0
        self.call()
        return False


def readable(words):
    """A name from outside (a network, a phone) as one line that cannot break anything."""
    if not isinstance(words, str):
        words = bytes(words).decode("utf-8", "replace")
    return " ".join("".join(c for c in words if c.isspace() or unicodedata.category(c) not in ("Cc", "Cf")).split())


def read(*path):
    """The content of a small file of the kernel, or None."""
    try:
        with open(os.path.join(*path), encoding="utf-8", errors="replace") as file:
            return file.read().strip()
    except OSError:
        return None


def number(text, otherwise=0):
    try:
        return int(text)
    except (TypeError, ValueError):
        return otherwise


# the system bus

PROPERTIES, MANAGER = "org.freedesktop.DBus.Properties", "org.freedesktop.DBus.ObjectManager"


class Mirror:
    """A copy of everything a service on the system bus knows, kept true by its signals: objects[path][interface][name].

    The service may be missing, start later, stop or crash: the copy is empty until it is there.
    interfaces: whose properties are followed. signals: more of them, [(interface, name, call(path, *values)), ...]"""

    def __init__(self, name, root, interfaces, changed, signals=()):
        self.name, self.root, self.changed, self._soon = name, root, changed, 0
        self.objects, self.bus, self.owner, self._more = {}, None, "", {}
        self._wanted = [(PROPERTIES, "PropertiesChanged", self._changed, None, face) for face in interfaces]
        self._wanted += [(MANAGER, "InterfacesAdded", self._added), (MANAGER, "InterfacesRemoved", self._removed), *signals]
        Gio.bus_get(Gio.BusType.SYSTEM, None, self._connected)

    def _connected(self, _source, result):
        try:
            self.bus = Gio.bus_get_finish(result)
        except GLib.Error:
            return
        self.bus.set_exit_on_close(False)
        for signal in self._wanted:
            self._listen(*signal)
        for wish in list(self._more):
            self.follow(*wish)
        Gio.bus_watch_name_on_connection(self.bus, self.name, Gio.BusNameWatcherFlags.NONE, self._arrived, self._left)

    def _listen(self, interface, member, call, path=None, first=None):
        return self.bus.signal_subscribe(self.name, interface, member, path, first, Gio.DBusSignalFlags.NONE,
                                         lambda _bus, _from, path, _i, _m, values: call(path, *values.unpack()))

    def follow(self, interface, path=None):
        """Keep the properties of this interface true as well, of all objects or of one, until forget()."""
        self._more[interface, path] = self._listen(PROPERTIES, "PropertiesChanged", self._changed, path, interface) if self.bus else 0

    def forget(self, interface, path=None):
        link = self._more.pop((interface, path), 0)
        if link:
            self.bus.signal_unsubscribe(link)

    def get(self, path, interface):
        return self.objects.get(path, {}).get(interface, {})

    def refresh(self):
        def answered(answer, problem):
            if not problem and self.owner:
                self.objects = answer[0]
                self._tell()
        self.call(self.root, MANAGER, "GetManagedObjects", None, answered)

    def _tell(self):
        """Signals come in swarms, forty at once after a scan: one look after the last of them is enough."""
        def now():
            self._soon = 0
            self.changed()
            return False
        if not self._soon:
            self._soon = GLib.idle_add(now, priority=GLib.PRIORITY_HIGH_IDLE)

    def _arrived(self, _bus, _name, owner):
        self.owner = owner
        self.refresh()

    def _left(self, *_):
        self.owner, self.objects = "", {}
        self._tell()

    def _added(self, _path, path, interfaces):
        self.objects.setdefault(path, {}).update(interfaces)
        self._tell()

    def _removed(self, _path, path, interfaces):
        kept = {name: values for name, values in self.objects.pop(path, {}).items() if name not in interfaces}
        if kept:
            self.objects[path] = kept
        self._tell()

    def _changed(self, path, interface, values, gone):
        known = self.objects.get(path, {}).get(interface)
        if known is not None:
            known.update(values)
            for name in gone:
                known.pop(name, None)
            self._tell()

    def call(self, path, interface, method, args=None, done=None, wait=120, raw=False):
        """done(answer, problem): problem is "" or the name and the text of the error. It waits long enough for a person
        who is asked for the password of the computer. raw: the answer as it came, with all its types."""
        def finished(bus, result):
            try:
                answer, problem = bus.call_finish(result), ""
                answer = answer if raw else answer.unpack()
            except GLib.Error as error:
                answer, problem = (), error.message
            if done:
                done(answer, problem)
        if self.bus:
            self.bus.call(self.name, path, interface, method, args, None,
                          Gio.DBusCallFlags.ALLOW_INTERACTIVE_AUTHORIZATION, wait * 1000, None, finished)

    def set(self, path, interface, name, value, done=None):
        self.call(path, PROPERTIES, "Set", GLib.Variant("(ssv)", (interface, name, value)), done)


# network

NM, NM_ROOT = "org.freedesktop.NetworkManager", "/org/freedesktop/NetworkManager"
DEVICE, WIFI, POINT, ACTIVE = NM + ".Device", NM + ".Device.Wireless", NM + ".AccessPoint", NM + ".Connection.Active"
PROFILE, ADDRESS, AGENT, AGENTS = NM + ".Settings.Connection", NM + ".IP4Config", NM + ".SecretAgent", NM + ".AgentManager"
CABLE, RADIO, LOCK = "802-3-ethernet", "802-11-wireless", "802-11-wireless-security"

WRONG, FAILED = "That password was not accepted.", "Connecting did not work."
OUT_OF_REACH, NO_ADDRESS = "This network is out of reach now.", "The network did not give an address."
NO_ANSWER, MISSING = "No answer. Is the password right?", "This network needs a password."
REASONS = {5: NO_ADDRESS, 6: NO_ADDRESS, 7: MISSING, 8: NO_ANSWER, 9: NO_ANSWER, 10: NO_ANSWER, 11: NO_ANSWER,
           15: NO_ADDRESS, 16: NO_ADDRESS, 17: NO_ADDRESS, 35: "The Wi-Fi chip has no firmware.", 53: OUT_OF_REACH}
PROBLEMS = (("PermissionDenied", "This needs an administrator."), ("NotAuthorized", "This needs an administrator."),
            ("InvalidProperty", "This password cannot be right."), ("ServiceUnknown", "The network service does not answer."),
            ("NoReply", "The network service does not answer."), ("NotFound", OUT_OF_REACH), ("Unknown", OUT_OF_REACH),
            ("NotAvailable", OUT_OF_REACH))
FAMILY = {"open": "open", "owe": "open", "enterprise": "enterprise"}

AGENT_XML = """<node><interface name="org.freedesktop.NetworkManager.SecretAgent">
<method name="GetSecrets"><arg type="a{sa{sv}}" direction="in"/><arg type="o" direction="in"/><arg type="s" direction="in"/>
<arg type="as" direction="in"/><arg type="u" direction="in"/><arg type="a{sa{sv}}" direction="out"/></method>
<method name="CancelGetSecrets"><arg type="o" direction="in"/><arg type="s" direction="in"/></method>
<method name="SaveSecrets"><arg type="a{sa{sv}}" direction="in"/><arg type="o" direction="in"/></method>
<method name="DeleteSecrets"><arg type="a{sa{sv}}" direction="in"/><arg type="o" direction="in"/></method>
</interface></node>"""


def bars(strength):
    return 3 if strength >= 60 else 2 if strength >= 35 else 1


def lock_of(point):
    """What a network asks for: "open", "owe" (open, yet encrypted), "psk" or "sae" (a password), "wep", "enterprise"."""
    keys = point.get("WpaFlags", 0) | point.get("RsnFlags", 0)
    for bits, kind in ((0x100, "psk"), (0x400, "sae"), (0x2200, "enterprise"), (0x1800, "owe")):
        if keys & bits:
            return kind
    return "wep" if point.get("Flags", 0) & 1 else "open"


def typed(settings):
    """{part: {name: GLib.Variant}}: the values keep their types, so that they can be sent back."""
    def entries(table):
        rows = (table.get_child_value(n) for n in range(table.n_children()))
        return ((row.get_child_value(0).get_string(), row.get_child_value(1)) for row in rows)
    return {part: {name: value.get_variant() for name, value in entries(values)} for part, values in entries(settings)}


class Network(Part):
    """NetworkManager. `state["networks"]`, what is in reach, is filled between start() and stop().

    join() connects. How that goes is in state["attempt"]: {"key", "stage", "why"} with the stage "busy", "ask" (the
    network wants a password, or a better one: call join() again with it) or "failed". What never worked is not kept."""

    def __init__(self):
        super().__init__()
        self._open, self._near, self._until = False, None, 0
        self._profiles, self._attempt, self._agent, self._wifi = {}, None, 0, None
        self._scanner, self._patience = Timer(self._scan), Timer(self._look)
        self.mirror = Mirror(NM, "/org/freedesktop", (NM, DEVICE, ACTIVE, ADDRESS), self._look,
                             ((DEVICE, "StateChanged", self._moved), (PROFILE, "Updated", self._updated)))

    # what there is

    def _look(self):
        get = self.mirror.get
        root = get(NM_ROOT, NM)
        if not root:
            self._profiles, self._wifi = {}, None
            self._end()
            return self._show(False, {})
        found = {1: [], 2: []}
        for path, faces in self.mirror.objects.items():
            device = faces.get(DEVICE)
            if device and device.get("Managed", True) and device.get("DeviceType") in found:
                found[device["DeviceType"]].append((-device.get("State", 0), device.get("Interface", ""), path))
        cable, self._wifi = (min(found[kind])[2] if found[kind] else None for kind in (1, 2))
        switched_on = bool(root.get("WirelessEnabled") and root.get("WirelessHardwareEnabled", True))
        wired, air = self._level(cable), self._level(self._wifi)
        if self._wifi and air == "off" or not switched_on:
            air = "idle" if switched_on else "off"
        active = get(get(self._wifi, DEVICE).get("ActiveConnection"), ACTIVE)
        point = get(active.get("SpecificObject"), POINT)
        self._keep_near(active.get("SpecificObject") if point and air == "on" else None)
        primary = get(root.get("PrimaryConnection"), ACTIVE)
        main = {CABLE: "ethernet", RADIO: "wifi"}.get(primary.get("Type"))
        main = main or ("ethernet" if wired == "on" else "wifi" if air == "on" else "other" if primary else "")
        state = {
            "main": main,
            "cable": wired,
            "wifi": air if self._wifi else "none",
            "blocked": not root.get("WirelessHardwareEnabled", True),
            "name": readable(point.get("Ssid") or active.get("Id", "")) if air in ("busy", "on") else "",
            "bars": bars(point.get("Strength", 100)) if air == "on" else 0,
            "web": {1: "none", 2: "sign in", 3: "none"}.get(root.get("Connectivity"), "ok") if main else "none",
            "address": self._address(cable if main == "ethernet" else self._wifi) if main in ("ethernet", "wifi") else "",
            "attempt": {name: self._attempt[name] for name in ("key", "stage", "why")} if self._attempt else None,
        }
        if self._open:
            self._load()
            state["networks"] = self._networks(point if air == "on" else {}) if self._wifi and air != "off" else []
            state["searching"] = not state["networks"] and time.monotonic() < self._until
        self._show(bool(cable or self._wifi), state)

    def _level(self, device):
        if not device:
            return "none"
        state = self.mirror.get(device, DEVICE).get("State", 0)
        return "on" if state == 100 else "busy" if 40 <= state < 100 else "idle" if state >= 30 else "off"

    def _address(self, device):
        rows = self.mirror.get(self.mirror.get(device, DEVICE).get("Ip4Config"), ADDRESS).get("AddressData")
        return rows[0].get("address", "") if rows else ""

    def _keep_near(self, path):
        """The strength of the one network in use is followed all the time; the others only while they are listed."""
        if path != self._near:
            self.mirror.forget(POINT, self._near or "/")
            self._near = path
            if path:
                self.mirror.follow(POINT, path)

    def _networks(self, now):
        """One entry for each name, with its strongest station."""
        best = {}
        for path, faces in self.mirror.objects.items():
            point = faces.get(POINT, {})
            if point.get("Mode", 2) == 2 and any(point.get("Ssid", ())):
                lock = lock_of(point)
                key = bytes(point["Ssid"]), FAMILY.get(lock, "password")
                if key not in best or best[key][1].get("Strength", 0) < point.get("Strength", 0):
                    best[key] = path, point, lock
        mine = now and (bytes(now["Ssid"]), FAMILY.get(lock_of(now), "password"))
        listed = [{"key": key, "name": readable(key[0]) or "Unnamed", "asks": key[1], "lock": lock, "point": path, "on": key == mine,
                   "bars": bars(point.get("Strength", 0)), "saved": self._saved(key)} for key, (path, point, lock) in best.items()]
        return sorted(listed, key=lambda n: (not n["on"], not n["saved"], -n["bars"], n["name"].lower()))

    def _saved(self, key):
        """The profile that fits, the one used last when there are several."""
        return max(((used, path) for path, (known, used) in self._profiles.items() if known == key), default=(0, None))[1]

    def _load(self):
        """Read the profiles that are not known yet: the service only reports that they exist."""
        def answered(path, answer):
            profile = answer[0] if answer else {}
            radio, keys = profile.get(RADIO, {}), profile.get(LOCK, {}).get("key-mgmt", "open" if LOCK not in profile else "")
            if radio.get("mode", "infrastructure") == "infrastructure" and "ssid" in radio:
                family = "open" if keys in ("open", "owe") else "enterprise" if "eap" in keys or keys == "ieee8021x" else "password"
                self._profiles[path] = (bytes(radio["ssid"]), family), profile.get("connection", {}).get("timestamp", 0)
                self._look()
        there = {path for path, faces in self.mirror.objects.items() if PROFILE in faces}
        self._profiles = {path: known for path, known in self._profiles.items() if path in there}
        for path in there - self._profiles.keys():
            self._profiles[path] = None, 0
            self.mirror.call(path, PROFILE, "GetSettings", None, lambda answer, _problem, path=path: answered(path, answer))

    def _updated(self, path):
        if self._profiles.pop(path, None) and self._open:
            self._load()

    @property
    def sign(self):
        s = self.state
        if s.get("main") in ("ethernet", "other"):
            return "ethernet" if s["main"] == "ethernet" else "globe2"
        return "wifi-1" if s.get("wifi") == "busy" else ("wifi-off", "wifi-1", "wifi-2", "wifi")[s.get("bars", 0)]

    @property
    def words(self):
        s = self.state
        if s.get("main") and s["web"] != "ok":
            return "No internet" if s["web"] == "none" else "Sign-in needed"
        if s.get("main"):
            return s["name"] if s["main"] == "wifi" else "Connected"
        if s.get("wifi", "none") != "none":
            return {"off": "Off", "busy": "Connecting"}.get(s["wifi"], "Not connected")
        return {"off": "No cable", "busy": "Connecting"}.get(s.get("cable"), "Not connected")

    # looking around

    def start(self):
        if not self._open:
            self._open, self._until = True, time.monotonic() + 8
            self.mirror.follow(POINT)
            self._patience.set(9)
            if self.mirror.owner:
                self.mirror.refresh()
            self._scan()

    def stop(self):
        if self._open:
            self._open = False
            self.mirror.forget(POINT)
            self._scanner.stop()
            self._patience.stop()
            if self._attempt and self._attempt["stage"] == "ask":
                self._fail(self._attempt["why"] or MISSING)
            self._look()

    def _scan(self):
        if self._wifi and self.state.get("wifi") not in ("none", "off"):
            self.mirror.call(self._wifi, WIFI, "RequestScan", GLib.Variant("(a{sv})", ({},)))
        self._scanner.set(15)

    # doing

    def set_wifi(self, on):
        self._until = time.monotonic() + 8
        if not on:
            self.cancel()
        self.mirror.set(NM_ROOT, NM, "WirelessEnabled", GLib.Variant("b", on), self._tell)
        if self._open:
            self._patience.set(9)

    def leave(self):
        """End the Wi-Fi connection. NetworkManager then waits until somebody asks for one."""
        if self._wifi:
            self.mirror.call(self._wifi, DEVICE, "Disconnect", None, self._tell)

    def forget(self, network):
        if network["saved"]:
            self.mirror.call(network["saved"], PROFILE, "Delete", None, self._tell)

    def join(self, network, password=None):
        """Connect to an entry of state["networks"]; also the answer when the attempt is at the stage "ask"."""
        now = self._attempt
        if now and now["key"] == network["key"] and now["request"] and password:
            request, now["request"], now["given"] = now["request"], None, True
            request.return_value(GLib.Variant("(a{sa{sv}})", ({LOCK: self._secret(network["lock"], password)},)))
            return self._stage("busy")
        self.cancel()
        now = self._attempt = {"key": network["key"], "stage": "busy", "why": "", "given": bool(password), "request": None,
                               "profile": network["saved"], "new": not network["saved"], "works": False, "active": None,
                               "begun": False, "device": self._wifi}
        where = self._wifi or "/", network["point"] if network["point"] in self.mirror.objects else "/"

        def activate():
            self.mirror.call(NM_ROOT, NM, "ActivateConnection", GLib.Variant("(ooo)", (network["saved"], *where)),
                             lambda answer, problem: begun((network["saved"], *answer), problem))

        def begun(answer, problem):
            if now is not self._attempt:
                if not problem:
                    self._undo({**now, "profile": answer[0], "active": answer[1]})
            elif problem:
                self._fail(next((words for part, words in PROBLEMS if part in problem), FAILED))
            else:
                now["profile"], now["active"] = answer[:2]
                self._moved(now["device"], self.mirror.get(now["device"], DEVICE).get("State", 0))

        def renew(answer, problem):
            """The saved profile gets the new password and keeps everything else."""
            if now is not self._attempt or problem:
                return begun((), problem or "given up")
            profile = typed(answer.get_child_value(0))
            profile.setdefault(LOCK, {}).update(self._secret(network["lock"], password))
            self.mirror.call(network["saved"], PROFILE, "Update", GLib.Variant("(a{sa{sv}})", (profile,)),
                             lambda _answer, problem: begun((), problem) if problem else activate())

        def registered(*_):
            if now is not self._attempt:
                return
            if not network["saved"]:
                profile = {"connection": {"type": GLib.Variant("s", RADIO), "id": GLib.Variant("s", network["name"] or "Wi-Fi")},
                           RADIO: {"ssid": GLib.Variant("ay", network["key"][0])}}
                if network["lock"] != "open":
                    profile[LOCK] = self._secret(network["lock"], password)
                self.mirror.call(NM_ROOT, NM, "AddAndActivateConnection", GLib.Variant("(a{sa{sv}}oo)", (profile, *where)), begun)
            elif password:
                self.mirror.call(network["saved"], PROFILE, "GetSettings", None, renew, raw=True)
            else:
                activate()

        self._stage("busy")
        self._answer_questions(registered)

    @staticmethod
    def _secret(lock, password):
        way, name = {"sae": ("sae", "psk"), "wep": ("none", "wep-key0"), "owe": ("owe", None)}.get(lock, ("wpa-psk", "psk"))
        secret = {"key-mgmt": GLib.Variant("s", way)}
        if name:
            secret[name] = GLib.Variant("s", password or "")
        return secret

    def cancel(self):
        """Give up the attempt, or take note of its failure."""
        now = self._attempt
        if now:
            self._end()
            if now["stage"] != "failed":
                self._undo(now)
            self._look()

    def _undo(self, attempt):
        if attempt["active"]:
            self.mirror.call(NM_ROOT, NM, "DeactivateConnection", GLib.Variant("(o)", (attempt["active"],)))
        if attempt["new"] and attempt["profile"] and not attempt["works"]:
            self.mirror.objects.pop(attempt["profile"], None)
            self.mirror.call(attempt["profile"], PROFILE, "Delete")

    def _stage(self, stage, why=""):
        self._attempt.update(stage=stage, why=why)
        self._look()

    def _fail(self, why):
        now = self._attempt
        self._end()
        self._undo(now)
        self._attempt = {**now, "request": None}
        self._stage("failed", why)

    def _end(self):
        now, self._attempt = self._attempt, None
        if now and now["request"]:
            now["request"].return_dbus_error(AGENT + ".UserCanceled", "Nobody answered")
        if self._agent:
            if self.mirror.owner:
                self.mirror.call(NM_ROOT + "/AgentManager", AGENTS, "Unregister")
            self.mirror.bus.unregister_object(self._agent)
            self._agent = 0

    def _moved(self, device, new, _old=0, reason=0):
        """The device went one step further, or back."""
        known, now = self.mirror.get(device, DEVICE), self._attempt
        known["State"] = new
        if not now or now["stage"] == "failed" or device != now["device"] or not now["active"]:
            return
        if known.get("ActiveConnection") != now["active"]:
            if now["begun"] and new <= 30:
                self._fail(now["why"] or REASONS.get(reason, FAILED))
            return
        now["begun"] = True
        if new == 100:
            self._end()
            self._look()
        elif new == 120:
            self._fail(now["why"] or REASONS.get(reason, FAILED))
        elif new >= 70:
            now["works"] = True

    # NetworkManager asks us for passwords, but only while we connect. Otherwise the desktop's own dialog would come up

    def _answer_questions(self, then):
        self._agent = self.mirror.bus.register_object(NM_ROOT + "/SecretAgent", Gio.DBusNodeInfo.new_for_xml(AGENT_XML).interfaces[0],
                                                      self._question, None, None)
        self.mirror.call(NM_ROOT + "/AgentManager", AGENTS, "Register", GLib.Variant("(s)", ("dev.orion.shell",)), then)

    def _question(self, _bus, sender, _path, _interface, method, args, request):
        now = self._attempt
        if sender != self.mirror.owner:
            return request.return_dbus_error(AGENT + ".NoSecrets", "Only for NetworkManager")
        if method == "CancelGetSecrets" and now and now["request"]:
            now["request"].return_dbus_error(AGENT + ".AgentCanceled", "Too late")
            now["request"] = None
        if method != "GetSecrets":
            return request.return_value(None)
        profile, _profile_path, part, _hints, flags = args.unpack()
        ours = now and now["stage"] != "failed" and bytes(profile.get(RADIO, {}).get("ssid", ())) == now["key"][0]
        if not ours or part != LOCK or now["key"][1] != "password" or not flags & 1:
            return request.return_dbus_error(AGENT + ".NoSecrets", "Not known here")
        now["request"] = request
        why = WRONG if flags & 2 else ""
        if self._open:
            self._stage("ask", why)
        else:
            self._fail(why or MISSING)


# Bluetooth

ADAPTER, NEIGHBOUR, CHARGE = "org.bluez.Adapter1", "org.bluez.Device1", "org.bluez.Battery1"
KINDS = (("headset", "headphones"), ("headphones", "headphones"), ("audio", "speaker-fill"), ("keyboard", "keyboard"), ("gaming", "controller"),
         ("input", "mouse-fill"), ("phone", "phone-fill"), ("computer", "pc-display"), ("camera", "camera-fill"), ("print", "printer-fill"))
REFUSED = (("page-timeout", "No answer. Is it switched on and near?"), ("Host is down", "No answer. Is it switched on and near?"),
           ("profile-unavailable", "It has nothing this computer can use."), ("Auth", "It refused. Add it once more."),
           ("NotReady", "Bluetooth is not ready yet."), ("InProgress", "Still busy. Try again in a moment."),
           ("Rejected", "The other device said no."), ("Canceled", "It was cancelled."), ("Timeout", "No answer in time."))
HELPER, HELPERS, HELPER_PATH = "org.bluez.Agent1", "org.bluez.AgentManager1", "/dev/orion/bluetooth"
HELPER_XML = """<node><interface name="org.bluez.Agent1">
<method name="Release"/><method name="Cancel"/>
<method name="RequestPinCode"><arg type="o" direction="in"/><arg type="s" direction="out"/></method>
<method name="DisplayPinCode"><arg type="o" direction="in"/><arg type="s" direction="in"/></method>
<method name="RequestPasskey"><arg type="o" direction="in"/><arg type="u" direction="out"/></method>
<method name="DisplayPasskey"><arg type="o" direction="in"/><arg type="u" direction="in"/><arg type="q" direction="in"/></method>
<method name="RequestConfirmation"><arg type="o" direction="in"/><arg type="u" direction="in"/></method>
<method name="RequestAuthorization"><arg type="o" direction="in"/></method>
<method name="AuthorizeService"><arg type="o" direction="in"/><arg type="s" direction="in"/></method>
</interface></node>"""


class Bluetooth(Part):
    """BlueZ: the devices that were added, and between start() and stop() also those that are near. add() pairs with a new
    one; when a code is needed for it, state["ask"] tells which, and answer() goes on. Only what we add ourselves asks us:
    the agent of the desktop stays the one for everything else."""
    RFKILL, RADIOS = "/dev/rfkill", "/sys/class/rfkill"

    def __init__(self):
        super().__init__()
        self._adapter, self._busy, self._why, self._wanted, self._tries, self._again = None, set(), {}, None, 0, Timer(self._power)
        self._later = Timer(self._look)
        self._open, self._scan, self._seen, self._new, self._ask, self._agent, self._known_to = False, None, set(), None, None, 0, ""
        self.mirror = Mirror("org.bluez", "/", (ADAPTER, NEIGHBOUR, CHARGE), self._look)

    def _look(self):
        objects = self.mirror.objects
        adapters = [(not faces[ADAPTER].get("Powered"), path) for path, faces in objects.items() if ADAPTER in faces]
        off, self._adapter = min(adapters) if adapters else (True, None)
        self._search()
        if self._new and self._new not in objects:
            self._new = self._ask = None
        devices, near = [], []
        for path, faces in objects.items():
            device = faces.get(NEIGHBOUR)
            if not device:
                continue
            ours = device.get("Paired") or device.get("Connected")
            if "RSSI" in device:
                self._seen.add(path)
            named = device.get("Name") and not device.get("Blocked")
            if ours and path != self._new or named and self._open and not off and (path in self._seen or path == self._new):
                kind = device.get("Icon", "")
                (devices if ours and path != self._new else near).append({"path": path, "name": readable(device.get("Alias") or device.get("Address", "")) or "Unnamed",
                                "sign": next((sign for part, sign in KINDS if part in kind), "bluetooth"),
                                "on": bool(device.get("Connected")) and not off, "battery": faces.get(CHARGE, {}).get("Percentage"),
                                "busy": path in self._busy or path == self._new, "why": self._why.get(path, ""),
                                "strength": device.get("RSSI", -128)})
        devices.sort(key=lambda d: (not d["on"], d["name"].lower()))
        near.sort(key=lambda d: (-d["strength"], d["name"].lower()))
        # some radios disappear while they are blocked; without this they could not be switched on again
        there = bool(adapters) or bool(self.mirror.owner) and any(read(path, "type") == "bluetooth" for path in glob.glob(self.RADIOS + "/*"))
        self._show(there, {"on": not off, "wanted": self._wanted, "devices": devices, "near": near,
                            "searching": bool(self._scan), "ask": self._ask and {k: self._ask[k] for k in ("path", "kind", "code")}} if there else {})

    sign = "bluetooth"

    @property
    def connected(self):
        return [device for device in self.state.get("devices", ()) if device["on"]]

    @property
    def words(self):
        if self.state.get("wanted") and not self.state["on"]:
            return "Starting"
        there = self.connected
        return "Off" if not self.state.get("on") else there[0]["name"] if len(there) == 1 else f"{len(there)} connected" if there else "On"

    def start(self):
        """Somebody looks at the list: search as long as that lasts."""
        self._open = True
        self._look()

    def stop(self):
        self.cancel()
        self._open = False
        self._why.clear()
        self._seen.clear()
        self._look()

    def _search(self):
        """The search is on exactly while the page is open, the radio works and nothing new is being added."""
        wanted = self._adapter if self._open and not self._new and self._adapter and self.mirror.get(self._adapter, ADAPTER).get("Powered") else None
        if wanted == self._scan:
            return
        if self._scan and self._scan in self.mirror.objects:
            self.mirror.call(self._scan, ADAPTER, "StopDiscovery")
        self._scan = wanted
        if wanted:
            def begun(_answer, problem):
                if problem and self._scan == wanted:
                    self._scan = None
                    self._later.set(2)
            self.mirror.call(wanted, ADAPTER, "StartDiscovery", None, begun)

    # adding a device

    def add(self, path):
        """Pair, trust it so that it may come back by itself, connect."""
        if self._new or not self.mirror.get(path, NEIGHBOUR):
            return
        self._new, self._ask = path, None
        self._why.pop(path, None)
        self._look()

        def paired(_answer, problem):
            if self._new != path:
                return
            self._new = self._ask = None
            if problem and "AlreadyExists" not in problem:
                self._why[path] = next((words for part, words in REFUSED if part in problem), FAILED)
                return self._look()
            self.mirror.set(path, NEIGHBOUR, "Trusted", GLib.Variant("b", True))
            self.mirror.get(path, NEIGHBOUR)["Paired"] = True
            if self.mirror.get(path, NEIGHBOUR).get("Connected"):
                self._look()
            else:
                self.toggle_device(path)

        def ready(_answer=None, _problem=""):
            if self._new == path:
                self.mirror.call(path, NEIGHBOUR, "Pair", None, paired, wait=90)
        if self._known_to == self.mirror.owner:
            return ready()
        if not self._agent:
            self._agent = self.mirror.bus.register_object(HELPER_PATH, Gio.DBusNodeInfo.new_for_xml(HELPER_XML).interfaces[0], self._question, None, None)
        self._known_to = self.mirror.owner
        self.mirror.call("/org/bluez", HELPERS, "RegisterAgent", GLib.Variant("(os)", (HELPER_PATH, "KeyboardDisplay")), ready)

    def cancel(self):
        """Give up what is being added."""
        path, self._new = self._new, None
        self._reply(None)
        if path:
            self.mirror.call(path, NEIGHBOUR, "CancelPairing")
            self._look()

    def answer(self, words=True):
        """The person agreed to the code, or typed one."""
        self._reply(words)
        self._look()

    def _reply(self, words):
        ask, self._ask = self._ask, None
        request = ask and ask["request"]
        if not request:
            return
        if words is None:
            request.return_dbus_error("org.bluez.Error.Rejected", "No")
        elif ask["kind"] == "pin":
            request.return_value(GLib.Variant("(s)", (str(words)[:16],)))
        elif ask["kind"] == "number":
            request.return_value(GLib.Variant("(u)", (min(number(words), 999999),)))
        else:
            request.return_value(None)

    def _question(self, _bus, sender, _path, _interface, method, args, request):
        """BlueZ asks. kind: "same" (is this code on both?), "type" (type it on the other device), "pin", "number" (type it here)."""
        args = args.unpack()
        if sender != self.mirror.owner or method not in ("Release", "Cancel") and (not args or args[0] != self._new):
            return request.return_dbus_error("org.bluez.Error.Rejected", "Nobody asked for this")
        if method in ("Release", "Cancel"):
            if method == "Release":
                self._known_to = ""
            self._ask = None
            request.return_value(None)
            return self._look()
        kind = {"RequestConfirmation": "same", "DisplayPinCode": "type", "DisplayPasskey": "type", "RequestPinCode": "pin", "RequestPasskey": "number"}.get(method)
        if kind in ("type", None):
            request.return_value(None)
        if kind:
            code = "" if len(args) < 2 else args[1] if isinstance(args[1], str) else "%06d" % args[1]
            self._ask = {"path": self._new, "kind": kind, "code": readable(code), "request": None if kind == "type" else request}
            self._look()

    def remove(self, path):
        """Forget a device. It can be added again."""
        self._why.pop(path, None)
        self._seen.discard(path)
        if self._adapter:
            self.mirror.call(path.rsplit("/", 1)[0], ADAPTER, "RemoveDevice", GLib.Variant("(o)", (path,)))

    def set_on(self, on):
        """Raspberry Pi's bar switches Bluetooth off by blocking the radio, and only such a block outlives a restart. So
        it is lifted and set here as well."""
        self._wanted, self._tries = on, 8
        if on:
            self._block(False)
        self._power()
        self._look()

    def _power(self):
        wanted = self._wanted

        def done(_answer, problem):
            if wanted is not self._wanted:
                return
            if problem and wanted and self._tries:
                self._tries -= 1
                return self._again.set(.4)
            if not wanted:
                self._block(True)
            self._wanted = None
            self._look()
            self._tell()
        if self._adapter:
            self.mirror.set(self._adapter, ADAPTER, "Powered", GLib.Variant("b", wanted), done)
        else:
            done((), "no radio yet")

    def _block(self, blocked):
        try:
            with open(self.RFKILL, "wb", buffering=0) as switch:
                switch.write(struct.pack("IBBBB", 0, 2, 3, blocked, 0))
        except OSError:
            pass  # not allowed or not there: then BlueZ alone decides

    def toggle_device(self, path):
        device = self.mirror.get(path, NEIGHBOUR)
        if not device or path in self._busy:
            return

        def done(_answer, problem):
            self._busy.discard(path)
            if problem and "Already" not in problem and "NotConnected" not in problem:
                self._why[path] = next((words for part, words in REFUSED if part in problem), FAILED)
            self._look()
        self._why.pop(path, None)
        self._busy.add(path)
        self.mirror.call(path, NEIGHBOUR, "Disconnect" if device.get("Connected") else "Connect", None, done, wait=40)
        self._look()


# sound

def output_name(props):
    """The words a person knows for a sound output."""
    card = props.get("alsa.card_name") or props.get("api.alsa.card.name") or ""
    if card.startswith("vc4-hdmi"):  # the sockets of a Raspberry Pi
        return "HDMI " + str(number(card[-1]) + 1)
    if "bcm2835" in card:
        return "Headphone jack"
    name = readable(props.get("node.description") or props.get("node.nick") or props.get("node.name") or "Sound")
    for part in (" Analog Stereo", " Digital Stereo (HDMI)", " Digital Stereo (IEC958)", " Digital Stereo", " Stereo"):
        name = name.replace(part, "")
    return name


def output_sign(props):
    kind = " ".join(str(props.get(name, "")) for name in ("device.form-factor", "device.icon-name", "node.name", "node.description")).lower()
    return ("headphones" if "head" in kind or "bcm2835" in kind else "display" if "hdmi" in kind
            else "bluetooth" if "bluez" in kind else "speaker-fill")


class Audio(Part):
    """Sound through PipeWire. One sleeping `pw-dump --monitor` tells every change, `wpctl` carries out ours."""

    def __init__(self):
        super().__init__()
        self._sinks, self._default, self._rest, self._pause = {}, "", b"", 1
        self._mine, self._waiting, self._busy = {}, {}, False
        self._retry, self._settled = Timer(self._follow), Timer(self._believe)
        if GLib.find_program_in_path("pw-dump") and GLib.find_program_in_path("wpctl"):
            self._follow()

    # listening

    def start(self):
        if not self.available and self._retry.source:
            self._pause = 1
            self._retry.set(.05)

    def _follow(self):
        command = ["pw-dump", "--monitor"]
        if GLib.find_program_in_path("setpriv"):
            command = ["setpriv", "--pdeathsig", "TERM", *command]
        try:
            self._source = Gio.Subprocess.new(command, Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE)
        except GLib.Error:
            return
        self._sinks, self._default, self._rest = {}, "", b""
        self._more()

    def _more(self):
        self._source.get_stdout_pipe().read_bytes_async(1 << 17, GLib.PRIORITY_DEFAULT, None, self._heard)

    def _heard(self, stream, result):
        try:
            data = stream.read_bytes_finish(result).get_data()
        except GLib.Error:
            data = b""
        if not data:
            self._sinks = {}
            self._look()
            self._retry.set(self._pause)
            self._pause = min(60, self._pause * 2)
            return
        *records, self._rest = (self._rest + data).split(b"\n]\n")
        for record in records:
            try:
                things = json.loads(record + b"]")
            except ValueError:
                continue
            for thing in things:
                self._learn(thing)
            self._pause = 1
        if records:
            self._look()
        self._more()

    def _learn(self, thing):
        info, props = thing.get("info"), thing.get("props") or {}
        if thing.get("type", "").endswith(":Metadata"):
            if props.get("metadata.name") == "default":
                for entry in thing.get("metadata", ()):
                    if entry.get("key") == "default.audio.sink":
                        self._default = (entry.get("value") or {}).get("name", "")
        elif not info:
            self._sinks.pop(thing.get("id"), None)
        elif (info.get("props") or {}).get("media.class") == "Audio/Sink":
            props, levels = info["props"], next(iter((info.get("params") or {}).get("Props") or ()), {})
            known = self._sinks.setdefault(thing["id"], {"volume": 0, "muted": False})
            known.update(name=props.get("node.name", ""), label=output_name(props), sign=output_sign(props))
            if "mute" in levels:
                known["muted"] = levels["mute"]
            if levels.get("channelVolumes"):
                known["volume"] = round(100 * max(levels["channelVolumes"]) ** (1 / 3))

    def _look(self):
        sinks = {key: sink for key, sink in self._sinks.items() if sink["name"] != "auto_null"}
        if not sinks:
            return self._show(False, {})
        now = self._mine.get("output", next((key for key, sink in sinks.items() if sink["name"] == self._default), None))
        now = now if now in sinks else min(sinks)
        labels = [sink["label"] for sink in sinks.values()]
        outputs, seen = [], {}
        for key, sink in sorted(sinks.items()):
            seen[sink["label"]] = seen.get(sink["label"], 0) + 1
            twice = f" {seen[sink['label']]}" if labels.count(sink["label"]) > 1 else ""
            outputs.append({"id": key, "name": sink["label"] + twice, "sign": sink["sign"]})
        self._show(True, {"volume": self._mine.get("volume", sinks[now]["volume"]), "muted": self._mine.get("muted", sinks[now]["muted"]),
                          "output": now, "outputs": outputs})

    @property
    def sign(self):
        s = self.state
        return "volume-mute" if s.get("muted") or not s.get("volume") else "volume-down" if s["volume"] < 50 else "volume-up"

    @property
    def words(self):
        s = self.state
        return "No sound output" if not s else "Muted" if s["muted"] else f"{s['volume']} %"

    # changing. Our own value counts at once; what PipeWire still says about the one before is not listened to

    def set_volume(self, percent):
        if self.available:
            percent = max(0, min(100, round(percent)))
            self._do("volume", percent, "set-volume", str(self.state["output"]), f"{percent}%")
            if self.state["muted"] and percent:
                self.mute(False)

    def step(self, by):
        """To the next full step up or down: 42 -> 45 -> 50."""
        if self.available:
            volume, size = self.state["volume"], abs(by)
            self.set_volume((volume // size + 1) * size if by > 0 else -(-volume // size) * size - size)

    def mute(self, muted=None):
        if self.available:
            muted = not self.state["muted"] if muted is None else muted
            self._do("muted", muted, "set-mute", str(self.state["output"]), str(int(muted)))

    def use(self, output):
        if self.available:
            self._mine.clear()
            self._do("output", output, "set-default", str(output))

    def _do(self, what, value, *words):
        """One wpctl after the other. While a slider is dragged only the newest value waits."""
        self._mine[what], self._waiting[what] = value, words
        self._look()
        self._next()

    def _next(self):
        if self._busy:
            return
        if not self._waiting:
            return self._settled.set(.3)
        words = self._waiting.pop(next(iter(self._waiting)))

        def done(process, result):
            process.wait_finish(result)
            self._busy = False
            self._next()
        try:
            process = Gio.Subprocess.new(["wpctl", *words], Gio.SubprocessFlags.STDOUT_SILENCE | Gio.SubprocessFlags.STDERR_SILENCE)
            self._busy = True
            process.wait_async(None, done)
        except GLib.Error:
            self._settled.set(.3)

    def _believe(self):
        self._mine.clear()
        self._look()


# the light of a built-in screen

class Brightness(Part):
    """A screen on HDMI has none of this. logind may change the light for the person who sits at the computer."""
    FOLDER, LOWEST = "/sys/class/backlight", 5

    def __init__(self):
        super().__init__()
        self._name, self._bus, self._logind, self._waiting, self._busy, self._mine = None, None, False, None, False, None
        self._files, self._settled = [], Timer(self._believe)
        Gio.bus_get(Gio.BusType.SYSTEM, None, self._connected)

    def _connected(self, _source, result):
        try:
            self._bus = Gio.bus_get_finish(result)
        except GLib.Error:
            return self.start()
        self._bus.set_exit_on_close(False)
        Gio.bus_watch_name_on_connection(self._bus, "org.freedesktop.login1", Gio.BusNameWatcherFlags.NONE,
                                         lambda *_: self._allowed(True), lambda *_: self._allowed(False))

    def _allowed(self, logind):
        self._logind = logind
        self.start()
        self._look()

    def start(self):
        if self._name and os.path.isdir(os.path.join(self.FOLDER, self._name)):
            return
        order = ("firmware", "platform", "raw")  # the kernel's own advice when there are several
        lights = [(order.index(kind) if kind in order else 3, os.path.basename(path)) for path in glob.glob(self.FOLDER + "/*")
                  if number(read(path, "max_brightness")) > 1 for kind in (read(path, "type"),)]
        for file in self._files:
            file.cancel()
        self._name, self._files = min(lights)[1] if lights else None, []
        for name in ("brightness", "actual_brightness") if self._name else ():
            file = Gio.File.new_for_path(os.path.join(self.FOLDER, self._name, name)).monitor_file(Gio.FileMonitorFlags.NONE, None)
            file.set_rate_limit(100)
            file.connect("changed", lambda *_: self._look())
            self._files.append(file)
        self._look()

    def _look(self):
        if not self._name:
            return self._show(False, {})
        self._most = number(read(self.FOLDER, self._name, "max_brightness"))
        value = read(self.FOLDER, self._name, "brightness")
        if value is None or not self._most or not (self._logind or os.access(os.path.join(self.FOLDER, self._name, "brightness"), os.W_OK)):
            return self._show(False, {})
        self._show(True, {"level": self._mine if self._mine is not None else round(100 * number(value) / self._most)})

    sign = "brightness-high"

    @property
    def words(self):
        return f"{self.state['level']} %" if self.state else "No brightness control"

    def set_level(self, percent):
        """Never quite dark: nobody could find the way back."""
        if self.available:
            self._mine = max(self.LOWEST, min(100, round(percent)))
            self._waiting = max(1, round(self._most * self._mine / 100))
            self._look()
            self._next()

    def step(self, by):
        if self.available:
            level, size = self.state["level"], abs(by)
            self.set_level((level // size + 1) * size if by > 0 else -(-level // size) * size - size)

    def _next(self):
        if self._busy:
            return
        if self._waiting is None:
            return self._settled.set(.3)
        value, self._waiting = self._waiting, None

        def done(bus, result):
            self._busy = False
            try:
                bus.call_finish(result)
            except GLib.Error:
                self._write(value)
            self._next()
        if self._logind:
            self._busy = True
            self._bus.call("org.freedesktop.login1", "/org/freedesktop/login1/session/auto", "org.freedesktop.login1.Session", "SetBrightness",
                           GLib.Variant("(ssu)", ("backlight", self._name, value)), None, Gio.DBusCallFlags.NONE, 3000, None, done)
        else:
            self._write(value)
            self._next()

    def _write(self, value):
        """Without logind it works where the file itself allows it."""
        try:
            with open(os.path.join(self.FOLDER, self._name, "brightness"), "w", encoding="ascii") as file:
                file.write(str(value))
        except OSError:
            pass

    def _believe(self):
        self._mine = None
        self._look()


# battery

class Battery(Part):
    """UPower when it is there, otherwise the kernel's own files, asked once a minute, otherwise the power bank of a Raspberry Pi.
    Nothing at all without a battery."""
    FOLDER = "/sys/class/power_supply"
    BANK = "/run/orion-powerbank.json"  # system/powerbank counts what is left in it
    SHOWN = "/run/orion-powerbank.set"  # and takes the number on its display from here

    def __init__(self):
        super().__init__()
        self._power, self._timer, self._pause = None, Timer(self._look), 60
        self._told = Gio.File.new_for_path(self.BANK).monitor_file(Gio.FileMonitorFlags.WATCH_MOVES, None)
        self._told.connect("changed", lambda *_: self._look())
        self._look()
        if self._cells():
            Gio.DBusProxy.new_for_bus(Gio.BusType.SYSTEM, Gio.DBusProxyFlags.NONE, None, "org.freedesktop.UPower",
                                      "/org/freedesktop/UPower/devices/DisplayDevice", "org.freedesktop.UPower.Device", None, self._found)

    def _found(self, _source, result):
        try:
            self._power = Gio.DBusProxy.new_for_bus_finish(result)
        except GLib.Error:
            return
        self._power.connect("g-properties-changed", lambda *_: self._look())
        self._power.connect("notify::g-name-owner", lambda *_: self._look())
        self._look()

    def _cells(self):
        """The batteries of the computer itself, not those of a mouse."""
        return [path for path in glob.glob(self.FOLDER + "/*") if read(path, "type") == "Battery" and read(path, "scope") != "Device"
                and read(path, "present") != "0"]

    def _look(self):
        def ask(name):
            value = self._power.get_cached_property(name)
            return value.unpack() if value else None
        self._timer.stop()
        if self._power and self._power.get_name_owner() and ask("IsPresent"):
            state = ask("State")
            return self._show(True, {"level": round(ask("Percentage") or 0), "charging": state in (1, 5), "full": state == 4})
        cells = self._cells()
        levels = [number(read(path, "capacity"), None) for path in cells]
        levels = [level for level in levels if level is not None]
        if not levels:
            return self._look_at_the_bank()
        words = {read(path, "status") for path in cells}
        self._timer.set(self._pause)
        self._show(True, {"level": min(100, round(sum(levels) / len(levels))), "charging": "Charging" in words, "full": words == {"Full"}})

    def _look_at_the_bank(self):
        """It writes its file anew whenever something changed."""
        try:
            now = json.loads(read(self.BANK) or "")
            level, word, hours = now["left"], now["word"], now.get("hours")
            level = max(0, min(100, round(level)))
        except (ValueError, KeyError, TypeError):
            return self._show(False, {})
        self._show(True, {"level": level, "charging": False, "full": False, "bank": True,
                          "word": word if word == "about" else "",
                          "hours": hours if isinstance(hours, (int, float)) else None})

    def set_level(self, percent):
        """The number on the display of the power bank. True when it could be passed on; the counter takes it within seconds."""
        try:
            with open(self.SHOWN, "w", encoding="ascii") as f:
                f.write(str(percent))
        except OSError:
            return False
        self._show(True, {**self.state, "level": percent, "word": ""})
        return True

    def start(self):
        self._pause = 10
        self._look()

    def stop(self):
        self._pause = 60

    @property
    def sign(self):
        s = self.state
        if s.get("charging"):
            return "battery-charging"
        level = s.get("level", 100)
        return "battery-full" if s.get("full") or level >= 70 else "battery-half" if level >= 20 else "battery"

    @property
    def words(self):
        s = self.state
        return f"{s.get('word', '')} {s['level']} %".strip() + (", charging" if s["charging"] else "") if s else ""

    @property
    def time_left(self):
        """How long it lasts at the present pace, in words, or nothing."""
        hours = self.state.get("hours")
        if not hours:
            return ""
        return "about %d minutes" % max(5, round(hours * 12) * 5) if hours < 0.95 else "about an hour" if hours < 1.5 else "about %d hours" % round(hours)


# temperature and memory

class Temperature(Part):
    """The processor's temperature, the memory in use, and what a Raspberry Pi says about its power supply. Every 3 s, only
    while somebody looks."""
    ZONES, MEMORY = "/sys/class/thermal", "/proc/meminfo"

    def __init__(self):
        super().__init__()
        self._timer, self._warning, self._round, self._pi = Timer(self._look), "", 0, bool(GLib.find_program_in_path("vcgencmd"))
        zones = {read(path, "type"): path for path in sorted(glob.glob(self.ZONES + "/thermal_zone*"), reverse=True)}
        self._zone = next((zones[kind] for kind in ("cpu-thermal", "cpu_thermal", "soc-thermal", "x86_pkg_temp") if kind in zones),
                          zones[min(zones, key=str)] if zones else None)

    def start(self):
        self._round = 0
        self._look()

    def stop(self):
        self._timer.stop()

    def _look(self):
        if self._pi and self._round % 3 == 0:
            self._ask()
        self._round += 1
        self._tell_now()
        self._timer.set(3)

    def _tell_now(self):
        heat = number(read(self._zone, "temp"), None) if self._zone else None
        lines = dict(line.split(":", 1) for line in (read(self.MEMORY) or "").splitlines() if ":" in line)
        total, free = (number(lines.get(name, "0 kB").split()[0]) for name in ("MemTotal", "MemAvailable"))
        self._show(heat is not None or total > 0, {"celsius": None if heat is None else round(heat / 1000), "warning": self._warning,
                                                   "used": round((total - free) / 2 ** 20, 1), "total": round(total / 2 ** 20, 1)})

    def _ask(self):
        """0x1: the supply gives too little voltage right now; 0x2, 0x4, 0x8: the processor is held back because of it or of heat."""
        def answered(process, result):
            try:
                _, words, _ = process.communicate_utf8_finish(result)
                flags = int(words.split("=", 1)[1], 16)
            except (GLib.Error, IndexError, ValueError, AttributeError):
                self._pi = False  # not a Raspberry Pi, or not allowed: do not ask again
                return
            self._warning = "Low voltage" if flags & 1 else "Slowed down" if flags & 14 else ""
            if self._timer.source:
                self._tell_now()
        try:
            process = Gio.Subprocess.new(["vcgencmd", "get_throttled"], Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE)
            process.communicate_utf8_async(None, None, answered)
        except GLib.Error:
            self._pi = False

    @property
    def words(self):
        s = self.state
        return s.get("warning") or (f"{s['celsius']} °C" if s.get("celsius") is not None else "")


# the clock

class Clock(Part):
    """Wakes when a minute begins, and at once when the clock is set. A Raspberry Pi without a clock battery learns the
    time from the network after it started. state: {"24": "19:45", "12": "7:45", "date": "25 Dec", "day": "Friday, 25 December"}"""

    def __init__(self):
        super().__init__()
        self._libc = ctypes.CDLL(None, use_errno=True)
        self._file = self._libc.timerfd_create(0, os.O_NONBLOCK | os.O_CLOEXEC)
        self._arm()
        GLib.io_add_watch(self._file, GLib.PRIORITY_DEFAULT, GLib.IOCondition.IN, self._rang)
        self._look()

    def _arm(self):
        """Every 60 s from the next full minute on. 3: that is a time of day, and tell when the clock is set."""
        when = (ctypes.c_long * 4)(60, 0, (int(time.time()) // 60 + 1) * 60, 0)
        self._libc.timerfd_settime(self._file, 3, ctypes.byref(when), None)

    def _rang(self, *_):
        try:
            os.read(self._file, 8)
        except OSError as problem:
            if problem.errno == errno.ECANCELED:
                self._arm()
        self._look()
        return True

    def _look(self):
        time.tzset()
        now = GLib.DateTime.new_now_local()
        self._show(True, {"24": now.format("%H:%M"), "12": now.format("%-I:%M"), "date": now.format("%-d %b"), "day": now.format("%A, %-d %B")})

    sign = "clock"

    @property
    def words(self):
        return self.state["24"]


# do not disturb

NOTES, NOTES_XML = "org.freedesktop.Notifications", """<node><interface name="org.freedesktop.Notifications">
<method name="Notify"><arg type="s" direction="in"/><arg type="u" direction="in"/><arg type="s" direction="in"/><arg type="s" direction="in"/>
<arg type="s" direction="in"/><arg type="as" direction="in"/><arg type="a{sv}" direction="in"/><arg type="i" direction="in"/><arg type="u" direction="out"/></method>
<method name="CloseNotification"><arg type="u" direction="in"/></method>
<method name="GetCapabilities"><arg type="as" direction="out"/></method>
<method name="GetServerInformation"><arg type="s" direction="out"/><arg type="s" direction="out"/><arg type="s" direction="out"/><arg type="s" direction="out"/></method>
<signal name="NotificationClosed"><arg type="u"/><arg type="u"/></signal><signal name="ActionInvoked"><arg type="u"/><arg type="s"/></signal>
</interface></node>"""


def is_quiet(text):
    """Does the bar's file say that messages of programs are not shown?"""
    section, quiet = "", False
    for line in text.splitlines():
        name, _, value = line.strip().partition("=")
        if name.startswith("["):
            section = name
        elif section == "[notify]" and name.strip() == "libnotify":
            quiet = value.strip() == "false"
    return quiet


def with_quiet(text, on):
    """The bar's file with or without that line; everything else in it stays."""
    section, lines = "", []
    for line in text.splitlines():
        if line.strip().startswith("["):
            section = line.strip()
        if section != "[notify]" or line.partition("=")[0].strip() != "libnotify":
            lines.append(line)
    head = next((n for n, line in enumerate(lines) if line.strip() == "[notify]"), None)
    if on and head is None:
        lines += [""] * bool(lines) + ["[notify]", "libnotify=false"]
    elif on:
        lines.insert(head + 1, "libnotify=false")
    elif head is not None:
        end = next((n for n in range(head + 1, len(lines)) if lines[n].strip().startswith("[")), len(lines))
        if not any(line.strip() for line in lines[head + 1:end]):
            del lines[head - 1 if head and not lines[head - 1].strip() else head:end]
    return "".join(line + "\n" for line in lines)


class Quiet(Part):
    """Do not disturb, with Raspberry Pi's bar: it shows the messages of programs, and one line in its file stops it. As
    long as that line is there we take the messages instead and show nothing, because a browser that finds nobody who
    takes them opens windows of its own. The bar's own warnings (low voltage, a stick was pulled out) still come."""

    def __init__(self):
        super().__init__()
        self.file = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "wf-panel-pi", "wf-panel-pi.ini")
        self._bus, self.bar, self._taker, self._name, self._count = None, "", "", 0, 0
        Gio.bus_get(Gio.BusType.SESSION, None, self._connected)

    def _connected(self, _source, result):
        try:
            self._bus = Gio.bus_get_finish(result)
        except GLib.Error:
            return
        self._bus.register_object("/org/freedesktop/Notifications", Gio.DBusNodeInfo.new_for_xml(NOTES_XML).interfaces[0], self._called, None, None)
        for name, slot in (("com.raspberrypi.wfpanelpi", "bar"), (NOTES, "_taker")):
            Gio.bus_watch_name_on_connection(self._bus, name, Gio.BusNameWatcherFlags.NONE,
                                             lambda _bus, _name, owner, slot=slot: self._owner(slot, owner), lambda *_, slot=slot: self._owner(slot, ""))
        self._watch = Gio.File.new_for_path(self.file).monitor_file(Gio.FileMonitorFlags.WATCH_MOVES, None)
        self._watch.connect("changed", lambda *_: self._look())
        self._look()

    def _owner(self, slot, owner):
        setattr(self, slot, owner)
        self._look()

    def _look(self):
        on = is_quiet(self._read())
        if on and not self._name:
            self._name = Gio.bus_own_name_on_connection(self._bus, NOTES, Gio.BusNameOwnerFlags.ALLOW_REPLACEMENT, None, None)
        elif not on:
            self._give_back()
        self._show(bool(self.bar) and self._taker in ("", self.bar, self._bus.get_unique_name()), {"on": on})

    def _give_back(self):
        if self._name:
            Gio.bus_unown_name(self._name)
            self._name = 0

    def _read(self):
        try:
            with open(self.file, encoding="utf-8", errors="surrogateescape") as file:
                return file.read()
        except OSError:
            return ""

    def set_on(self, on):
        if not on:
            self._give_back()
        data = with_quiet(self._read(), on).encode("utf-8", "surrogateescape")
        try:
            os.makedirs(os.path.dirname(self.file), exist_ok=True)
            file = os.open(self.file, os.O_WRONLY | os.O_CREAT, 0o644)
            try:
                os.write(file, data)
                os.ftruncate(file, len(data))
            finally:
                os.close(file)
        except OSError as problem:
            print("orion: do not disturb:", problem, file=sys.stderr)
        self._look()

    def _called(self, _bus, _sender, _path, _interface, method, _args, request):
        self._count += 1
        request.return_value({"Notify": GLib.Variant("(u)", (self._count,)), "GetServerInformation": GLib.Variant("(ssss)", ("Orion", "Orion", "1", "1.2")),
                              "GetCapabilities": GLib.Variant("(as)", (["actions", "body", "persistence"],))}.get(method))

    sign = "moon-fill"

    @property
    def words(self):
        return "On" if self.state.get("on") else "Off"


class _Shared:
    """shared.network, shared.audio, ...: one of each for the whole process, made when somebody asks for it."""
    KINDS = {"network": Network, "bluetooth": Bluetooth, "audio": Audio, "brightness": Brightness, "battery": Battery,
             "temperature": Temperature, "clock": Clock, "quiet": Quiet}

    def __getattr__(self, name):
        if name not in self.KINDS:
            raise AttributeError(name)
        part = self.__dict__[name] = self.KINDS[name]()
        return part


shared = _Shared()


class Status:
    """The few signs at the end of the dock. changed() is called when they are different ones."""

    def __init__(self, changed):
        self.changed, self.last = changed, []
        for part in (shared.network, shared.bluetooth, shared.audio, shared.battery, shared.quiet):
            part.connect(self._look)

    def signs(self):
        signs = [part.sign for part in (shared.network, shared.audio, shared.battery) if part.available]
        if shared.bluetooth.connected:
            signs.insert(1 if shared.network.available else 0, "bluetooth")
        return signs + (["moon-fill"] if shared.quiet.available and shared.quiet.state["on"] else [])

    def _look(self):
        now = self.signs()
        if now != self.last:
            self.last = now
            self.changed()


def main():
    def follow(name):
        part = getattr(shared, name)

        def tell():
            print(f"{time.strftime('%H:%M:%S')} {name:12}{'there' if part.available else 'not there':10}{part.sign:18}{part.words}\n    {part.state}", flush=True)
        part.connect(tell)
        part.start()
        tell()
    for name in _Shared.KINDS:
        follow(name)
    loop = GLib.MainLoop()
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, 2, loop.quit)
    loop.run()


if __name__ == "__main__":
    main()
