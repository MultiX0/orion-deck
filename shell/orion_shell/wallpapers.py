"""The wallpapers: one folder, the list of its pictures, and showing one of them on whatever desktop runs.

The folder is <Pictures>/Wallpapers unless "wallpaper.folder" names another one. Orion's own pictures come with the
repository in 800x480; their 4K versions are fetched one by one into the sub-folder "Orion". Every other picture anywhere in
the folder belongs to the person.

    for picture in pictures(config): picture.name, picture.title, picture.ours, picture.path, picture.big
    chosen(config)                             the one that was chosen last: chosen(config).path
    show(picture, config)                      on every monitor, now and after every login
    fetch(picture, config, progress, stop)     the 4K version of one of Orion's pictures
    tick(config, start=False)                  the timed change: call it every few minutes, the first time with start=True

Whatever goes wrong is raised as Trouble("one sentence for a person"). No GTK in here: it also has to work over ssh.

    python3 -m orion_shell.wallpapers list | set WHAT | next | random | current | folder | apply | fetch [WHAT...]
                                      mode fill|fit|stretch|center|tile | use deck|4k | add FILE...
"""
import collections
import fcntl
import hashlib
import json
import os
import random
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
from urllib.parse import quote, unquote, unquote_to_bytes

from .config import SCHEMA, Config, config_home

HOME = os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
OURS = os.path.join(HOME, "wallpapers")
KINDS = (".png", ".jpg", ".jpeg", ".jfif", ".webp", ".bmp", ".tif", ".tiff", ".gif", ".svg", ".jxl", ".avif")
BIG = 2_000_000  # bytes: Orion's small pictures have at most 520 000, the 4K ones at least 7 million
MOST = 20_000


class Trouble(Exception):
    """Something did not work. The text is one sentence for the person."""


class Stopped(Exception):
    """The person stopped it."""


# places

def _place(variable, *usual):
    chosen = os.environ.get(variable, "")
    return chosen if os.path.isabs(chosen) else os.path.join(os.path.expanduser("~"), *usual)


def cache_home():
    return os.path.join(_place("XDG_CACHE_HOME", ".cache"), "orion")


def state_home():
    return os.path.join(_place("XDG_STATE_HOME", ".local", "state"), "orion")


def pictures_home():
    """The person's folder for pictures, whatever it is called in their language."""
    home, raw = os.path.expanduser("~"), ""
    try:
        with open(os.path.join(config_home(), "user-dirs.dirs"), encoding="utf-8", errors="surrogateescape") as f:
            raw = (re.findall(r'^\s*XDG_PICTURES_DIR="(.*)"', f.read(), re.M) or [""])[-1]
    except OSError:
        pass
    start = home if raw.startswith("$HOME") else ""
    place = os.path.normpath(start + re.sub(r"\\(.)", r"\1", raw[5 if start else 0:])) if raw else ""
    return place if os.path.isabs(place) and place != home else os.path.join(home, "Pictures")


def folder(config):
    """The one folder that holds the pictures."""
    chosen = config["wallpaper.folder"]
    if chosen:
        return os.path.normpath(os.path.join(os.path.expanduser("~"), os.path.expanduser(chosen)))
    return os.path.join(pictures_home(), "Wallpapers")


# files

def _write(path, content):
    """Write beside the file and swap: there is never half a file. A link stays a link, the rights stay as they are."""
    path = os.path.realpath(path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    handle, temp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".orion-")
    try:
        with os.fdopen(handle, "w", encoding="utf-8", errors="surrogateescape", newline="") as f:
            f.write(content)
        try:
            os.chmod(temp, os.stat(path).st_mode & 0o7777)
        except FileNotFoundError:
            os.chmod(temp, 0o644)
        os.replace(temp, path)
    except BaseException:
        os.unlink(temp)
        raise


def _read(path):
    try:
        with open(path, encoding="utf-8", errors="surrogateescape", newline="") as f:
            return f.read()
    except OSError:
        return ""


def _key(line):
    """'wallpaper = x' -> 'wallpaper'; '' for a comment, a heading or an empty line."""
    return "" if line.lstrip()[:1] in ("", "#", "[") or "=" not in line else line.split("=", 1)[0].strip()


def _section(lines, name):
    """(first, end) of the lines below [name], or None."""
    heads = [i for i, line in enumerate(lines) if line.startswith("[")] + [len(lines)]
    return next(((a + 1, b) for a, b in zip(heads, heads[1:]) if lines[a].strip() == f"[{name}]"), None)


def ini_get(path, section, key):
    """One value of an ini file as it stands there, None when it is missing."""
    lines = _read(path).splitlines()
    part = _section(lines, section)
    values = [line.split("=", 1)[1].strip() for line in lines[slice(*part)] if _key(line) == key] if part else []
    return values[-1] if values else None


def ini_set(path, section, key, value):
    """Change one key of an ini file. Every other line stays as it is: the file also holds other choices of the person."""
    before = _read(path)
    lines, new = before.splitlines(), f"{key}={value}"
    part = _section(lines, section)
    if part is None:
        lines += [""] * bool(lines and lines[-1].strip()) + [f"[{section}]", new]
    else:
        first, end = part
        there = [i for i in range(first, end) if _key(lines[i]) == key]
        if there:
            lines[there[-1]] = new
        else:
            while end > first and not lines[end - 1].strip():
                end -= 1
            lines.insert(end, new)
    after = "\n".join(lines) + "\n"
    if after != before:
        _write(path, after)


def remembered():
    """What has to be known the next time: the file the desktop got, when it changed, what was shown already."""
    try:
        kept = json.loads(_read(os.path.join(state_home(), "wallpaper.json")) or "{}")
    except ValueError:
        kept = {}
    return kept if isinstance(kept, dict) else {}


def remember(**values):
    _write(os.path.join(state_home(), "wallpaper.json"), json.dumps({**remembered(), **values}, indent=1) + "\n")


# the list

def readable(name):
    """A file name as people read it: no broken letters, no line breaks, no signs that turn the writing around."""
    text = os.fsencode(name).decode("utf-8", "replace")
    text = "".join(c if unicodedata.category(c)[0] != "C" or c in "\u200c\u200d" else " " for c in text)
    return " ".join(text.split())


def _title(name):
    stem = os.path.splitext(os.path.basename(name))[0]
    return readable(stem.replace("_", " ")) or readable(name)


class Picture:
    """One picture. `name` is how it is remembered: its place inside the folder, or the full path of a file elsewhere."""

    def __init__(self, name, path, title=None, number=None, colour=None, size=0, big="", stamp=None):
        self.name, self.path, self.title = name, path, title or _title(name)
        self.number, self.colour, self.size, self.big = number, colour, size, big
        self.stamp = stamp

    @property
    def ours(self):
        return self.number is not None

    def file(self, wanted):
        """What the desktop gets. wanted: "deck" or "4k"; the small one as long as the big one is not here."""
        return self.big if wanted == "4k" and self.big else self.path

    def lacks(self, wanted):
        return wanted == "4k" and self.ours and not self.big

    def __repr__(self):
        return f"<Picture {self.name!r}>"


