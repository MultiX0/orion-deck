"""Makes a Gtk.Window part of the desktop: dock, launcher, pop-up.

Wayland: layer shell through libgtk-layer-shell.so.0 (on Raspberry Pi OS; its gir package is not).
X11:     a dock window with a reserved strip (_NET_WM_STRUT_PARTIAL), placed by hand.
Neither: an ordinary window without borders.

    layer = attach(window, "orion-dock", edges=("bottom",), margins={"bottom": 0}, reserve=70)
    layer.reserve(0); layer.keyboard("exclusive"); layer.monitor("DSI-2"); layer.margins(bottom=-60)

Rules: attach() must run before the window is shown (after realize() is still fine). Afterwards the
size comes only from set_size_request(): set_default_size() and resize() are ignored by layer shell.
With one edge the window is centred along it; with both side edges as well it fills the edge.

monitor: the name of an output, or "" for the first one: such a window stays for ever. When its monitor is
unplugged it moves to another one, and back when the monitor returns. Without this care the window is lost:
the compositor does not tell, the program runs on and nothing is on the screen.
None: the compositor takes the output in use. For windows that are only opened for a moment.
"""
import ctypes

from gi.repository import Gdk, GLib, Gtk

from .gtk_cairo import connect_draw, pointer, set_input_region

EDGES = {"left": 0, "right": 1, "top": 2, "bottom": 3}
ACROSS = {"left": "right", "right": "left", "top": "bottom", "bottom": "top"}
LAYERS = {"background": 0, "bottom": 1, "top": 2, "overlay": 3}
KEYBOARD = {"none": 0, "exclusive": 1, "on_demand": 2}


def only_edge(edges):
    """The edge a window lies along: "bottom" for ("bottom", "left", "right"). None for corners and full screen."""
    alone = [e for e in edges if ACROSS[e] not in edges]
    return alone[0] if len(alone) == 1 else None


def is_wayland():
    return "Wayland" in type(Gdk.Display.get_default()).__name__


def _library():
    """libgtk-layer-shell, or None when it is missing or the compositor has no layer shell (GNOME, X11)."""
    if not is_wayland():
        return None
    try:
        lib = ctypes.CDLL("libgtk-layer-shell.so.0")
    except OSError:
        return None
    for name, args in (("init_for_window", 0), ("set_namespace", 1), ("set_layer", 1), ("set_anchor", 2),
                       ("set_margin", 2), ("set_exclusive_zone", 1), ("set_keyboard_mode", 1), ("set_monitor", 1)):
        kind = {"set_namespace": ctypes.c_char_p, "set_monitor": ctypes.c_void_p}.get(name, ctypes.c_int)
        function = getattr(lib, "gtk_layer_" + name)
        function.argtypes, function.restype = [ctypes.c_void_p] + [kind] * args, None
    return lib if lib.gtk_layer_is_supported() else None


def has_layers():
    """Can windows lie on the desktop like a bar here? Only on Wayland, and not on GNOME."""
    return _library() is not None


class _Plain:
    """No desktop support at all: a normal window. Also the common part of the other two."""
    kind = "plain"

    def __init__(self, window, namespace):
        self.window = window
        self._edges, self._margins, self._reserve = (), {}, 0
        self._wanted = self._monitor = None  # name, Gdk.Monitor
        self._timer, self._closed = 0, False
        window.set_decorated(False)
        window.set_skip_taskbar_hint(True)
        window.set_skip_pager_hint(True)
        window.connect("delete-event", self._delete)
        display = window.get_display()
        links = [display.connect(name, self._soon) for name in ("monitor-added", "monitor-removed")]
        window.connect("destroy", lambda *_: [display.disconnect(link) for link in links])

    def edges(self, *names):
        self._edges = names
        self._apply()

    def margins(self, **pixels):
        self._margins.update(pixels)
        self._apply()

    def reserve(self, pixels):
        """Space that maximised and tiled windows leave free. 0 = none; -1 = also ignore other panels."""
        self._reserve = pixels
        self._apply()

    def monitor(self, name):
        self._wanted = name
        self._settle()

    def _soon(self, *_):
        if self._timer:
            GLib.source_remove(self._timer)
        self._timer = GLib.timeout_add(250, self._settle)

    def _settle(self):
        self._timer = 0
        monitor = None
        if self._wanted is not None:
            monitor = monitor_named(self._wanted) or self.window.get_display().get_monitor(0)
        if monitor != self._monitor:
            self._move(monitor)
        self._monitor = monitor
        if self._closed:
            self._closed = False
            self.window.show()
        return False

    def _delete(self, window, _event):
        """The compositor took the window away ("closed"). GTK would destroy it for good."""
        window.hide()
        if self._wanted is not None:
            self._closed = True
            self._soon()
        return True

    def _move(self, monitor):
        self._monitor = monitor
        self._apply()

    def layer(self, name):
        pass

    def keyboard(self, mode):
        pass

    def _apply(self):
        pass


