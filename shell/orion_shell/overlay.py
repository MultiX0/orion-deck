"""The small pill that shows the volume or the brightness for a moment when their keys are pressed.

    overlay = Overlay(core)
    overlay.key("volume", "up")                            # or "down", "mute"; "brightness": "up", "down"
    python3 -m orion_shell.overlay [volume | brightness] [up | down | mute]

One window that is kept and shown again. It takes neither clicks nor the keyboard.
"""
import sys

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

from . import gtk_cairo, tokens as T, ui  # noqa: E402
from .popup import Popup  # noqa: E402
from .system import Timer, shared  # noqa: E402

WIDTH, HEIGHT, STEP, STAYS = 240, 44, 5, 1.4  # pixels, percent for one press, seconds


class Overlay:
    PARTS = {"volume": "audio", "brightness": "brightness"}

    def __init__(self, core):
        self.core, self.card, self.what, self.known, self.ended = core, None, "volume", set(), None
        self.timer = Timer(self.close)

    @property
    def is_open(self):
        return bool(self.card and self.card.is_open)

    @property
    def part(self):
        return getattr(shared, self.PARTS[self.what])

    def key(self, what, way):
        """A key was pressed: change it by one step and show it."""
        if what not in self.PARTS or way not in ("up", "down", "mute"):
            return
        part = getattr(shared, self.PARTS[what])
        if what not in self.known:
            self.known.add(what)
            part.connect(lambda: self.is_open and what == self.what and self._show())
            if not part.available:
                GLib.timeout_add(600, lambda: self.key(what, way) and False)
                return
        if way == "mute":
            shared.audio.mute()
        else:
            part.step(STEP if way == "up" else -STEP)
        self.what = what
        self.open()

    def open(self):
        quick = getattr(self.core, "parts", {}).get("quick")
        if quick and quick.is_open:
            return
        if not self.card:
            self._build()
        self._show()
        if not self.is_open:
            place = self.core.anchor("quick")
            area = place["monitor"].get_geometry()
            self.bar.value = self.level
            self.card.open(edge="bottom", along=area.width / 2, gap=place["gap"] if place["edge"] == "bottom" else 32, monitor=place["monitor"])
        self.timer.set(STAYS)

    def close(self):
        self.timer.stop()
        if self.card:
            self.card.close()

    def toggle(self):
        self.close() if self.is_open else self.open()

    def changed(self, names):
        """Another size of everything: the pill is made anew the next time."""
        if "look.size" in names and self.card:
            self.timer.stop()
            self.card.window.destroy()
            self.card = None

    def _build(self):
        def px(size):
            return round(size * self.core.config["look.size"] / 100)
        self.card = Popup("orion-overlay", px(WIDTH), keyboard=False, radius=px(HEIGHT) // 2, padding=0, on_close=self._gone, catch=False)
        self.sign, self.words = ui.Sign("volume-up", px(18)), ui.label("")
        self.number = ui.label("", "mono", align=1)
        self.number.set_width_chars(3)
        self.level, self.quiet = 0, False
        self.track = ui.picture(self._paint, -1, px(HEIGHT))
        self.bar = ui.Motion(self.track, lambda _value: self.track.queue_draw())
        line = ui.box(False, 14, self.sign)
        line.set_margin_start(px(18))
        line.set_margin_end(px(18))
        line.pack_start(self.track, True, True, 0)
        line.pack_start(self.words, True, True, 0)
        line.pack_end(self.number, False, False, 0)
        line.set_size_request(-1, px(HEIGHT))
        self.card.content.pack_start(line, False, False, 0)
        line.show_all()
        gtk_cairo.set_input_region(self.card.window, [])

    def _show(self):
        part = self.part
        self.sign.show_sign(part.sign if part.available or self.what == "brightness" else "volume-mute", T.TEXT if part.available else T.MUTED)
        for widget in (self.track, self.number):
            widget.set_visible(part.available)
        self.words.set_visible(not part.available)
        if not part.available:
            return self.words.set_text(part.words)
        self.level, self.quiet = part.state["volume" if self.what == "volume" else "level"], bool(part.state.get("muted"))
        self.number.set_text(str(self.level))
        self.bar.to(self.level, 120)
        self.track.queue_draw()

    def _paint(self, cr, w, h):
        middle = h / 2
        ui.rounded(cr, 0, middle - 2, w, 4, 2)
        cr.set_source_rgba(1, 1, 1, .10)
        cr.fill()
        if self.bar.value > 0:
            ui.rounded(cr, 0, middle - 2, max(4, w * self.bar.value / 100), 4, 2)
            cr.set_source_rgba(*T.rgba(T.DIM if self.quiet else T.ACCENT))
            cr.fill()

    def _gone(self):
        if self.ended:
            self.ended()


def main():
    from .core import Core
    overlay = Overlay(Core())
    overlay.ended = Gtk.main_quit
    what, way = (sys.argv[1:] + ["volume", "up"][len(sys.argv) - 1:])[:2]
    overlay.key(what, way)
    Gtk.main()


if __name__ == "__main__":
    main()
