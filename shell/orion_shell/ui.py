"""The Orion UI kit: one style sheet, a few widgets, drawing helpers and one kind of motion.

Every window of the shell is built from this file, so that the dock, the launcher and the settings look like one thing.
Own windows carry the class "orion"; the style sheet only touches what is inside of them, whatever GTK theme is active.
"""
import math
import os

import cairo
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk, Pango  # noqa: E402

from . import gtk_cairo, tokens as T  # noqa: E402

STYLE = """
.orion, .orion * { font-family: "%(sans)s", "Inter", "Cantarell", "Noto Sans", sans-serif; font-size: %(px14)s; text-shadow: none; -gtk-icon-shadow: none; }
window.orion, .orion.background { background: %(bg)s; color: %(text)s; }
window.orion.clear, .orion.clear.background { background: transparent; }
.orion label { color: %(text)s; }
.orion label.muted { color: %(muted)s; font-size: %(px13)s; }
.orion label.small { font-size: %(px12)s; }
.orion label.section { font-size: %(px13)s; font-weight: 600; color: %(muted)s; }
.orion label.mono { font-family: "%(mono)s", monospace; font-size: %(px12)s; letter-spacing: .3px; color: %(muted)s; }
.orion label.title { font-family: "%(serif)s", serif; font-size: %(px26)s; letter-spacing: -.4px; }
.orion label.headline { font-family: "%(serif)s", serif; font-size: %(px20)s; letter-spacing: -.3px; }
.orion separator { background: rgba(255,255,255,.06); min-height: 1px; min-width: 1px; }

.orion .card { background: %(card)s; border: 1px solid rgba(255,255,255,.06); border-radius: 12px; }
.orion .panel { background: %(bg2)s; border: 1px solid rgba(255,255,255,.10); border-radius: 14px; }
.orion .row { padding: 11px 14px; border-top: 1px solid rgba(255,255,255,.05); }
.orion .row:first-child { border-top-color: transparent; }

.orion button { background: transparent; border: 1px solid rgba(255,255,255,.08); border-radius: 10px; box-shadow: none; outline: none;
  padding: 7px 14px; min-height: 20px; color: %(text)s; transition: background %(fast)sms %(ease)s, border-color %(fast)sms %(ease)s; }
.orion button label { color: %(text)s; }
.orion button:hover { background: rgba(255,255,255,.04); border-color: rgba(255,255,255,.14); }
.orion button:active { background: rgba(255,255,255,.07); }
.orion button:focus { border-color: rgba(160,210,230,.45); }
.orion button:disabled, .orion button:disabled label { color: %(faint)s; border-color: rgba(255,255,255,.04); }
.orion button.primary { background: rgba(168,204,216,.10); border-color: rgba(160,210,230,.22); }
.orion button.primary:hover { background: rgba(168,204,216,.18); border-color: rgba(160,210,230,.40); }
.orion button.flat { border-color: transparent; }
.orion button.flat:hover { border-color: rgba(255,255,255,.08); }
.orion button.round { padding: 8px; min-width: 20px; }
.orion button.danger:hover { background: rgba(207,154,154,.10); border-color: rgba(207,154,154,.30); }

.orion .segments { background: %(bg)s; border: 1px solid rgba(255,255,255,.08); border-radius: 10px; padding: 2px; }
.orion .segments button { border-color: transparent; border-radius: 8px; padding: 5px 12px; min-height: 18px; }
.orion .segments button label { color: %(muted)s; font-size: %(px13)s; }
.orion .segments button:hover label { color: %(text)s; }
.orion .segments button:checked { background: rgba(168,204,216,.12); border-color: rgba(160,210,230,.22); }
.orion .segments button:checked label { color: %(text)s; }

.orion .choice { background: %(card)s; border: 1px solid rgba(255,255,255,.07); border-radius: 12px; padding: 0; }
.orion .choice:hover { border-color: rgba(255,255,255,.16); background: %(raised)s; }
.orion .choice:checked, .orion .choice.on { border-color: rgba(160,210,230,.55); background: rgba(168,204,216,.07); }

.orion .tile { background: %(card)s; border: 1px solid rgba(255,255,255,.07); border-radius: 12px; padding: 10px 12px; }
.orion .tile:hover { background: %(raised)s; border-color: rgba(255,255,255,.12); }
.orion .tile.on { background: rgba(168,204,216,.12); border-color: rgba(160,210,230,.28); }
.orion .tile label.muted { font-size: %(px12)s; }

.orion switch { background: rgba(255,255,255,.07); border: 1px solid rgba(255,255,255,.10); border-radius: 99px; min-width: 40px; min-height: 20px; box-shadow: none; color: transparent; font-size: 0; transition: background %(medium)sms %(ease)s; }
.orion switch:checked { background: rgba(168,204,216,.30); border-color: rgba(160,210,230,.45); }
.orion switch slider { background: %(muted)s; border: none; border-radius: 99px; min-width: 16px; min-height: 16px; margin: 1px; box-shadow: none; }
.orion switch:checked slider { background: %(text)s; }
.orion switch image { color: transparent; }

.orion scale { padding: 8px 6px; min-height: 18px; }
.orion scale trough { background: rgba(255,255,255,.08); border: none; border-radius: 99px; min-height: 4px; min-width: 4px; box-shadow: none; }
.orion scale highlight { background: %(accent)s; border: none; border-radius: 99px; box-shadow: none; }
.orion scale slider { background: %(text)s; border: none; border-radius: 99px; min-width: 16px; min-height: 16px; margin: -7px; box-shadow: 0 0 0 4px rgba(9,9,11,.9); }
.orion scale:focus slider { box-shadow: 0 0 0 3px rgba(9,9,11,.9), 0 0 0 4px rgba(160,210,230,.6); }
.orion scale value { color: %(muted)s; font-family: "%(mono)s", monospace; font-size: %(px12)s; }

.orion entry { background: %(card)s; border: 1px solid rgba(255,255,255,.08); border-radius: 10px; color: %(text)s; caret-color: %(accent)s; padding: 8px 12px; min-height: 22px; box-shadow: none; }
.orion entry:focus { border-color: rgba(160,210,230,.45); box-shadow: 0 0 0 1px rgba(160,210,230,.12); }
.orion entry selection { background: %(select)s; color: %(text)s; }
.orion entry image { color: %(muted)s; }

.orion scrolledwindow, .orion viewport { background: transparent; border: none; }
.orion scrollbar { background: transparent; border: none; }
.orion scrollbar slider { background: rgba(255,255,255,.14); border: 2px solid transparent; background-clip: padding-box; border-radius: 99px; min-width: 4px; min-height: 28px; }
.orion scrollbar slider:hover { background: rgba(255,255,255,.26); background-clip: padding-box; }
.orion undershoot, .orion overshoot { background: none; }

.orion list, .orion flowbox, .orion flowboxchild, .orion list row { background: transparent; border: none; outline: none; }
.orion .side { background: %(bg2)s; border-right: 1px solid rgba(255,255,255,.06); }
.orion .side row { border-radius: 10px; padding: 8px 10px; margin: 1px 8px; border: 1px solid transparent; }
.orion .side row:hover { background: rgba(255,255,255,.04); }
.orion .side row:selected { background: rgba(168,204,216,.10); border-color: rgba(160,210,230,.18); }
.orion .side row label { color: %(muted)s; }
.orion .side row:selected label, .orion .side row:hover label { color: %(text)s; }

.orion menu, .orion.menu, menu.orion { background: %(raised)s; border: 1px solid rgba(255,255,255,.10); border-radius: 12px; padding: 5px; }
menu.orion menuitem, .orion menu menuitem { padding: 7px 12px; border-radius: 8px; color: %(text)s; }
menu.orion menuitem:hover, .orion menu menuitem:hover { background: rgba(168,204,216,.12); color: %(text)s; }
menu.orion menuitem:disabled label { color: %(dim)s; }
menu.orion separator { margin: 5px 8px; background: rgba(255,255,255,.07); }

.orion headerbar { background: %(bg)s; border: none; border-bottom: 1px solid rgba(255,255,255,.06); box-shadow: none; min-height: 40px; padding: 0 8px; }
"""

