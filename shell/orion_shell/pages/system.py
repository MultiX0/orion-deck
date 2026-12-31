"""The page System: which version this is, what a newer one brings, what is set up, and the ways to repair Orion or to take it off."""
import math
import os
import shutil
import subprocess
import sys
import time

from gi.repository import Gio, GLib, Gtk

from .. import __version__, tokens as T, ui
from ..core import HOME, STATE
from . import Page, depth, inside

TITLE = "System"
SIGN = "gear"
NAMES = ()
WORDS = {
    "Version": "update upgrade new news changes",
    "Repair": "fix broken reset restore files",
    "Go back": "previous earlier version undo update downgrade",
    "Folder": "files place repository",
    "Read me": "help manual documentation guide",
    "Parts": "modules pieces what is installed set up list",
    "Take Orion off": "uninstall remove delete old desktop",
}
MANY = 8
INSTALLER = os.path.join(HOME, "install.sh")
PARTS = "What Orion is made of, and what of it is set up here"


def read(path, default=""):
    try:
        with open(path, encoding="utf-8", errors="replace") as file:
            return file.read().strip("\0\n ")
    except OSError:
        return default


def human(amount):
    """Bytes as people say them: 512 MB, 7.9 GB."""
    amount /= 1 << 20
    return "%d MB" % amount if amount < 1000 else "%.1f GB" % (amount / 1024)


def machine():
    name = read("/proc/device-tree/model") or read("/sys/devices/virtual/dmi/id/product_name")
    return name.split(" Rev ")[0]


def release():
    lines = dict(line.split("=", 1) for line in read("/etc/os-release").splitlines() if "=" in line)
    return {name: value.strip('"') for name, value in lines.items()}


def memory():
    """(used, all) in bytes."""
    lines = dict(line.split(":", 1) for line in read("/proc/meminfo").splitlines() if ":" in line)
    amount = {name: int(value.split()[0]) << 10 for name, value in lines.items()}
    return amount.get("MemTotal", 0) - amount.get("MemAvailable", 0), amount.get("MemTotal", 0)


