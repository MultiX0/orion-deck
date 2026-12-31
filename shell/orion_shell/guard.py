"""Keeps the Orion look although other programs reset it.

Raspberry Pi's Control Centre sets its own GTK theme each time it is opened, before anybody has chosen anything there. Then
the name is simply put back. When a person really changes the look there (font, colours, light or dark), it rewrites several
files and its "Set Defaults" deletes some; after that everything of Orion is applied again: look, windows, bar, terminal,
wallpaper. Nothing happens while the Orion look is switched off, or while Orion is being removed.
"""
import os

from gi.repository import Gio, GLib

STOCK = ("PiXtrix", "PiXonyx")
BUSY = ("tPiXtrix", "tPiXonyx")
NAME = "Orion"
APPLIED = os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"), "orion/theme/name")


class ThemeGuard:
    def __init__(self, wanted, apply):
        # the uninstaller takes that file away first
        self.wanted = lambda: wanted() and os.path.exists(APPLIED)
        self.apply, self.timer = apply, 0
        self.settings = Gio.Settings.new("org.gnome.desktop.interface")
        self.last = self.settings.get_string("gtk-theme")
        self.settings.connect("changed::gtk-theme", self._changed)
        if self.last in STOCK and self.wanted():
            self._later(100)

    def _later(self, ms):
        if self.timer:
            GLib.source_remove(self.timer)
        self.timer = GLib.timeout_add(ms, self._apply)

    def _apply(self):
        self.timer = 0
        if self.wanted():
            self.apply()
        return False

    def _changed(self, settings, key):
        new = settings.get_string(key)
        if self.wanted():
            if self.last == NAME and new in STOCK:
                settings.set_string(key, NAME)
                return
            if new in STOCK + BUSY:
                self._later(1800)
        self.last = new