def _stamp(path):
    """(time, bytes) of a file: tells a changed one from the old one. (0, 0) when it is not there."""
    try:
        info = os.stat(path)
        return info.st_mtime_ns, info.st_size
    except OSError:
        return 0, 0


def orions(config):
    """Orion's own pictures in their order."""
    try:
        rows = json.loads(_read(os.path.join(OURS, "index.json")))["pictures"]
    except (ValueError, KeyError):
        return []
    place, found = os.path.join(folder(config), "Orion"), []
    for row in rows:
        file = row["file"]
        small = os.path.join(OURS, "deck", file)
        big = next((p for p in (os.path.join(place, file), os.path.join(OURS, "4K", file)) if _stamp(p)[1] > BIG), "")
        path = small if _stamp(small)[1] else big
        if path:
            found.append(Picture("Orion/" + file, path, row["title"], row["number"], row["colour"], row["bytes"], big, _stamp(path)))
    return found


def _walk(place):
    """(name inside the folder, stat) of every picture. Hidden things stay hidden, a ring of links ends by itself."""
    seen = {os.path.realpath(os.path.join(OURS, part)) for part in ("deck", "4K")}
    waiting, count = collections.deque([""]), 0
    while waiting and count < MOST and len(seen) < MOST:
        inside = waiting.popleft()
        real = os.path.realpath(os.path.join(place, inside))
        if real in seen:
            continue
        seen.add(real)
        try:
            entries = list(os.scandir(os.path.join(place, inside)))
        except OSError:
            continue
        for entry in entries:
            name = os.path.join(inside, entry.name)
            try:
                if entry.name.startswith("."):
                    continue
                if entry.is_dir():
                    waiting.append(name)
                elif entry.name.lower().endswith(KINDS) and entry.is_file():
                    count += 1
                    yield name, entry.stat()
            except OSError:
                continue


def places(config):
    """The folder and the folders in it, to be watched. A few dozen: more would only cost the desktop its watches."""
    place, found = folder(config), []
    waiting = collections.deque([place])
    while waiting and len(found) < 48:
        here = waiting.popleft()
        try:
            inside = [e.path for e in os.scandir(here) if e.is_dir(follow_symlinks=False) and not e.name.startswith(".")]
        except OSError:
            continue
        found.append(here)
        waiting.extend(sorted(inside))
    return found


def pictures(config):
    """Orion's pictures, then the person's own, the newest first (by the time they came into the folder)."""
    place, found = folder(config), orions(config)
    ours = {picture.name for picture in found}
    own = [(-info.st_ctime_ns, name, info) for name, info in _walk(place) if name not in ours]
    return found + [Picture(name, os.path.join(place, name), stamp=(info.st_mtime_ns, info.st_size))
                    for _, name, info in sorted(own, key=lambda row: row[:2])]


def named(name, config):
    """The picture that is remembered under this name, or None when its file is gone."""
    if name.startswith("Orion/"):
        found = next((picture for picture in orions(config) if picture.name == name), None)
        if found:
            return found
    path = os.path.join(folder(config), name)
    try:
        info = os.stat(path)
    except (OSError, ValueError):
        return None
    return Picture(name, path, stamp=(info.st_mtime_ns, info.st_size)) if name and os.path.isfile(path) else None


def at(path, config):
    """The picture behind a path, wherever it lies."""
    path = os.path.abspath(path)
    real = os.path.realpath(path)
    for picture in orions(config):
        if real in (os.path.realpath(p) for p in (picture.path, picture.big) if p):
            return picture
    inside = os.path.relpath(path, folder(config))
    return named(path if inside.startswith("..") else inside, config)


def find(word, config):
    """The picture a person means: number, title, name inside the folder or any file."""
    ours = orions(config)
    if word.isdecimal():
        for picture in ours:
            if picture.number == int(word):
                return picture
    if os.path.isfile(os.path.expanduser(word)):
        return at(os.path.expanduser(word), config)
    everything, low = pictures(config), word.casefold()
    for test in (lambda p: p.name == word, lambda p: p.title.casefold() == low, lambda p: os.path.basename(p.name).casefold() == low,
                 lambda p: p.title.casefold().startswith(low)):
        found = [picture for picture in everything if test(picture)]
        if found:
            return found[0]
    raise Trouble(f'There is no picture called "{readable(word)}". The names are in: orion wallpaper list')


def _storable(name):
    """The file of choices is UTF-8; a name from an old disk may not be."""
    try:
        name.encode("utf-8")
        return name
    except UnicodeEncodeError:
        return "raw:" + quote(os.fsencode(name))


def _stored(config):
    name = config["wallpaper.file"]
    return os.fsdecode(unquote_to_bytes(name[4:])) if name.startswith("raw:") else name


def chosen(config):
    """The picture that was chosen last; the first one of Orion's when none was, or when its file is gone."""
    return named(_stored(config), config) or next(iter(orions(config)), None)


def current(config, desk=None):
    """The picture that is on the desktop now, whoever put it there. None when there is none or nobody knows."""
    now, name = (desk or Desk()).now(), _stored(config)
    if now and now != remembered().get("given"):
        return at(now, config)
    if now == "":
        return None
    return named(name, config) if name else next(iter(orions(config)), None)


# desktops

