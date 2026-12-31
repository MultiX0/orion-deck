#!/usr/bin/env python3
"""wallpapers.py in a home folder of its own: the list, the desktops (made-up ones that write down what they are told), the
4K pictures from a small repository on this disk, adding, the timed change and the small pictures. No screen, no network."""
import http.server
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest

ROOT = os.path.realpath(tempfile.mkdtemp(prefix="orion-test-"))
os.environ.update(HOME=ROOT, XDG_CONFIG_HOME=ROOT + "/.config", XDG_STATE_HOME=ROOT + "/.state", XDG_CACHE_HOME=ROOT + "/.cache",
                  XDG_RUNTIME_DIR=ROOT, GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="me", GIT_AUTHOR_EMAIL="me@localhost",
                  GIT_COMMITTER_NAME="me", GIT_COMMITTER_EMAIL="me@localhost")
os.environ.pop("ORION_CONFIG", None)
SHELL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "shell")
sys.path.insert(0, SHELL)
from PIL import Image  # noqa: E402
from orion_shell import wallpapers as W  # noqa: E402
from orion_shell.config import Config  # noqa: E402

FOLDER = ROOT + "/Pictures/Wallpapers"
STRANGE = ('quote\'s "two" 100% #1.png', "line\nbreak.png", "بحر العرب.png", os.fsdecode(b"caf\xe9.png"), "back\\slash $HOME `x`;.png",
           "-rf.png", " space .png", "\u202egnp.exe.png")


def tearDownModule():
    shutil.rmtree(ROOT)


def paint(path, size=(64, 40), colour="#456", kind=None, **more):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    Image.new("RGBA" if kind == "WEBP" else "RGB", size, colour).save(path, kind, **more)
    return path


class FakeDesk(W.Desk):
    """A desktop that only writes down what it is told. answers: {first words of a command: what it says}"""

    def __init__(self, programs=(), answers=(), **env):
        self.programs = {name[:15]: [(0, list(words))] for name, words in dict(programs).items()}
        self.env, self.answers, self.told = env, dict(answers), []

    def run(self, *command, wait=10):
        self.told.append(command)
        for start, answer in self.answers.items():
            if " ".join(command).startswith(start):
                if isinstance(answer, Exception):
                    raise answer
                return answer
        return ""

    def start(self, *command):
        self.told.append(command)


class Case(unittest.TestCase):
    def setUp(self):
        for part in ("/Pictures", "/.config", "/.state", "/.cache"):
            shutil.rmtree(ROOT + part, ignore_errors=True)
        os.makedirs(FOLDER)
        self.config = Config()

    def names(self):
        return [picture.name for picture in W.pictures(self.config) if not picture.ours]