_provider = None


def install_style(scale=100):
    """Load the kit's style sheet for this process. `scale` is the interface size in percent."""
    global _provider
    values = {
        "bg": T.BG, "bg2": T.BG2, "card": T.CARD, "raised": T.RAISED, "select": T.SELECT, "text": T.TEXT, "muted": T.MUTED,
        "dim": T.DIM, "faint": T.FAINT, "accent": T.ACCENT, "accent2": T.ACCENT2, "serif": T.SERIF, "sans": T.SANS, "mono": T.MONO,
        "fast": T.FAST, "medium": T.MEDIUM, "ease": "cubic-bezier(.22,1,.36,1)",
    }
    for size in (11, 12, 13, 14, 20, 26):
        values[f"px{size}"] = f"{size * scale / 100:.1f}px"
    provider = Gtk.CssProvider()
    provider.load_from_data((STYLE % values).encode())
    screen = Gdk.Screen.get_default()
    if _provider:
        Gtk.StyleContext.remove_provider_for_screen(screen, _provider)
    Gtk.StyleContext.add_provider_for_screen(screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 10)
    _provider = provider


# motion

def ease(t):
    """The Orion curve: quick to leave, slow to arrive (a close fit of cubic-bezier(.22, 1, .36, 1))."""
    t = max(0.0, min(1.0, t))
    return 1 - (1 - t) ** 3.6


