#!/usr/bin/env python3
"""The wallpaper chooser on a screen, with a desktop that only writes down what it is told. The home folder is a new one.
Needs a display (Wayland or X11)."""
import gc
import os
import random
import shutil
import sys
import tempfile
import threading
import time
import unittest
import weakref

ROOT = os.path.realpath(tempfile.mkdtemp(prefix="orion-test-"))
os.environ.update(HOME=ROOT, XDG_CONFIG_HOME=ROOT + "/.config", XDG_STATE_HOME=ROOT + "/.state", XDG_CACHE_HOME=ROOT + "/.cache",
                  ORION_CONFIG=ROOT + "/.config/orion/orion.json")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "shell"))
import gi  # noqa: E402
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402
from PIL import Image  # noqa: E402
from orion_shell import chooser as C, wallpapers as W  # noqa: E402
from orion_shell.config import SCHEMA, Config  # noqa: E402
from orion_shell.pages import wallpaper as page  # noqa: E402
from orion_shell.settings import Desk as Core  # noqa: E402

FOLDER = ROOT + "/Pictures/Wallpapers"
TOLD = []


class FakeDesk:
    slow = 0

    def show(self, file, mode):
        time.sleep(self.slow)
        TOLD.append((os.path.basename(file), mode))
        return True

    def now(self):
        return None

    def way(self):
        return None


W.Desk = FakeDesk


def tearDownModule():
    shutil.rmtree(ROOT)


def wait(test, seconds=8):
    """Let the window work until test() is true."""
    end = time.monotonic() + seconds
    while not test() and time.monotonic() < end:
        Gtk.main_iteration_do(False) or time.sleep(.002)
    return bool(test())


def rest(seconds):
    wait(lambda: False, seconds)


def paint(name, size=(320, 200), colour="#456"):
    os.makedirs(os.path.dirname(f"{FOLDER}/{name}"), exist_ok=True)
    Image.new("RGB", size, colour).save(f"{FOLDER}/{name}", "PNG")


def memory():
    with open("/proc/self/smaps_rollup", encoding="ascii") as f:
        return next(int(line.split()[1]) for line in f if line.startswith("Pss:")) / 1024


def helpers():
    """Processes that this one has started and that still run."""
    found = []
    for pid in filter(str.isdigit, os.listdir("/proc")):
        try:
            with open(f"/proc/{pid}/stat", encoding="utf-8") as f:
                rest_ = f.read().rsplit(")", 1)[1].split()
            if int(rest_[1]) == os.getpid():
                found.append(pid)
        except OSError:
            pass
    return found


