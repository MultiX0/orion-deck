"""The page Power: the power bank and the speed of the processor. Both belong to the whole machine, so lib/root/orion-root does
the work and asks for the password. How the power bank is doing comes from system/powerbank."""
import json
import os
import subprocess

from gi.repository import GLib, Gtk

from .. import rootcall, ui
from ..core import HOME
from . import Page

TITLE = "Power"
SIGN = "battery-charging"
ABOUT = "This is for the whole machine, so a change asks for your password."
NAMES = ()
WORDS = {
    "Power bank": "anker 533 battery supply voltage undervoltage low warning lightning usb c",
    "What is left": "battery level percent percentage charge capacity display number",
    "Highest speed": "processor cpu mhz clock frequency arm_freq fast slow",
}
NOW = "/run/orion-powerbank.json"
LOW, HIGH, STEP = 1500, 2400, 100
PAUSE = 2
BUSY = "Working on it. This can take a minute."
BANK = "Asks an Anker 533 for more voltage at every start"
SAID = {
    "asking": "The power bank is being asked.",
    "steady": "It works. %s",
    "silent": "The power bank does not answer. Pull its cable out for ten seconds. It needs one that carries data, and no "
              "second cable in the bank. %s",
    "other": "This is not an Anker 533, so nothing is asked of it. %s",
    "missing": "The data wires are not switched on. Restart the Raspberry Pi.",
    "stopped": "Switched off until the next start, because something went wrong. %s",
}


def left_words(now):
    """What is left in the power bank, as system/powerbank counted it. Nothing when that is not on it."""
    left, word, hours = (now.get(name) for name in ("left", "word", "hours")) if isinstance(now, dict) else (None,) * 3
    if not isinstance(left, int):
        return ""
    said = "about %d %%" % left if word == "about" else "%d %%" % left
    if isinstance(hours, (int, float)) and hours >= 1:
        said += ", enough for about %s" % ("an hour" if hours < 1.5 else "%d hours" % round(hours))
    return said[0].upper() + said[1:] + "."


def bank_words(now):
    """The sentence for what system/powerbank wrote down."""
    if not isinstance(now, dict) or now.get("state") not in SAID:
        return BANK
    volts = now.get("volts")
    said = SAID[now["state"]]
    return (said % ("%.2f V arrive." % volts if volts else "") if "%s" in said else said).strip()


def speed_words(chosen, wanted):
    if wanted != (chosen or HIGH):
        return "Press Use to set %d MHz." % wanted
    if wanted == HIGH:
        return "Full speed. An Anker 533 cannot carry it under full load."
    return "1500 MHz is right for a power bank, 2400 is full speed."