class Motion:
    """Runs one value from a to b on a widget's frame clock. Starting again picks up where it stands."""
    reduced = False

    def __init__(self, widget, step, value=0.0):
        self.widget, self.step, self.value = widget, step, value
        self._tick = 0

    def to(self, target, ms=T.MEDIUM, done=None):
        self.stop()
        if Motion.reduced or ms <= 0 or not self.widget.get_mapped() or abs(target - self.value) < 1e-4:
            self.value = target
            self.step(target)
            if done:
                done()
            return
        start, begin = self.value, [None]

        def frame(_widget, clock):
            now = clock.get_frame_time() / 1000
            if begin[0] is None:
                begin[0] = now
            t = (now - begin[0]) / ms
            self.value = target if t >= 1 else start + (target - start) * ease(t)
            self.step(self.value)
            if t >= 1:
                self._tick = 0
                if done:
                    done()
                return GLib.SOURCE_REMOVE
            return GLib.SOURCE_CONTINUE

        self._tick = self.widget.add_tick_callback(frame)

    def stop(self):
        if self._tick:
            self.widget.remove_tick_callback(self._tick)
            self._tick = 0


# drawing

def rounded(cr, x, y, w, h, r):
    r = max(0, min(r, w / 2, h / 2))
    if r <= 0:
        cr.rectangle(x, y, w, h)
        return
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
    cr.close_path()


def plate(cr, x, y, w, h, r, alpha=.88, lift=1.0):
    """The surface of everything that floats: a dark plate, one bordering hairline and a lit upper edge."""
    for i in range(6):
        cr.set_source_rgba(0, 0, 0, .055 * lift)
        rounded(cr, x - i, y - i + 2, w + 2 * i, h + 2 * i, r + i)
        cr.fill()
    cr.set_operator(cairo.OPERATOR_CLEAR)
    rounded(cr, x, y, w, h, r)
    cr.fill()
    cr.set_operator(cairo.OPERATOR_OVER)
    body = cairo.LinearGradient(0, y, 0, y + h)
    body.add_color_stop_rgba(0, *T.rgba("#17171d", alpha))
    body.add_color_stop_rgba(1, *T.rgba("#0c0c0f", alpha))
    rounded(cr, x, y, w, h, r)
    cr.set_source(body)
    cr.fill()
    edge = cairo.LinearGradient(0, y, 0, y + h)
    edge.add_color_stop_rgba(0, 1, 1, 1, .20)
    edge.add_color_stop_rgba(.35, 1, 1, 1, .11)
    edge.add_color_stop_rgba(1, 1, 1, 1, .07)
    rounded(cr, x + .5, y + .5, w - 1, h - 1, r - .5)
    cr.set_source(edge)
    cr.set_line_width(1)
    cr.stroke()


