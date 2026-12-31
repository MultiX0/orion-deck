#!/usr/bin/env python3
"""The window list of a wlroots desktop (labwc, sway, wayfire...) in plain Python.

Speaks the Wayland wire protocol over the compositor's unix socket: no packages, no ctypes.
Used interfaces: wl_display, wl_registry, wl_callback, wl_output, wl_seat,
zwlr_foreign_toplevel_manager_v1 and its handles (all versions, 1 to 3).

    wins = Toplevels(on_change)          # on_change(kind, window, fields)
    wins.attach()                        # GLib main loop, connects again after a lost compositor
    wins.windows[0].activate()

kind is "added", "changed", "removed", "ready" (list complete after a connect) or "lost".
fields says what changed: a set out of title, app_id, states, outputs, parent.

From a shell:  wl_toplevels.py list | json | watch | activate|minimize|unminimize|maximize|
               unmaximize|fullscreen|unfullscreen|close <app_id or number>
"""
import os
import socket
import struct

MANAGER = "zwlr_foreign_toplevel_manager_v1"
STATES = {0: "maximized", 1: "minimized", 2: "activated", 3: "fullscreen"}
SERVER_IDS = 0xFF000000
_U32 = struct.Struct("=I")
_I32 = struct.Struct("=i")
_HEAD = struct.Struct("=II")


class WireError(Exception):
    """The compositor closed the connection, reported an error or sent something broken."""


class Args:
    """Reads the arguments of one event."""
    __slots__ = ("data", "pos")

    def __init__(self, data):
        self.data, self.pos = data, 0

    def uint(self):
        value, = _U32.unpack_from(self.data, self.pos)
        self.pos += 4
        return value

    def int(self):
        value, = _I32.unpack_from(self.data, self.pos)
        self.pos += 4
        return value

    def array(self):
        size = self.uint()
        value = self.data[self.pos:self.pos + size]
        if len(value) != size:
            raise WireError("an array runs past the end of its message")
        self.pos += (size + 3) & ~3
        return value

    def string(self):
        value = self.array()
        return value[:-1].decode("utf-8", "replace") if value else None


def message(obj, opcode, *args):
    """One request. int = int, uint, object or new_id; str = string; None = null object."""
    out = bytearray(8)
    for arg in args:
        if isinstance(arg, str):
            raw = arg.encode() + b"\0"
            out += _U32.pack(len(raw)) + raw + bytes(-len(raw) % 4)
        else:
            out += _U32.pack((arg or 0) & 0xFFFFFFFF)
    _HEAD.pack_into(out, 0, obj, len(out) << 16 | opcode)
    return out


class Connection:
    """One client connection: object numbers, buffers, sending and receiving."""

    def __init__(self, display=None, sock=None):
        if sock is None:
            name = display or os.environ.get("WAYLAND_DISPLAY") or "wayland-0"
            path = os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/run/user/%d" % os.getuid()), name)
            sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            try:
                sock.connect(path)
            except OSError:
                sock.close()
                raise
        sock.setblocking(False)
        self.sock = sock
        self.objects = {1: self._display_event}
        self._free, self._next = [], 2
        self._in, self._out = bytearray(), bytearray()

    def fileno(self):
        return self.sock.fileno()

    def close(self):
        self.sock.close()
        self.objects.clear()

    # sending
    def new(self, handler):
        """A new object number. Freed numbers must be used again, the rest in order without gaps."""
        if self._free:
            number = self._free.pop()
        else:
            number, self._next = self._next, self._next + 1
        self.objects[number] = handler
        return number

    def send(self, obj, opcode, *args):
        self._out += message(obj, opcode, *args)

    def flush(self):
        """Send what is waiting. Returns False when the socket is full (call again when writable)."""
        while self._out:
            try:
                sent = self.sock.send(self._out, socket.MSG_NOSIGNAL)
            except (BlockingIOError, InterruptedError):
                return False
            except OSError as err:
                raise WireError("sending failed: %s" % err) from err
            del self._out[:sent]
        return True

    # receiving
    def read(self):
        """Take in everything the socket holds and run the handlers of all complete messages."""
        while True:
            try:
                # recv() without recvmsg(): file descriptors sent along are closed by the kernel
                data = self.sock.recv(65536)
            except (BlockingIOError, InterruptedError):
                break
            except OSError as err:
                raise WireError("reading failed: %s" % err) from err
            if not data:
                raise WireError("the compositor closed the connection")
            self._in += data
            self._dispatch()
            if len(data) < 65536:
                break

    def _dispatch(self):
        buf, pos = self._in, 0
        try:
            while len(buf) - pos >= 8:
                obj, word = _HEAD.unpack_from(buf, pos)
                size, opcode = word >> 16, word & 0xFFFF
                if size < 8:
                    raise WireError("message with size %d" % size)
                if len(buf) - pos < size:
                    break
                body, pos = bytes(buf[pos + 8:pos + size]), pos + size
                handler = self.objects.get(obj)
                if handler:
                    try:
                        handler(opcode, Args(body))
                    except struct.error as err:
                        raise WireError("short message for object %d: %s" % (obj, err)) from err
        finally:
            del buf[:pos]

    def _display_event(self, opcode, args):
        if opcode == 0:
            obj, code, text = args.uint(), args.uint(), args.string()
            raise WireError("protocol error %d on object %d: %s" % (code, obj, text))
        if opcode == 1:
            number = args.uint()
            self.objects.pop(number, None)
            if number < SERVER_IDS:
                self._free.append(number)

    def sync(self, done):
        """Call done() when the compositor has worked through everything sent before."""
        self.send(1, 0, self.new(lambda opcode, args: done()))


