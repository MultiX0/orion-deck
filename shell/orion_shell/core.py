"""What every part of the shell shares: the choices, the programs, their icons, and the way to start something.

orion-shell makes one Core and hands it to the dock, the launcher and the cards; the settings window has its own.
A part can run alone for a look:  python3 -m orion_shell.launcher
"""
import os
import sys

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

from .config import group_of  # noqa: E402

HOME = os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
ORION = os.path.join(HOME, "bin", "orion")
STATE = os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"), "orion", "shell")


def say(*words):
    print("orion:", *words, file=sys.stderr, flush=True)


class NoMonitor:
    """Takes the place of a monitor until the first one is connected, so that everything can be built before."""

    def get_geometry(self):
        area = Gdk.Rectangle()
        area.width, area.height = 1280, 720
        return area

    def get_scale_factor(self):
        return 1


class Core:
    def __init__(self):
        from . import ui
        from .config import Config
        own = Gtk.Settings.get_default()
        own.props.gtk_theme_name, own.props.gtk_icon_theme_name = "Orion", "Orion"
        own.props.gtk_application_prefer_dark_theme = True
        self.config = Config()
        self.look()
        self.ui = ui
        self._apps = self._icons = None
        self._monitor = NoMonitor()
        self._later = {}

    def look(self):
        """Size and motion of everything the shell draws. Called again when these choices change."""
        from . import ui
        ui.install_style(self.config["look.size"])
        ui.Motion.reduced = self.config["look.motion"] == "reduced"

    @property
    def apps(self):
        if self._apps is None:
            from .apps import Apps
            self._apps = Apps(self.apps_changed)
        return self._apps

    @property
    def icons(self):
        if self._icons is None:
            from .icons import Icons
            self._icons = Icons()
        return self._icons

    def apps_changed(self):
        """A program was installed or removed."""

    # places

    def monitor(self):
        """The Gdk.Monitor the shell lives on. While none is connected the last one stays: its size still serves to work out
        places, and what is opened meanwhile shows itself when a monitor is back."""
        from .layer import monitor_named
        display, wanted = Gdk.Display.get_default(), self.config["dock.screen"]
        self._monitor = (monitor_named(wanted) if wanted != "first" else None) or display.get_monitor(0) or self._monitor
        return self._monitor

    def bar_height(self):
        """The thin bar at the top: as chosen, or what suits the screen."""
        return self.config["topbar.height"] or 24

    def anchor(self, what="quick"):
        """Where a card opens: {"edge", "along", "gap", "monitor"} for Popup.open(). what: "menu" (the star) or "quick"."""
        monitor = self.monitor()
        area = monitor.get_geometry()
        return {"edge": "bottom", "along": 60 if what == "menu" else area.width - 190, "gap": 84, "monitor": monitor}

    # doing something

    def run(self, *command):
        """Start a program on its own. Returns False when it is not there."""
        try:
            GLib.spawn_async(list(command), flags=GLib.SpawnFlags.SEARCH_PATH | GLib.SpawnFlags.STDOUT_TO_DEV_NULL)
        except GLib.Error as problem:
            say(problem.message)
            return False
        return True

    def orion(self, *words):
        """The command `orion`, in the background."""
        return self.run(ORION, *words)

    def choose(self, name, value):
        """Store a choice and make it real. The shell follows its own choices by watching the file."""
        done = self.config.set(name, value)
        group = group_of(name)
        if done is not None and group:
            if group in self._later:
                GLib.source_remove(self._later[group])
            self._later[group] = GLib.timeout_add(250, self._apply, group)
        return done

    def _apply(self, group):
        del self._later[group]
        self.orion("apply", *group.split())
        return False

    def flush(self):
        """Before the program ends: do at once what is still waiting."""
        for group, source in list(self._later.items()):
            GLib.source_remove(source)
            self._apply(group)
