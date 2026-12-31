"""Drawing with pycairo in GTK 3 without the package python3-gi-cairo.

Raspberry Pi OS has python3-gi and python3-cairo, but not the bridge between them. Without it every
GTK call that passes a cairo object fails ("Couldn't find foreign struct converter for 'cairo.Context'"):
the "draw" signal, do_draw(), input_shape_combine_region(), PangoCairo, Gdk.cairo_*. The libraries
themselves are there, so these few calls go to them directly.

    connect_draw(widget, paint)          # paint(cr): cr is a normal cairo.Context
    text(cr, layout, x, y)               # a Pango layout from widget.create_pango_layout(), any Context
    set_input_region(window, rects)      # clicks outside of the rectangles go to what is below
    set_shape(window, rects)             # X11 without a compositor: the window only exists there
    pixbuf_surface(pixbuf, scale)        # sharp image surface for one device scale
"""
import ctypes
import io

import cairo
from gi.repository import GdkPixbuf  # noqa: F401  (loads the typelib that Gtk hands out pixbufs from)

_ptr = ctypes.c_void_p
_gtk = ctypes.CDLL("libgtk-3.so.0")
_gobject = ctypes.CDLL("libgobject-2.0.so.0")
_cairo = ctypes.CDLL("libcairo.so.2")
_pango = ctypes.CDLL("libpangocairo-1.0.so.0")


class _Rect(ctypes.Structure):
    _fields_ = [("x", ctypes.c_int), ("y", ctypes.c_int), ("width", ctypes.c_int), ("height", ctypes.c_int)]


def _declare(lib, name, result, *args):
    function = getattr(lib, name)
    function.restype, function.argtypes = result, args
    return function


_connect = _declare(_gobject, "g_signal_connect_data", ctypes.c_ulong, _ptr, ctypes.c_char_p, _ptr, _ptr, _ptr, ctypes.c_int)
_cairo_reference = _declare(_cairo, "cairo_reference", _ptr, _ptr)
_region_new = _declare(_cairo, "cairo_region_create", _ptr)
_region_add = _declare(_cairo, "cairo_region_union_rectangle", ctypes.c_int, _ptr, ctypes.POINTER(_Rect))
_region_free = _declare(_cairo, "cairo_region_destroy", None, _ptr)
_input_shape = _declare(_gtk, "gtk_widget_input_shape_combine_region", None, _ptr, _ptr)
_shape = _declare(_gtk, "gtk_widget_shape_combine_region", None, _ptr, _ptr)
_show_layout = _declare(_pango, "pango_cairo_show_layout", None, _ptr, _ptr)

_capsule = _declare(ctypes.pythonapi, "PyCapsule_GetPointer", _ptr, ctypes.py_object, ctypes.c_char_p)
# the C interface of pycairo is a table of pointers: [0] type of Context, [1] Context_FromContext()
_table = ctypes.cast(_capsule(cairo.CAPI, b"cairo.CAPI"), ctypes.POINTER(_ptr))
_context_from = ctypes.PYFUNCTYPE(ctypes.py_object, _ptr, _ptr, _ptr)(_table[1])
_DRAW = ctypes.CFUNCTYPE(ctypes.c_int, _ptr, _ptr, _ptr)


def pointer(gobject):
    """The address of the C object behind a GObject from gi (the same number as hash() on 64 bit)."""
    return _capsule(gobject.__gpointer__, None)


def _raw(cr):
    """The cairo_t behind a pycairo Context: the first field after the object header."""
    return _ptr.from_address(id(cr) + object.__basicsize__)


def text(cr, layout, x, y):
    cr.move_to(x, y)
    _show_layout(_raw(cr), pointer(layout))


def connect_draw(widget, paint):
    """Call paint(cr) in the widget's "draw" signal. Nothing else is drawn when it returns True."""
    def draw(_widget, raw, _data):
        cr = _context_from(_cairo_reference(raw), _table[0], None)
        return 1 if paint(cr) else 0
    callback = _DRAW(draw)
    keep = getattr(widget, "_draw_callbacks", None) or []
    widget._draw_callbacks = keep + [callback]
    return _connect(pointer(widget), b"draw", ctypes.cast(callback, _ptr), None, None, 0)


def set_input_region(widget, rects):
    """Only these (x, y, width, height) take clicks; an empty list lets everything through; None = whole window."""
    _with_region(_input_shape, widget, rects)


def set_shape(widget, rects):
    """Cut the window to these rectangles: for a screen that cannot show transparency."""
    _with_region(_shape, widget, rects)


def _with_region(call, widget, rects):
    if rects is None:
        return call(pointer(widget), None)
    region = _region_new()
    for rect in rects:
        _region_add(region, _Rect(*(int(v) for v in rect)))
    call(pointer(widget), region)
    _region_free(region)


def pixbuf_surface(pixbuf, scale=1):
    """A cairo image surface with the pixels of a pixbuf that was made for this device scale."""
    ok, data = pixbuf.save_to_bufferv("png", ["compression"], ["0"])
    surface = cairo.ImageSurface.create_from_png(io.BytesIO(data))
    surface.set_device_scale(scale, scale)
    return surface