def facts():
    """[(name, value)] as the greeting in the terminal shows them."""
    system, (used, whole), disk = release(), memory(), shutil.disk_usage("/")
    minutes = int(float(read("/proc/uptime", "0").split()[0]) // 60)
    days, hours = minutes // 1440, minutes // 60 % 24
    lines = [("system", " ".join(filter(None, (system.get("NAME"), system.get("VERSION_ID"), system.get("VERSION_CODENAME"))))),
             ("machine", machine()), ("kernel", os.uname().release),
             ("desktop", (os.environ.get("XDG_CURRENT_DESKTOP") or "").split(":")[0]),
             ("memory", "%s of %s" % (human(used), human(whole))), ("disk", "%s of %s" % (human(disk.used), human(disk.total))),
             ("uptime", ("%d d " % days if days else "") + ("%d h " % hours if days or hours else "") + "%d min" % (minutes % 60))]
    return [(name, value) for name, value in lines if value]


def one_line(core):
    """The machine in one line."""
    system, area = release(), core.monitor().get_geometry()
    scale = core.monitor().get_scale_factor()
    return "   ".join(filter(None, (
        machine(), " ".join(filter(None, (system.get("NAME", "").replace(" GNU/Linux", ""), system.get("VERSION_ID")))),
        "Linux " + os.uname().release.split("-")[0], "%d GB" % math.ceil(memory()[1] / (1 << 30)),
        "%dx%d" % (area.width * scale, area.height * scale))))


def git(*words, wait=20):
    """What git says about this copy of Orion, or None. Never asks for a name or a password."""
    env = {**os.environ, "LC_ALL": "C", "GIT_OPTIONAL_LOCKS": "0", "GIT_TERMINAL_PROMPT": "0", "GIT_SSH_COMMAND": "ssh -oBatchMode=yes"}
    result = subprocess.run(["git", "-C", HOME, "-c", "http.lowSpeedLimit=1000", "-c", "http.lowSpeedTime=20", *words], env=env,
                            stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace", timeout=wait, check=False)
    if result.returncode:
        raise OSError(result.stderr.strip())
    return result.stdout.strip()


def day(date):
    """2026-12-24 -> 24 December 2026"""
    try:
        return time.strftime("%-d %B %Y", time.strptime(date, "%Y-%m-%d"))
    except ValueError:
        return date


def reason(trouble):
    """One sentence for what git or the network said."""
    for sign, words in (("resolve host", "There is no connection to GitHub."), ("connect", "There is no connection to GitHub."),
                        ("unreachable", "There is no connection to GitHub."), ("Username", "GitHub asks for a sign-in. The address may have changed."),
                        ("Authentication", "GitHub asks for a sign-in. The address may have changed."),
                        ("not found", "GitHub does not show this repository to this account."),
                        ("timed out", "GitHub did not answer in time."), ("too slow", "GitHub did not answer in time.")):
        if sign in trouble:
            return words
    return "The newest version could not be looked up."


def parts():
    """[(name, what it does, is it set up)] as the installer tells it, so a new part is in the list by itself. Or one sentence."""
    asked = subprocess.run(["bash", INSTALLER, "--dry-run", "--list"], env={**os.environ, "O_WAIT": "20"}, stdin=subprocess.DEVNULL,
                           capture_output=True, text=True, errors="replace", timeout=40, check=False)
    if asked.returncode:
        return (asked.stderr.strip().splitlines() or [""])[-1]
    chosen = [line for line in read(os.path.join(os.path.dirname(STATE), "choices")).splitlines() if line.startswith("parts=")]
    here = chosen[-1][6:].split() if chosen else []
    return [(name, words, name in here) for name, words in (line.split(None, 1) for line in asked.stdout.splitlines() if len(line.split()) > 1)]


class Fold(Gtk.Revealer):
    """Slides open below a line of a card, and the page goes along until all of it is in sight."""

    def __init__(self, content):
        super().__init__(transition_type=Gtk.RevealerTransitionType.SLIDE_DOWN)
        self.add(content)
        self.follows = False
        self.connect("size-allocate", self._along)

    def open(self, show=True):
        self.follows = show
        self.set_transition_duration(0 if ui.Motion.reduced else T.MEDIUM)
        self.set_reveal_child(show)

    def _along(self, _self, area):
        if self.follows:
            self.follows = not self.get_child_revealed()
            scroller = self.get_ancestor(Gtk.ScrolledWindow)
            way, top = scroller.get_vadjustment(), depth(self, scroller)
            way.set_value(max(way.get_value(), min(top - 72, top + area.height + 20 - way.get_page_size())))


class System(Page):
    def __init__(self, core):
        super().__init__(core)
        self.busy = self.asking = False
        self.clone, self.fresh = None, []
        self._version()
        self.repair = self.action("Repair", "Repair", self.mend, "Sets every file of Orion as it was, also those you changed")
        self.back = self.action("Go back", "Go back", self.earlier, "To the version before the last update")
        self.section("Care", ui.card(self.repair, self.back))
        self._files()
        self._farewell()
        line = fact(one_line(core))
        line.set_margin_top(20)
        self.add(line)
        self.beside(self._look, self._seen)

    # the version

    def _version(self):
        self.number = "Version " + (read(os.path.join(HOME, "VERSION")) or __version__)
        self.words = ui.label(self.number, "muted", wrap=True, width=52)
        self.look = ui.button("Look for updates", on_click=self.ask)
        self.look.set_valign(Gtk.Align.CENTER)
        middle = ui.box(True, 3, ui.label("Orion", "headline"), self.words)
        middle.set_valign(Gtk.Align.CENTER)
        top = ui.box(False, 16, cls="row")
        top.pack_start(ui.star_mark(40), False, False, 4)
        top.pack_start(middle, True, True, 0)
        top.pack_end(self.look, False, False, 0)
        top.set_size_request(-1, 76)
        self.news = ui.box(True, 5, cls="row")
        self.slide = Fold(self.news)
        card = ui.card(top, self.slide)
        self.rows["Version"] = card
        self.add(card)

    @staticmethod
    def _look():
        """(short name, date, is there an earlier version) of a clone, or None."""
        if not os.path.exists(os.path.join(HOME, ".git")) or not shutil.which("git"):
            return None
        try:
            name, date = git("log", "-1", "--format=%h %cs").split()
        except (OSError, ValueError, subprocess.SubprocessError):
            return None
        try:
            return name, date, bool(git("rev-parse", "-q", "--verify", "refs/orion/previous"))
        except (OSError, subprocess.SubprocessError):
            return name, date, False

    def _seen(self, clone):
        self.clone = clone
        if not self.busy:
            self._buttons(True)
        if not (clone and clone[2]):
            self.back.say("There is no earlier version on this computer.")
        self.look.set_visible(bool(clone))
        self.words.set_text("%s, %s, %s" % (self.number, day(clone[1]), clone[0]) if clone else
                            self.number + ". It was not fetched with git, so it cannot look for updates by itself.")

    def ask(self):
        self.look.set_sensitive(False)
        self.words.set_text("Looking for a newer version.")

        def work():
            try:
                try:
                    branch = git("symbolic-ref", "-q", "--short", "refs/remotes/origin/HEAD")
                except OSError:
                    branch = "origin/main"
                git("fetch", "-q", "--no-tags", "origin", "+refs/heads/%s:refs/remotes/%s" % (branch.removeprefix("origin/"), branch), wait=90)
                return git("log", "--no-merges", "--format=%s", "HEAD..refs/remotes/" + branch).splitlines(), \
                    git("log", "-1", "--format=%cs", "refs/remotes/" + branch)
            except subprocess.TimeoutExpired:
                return "timed out"
            except (OSError, subprocess.SubprocessError) as trouble:
                return str(trouble)
        self.beside(work, self._answer)

    def _answer(self, answer):
        self.look.set_sensitive(True)
        if isinstance(answer, str):
            self.words.set_text(reason(answer))
            return
        self.fresh, date = answer
        if not self.fresh:
            self.words.set_text("This is the newest version, from %s." % day(date))
            return
        self.words.set_text("There is a newer version, from %s." % day(date))
        self.look.hide()
        for child in self.news.get_children():
            child.destroy()
        for words in self.fresh[:MANY]:
            line = ui.box(False, 10, ui.picture(point, 6, 20))
            line.pack_start(ui.label(words[:1].upper() + words[1:], wrap=True, width=64), True, True, 0)
            line.get_children()[0].set_valign(Gtk.Align.START)
            self.news.add(line)
        if len(self.fresh) > MANY:
            more = ui.label("and %d more" % (len(self.fresh) - MANY), "muted")
            more.set_margin_start(16)
            self.news.add(more)
        update = ui.button("Update", "primary", on_click=self.update)
        update.set_halign(Gtk.Align.START)
        update.set_margin_top(8)
        self.news.add(update)
        self.news.show_all()
        self.slide.open()

    def update(self):
        self.slide.open(False)
        self.look.show()
        self.work("update", self.words.set_text, "Getting the new version. You can go on working.", self._again)

    # the other works

    def work(self, word, say, words, done):
        """Run `orion word`; only one at a time."""
        if self.busy:
            return
        self.busy = True
        self._buttons(False)
        say(words)

        def ended(worked, lines):
            self.busy = False
            if self.gone:
                return
            self._buttons(True)
            if worked:
                done()
            else:
                last = next((line.removeprefix("orion: ") for line in reversed(lines) if not line.startswith("The log")), "")
                say("That did not work. " + last)
        if not self.core.orion(*word.split(), done=ended):
            ended(False, ["The command orion is not on this system."])

    def _buttons(self, usable):
        for button in self.look, self.repair.button, self.leave.button:
            button.set_sensitive(usable)
        self.back.button.set_sensitive(usable and bool(self.clone and self.clone[2]))

    def mend(self):
        self.work("repair", self.repair.say, "Working on it.", lambda: self.repair.say("Every file is in place again."))

    def earlier(self):
        self.work("back", self.back.say, "Going back.", self._again)

    def _again(self):
        """The files below this window are new ones: it starts again with them."""
        self.core.flush()
        os.execv(sys.executable, [sys.executable, "-m", "orion_shell.settings", "system"])

    def show_file(self, path):
        try:
            Gio.AppInfo.launch_default_for_uri(GLib.filename_to_uri(path), None)
        except GLib.Error:
            self.core.run("xdg-open", path)

    # what is here

    def _files(self):
        folder = self.action("Folder", "Open", lambda: self.show_file(HOME), short(HOME))
        guide = self.action("Read me", "Open", lambda: self.show_file(os.path.join(HOME, "README.md")), "What Orion does, and every command")
        self.parts = self.action("Parts", "Show", self.show_parts, PARTS)
        self.table = Gtk.Grid(column_spacing=12, row_spacing=8, margin_bottom=8)
        self.hint = ui.label("", "muted", wrap=True, width=80)
        self.below = Fold(ui.box(True, 4, self.table, self.hint, fact("bash " + short(INSTALLER)), cls="row"))
        self.section("Files", ui.card(folder, guide, self.parts, self.below))

    def show_parts(self):
        if self.below.get_reveal_child():
            self._unfold(False)
        elif not self.asking:
            self.asking = True
            self.beside(parts, self._list)

    def _unfold(self, show):
        inside(self.parts.button, Gtk.Label)[0].set_text("Hide" if show else "Show")
        self.below.open(show)

    def _list(self, found):
        self.asking = False
        if not isinstance(found, list):
            self.parts.say("The list could not be read. " + (found or ""))
            return
        self.parts.say(PARTS)
        for child in self.table.get_children():
            child.destroy()
        for n, (name, words, here) in enumerate(found):
            dot, title, about = ui.picture(point, 6, 20), ui.label(name[:1].upper() + name[1:]), ui.label(words, "muted", wrap=True, width=70)
            dot.set_valign(Gtk.Align.START)
            for part in title, about:
                part.set_valign(Gtk.Align.BASELINE)
            title.set_opacity(1 if here else .62)
            dot.set_opacity(here)
            for column, part in enumerate((dot, title, about)):
                self.table.attach(part, column, n, 1, 1)
        self.hint.set_text("A dot marks what is set up. For another choice, in a terminal:" if any(here for _, _, here in found) else
                           "Nothing is set up yet. To do that, in a terminal:")
        self.below.show_all()
        self._unfold(True)

    # taking Orion off

    def _farewell(self):
        self.leave = self.action("Take Orion off", "Take it off", self.question, "The desktop becomes what it was before")
        words = ui.label("Take Orion off this computer? The look, the dock and everything it opens go, and the old desktop comes back. "
                         "Your own files, programs and pictures stay.", wrap=True, width=66)
        yes = ui.button("Take Orion off", "danger", on_click=self.go)
        no = ui.button("Keep it", "primary", on_click=lambda: self.question(False))
        self.keep = no
        self.sure = Fold(ui.box(True, 12, words, ui.box(False, 8, no, yes), cls="row"))
        self.section("Remove", ui.card(self.leave, self.sure))

    def question(self, show=True):
        self.sure.open(show)
        self.leave.button.set_sensitive(not show)
        (self.keep if show else self.leave.button).grab_focus()

    def go(self):
        self.sure.open(False)
        self.work("uninstall --yes", self.leave.say, "Putting everything back as it was.", self.farewell)

    def farewell(self):
        """The last picture. The folder with these files is gone by now, so nothing may be loaded any more."""
        window = self.get_toplevel()
        for child in window.get_children():
            child.destroy()
        words = ui.box(True, 14, ui.star_mark(44), ui.label("Orion is off.", "title", align=.5),
                       ui.label("Sign out and in again to see the old desktop everywhere.", "muted", align=.5), ui.button("Close", on_click=window.destroy))
        words.get_children()[-1].set_halign(Gtk.Align.CENTER)
        words.set_valign(Gtk.Align.CENTER)
        words.set_halign(Gtk.Align.CENTER)
        words.show_all()
        window.add(words)


def fact(words):
    """A quiet line that can be marked and copied."""
    line = ui.label(words, "mono", wrap=True, width=90)
    line.set_selectable(True)
    line.set_can_focus(False)
    return line


def point(cr, _w, h):
    cr.arc(3, h / 2, 1.8, 0, 6.3)
    cr.set_source_rgb(*T.rgb(T.ACCENT))
    cr.fill()


def short(path):
    home = os.path.expanduser("~")
    return "~" + path[len(home):] if path.startswith(home + os.sep) else path


def build(core):
    return System(core)
