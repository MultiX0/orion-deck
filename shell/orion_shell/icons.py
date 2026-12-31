"""Pictures of programs for the dock and the launcher, sharp at every scale and kept once drawn.

Icons of the Orion theme are used as they are. The logo of another program is drawn a little smaller on an empty Orion
tile, so that a row of programs looks like one family.

    icons = Icons()
    icons.app(app, 48, scale)                  # app: Gio.AppInfo or None; a cairo surface of 48 x 48
    icons.app(None, 48, scale, app_id="mpv")   # a window whose program is not known
    icons.named("user-trash", 48, scale)
"""
import math

import cairo
from gi.repository import GLib, Gtk

from . import gtk_cairo, ui

LOGO = .62
GENERAL = "application-x-executable"


class Icons:
    def __init__(self):
        self.theme = Gtk.IconTheme.get_default()
        self.theme.connect("changed", lambda *_: self.kept.clear())
        self.kept = {}

    def app(self, app, size, scale=1, app_id="", frame=True):
        key = (app.get_id() if app else app_id), size, scale, frame
        if key not in self.kept:
            self.kept[key] = self._draw(self._find(app, app_id), size, scale, frame)
        return self.kept[key]

    def named(self, name, size, scale=1, frame=False):
        key = name, size, scale, frame
        if key not in self.kept:
            self.kept[key] = self._draw((name,), size, scale, frame)
        return self.kept[key]

    @staticmethod
    def _find(app, app_id):
        """Where the picture may come from, best first."""
        gicon = app.get_icon() if app else None
        low = app_id.lower()
        return ([gicon] if gicon else []) + [n for n in (app_id, low, low.rsplit(".", 1)[-1]) if n]

    def _look(self, wanted, size, scale):
        if isinstance(wanted, str):
            return self.theme.lookup_icon_for_scale(wanted, size, scale, Gtk.IconLookupFlags.FORCE_SIZE)
        return self.theme.lookup_by_gicon_for_scale(wanted, size, scale, Gtk.IconLookupFlags.FORCE_SIZE)

    def _load(self, wanted, size, scale):
        """(surface, is it one of ours) or None. A broken picture counts as missing."""
        info = self._look(wanted, size, scale)
        if info is None:
            return None
        try:
            surface = gtk_cairo.pixbuf_surface(info.load_icon(), scale)
        except GLib.Error:
            return None
        return surface, "icons/Orion/" in (info.get_filename() or "")

    def _draw(self, sources, size, scale, frame):
        for wanted in (*sources, GENERAL, "image-missing"):
            found = self._load(wanted, size, scale)
            if not found:
                continue
            if found[1] or not frame:
                return found[0]
            return self._framed(wanted, size, scale)
        return ui.sign_surface("question-lg", size, scale)

    def _framed(self, wanted, size, scale):
        tile = self._load("orion-tile", size, scale)
        inner = max(8, round(size * LOGO / 2) * 2) if tile else size
        logo = self._load(wanted, inner, scale)
        if not tile or not logo:
            return logo[0] if logo else ui.sign_surface("window", size, scale)
        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, size * scale, size * scale)
        surface.set_device_scale(scale, scale)
        cr = cairo.Context(surface)
        cr.set_source_surface(tile[0], 0, 0)
        cr.paint()
        wide, high = (n / scale for n in (logo[0].get_width(), logo[0].get_height()))
        cr.set_source_surface(logo[0], math.floor((size - wide) / 2 * scale) / scale, math.floor((size - high) / 2 * scale) / scale)
        cr.paint()
        return surface