class Folder(Case):
    def test_the_folder_of_the_person(self):
        self.assertEqual(W.folder(self.config), FOLDER)
        os.makedirs(ROOT + "/.config", exist_ok=True)
        for raw, place in (('"$HOME/Bilder"', ROOT + "/Bilder"), ('"/data/My \\"best\\" ones"', '/data/My "best" ones'),
                           ('"$HOME/"', ROOT + "/Pictures"), ('"$HOME"', ROOT + "/Pictures")):
            with open(ROOT + "/.config/user-dirs.dirs", "w", encoding="utf-8") as f:
                f.write(f'# a line\nXDG_MUSIC_DIR="$HOME/Music"\nXDG_PICTURES_DIR={raw}\n')
            self.assertEqual(W.pictures_home(), place)
        for chosen, place in (("~/x/", ROOT + "/x"), ("/tmp/y", "/tmp/y"), ("z", ROOT + "/z")):
            self.config.set("wallpaper.folder", chosen)
            self.assertEqual(W.folder(self.config), place)

    def test_orions_pictures_come_first_and_in_order(self):
        found = W.pictures(self.config)
        self.assertEqual([picture.number for picture in found], list(range(1, 33)))
        self.assertEqual((found[0].title, found[0].name, found[0].big), ("Bow", "Orion/01 Bow.png", ""))
        self.assertTrue(found[0].lacks("4k") and not found[0].lacks("deck"))
        os.makedirs(FOLDER + "/Orion")
        shutil.copy(found[1].path, FOLDER + "/Orion/02 Origin.png")
        with open(FOLDER + "/Orion/01 Bow.png", "wb") as f:
            f.truncate(8_000_000)
        found = W.pictures(self.config)
        self.assertEqual((len(found), found[0].big, found[1].big), (32, FOLDER + "/Orion/01 Bow.png", ""))
        self.assertEqual((found[0].file("4k"), found[0].file("deck")), (found[0].big, found[0].path))

    def test_every_picture_in_the_folder_is_there_the_newest_first(self):
        for name in ("a.jpg", "trips/2024/b.JPEG", "c.webp"):
            paint(f"{FOLDER}/{name}", kind="PNG")
            time.sleep(.01)
        for name in (".hidden.png", ".git/d.png", "notes.txt", "Orion/01 Bow.png"):
            paint(f"{FOLDER}/{name}", kind="PNG")
        self.assertEqual(self.names(), ["c.webp", "trips/2024/b.JPEG", "a.jpg"])
        self.assertEqual(W.places(self.config), [FOLDER, FOLDER + "/Orion", FOLDER + "/trips", FOLDER + "/trips/2024"])

    def test_strange_names_and_links(self):
        for name in STRANGE:
            paint(f"{FOLDER}/{name}")
        os.symlink(FOLDER, FOLDER + "/ring")
        os.symlink("/nowhere", FOLDER + "/dead.png")
        os.makedirs(FOLDER + "/a folder.png")
        self.assertEqual(set(self.names()), set(STRANGE))
        for picture in W.pictures(self.config):
            self.assertTrue(picture.title.isprintable(), picture)
            self.assertEqual(W.named(picture.name, self.config).path, picture.path)
        self.assertEqual(W._title("holiday_2024__sea.jpg"), "holiday 2024 sea")

    def test_no_folder_no_index(self):
        shutil.rmtree(ROOT + "/Pictures")
        self.assertEqual(len(W.pictures(self.config)), 32)
        ours, W.OURS = W.OURS, "/nowhere"
        try:
            self.assertEqual(W.pictures(self.config), [])
            with self.assertRaises(W.Trouble):
                W.apply(self.config)
        finally:
            W.OURS = ours

    def test_what_a_person_means(self):
        paint(FOLDER + "/trips/Sea.jpg")
        for word, name in (("5", "Orion/05 Arabic.png"), ("05", "Orion/05 Arabic.png"), ("arabic", "Orion/05 Arabic.png"), ("Orion/06 Sword.png", "Orion/06 Sword.png"),
                           ("06 sword.png", "Orion/06 Sword.png"), ("hor", "Orion/11 Horsehead.png"), ("sea.jpg", "trips/Sea.jpg"), (FOLDER + "/trips/Sea.jpg", "trips/Sea.jpg"),
                           (W.orions(self.config)[3].path, "Orion/04 Letters.png")):
            self.assertEqual(W.find(word, self.config).name, name, word)
        other = paint(ROOT + "/Pictures/other.png")
        self.assertEqual(W.find("~/Pictures/other.png", self.config).name, other)
        with self.assertRaises(W.Trouble):
            W.find("no such thing", self.config)


class Files(Case):
    def test_one_key_changes_and_the_rest_stays(self):
        file = ROOT + "/.config/x.conf"
        W.ini_set(file, "*", "wallpaper", "/a.png")
        self.assertEqual(W._read(file), "[*]\nwallpaper=/a.png\n")
        text = "# mine\n[*]\ndesktop_bg=#000\nwallpaper=/old one.png\n\n[trash can]\nx=1\nwallpaper=not this\n\n"
        W._write(file, text)
        W.ini_set(file, "*", "wallpaper", "/new.png")
        self.assertEqual(W._read(file), text.replace("/old one.png", "/new.png").rstrip("\n") + "\n\n")
        W.ini_set(file, "*", "wallpaper_mode", "crop")
        W.ini_set(file, "ui", "common_bg", "1")
        self.assertEqual(W._read(file), "# mine\n[*]\ndesktop_bg=#000\nwallpaper=/new.png\nwallpaper_mode=crop\n\n[trash can]\nx=1\n"
                                        "wallpaper=not this\n\n[ui]\ncommon_bg=1\n")
        self.assertEqual((W.ini_get(file, "trash can", "x"), W.ini_get(file, "*", "nothing"), W.ini_get(file, "nothing", "x")), ("1", None, None))

    def test_a_link_stays_a_link_and_rights_stay(self):
        real, link = ROOT + "/.config/real.conf", ROOT + "/.config/link.conf"
        W._write(real, "[*]\n")
        os.chmod(real, 0o600)
        os.symlink("real.conf", link)
        W.ini_set(link, "*", "a", "1")
        self.assertTrue(os.path.islink(link))
        self.assertEqual((W._read(real), os.stat(real).st_mode & 0o777), ("[*]\na=1\n", 0o600))


PI = {"programs": {"pcmanfm": ["pcmanfm", "--desktop", "--profile", "default"], "labwc": ["labwc"]}, "XDG_CURRENT_DESKTOP": "labwc:wlroots", "WAYLAND_DISPLAY": "wayland-0", "DISPLAY": ":0"}
PLACE = ROOT + "/.config/pcmanfm/default/"


