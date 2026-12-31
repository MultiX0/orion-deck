"""orion-shell: the process that runs the dock, the launcher, quick settings, the power card and small overlays.

It listens on the named pipe $XDG_RUNTIME_DIR/orion-shell (one line = one request, see call()), follows the person's
choices while they change, and keeps the Orion look when another program resets it. shell/bin/orion-shell starts it and
brings it back after a crash.   Exit codes: 0 asked to end, 3 another one is running, 4 there is no screen.
"""
import faulthandler
import fcntl
import importlib
import os
import signal
import sys
import time

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

from .core import Core, say  # noqa: E402
from .pipe import CommandPipe, pipe_path  # noqa: E402

PARTS = {"menu": ("launcher", "Launcher"), "quick": ("quick", "Quick"), "power": ("power", "Power"), "overlay": ("overlay", "Overlay"),
         "battery": ("gauge", "Gauge")}


class Shell(Core):
    def __init__(self):
        super().__init__()
        self.parts, self.dock, self.system, self.guard = {}, None, None, None
        self.pipe = CommandPipe("orion-shell", self.call)
        self.config.watch(self.changed)
        self._status()
        from .dock import Dock
        self.dock = Dock(self)
        self.part("battery")
        self._guard()
        GLib.timeout_add(1500, self._prepare)
        GLib.timeout_add_seconds(5, self._wallpaper)

    # parts

    def part(self, word):
        """Built when it is needed for the first time, then kept. None when it does not work: the rest goes on."""
        if word not in self.parts:
            module, name = PARTS[word]
            try:
                self.parts[word] = getattr(importlib.import_module("." + module, __package__), name)(self)
            except Exception:
                import traceback
                traceback.print_exc()
                self.parts[word] = None
        return self.parts[word]

    def _prepare(self):
        """The launcher is built while nobody waits, so that the first click opens it at once."""
        launcher = self.part("menu")
        if launcher and hasattr(launcher, "prepare"):
            launcher.prepare()
        return False

    def card_open(self):
        return any(part and part.is_open for word, part in self.parts.items() if word != "overlay")

    def _status(self):
        try:
            from .system import Status
            self.system = Status(self._status_changed)
        except Exception as problem:
            say("signs:", problem)

    def _status_changed(self):
        if self.dock:
            self.dock.refresh_signs()

    def status_signs(self):
        return self.system.signs() if self.system else []

    def _guard(self):
        """Raspberry Pi's Control Centre puts its own theme back whenever it is opened."""
        wanted = self.config["look.theme"] == "orion"
        if wanted and not self.guard:
            try:
                from .guard import ThemeGuard
                self.guard = ThemeGuard(lambda: self.config["look.theme"] == "orion", lambda: self.orion("apply", "all"))
            except (ImportError, GLib.Error) as problem:
                say("theme guard:", problem)

    def _wallpaper(self):
        """Every few minutes: is it time for another picture? At the start also: has this desktop forgotten ours?"""
        first = not hasattr(self, "_ticked")
        if first or self.config["wallpaper.change"] != "never":
            try:
                from . import wallpapers
                wallpapers.tick(self.config, start=first)
            except Exception as problem:
                say("wallpaper:", problem)
        self._ticked = True
        GLib.timeout_add_seconds(300, self._wallpaper)
        return False

    # events

    def apps_changed(self):
        if self.dock:
            self.dock.rebuild()
        launcher = self.parts.get("menu")
        if launcher and hasattr(launcher, "apps_changed"):
            launcher.apps_changed()

    def changed(self, names):
        if any(n.startswith("look.") for n in names):
            self.look()
            self._guard()
        if self.dock:
            self.dock.changed(names)
        for part in self.parts.values():
            if part and hasattr(part, "changed"):
                part.changed(names)

    def anchor(self, what="quick"):
        """Beside the dock; without a dock in the corner below the bar at the top."""
        monitor = self.monitor()
        place = self.dock.place_of(what) if self.dock else None
        if not place:
            wide = monitor.get_geometry().width
            bar = self.bar_height() if self.config["topbar.enabled"] else 0
            edge = self.config["topbar.position"] if bar else "bottom"
            place = {"edge": edge, "along": 0 if what == "menu" else wide, "gap": bar + 8}
        return {**place, "monitor": monitor}

    # requests

    def call(self, word, words=()):
        words = list(words)
        if word in ("menu", "quick", "battery"):
            part = self.part(word)
            for other, card in self.parts.items():
                if card and card is not part and other != "overlay" and card.is_open:
                    card.close()
            if part and word == "quick" and words and words[0] in part.PAGES:
                part.open(words[0])
            elif part:
                part.toggle()
            elif word == "menu":
                self.run("wfpanelctl", "?menu", "menu")
        elif word == "power":
            part = self.part("power")
            if part:
                part.button() if words[:1] == ["button"] else part.toggle()
        elif word in ("volume", "brightness"):
            part = self.part("overlay")
            if part and words:
                part.key(word, words[0])
        elif word == "dock" and words:
            self.config.set("dock.enabled", words[0] == "on")
        elif word == "reload":
            self.config.load()
            self.changed(set(self.config.everything()))
        elif word == "restart":
            os._exit(5)
        elif word == "quit":
            GLib.idle_add(Gtk.main_quit)
        elif word != "ping":
            say("unknown request:", word)
        if self.dock:
            self.dock.update_hiding()


def alone():
    """One shell for each session. The lock lives as long as the process, also when it crashes."""
    handle = os.open(pipe_path("orion-shell.lock"), os.O_RDWR | os.O_CREAT | os.O_CLOEXEC, 0o600)
    for _ in range(20):
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return handle
        except OSError:
            time.sleep(.1)
    return None


def main():
    GLib.set_prgname("orion-shell")
    faulthandler.enable()
    faulthandler.register(signal.SIGUSR2)
    if not Gtk.init_check(None)[0]:
        return 4
    lock = alone()
    if lock is None:
        say("the shell is already running")
        return 3
    os.chdir(os.path.expanduser("~"))
    shell = Shell()
    for number in (signal.SIGTERM, signal.SIGINT):
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT_IDLE, number, lambda: Gtk.main_quit() or False)
    display = Gdk.Display.get_default()
    display.connect("closed", lambda *_: os._exit(0))
    Gtk.main()
    shell.pipe.close()
    return 0


if __name__ == "__main__":
    code = main()
    sys.stderr.flush()
    os._exit(code)  # taking GTK and D-Bus threads apart in Python can hang for ever