def star(cr, cx, cy, size, colour=T.TEXT, alpha=1.0, glow=0.0):
    """The Orion star, flat and white. Light may fall around it, never on it."""
    if glow > 0:
        halo = cairo.RadialGradient(cx, cy, 0, cx, cy, size * .95)
        for stop, part in ((0, 1), (.25, .62), (.5, .27), (.75, .07), (1, 0)):
            halo.add_color_stop_rgba(stop, *T.rgba("#a0d2e6", .30 * glow * part))
        cr.set_source(halo)
        cr.arc(cx, cy, size * .95, 0, 2 * math.pi)
        cr.fill()
    k = size / 256
    for i, (px, py) in enumerate(T.STAR):
        point = (cx + (px - 128) * k, cy + (py - 128) * k)
        cr.move_to(*point) if i == 0 else cr.line_to(*point)
    cr.close_path()
    cr.set_source_rgba(*T.rgba(colour, alpha))
    cr.fill()


_context = None


def layout(string, size=13, family=T.SANS, weight=400, spacing=0.0, width=None):
    """One line of text, ready to be measured (get_pixel_size) and drawn (gtk_cairo.text)."""
    global _context
    if _context is None:
        _context = Gdk.pango_context_get()
    words = Pango.Layout.new(_context)
    font = Pango.FontDescription(family)
    font.set_absolute_size(size * Pango.SCALE)
    font.set_weight(Pango.Weight(weight))
    words.set_font_description(font)
    words.set_text(string, -1)
    if spacing:
        marks = Pango.AttrList()
        marks.insert(Pango.attr_letter_spacing_new(int(spacing * Pango.SCALE)))
        words.set_attributes(marks)
    if width:
        words.set_width(int(width * Pango.SCALE))
        words.set_ellipsize(Pango.EllipsizeMode.END)
    return words


def write(cr, string, x, y, size=13, family=T.SANS, colour=T.TEXT, alpha=1.0, weight=400, align=0.0, spacing=0.0, width=None):
    """Draw one line of text; x is the left edge (align 0), the middle (.5) or the right edge (1), y the middle of the line."""
    words = layout(string, size, family, weight, spacing, width)
    w, h = words.get_pixel_size()
    cr.set_source_rgba(*T.rgba(colour, alpha))
    gtk_cairo.text(cr, words, x - w * align, y - h / 2)
    return w, h


SIGNS = os.path.join(os.path.dirname(os.path.realpath(__file__)), "../../assets/signs")
_signs = {}


def sign_surface(name, size=18, scale=1, colour=T.TEXT):
    """One of the simple signs in assets/signs as a sharp picture in any colour. A missing sign is a small dash."""
    key = name, size, scale, colour
    if key not in _signs:
        try:
            with open(os.path.join(SIGNS, name + ".svg"), encoding="utf-8") as f:
                drawing = f.read().replace("currentColor", colour)
        except OSError:
            drawing = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16" width="16" height="16">'
                       f'<path fill="{colour}" d="M4 7.5h8v1H4z"/></svg>')
        loader = GdkPixbuf.PixbufLoader.new_with_type("svg")
        loader.set_size(size * scale, size * scale)
        loader.write(drawing.encode())
        loader.close()
        _signs[key] = gtk_cairo.pixbuf_surface(loader.get_pixbuf(), scale)
    return _signs[key]


