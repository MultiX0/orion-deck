"""The page Start screen: what is seen before the desktop. It belongs to the whole machine, so lib/root/orion-root does the
work and asks for the password. Its state is read without one."""
import json
import os
import subprocess

from gi.repository import GdkPixbuf, Gio, GLib, Gtk

from .. import gtk_cairo, rootcall, tokens as T, ui
from ..core import HOME
from . import Page, gate, words

TITLE = "Start screen"
SIGN = "power"
ABOUT = "This is for the whole machine, so a change asks for your password."
NAMES = ()
WORDS = {
    "Start screen": "boot splash plymouth star picture while starting",
    "Login screen": "greeter lightdm sign in password user",
    "Login picture": "background wallpaper photo",
    "Coloured square at power-on": "rainbow boot firmware",
    "Text console": "tty terminal colours ctrl alt f1",
}
WAVES, NOW = os.path.join(HOME, "system", "greeter", "login-default.png"), "/usr/share/orion/login.png"
WHY = {"boot": "Change the start screen", "login": "Change the login screen", "rainbow": "Change what is seen at power-on",
       "console": "Change the text console", "login-picture": "Change the login picture"}
NOTES = {
    "boot": "The star, while it starts",
    "login": "Seen whenever you sign in",
    "rainbow": "The Raspberry Pi shows it for a moment before anything else",
    "console": "The dark colours and the star, on the screens at Ctrl+Alt+F1 to F6",
}
OTHERWISE = {
    ("boot", "hidden"): "It is on, but the splash screen is switched off in the Control Centre of Raspberry Pi OS.",
    ("boot", "not here"): "This system starts without a picture.",
    ("login", "not here"): "This system has a login screen of another kind.",
    ("rainbow", "not here"): "Only a Raspberry Pi has one.",
}
BUSY = "Working on it. This can take a minute."


def boot_picture(cr, w, h):
    """The first screen, drawn like the theme in system/plymouth/orion."""
    gate(cr, 0, 0, w, h, 11)
    cr.clip()
    cr.set_source_rgb(*T.rgb(T.BG))
    cr.paint()
    size = h * .2
    ui.star(cr, w / 2, h / 2, size, glow=1.0)
    wide, y = round(size * 1.44), round(h / 2 + size * 1.3)
    for part, alpha in ((1, .12), (.62, .85)):
        cr.rectangle(round((w - wide) / 2), y, wide * part, 1)
        cr.set_source_rgba(1, 1, 1, alpha)
        cr.fill()


class LoginPicture:
    """The login screen of now, or how it would be: its picture with the card in the middle."""

    def __init__(self, area):
        self.area, self.surface = area, None

    def load(self):
        for path in (NOW, WAVES):
            try:
                self.surface = gtk_cairo.pixbuf_surface(GdkPixbuf.Pixbuf.new_from_file_at_scale(path, 640, -1, True))
                break
            except GLib.Error:
                continue
        self.area.queue_draw()

    def paint(self, cr, w, h):
        gate(cr, 0, 0, w, h, 11)
        cr.clip()
        cr.set_source_rgb(*T.rgb(T.BG))
        cr.paint()
        if self.surface:
            size = max(w / self.surface.get_width(), h / self.surface.get_height())
            cr.save()
            cr.translate((w - self.surface.get_width() * size) / 2, (h - self.surface.get_height() * size) / 2)
            cr.scale(size, size)
            cr.set_source_surface(self.surface, 0, 0)
            cr.paint()
            cr.restore()
        k = h / 480
        left, top = w / 2 - 192 * k, 136 * k

        def field(x, y, wide, high, colour, edge, r=9):
            ui.rounded(cr, round(left + x * k) + .5, round(top + y * k) + .5, round(wide * k), round(high * k), r * k)
            cr.set_source_rgb(*T.rgb(colour))
            cr.fill_preserve()
            cr.set_source_rgba(*edge)
            cr.set_line_width(1)
            cr.stroke()
        field(0, 0, 384, 208, T.CARD, (1, 1, 1, .12), 14)
        ui.star(cr, left + 65 * k, top + 69 * k, 64 * k)
        field(123, 23, 236, 40, T.RAISED, (1, 1, 1, .12))
        field(123, 75, 236, 40, T.BG2, (160 / 255, 210 / 255, 230 / 255, .60))
        field(23, 137, 165, 50, T.RAISED, (1, 1, 1, .12))
        field(196, 137, 165, 50, "#1c2226", (160 / 255, 210 / 255, 230 / 255, .30))
        cr.set_source_rgba(1, 1, 1, .62)
        cr.rectangle(round(left + 138 * k), round(top + 42 * k), round(26 * k), 1.5)
        for n in range(6):
            cr.new_sub_path()
            cr.arc(left + (141 + n * 13) * k, top + 96 * k, max(1, 3.2 * k), 0, 6.3)
        for middle, wide in ((105, 62), (278, 38)):
            cr.rectangle(round(left + (middle - wide / 2) * k), round(top + 161 * k), round(wide * k), 1.5)
        cr.fill()


