#!/usr/bin/env python3
"""Follows the on-screen keyboard for the dock and the settings. Run the file alone to watch the events."""
import os
from gi.repository import Gio, GLib

OSK = os.path.join(os.path.dirname(os.path.realpath(__file__)), "../../bin/orion-osk")


def osk(word):
    """GLib clears away what has ended; a process of the module subprocess would stay in the list of processes as a dead one."""
    GLib.spawn_async([OSK, word])


class Keyboard:
    """Calls changed(is_on, is_open) whenever the keyboard is switched on or off, opens or closes. No polling."""
    ENTRY = os.path.join(GLib.get_user_config_dir(), "autostart/squeekboard.desktop")

    def __init__(self, changed):
        self.changed, self.last = changed, None
        self.p = Gio.DBusProxy.new_for_bus_sync(Gio.BusType.SESSION, Gio.DBusProxyFlags.DO_NOT_AUTO_START, None,
                                                "sm.puri.OSK0", "/sm/puri/OSK0", "sm.puri.OSK0", None)
        self.p.connect("g-properties-changed", lambda *_: self.update())
        self.p.connect("notify::g-name-owner", lambda *_: self.owner())
        self.file = Gio.File.new_for_path(self.ENTRY).monitor_file(Gio.FileMonitorFlags.WATCH_MOVES, None)
        self.file.connect("changed", lambda *_: self.update())
        self.update()

    def mode(self):
        """off, tap or button, whatever somebody wrote into the file."""
        try:
            with open(self.ENTRY, encoding="utf-8", errors="replace") as file:
                said = next((line.split("=", 1)[1].strip() for line in file if line.startswith("X-Orion-Keyboard=")), "")
        except OSError:
            said = ""
        return said if said in ("tap", "button") else "off"

    def update(self):
        v = self.p.get_cached_property("Visible") if self.p.get_name_owner() else None
        now = (self.mode() != "off", bool(v and v.unpack()))
        if now != self.last:
            self.last = now
            self.changed(*now)

    def owner(self):
        self.update()
        # The Control Centre restarts squeekboard without our look when the keyboard language changes.
        # `login` puts ours back; it does nothing when the running one is ours.
        if self.p.get_name_owner() and self.mode() != "off":
            GLib.timeout_add(300, lambda: osk("login") and False)

    def press(self):
        osk("toggle")


if __name__ == "__main__":
    k = Keyboard(lambda on, opened: print("on=%s open=%s" % (on, opened), flush=True))
    GLib.MainLoop().run()