class Sign(Gtk.DrawingArea):
    """A sign as a widget: Sign("wifi", 18, T.MUTED); .show_sign("wifi-off") or .show_sign(colour=T.TEXT) changes it."""

    def __init__(self, name, size=18, colour=T.TEXT):
        super().__init__(halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
        self.name, self.size, self.colour = name, size, colour
        self.set_size_request(size, size)
        gtk_cairo.connect_draw(self, self._paint)

    def show_sign(self, name=None, colour=None):
        if (name or self.name, colour or self.colour) != (self.name, self.colour):
            self.name, self.colour = name or self.name, colour or self.colour
            self.queue_draw()

    def _paint(self, cr):
        x, y = (self.get_allocated_width() - self.size) // 2, (self.get_allocated_height() - self.size) // 2
        cr.set_source_surface(sign_surface(self.name, self.size, self.get_scale_factor(), self.colour), x, y)
        cr.paint_with_alpha(1.0 if self.is_sensitive() else .35)
        return True


def star_mark(size=22, glow=0.0):
    """The star as a widget."""
    room = size * 2 if glow else size
    return picture(lambda cr, w, h: star(cr, w / 2, h / 2, size, glow=glow), room, room)


def picture(paint, width=-1, height=-1, cls=None):
    """An area that draws itself: paint(cr, width, height). Works without the package python3-gi-cairo."""
    area = Gtk.DrawingArea()
    area.set_size_request(width, height)
    if cls:
        area.get_style_context().add_class(cls)
    gtk_cairo.connect_draw(area, lambda cr: paint(cr, area.get_allocated_width(), area.get_allocated_height()))
    return area


# widgets

def box(vertical=False, spacing=0, *children, cls=None, margin=0):
    b = Gtk.Box(orientation=Gtk.Orientation.VERTICAL if vertical else Gtk.Orientation.HORIZONTAL, spacing=spacing)
    if cls:
        for c in cls.split():
            b.get_style_context().add_class(c)
    if margin:
        b.set_border_width(margin)
    for child in children:
        b.pack_start(child, False, False, 0)
    return b


def label(string, cls=None, wrap=False, align=0.0, width=None):
    w = Gtk.Label(label=string, xalign=align)
    if cls:
        for c in cls.split():
            w.get_style_context().add_class(c)
    if wrap:
        w.set_line_wrap(True)
        w.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        w.set_max_width_chars(width or 46)
    else:
        w.set_ellipsize(Pango.EllipsizeMode.END)
    return w


def section(string):
    """The heading above a group of settings."""
    return label(string, "section")


def button(string=None, cls=None, icon=None, on_click=None, tip=None):
    b = Gtk.Button()
    inner = box(False, 8)
    if icon is not None:
        inner.pack_start(icon, False, False, 0)
    if string:
        inner.pack_start(label(string), False, False, 0)
    inner.set_halign(Gtk.Align.CENTER)
    b.add(inner)
    if cls:
        for c in cls.split():
            b.get_style_context().add_class(c)
    if on_click:
        b.connect("clicked", lambda _b: on_click())
    if tip:
        b.set_tooltip_text(tip)
        b.get_accessible().set_name(tip)
    return b


def switch(on, on_change):
    """on_change(bool) is only called for a change by the user, not by show(bool)."""
    s = Gtk.Switch(active=on, valign=Gtk.Align.CENTER)
    s._quiet = False

    def changed(_s, _p):
        if not s._quiet:
            on_change(s.get_active())

    def show(value):
        s._quiet = True
        s.set_active(value)
        s._quiet = False

    s.connect("notify::active", changed)
    s.show_value = show
    return s


def slider(value, low, high, on_change, step=1, width=190, text=None):
    """A slider that reports while it is dragged; `text(value)` gives the words beside it."""
    s = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, low, high, step)
    s.set_value(value)
    s.set_size_request(width, -1)
    s.set_draw_value(text is not None)
    s.set_value_pos(Gtk.PositionType.LEFT)
    s.set_valign(Gtk.Align.CENTER)
    s._quiet = False
    if text:
        s.connect("format-value", lambda _s, v: text(int(round(v))))
    s.connect("value-changed", lambda _s: None if s._quiet else on_change(int(round(s.get_value()))))

    def show(value):
        s._quiet = True
        s.set_value(value)
        s._quiet = False
    s.show_value = show
    return s


