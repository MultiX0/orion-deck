"""Installed programs: which window belongs to which .desktop file, menu groups, search, starting them.

    apps = Apps(on_change)               # on_change() after programs were installed or removed
    app = apps.match("org.xfce.mousepad", "notes.txt - Mousepad")      # Gio.DesktopAppInfo or None
    apps.groups()                        # [(name, icon name, [app, ...]), ...] in the order of the Pi menu, "Other" last
    apps.search("term")                  # best first
    apps.launch(app)                     # also app.list_actions() with action="new-window"
"""
import os
import re
import shlex

from gi.repository import Gdk, Gio, GLib

# (category, file in /usr/share/desktop-directories, icon, name when that file is missing)
GROUPS = [
    ("Development", "development", "applications-development", "Programming"),
    ("Education", "education", "applications-education", "Education"),
    ("Science", "science", "applications-science", "Science"),
    ("Office", "office", "applications-office", "Office"),
    ("Network", "network", "applications-internet", "Internet"),
    ("AudioVideo", "audio-video", "applications-multimedia", "Sound & Video"),
    ("Graphics", "graphics", "applications-graphics", "Graphics"),
    ("Game", "game", "applications-games", "Games"),
    ("System", "system-tools", "applications-system", "System Tools"),
    ("Utility", "utility", "applications-accessories", "Accessories"),
    ("Help", "help", "help-browser", "Help"),
    ("Settings", "settings", "preferences-system", "Preferences"),
    ("Other", "other", "applications-other", "Other")]
# a program can name several categories: the first of these decides where it goes
DECIDES = ("Settings", "Help", "Game", "Development", "Education", "Science", "Office", "Network",
           "AudioVideo", "Graphics", "System", "Utility")
SAME = {"Audio": "AudioVideo", "Video": "AudioVideo", "Accessibility": "Utility"}
# programs that name no main category, only one of the finer ones
FINER = {"Network": "WebBrowser Email InstantMessaging Chat IRCClient FileTransfer P2P RemoteAccess Feed News VideoConference Telephony Dialup HamRadio",
         "Development": "IDE Building Debugger GUIDesigner Profiling RevisionControl Translation WebDevelopment Electronics",
         "Office": "WordProcessor Spreadsheet Presentation Database Calendar ContactManagement Dictionary Chart Finance FlowChart PDA ProjectManagement Publishing",
         "Graphics": "Photography RasterGraphics VectorGraphics 2DGraphics 3DGraphics Scanning OCR Viewer",
         "AudioVideo": "Player Recorder Music Mixer Sequencer Tuner TV Midi AudioVideoEditing DiscBurning",
         "Game": "ActionGame AdventureGame ArcadeGame BoardGame BlocksGame CardGame KidsGame LogicGame RolePlaying Shooter Simulation SportsGame StrategyGame Emulator",
         "Science": "Astronomy Biology Chemistry Math NumericalAnalysis Physics Robotics Geology Geoscience Geography MedicalSoftware ArtificialIntelligence Engineering",
         "System": "FileManager FileTools Filesystem Monitor Security TerminalEmulator PackageManager",
         "Utility": "TextEditor TextTools Archiving Compression Calculator Clock",
         "Settings": "DesktopSettings HardwareSettings Printing"}
FINER = {name: group for group, names in FINER.items() for name in names.split()}
# these say nothing about the program itself
WRAPPERS = re.compile(r"^(env|sh|bash|dash|sudo|pkexec|gksu|nice|nohup|exec|flatpak|snap|x-terminal-emulator|"
                      r"python[0-9.]*|perl|java|mono|wine|electron[0-9]*)$")


def short_id(app):
    name = app.get_id() or ""
    return name[:-8] if name.endswith(".desktop") else name


def _program(app):
    """The program name in Exec=, behind wrappers: "env A=1 python3 /usr/bin/thonny %F" -> "thonny"."""
    try:
        words = shlex.split(app.get_commandline() or "")
    except ValueError:
        return ""
    for word in words:
        base = os.path.basename(word)
        if word.startswith(("-", "%")) or "=" in base or WRAPPERS.match(base):
            continue
        return re.sub(r"\.(py|sh|pl|jar|bin|AppImage)$", "", base)
    return ""