class Energy(Page):
    def __init__(self, core):
        super().__init__(core)
        self.state, self.busy, self.trouble, self.wanted, self.touched = {}, None, {}, HIGH, False
        self.expected = False  # the installer says yes even when one part did not work, so that is looked up
        self._later()
        self.bank = ui.switch(False, lambda on: self.change("powerbank", "on" if on else "off"))
        self.bank_line = self.row("Power bank", self.bank, " ")
        self.bank_words = self.bank_line.get_child().get_children()[0].get_children()[1]
        self.scale = ui.slider(HIGH, LOW, HIGH, self.slide, STEP, 176, lambda mhz: "%d MHz  " % mhz)
        self.scale.connect("scroll-event", lambda *_: self.scale.stop_emission_by_name("scroll-event"))
        self.scale.connect("change-value", self._snap)
        self.use = ui.button("Use", on_click=lambda: self.change("speed", str(self.wanted)))
        self.use.set_valign(Gtk.Align.CENTER)
        self.speed_line = self.row("Highest speed", ui.box(False, 12, self.scale, self.use), " ")
        self.speed_words = self.speed_line.get_children()[0].get_children()[1]
        call = ui.button("Open", on_click=lambda: self.core.run(os.path.join(HOME, "shell", "bin", "orion-do"), "battery"))
        self.left_line = self.row("What is left", call, " ")
        self.left_words = self.left_line.get_children()[0].get_children()[1]
        self.left_line.show_all()
        self.left_line.set_no_show_all(True)
        self.section("Supply", ui.card(self.bank_line, self.left_line))
        self.section("Processor", ui.card(self.speed_line))
        self.timer = GLib.timeout_add_seconds(PAUSE, self._again)
        self.connect("destroy", lambda *_: GLib.source_remove(self.timer))
        self.connect("map", lambda *_: self.read())
        self.show_state()
        self.read()

    def _later(self):
        """Shown while a change waits for the restart."""
        button = ui.button("Restart", "primary", on_click=lambda: self.core.run("systemctl", "reboot"))
        button.set_valign(Gtk.Align.CENTER)
        line = ui.box(False, 16, cls="row")
        line.pack_start(ui.label("The change counts from the next restart on.", wrap=True, width=56), True, True, 0)
        line.pack_end(button, False, False, 0)
        self.door = ui.card(line)
        self.door.set_margin_bottom(14)
        self.door.set_no_show_all(True)
        line.show_all()
        self.add(self.door)

    def _snap(self, scale, _how, to):
        scale.set_value(max(LOW, min(HIGH, round(to / STEP) * STEP)))
        return True

    def slide(self, mhz):
        self.wanted, self.touched = max(LOW, min(HIGH, round(mhz / STEP) * STEP)), True
        self.trouble.pop("speed", None)
        self.show_state()

    # the state

    def _again(self):
        if self.get_mapped() and not self.busy:
            self.show_state()
        return True

    def read(self):
        def work():
            try:
                said = subprocess.run([rootcall.HELPER, "status"], stdin=subprocess.DEVNULL, capture_output=True, timeout=60, check=False)
                state = json.loads(said.stdout)
            except (OSError, ValueError, subprocess.SubprocessError):
                state = {}
            state.setdefault("here", pi5())
            return state

        def arrived(state):
            self.state = state or {}
            if self.expected and self.state.get("powerbank") != "on":
                self.trouble["powerbank"] = "That did not work. The reason is in ~/.local/state/orion/install.log"
            self.expected = False
            if not self.touched:
                self.wanted = self.chosen() or HIGH
                self.scale.show_value(self.wanted)
            self.show_state()
        self.beside(work, arrived)

    def chosen(self):
        speed = self.state.get("speed", "")
        return int(speed) if speed.isdigit() else None

    def show_state(self):
        here, on = self.state.get("here", False), self.state.get("powerbank") == "on"
        only = "Only a Raspberry Pi 5 can do this." if "here" in self.state and not here else ""
        if self.busy != "powerbank":
            self.bank.show_value(on)
        waits = self.state.get("restart") == "needed"
        self.door.set_visible(waits and not self.busy)
        news = read_now() if on else None
        now = BANK if not on else "It begins with the next restart." if waits and not os.path.exists(NOW) else bank_words(news)
        left = left_words(news)
        self.left_line.set_visible(bool(left))
        self.left_words.set_text(left)
        self.bank_words.set_text(BUSY if self.busy == "powerbank" else self.trouble.get("powerbank") or only or now)
        helper = "speed" in self.state
        self.speed_words.set_text("One moment." if self.busy == "speed" else self.trouble.get("speed") or only or
                                  (speed_words(self.chosen(), self.wanted) if helper else "Switch the power bank on first."))
        self.bank_line.set_sensitive(here and not self.busy)
        self.speed_line.set_sensitive(here and helper and not self.busy)
        self.use.set_sensitive(self.wanted != (self.chosen() or HIGH))

    # changes

    def change(self, part, how):
        if self.busy:
            return
        self.busy, self.trouble = part, {}
        self.show_state()

        def done(worked, text):
            if self.gone:
                return
            self.busy = None
            if worked:
                self.touched, self.expected = False, (part, how) == ("powerbank", "on")
            elif text:
                self.trouble[part] = text
            self.show_state()
            self.read()

        def ended(worked, lines):
            done(worked, "That did not work. " + (lines[-1].removeprefix("orion: ") if lines else ""))
        if part == "powerbank" and how == "on":  # the command also brings what is missing
            if not self.core.orion(part, how, done=ended):
                done(False, "The command orion is not on this system.")
        else:
            rootcall.run(part, how, why="Change the speed" if part == "speed" else "Change the power bank", done=done)


def pi5():
    try:
        with open("/proc/device-tree/model", encoding="utf-8", errors="replace") as f:
            return f.read().startswith("Raspberry Pi 5 ")
    except OSError:
        return False


def read_now():
    try:
        with open(NOW, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def build(core):
    return Energy(core)
