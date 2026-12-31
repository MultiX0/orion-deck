"""The dock widget: layout, magnifying, hiding, painting, pointer and touch.
It knows nothing about programs or windows; dock.py fills it with items and answers its calls.

One transparent window covers the whole screen edge and is never resized, so nothing can jump. Only the
panel (or the reveal strip while hidden) takes clicks. Frames are drawn only while something moves.

All positions are (along, depth): along = way along the screen edge, depth = distance from that edge.

The shapes: "floating" one plate with a gap to the edge; "shelf" stands on the edge; "bar" fills the whole edge, with the
star at one end and the signs at the other; "islands" a plate for each of the three groups; "minimal" no plate at all.
"""
import math
import os

import cairo
from gi.repository import Gdk, GLib, Gtk, Pango

from . import gtk_cairo, tokens as T
from . import layer as desktop_layer

STYLE = dict(
    shape="floating", mark="line", opacity=0.90, labels=True,
    icon=48, gap=8, pad=8, float=10, radius=18, zoom=1.5, reach=2.4,
    islands=10,
    border=(1, 1, 1, 0.13), label=T.rgba(T.CARD, 0.96), text=T.rgba(T.TEXT), font=T.SANS + " 10.5",
    dot=T.rgba(T.TEXT, 0.50), accent=T.rgba(T.ACCENT))


class Lens:
    """Magnifying as a map from resting places to drawn places: the point under the pointer stays where it
    is and everything beside it is pushed away. So the hit test cannot flicker and nothing jumps."""

    def __init__(self, zoom, reach):
        self.zoom, self.reach = zoom, reach
        self.grow = (zoom - 1) * reach / 2

    def __call__(self, place, pointer, strength=1.0):
        way = place - pointer
        near = min(abs(way), self.reach)
        push = strength * (self.zoom - 1) * (near / 2 + self.reach / math.tau * math.sin(math.pi * near / self.reach))
        return place + math.copysign(push, way)


class Spring:
    """A value that runs to its target without swinging over (critically damped, any frame rate)."""
    __slots__ = ("value", "speed", "target", "stiff", "rest")

    def __init__(self, value=0.0, stiff=22.0, rest=0.002):
        self.value = self.target = value
        self.speed, self.stiff, self.rest = 0.0, stiff, rest

    def step(self, dt):
        """Move on by dt seconds. True while still moving."""
        away = self.value - self.target
        if abs(away) < self.rest and abs(self.speed) < self.rest * self.stiff:
            self.value, self.speed = self.target, 0.0
            return False
        turn, fade = (self.speed + self.stiff * away) * dt, math.exp(-self.stiff * dt)
        self.value, self.speed = self.target + (away + turn) * fade, (self.speed - self.stiff * turn) * fade
        return True

    def jump(self, value):
        self.value, self.target, self.speed = value, value, 0.0


def rounded(x, y, w, h, radius):
    """A box with round corners as plain rectangles, one per pixel row in the corners."""
    x, y, w, h = round(x), round(y), round(w), round(h)
    radius = int(min(radius, w / 2, h / 2))
    rows = [(x, y + radius, w, h - 2 * radius)]
    for n in range(radius):
        inset = round(radius - math.sqrt(radius ** 2 - (radius - n - 0.5) ** 2))
        rows += [(x + inset, y + n, w - 2 * inset, 1), (x + inset, y + h - 1 - n, w - 2 * inset, 1)]
    return [row for row in rows if row[2] > 0 and row[3] > 0]


class Item:
    """One place in the dock. picture(size, scale) gives a cairo surface; without one and without paint it is a line.

    Signs and the clock draw themselves and are not magnified: paint(cr, x, y, w, h, hovered) in the box over the whole
    thickness of the dock, measure(view) gives their length along the edge. group: 0 the star, 1 programs, 2 signs."""

    def __init__(self, key, label="", picture=None, movable=False, group=1, paint=None, measure=None):
        self.key, self.label, self.picture, self.movable = key, label, picture, movable
        self.group, self.paint, self.measure = group, paint, measure
        self.windows, self.active, self.on = 0, False, True
        self.size = Spring(1.0, 16)
        self.shift = Spring(0.0, 24, 0.2)
        self.starting = 0.0  # seconds the pulse of a starting program goes on
        self.pictures = {}