class _Wayland(_Plain):
    kind = "layer-shell"

    def __init__(self, window, namespace, lib):
        self._lib, self._ptr, self._sent, self._name = lib, pointer(window), {}, namespace
        self._space, self._drawn, self._is_space = None, False, False
        lib.gtk_layer_init_for_window(self._ptr)
        lib.gtk_layer_set_namespace(self._ptr, namespace.encode())
        super().__init__(window, namespace)

    def _call(self, key, name, *args):
        if self._sent.get(key) != args:
            self._sent[key] = args
            getattr(self._lib, "gtk_layer_" + name)(self._ptr, *args)

    def layer(self, name):
        self._call("layer", "set_layer", LAYERS[name])

    def keyboard(self, mode):
        self._call("keyboard", "set_keyboard_mode", KEYBOARD[mode])

    def _move(self, monitor):
        self._lib.gtk_layer_set_monitor(self._ptr, pointer(monitor) if monitor else None)
        if self._space:
            self._space.monitor(self._wanted)

    def _apply(self):
        edge, zone, back = only_edge(self._edges), self._reserve, 0
        if edge and zone > 0 and not self._is_space:
            space = self._keep_free(zone)
            zone, back = 0, zone if space._drawn or not self.window.get_mapped() else 0
        elif self._space:
            self._space.window.hide()
            self._space._drawn = False
        for name, number in EDGES.items():
            margin = self._margins.get(name, 0) - (back if name == edge else 0)
            self._call("edge" + name, "set_anchor", number, int(name in self._edges))
            self._call("margin" + name, "set_margin", number, int(margin))
        self._call("reserve", "set_exclusive_zone", int(zone))

    def _keep_free(self, pixels):
        """The strip is kept free by a second, invisible window on the lowest layer, and a negative margin puts
        the dock back into it. If a window on the top layer reserves space itself, it is placed before the bar
        (which is on the bottom layer): a dock at the side makes the bar shorter, one at the top pushes it down."""
        if self._space is None:
            window = Gtk.Window()
            transparent(window)
            window.set_size_request(1, 1)
            set_input_region(window, [])
            space = self._space = _Wayland(window, self._name + "-space", self._lib)
            space._is_space = True
            space.layer("background")
            space.monitor(self._wanted)

            def drawn(cr):
                cr.set_operator(0)  # cairo.OPERATOR_CLEAR
                cr.paint()
                if not space._drawn:
                    space._drawn = True
                    GLib.idle_add(self._apply)
                return True
            connect_draw(window, drawn)
            self.window.connect("destroy", lambda *_: window.destroy())
        self._space._reserve = pixels
        self._space.edges(*self._edges)
        self._space.window.show()
        return self._space