class Window:
    """One window. Properties change only when the compositor says "done", so they always fit together."""

    def __init__(self, owner, number):
        self._owner, self._number, self._next = owner, number, {}
        self.key = owner._count = owner._count + 1
        self.app_id, self.title = "", ""
        self.states, self.outputs, self.parent = frozenset(), frozenset(), None
        self.known = self.closed = False

    activated = property(lambda self: "activated" in self.states)
    minimized = property(lambda self: "minimized" in self.states)
    maximized = property(lambda self: "maximized" in self.states)
    fullscreen = property(lambda self: "fullscreen" in self.states)

    def __repr__(self):
        return "<Window %d %s %r %s %s>" % (self.key, self.app_id, self.title,
                                            sorted(self.states), sorted(self.outputs))

    def _event(self, opcode, args):
        owner, new = self._owner, self._next
        if opcode == 0:
            new["title"] = args.string() or ""
        elif opcode == 1:
            new["app_id"] = args.string() or ""
        elif opcode in (2, 3):
            name = args.uint()
            seen = set(new.get("_outputs", self._raw_outputs))
            (seen.add if opcode == 2 else seen.discard)(name)
            new["_outputs"] = frozenset(seen)
        elif opcode == 4:
            raw = args.array()
            numbers = struct.unpack("=%dI" % (len(raw) // 4), raw[:len(raw) // 4 * 4])
            new["states"] = frozenset(STATES[n] for n in numbers if n in STATES)
        elif opcode == 5:
            self._apply()
        elif opcode == 6:
            owner._request(self, 7)
            owner._gone(self)
        elif opcode == 7:
            number = args.uint()
            new["parent"] = owner._by_number.get(number)

    _raw_outputs = frozenset()

    def _apply(self):
        new, self._next = self._next, {}
        if "_outputs" in new:
            self._raw_outputs = new.pop("_outputs")
            new["outputs"] = self._owner._names(self._raw_outputs)
        fields = {name for name, value in new.items() if getattr(self, name) != value}
        for name in fields:
            setattr(self, name, new[name])
        if not self.known:
            self.known = True
            self._owner._emit("added", self, fields)
        elif fields:
            self._owner._emit("changed", self, fields)

    # what a dock can do with a window
    def activate(self):
        self._owner._request(self, 4, self._owner._seat)  # labwc: also restores and raises it

    def close(self):
        self._owner._request(self, 5)

    def maximize(self, on=True):
        self._owner._request(self, 0 if on else 1)

    def minimize(self, on=True):
        self._owner._request(self, 2 if on else 3)

    def set_fullscreen(self, on=True):
        if self._owner._version >= 2:
            self._owner._request(self, *((8, 0) if on else (9,)))


class Toplevels:
    """All windows of the desktop."""

    def __init__(self, on_change=None, display=None):
        self.on_change, self.display = on_change, display
        self.connection = None
        self.supported = self.ready = False
        self._count = self._seat = self._version = 0
        self._by_number, self._outputs, self._sources = {}, {}, []
        self._retry, self._glib = 0, None

    @property
    def windows(self):
        """Windows in the order they were opened."""
        return sorted((w for w in self._by_number.values() if w.known), key=lambda w: w.key)

    @property
    def outputs(self):
        return sorted(name for _, name in self._outputs.values() if name)

    # connecting
    def connect(self, sock=None):
        """Connect and ask for the globals. Raises OSError when there is no compositor."""
        self.connection = conn = Connection(self.display, sock)
        self._globals, self._seat, self._manager = {}, 0, 0
        self._registry = conn.new(self._registry_event)
        conn.send(1, 1, self._registry)
        conn.sync(self._bind)
        self._flush()

    def _bind(self):
        """All globals are known. Outputs and the seat first, so that the window events can name them."""
        found = {}
        for name, (interface, version) in sorted(self._globals.items()):
            found.setdefault(interface, (name, version))
            if interface == "wl_output":
                self._bind_output(name, version)
        if "wl_seat" in found:
            self._seat = self.connection.new(lambda opcode, args: None)
            self._bind_global(found["wl_seat"][0], "wl_seat", 1, self._seat)
        self.supported = MANAGER in found
        if self.supported:
            name, version = found[MANAGER]
            self._version = min(version, 3)
            self._manager = self.connection.new(self._manager_event)
            self._bind_global(name, MANAGER, self._version, self._manager)
        self.connection.sync(self._complete)
        self._flush()

    def _complete(self):
        self.ready = True
        self._emit("ready", None, frozenset())

    def _bind_global(self, name, interface, version, number):
        # the only request with an untyped new_id: interface name and version travel with it
        self.connection.send(self._registry, 0, name, interface, version, number)

    def _bind_output(self, name, version):
        def event(opcode, args):
            if opcode == 4 and number in self._outputs:
                self._outputs[number][1] = args.string() or ""
                for window in self._by_number.values():
                    window.outputs = self._names(window._raw_outputs)
        number = self.connection.new(event)
        self._outputs[number] = [name, "output-%d" % name]
        self._bind_global(name, "wl_output", min(version, 4), number)

    def _registry_event(self, opcode, args):
        if opcode == 0:
            name, interface, version = args.uint(), args.string(), args.uint()
            self._globals[name] = (interface, version)
            if self.ready and interface == "wl_output":
                self._bind_output(name, version)
                self._flush()
        elif opcode == 1:
            name = args.uint()
            self._globals.pop(name, None)
            for number, (output, _) in list(self._outputs.items()):
                if output == name:
                    del self._outputs[number]
                    for window in list(self._by_number.values()):
                        if number in window._raw_outputs:
                            window._raw_outputs -= {number}
                            window.outputs = self._names(window._raw_outputs)
                            if window.known:
                                self._emit("changed", window, {"outputs"})

    def _manager_event(self, opcode, args):
        if opcode == 0:
            number = args.uint()
            window = Window(self, number)
            self._by_number[number] = window
            self.connection.objects[number] = window._event
        elif opcode == 1:
            self.supported = False

    def _names(self, numbers):
        return frozenset(self._outputs[n][1] for n in numbers if n in self._outputs)

    # changes
    def _gone(self, window):
        window.closed = True
        if self._by_number.get(window._number) is window:
            del self._by_number[window._number]
            if self.connection:
                self.connection.objects.pop(window._number, None)
        for other in self._by_number.values():
            if other.parent is window:
                other.parent = None
        if window.known:
            self._emit("removed", window, frozenset())

    def _emit(self, kind, window, fields):
        if self.on_change:
            try:
                self.on_change(kind, window, fields)
            except Exception:
                import traceback
                traceback.print_exc()

    def _request(self, window, opcode, *args):
        if not window.closed and self.connection:
            self.connection.send(window._number, opcode, *args)
            self._flush()

    # moving data
    def _flush(self):
        if not self.connection.flush() and self._glib and not self._out_source:
            self._out_source = self._watch(self._glib.IOCondition.OUT, self._writable)

    def dispatch(self):
        """Read and handle what has arrived. Raises WireError when the connection is gone."""
        self.connection.read()
        if self.connection:
            self._flush()

    def roundtrip(self, timeout=5):
        """Without a main loop: wait until the compositor has answered everything sent so far."""
        import select
        done = []
        if not self.ready:
            keep, self.on_change = self.on_change, None
            try:
                while not self.ready:
                    self._wait(select, timeout)
            finally:
                self.on_change = keep
        self.connection.sync(lambda: done.append(1))
        while not done:
            self._wait(select, timeout)

    def _wait(self, select, timeout):
        self.connection.flush()
        if not select.select([self.connection], [], [], timeout)[0]:
            raise WireError("no answer from the compositor")
        self.connection.read()

    # GLib main loop
    _out_source = 0

    def attach(self):
        """Run inside the GLib main loop and connect again whenever the compositor comes back."""
        from gi.repository import GLib
        self._glib = GLib
        self._connect_later()

    def detach(self):
        for source in self._sources:
            self._glib.source_remove(source)
        self._sources, self._out_source = [], 0
        if self._retry:
            self._glib.source_remove(self._retry)
            self._retry = 0
        if self.connection:
            self.connection.close()
            self.connection = None

    def _watch(self, condition, callback):
        source = self._glib.unix_fd_add_full(self._glib.PRIORITY_DEFAULT, self.connection.fileno(),
                                             condition, callback)
        self._sources.append(source)
        return source

    def _connect_later(self, delay=250):
        self._retry = 0
        try:
            self.connect()
        except OSError:
            self._retry = self._glib.timeout_add(delay, self._connect_later, min(delay * 2, 4000))
            return False
        self._watch(self._glib.IOCondition.IN | self._glib.IOCondition.HUP | self._glib.IOCondition.ERR,
                    self._readable)
        return False

    def _readable(self, fd, condition):
        try:
            self.dispatch()
        except WireError as err:
            self._lost(err)
            return False
        return True

    def _writable(self, fd, condition):
        try:
            more = not self.connection.flush()
        except WireError:
            more = False
        if not more:
            self._sources.remove(self._out_source)
            self._out_source = 0
        return more

    def _lost(self, err):
        self.ready = self.supported = False
        self.error = str(err)
        self._sources = []
        if self._out_source:
            self._glib.source_remove(self._out_source)
            self._out_source = 0
        self.connection.close()
        self.connection = None
        for window in list(self._by_number.values()):
            self._gone(window)
        self._outputs.clear()
        self._emit("lost", None, frozenset())
        self._retry = self._glib.timeout_add(250, self._connect_later)


def main(argv):
    import json
    import sys
    command = argv[1] if len(argv) > 1 else "list"
    wins = Toplevels()
    if command == "watch":
        from gi.repository import GLib
        wins.on_change = lambda kind, win, fields: print(kind, win or "", " ".join(sorted(fields)), flush=True)
        wins.attach()
        return GLib.MainLoop().run()
    wins.connect()
    wins.roundtrip()
    if command in ("list", "json"):
        rows = [dict(number=w.key, app_id=w.app_id, title=w.title, states=sorted(w.states),
                     outputs=sorted(w.outputs), parent=w.parent and w.parent.key) for w in wins.windows]
        if command == "json":
            print(json.dumps(rows, ensure_ascii=False, indent=1))
        for row in rows if command == "list" else ():
            print("%(number)3d  %(app_id)-24s %(title)s" % row, row["states"], row["outputs"], sep="  ")
        return 0
    actions = {"activate": Window.activate, "close": Window.close,
               "minimize": Window.minimize, "unminimize": lambda w: w.minimize(False),
               "maximize": Window.maximize, "unmaximize": lambda w: w.maximize(False),
               "fullscreen": Window.set_fullscreen, "unfullscreen": lambda w: w.set_fullscreen(False)}
    if command not in actions or len(argv) < 3:
        print(__doc__, file=sys.stderr)
        return 2
    hits = [w for w in wins.windows if argv[2] in (str(w.key), w.app_id)]
    for window in hits:
        actions[command](window)
    wins.roundtrip()
    return 0 if hits else 1


if __name__ == "__main__":
    import sys
    sys.exit(main(sys.argv))
