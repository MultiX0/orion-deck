#!/usr/bin/env python3
"""The mathematics of the dock: magnifying, springs, round corners, and where things stand in every style.
Needs a display (Wayland or X11)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "shell"))
import gi  # noqa: E402
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from orion_shell.dock_view import DockView, Item, Lens, Spring, rounded  # noqa: E402

SHAPES, EDGES = ("floating", "shelf", "bar", "islands", "minimal"), ("bottom", "top", "left", "right")


def things(count, signs=3):
    """A star, some programs and some signs, like in the real dock."""
    items = [Item("star", "Apps", lambda size, scale: None, group=0)]
    items += [Item(str(n), str(n), lambda size, scale: None) for n in range(count)]
    items += [Item("sign%d" % n, "sign", group=2, paint=lambda *a: None, measure=lambda view: 40) for n in range(signs)]
    return items


class View(unittest.TestCase):
    def test_lens_keeps_the_point_under_the_pointer(self):
        lens = Lens(1.6, 134)
        for pointer in range(0, 600, 7):
            self.assertAlmostEqual(lens(pointer, pointer), pointer)

    def test_lens_never_changes_the_order(self):
        for zoom in (1.0, 1.3, 1.6, 2.0, 2.5):
            lens = Lens(zoom, 134)
            for strength in (0, .3, 1):
                drawn = [lens(x, 300, strength) for x in range(0, 600)]
                self.assertTrue(all(b - a > 0.99 for a, b in zip(drawn, drawn[1:])))

    def test_lens_moves_far_places_by_grow(self):
        lens = Lens(1.6, 134)
        self.assertAlmostEqual(lens(600, 300) - 600, lens.grow)
        self.assertAlmostEqual(0 - lens(0, 300), lens.grow)

    def test_middle_icon_has_the_full_zoom(self):
        lens = Lens(1.5, 134)
        self.assertAlmostEqual((lens(300.5, 300) - lens(299.5, 300)), 1.5, 3)

    def test_spring_arrives_without_swinging_over(self):
        for dt in (1 / 240, 1 / 60, 1 / 25, 0.05):
            spring, values = Spring(0.0, 20), []
            spring.target = 1.0
            while spring.step(dt):
                values.append(spring.value)
            self.assertEqual(spring.value, 1.0)
            self.assertLessEqual(max(values), 1.0)
            self.assertLess(len(values) * dt, 0.6)
            self.assertFalse(spring.step(dt))

    def test_round_corners(self):
        for box in ((10, 20, 300, 64, 16), (0, 0, 5, 64, 16), (0, 0, 40, 10, 30), (3.4, 2.6, 80.2, 30.7, 0)):
            rows = rounded(*box)
            self.assertTrue(rows and all(w > 0 and h > 0 for _, _, w, h in rows))
            self.assertEqual(min(y for _, y, _, _ in rows), round(box[1]))
        self.assertEqual(rounded(0, 0, 5, 0, 4), [])

    def view(self, edge, length, items, **style):
        view = DockView(edge, dict(icon=40, pad=7, float=6, **style))
        self.addCleanup(view.destroy)
        view.wide = view.high = length
        view.set_items(items)
        return view, *view.places()

    def test_layout_is_centred_and_ends_in_whole_pixels(self):
        for shape in ("floating", "shelf", "islands", "minimal"):
            for edge in EDGES:
                _, rows, plates = self.view(edge, 1001, things(5), shape=shape)
                self.assertLessEqual(abs(plates[0][0] + plates[-1][1] - 1001), 1, (shape, edge))
                self.assertTrue(all(a == int(a) for _, a, _ in rows), (shape, edge))

    def test_bar_fills_the_edge_with_the_star_and_the_signs_at_its_ends(self):
        _, rows, plates = self.view("bottom", 1280, things(5), shape="bar")
        self.assertEqual([p[:2] for p in plates], [(0, 1280)])
        self.assertLess(rows[0][1], 8)
        self.assertGreater(rows[-1][2], 1272)
        middle = [(a + b) / 2 for item, a, b in rows if item.group == 1]
        self.assertAlmostEqual(sum(middle) / len(middle), 640, delta=1)

    def test_islands_do_not_touch(self):
        _, _, plates = self.view("bottom", 1280, things(5), shape="islands")
        self.assertEqual(len(plates), 3)
        self.assertTrue(all(after[0] - before[1] >= 8 for before, after in zip(plates, plates[1:])))

    def test_nothing_overlaps_in_any_style(self):
        for shape in SHAPES:
            for edge, length in (("bottom", 800), ("left", 456), ("top", 1280), ("right", 1000)):
                for count in (1, 5, 9, 16):
                    _, rows, _ = self.view(edge, length, things(count), shape=shape)
                    for (_, _, end), (_, start, _) in zip(rows, rows[1:]):
                        self.assertLessEqual(end, start + 0.01, (shape, edge, count))

    def test_many_icons_fit_also_when_magnified(self):
        for shape in SHAPES:
            for edge, length in (("bottom", 800), ("left", 444), ("bottom", 1280), ("left", 1000)):
                for count in (1, 4, 9, 15):
                    view, _, plates = self.view(edge, length, things(count), shape=shape)
                    self.assertGreaterEqual(plates[0][0] - view.lens.grow, -1, (shape, edge, length, count, view.style["icon"]))
                    self.assertLessEqual(plates[-1][1] + view.lens.grow, length + 1, (shape, edge, length, count, view.style["icon"]))
                    self.assertGreaterEqual(view.style["icon"], 11)
                    if count <= 4 and length >= 800:
                        self.assertEqual((view.style["icon"], view.style["gap"]), (40, 8))


if __name__ == "__main__":
    unittest.main(warnings="ignore")