# what the dock holds until the person chooses: (first look at the default for this type?, type, programs in order)
STANDARD = [
    (False, "inode/directory", "pcmanfm pcmanfm-qt org.gnome.Nautilus thunar org.kde.dolphin caja nemo org.gnome.Files"),
    (True, "x-scheme-handler/https", "chromium firefox firefox-esr org.gnome.Epiphany org.kde.falkon epiphany"),
    (False, "", "lxterminal org.gnome.Ptyxis org.gnome.Console org.gnome.Terminal org.kde.konsole xfce4-terminal "
                "mate-terminal qterminal kitty foot Alacritty"),
    (False, "text/plain", "org.xfce.mousepad org.gnome.TextEditor org.kde.kwrite org.kde.kate pluma featherpad geany"),
    (False, "", "orion-settings")]


class Apps:
    def __init__(self, on_change=None, learned=None):
        self.on_change = on_change
        self.learned = learned if learned is not None else {}
        self._monitor = Gio.AppInfoMonitor.get()
        self._monitor.connect("changed", self._changed)
        self._timer = 0
        self.refresh()

    def _changed(self, *_):
        """Installing a package changes many files: wait until it is quiet."""
        if self._timer:
            GLib.source_remove(self._timer)
        self._timer = GLib.timeout_add(700, self._settled)

    def _settled(self):
        self._timer = 0
        self.refresh()
        if self.on_change:
            self.on_change()
        return False

    def refresh(self):
        self.all = Gio.AppInfo.get_all()
        self.visible = sorted((a for a in self.all if self._belongs(a)),
                              key=lambda a: (a.get_display_name() or "").casefold())
        shown = {a.get_id() for a in self.visible}
        self._keys = [{} for _ in range(5)]
        for app in sorted(self.all, key=lambda a: a.get_id() not in shown):
            name = short_id(app)
            hints = (name, app.get_startup_wm_class(), name.rsplit(".", 1)[-1], _program(app), app.get_name())
            for table, hint in zip(self._keys, hints):
                if hint:
                    table.setdefault(hint.casefold(), app)

    @staticmethod
    def _belongs(app):
        """Is it a program for a person? Everything the menu of the system shows, and in addition programs that name only
        other desktops: whoever installed one wants to start it. Their settings pages make no sense elsewhere."""
        if app.should_show():
            return True
        only = app.get_string("OnlyShowIn")
        if not only or app.get_nodisplay() or app.get_is_hidden():
            return False
        return not {"Settings", "DesktopSettings", "HardwareSettings", "Screensaver"} & set((app.get_categories() or "").split(";"))

    def by_id(self, desktop_id):
        """A pinned program. None when it is not installed any more."""
        name = desktop_id if desktop_id.endswith(".desktop") else desktop_id + ".desktop"
        try:
            return Gio.DesktopAppInfo.new(name)
        except TypeError:  # PyGObject: "constructor returned NULL"
            return None

    # the dock's own programs
    def pinned(self, config):
        """The names in the dock, in order. "auto" stands for the standard set."""
        names = config["dock.pinned"]
        return self.standard() if names == ["auto"] else names

    def pin(self, config, name, on=True):
        """Keep a program in the dock, or take it out."""
        names = [n for n in self.pinned(config) if n != name]
        config.set("dock.pinned", names + [name] if on else names)

    def standard(self):
        names = []
        for ask, kind, known in STANDARD:
            choice = Gio.AppInfo.get_default_for_type(kind, False) if ask else None
            found = [choice] if choice else [app for app in map(self.by_id, known.split()) if app]
            if not found and kind:
                found = [app for app in [Gio.AppInfo.get_default_for_type(kind, False)] if app]
            if found:
                names.append(short_id(found[0]))
        return list(dict.fromkeys(names))

    # window -> program
    def match(self, app_id, title=""):
        """app_id is the Wayland app id, or the class of WM_CLASS for programs under XWayland."""
        if not app_id:
            return None
        known = self.learned.get(app_id)
        if known:
            app = self.by_id(known)
            if app:
                return app
        name = app_id.casefold()
        forms = [name, os.path.basename(name)]
        if "." in name and not name.startswith("."):
            forms.append(name.rsplit(".", 1)[-1])
        forms.append(re.sub(r"\.(py|sh|bin|exe|appimage)$", "", name))
        forms += [re.sub(r"[ _]", "-", f) for f in forms]
        forms += [re.sub(r"([-.](browser|bin|stable|esr|qt\d?|gtk\d?|wayland|x11|\d[\d.]*))+$", "", f) for f in forms]
        for form in dict.fromkeys(f for f in forms if f):
            for table in self._keys:
                if form in table:
                    return table[form]
        return None

    # menu
    def group_of(self, app):
        names = {SAME.get(c, c) for c in (app.get_categories() or "").split(";")}
        names = names if names & set(DECIDES) else {FINER.get(name) for name in names}
        return next((name for name in DECIDES if name in names), "Other")

    def groups(self):
        found = {}
        for app in self.visible:
            found.setdefault(self.group_of(app), []).append(app)
        prefix = os.environ.get("XDG_MENU_PREFIX", "") or "rpd-"
        rows = []
        for group, file, icon, name in GROUPS:
            if group in found:
                keys = GLib.KeyFile()
                try:
                    keys.load_from_data_dirs("desktop-directories/%s%s.directory" % (prefix, file), 0)
                    name = keys.get_locale_string("Desktop Entry", "Name", None)
                    icon = keys.get_string("Desktop Entry", "Icon")
                except GLib.Error:
                    pass
                rows.append((name, icon, found[group]))
        return rows

    def search(self, text):
        """Visible programs, best match first (name, words in the name, keywords, program, description)."""
        words = text.casefold().split()
        rows = []
        for app in self.visible if words else ():
            name = (app.get_display_name() or "").casefold()
            more = " ".join([app.get_generic_name() or "", " ".join(app.get_keywords() or ()), _program(app)]).casefold()
            about = (app.get_description() or "").casefold()
            score = 0
            for word in words:
                rank = (5 if name.startswith(word) else 4 if " " + word in " " + name else 3 if word in name else
                        2 if " " + word in " " + more else 1 if word in more or word in about else 0)
                if not rank:
                    break
                score += rank
            else:
                rows.append((-score, name, app))
        return [app for _, _, app in sorted(rows, key=lambda r: r[:2])]

    # starting
    def launch(self, app, files=(), action=None, time=Gdk.CURRENT_TIME, private=()):
        """Start a program. Raises GLib.Error with a readable message when that does not work.
        private: names of environment variables that only our own process should see."""
        context = Gdk.Display.get_default().get_app_launch_context()
        context.set_timestamp(time)
        for name in private:
            context.unsetenv(name)
        if action:
            return app.launch_action(action, context)
        if app.get_boolean("Terminal"):
            app = self._in_terminal(app)
        return app.launch_uris([Gio.File.new_for_commandline_arg(f).get_uri() for f in files], context)

    @staticmethod
    def _in_terminal(app):
        """GLib starts Terminal=true programs in a terminal of its own list. Debian added x-terminal-emulator to
        it (lxterminal on Raspberry Pi OS), but lxterminal and foot themselves are not on it."""
        terminal = next((t for t in ("lxterminal", "foot") if GLib.find_program_in_path(t)), None)
        if not terminal or GLib.find_program_in_path("xdg-terminal-exec"):
            return app
        keys = GLib.KeyFile()
        keys.load_from_file(app.get_filename(), GLib.KeyFileFlags.KEEP_TRANSLATIONS)
        keys.set_string("Desktop Entry", "Exec", "%s -e %s" % (terminal, app.get_commandline()))
        keys.set_boolean("Desktop Entry", "Terminal", False)
        return Gio.DesktopAppInfo.new_from_keyfile(keys)
