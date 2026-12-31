"""All settings are in one file: ~/.config/orion/orion.json

Only what differs from the defaults is stored, so new defaults of a later version still arrive. The settings window and the
`orion` command write it, the shell watches it. A damaged file is set aside and the defaults are used.

    python3 -m orion_shell.config get dock.position
    python3 -m orion_shell.config set dock.position left
    python3 -m orion_shell.config unset dock.position
    python3 -m orion_shell.config dump              # everything as JSON
    python3 -m orion_shell.config lines             # everything as NAME<tab>VALUE, for scripts
"""
import copy
import json
import os
import sys
import tempfile


class Choice:
    """One setting: its default, and a check that turns anything unusable into None."""

    def __init__(self, default, check, hint):
        self.default, self.check, self.hint = default, check, hint


def yes_no(default):
    def check(v):
        if isinstance(v, bool):
            return v
        if isinstance(v, str) and v.lower() in ("true", "on", "yes", "1"):
            return True
        if isinstance(v, str) and v.lower() in ("false", "off", "no", "0"):
            return False
        return None
    return Choice(default, check, "true or false")


def one_of(default, *values):
    return Choice(default, lambda v: v if v in values else None, " | ".join(values))


def number(default, low, high, auto=False):
    def check(v):
        if isinstance(v, bool):
            return None
        try:
            v = int(round(float(v)))
        except (TypeError, ValueError):
            return None
        if auto and v == 0:
            return 0
        return max(low, min(high, v))
    return Choice(default, check, f"{low} to {high}" + (", 0 = automatic" if auto else ""))


def text(default):
    return Choice(default, lambda v: v if isinstance(v, str) else None, "text")


def names(default):
    def check(v):
        if isinstance(v, str):
            v = [p.strip() for p in v.split(",") if p.strip()]
        if isinstance(v, (list, tuple)) and all(isinstance(p, str) for p in v):
            return list(dict.fromkeys(v))
        return None
    return Choice(default, check, "names, separated by commas")


SCHEMA = {
    # the dock
    "dock.enabled": yes_no(True),
    "dock.style": one_of("floating", "floating", "shelf", "bar", "islands", "minimal"),
    "dock.position": one_of("bottom", "bottom", "top", "left", "right"),
    "dock.size": number(0, 24, 96, auto=True),
    "dock.magnify": number(45, 0, 100),
    "dock.hide": one_of("auto", "auto", "never", "covered", "always"),
    "dock.opacity": number(88, 30, 100),
    "dock.corners": number(18, 0, 32),
    "dock.gap": number(10, 0, 32),
    "dock.frames": yes_no(True),
    "dock.mark": one_of("line", "line", "dot", "none"),
    "dock.labels": yes_no(True),
    "dock.pinned": names(["auto"]),
    "dock.running": yes_no(True),
    "dock.launcher": yes_no(True),
    "dock.keyboard": yes_no(True),
    "dock.status": one_of("auto", "auto", "on", "off"),
    "dock.clock": one_of("auto", "auto", "on", "off"),
    "dock.power": yes_no(False),
    "dock.trash": yes_no(True),
    "dock.screen": text("first"),
    # the thin bar at the top (Raspberry Pi's own panel in Orion dress)
    "topbar.enabled": yes_no(True),
    "topbar.position": one_of("top", "top", "bottom"),
    "topbar.height": number(0, 20, 48, auto=True),
    "topbar.battery": yes_no(True),
    "topbar.percent": yes_no(True),
    # app launcher
    "launcher.style": one_of("full", "full", "panel"),
    "launcher.icons": number(0, 32, 96, auto=True),
    "launcher.order": one_of("categories", "categories", "names"),
    # wallpapers
    "wallpaper.folder": text(""),
    "wallpaper.set": one_of("deck", "deck", "4k"),
    "wallpaper.file": text(""),
    "wallpaper.mode": one_of("fill", "fill", "fit", "stretch", "center", "tile"),
    "wallpaper.change": one_of("never", "never", "login", "hourly", "daily"),
    # windows
    "windows.buttons": one_of("right", "right", "left"),
    "windows.corners": number(10, 0, 24),
    "windows.shadows": yes_no(True),
    # terminal
    "terminal.greeting": yes_no(True),
    "terminal.size": number(11, 7, 24),
    "terminal.opacity": number(96, 50, 100),
    # everything
    "look.theme": one_of("orion", "orion", "system"),
    "clock.hours": one_of("24", "24", "12"),
    "clock.date": yes_no(True),
    "look.size": number(100, 80, 160),
    "look.motion": one_of("full", "full", "reduced"),
}


# choices that also live in other programs' files: `orion apply GROUP` writes them there. The rest the shell reads itself.
# "desktop" are GNOME, KDE and the others: they keep their own dock, and it follows as far as it can.
APPLY = {"topbar": "topbar", "clock": "topbar", "windows": "windows", "terminal": "terminal", "look.size": "theme", "look.theme": "theme desktop",
         "dock.enabled": "topbar wallpapers desktop", "dock.trash": "wallpapers", "wallpaper.folder": "wallpapers",
         "dock.position": "desktop", "dock.size": "desktop", "dock.hide": "desktop", "dock.opacity": "desktop"}