class Desktops(Case):
    def put(self, desk, mode="fill", name="1"):
        self.config.set("wallpaper.mode", mode)
        self.there = W.show(W.find(name, self.config), self.config, desk)
        return desk.told

    def test_raspberry_pi_os(self):
        desk = FakeDesk(**PI)
        self.assertEqual(self.put(desk), [("pcmanfm", "--reconfigure")])
        self.assertTrue(self.there)
        self.assertEqual((W._read(PLACE + "pcmanfm.conf"), W._read(PLACE + "desktop-items-0.conf")),
                         ("[ui]\ncommon_bg=1\n", f"[*]\nwallpaper={W.OURS}/deck/01 Bow.png\nwallpaper_mode=crop\n"))
        self.assertEqual(W.current(self.config, desk).title, "Bow")
        self.put(desk, "center")
        self.assertEqual(W.ini_get(PLACE + "desktop-items-0.conf", "*", "wallpaper_mode"), "center")

    def test_each_monitor_had_its_own_picture(self):
        W._write(PLACE + "desktop-items-HDMI-A-1.conf", "[*]\ndesktop_fg=#abcdef\nwallpaper=/x.jpg\nwallpaper_common=0\nshow_trash=0\n")
        desk = FakeDesk(**PI)
        self.assertEqual(desk.now(), "/x.jpg")
        self.put(desk)
        self.assertEqual(W._read(PLACE + "desktop-items-0.conf"), f"[*]\ndesktop_fg=#abcdef\nwallpaper={W.OURS}/deck/01 Bow.png\nwallpaper_common=1\n"
                                                                  "show_trash=0\nwallpaper_mode=crop\n")

    def test_another_program_changed_the_picture(self):
        desk, other = FakeDesk(**PI), paint(ROOT + "/Pictures/other.png")
        self.put(desk)
        W.ini_set(PLACE + "desktop-items-0.conf", "*", "wallpaper", other)
        self.assertEqual(W.current(self.config, desk).path, other)
        W.ini_set(PLACE + "desktop-items-0.conf", "*", "wallpaper_mode", "color")
        self.assertIsNone(W.current(self.config, desk))

    def test_nobody_is_logged_in(self):
        tools, path = ROOT + "/tools", os.environ["PATH"]
        os.makedirs(tools, exist_ok=True)
        shutil.copy("/bin/true", tools + "/pcmanfm-pi")
        os.environ["PATH"] = tools
        try:
            desk = FakeDesk()
            self.assertEqual((self.put(desk), self.there), ([], False))
            self.assertEqual(W.ini_get(PLACE + "pcmanfm.conf", "ui", "common_bg"), "1")
            os.unlink(tools + "/pcmanfm-pi")
            desk = FakeDesk()
            self.assertEqual((self.put(desk, name="2"), self.there), ([], False))
            self.assertEqual(Config()["wallpaper.file"], "Orion/02 Origin.png")
        finally:
            os.environ["PATH"] = path

    def test_lxde_elsewhere(self):
        desk = FakeDesk({"pcmanfm": ["pcmanfm", "--desktop", "--profile=LXDE"]}, {"pcmanfm --reconfigure": W.Trouble("Unknown option --reconfigure")}, XDG_CURRENT_DESKTOP="LXDE", DISPLAY=":0")
        self.assertEqual(self.put(desk)[-1], ("pcmanfm", "--set-wallpaper", W.OURS + "/deck/01 Bow.png", "--wallpaper-mode", "crop"))
        self.assertTrue(os.path.exists(ROOT + "/.config/pcmanfm/LXDE/desktop-items-0.conf"))

    def test_the_other_desktops(self):
        bow = W.OURS + "/deck/01 Bow.png"
        address = "file://" + W.quote(bow)
        gnome = "org.gnome.desktop.background"
        rows = (("ubuntu:GNOME", "gnome-shell", "fill", {}, [("gsettings", "set", gnome, "picture-options", "zoom"), ("gsettings", "set", gnome, "picture-uri", f"'{address}'"),
                                                            ("gsettings", "set", gnome, "picture-uri-dark", f"'{address}'")]),
                ("X-Cinnamon", "cinnamon", "fit", {}, [("gsettings", "set", "org.cinnamon.desktop.background", "picture-options", "scaled"),
                                                       ("gsettings", "set", "org.cinnamon.desktop.background", "picture-uri", f"'{address}'")]),
                ("MATE", "mate-panel", "tile", {}, [("gsettings", "set", "org.mate.background", "picture-options", "wallpaper"),
                                                    ("gsettings", "set", "org.mate.background", "picture-filename", f"'{bow}'")]),
                ("LXQt", "pcmanfm-qt", "fill", {}, [("pcmanfm-qt", "--profile", "lxqt", "--set-wallpaper", bow, "--wallpaper-mode", "zoom")]),
                ("sway", "sway", "stretch", {}, [("swaymsg", f'output * bg "{bow}" stretch')]),
                ("Hyprland", "hyprpaper", "fill", {}, [("hyprctl", "hyprpaper", "reload", "," + bow)]),
                ("Hyprland", "swww-daemon", "fill", {}, [("swww", "img", "--resize", "crop", bow)]))
        for name, program, mode, answers, told in rows:
            desk = FakeDesk({program: [program]}, answers, XDG_CURRENT_DESKTOP=name, WAYLAND_DISPLAY="wayland-1")
            self.assertEqual(self.put(desk, mode), told, name)
        desk = FakeDesk({"plasmashell": ["plasmashell"]}, XDG_CURRENT_DESKTOP="KDE", WAYLAND_DISPLAY="wayland-0")
        self.assertIn(f'd.writeConfig("FillMode", 2); d.writeConfig("Image", "{address}")', self.put(desk)[0][-1])
        self.assertTrue(desk.way() and not desk.way().forgets)

    XRANDR = "Monitors: 2\n 0: +*HDMI-1 1920/530x1080/300+0+0  HDMI-1\n 1: +desk 800/150x480/90+1920+0  DSI-1\n"

    def xfce(self, answers, mode="fill", **env):
        """[(entry, what it was told), ...] in this order"""
        start = "xfconf-query -c xfce4-desktop -l"
        desk = FakeDesk({"xfdesktop": ["xfdesktop"]}, {start: "", **answers}, XDG_CURRENT_DESKTOP="XFCE", DISPLAY=":0", **env)
        told = [row for row in self.put(desk, mode) if "-s" in row]
        self.assertEqual({row[:3] + row[5:6] for row in told}, {("xfconf-query", "-c", "xfce4-desktop", "-n")})
        self.assertEqual([row[4].rsplit("/", 1)[1] for row in told], ["image-style", "last-image"] * (len(told) // 2))
        self.assertEqual({row[-1] for row in told[1::2]}, {W.OURS + "/deck/01 Bow.png"})
        return [(row[4].rsplit("/", 1)[0].removeprefix("/backdrop/screen0/monitor"), row[-1]) for row in told[::2]]

    def test_xfce_has_no_entries_before_the_first_change(self):
        two = {"xrandr --listmonitors": self.XRANDR, "xfconf-query -c xfwm4 -p /general/workspace_count": "2\n"}
        self.assertEqual(self.xfce(two, "fit"), [("HDMI-1/workspace0", "4"), ("desk/workspace0", "4"), ("HDMI-1/workspace1", "4"), ("desk/workspace1", "4")])
        one = {"wlr-randr": 'DSI-1 "Raspberry Pi"\n  Make: x\n', "xrandr": self.XRANDR, "xfconf-query -c xfwm4": W.Trouble("no such property")}
        self.assertEqual([name for name, _ in self.xfce(one, WAYLAND_DISPLAY="wayland-0")], [f"DSI-1/workspace{n}" for n in range(4)])
        with self.assertRaises(W.Trouble) as caught:
            self.xfce({"xrandr": W.Trouble("The program xrandr is missing.")})
        self.assertIn("xrandr", str(caught.exception))

    def test_xfce_keeps_the_entries_of_other_monitors_in_step(self):
        known = {"xfconf-query -c xfce4-desktop -l": "".join(f"/backdrop/screen0/monitor{e}\n" for e in (
            "0/image-path", "VGA-1/workspace0/last-image", "VGA-1/workspace0/image-style", "HDMI-1/workspace0/last-image")) + "/last/window\n",
            "xfconf-query -c xfwm4 -p /general/workspace_count": "1"}
        self.assertEqual([name for name, _ in self.xfce({**known, "xrandr": self.XRANDR})], ["HDMI-1/workspace0", "desk/workspace0", "VGA-1/workspace0"])
        self.assertEqual([name for name, _ in self.xfce({**known, "xrandr": W.Trouble("missing")})], ["HDMI-1/workspace0", "VGA-1/workspace0"])
        there = {"xfconf-query -c xfce4-desktop -p /backdrop/screen0/monitorHDMI-1/workspace0/last-image": W.OURS + "/deck/07 Dunes.png\n"}
        desk = FakeDesk({"xfdesktop": ["xfdesktop"]}, {**known, "xrandr": self.XRANDR, **there}, DISPLAY=":0")
        self.assertEqual(W.current(self.config, desk).title, "Dunes")

    def test_an_unknown_desktop_is_told_in_one_sentence_and_the_choice_is_kept(self):
        with self.assertRaises(W.Trouble) as caught:
            self.put(FakeDesk({"deskthing": ["deskthing"]}, XDG_CURRENT_DESKTOP="Deskthing", DISPLAY=":0"), name="3")
        self.assertIn("Deskthing", str(caught.exception))
        self.assertEqual(Config()["wallpaper.file"], "Orion/03 Mark.png")

    def test_strange_names_reach_the_desktop_as_a_plain_one(self):
        for name in STRANGE:
            path, desk = paint(f"{FOLDER}/{name}"), FakeDesk(**PI)
            self.put(desk, name=path)
            given = W.ini_get(PLACE + "desktop-items-0.conf", "*", "wallpaper")
            self.assertTrue(os.path.samefile(given, path), name)
            self.assertTrue(given == path or given.startswith(ROOT + "/.state/orion/wallpaper/") and given.isascii(), given)
            self.assertEqual(given == path, name in ("بحر العرب.png", "-rf.png", " space .png", "\u202egnp.exe.png"), name)
            self.assertEqual(W.current(Config(), desk).path, path)
        self.assertLessEqual(len(os.listdir(ROOT + "/.state/orion/wallpaper")), 2)

    def test_what_desktops_cannot_show_is_given_as_a_copy(self):
        side = Image.new("RGB", (300, 200), "#234")
        exif = side.getexif()
        exif[0x0112] = 6
        side.save(FOLDER + "/phone.jpg", exif=exif)
        paint(FOLDER + "/web.png", (300, 200), kind="WEBP")  # it only says that it is a PNG
        paint(FOLDER + "/plain.jpg", (300, 200))
        with open(FOLDER + "/drawing.svg", "w", encoding="ascii") as f:
            f.write('<svg xmlns="http://www.w3.org/2000/svg" width="50" height="30"><rect width="50" height="30" fill="#345"/></svg>')
        sizes = {}
        for name in ("phone.jpg", "web.png", "plain.jpg", "drawing.svg"):
            given = W.presentable(f"{FOLDER}/{name}")
            with Image.open(given) as picture:
                sizes[name] = picture.size, picture.format, given == f"{FOLDER}/{name}"
        self.assertEqual(sizes["phone.jpg"], ((200, 300), "JPEG", False))
        self.assertEqual(sizes["web.png"], ((300, 200), "JPEG", False))
        self.assertEqual(sizes["plain.jpg"], ((300, 200), "JPEG", True))
        self.assertGreaterEqual(sizes["drawing.svg"][0][1], 2160)
        self.assertEqual(W.decode(FOLDER + "/drawing.svg", 50, 30)[2], b"\x33\x44\x55" * 1500)
        for name, content in (("broken.png", b"\x89PNG\r\n\x1a\nnothing"), ("empty.jpg", b""), ("text.webp", b"hello")):
            with open(f"{FOLDER}/{name}", "wb") as f:
                f.write(content)
            with self.assertRaises(W.Trouble):
                W.presentable(f"{FOLDER}/{name}")


class Fetching(Case):
    """A bare repository beside a partial, sparse clone, as it is on a machine with Orion."""

    @classmethod
    def setUpClass(cls):
        source, cls.server, cls.clone = ROOT + "/source", ROOT + "/server.git", ROOT + "/clone"
        os.makedirs(source + "/wallpapers/4K")
        shutil.copytree(W.OURS + "/deck", source + "/wallpapers/deck")
        shutil.copy(W.OURS + "/index.json", source + "/wallpapers/")
        noise = random.Random(1)
        cls.sizes = {}
        for name in ("01 Bow.png", "02 Origin.png", "05 Arabic.png"):
            with open(f"{source}/wallpapers/4K/{name}", "wb") as f:
                f.write(b"\x89PNG\r\n\x1a\n" + noise.randbytes(2_500_000))
        for command in (("init", "-q", source), ("-C", source, "add", "."), ("-C", source, "commit", "-qm", "x"), ("clone", "-q", "--bare", source, cls.server),
                        ("-C", cls.server, "config", "uploadpack.allowFilter", "true"), ("-C", cls.server, "config", "uploadpack.allowAnySHA1InWant", "true"),
                        ("clone", "-q", "--filter=blob:none", "--sparse", "--no-checkout", "file://" + cls.server, cls.clone),
                        ("-C", cls.clone, "sparse-checkout", "set", "wallpapers/deck"), ("-C", cls.clone, "checkout", "-q")):
            subprocess.run(["git", *command], check=True)
        cls.before = W.HOME, W.OURS
        W.HOME, W.OURS = cls.clone, cls.clone + "/wallpapers"

    @classmethod
    def tearDownClass(cls):
        W.HOME, W.OURS = cls.before

    def setUp(self):
        super().setUp()
        self.git("remote", "set-url", "origin", "file://" + self.server)
        subprocess.run(["git", "-C", self.clone, "config", "--unset", "remote.origin.uploadpack"], check=False)
        self.bow = W.find("Bow", self.config)

    def git(self, *words):
        return subprocess.run(["git", "-C", self.clone, *words], check=True, capture_output=True, text=True).stdout

    def slow(self):
        """A line that brings half a megabyte in a second."""
        with open(ROOT + "/slow", "w", encoding="ascii") as f:
            f.write('#!/bin/sh\ngit-upload-pack "$@" | python3 -c "\nimport sys, time\nwhile True:\n    part = sys.stdin.buffer.read1(25000)\n    if not part:\n        break\n'
                    '    sys.stdout.buffer.write(part)\n    sys.stdout.buffer.flush()\n    time.sleep(.05)\n"\n')
        os.chmod(ROOT + "/slow", 0o755)
        self.git("config", "remote.origin.uploadpack", ROOT + "/slow")

    def left(self):
        return [name for name in os.listdir(FOLDER + "/Orion") if name.startswith(".")]

    def trouble(self, picture=None):
        with self.assertRaises(W.Trouble) as caught:
            W.fetch(picture or self.bow, self.config)
        self.assertEqual(self.left() if os.path.isdir(FOLDER + "/Orion") else [], [])
        return str(caught.exception)

    def test_one_picture_comes_and_git_keeps_nothing(self):
        objects = self.git("count-objects", "-v")
        seen = []
        path = W.fetch(self.bow, self.config, lambda done, total: seen.append((done, total)))
        self.assertEqual(path, FOLDER + "/Orion/01 Bow.png")
        with open(path, "rb") as a, open(ROOT + "/source/wallpapers/4K/01 Bow.png", "rb") as b:
            self.assertEqual(a.read(), b.read())
        self.assertEqual((seen[0][0], seen[-1][0] == seen[-1][1], self.left(), self.git("count-objects", "-v")), (0, True, [], objects))
        self.assertEqual(W.find("Bow", self.config).big, path)
        self.assertEqual(W.fetch(self.bow, self.config), path)
        self.assertEqual(self.git("status", "--porcelain", "wallpapers"), "")

    def test_progress_and_stop(self):
        self.slow()
        seen, stop = [], threading.Event()

        def progress(done, _total):
            seen.append(done)
            if done > 1_000_000:
                stop.set()
        begin = time.monotonic()
        with self.assertRaises(W.Stopped):
            W.fetch(self.bow, self.config, progress, stop)
        self.assertGreater(len(seen), 8)
        self.assertEqual(seen, sorted(seen))
        self.assertLess(time.monotonic() - begin, 5)
        self.assertEqual((self.left(), W.find("Bow", self.config).big), ([], ""))
        time.sleep(.3)
        self.assertEqual(subprocess.run(["pgrep", "-f", ROOT + "/slow"], capture_output=True).stdout, b"")

    def test_no_such_picture(self):
        self.assertEqual(self.trouble(W.find("Sword", self.config)), "The repository has no 4K version of Sword.")

    def test_no_network_and_a_refused_sign_in(self):
        self.git("remote", "set-url", "origin", "http://nohost.invalid/x.git")
        self.assertEqual(self.trouble(), "There is no connection to the internet.")

        class Door(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(401)
                self.send_header("WWW-Authenticate", 'Basic realm="x"')
                self.end_headers()

            def log_message(self, *_):
                pass
        server = http.server.HTTPServer(("127.0.0.1", 0), Door)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.git("remote", "set-url", "origin", f"http://127.0.0.1:{server.server_port}/x.git")
        self.assertIn("did not accept the sign-in", self.trouble())
        server.shutdown()
        server.server_close()
        self.assertIn("no connection", self.trouble())
        self.git("remote", "set-url", "origin", "file://" + ROOT + "/gone.git")
        self.assertIn("cannot be found", self.trouble())

    def test_no_copy_made_with_git(self):
        home, W.HOME = W.HOME, ROOT
        try:
            self.assertIn("was not made with git", self.trouble())
        finally:
            W.HOME = home

    def test_a_folder_that_cannot_be_written(self):
        W._write(FOLDER + "/Orion", "a file is in the way")
        self.assertIn("Nothing can be written", self.trouble_only())
        real, os.statvfs = os.statvfs, lambda _path: os.statvfs_result((4096, 4096, 100, 100, 100, 0, 0, 0, 0, 255))
        try:
            os.unlink(FOLDER + "/Orion")
            self.assertIn("nearly full", self.trouble())
        finally:
            os.statvfs = real

    def trouble_only(self):
        with self.assertRaises(W.Trouble) as caught:
            W.fetch(self.bow, self.config)
        return str(caught.exception)

    def test_the_small_pictures_were_linked_into_the_folder(self):
        os.symlink(self.clone + "/wallpapers/deck", FOLDER + "/Orion")
        W.fetch(self.bow, self.config)
        self.assertFalse(os.path.islink(FOLDER + "/Orion"))
        self.assertEqual(self.git("status", "--porcelain", "wallpapers"), "")

    def test_two_at_the_same_time(self):
        self.slow()
        results = []
        jobs = [threading.Thread(target=lambda: results.append(W.fetch(W.find("Bow", self.config), self.config))) for _ in range(2)]
        for job in jobs:
            job.start()
        for job in jobs:
            job.join(30)
        self.assertEqual((results, self.left()), ([FOLDER + "/Orion/01 Bow.png"] * 2, []))

    def test_half_a_picture_after_a_power_cut_goes_away(self):
        os.makedirs(FOLDER + "/Orion/.orion-fetch.old/objects")
        os.makedirs(ROOT + "/precious", exist_ok=True)
        os.symlink(ROOT + "/precious", FOLDER + "/Orion/.orion-fetch.link")
        W.fetch(self.bow, self.config)
        self.assertEqual((self.left(), os.path.isdir(ROOT + "/precious")), ([".orion-fetch.link"], True))

    def test_the_command(self):
        os.makedirs(self.clone + "/shell", exist_ok=True)
        if not os.path.exists(self.clone + "/shell/orion_shell"):
            shutil.copytree(SHELL + "/orion_shell", self.clone + "/shell/orion_shell", ignore=shutil.ignore_patterns("__pycache__"))

        def orion(*words):
            env = {name: value for name, value in os.environ.items() if name not in ("DISPLAY", "WAYLAND_DISPLAY")}
            done = subprocess.run([sys.executable, "-m", "orion_shell.wallpapers", *words], cwd=self.clone + "/shell", env=env, capture_output=True, text=True)
            return done.returncode, done.stdout + done.stderr
        code, said = orion("fetch", "bow", "2")
        self.assertEqual((code, said.splitlines()[1:]), (0, ["1 of 2  Bow", "2 of 2  Origin"]))
        self.assertEqual(orion("fetch", "1"), (0, "They are here already.\n"))
        code, said = orion("fetch")
        self.assertEqual((code, said.splitlines()[-1]), (1, "The repository has no 4K version of Mark."))
        self.assertIn("01  Bow         4K\n", orion("list")[1])
        self.assertEqual(orion("folder"), (0, FOLDER + "\n"))
        self.assertEqual(orion("use", "8k")[0], 1)
        self.assertEqual(orion("nonsense")[0], 2)


class Adding(Case):
    def test_copies_once_and_never_over_another_one(self):
        one, two = paint(ROOT + "/Pictures/a/sea.png"), paint(ROOT + "/Pictures/b/sea.png", colour="#fff")
        self.assertEqual(W.add([one], self.config), (["sea.png"], 0))
        self.assertEqual(W.add([one, two], self.config), (["sea.png", "sea (2).png"], 0))
        self.assertEqual(W.add([FOLDER + "/sea.png"], self.config), (["sea.png"], 0))
        self.assertEqual(sorted(os.listdir(FOLDER)), ["sea (2).png", "sea.png"])

    def test_what_is_no_picture_stays_out(self):
        W._write(ROOT + "/Pictures/notes.txt", "hello")
        W._write(ROOT + "/Pictures/fake.png", "hello")
        shutil.copy(paint(ROOT + "/Pictures/x.png"), ROOT + "/Pictures/download")
        names, refused = W.add([ROOT + "/Pictures/" + name for name in ("notes.txt", "fake.png", "gone.png", "download")], self.config)
        self.assertEqual((names, refused), (["download.png"], 3))

    def test_a_folder_and_strange_names(self):
        for name in STRANGE:
            paint(f"{ROOT}/Pictures/new/{name}")
        names, refused = W.add([ROOT + "/Pictures/new"], self.config)
        self.assertEqual((set(names), refused), (set(STRANGE), 0))

    def test_a_folder_that_cannot_be_written(self):
        W._write(ROOT + "/Pictures/file", "")
        self.config.set("wallpaper.folder", ROOT + "/Pictures/file/inside")
        with self.assertRaises(W.Trouble):
            W.add([paint(ROOT + "/Pictures/x.png")], self.config)


class Changing(Case):
    def setUp(self):
        super().setUp()
        self.noon = time.mktime((2026, 5, 4, 12, 0, 0, 0, 0, -1))

    def due(self, every, changed, now, start=False):
        self.config.set("wallpaper.change", every)
        W.remember(changed=int(changed))
        return W.due(self.config, start, now)

    def test_hours_and_days(self):
        noon, hour = self.noon, 3600
        for every, passed, result in (("hourly", 3599, None), ("hourly", 3601, "random"), ("daily", 5 * hour, None), ("daily", 13 * hour, "random"),
                                      ("daily", 11 * hour, None), ("never", 99 * hour, None), ("login", 99 * hour, None)):
            self.assertEqual(self.due(every, noon, noon + passed), result, (every, passed))
        self.assertIsNone(self.due("daily", noon + 11.5 * hour, noon + 13 * hour))
        self.assertIsNone(self.due("hourly", noon + 900 * hour, noon))
        self.assertEqual(W.due(self.config, False, noon + 3601), "random")

    def test_at_login_but_not_after_a_crash_of_the_shell(self):
        os.environ["WAYLAND_DISPLAY"] = "wayland-test"
        try:
            W._write(ROOT + "/wayland-test", "")
            self.assertEqual(self.due("login", 0, self.noon, True), "random")
            self.assertIsNone(self.due("login", 0, self.noon, True))
            os.unlink(ROOT + "/wayland-test")
            W._write(ROOT + "/wayland-test", "")
            self.assertEqual(self.due("login", 0, self.noon, True), "random")
        finally:
            del os.environ["WAYLAND_DISPLAY"]

    def test_no_picture_comes_twice_before_all_were_there(self):
        desk, seen = FakeDesk(**PI), []
        real, W.Desk = W.Desk, lambda: desk
        try:
            for _ in range(32):
                picture = W.surprise(Config())
                W.show(picture, Config(), desk)
                seen.append(picture.number)
            self.assertEqual(sorted(seen), list(range(1, 33)))
            self.assertNotEqual(W.surprise(Config()).number, seen[-1])
            last = W.show(W.find("Sail", Config()), Config(), desk) and W.step(Config())
            self.assertEqual((last.title, W.step(Config(), 2).title), ("Dome", "Bow"))
        finally:
            W.Desk = real

    def test_tick_does_nothing_when_nothing_is_due(self):
        begin = time.monotonic()
        self.assertIsNone(W.tick(self.config))
        self.assertLess(time.monotonic() - begin, .05)


class Small(Case):
    def helper(self, *jobs):
        command, env = W.program("serve")
        helper = subprocess.Popen(command, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        for job in jobs:
            helper.stdin.write(json.dumps(job).encode() + b"\n")
        helper.stdin.close()
        answers = []
        for _ in jobs:
            head = json.loads(helper.stdout.readline())
            answers.append((tuple(head["size"]), helper.stdout.read(head["bytes"])))
        helper.stdout.close()
        helper.wait(10)
        return answers

    def test_exact_size_upright_and_from_the_middle(self):
        picture = Image.new("RGB", (400, 100), "#000")
        picture.paste("#f00", (150, 0, 250, 100))
        picture.save(FOLDER + "/wide.png")
        exif = picture.getexif()
        exif[0x0112] = 8
        picture.save(FOLDER + "/side.jpg", exif=exif, quality=95)
        for name, size in (("wide.png", (400, 100)), ("side.jpg", (100, 400))):
            wide, high, data, real = W.decode(f"{FOLDER}/{name}", 50, 30)
            self.assertEqual((wide, high, len(data), real), (50, 30, 4500, size))
            self.assertGreater(data[(15 * 50 + 25) * 3], 200)
        Image.new("RGBA", (30, 30), (0, 0, 0, 0)).save(FOLDER + "/nothing.png")
        self.assertEqual(W.decode(FOLDER + "/nothing.png", 10, 6)[2][:3], b"\x09\x09\x0b")

    def test_strange_broken_and_giant_files(self):
        jobs = []
        for name in STRANGE:
            jobs.append((paint(f"{FOLDER}/{name}"), (64, 40)))
        Image.new("L", (12000, 9000), 90).save(FOLDER + "/giant.jpg", quality=60)
        jobs.append((FOLDER + "/giant.jpg", (12000, 9000)))
        jobs.append((paint(FOLDER + "/line.png", (5000, 1)), (5000, 1)))
        for name, content in (("broken.png", b"\x89PNG\r\n\x1a\nnothing"), ("empty.jpg", b""), ("text.gif", b"hello")):
            with open(f"{FOLDER}/{name}", "wb") as f:
                f.write(content)
            jobs.append((f"{FOLDER}/{name}", (0, 0)))
        jobs.append((FOLDER + "/gone.png", (0, 0)))
        jobs.append((paint(FOLDER + "/last.png"), (64, 40)))
        jobs = [({"path": path, "stamp": W._stamp(path), "wide": 120, "high": 72}, size) for path, size in jobs]
        for (job, size), (told, data) in zip(jobs, self.helper(*[job for job, _ in jobs])):
            self.assertEqual((told, len(data)), (size, 120 * 72 * 4 if size[0] else 0), job["path"])

    def test_the_second_time_it_comes_from_the_disk(self):
        with open(paint(FOLDER + "/a.png", (900, 500)), "rb") as f:
            self.assertTrue(f.read())
        job = {"path": FOLDER + "/a.png", "stamp": [1, 2], "wide": 120, "high": 72}
        first = self.helper(job)
        self.assertEqual(len(os.listdir(ROOT + "/.cache/orion/thumbs")), 1)
        os.unlink(FOLDER + "/a.png")
        second = self.helper(job)
        self.assertEqual((second[0][0], len(second[0][1])), (first[0][0], len(first[0][1])))
        self.assertEqual(self.helper({**job, "stamp": [1, 3]})[0][0], (0, 0))

    def test_old_ones_go(self):
        place = ROOT + "/.cache/thumbs"
        for n in range(40):
            W._write(f"{place}/{n:02d}", "")
            os.utime(f"{place}/{n:02d}", (n, n))
        W._prune(place, 30)
        self.assertEqual(sorted(os.listdir(place))[0], "20")


if __name__ == "__main__":
    unittest.main(warnings="error")