class Desk:
    """The desktop this person is using right now. Works from inside and over ssh: its environment is read from its programs."""
    WANTED = ("DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY", "XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS", "XDG_CURRENT_DESKTOP",
              "XDG_SESSION_TYPE", "SWAYSOCK", "HYPRLAND_INSTANCE_SIGNATURE")

    def __init__(self):
        self.programs = {}
        for pid in filter(str.isdigit, os.listdir("/proc")):
            try:
                if os.stat(f"/proc/{pid}").st_uid == os.getuid():
                    with open(f"/proc/{pid}/cmdline", "rb") as line, open(f"/proc/{pid}/comm", encoding="utf-8") as name:
                        words = os.fsdecode(line.read()).split("\0")[:-1]
                        if words:
                            self.programs.setdefault(name.read().rstrip("\n"), []).append((int(pid), words))
            except (OSError, ValueError):
                continue
        self.env = self._environment()

    def _environment(self):
        """The variables of the running session. Our own ones may belong to an ssh login."""
        first = [pid for name in SHELLS for pid, _ in self.programs.get(name, ())]
        rest = [pid for rows in self.programs.values() for pid, _ in rows]
        env = dict(os.environ)
        if "SSH_CONNECTION" in env:
            for name in ("DISPLAY", "WAYLAND_DISPLAY", "XDG_CURRENT_DESKTOP"):
                env.pop(name, None)
        for pid in first + rest:
            try:
                with open(f"/proc/{pid}/environ", "rb") as f:
                    its = dict(row.split("=", 1) for row in os.fsdecode(f.read()).split("\0") if "=" in row)
            except OSError:
                continue
            if "SSH_CONNECTION" not in its and (its.get("WAYLAND_DISPLAY") or its.get("DISPLAY", "").startswith(":")):
                env.update({name: its[name] for name in self.WANTED if name in its})
                break
        env.setdefault("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
        env.setdefault("DBUS_SESSION_BUS_ADDRESS", f"unix:path={env['XDG_RUNTIME_DIR']}/bus")
        return env

    @property
    def screen(self):
        """Is there a session with a screen at all?"""
        return bool(self.env.get("WAYLAND_DISPLAY") or self.env.get("DISPLAY"))

    def run(self, *command, wait=60):
        """A command inside the session. Returns what it said, raises Trouble when it did not work."""
        try:
            done = subprocess.run(command, env=self.env, stdin=subprocess.DEVNULL, capture_output=True, timeout=wait,
                                  text=True, errors="replace", check=False)
        except FileNotFoundError:
            raise Trouble(f"The program {command[0]} is missing.") from None
        except (OSError, subprocess.TimeoutExpired):
            raise Trouble(f"The desktop did not answer. ({command[0]})") from None
        if done.returncode:
            said = (done.stderr or done.stdout).strip().splitlines()
            raise Trouble(f"The desktop refused the picture. {command[0]}: {said[-1] if said else done.returncode}")
        return done.stdout

    def start(self, *command):
        """A program that stays when we end."""
        try:
            subprocess.Popen(command, env=self.env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
        except OSError:
            raise Trouble(f"The program {command[0]} is missing.") from None

    def way(self):
        """How this desktop is told, or None when nobody knows."""
        return next((way for way in WAYS if way.fits(self)), None)

    def show(self, file, mode):
        """True: it is there now. False: it will be there after the next login."""
        way = self.way()
        if way:
            return way.show(self, file, mode) is not False
        if self.screen:
            name = self.env.get("XDG_CURRENT_DESKTOP") or "this one"
            raise Trouble(f"Orion does not know how the desktop {name} is given a picture. The file is {file}")
        return False

    def now(self):
        """The file on the desktop; "" when it shows only a colour; None when this desktop cannot be asked."""
        way = self.way()
        try:
            return way.now(self) if way else None
        except Trouble:
            return None


class Way:
    """How one kind of desktop is given a picture. show() returns False when it only counts from the next login on."""
    forgets = False

    def __init__(self, desktops="", programs=""):
        self.desktops, self.programs = set(desktops.split()), [name[:15] for name in programs.split()]

    def fits(self, desk):
        """By the name the desktop gives itself, or by a program that runs. (/proc cuts names after 15 letters)"""
        names = set(desk.env.get("XDG_CURRENT_DESKTOP", "").lower().split(":"))
        return desk.screen and bool(self.desktops & names or any(name in desk.programs for name in self.programs))

    def show(self, desk, file, mode):
        raise NotImplementedError

    def now(self, desk):
        return None


class Pcmanfm(Way):
    """Raspberry Pi OS and LXDE. The files are the setting; one of them counts for all monitors, also for new ones. The option
    --set-wallpaper would change only one monitor, and it waits for ever when swaybg draws the desktop."""
    MODES = {"fill": "crop"}

    def _desktop(self, desk):
        return next(((pid, words) for pid, words in desk.programs.get("pcmanfm", ()) if "--desktop" in words), None)

    def fits(self, desk):
        """Raspberry Pi OS starts its desktop again when it ended, and at the next login when nobody is logged in: then the files
        are enough."""
        soon = not desk.screen or any(name in desk.programs for name in ("labwc", "openbox", "wayfire"))
        return bool(self._desktop(desk) or soon and shutil.which("pcmanfm-pi"))

    def _files(self, desk):
        words = (self._desktop(desk) or (0, []))[1]
        text = "\0".join(words) + "\0"
        profile = (re.findall(r"\0(?:--profile[=\0]|-p\0?)([^\0]+)", text) or ["default"])[0]
        place = os.path.join(_place("XDG_CONFIG_HOME", ".config"), "pcmanfm", profile)
        return place, os.path.join(place, "pcmanfm.conf"), os.path.join(place, "desktop-items-0.conf")

    def show(self, desk, file, mode):
        place, common, items = self._files(desk)
        if not os.path.exists(items):
            single = self._newest(place)
            if single:
                _write(items, _read(single))
        ini_set(common, "ui", "common_bg", "1")
        ini_set(items, "*", "wallpaper", file)
        ini_set(items, "*", "wallpaper_mode", self.MODES.get(mode, mode))
        if ini_get(items, "*", "wallpaper_common") == "0":
            ini_set(items, "*", "wallpaper_common", "1")
        if ini_get(common, "ui", "use_swaybg") == "1" and "swaybg" in desk.programs:
            for pid, _ in desk.programs["swaybg"]:
                os.kill(pid, signal.SIGTERM)
            return True
        if not self._desktop(desk):
            return False
        # the running desktop is found by a socket named after DISPLAY, that is why its own environment is needed
        try:
            desk.run("pcmanfm", "--reconfigure")
        except Trouble as trouble:
            if "option" not in str(trouble):
                raise
            desk.run("pcmanfm", "--set-wallpaper", file, "--wallpaper-mode", self.MODES.get(mode, mode))
        return True

    @staticmethod
    def _newest(place):
        try:
            found = [e.path for e in os.scandir(place) if re.fullmatch(r"desktop-items-.+\.conf", e.name)]
        except OSError:
            return None
        return max(found, key=os.path.getmtime, default=None)

    def now(self, desk):
        place, common, items = self._files(desk)
        mine = items if ini_get(common, "ui", "common_bg") == "1" else self._newest(place)
        stock = os.path.join("/etc/xdg/pcmanfm", os.path.basename(place), "desktop-items-0.conf")
        for file in filter(None, (mine, stock)):
            if ini_get(file, "*", "wallpaper_mode") == "color":
                return ""
            value = ini_get(file, "*", "wallpaper")
            if value:
                return value
        return ""


class Settings(Way):
    """GNOME and its relatives keep the picture in their settings."""
    MODES = {"fill": "zoom", "fit": "scaled", "stretch": "stretched", "center": "centered", "tile": "wallpaper"}

    def __init__(self, desktops, programs, schema, *keys, address=True):
        super().__init__(desktops, programs)
        self.schema, self.keys, self.address = schema, keys, address

    def show(self, desk, file, mode):
        value = "file://" + quote(file) if self.address else file
        desk.run("gsettings", "set", self.schema, "picture-options", self.MODES[mode])
        desk.run("gsettings", "set", self.schema, self.keys[0], f"'{value}'")
        for key in self.keys[1:]:
            try:
                desk.run("gsettings", "set", self.schema, key, f"'{value}'")
            except Trouble:  # an older GNOME has no picture for dark mode
                pass
        return True

    def now(self, desk):
        value = desk.run("gsettings", "get", self.schema, self.keys[0]).strip().strip("'")
        if desk.run("gsettings", "get", self.schema, "picture-options").strip().strip("'") == "none":
            return ""
        return unquote(value[7:]) if value.startswith("file://") else value


class Plasma(Way):
    MODES = {"stretch": 0, "fit": 1, "fill": 2, "tile": 3, "center": 6}
    SCRIPT = ('for (const d of desktops()) { d.wallpaperPlugin = "org.kde.image"; '
              'd.currentConfigGroup = ["Wallpaper", "org.kde.image", "General"]; '
              'd.writeConfig("FillMode", %d); d.writeConfig("Image", %s); }')

    def show(self, desk, file, mode):
        script = self.SCRIPT % (self.MODES[mode], json.dumps("file://" + quote(file)))
        desk.run("dbus-send", "--session", "--print-reply", "--dest=org.kde.plasmashell", "/PlasmaShell",
                 "org.kde.PlasmaShell.evaluateScript", "string:" + script)
        return True


class Xfce(Way):
    """Every monitor has an entry for each of its workspaces. Xfce writes one down only when somebody uses its own settings window,
    that is why we name them ourselves."""
    MODES = {"center": 1, "tile": 2, "stretch": 3, "fit": 4, "fill": 5}
    ENTRY = re.compile(r"(/backdrop/screen\d+/monitor[^/]+/workspace\d+)/.+")

    def _entries(self, desk):
        """The monitors of now, workspace by workspace, so that they change together. Then others that Xfce remembers."""
        said = desk.run("xfconf-query", "-c", "xfce4-desktop", "-l")
        known = {m.group(1) for m in map(self.ENTRY.fullmatch, said.splitlines()) if m}
        try:
            count = int(desk.run("xfconf-query", "-c", "xfwm4", "-p", "/general/workspace_count"))
        except (Trouble, ValueError):
            count = 4
        try:
            if desk.env.get("WAYLAND_DISPLAY"):
                monitors = re.findall(r"^\S+", desk.run("wlr-randr"), re.M)
            else:
                monitors = re.findall(r"^ *\d+: \+?\*?(\S+)", desk.run("xrandr", "--listmonitors"), re.M)
        except Trouble:
            if not known:
                raise
            monitors = []
        here = [f"/backdrop/screen0/monitor{name}/workspace{n}" for n in range(count) for name in monitors]
        return here + sorted(known.difference(here))

    def show(self, desk, file, mode):
        for entry in self._entries(desk):
            for key, kind, value in (("image-style", "int", str(self.MODES[mode])), ("last-image", "string", file)):
                desk.run("xfconf-query", "-c", "xfce4-desktop", "-p", f"{entry}/{key}", "-n", "-t", kind, "-s", value)
        return True

    def now(self, desk):
        entries = self._entries(desk)
        return desk.run("xfconf-query", "-c", "xfce4-desktop", "-p", entries[0] + "/last-image").strip() if entries else None


class PcmanfmQt(Way):
    """LXQt"""
    def show(self, desk, file, mode):
        desk.run("pcmanfm-qt", "--profile", "lxqt", "--set-wallpaper", file, "--wallpaper-mode", {"fill": "zoom"}.get(mode, mode))
        return True

    def now(self, desk):
        file = os.path.join(_place("XDG_CONFIG_HOME", ".config"), "pcmanfm-qt", "lxqt", "settings.conf")
        return ini_get(file, "Desktop", "Wallpaper")


class Sway(Way):
    forgets = True

    def show(self, desk, file, mode):
        desk.run("swaymsg", f'output * bg "{file}" {mode}')
        return True


class Hyprpaper(Way):
    forgets = True
    MODES = {"fill": "", "fit": "contain:", "stretch": "contain:", "center": "contain:", "tile": "tile:"}

    def show(self, desk, file, mode):
        desk.run("hyprctl", "hyprpaper", "reload", f",{self.MODES[mode]}{file}")
        return True


class Swww(Way):
    """swww, and its newer name awww"""
    forgets = True

    def show(self, desk, file, mode):
        tool = "awww" if "awww-daemon" in desk.programs else "swww"
        desk.run(tool, "img", "--resize", {"fill": "crop", "fit": "fit", "stretch": "stretch"}.get(mode, "no"), file)
        return True


class Swaybg(Way):
    """Small Wayland desktops: labwc, wayfire, river, niri and others"""
    forgets = True

    def fits(self, desk):
        return bool(desk.env.get("WAYLAND_DISPLAY")) and super().fits(desk)

    def show(self, desk, file, mode):
        if not shutil.which("swaybg"):
            raise Trouble("This desktop needs the program swaybg to show a picture. Install it, then choose the picture again.")
        desk.start("swaybg", "-o", "*", "-c", "09090b", "-i", file, "-m", mode)
        old = desk.programs.get("swaybg", ())
        time.sleep(.4 if old else 0)
        for pid, _ in old:
            try:
                os.kill(pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
        return True


class Feh(Way):
    """Small X11 desktops: i3, openbox, bspwm and others"""
    forgets = True
    MODES = {"fill": "--bg-fill", "fit": "--bg-max", "stretch": "--bg-scale", "center": "--bg-center", "tile": "--bg-tile"}

    def fits(self, desk):
        return not desk.env.get("WAYLAND_DISPLAY") and super().fits(desk)

    def show(self, desk, file, mode):
        if not shutil.which("feh"):
            raise Trouble("This desktop needs the program feh to show a picture. Install it, then choose the picture again.")
        desk.run("feh", self.MODES[mode], file)
        return True


WAYS = [
    Pcmanfm(),
    Plasma("kde", "plasmashell"),
    Settings("x-cinnamon cinnamon", "cinnamon", "org.cinnamon.desktop.background", "picture-uri"),
    Settings("mate", "mate-panel", "org.mate.background", "picture-filename", address=False),
    Settings("gnome unity budgie pantheon", "gnome-shell budgie-wm gala", "org.gnome.desktop.background", "picture-uri", "picture-uri-dark"),
    Xfce("xfce", "xfdesktop"),
    PcmanfmQt("lxqt", "pcmanfm-qt"),
    Swww("", "swww-daemon awww-daemon"),
    Hyprpaper("", "hyprpaper"),
    Sway("sway", "sway"),
    Swaybg("wlroots hyprland niri", "labwc Hyprland wayfire river niri dwl mango swaybg"),
    Feh("i3 openbox", "i3 openbox bspwm awesome qtile dwm fluxbox icewm xmonad herbstluftwm")]
# the programs whose environment is the one of the desktop, the best first
SHELLS = ("pcmanfm", "plasmashell", "gnome-shell", "cinnamon", "mate-panel", "xfdesktop", "pcmanfm-qt", "wf-panel-pi", "waybar", "swaybg",
          "hyprpaper", "xfce4-session", "openbox", "i3")


# showing one

ODD = re.compile("[\\x00-\\x1f\\x7f\\\\\"'`$%,;#|<>*?:\ud800-\udfff]|\\s$")
HUGE = 40_000_000


def presentable(path):
    """The file the desktop gets. Mostly the picture itself. A link in our own folder when its name would get lost on the way. A
    copy when desktops could not read it (WebP, SVG, AVIF ...), would show it lying on its side (photos from a phone) or would
    need a gigabyte of memory for it at every login."""
    try:
        with open(path, "rb") as f:
            head = f.read(8)
        info = os.stat(path)
    except OSError:
        raise Trouble(f"{_title(path)} cannot be read.") from None
    kind = ".png" if head == b"\x89PNG\r\n\x1a\n" else ".jpg" if head[:3] == b"\xff\xd8\xff" else ""
    plain = bool(kind) and (path.startswith(OURS + os.sep) or _upright(path))
    if plain and not ODD.search(path):
        return path
    place = os.path.join(state_home(), "wallpaper")
    os.makedirs(place, exist_ok=True)
    key = hashlib.sha1(os.fsencode(path) + b"%d %d" % (info.st_mtime_ns, info.st_size)).hexdigest()[:16]
    target = os.path.join(place, key + (kind if plain else "-copy.jpg"))
    if plain and not os.path.lexists(target):
        os.symlink(path, target)
    elif not plain and not os.path.exists(target):
        command, env = program("copy", path, target)
        try:
            worked = subprocess.run(command, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=90, check=False).returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            worked = False
        if not worked:
            raise Trouble(f"{_title(path)} cannot be read as a picture.")
    return target


def _upright(path):
    """False for a photo that says "turn me" and for one that is far bigger than any screen."""
    try:
        from PIL import Image
        Image.MAX_IMAGE_PIXELS = None
        with Image.open(path) as picture:
            return picture.width * picture.height <= HUGE and picture.getexif().get(0x0112, 1) in (0, 1)
    except ImportError:
        return True
    except Exception:
        return False


def _tidy(keep):
    """Our folder of links and copies holds only what is in use."""
    place = os.path.join(state_home(), "wallpaper")
    try:
        for entry in os.scandir(place):
            if entry.path not in keep and not entry.is_dir(follow_symlinks=False):
                os.unlink(entry.path)
    except OSError:
        pass


def show(picture, config, desk=None):
    """Put a picture on every monitor, now and after every login. The choice is kept even when the desktop cannot be told.
    True: it is there now. False: it will be there after the next login."""
    name, kept = _storable(picture.name), remembered()
    try:
        given = presentable(picture.file(config["wallpaper.set"]))
        config.set("wallpaper.file", name)
        seen = [other for other in kept.get("seen", []) if other != name][-MOST:] + [name]
        remember(given=given, changed=int(time.time()), seen=seen)
        now = (desk or Desk()).show(given, config["wallpaper.mode"])
    except OSError as problem:
        raise Trouble(_disk(problem, os.path.dirname(problem.filename or "") or config_home())) from None
    _tidy((given, kept.get("given")))
    return now


def apply(config):
    """Show the chosen picture again: after another choice of size or mode, or when somebody else changed the desktop."""
    picture = chosen(config)
    if not picture:
        raise Trouble("There is no picture to show.")
    return picture, show(picture, config)


# the 4K pictures

def _git(*words, **more):
    """Git in our copy of the repository: it never asks anybody anything, and it gives up on a line that went silent."""
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_ASKPASS": "", "SSH_ASKPASS_REQUIRE": "never", "LC_ALL": "C", **more.pop("env", {})}
    command = ["git", "-C", HOME, "-c", "http.lowSpeedLimit=1000", "-c", "http.lowSpeedTime=30", *words]
    return subprocess.Popen(command, env=env, stdin=subprocess.DEVNULL, start_new_session=True, **more)


def _ask_git(*words):
    git = _git(*words, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        said, error = git.communicate(timeout=20)
    except subprocess.TimeoutExpired:
        os.killpg(git.pid, signal.SIGKILL)
        said, error = git.communicate()
    return os.fsdecode(said), os.fsdecode(error)


def no_big_ones():
    """A sentence when this copy of Orion can never fetch 4K pictures, else ""."""
    if not shutil.which("git"):
        return "The 4K pictures are fetched with the program git, which is not installed."
    inside, error = _ask_git("rev-parse", "--show-prefix")
    if "dubious ownership" in error:
        return f'The folder of Orion belongs to another user. This repairs it: sudo chown -R {os.environ.get("USER", "$USER")}: "{HOME}"'
    if inside != "\n":
        return "The 4K pictures come from the repository, and this copy of Orion was not made with git."
    return ""


REASONS = (("No space left|disk full|unable to write|Disk quota", "The disk is full."),
           ("could not read Username|Authentication failed|Invalid username or token|terminal prompts disabled|returned error: 40[13]|"
            "Permission denied|Host key verification", 'GitHub asked for a sign-in. The address of the repository may have changed.'),
           ("Repository not found|returned error: 404|does not appear to be a git repository", "The repository cannot be found, or this account may not see it."),
           ("Could not resolve host|Failed to connect|Network is unreachable|Connection refused|No route to host|Name or service not known|"
            "Temporary failure in name", "There is no connection to the internet."),
           ("too slow|timed out|early EOF|unexpected disconnect|RPC failed|hung up|Connection reset", "The connection broke off."))


def _reason(said):
    for pattern, sentence in REASONS:
        if re.search(pattern, said, re.I):
            return sentence
    last = [line for line in said.splitlines() if line.strip()]
    return f"Git said: {last[-1].strip()}" if last else "The picture could not be fetched."


def fetch(picture, config, progress=lambda done, total: None, stop=None):
    """Bring the 4K version of one of Orion's pictures into the folder. progress(done, total) is called with bytes; setting the
    event `stop` ends it with Stopped. Git keeps no copy of its own: the picture passes through a store that is thrown away."""
    stop, target = stop or threading.Event(), os.path.join(folder(config), "Orion", os.path.basename(picture.name))
    place = os.path.dirname(target)
    os.makedirs(cache_home(), exist_ok=True)
    with open(os.path.join(cache_home(), "fetch.lock"), "w", encoding="utf-8") as lock:
        while True:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if stop.wait(.2):
                    raise Stopped from None
        fresh = named(picture.name, config)
        if fresh and fresh.big:
            picture.big = fresh.big
            return picture.big
        trouble = no_big_ones()
        if trouble:
            raise Trouble(trouble)
        try:
            if os.path.islink(place) and os.path.realpath(place).startswith(os.path.realpath(OURS)):
                os.unlink(place)
            os.makedirs(place, exist_ok=True)
            _sweep(place)
            store = tempfile.mkdtemp(prefix=".orion-fetch.", dir=place)
        except OSError as problem:
            raise Trouble(_disk(problem, place)) from None
        try:
            _fetch_into(store, picture, target, progress, stop)
        except OSError as problem:
            raise Trouble(_disk(problem, place)) from None
        finally:
            shutil.rmtree(store, ignore_errors=True)
    picture.big = target
    return target


def _sweep(place):
    """Half a picture that a power cut left behind."""
    for entry in os.scandir(place):
        if entry.name.startswith(".orion-fetch.") and entry.is_dir(follow_symlinks=False):
            shutil.rmtree(entry.path, ignore_errors=True)


def _disk(problem, place):
    if problem.errno in (28, 122):
        return "The disk is full."
    return f"Nothing can be written into {readable(place)}. ({problem.strerror})"


def _fetch_into(store, picture, target, progress, stop):
    objects = os.path.join(HOME, _ask_git("rev-parse", "--git-path", "objects")[0].rstrip("\n"))
    row = _ask_git("ls-tree", "HEAD", "--", "wallpapers/4K/" + os.path.basename(picture.name))[0].split()
    if len(row) < 3:
        raise Trouble(f"The repository has no 4K version of {picture.title}.")
    number, total = row[2], picture.size
    room = os.statvfs(store)
    if room.f_bavail * room.f_frsize < 2 * total + 20_000_000:
        raise Trouble(f"The disk is nearly full: {megabytes(2 * total + 20_000_000)} have to be free for a moment.")
    for part in ("pack", "info"):
        os.makedirs(os.path.join(store, "objects", part))
    file, said = os.path.join(store, "file"), os.path.join(store, "said")
    env = {"GIT_OBJECT_DIRECTORY": os.path.join(store, "objects"), "GIT_ALTERNATE_OBJECT_DIRECTORIES": objects}
    with open(file, "wb") as out, open(said, "wb") as error:
        git = _git("cat-file", "blob", number, env=env, stdout=out, stderr=error)
    done, moved = 0, time.monotonic()
    progress(0, total)
    try:
        while git.poll() is None:
            if stop.wait(.1):
                raise Stopped
            now = _grown(store)
            if now > done:
                done, moved = now, time.monotonic()
                progress(min(done, total), total)
            elif time.monotonic() - moved > 60:
                raise Trouble("The connection broke off.")
    finally:
        if git.poll() is None:
            os.killpg(git.pid, signal.SIGKILL)
            git.wait()
    if git.returncode:
        raise Trouble(_reason(_read(said)[-3000:]))
    if _number(file, len(number)) != number:
        raise Trouble("The picture arrived damaged. Try it again.")
    os.chmod(file, 0o644)
    os.replace(file, target)
    progress(total, total)


def _grown(store):
    """How much has arrived: the pack git is just writing, or the finished picture."""
    found = 0
    for place, _, files in os.walk(store):
        found = max([found, *(_stamp(os.path.join(place, name))[1] for name in files)])
    return found


def _number(file, length):
    """The name git gives to this content."""
    total = hashlib.sha1() if length == 40 else hashlib.sha256()
    total.update(b"blob %d\0" % os.path.getsize(file))
    with open(file, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            total.update(block)
    return total.hexdigest()


def megabytes(count):
    """8066163 -> "8.1 MB", 246000000 -> "246 MB"."""
    return f"{count / 1e6:.1f} MB" if count < 20e6 else f"{count / 1e6:.0f} MB"


# the timed change

def step(config, by=1):
    """The picture after the current one, in the order of the list."""
    everything, now = pictures(config), current(config)
    if not everything:
        raise Trouble("There is no picture to show.")
    place = next((i for i, picture in enumerate(everything) if now and picture.name == now.name), -by)
    return everything[(place + by) % len(everything)]


def surprise(config):
    """Any other picture; none comes twice before all have been there."""
    everything, now = pictures(config), current(config)
    rest = [picture for picture in everything if not now or picture.name != now.name]
    if not rest:
        raise Trouble("There is no other picture.")
    seen = set(remembered().get("seen", []))
    fresh = [picture for picture in rest if _storable(picture.name) not in seen]
    if not fresh:
        remember(seen=[])
    return random.choice(fresh or rest)


def _login():
    """A text that stays the same during one login: the socket of the desktop is made anew each time."""
    env, marks = os.environ, []
    for path in (os.path.join(env.get("XDG_RUNTIME_DIR", ""), env.get("WAYLAND_DISPLAY") or "-"),
                 "/tmp/.X11-unix/X" + (env.get("DISPLAY") or "-").split(".")[0].strip(":")):
        try:
            info = os.stat(path)
            marks.append(f"{info.st_ino}.{info.st_ctime_ns}")
        except OSError:
            pass
    return " ".join([env.get("XDG_SESSION_ID", ""), *marks])


def due(config, start=False, now=None):
    """"random" when it is time for another picture, "apply" when this desktop has forgotten the current one, else None."""
    every, kept, now = config["wallpaper.change"], remembered(), now or time.time()
    if start:
        login = _login()
        if kept.get("login") != login:
            remember(login=login)
            if every == "login":
                return "random"
            way = Desk().way()
            if way and way.forgets and config["wallpaper.file"]:
                return "apply"
    if every not in ("hourly", "daily"):
        return None
    changed = kept.get("changed", 0)
    if changed > now + 60:
        remember(changed=int(now))
        return None
    if every == "hourly":
        return "random" if now - changed >= 3600 else None
    another_day = time.localtime(now)[:3] != time.localtime(changed)[:3]
    return "random" if another_day and now - changed >= 6 * 3600 else None


def tick(config, start=False):
    """The shell calls this a few seconds after its start (start=True) and then every few minutes. It returns at once: when
    something is due, a small process of its own does it. Returns what was started, or None."""
    word = due(config, start)
    if word:
        command, env = program(word)
        threading.Thread(target=subprocess.run, args=(command,), daemon=True, kwargs={
            "env": env, "stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}).start()
    return word


def program(*words):
    """This module as a program of its own: (command, environment)."""
    env = {**os.environ, "PYTHONPATH": os.path.join(HOME, "shell"), "PYTHONDONTWRITEBYTECODE": "1"}
    return [sys.executable or "python3", "-m", __spec__.name if __spec__ else "orion_shell.wallpapers", *words], env


# adding pictures

def _kind(path):
    """".png" and so on by the first bytes: a picture saved from the web may have no ending at all."""
    try:
        with open(path, "rb") as f:
            head = f.read(16)
    except OSError:
        return ""
    for start, ending in ((b"\x89PNG", ".png"), (b"\xff\xd8\xff", ".jpg"), (b"GIF8", ".gif"), (b"BM", ".bmp"), (b"II*\0", ".tif"), (b"MM\0*", ".tif")):
        if head.startswith(start):
            return ending
    return ".webp" if head[:4] == b"RIFF" and head[8:12] == b"WEBP" else ".avif" if head[4:12] == b"ftypavif" else ""


def _same(one, two):
    if _stamp(one)[1] != _stamp(two)[1]:
        return False
    with open(one, "rb") as a, open(two, "rb") as b:
        return all(x == b.read(1 << 20) for x in iter(lambda: a.read(1 << 20), b""))


def add(files, config):
    """Copy pictures into the folder. Returns (their names there, how many files were no pictures). A picture that is there
    already is not copied again; another one of the same name gets a number."""
    place, names, refused, wanted = folder(config), [], 0, []
    for path in files:
        if os.path.isdir(path):
            wanted += sorted(os.path.join(path, name) for name in os.listdir(path) if name.lower().endswith(KINDS))
        else:
            wanted.append(path)
    try:
        os.makedirs(place, exist_ok=True)
        for path in wanted:
            stem, ending = os.path.splitext(os.path.basename(path).lstrip("."))
            real = _kind(path)
            if ending.lower() not in KINDS:
                stem, ending = stem + ending, real
            if not ending or not real and ending.lower() not in (".svg", ".jxl", ".avif", ".tif", ".tiff"):
                refused += 1
                continue
            if os.path.realpath(path).startswith(os.path.realpath(place) + os.sep):
                names.append(os.path.relpath(os.path.realpath(path), os.path.realpath(place)))
                continue
            name, count = stem + ending, 1
            while os.path.lexists(os.path.join(place, name)) and not _same(path, os.path.join(place, name)):
                count += 1
                name = f"{stem} ({count}){ending}"
            if not os.path.lexists(os.path.join(place, name)):
                handle, temp = tempfile.mkstemp(dir=place, prefix=".orion-copy.")
                os.close(handle)
                try:
                    shutil.copyfile(path, temp)
                    os.chmod(temp, 0o644)
                    os.replace(temp, os.path.join(place, name))
                except BaseException:
                    os.unlink(temp)
                    raise
            names.append(name)
    except OSError as problem:
        raise Trouble(_disk(problem, place)) from None
    return names, refused


# small pictures, made in a process of its own: a broken file or a giant one can never hurt the window

def _by_pillow(path, wide, high, cut):
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = None
    with Image.open(path) as picture:
        size, turn = picture.size, picture.getexif().get(0x0112, 1)
        lying = turn in (5, 6, 7, 8)
        if lying:
            wide, high = high, wide
        if picture.format == "JPEG":
            picture.draft("RGB", (wide * 2, high * 2))
        w, h = picture.size
        if picture.mode in ("RGBA", "LA", "PA") or "transparency" in picture.info:
            whole = picture.convert("RGBA")
            below = Image.new("RGBA", whole.size, "#09090b")
            below.alpha_composite(whole)
            picture = below
        picture = picture.convert("RGB")
        scale = min(1.0, max(wide / w, high / h)) if not cut else max(wide / w, high / h)
        if cut:
            part_w, part_h = wide / scale, high / scale
            box = ((w - part_w) / 2, (h - part_h) / 2, (w + part_w) / 2, (h + part_h) / 2)
            picture = picture.resize((wide, high), Image.LANCZOS, box=box, reducing_gap=3.0)
        elif scale < 1:
            picture = picture.resize((max(1, round(w * scale)), max(1, round(h * scale))), Image.LANCZOS, reducing_gap=3.0)
        turned = {2: Image.FLIP_LEFT_RIGHT, 3: Image.ROTATE_180, 4: Image.FLIP_TOP_BOTTOM, 5: Image.TRANSPOSE, 6: Image.ROTATE_270,
                  7: Image.TRANSVERSE, 8: Image.ROTATE_90}.get(turn)
        if turned is not None:
            picture = picture.transpose(turned)
        return *picture.size, picture.tobytes(), size[::-1] if lying else size


def _by_pixbuf(path, wide, high, cut):
    """GTK's own reader knows some kinds that Pillow does not: SVG, and AVIF or JPEG XL when their packages are there."""
    import gi
    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import GdkPixbuf
    _, w, h = GdkPixbuf.Pixbuf.get_file_info(path)
    if not w or not h:
        raise ValueError("no picture")
    vector = path.lower().endswith(".svg")
    scale = max(wide / w, high / h) if cut or vector else min(1.0, max(wide / w, high / h))
    if scale * w * scale * h > 100_000_000:
        raise ValueError("too long")
    whole = GdkPixbuf.Pixbuf.new_from_file_at_scale(path, max(wide * cut, round(w * scale)), max(high * cut, round(h * scale)), False)
    whole = whole.apply_embedded_orientation()
    if cut:
        whole = whole.new_subpixbuf(max(0, (whole.get_width() - wide) // 2), max(0, (whole.get_height() - high) // 2), wide, high)
    if whole.get_has_alpha():
        whole = whole.composite_color_simple(whole.get_width(), whole.get_height(), GdkPixbuf.InterpType.NEAREST, 255, 8, 0x09090b, 0x09090b)
    return whole.get_width(), whole.get_height(), _rgb(whole), (w, h)


def _rgb(pixbuf):
    """The pixels of a pixbuf without the filling at the end of its lines and without transparency."""
    wide, high, line, step_, data = pixbuf.get_width(), pixbuf.get_height(), pixbuf.get_rowstride(), pixbuf.get_n_channels(), pixbuf.get_pixels()
    data = b"".join(data[y * line:y * line + wide * step_] for y in range(high))
    if step_ == 3:
        return data
    flat = bytearray(wide * high * 3)
    flat[0::3], flat[1::3], flat[2::3] = data[0::4], data[1::4], data[2::4]
    return bytes(flat)


def decode(path, wide, high, cut=True):
    """(width, height, RGB bytes, original size) of a picture, upright and only as big as it takes to cover wide x high. With `cut`
    what sticks out is cut off evenly on both sides."""
    try:
        return _by_pillow(path, wide, high, cut)
    except MemoryError:
        raise
    except Exception:
        return _by_pixbuf(path, wide, high, cut)


def _save(file, wide, high, data, note=""):
    """A JPEG file, in one step."""
    handle, temp = tempfile.mkstemp(dir=os.path.dirname(file), prefix=".orion-", suffix=".jpg")
    os.close(handle)
    try:
        try:
            from PIL import Image
            Image.frombytes("RGB", (wide, high), data).save(temp, "JPEG", quality=94, subsampling=0, comment=note)
        except ImportError:
            from gi.repository import GdkPixbuf, GLib
            GdkPixbuf.Pixbuf.new_from_bytes(GLib.Bytes.new(data), GdkPixbuf.Colorspace.RGB, False, 8, wide, high, wide * 3).savev(temp, "jpeg", ["quality"], ["94"])
        os.chmod(temp, 0o644)
        os.replace(temp, file)
    except BaseException:
        os.unlink(temp)
        raise


def _modest():
    """This process never takes more than its share: a small part of the memory, the processor only when nobody else wants it."""
    import resource
    os.nice(10)
    try:
        with open("/proc/self/oom_score_adj", "w", encoding="ascii") as f:
            f.write("800")
        total = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
        resource.setrlimit(resource.RLIMIT_AS, (max(700 << 20, min(1400 << 20, total // 2)),) * 2)
    except (OSError, ValueError):
        pass


def _prune(place, most=3000):
    """The oldest small pictures go when there are very many."""
    try:
        files = sorted((entry.stat().st_mtime, entry.path) for entry in os.scandir(place) if entry.is_file(follow_symlinks=False))
        for _, path in files[:-most // 3 * 2] if len(files) > most else ():
            os.unlink(path)
    except OSError:
        pass


def thumbnail(job, place):
    """job: path, stamp, wide, high. -> (BGRX bytes, original size). Kept on the disk in one of a few widths."""
    path, wide, high = job["path"], job["wide"], job["high"]
    step_ = next((w for w in (400, 800) if w >= wide), wide)
    key = hashlib.sha1(os.fsencode(path) + json.dumps(job["stamp"]).encode() + b" %d %.3f" % (step_, high / wide)).hexdigest()
    file, size = os.path.join(place, key + ".jpg"), None
    try:
        from PIL import Image
        with Image.open(file) as kept:
            size = tuple(int(n) for n in kept.info.get("comment", b"0 0").split())
            data = kept.convert("RGB").resize((wide, high), Image.LANCZOS).tobytes()
        if time.time() - os.path.getmtime(file) > 86400:
            os.utime(file)
    except Exception:
        w, h, data, size = decode(path, step_, round(step_ * high / wide))
        if min(size) > 0 and (size[0] > step_ or not path.startswith(OURS)):
            try:
                _save(file, w, h, data, b"%d %d" % tuple(size))
            except Exception:
                pass
        w, h, data = _shrink(w, h, data, wide, high)
    out = bytearray(b"\xff") * (wide * high * 4)
    out[0::4], out[1::4], out[2::4] = data[2::3], data[1::3], data[0::3]
    return out, size


def _shrink(w, h, data, wide, high):
    if (w, h) == (wide, high):
        return w, h, data
    try:
        from PIL import Image
        return wide, high, Image.frombytes("RGB", (w, h), data).resize((wide, high), Image.LANCZOS).tobytes()
    except ImportError:
        from gi.repository import GdkPixbuf, GLib
        small = GdkPixbuf.Pixbuf.new_from_bytes(GLib.Bytes.new(data), GdkPixbuf.Colorspace.RGB, False, 8, w, h, w * 3)
        return wide, high, _rgb(small.scale_simple(wide, high, GdkPixbuf.InterpType.BILINEAR))


def serve():
    """The helper of the chooser: one line of JSON in, one line of JSON and the pixels out, until the chooser is gone."""
    _modest()
    place = os.path.join(cache_home(), "thumbs")
    os.makedirs(place, exist_ok=True)
    out = os.fdopen(os.dup(1), "wb")
    os.dup2(2, 1)
    for line in sys.stdin.buffer:
        try:
            data, size = thumbnail(json.loads(line), place)
        except Exception as problem:
            data, size = b"", [0, 0]
            print("orion:", type(problem).__name__, problem, file=sys.stderr)
        out.write(json.dumps({"bytes": len(data), "size": size}).encode() + b"\n")
        out.write(data)
        out.flush()
    _prune(place)


# the command line

def _bar(picture, config):
    """Fetch one picture and say how far it is, in one line of the terminal."""
    def progress(done, total):
        if sys.stdout.isatty():
            print(f"\r{picture.title} in 4K: {megabytes(done)} of {megabytes(total)}\033[K", end="", flush=True)
    try:
        fetch(picture, config, progress)
    finally:
        if sys.stdout.isatty():
            print("\r\033[K", end="", flush=True)


def _show_and_say(picture, config):
    """The small version at once, then the big one."""
    there = show(picture, config)
    if picture.lacks(config["wallpaper.set"]):
        try:
            _bar(picture, config)
            there = show(picture, config)
        except Trouble as trouble:
            print(f"{picture.title} stays in 800x480 for now. {trouble}", file=sys.stderr)
            return
    size = " in 4K" if picture.ours and config["wallpaper.set"] == "4k" else ""
    print(f"{picture.title} is on the desktop{size}." if there else f"{picture.title} is chosen{size}. It appears with the next login.")


def _fetch_all(words, config):
    wanted = [find(word, config) for word in words] or orions(config)
    if not all(picture.ours for picture in wanted):
        raise Trouble("Only Orion's own pictures exist in 4K.")
    missing = [picture for picture in wanted if not picture.big]
    if not missing:
        print("The 4K pictures are all here." if not words else "They are here already.")
        return
    print(f"{len(missing)} of {len(wanted)} pictures, {megabytes(sum(p.size for p in missing))}. Ctrl+C stops it, the next time it goes on from there.")
    for count, picture in enumerate(missing, 1):
        _bar(picture, config)
        print(f"{count} of {len(missing)}  {picture.title}")


def _list(config):
    now, headed = current(config), False
    for picture in pictures(config):
        if not picture.ours and not headed:
            headed = True
            print("\n  Your pictures")
        mark = "*" if now and picture.name == now.name else " "
        print(f"{mark} {picture.number:02d}  {picture.title:<12}{'4K' if picture.big else ''}".rstrip() if picture.ours else
              f"{mark}     {readable(picture.name)}")


def main(argv):
    config = Config()
    word, words = (argv[0] if argv else ""), argv[1:]
    try:
        if word == "serve":
            serve()
        elif word == "copy" and len(words) == 2:
            _modest()
            wide, high, data, _ = decode(words[0], 3840, 2160, cut=False)
            _save(words[1], wide, high, data)
        elif word == "list":
            _list(config)
        elif word == "set" and len(words) == 1:
            _show_and_say(find(words[0], config), config)
        elif word == "next":
            _show_and_say(step(config), config)
        elif word == "random":
            _show_and_say(surprise(config), config)
        elif word == "current":
            picture = current(config)
            if not picture:
                raise Trouble("There is no picture on the desktop, or this desktop does not say which one.")
            sys.stdout.buffer.write(os.fsencode(picture.file(config["wallpaper.set"])) + b"\n")
        elif word == "folder":
            print(folder(config))
        elif word == "apply":
            picture, there = apply(config)
            print(f"{picture.title} is on the desktop." if there else f"{picture.title} appears with the next login.")
        elif word in ("mode", "use") and len(words) == 1:
            name = {"mode": "wallpaper.mode", "use": "wallpaper.set"}[word]
            if SCHEMA[name].check(words[0].lower()) is None:
                raise Trouble(f"{word} takes: {SCHEMA[name].hint}")
            picture = current(config)
            config.set(name, words[0].lower())
            if picture:
                _show_and_say(picture, config)
        elif word == "fetch":
            _fetch_all(words, config)
        elif word == "add" and words:
            names, refused = add(words, config)
            print(f"{len(names)} pictures are in {folder(config)}." + (f" {refused} files are no pictures." if refused else ""))
        else:
            print(__doc__.split("\n\n")[-1].rstrip(), file=sys.stderr)
            return 2
    except Trouble as trouble:
        print(trouble, file=sys.stderr)
        return 1
    except (KeyboardInterrupt, Stopped):
        print("Stopped.", file=sys.stderr)
        return 130
    except BrokenPipeError:
        os.dup2(os.open(os.devnull, os.O_WRONLY), 1)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