class Start(Page):
    PARTS = ("boot", "login", "rainbow", "console")

    def __init__(self, core):
        super().__init__(core)
        self.state, self.busy, self.lines, self.switches = {}, None, {}, {}
        self._door()
        shots = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, homogeneous=True, column_spacing=14, row_spacing=14,
                            max_children_per_line=2, min_children_per_line=1)
        login = ui.picture(lambda cr, w, h: self.login.paint(cr, w, h), 240, 178)
        self.login = LoginPicture(login)
        for part, title, picture in (("boot", "Start screen", ui.picture(boot_picture, 240, 178)), ("login", "Login screen", login)):
            line = self._line(part, title)
            card = ui.box(True, 0, picture, line, cls="card")
            shots.add(card)
        for child in shots.get_children():
            child.set_can_focus(False)
        self.add(shots)
        self.picture = self.action("Login picture", "Choose", self.ask)
        self.waves = ui.button("Back to the waves", "flat quiet", on_click=lambda: self.change("login-picture", "default"))
        self.waves.set_valign(Gtk.Align.CENTER)
        self.waves.set_no_show_all(True)
        self.waves.get_child().show_all()
        self.picture.pack_end(self.waves, False, False, 0)
        self.section("Also before the desktop", ui.card(self.picture, self._line("rainbow", "Coloured square at power-on"),
                                                        self._line("console", "Text console")))
        self.watcher = Gio.File.new_for_path(rootcall.HELPER).monitor_file(Gio.FileMonitorFlags.NONE, None)
        self.watcher.connect("changed", lambda *_: self.read())
        self.connect("destroy", lambda *_: self.watcher.cancel())
        self.login.load()
        self.show_state()
        self.read()

    def _door(self):
        """While the part with the rights is missing: one sentence, and the way to get it."""
        self.sentence = ui.label("", wrap=True, width=56)
        self.setup = ui.button("Set it up", "primary", on_click=self.set_up)
        self.setup.set_valign(Gtk.Align.CENTER)
        line = ui.box(False, 16, cls="row")
        line.pack_start(self.sentence, True, True, 0)
        line.pack_end(self.setup, False, False, 0)
        self.door = ui.card(line)
        self.door.set_margin_bottom(14)
        self.door.set_no_show_all(True)
        line.show_all()
        self.add(self.door)

    def _line(self, part, title):
        switch = self.switches[part] = ui.switch(False, lambda on: self.change(part, "on" if on else "off"))
        line = self.lines[part] = self.row(title, switch, " ")
        line.words = line.get_child().get_children()[0].get_children()[1]
        if part in ("boot", "login"):
            line.words.set_max_width_chars(24)
        return line

    # the state

    def read(self):
        """Ask the helper, beside the window: it is a program of its own."""
        def work():
            if not os.access(rootcall.HELPER, os.X_OK):
                return None
            try:
                said = subprocess.run([rootcall.HELPER, "status"], stdin=subprocess.DEVNULL, capture_output=True, timeout=60, check=False)
                state = json.loads(said.stdout)
            except (OSError, ValueError, subprocess.SubprocessError):
                state = {}
            return state if isinstance(state, dict) else {}

        def arrived(state):
            self.state = state
            self.show_state()
        self.beside(work, arrived)

    def show_state(self, trouble=None):
        """trouble: {part: sentence} for a change that did not work."""
        state, trouble = self.state or {}, trouble or {}
        missing = self.state is None
        self.door.set_visible(missing)
        if missing and not self.busy:
            self.sentence.set_text("Orion does not look after the start of this machine yet.")
        self.setup.set_sensitive(not self.busy)
        for part, switch in self.switches.items():
            now = state.get(part, "off")
            if self.busy != part:
                switch.show_value(now in ("on", "hidden"))
            self.lines[part].set_sensitive(part in state and now != "not here" and not self.busy)
            note = OTHERWISE.get((part, now), NOTES[part])
            self.lines[part].words.set_text(BUSY if self.busy == part else trouble.get(part) or note)
        own = os.path.exists(NOW) and not same(NOW, WAVES)
        self.picture.set_sensitive(state.get("login") == "on" and not self.busy)
        self.picture.say("One moment." if self.busy == "login-picture" else trouble.get("login-picture") or
                         ("A picture of yours" if own else "The dark waves of Orion"))
        self.waves.set_visible(own)

    # changes

    def change(self, part, how, data=None):
        if self.busy:
            return
        self.busy = part
        self.show_state()
        action = (part,) if data is not None else (part, how)

        def done(worked, text):
            if self.gone:
                return
            self.busy = None
            self.login.load()
            self.show_state(None if worked else {part: text})
            if worked:
                self.read()
        rootcall.run(*action, why=WHY[part], data=data, done=done)

    def set_up(self):
        self.busy = "door"
        self.sentence.set_text("Setting it up. This can take a minute.")

        def ended(worked, lines):
            self.busy = None
            if self.gone:
                return
            self.show_state()
            self.read()
            if not worked:
                self.sentence.set_text("That did not work. " + (lines[-1].removeprefix("orion: ") if lines else ""))
        if not self.core.orion("boot", "on", done=ended):
            ended(False, ["The command orion is not on this system."])
        else:
            self.show_state()

    def ask(self):
        """Choose a picture for the login screen."""
        dialog = Gtk.FileChooserNative.new("Login picture", self.get_toplevel(), Gtk.FileChooserAction.OPEN, "Choose", "Cancel")
        pictures = Gtk.FileFilter()
        pictures.set_name("Pictures")
        pictures.add_mime_type("image/*")
        dialog.add_filter(pictures)
        folder = os.path.dirname(self.core.config["wallpaper.file"]) or GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_PICTURES)
        if folder and os.path.isdir(folder):
            dialog.set_current_folder(folder)

        def answered(_dialog, answer):
            path = dialog.get_filename()
            dialog.destroy()
            self.dialog = None
            if answer == Gtk.ResponseType.ACCEPT and path:
                self.take(path)
        dialog.connect("response", answered)
        self.dialog = dialog
        dialog.show()

    def take(self, path):
        """The login screen wants at most 2560x1600; 1920 pixels are enough for it and quick to draw."""
        def work():
            try:
                _, wide, high = GdkPixbuf.Pixbuf.get_file_info(path)
                picture = GdkPixbuf.Pixbuf.new_from_file_at_scale(path, min(wide, 1920), min(high, 1200), True)
                worked, data = picture.save_to_bufferv("png", [], [])
            except (GLib.Error, TypeError):
                return None
            return bytes(data) if worked else None

        def ready(data):
            if data:
                self.change("login-picture", None, data)
            else:
                self.show_state({"login-picture": "This file is no picture."})
        self.beside(work, ready)


def same(one, other):
    try:
        with open(one, "rb") as a, open(other, "rb") as b:
            return os.fstat(a.fileno()).st_size == os.fstat(b.fileno()).st_size and a.read() == b.read()
    except OSError:
        return False


def build(core):
    return Start(core)