def segments(options, value, on_change):
    """One choice of a few: options = [(value, words), ...]"""
    b = box(False, 2, cls="segments")
    b.set_valign(Gtk.Align.CENTER)
    b.set_halign(Gtk.Align.END)
    first, buttons = None, {}
    for key, words in options:
        r = Gtk.RadioButton.new_from_widget(first)
        r.set_mode(False)
        r.add(label(words, align=.5))
        first = first or r
        buttons[key] = r
        b.pack_start(r, True, True, 0)
    b._quiet = False
    if value in buttons:
        buttons[value].set_active(True)
    for key, r in buttons.items():
        r.connect("toggled", lambda w, k=key: on_change(k) if w.get_active() and not b._quiet else None)

    def show(value):
        b._quiet = True
        if value in buttons:
            buttons[value].set_active(True)
        b._quiet = False
    b.show_value = show
    return b


def row(title, control=None, note=None):
    """A line of a settings card: words on the left, the control on the right."""
    words = box(True, 2, label(title))
    if note:
        words.pack_start(label(note, "muted", wrap=True, width=44), False, False, 0)
    words.set_valign(Gtk.Align.CENTER)
    line = box(False, 16, cls="row")
    line.pack_start(words, True, True, 0)
    if control is not None:
        control.set_valign(Gtk.Align.CENTER)
        line.pack_end(control, False, False, 0)
    return line


def card(*rows):
    b = box(True, 0, cls="card")
    for r in rows:
        b.pack_start(r, False, False, 0)
    return b


def scroller(child, height=None):
    s = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, vscrollbar_policy=Gtk.PolicyType.AUTOMATIC)
    s.set_overlay_scrolling(True)
    s.set_kinetic_scrolling(True)
    s.add(child)
    if height:
        s.set_max_content_height(height)
        s.set_propagate_natural_height(True)
    return s


def picks(options, value, on_change, width=132, height=82, columns=5):
    """A choice made by looking: options = [(value, words, paint), ...], paint(cr, width, height) draws a small preview."""
    flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, homogeneous=True, column_spacing=10, row_spacing=10,
                       max_children_per_line=columns, min_children_per_line=2)
    first, buttons = None, {}
    for key, words, paint in options:
        r = Gtk.RadioButton.new_from_widget(first)
        r.set_mode(False)
        r.get_style_context().add_class("choice")
        name = label(words, "small", align=.5)
        name.set_margin_bottom(8)
        r.add(box(True, 6, picture(paint, width, height), name))
        r.get_accessible().set_name(words)
        first = first or r
        buttons[key] = r
        flow.add(r)
    flow._quiet = False
    if value in buttons:
        buttons[value].set_active(True)
    for key, r in buttons.items():
        r.connect("toggled", lambda w, k=key: on_change(k) if w.get_active() and not flow._quiet else None)

    def show(value):
        flow._quiet = True
        if value in buttons:
            buttons[value].set_active(True)
        flow._quiet = False
    flow.show_value = show
    return flow


def app_window(app, title, width=860, height=580, name="orion-settings"):
    """An ordinary window in Orion dress. On a small screen it opens maximised."""
    w = Gtk.ApplicationWindow(application=app, title=title) if app else Gtk.Window(title=title)
    w.get_style_context().add_class("orion")
    w.set_icon_name(name)
    display = w.get_display()
    monitor = display.get_primary_monitor() or display.get_monitor(0)
    area = monitor.get_workarea() if monitor else None
    if area and (area.width < width + 60 or area.height < height + 60):
        w.set_default_size(min(width, area.width - 40), min(height, area.height - 60))
        w.maximize()
    else:
        w.set_default_size(width, height)
    _keep_in_reach(w)
    return w


def _keep_in_reach(window):
    """When its screen becomes smaller, the desktop leaves a window as it is, with its buttons out of reach. Then it is
    maximised, until there is room for it again."""
    screen, before = window.get_screen(), []

    def fit():
        place = window.get_window()
        monitor = window.get_display().get_monitor_at_window(place) if place else None
        if monitor:
            area, (wide, high) = monitor.get_workarea(), before[0] if before else window.get_size()
            fits = wide <= area.width and high <= area.height
            if not fits and not window.is_maximized():
                before.append((wide, high))
                window.maximize()
            elif fits and before:
                before.clear()
                window.unmaximize()
        return False
    call = screen.connect("monitors-changed", lambda _screen: GLib.timeout_add(400, fit) and None)
    window.connect("destroy", lambda _window: screen.disconnect(call))