class DockView(Gtk.Window):
    LONG_PRESS, DRAG_WAY = 450, 9  # milliseconds, pixels
    FLAT = dict(zoom=1.0)

    def __init__(self, edge="bottom", style=None, reveal=2, monitor=""):
        super().__init__(title="Orion dock")
        self.wanted, self.edge, self.reveal_size = {**STYLE, **(style or {})}, edge, reveal
        self.items, self.leaving = [], []
        self.composited = desktop_layer.transparent(self)
        self.get_screen().connect("composited-changed", self._composited)  # X11: its compositor starts later
        self.pointer, self.strength = Spring(0.0, 60, 0.05), Spring(0.0, 20)
        self.hiding, self.label_alpha = Spring(0.0, 17), Spring(0.0, 24)
        self.hovered = self.pressed = self.dragged = self.labelled = None
        self.inside = self.menu_open = False
        self._tick_id = self._last = self._long = 0
        self._region = self._drawn = self._label = self._frame = self._shape = None
        self.wide = self.high = 1
        # The software renderer keeps our last buffer, then GTK copies everything that is not redrawn into a new
        # one: drawing all is cheaper there. With a GPU the buffer comes back at once and less is less.
        self.redraw_all = os.environ.get("WLR_RENDERER") == "pixman"
        self._place, self._jumped, self._moves = (-99.0, -99.0), 0, (0, 0)
        self.finger = self._down = self._new_place = False
        self.frames = 0
        self.on_click = self.on_menu = self.on_order = self.on_inside = self.on_edge = self.on_remove = self.on_scroll = lambda *a: None
        self.on_size = lambda: None
        self.add_events(Gdk.EventMask.POINTER_MOTION_MASK | Gdk.EventMask.BUTTON_PRESS_MASK |
                        Gdk.EventMask.BUTTON_RELEASE_MASK | Gdk.EventMask.ENTER_NOTIFY_MASK |
                        Gdk.EventMask.LEAVE_NOTIFY_MASK | Gdk.EventMask.SCROLL_MASK)
        for signal, call in (("enter-notify-event", self._moved), ("motion-notify-event", self._moved),
                             ("leave-notify-event", self._left), ("button-press-event", self._press),
                             ("button-release-event", self._release), ("scroll-event", self._scrolled),
                             ("size-allocate", self._resized),
                             ("notify::scale-factor", self._rescaled)):
            self.connect(signal, call)
        gtk_cairo.connect_draw(self, self._paint)
        sides = ("left", "right") if edge in ("top", "bottom") else ("top", "bottom")
        self.layer = desktop_layer.attach(self, "orion-dock", edges=(edge,) + sides, monitor=monitor)
        self.restyle()

    # sizes
    @property
    def flat(self):
        return self.edge in ("top", "bottom")

    def restyle(self, **changes):
        self.wanted.update(changes)
        self._measure(self.wanted["icon"], self.wanted["gap"])
        self.set_size_request(*((-1, self.top + 40) if self.flat else (self.top + 220, -1)))
        self._fit()
        self.changed()

    def _measure(self, icon, gap):
        s = self.style = {**self.wanted, **(self.FLAT if not self.composited else {}), "icon": icon, "gap": gap}
        if s["shape"] in ("shelf", "bar"):
            s["float"] = 0
        if s["shape"] == "bar":
            s["zoom"] = 1.0
        self.cell, self.thick = icon + gap, icon + 2 * s["pad"]
        self.lens = Lens(s["zoom"], s["reach"] * self.cell)
        self.top = max(round(s["float"] + s["pad"] + icon * s["zoom"]), s["float"] + self.thick)
        for item in self.items:
            item.pictures.clear()
        self._label = self._frame = None

    def _fit(self):
        """Smaller icons and gaps when there are too many for the screen edge. The window keeps its size."""
        if self._length() < 2:
            return
        s, stay = self.wanted, [i for i in self.items if i not in self.leaving]
        count = sum(1 for i in stay if i.picture)
        lines = sum(1 for i in stay if not i.picture and not i.paint)
        fixed = sum(i.measure(self) for i in stay if i.paint)
        plates = len({i.group for i in stay}) if s["shape"] == "islands" else 1
        room = self._length() - 2 * self.style["float"] - fixed - 2 * s["pad"] * plates - s["islands"] * (plates - 1) \
            - (2 * lines - 1) * s["gap"]
        grow = (self.style["zoom"] - 1) * s["reach"]
        cell = min(s["icon"] + s["gap"], max(14, int(room / (count + grow or 1))))
        gap = max(2, round(s["gap"] * cell / (s["icon"] + s["gap"])))
        if (cell - gap, gap) != (self.style["icon"], self.style["gap"]):
            self._measure(cell - gap, gap)
            self.on_size()

    def _composited(self, screen):
        self.composited = screen.is_composited()
        self.restyle()
        self.on_size()

    def reserved(self, gap=4):
        """The strip that maximised windows have to leave free."""
        return self.style["float"] + self.thick + (gap if self.style["float"] else 0)

    def _width(self, item):
        if item.paint:
            return item.measure(self) * item.size.value
        return (self.cell if item.picture else self.style["gap"] * 2) * item.size.value

    def _length(self):
        return self.wide if self.flat else self.high

    def places(self):
        """[(item, start, end)] at rest, and the plates below them: [(start, end, first item, last item)]."""
        s, room = self.style, self._length()
        side = s["pad"] - s["gap"] / 2
        groups = [self.items] if s["shape"] not in ("bar", "islands") else \
            [g for g in ([i for i in self.items if i.group == n] for n in (0, 1, 2)) if g]
        widths = [[self._width(item) for item in group] for group in groups]
        full = [sum(w) + 2 * side for w in widths]
        if s["shape"] == "bar":
            starts = []
            for group, length in zip(groups, full):
                number = group[0].group
                starts.append(0 if number == 0 else room - length if number == 2 else (room - length) / 2)
            for n in range(1, len(starts)):
                starts[n] = max(starts[n], starts[n - 1] + full[n - 1])
        else:
            start, starts = (room - sum(full) - s["islands"] * (len(full) - 1)) / 2, []
            for length in full:
                starts.append(start)
                start += length + s["islands"]
        rows, plates = [], []
        for group, parts, length, start in zip(groups, widths, full, starts):
            if self.settled:
                start = round(start)
            at = start + side
            for item, width in zip(group, parts):
                rows.append((item, at, at + width))
                at += width
            if group:
                plates.append((start, start + length, group[0], group[-1]))
        if s["shape"] == "bar" and plates:
            plates = [(0, room, plates[0][2], plates[-1][3])]
        return rows, plates

    settled = True

    def drawn_places(self):
        """The same with magnifying, worked out once per frame."""
        if self._frame is None:
            rows, plates = self.places()
            if any(i.shift.value for i in self.items):
                rows = [(i, a + i.shift.value, b + i.shift.value) for i, a, b in rows]
            if self.strength.value:
                at, strength, moved = self.pointer.value, self.strength.value, {}

                def lens(place):
                    return self.lens(place, at, strength)

                def push(item, place, start):
                    if not item.paint:
                        return lens(place)
                    if item.group not in moved:
                        moved[item.group] = lens(start) - start
                    return place + moved[item.group]
                rows = [(i, push(i, a, a), push(i, b, a)) for i, a, b in rows]
                plates = [(push(first, start, start), push(last, end, end), first, last) for start, end, first, last in plates]
            self._frame = rows, plates
        return self._frame

    @staticmethod
    def _ends(plates):
        return (plates[0][0], plates[-1][1]) if plates else (0, 0)

    def rect(self, along, depth, length, thick):
        """(along, depth) to window coordinates."""
        if self.edge == "bottom":
            return along, self.high - depth - thick, length, thick
        if self.edge == "top":
            return along, depth, length, thick
        if self.edge == "left":
            return depth, along, thick, length
        return self.wide - depth - thick, along, thick, length

    def _where(self, event):
        if self.edge == "bottom":
            return event.x, self.high - event.y
        if self.edge == "top":
            return event.x, event.y
        return event.y, event.x if self.edge == "left" else self.wide - event.x

    def item_at(self, along):
        for item, start, end in self.drawn_places()[0]:
            if start <= along < end:
                return item if item.picture or item.paint else None
        return None

    def item_rect(self, item, gap=6):
        """The place of an item at rest, as a Gdk.Rectangle in the window. Menus open beside it."""
        for other, start, end in self.places()[0]:
            if other is item:
                x, y, w, h = self.rect(start, 0, end - start, self.style["float"] + self.thick + gap)
                box = Gdk.Rectangle()
                box.x, box.y, box.width, box.height = int(x), int(y), int(w), int(h)
                return box
        return None

    # what takes clicks
    def _update_region(self):
        rows, plates = self.places()
        start, end = self._ends(plates)
        if self.dragged:
            wanted = None
        elif self.hiding.target:
            whole = self.composited
            wanted = [(0, 0, self._length(), self.reveal_size) if whole else (start, 0, end - start, self.reveal_size)]
            if not self.reveal_size:
                wanted = []
        else:
            depth = self.top if self.inside else self.style["float"] + self.thick
            wanted = [(start, 0, end - start, depth)]
        if wanted != self._region:
            self._region = wanted
            gtk_cairo.set_input_region(self, wanted and [self.rect(*r) for r in wanted])
            if self.get_window():
                self.queue_draw_area(0, 0, 1, 1)
        if desktop_layer.is_wayland():
            return
        shape = None  # X11 without alpha: cut the window to what is painted
        if not self.composited:
            if self.hiding.target:
                shape = [self.rect(*r) for r in wanted]
            else:
                shape = []
                for a, b, _, _ in plates:
                    shape += rounded(*self.rect(a, self.style["float"], b - a, self.thick), self.style["radius"] if self.style["float"] else 0)
                box = self._label_box(rows)
                shape += rounded(*box, 8) if box else []
        if shape != self._shape:
            self._shape = shape
            gtk_cairo.set_shape(self, shape)

    # changes from outside
    def set_items(self, items, animate=True):
        """New list of items. Known keys keep their state; new ones grow in, missing ones shrink away."""
        old = {item.key: item for item in self.items if item not in self.leaving}
        animate = animate and self.get_mapped()
        fresh = []
        for item in items:
            known = old.pop(item.key, None)
            if known:
                known.label, known.windows, known.active, known.on = item.label, item.windows, item.active, item.on
                item = known
            elif animate:
                item.size.value = 0.0
            fresh.append(item)
        self.leaving = [i for i in self.items if i.key in old or i in self.leaving] if animate else []
        for item in self.leaving:
            item.size.target = 0.0
            fresh.insert(min(self.items.index(item), len(fresh)), item)
        self.items, self._frame = fresh, None
        self._fit()
        self.changed()

    def pulse(self, key, seconds=4.0):
        """The icon of a starting program glows softly up and down until its window is there."""
        for item in self.items:
            if item.key == key:
                item.starting = seconds
                self._run()

    def set_hidden(self, hidden):
        self.hiding.target = 1.0 if hidden else 0.0
        if not self.composited:
            self.hiding.jump(self.hiding.target)
        if hidden:
            self.inside = False
            self.strength.target = 0.0
        self._update_region()
        self._run()

    def changed(self):
        """Something about the items changed: draw once (and animate if there is something to animate)."""
        if self.get_mapped():
            self._update_region()
            self._run()

    # animation
    def _run(self):
        if not self._tick_id and self.get_mapped():
            self._last = 0
            self._tick_id = self.add_tick_callback(self._tick)

    def _tick(self, _widget, clock):
        now = clock.get_frame_time()
        dt, self._last = min((now - self._last) / 1e6, 0.05) if self._last else 1 / 60, now
        if self._new_place:
            self._new_place = False
            self._feel(self._place[0])
        moving, self._frame = False, None
        for spring in (self.pointer, self.strength, self.hiding, self.label_alpha):
            moving |= spring.step(dt)
        sizes = False
        for item in self.items:
            sizes |= item.size.step(dt)
            moving |= item.shift.step(dt)
            if item.starting > 0:
                item.starting = 0.0 if item.windows else max(0.0, item.starting - dt)
                moving = True
        gone = [i for i in self.leaving if not i.size.value]
        for item in gone:
            self.items.remove(item)
            self.leaving.remove(item)
        self.settled = not sizes
        if sizes or gone:
            self._update_region()
        self._redraw()
        if moving or sizes:
            return True
        self._tick_id = 0
        return False

    def _redraw(self):
        """Ask for the part that is or was covered, not for the whole transparent window."""
        if self.redraw_all:
            return self.queue_draw()
        start, end = self._ends(self.drawn_places()[1])
        s = self.style
        spare = 110 if self.flat else 8
        deep = self.top + 40 if self.flat else self.top + 220
        if not (self.label_alpha.value or self.label_alpha.target or self.dragged):
            spare, deep = 8, (self.top if self.strength.value else s["float"] + self.thick) + 8
        now = self.rect(max(0, start - spare), 0, end - start + 2 * spare, deep)
        for x, y, w, h in {now, self._drawn or now}:
            self.queue_draw_area(int(x) - 1, int(y) - 1, int(w) + 3, int(h) + 3)
        self._drawn = now

    # painting
    def _picture(self, item, size):
        """The icon as a surface that is at least as big as asked for: one for rest, one for the zoom."""
        scale, icon = self.get_scale_factor(), self.style["icon"]
        base = icon if size <= icon + 0.01 else math.ceil(icon * self.style["zoom"])
        surface = item.pictures.get((base, scale))
        if surface is None:
            surface = item.pictures[(base, scale)] = item.picture(base, scale)
        return surface, base

    def _round(self, cr, x, y, w, h, r):
        r = max(0, min(r, w / 2, h / 2))
        if r <= 0:
            cr.rectangle(x, y, w, h)
            return
        cr.new_sub_path()
        cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
        cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
        cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
        cr.arc(x + r, y + r, r, math.pi, math.pi * 1.5)
        cr.close_path()

    def _paint(self, cr):
        self.frames += 1
        s = self.style
        cr.set_operator(cairo.OPERATOR_CLEAR)
        cr.paint()
        cr.set_operator(cairo.OPERATOR_OVER)
        hide = self.hiding.value
        if hide > 0.999:
            return True
        rows, plates = self.drawn_places()
        down = -hide * (s["float"] + self.thick + 8)
        if s["shape"] != "minimal":
            for start, end, _, _ in plates:
                self._paint_plate(cr, start, end, down)
        for item, a, b in rows:
            if item is not self.dragged:
                self._paint_item(cr, item, a, b, down)
        if self.dragged:
            half = self.cell / 2
            self._paint_item(cr, self.dragged, self.drag_at - half, self.drag_at + half, down + self.drag_depth)
        self._paint_label(cr, rows, down)
        return True

    def _paint_plate(self, cr, start, end, down):
        """A dark sheet with a hairline that is lit from above. What stands on the edge simply goes on behind it."""
        s, behind = self.style, 0 if self.style["float"] else 24
        along, length = (start - behind, end - start + 2 * behind) if s["shape"] == "bar" else (start, end - start)
        x, y, w, h = self.rect(along, s["float"] + down - behind, length, self.thick + behind)
        radius = 0 if s["shape"] == "bar" else s["radius"]
        if self.composited:
            for n in range(5):
                cr.set_source_rgba(0, 0, 0, 0.05)
                self._round(cr, x - n, y - n + 1.5, w + 2 * n, h + 2 * n, radius + n)
                cr.fill()
            cr.set_operator(cairo.OPERATOR_CLEAR)
            self._round(cr, x, y, w, h, radius)
            cr.fill()
            cr.set_operator(cairo.OPERATOR_OVER)
        alpha = s["opacity"] if self.composited else 1.0
        body, line = cairo.LinearGradient(0, y, 0, y + h), cairo.LinearGradient(0, y, 0, y + h)
        body.add_color_stop_rgba(0, *T.rgba("#16161b", alpha))
        body.add_color_stop_rgba(1, *T.rgba("#0b0b0e", alpha))
        for stop, light in ((0, 0.22), (0.4, 0.12), (1, 0.08)):
            line.add_color_stop_rgba(stop, 1, 1, 1, light)
        self._round(cr, x, y, w, h, radius)
        cr.set_source(body)
        cr.fill()
        self._round(cr, x + 0.5, y + 0.5, w - 1, h - 1, radius - 0.5)
        cr.set_source(line)
        cr.set_line_width(1)
        cr.stroke()

    def _paint_item(self, cr, item, a, b, down):
        s, middle = self.style, (a + b) / 2
        if item.paint:
            if item.size.value > 0.5:
                x, y, w, h = self.rect(a, s["float"] + down, b - a, self.thick)
                item.paint(cr, x, y, w, h, item is self.hovered and not self.finger)
            return
        if not item.picture:
            x, y, w, h = self.rect(middle - 0.5, s["float"] + down + self.thick * 0.24, 1, self.thick * 0.52)
            cr.rectangle(round(x), y, w, h) if self.flat else cr.rectangle(x, round(y), w, h)
            cr.set_source_rgba(*s["border"])
            cr.fill()
            return
        size = s["icon"] * (b - a) / self.cell
        if size < 1:
            return
        surface, base = self._picture(item, size)
        x, y, _, _ = self.rect(middle - size / 2, s["float"] + s["pad"] + down, size, size)
        cr.save()
        if abs(size - base) < 0.01 and not self.hiding.value:
            scale = self.get_scale_factor()
            cr.set_source_surface(surface, round(x * scale) / scale, round(y * scale) / scale)
            cr.get_source().set_filter(cairo.FILTER_NEAREST)
        else:
            cr.translate(x, y)
            cr.scale(size / base, size / base)
            cr.set_source_surface(surface, 0, 0)
            cr.get_source().set_filter(cairo.FILTER_BILINEAR)
        light = 1.0 if item.on else 0.45
        if item is self.pressed:
            light *= 0.72
        elif item is self.dragged and self.removing:
            light = 0.35
        elif item.starting:
            light *= 0.70 + 0.30 * math.cos(item.starting * math.tau / 1.0)
        cr.paint_with_alpha(light)
        cr.restore()
        if item.windows and s["mark"] != "none":
            line = s["mark"] == "line" and item.active
            count, length, thick = (1, 14, 3) if line else (min(item.windows, 3), 4, 4)
            total = count * length + (count - 1) * 3
            for n in range(count):
                box = self.rect(middle - total / 2 + n * (length + 3), s["float"] + s["pad"] / 2 - thick / 2 + down, length, thick)
                self._round(cr, *box, 2)
                cr.set_source_rgba(*(s["accent"] if item.active else s["dot"]))
                cr.fill()

    def _label_box(self, rows, down=0.0):
        """Where the bubble with the name is: (x, y, w, h), or None while there is none."""
        item, s = self.labelled, self.style
        if self.label_alpha.value < 0.01 or not item or not item.label:
            return None
        place = next(((a + b) / 2 for i, a, b in rows if i is item), None)
        if place is None:
            return None
        if self._label is None or self._label[0] != item.label:
            layout = self.create_pango_layout(item.label)
            layout.set_font_description(Pango.FontDescription(s["font"]))
            layout.set_ellipsize(Pango.EllipsizeMode.END)
            layout.set_width(200 * Pango.SCALE)
            self._label = [item.label, layout, layout.get_pixel_extents()[1], None]
        w, h = self._label[2].width + 20, self._label[2].height + 8
        size = s["icon"] * (1 + (s["zoom"] - 1) * self.strength.value * (not item.paint))
        depth = max(s["float"] + s["pad"] + size + 8, s["float"] + self.thick + 4) + down
        if self.edge in ("top", "bottom"):
            x, y, _, _ = self.rect(place - w / 2, depth, w, h)
            return round(min(max(2, x), self.wide - w - 2)), round(y), w, h
        x, y, _, _ = self.rect(place - h / 2, depth, h, w)
        return round(x), round(y), w, h

    def _paint_label(self, cr, rows, down):
        box = self._label_box(rows, down)
        if not box:
            return
        x, y, w, h = box
        if self._label[3] is None:
            self._label[3] = self._make_label(w, h)
        cr.set_source_surface(self._label[3], x, y)
        cr.paint_with_alpha(self.label_alpha.value)

    def _make_label(self, w, h):
        """Draws the bubble once into a picture of its own; frames then only move and fade it."""
        scale, s, (_, layout, size, _) = self.get_scale_factor(), self.style, self._label
        picture = cairo.ImageSurface(cairo.FORMAT_ARGB32, w * scale, h * scale)
        picture.set_device_scale(scale, scale)
        cr = cairo.Context(picture)
        cr.set_line_width(1)
        self._round(cr, 0.5, 0.5, w - 1, h - 1, 8)
        cr.set_source_rgba(*s["label"])
        cr.fill_preserve()
        cr.set_source_rgba(*s["border"])
        cr.stroke()
        cr.set_source_rgba(*s["text"])
        gtk_cairo.text(cr, layout, 10 - size.x, 4)
        return picture

    # pointer and touch
    def _hover(self, item, show=True):
        if item is not self.hovered:
            self.hovered = item
        show = show and item is not None and not self.menu_open and not self.dragged and self.style["labels"]
        if show:
            self.labelled = item
        self.label_alpha.target = 1.0 if show else 0.0
        if not self.composited and self.label_alpha.value != self.label_alpha.target:
            self.label_alpha.jump(self.label_alpha.target)
        if not self.composited:
            self._update_region()

    def _moved(self, _widget, event):
        along, depth = self._where(event)
        came_in = event.type == Gdk.EventType.ENTER_NOTIFY
        if came_in and event.mode != Gdk.CrossingMode.NORMAL:
            return False
        if came_in or math.hypot(along - self._place[0], depth - self._place[1]) > 24:
            self._jumped = event.time
        self._place = along, depth
        if self.pressed and not self.dragged:
            if math.hypot(along - self._start[0], depth - self._start[1]) > self.DRAG_WAY:
                self._cancel_long()
                if self.pressed.movable:
                    self._start_drag()
        if self.dragged:
            self._drag(along, depth)
            return True
        if self.finger and not self._down:
            count, last = self._moves
            self._moves = (count + 1 if event.time - last < 120 else 1, event.time)
            self.finger = self._moves[0] < 5
        if not self.inside:
            self.inside = True
            self.on_inside(True)
            self._update_region()
        if not self.hiding.target and not self.finger:
            self._new_place = True
            self._run()
        return True

    def _feel(self, along):
        if self.strength.value < 0.02:
            self.pointer.jump(along)
        self.pointer.target = along
        item = self.item_at(along)
        grows = self.style["zoom"] > 1 and not self.menu_open and not (item and item.paint)
        self.strength.target = 1.0 if grows else 0.0
        if item is not self.hovered and self.redraw_all is False:
            self._drawn = None
        self._hover(item)

    def _left(self, _widget, event):
        if event.mode != Gdk.CrossingMode.NORMAL or self.dragged:
            return False
        self._leave()
        return False

    def _leave(self):
        self._cancel_long()
        self.pressed, self._new_place = None, False
        self.strength.target = 0.0
        self._hover(None)
        if self.inside:
            self.inside = False
            self.on_inside(False)
        self._update_region()
        self._run()

    def _is_finger(self, event):
        """A finger does not hover. Either a real touch device, or labwc's mouse emulation, where the pointer
        jumps to a new place and presses in the same moment (Raspberry Pi OS sets mouseEmulation="yes")."""
        device = event.get_source_device()
        if device and device.get_source() == Gdk.InputSource.TOUCHSCREEN:
            return True
        return self.finger or abs(event.time - self._jumped) < 25  # GDK takes the time of "enter" itself

    def _press(self, _widget, event):
        if event.type != Gdk.EventType.BUTTON_PRESS:
            return True
        along, depth = self._where(event)
        self._down, self.finger = True, self._is_finger(event)
        if self.hiding.target:
            self.on_edge()
            return True
        if self.finger:
            self.strength.target, self._new_place = 0.0, False
            self._hover(None)
        item = self.item_at(along)
        if event.button == 3:
            if item:
                self._open_menu(item, event)
            return True
        self.pressed, self._start, self._button = item, (along, depth), event.button
        if item and event.button == 1:
            keep = event.copy()
            self._long = GLib.timeout_add(self.LONG_PRESS, self._long_press, item, keep)
        self._run()
        return True

    def _long_press(self, item, event):
        self._long = 0
        self.pressed = None
        self._open_menu(item, event)
        return False

    def _cancel_long(self):
        if self._long:
            GLib.source_remove(self._long)
            self._long = 0

    def _open_menu(self, item, event):
        self.on_menu(item, event)
        if self.menu_open:
            self.strength.target, self._new_place = 0.0, False
        self._hover(None)
        self._run()

    def menu_opened(self, menu):
        """Call this right before a Gtk.Menu of an item pops up."""
        self.menu_open = True
        menu.connect("deactivate", self._menu_closed)
        if self._down:
            def swallow(_menu, _event):
                self._down = False
                menu.disconnect(handler)
                return True
            handler = menu.connect("button-release-event", swallow)

    def _menu_closed(self, menu):
        self.menu_open = False
        GLib.idle_add(menu.destroy)
        self._leave()

    def _release(self, _widget, event):
        self._cancel_long()
        self._down, self._moves = False, (0, 0)
        item, self.pressed = self.pressed, None
        if self.dragged:
            self._end_drag()
        elif item and item is self.item_at(self._where(event)[0]):
            self.on_click(item, event)
        if self.finger:
            self._leave()
        self._run()
        return True

    def _scrolled(self, _widget, event):
        item = self.item_at(self._where(event)[0])
        _, _, turn = event.get_scroll_deltas()
        if not turn:
            turn = {Gdk.ScrollDirection.UP: -1, Gdk.ScrollDirection.DOWN: 1}.get(event.direction, 0)
        if item and turn:
            self.on_scroll(item, turn)
        return True

    # moving icons
    removing = False

    def _start_drag(self):
        self.dragged, self.pressed = self.pressed, None
        self.strength.target = 0.0
        self._hover(None)
        self._update_region()

    def _drag(self, along, depth):
        s = self.style
        self.drag_at = along
        lifted = depth - s["float"] - s["pad"] - s["icon"] / 2
        room = (self.top + (40 if self.flat else 220)) - s["float"] - s["pad"] - s["icon"]
        self.drag_depth = max(0, min(lifted, room)) if self.composited else 0
        self.removing = lifted > s["icon"] * 1.25
        for item, a, b in self.places()[0]:
            if item.movable and item is not self.dragged and a <= along < b:
                here, there = self.items.index(self.dragged), self.items.index(item)
                if (along > (a + b) / 2) == (there > here):
                    before = {i: x for i, x, _ in self.places()[0]}
                    self.items.insert(there, self.items.pop(here))
                    for other, x, _ in self.places()[0]:
                        other.shift.value += before[other] - x
                break
        self._run()

    def _end_drag(self):
        for item, a, b in self.places()[0]:
            if item is self.dragged:
                item.shift.value = self.drag_at - (a + b) / 2
        gone, self.dragged, self._region = self.dragged if self.removing else None, None, None
        self.removing = False
        self._update_region()
        if gone:
            self._run()
            return self.on_remove(gone.key)
        self.on_order([i.key for i in self.items if i.movable and i not in self.leaving])
        self._run()

    # window changes
    def _resized(self, _widget, box):
        self.wide, self.high = box.width, box.height
        self._region = self._drawn = self._frame = self._shape = None
        self._fit()
        self._update_region()
        self.queue_draw()

    def _rescaled(self, *_):
        for item in self.items:
            item.pictures.clear()
        self._label = None
        self.queue_draw()