class _X11(_Plain):
    kind = "x11"

    def __init__(self, window, namespace):
        super().__init__(window, namespace)
        window.set_type_hint(Gdk.WindowTypeHint.DOCK)
        window.set_wmclass(namespace, namespace)
        window.set_keep_above(True)
        window.set_accept_focus(False)
        window.stick()
        gdk = ctypes.CDLL("libgdk-3.so.0")
        self._intern, self._change = gdk.gdk_atom_intern, gdk.gdk_property_change
        self._intern.restype, self._intern.argtypes = ctypes.c_void_p, [ctypes.c_char_p, ctypes.c_int]
        self._change.restype = None
        self._change.argtypes = [ctypes.c_void_p] * 3 + [ctypes.c_int] * 2 + [ctypes.c_void_p, ctypes.c_int]
        self._strut = None
        window.connect("size-allocate", lambda *_: self._apply())
        window.connect("realize", lambda *_: self._apply())
        window.get_screen().connect("monitors-changed", lambda *_: self._apply())

    def layer(self, name):
        self.window.set_keep_above(name in ("top", "overlay"))
        self.window.set_keep_below(name in ("background", "bottom"))

    def keyboard(self, mode):
        self.window.set_accept_focus(mode != "none")
        if mode == "exclusive" and self.window.get_mapped():
            self.window.present()

    def _apply(self):
        window = self.window.get_window()
        if window is None:
            return
        display = self.window.get_display()
        monitor = self._monitor or display.get_primary_monitor() or display.get_monitor(0)
        if monitor is None:
            return
        area, (width, height) = monitor.get_geometry(), self.window.get_size()
        margin = lambda name: self._margins.get(name, 0)  # noqa: E731
        size = width, height
        if "left" in self._edges and "right" in self._edges:
            width = area.width - margin("left") - margin("right")
        if "top" in self._edges and "bottom" in self._edges:
            height = area.height - margin("top") - margin("bottom")
        if size != (width, height):
            self.window.resize(width, height)
        x, y = area.x + (area.width - width) // 2, area.y + (area.height - height) // 2
        if "left" in self._edges:
            x = area.x + margin("left")
        elif "right" in self._edges:
            x = area.x + area.width - width - margin("right")
        if "top" in self._edges:
            y = area.y + margin("top")
        elif "bottom" in self._edges:
            y = area.y + area.height - height - margin("bottom")
        self.window.move(x, y)
        self._set_strut(window, area)

    def _set_strut(self, window, area):
        """Left, right, top, bottom, then where along the edge. Counted from the edge of the whole screen."""
        screen, strut = self.window.get_screen(), [0] * 12
        size = max(0, self._reserve)
        edge = only_edge(self._edges)
        if size and edge:
            n, scale = EDGES[edge], self.window.get_scale_factor()
            beyond = {"left": area.x, "top": area.y, "right": screen.get_width() - area.x - area.width,
                      "bottom": screen.get_height() - area.y - area.height}[edge]
            start, length = (area.x, area.width) if n > 1 else (area.y, area.height)
            strut[n] = (size + self._margins.get(edge, 0) + beyond) * scale
            strut[4 + 2 * n], strut[5 + 2 * n] = start * scale, (start + length) * scale - 1
        if strut == self._strut:
            return
        self._strut = strut
        for name, count in ((b"_NET_WM_STRUT_PARTIAL", 12), (b"_NET_WM_STRUT", 4)):
            data = (ctypes.c_long * count)(*strut[:count])
            self._change(pointer(window), self._intern(name, 0), self._intern(b"CARDINAL", 0), 32, 0,
                         ctypes.cast(data, ctypes.c_void_p), count)


def attach(window, namespace, layer="top", edges=(), margins=None, reserve=0, keyboard="none", monitor=None):
    lib = _library()
    if lib:
        made = _Wayland(window, namespace, lib)
    elif is_wayland():
        made = _Plain(window, namespace)
    else:
        made = _X11(window, namespace)
    made.layer(layer)
    made.keyboard(keyboard)
    made._margins.update(margins or {})
    made._reserve = reserve
    made.edges(*edges)
    made.monitor(monitor)
    return made


def monitor_named(name):
    """The Gdk.Monitor of an output name like "DSI-2" or "HDMI-A-1" (None when it is not there)."""
    display, screen = Gdk.Display.get_default(), Gdk.Screen.get_default()
    for number in range(display.get_n_monitors()):
        if screen.get_monitor_plug_name(number) == name:
            return display.get_monitor(number)
    return None


def monitor_name(gdk_monitor):
    display, screen = Gdk.Display.get_default(), Gdk.Screen.get_default()
    for number in range(display.get_n_monitors()):
        if display.get_monitor(number) == gdk_monitor:
            return screen.get_monitor_plug_name(number)
    return None


def transparent(window):
    """Give the window an alpha channel. False when nothing would show it (X11 without a compositor)."""
    screen = window.get_screen()
    visual = screen.get_rgba_visual()
    if visual:
        window.set_visual(visual)
    window.set_app_paintable(True)
    return bool(visual) and screen.is_composited()


assert Gtk.get_major_version() == 3