class Case(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.core = Core()

    def setUp(self):
        for part in ("/Pictures", "/.config/orion", "/.state"):
            shutil.rmtree(ROOT + part, ignore_errors=True)
        os.makedirs(FOLDER)
        self.core.config.load()
        TOLD.clear()
        FakeDesk.slow = 0
        self.fetch = W.fetch
        self.decided = 0
        self.windows = []

    def tearDown(self):
        W.fetch = self.fetch
        for window in self.windows:
            window.destroy()
        self.room = self.window = None
        rest(.05)

    def kept(self):
        self.decided += 1

    def open(self, wide=1000, high=700):
        window = Gtk.Window(title="test")
        window.get_style_context().add_class("orion")
        window.set_default_size(wide, high)
        self.room = C.Chooser(self.core, "Wallpaper", 24, self.kept)
        window.add(self.room)
        window.show()
        self.windows.append(window)
        self.window = window
        self.assertTrue(wait(lambda: len(self.room.orion.items) == 32 and self.room.orion.get_allocated_width() > 100))
        return self.room

    def find(self, name):
        for grid in (self.room.orion, self.room.yours):
            i = grid.index(name)
            if i is not None:
                return grid, i
        raise AssertionError(name)

    def click(self, name):
        grid, i = self.find(name)
        self.room.pick(grid.items[i])

    def key(self, grid, key):
        event = Gdk.Event.new(Gdk.EventType.KEY_PRESS)
        event.keyval, event.window = key, grid.get_window()
        return grid._key(grid, event)

    def now(self):
        return Config()["wallpaper.file"]


class Places(Case):
    def test_columns(self):
        for width, columns in ((300, 1), (500, 2), (548, 2), (608, 2), (752, 2), (992, 3), (1312, 4), (1872, 5), (3792, 5)):
            found, wide, high, height = C.plan(width, 32, 30)
            self.assertEqual(found, columns, width)
            self.assertLessEqual(width - (columns * wide + (columns - 1) * C.GAP), columns)
            self.assertEqual(high, round(wide * .6))
            self.assertEqual(height, -(-32 // columns) * (high + 30 + C.BELOW) - C.BELOW)
        self.assertEqual(C.plan(992, 0, 30)[3], 0)

    def test_every_place_is_found_again_and_the_edges_are_exact(self):
        grid = self.open().orion
        for wide in (1000, 800, 560, 1290):
            self.window.resize(wide, 600)
            wait(lambda: grid.get_allocated_width() == wide - 48, 2)
            width = grid.get_allocated_width()
            for i in range(32):
                x, y = grid.place(i)
                self.assertEqual({grid.at(x, y), grid.at(x + grid.wide - 1, y + grid.high + grid.line - 1), grid.at(x + 9, y + 9)}, {i})
                self.assertNotEqual(grid.at(x + grid.wide + 5, y), i)
            self.assertEqual((grid.place(0)[0], grid.place(grid.columns - 1)[0] + grid.wide), (0, width))
            self.assertIsNone(grid.at(5, grid.high + grid.line + 2))


class Choosing(Case):
    def test_show_back_and_keep(self):
        room = self.open()
        self.assertEqual((room.now.title, room.pill.get_reveal_child()), ("Bow", False))
        self.click("Orion/05 Arabic.png")
        self.assertTrue(wait(lambda: TOLD == [("05 Arabic.png", "fill")]))
        self.assertEqual((room.words.get_text(), room.back.get_child().get_children()[0].get_text()), ("Arabic is on your desktop", "Back to Bow"))
        self.assertTrue(room.pill.get_reveal_child() and room.back.get_visible() and room.keeper.get_visible() and not room.close.get_visible())
        room.go_back()
        self.assertTrue(wait(lambda: len(TOLD) == 2 and self.now() == "Orion/01 Bow.png"))
        self.assertFalse(room.pill.get_reveal_child())
        self.click("Orion/06 Sword.png")
        wait(lambda: len(TOLD) == 3)
        self.assertEqual(self.decided, 0)
        self.click("Orion/06 Sword.png")
        self.assertEqual((self.decided, room.before.title, room.pill.get_reveal_child()), (1, "Sword", False))
        self.assertEqual(self.now(), "Orion/06 Sword.png")

    def test_a_click_on_the_picture_of_now_does_not_close_the_window(self):
        self.open()
        self.click("Orion/01 Bow.png")
        rest(.1)
        self.assertEqual(self.decided, 0)

    def test_of_many_fast_clicks_the_last_one_counts(self):
        FakeDesk.slow = .03
        room = self.open()
        names = [picture.name for picture in room.orion.items]
        for n in range(200):
            self.click(names[(n * 7) % 31 + 1])
            Gtk.main_iteration_do(False)
        last = names[(199 * 7) % 31 + 1]
        self.assertTrue(wait(lambda: not room.desk.thread and not room.desk.next))
        self.assertEqual((TOLD[-1][0], self.now(), room.now.name), (os.path.basename(last), last, last))
        self.assertLess(len(TOLD), 60)

    def test_closing_at_once_after_a_click(self):
        FakeDesk.slow = .2
        self.open()
        for name in ("Orion/02 Origin.png", "Orion/03 Mark.png", "Orion/04 Letters.png"):
            self.click(name)
        self.room.let_go()
        self.window.destroy()
        self.assertEqual((TOLD[-1][0], self.now()), ("04 Letters.png", "Orion/04 Letters.png"))

    def test_a_desktop_that_refuses(self):
        real = FakeDesk.show

        def refuse(_self, _file, _mode):
            raise W.Trouble("The desktop did not answer.")
        FakeDesk.show = refuse
        try:
            room = self.open()
            self.click("Orion/02 Origin.png")
            self.assertTrue(wait(lambda: room.trouble == "The desktop did not answer."))
            self.assertTrue(room.close.get_visible() and room.pill.get_reveal_child())
            room._hush()
            self.assertEqual(room.trouble, "")
        finally:
            FakeDesk.show = real

    def test_a_slow_desktop_and_one_that_waits_for_the_login(self):
        real = FakeDesk.show
        FakeDesk.show = lambda _self, file, _mode: time.sleep(1.2) or TOLD.append(file) or False
        try:
            room = self.open()
            self.click("Orion/02 Origin.png")
            self.assertEqual(room.words.get_text(), "Origin is on your desktop")
            self.assertTrue(wait(lambda: room.words.get_text() == "Origin is being prepared"))
            self.assertTrue(wait(lambda: room.words.get_text() == "Origin appears with the next login"))
            self.assertTrue(room.back.get_visible() and room.keeper.get_visible())
        finally:
            FakeDesk.show = real

    def test_the_way_it_fills_the_screen(self):
        room = self.open()
        room.options.choose("wallpaper.mode", "center")
        self.assertTrue(wait(lambda: TOLD == [("01 Bow.png", "center")]))
        self.assertTrue(room.options.back.get_sensitive())
        room.options.reset()
        self.assertTrue(wait(lambda: TOLD[-1] == ("01 Bow.png", "fill")))
        self.assertFalse(room.options.back.get_sensitive())
        for name in ("wallpaper.mode", "wallpaper.change", "wallpaper.folder"):
            self.assertEqual(Config()[name], SCHEMA[name].default)

    def test_changed_by_the_command(self):
        room = self.open()
        Config().update({"wallpaper.file": "Orion/09 Shutter.png", "wallpaper.set": "4k", "wallpaper.mode": "tile", "wallpaper.change": "daily"})
        self.core.config.load()
        room.changed({"wallpaper.file", "wallpaper.set", "wallpaper.mode", "wallpaper.change"})
        self.assertTrue(wait(lambda: room.now.title == "Shutter"))
        self.assertEqual(TOLD, [])

    def test_keys(self):
        paint("a.png")
        paint("b.png")
        room = self.open()
        wait(lambda: len(room.yours.items) == 3)
        room.orion.grab_focus()
        grid = room.orion
        for key, place in ((Gdk.KEY_Right, 1), (Gdk.KEY_Down, 4), (Gdk.KEY_Left, 3), (Gdk.KEY_Up, 0), (Gdk.KEY_Left, 0), (Gdk.KEY_End, 31), (Gdk.KEY_Home, 0)):
            self.assertTrue(self.key(grid, key))
            self.assertEqual(grid.cursor, place)
        self.assertFalse(self.key(grid, Gdk.KEY_Up))
        self.assertFalse(self.key(grid, Gdk.KEY_a))
        self.key(grid, Gdk.KEY_End)
        self.key(grid, Gdk.KEY_Down)
        self.assertEqual(room.yours.cursor, 1)
        self.key(room.yours, Gdk.KEY_Return)
        self.assertTrue(wait(lambda: self.now() == room.yours.items[1].name))
        self.key(room.yours, Gdk.KEY_Up)
        self.assertEqual(grid.cursor, 31)


class Folder(Case):
    def test_files_come_and_go_while_it_is_open(self):
        room = self.open()
        self.assertTrue(room.hint.get_visible())
        room._filter("yours")
        paint("sea.png")
        self.assertTrue(wait(lambda: len(room.yours.items) == 2))
        self.assertFalse(room.hint.get_visible())
        paint("trips/deep/sand.png")
        self.assertTrue(wait(lambda: room.yours.index("trips/deep/sand.png") == 1))
        self.assertTrue(wait(lambda: room.thumbs.size(room.yours.items[1]) == (320, 200)))
        paint("trips/deep/more.png")
        self.assertTrue(wait(lambda: len(room.yours.items) == 4))
        shutil.rmtree(FOLDER)
        self.assertTrue(wait(lambda: len(room.yours.items) == 1))
        paint("back.png")
        room.load()
        self.assertTrue(wait(lambda: len(room.yours.items) == 2))

    def test_a_broken_file(self):
        with open(FOLDER + "/broken.png", "wb") as f:
            f.write(b"\x89PNG\r\n\x1a\nnothing")
        room = self.open()
        room._filter("yours")
        broken = room.yours.items[1]
        self.assertTrue(wait(lambda: room.thumbs.broken(broken)))
        self.click("broken.png")
        self.assertEqual((room.trouble, room.now.title), ("broken cannot be read as a picture.", "Bow"))
        paint("broken.png")
        self.assertTrue(wait(lambda: room.yours.items[1].stamp != broken.stamp and room.thumbs.size(room.yours.items[1]) == (320, 200)))

    def test_adding(self):
        room = self.open()
        Image.new("RGB", (30, 20)).save(ROOT + "/new one.png")
        with open(ROOT + "/notes.txt", "w", encoding="ascii") as f:
            f.write("hello")
        room.add_files([ROOT + "/new one.png", ROOT + "/notes.txt"])
        self.assertTrue(wait(lambda: room.yours.index("new one.png") == 1))
        self.assertEqual(room.words.get_text(), "One picture added. One file is no picture.")
        self.assertTrue(wait(lambda: room.yours.cursor == 1))
        room._above(True)
        self.assertEqual((room.words.get_text(), room.close.get_visible()), ("Let go to add", False))
        room._above(False)
        room.add_files([ROOT + "/notes.txt"])
        self.assertTrue(wait(lambda: room.trouble == "One file is no picture."))

    def test_throwing_away_the_picture_of_now(self):
        paint("sea.png")
        room = self.open()
        wait(lambda: len(room.yours.items) == 2)
        self.click("sea.png")
        wait(lambda: TOLD)
        picture, thrown = room.yours.items[1], []

        class File:
            def __init__(self, path):
                self.path = path

            def trash(self, _cancel):
                thrown.append(self.path)
                os.unlink(self.path)
        real, C.Gio.File.new_for_path = C.Gio.File.new_for_path, File
        try:
            room.throw_away(picture)
        finally:
            C.Gio.File.new_for_path = real
        self.assertEqual(thrown, [FOLDER + "/sea.png"])
        self.assertTrue(wait(lambda: self.now() == "Orion/01 Bow.png" and len(room.yours.items) == 1))

    def test_thousands_of_pictures(self):
        paint("0.png")
        for n in range(1, 4000):
            os.link(FOLDER + "/0.png", f"{FOLDER}/{n}.png")
        begin = time.monotonic()
        room = self.open()
        self.assertTrue(wait(lambda: len(room.yours.items) == 4001))
        self.assertLess(time.monotonic() - begin, 3)
        room._filter("yours")
        rest(.2)
        before = memory()
        for part in range(40):
            room.way.set_value(room.way.get_upper() * part / 40)
            rest(.02)
        self.assertTrue(wait(lambda: not room.thumbs.queue and not room.thumbs.making, 20))
        self.assertLessEqual(len(room.thumbs.kept), room.thumbs.KEEP)
        self.assertLess(memory() - before, 60)


class Sizes(Case):
    """4K with a made-up line: fetch() waits for this test."""

    def setUp(self):
        super().setUp()
        self.asked, self.go = [], threading.Event()
        self.answer = None

        def fetch(picture, config, progress, stop):
            file = FOLDER + "/" + picture.name
            if os.path.exists(file):
                picture.big = file
                return
            self.asked.append(picture.name)
            progress(picture.size // 2, picture.size)
            while not self.go.wait(.01):
                if stop.is_set():
                    raise W.Stopped
            if self.answer:
                raise W.Trouble(self.answer)
            os.makedirs(FOLDER + "/Orion", exist_ok=True)
            with open(file, "wb") as f:
                f.truncate(picture.size)
            picture.big = file
        W.fetch = fetch

        def small_copy(path):
            return path
        self.presentable, W.presentable = W.presentable, small_copy

    def tearDown(self):
        self.go.set()
        W.presentable = self.presentable
        super().tearDown()

    def test_the_small_one_first_then_the_big_one(self):
        room = self.open()
        room._size("4k")
        self.assertTrue(wait(lambda: room.fetching and TOLD == [("01 Bow.png", "fill")]))
        self.assertEqual((round(room.part(room.now), 3), room.mark(room.now)[0], room.mark(room.orion.items[1])), (.5, "50 %", ("", "cloud")))
        self.assertTrue(wait(lambda: room.count.get_text() == "4K  4.0 of 8.1 MB"))
        self.assertEqual((room.words.get_text(), room.stop.get_visible()), ("Bow in 4K", True))
        self.go.set()
        self.assertTrue(wait(lambda: len(TOLD) == 2 and room.now.big))
        self.assertEqual((room.mark(room.now), self.asked), (("4K", ""), ["Orion/01 Bow.png"]))
        self.assertIn("Get the others in 4K", room.more.get_child().get_children()[1].get_text())
        room._size("deck")
        self.assertFalse(room.more.get_visible())

    def test_another_choice_gives_up_the_first_one(self):
        room = self.open()
        room._size("4k")
        wait(lambda: room.fetching)
        self.click("Orion/07 Dunes.png")
        self.assertTrue(wait(lambda: self.asked == ["Orion/01 Bow.png", "Orion/07 Dunes.png"]))
        self.go.set()
        self.assertTrue(wait(lambda: not room.fetching and room.now.big and not room.orion.items[0].big))

    def test_stop_and_trouble(self):
        room = self.open()
        room._size("4k")
        wait(lambda: room.fetching)
        room._halt()
        self.assertTrue(wait(lambda: not room.fetching))
        rest(.1)
        self.assertEqual((len(self.asked), room.trouble), (1, ""))
        self.answer = "There is no connection to the internet."
        self.go.set()
        self.click("Orion/02 Origin.png")
        self.assertTrue(wait(lambda: room.trouble == "Origin stays in 800\u00d7480 for now. " + self.answer))
        self.assertEqual((room.now.title, room.back.get_visible()), ("Origin", True))
        FakeDesk.slow = .3
        self.click("Orion/03 Mark.png")
        self.assertTrue(wait(lambda: len(self.asked) == 3 and not room.fetching and not room.desk.thread))
        rest(.1)
        self.assertEqual((room.trouble, TOLD[-1][0]), ("Mark stays in 800\u00d7480 for now. " + self.answer, "03 Mark.png"))

    def test_get_all_and_stop(self):
        room = self.open()
        room._size("4k")
        wait(lambda: room.fetching)
        self.assertIn("Get all in 4K, 260 MB", room.more.get_child().get_children()[1].get_text())
        room._all()
        self.assertIn("0 of 32", room.more_words.get_text())
        self.go.set()
        self.assertTrue(wait(lambda: not room.lacking() and not room.all, 20))
        self.assertEqual(sorted(self.asked), [picture.name for picture in room.orion.items])
        self.assertFalse(room.more.get_visible() or room.more_words.get_visible())

    def test_closing_while_it_comes(self):
        started = []
        real, C.subprocess.Popen = C.subprocess.Popen, lambda command, **_: started.append(command[-2:])
        try:
            room = self.open()
            room.thumbs.close()
            room._size("4k")
            wait(lambda: room.fetching)
            room.let_go()
        finally:
            C.subprocess.Popen = real
        self.assertEqual(started, [["set", "Orion/01 Bow.png"]])


class Window(Case):
    def test_the_page_of_the_settings(self):
        self.assertEqual(set(page.NAMES), {name for name in SCHEMA if name.startswith("wallpaper.")})
        self.assertTrue(page.TITLE and page.SIGN and page.WORDS and page.FILLS)
        window = Gtk.Window()
        widget = page.build(self.core)
        window.add(widget)
        window.show()
        self.windows.append(window)
        self.assertTrue(wait(lambda: len(widget.orion.items) == 32))
        widget.keep()

    def test_many_sizes(self):
        room, chance = self.open(), random.Random(3)
        room.toggle.set_active(True)
        for _ in range(60):
            self.window.resize(chance.randint(400, 1400), chance.randint(320, 900))
            rest(.03)
        self.window.resize(480, 400)
        self.assertTrue(wait(lambda: room.bar.get_orientation() == Gtk.Orientation.VERTICAL))
        self.window.resize(1000, 700)
        self.assertTrue(wait(lambda: room.bar.get_orientation() == Gtk.Orientation.HORIZONTAL))

    def test_fifty_times_open_and_closed(self):
        for n in range(6):
            paint(f"{n}.png", (900, 600), f"#{n}{n}5")
        sizes, threads = [], threading.active_count()
        for n in range(50):
            room = self.open()
            wait(lambda: len(room.thumbs.kept) > 3)
            if n % 3 == 0:
                self.click("Orion/03 Mark.png" if n % 2 else "Orion/04 Letters.png")
                room.toggle.set_active(True)
            room.let_go()
            self.windows.pop().destroy()
            rest(.02)
            if n in (9, 49):
                room = self.room = self.window = None
                rest(.5)
                sizes.append(memory())
        self.assertTrue(wait(lambda: threading.active_count() <= threads and not helpers()), (threading.enumerate(), helpers()))
        self.assertLess(sizes[1] - sizes[0], 4, sizes)
        self.assertEqual([thing for thing in gc.get_objects() if isinstance(thing, (C.Chooser, C.Grid, C.Thumbs))], [])

    def test_a_closed_window_ends_in_the_main_thread(self):
        """Python collects in whichever thread is busy, and GTK crashes when its widgets end in another one."""
        ends, over = [], threading.Event()

        def busy():
            while not over.is_set():
                [[n] for n in range(3000)]  # enough new things to make Python collect by itself
                time.sleep(.002)
        threading.Thread(target=busy, daemon=True).start()
        for _ in range(4):
            room = self.open()
            seen = weakref.ref(room.orion, lambda _: ends.append(threading.current_thread()))
            room.let_go()
            self.windows.pop().destroy()
            room = self.room = self.window = None
            wait(lambda: seen() is None, 3)
        over.set()
        self.assertEqual(ends, [threading.main_thread()] * 4)
        self.assertTrue(gc.isenabled())


if __name__ == "__main__":
    if not Gtk.init_check(None)[0]:
        sys.exit("a display is needed")
    unittest.main(warnings="error")
