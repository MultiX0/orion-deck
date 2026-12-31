#!/usr/bin/env python3
"""apps.py and icons.py against made-up programs in a folder of their own; nothing of the system is touched.
Needs a display (Wayland or X11), because the icon theme comes from the screen."""
import os
import sys
import tempfile
import unittest

HOME = tempfile.mkdtemp()
os.environ["XDG_DATA_HOME"] = HOME
os.environ.setdefault("XDG_DATA_DIRS", "/usr/local/share:/usr/share")
os.environ["XDG_CURRENT_DESKTOP"] = "labwc:wlroots"
os.makedirs(HOME + "/applications")
os.makedirs(HOME + "/bin")
os.environ["PATH"] = HOME + "/bin:" + os.environ["PATH"]
for name in ("chromium", "firefox-esr", "evince", "thonny", "code", "gimp-3.0"):  # Gio leaves out entries
    os.symlink("/usr/bin/true", HOME + "/bin/" + name)
FILES = {
    "chromium": "Name=Chromium\nExec=HOME/bin/chromium %U\nStartupWMClass=chromium\nCategories=Network;WebBrowser;\n"
                "Actions=new-window;\n[Desktop Action new-window]\nName=New Window\nExec=/usr/bin/true --new",
    "firefox-esr": "Name=Firefox ESR\nExec=HOME/bin/firefox-esr %u\nStartupWMClass=firefox-esr\nCategories=Network;",
    "org.gnome.Evince": "Name=Document Viewer\nExec=evince %U\nCategories=Office;",
    "org.thonny.Thonny": "Name=Thonny\nExec=env X=1 /usr/bin/python3 HOME/bin/thonny %F\nStartupWMClass=Thonny\nCategories=Development;",
    "crx": "Name=YouTube\nExec=chromium --app-id=agimnk\nStartupWMClass=crx_agimnk\n",
    "code": "Name=Visual Studio Code\nExec=HOME/bin/code %F\nStartupWMClass=Code\nCategories=Development;IDE;",
    "gimp": "Name=GNU Image Manipulation Program\nExec=gimp-3.0 %U\nCategories=Graphics;",
    "hidden": "Name=Hidden\nExec=true\nNoDisplay=true",
    "kde": "Name=KDE only\nExec=true\nOnlyShowIn=KDE;",
    "notlabwc": "Name=Not here\nExec=true\nNotShowIn=labwc;",
    "deleted": "Name=Deleted\nExec=true\nHidden=true",
    "missing": "Name=Missing\nTryExec=/nowhere/at/all\nExec=/nowhere/at/all",
    "nocat": "Name=No category\nExec=true",
    "browser": "Name=A browser\nExec=true\nCategories=GTK;WebBrowser;",
    "gnomeset": "Name=Settings of GNOME\nExec=true\nOnlyShowIn=GNOME;\nCategories=Settings;",
    "both": "Name=Both\nExec=true\nCategories=System;Settings;"}
for name, body in FILES.items():
    with open(HOME + "/applications/%s.desktop" % name, "w") as file:
        file.write("[Desktop Entry]\nType=Application\n" + body.replace("HOME", HOME) + "\n")

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "shell"))
import gi  # noqa: E402
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import GLib  # noqa: E402
from orion_shell import apps as module  # noqa: E402
from orion_shell.config import Config  # noqa: E402
from orion_shell.icons import Icons  # noqa: E402


class Match(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.apps = module.Apps()

    def test_windows(self):
        for app_id, wanted in (("chromium", "chromium"), ("chromium-browser", "chromium"), ("Chromium", "chromium"),
                               ("firefox-esr", "firefox-esr"), ("Firefox-esr", "firefox-esr"), ("evince", "org.gnome.Evince"),
                               ("org.gnome.Evince", "org.gnome.Evince"), ("Thonny", "org.thonny.Thonny"),
                               ("thonny", "org.thonny.Thonny"), ("crx_agimnk", "crx"), ("Code", "code"), ("code", "code"),
                               ("gimp-3.0", "gimp"), ("Gimp", "gimp"), ("", None), ("no.such.Program", None), ("python3", None)):
            with self.subTest(app_id=app_id):
                app = self.apps.match(app_id)
                self.assertEqual(app and module.short_id(app), wanted)

    def test_learned(self):
        self.apps.learned["Tk"] = "code"
        self.assertEqual(self.apps.match("Tk").get_id(), "code.desktop")
        self.apps.learned["Tk"] = "was-removed"
        self.assertIsNone(self.apps.match("Tk"))
        self.apps.learned.clear()

    def test_hidden_entries(self):
        ids = {module.short_id(a) for a in self.apps.visible}
        self.assertFalse(ids & {"hidden", "gnomeset", "notlabwc", "deleted", "missing"})
        self.assertLessEqual({"nocat", "kde"}, ids)
        self.assertIsNotNone(self.apps.match("hidden"), "a window of a hidden entry still finds it")

    def test_groups(self):
        where = {module.short_id(a): name for name, icon, apps in self.apps.groups() for a in apps}
        self.assertEqual(len(where), len(self.apps.visible))
        self.assertEqual((where["both"], where["nocat"], where["code"], where["browser"]), ("Preferences", "Other", "Programming", "Internet"))

    def test_icons_never_fail(self):
        icons = Icons()
        for scale in (1, 2):
            for frame in (True, False):
                for app, app_id in ((self.apps.match("code"), ""), (None, "nothing.at.all"), (None, "")):
                    self.assertEqual(icons.app(app, 48, scale, app_id, frame).get_width(), 48 * scale)

    def test_dock_programs(self):
        config = Config(HOME + "/orion.json")
        standard = self.apps.pinned(config)
        self.assertEqual(standard, self.apps.standard())
        self.apps.pin(config, "code")
        self.assertEqual(self.apps.pinned(Config(HOME + "/orion.json")), standard + ["code"], "the choice is kept")
        self.apps.pin(config, "code", False)
        self.assertEqual(self.apps.pinned(config), standard)

    def test_search(self):
        first = lambda text: [module.short_id(a) for a in self.apps.search(text)][:1]  # noqa: E731
        self.assertEqual(first("chr"), ["chromium"])
        self.assertEqual(first("studio"), ["code"])
        self.assertEqual(first("gimp"), ["gimp"])
        self.assertEqual(first("zzzz"), [])

    def test_removed_program(self):
        self.assertIsNone(self.apps.by_id("no-such-thing"))

    def test_actions(self):
        app = self.apps.by_id("chromium")
        self.assertEqual([(a, app.get_action_name(a)) for a in app.list_actions()], [("new-window", "New Window")])

    def test_change_is_seen(self):
        hits, loop = [], GLib.MainLoop()
        apps = module.Apps(lambda: (hits.append(1), loop.quit()))
        GLib.timeout_add(200, lambda: open(HOME + "/applications/fresh.desktop", "w").write(
            "[Desktop Entry]\nType=Application\nName=Fresh\nExec=true\n") and False)
        GLib.timeout_add(6000, loop.quit)
        loop.run()
        self.assertGreaterEqual(len(hits), 1)
        self.assertIsNotNone(apps.match("fresh"))


if __name__ == "__main__":
    unittest.main(warnings="ignore")