def group_of(name):
    """The parts of the installer that write this choice, as words in one line. A part that is not set up here is left out."""
    parts = (APPLY.get(name) or APPLY.get(name.split(".")[0]) or "").split()
    try:
        with open(os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"), "orion", "choices"), encoding="utf-8") as f:
            here = [line[6:].split() for line in f if line.startswith("parts=")][-1]
    except (OSError, IndexError):
        return " ".join(parts)
    return " ".join(part for part in parts if part in here)


def config_home():
    return os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")


def path():
    return os.environ.get("ORION_CONFIG") or os.path.join(config_home(), "orion", "orion.json")


class Config:
    def __init__(self, file=None):
        self.file = file or path()
        self.own = {}
        self._watchers = []
        self._monitor = None
        self.load()

    # reading

    def load(self):
        """Read the file. Unknown names stay untouched, unusable values fall back to the default."""
        try:
            with open(self.file, encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict):
                raise ValueError("not an object")
        except FileNotFoundError:
            data = {}
        except (ValueError, OSError) as e:
            data = {}
            if isinstance(e, ValueError):
                try:
                    os.replace(self.file, self.file + ".damaged")
                except OSError:
                    pass
        self.own = data
        return self

    def get(self, name):
        choice = SCHEMA[name]
        if name in self.own:
            value = choice.check(self.own[name])
            if value is not None:
                return copy.copy(value)
        return copy.copy(choice.default)

    def __getitem__(self, name):
        return self.get(name)

    def everything(self):
        return {name: self.get(name) for name in SCHEMA}

    # writing

    def set(self, name, value):
        """Store one choice. Returns the value that now applies, or None when it was refused."""
        return self.update({name: value}).get(name)

    def update(self, values):
        done = {}
        self.load()
        for name, value in values.items():
            choice = SCHEMA.get(name)
            good = choice.check(value) if choice else None
            if good is None:
                continue
            if good == choice.default:
                self.own.pop(name, None)
            else:
                self.own[name] = good
            done[name] = good
        if done:
            self.save()
        return done

    def unset(self, *wanted):
        self.load()
        for name in wanted:
            self.own.pop(name, None)
        self.save()

    def save(self):
        """Write beside the file and swap, so a power cut leaves the old file or the new one, never half of one."""
        folder = os.path.dirname(self.file)
        os.makedirs(folder, exist_ok=True)
        target = os.path.realpath(self.file)
        handle, temp = tempfile.mkstemp(dir=os.path.dirname(target), prefix=".orion-")
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as f:
                json.dump(self.own, f, indent=2, sort_keys=True, ensure_ascii=False)
                f.write("\n")
                f.flush()
                os.fsync(f.fileno())
            os.chmod(temp, 0o644)
            os.replace(temp, target)
        except BaseException:
            if os.path.exists(temp):
                os.unlink(temp)
            raise

    # watching (needs a running GLib main loop)

    def watch(self, callback):
        """callback(names) is called with the set of names whose value changed, whoever changed them."""
        from gi.repository import Gio, GLib
        self._watchers.append(callback)
        if self._monitor:
            return
        os.makedirs(os.path.dirname(self.file), exist_ok=True)
        self._seen = self.everything()
        self._timer = 0
        self._monitor = Gio.File.new_for_path(self.file).monitor_file(Gio.FileMonitorFlags.WATCH_MOVES, None)

        def settled():
            self._timer = 0
            self.load()
            now = self.everything()
            changed = {n for n in now if now[n] != self._seen[n]}
            self._seen = now
            if changed:
                for call in list(self._watchers):
                    call(changed)
            return False

        def event(*_):
            if not self._timer:
                self._timer = GLib.timeout_add(60, settled)

        self._monitor.connect("changed", event)


def plain(value):
    """As a script reads it: true, false, 24, left, chromium,pcmanfm"""
    return ",".join(value) if isinstance(value, list) else str(value).lower() if isinstance(value, bool) else str(value)


def main(argv):
    config = Config()
    if len(argv) >= 2 and argv[0] == "get" and argv[1] in SCHEMA:
        print(plain(config.get(argv[1])))
        return 0
    if len(argv) == 3 and argv[0] == "set" and argv[1] in SCHEMA:
        if config.set(argv[1], argv[2]) is None:
            print(f"{argv[1]} takes: {SCHEMA[argv[1]].hint}", file=sys.stderr)
            return 2
        return 0
    if len(argv) >= 2 and argv[0] == "unset":
        config.unset(*argv[1:])
        return 0
    if argv == ["dump"]:
        json.dump(config.everything(), sys.stdout, indent=2, ensure_ascii=False)
        print()
        return 0
    if argv == ["lines"]:
        for name in SCHEMA:
            print(name, plain(config.get(name)), sep="\t")
        return 0
    if len(argv) == 2 and argv[0] == "group":
        print(group_of(argv[1]))
        return 0
    if argv == ["names"]:
        for name, choice in SCHEMA.items():
            print(f"{name}\t{choice.hint}")
        return 0
    print("use: get NAME | set NAME VALUE | unset NAME... | dump | lines | names", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
