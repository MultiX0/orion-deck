#!/usr/bin/env python3
"""The window list of an X11 desktop (openbox in the session rpd-x), same interface as wl_toplevels.py.

Speaks the X protocol over the server's unix socket and EWMH with the window manager. Raspberry Pi OS has
neither gir1.2-wnck-3.0 nor python3-xlib, and Xlib through ctypes ends the whole program on the first
error about a window that has just been closed; here such an error is only a reply that says "gone".

From a shell:  x11_windows.py list | watch | activate|minimize|unminimize|maximize|unmaximize|close <class or number>
"""
import collections
import os
import socket
import struct
import sys

ATOMS = """_NET_CLIENT_LIST _NET_ACTIVE_WINDOW _NET_WM_NAME _NET_WM_STATE _NET_WM_STATE_HIDDEN _NET_WM_STATE_FULLSCREEN
_NET_WM_STATE_MAXIMIZED_VERT _NET_WM_STATE_MAXIMIZED_HORZ _NET_WM_STATE_SKIP_TASKBAR _NET_WM_WINDOW_TYPE
_NET_WM_WINDOW_TYPE_DOCK _NET_WM_WINDOW_TYPE_DESKTOP _NET_CLOSE_WINDOW WM_CHANGE_STATE _NET_SUPPORTED""".split()
WM_NAME, WM_CLASS, WM_TRANSIENT_FOR = 39, 67, 68


class WireError(Exception):
    pass


class Connection:
    """One X client connection: requests go out numbered, replies are given to their callback."""

    def __init__(self, display=None):
        name = display or os.environ.get("DISPLAY") or ":0"
        host, _, rest = name.rpartition(":")
        number, _, screen = rest.partition(".")
        if host and host != "unix":
            raise OSError("only a local X server is supported, not %s" % name)
        self.sock = sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            sock.connect("/tmp/.X11-unix/X" + number)
        except OSError:
            sock.connect("\0/tmp/.X11-unix/X" + number)
        method, cookie = self._cookie(number)
        pad = lambda raw: raw + bytes(-len(raw) % 4)  # noqa: E731
        sock.sendall(struct.pack("=BxHHHHxx", 0x6C if sys.byteorder == "little" else 0x42, 11, 0,
                                 len(method), len(cookie)) + pad(method) + pad(cookie))
        head = self._exactly(8)
        body = self._exactly(struct.unpack_from("=H", head, 6)[0] * 4)
        if head[0] != 1:
            raise OSError("the X server refused: %s" % body[:head[1]].decode("latin-1"))
        vendor, formats = struct.unpack_from("=H", body, 16)[0], body[21]
        at = 32 + vendor + (-vendor % 4) + 8 * formats
        for _ in range(int(screen or 0)):
            depths, at = body[at + 39], at + 40
            for _ in range(depths):
                at += 8 + 24 * struct.unpack_from("=H", body, at + 2)[0]
        self.root = struct.unpack_from("=I", body, at)[0]
        sock.setblocking(False)
        self._in, self._out, self._count = bytearray(), bytearray(), 0
        self._waiting = collections.deque()
        self.on_event = lambda code, data: None

    def _cookie(self, number):
        path = os.environ.get("XAUTHORITY") or os.path.expanduser("~/.Xauthority")
        try:
            data = open(path, "rb").read()
        except OSError:
            return b"", b""
        host, at, best = socket.gethostname().encode(), 0, (b"", b"")
        while at + 2 <= len(data):
            family, at, parts = struct.unpack_from(">H", data, at)[0], at + 2, []
            for _ in range(4):
                size = struct.unpack_from(">H", data, at)[0]
                parts.append(data[at + 2:at + 2 + size])
                at += 2 + size
            if parts[1] in (b"", number.encode()) and parts[2] == b"MIT-MAGIC-COOKIE-1":
                if family == 65535 or (family == 256 and parts[0] == host):
                    return parts[2], parts[3]
                best = parts[2], parts[3]
        return best

    def _exactly(self, size):
        data = b""
        while len(data) < size:
            piece = self.sock.recv(size - len(data))
            if not piece:
                raise OSError("the X server closed the connection")
            data += piece
        return data

    def request(self, opcode, detail, body, callback=None):
        self._out += struct.pack("=BBH", opcode, detail, 1 + len(body) // 4) + body
        self._count = self._count + 1 & 0xFFFF
        if callback:
            self._waiting.append((self._count, callback))

    def flush(self):
        while self._out:
            try:
                sent = self.sock.send(self._out, socket.MSG_NOSIGNAL)
            except (BlockingIOError, InterruptedError):
                return False
            except OSError as err:
                raise WireError(str(err)) from err
            del self._out[:sent]
        return True

    def read(self):
        while True:
            try:
                data = self.sock.recv(65536)
            except (BlockingIOError, InterruptedError):
                break
            except OSError as err:
                raise WireError(str(err)) from err
            if not data:
                raise WireError("the X server closed the connection")
            self._in += data
            self._dispatch()

    def _dispatch(self):
        buf, at = self._in, 0
        while len(buf) - at >= 32:
            code, number = buf[at], struct.unpack_from("=H", buf, at + 2)[0]
            size = 32 + (struct.unpack_from("=I", buf, at + 4)[0] * 4 if code in (1, 35) else 0)
            if len(buf) - at < size:
                break
            data, at = bytes(buf[at:at + size]), at + size
            if code in (0, 1):
                while self._waiting and (number - self._waiting[0][0] & 0xFFFF) < 0x8000:
                    wanted, callback = self._waiting.popleft()
                    callback(data if code and wanted == number else None)
                    if wanted == number:
                        break
            else:
                self.on_event(code & 0x7F, data)
        del buf[:at]

    # requests
    def intern(self, name, callback):
        raw = name.encode()
        self.request(16, 0, struct.pack("=Hxx", len(raw)) + raw + bytes(-len(raw) % 4),
                     lambda d: callback(struct.unpack_from("=I", d, 8)[0] if d else 0))

    def get_property(self, window, atom, callback, length=1024):
        """callback(format, bytes) or callback(0, b"") when it does not exist."""
        def done(data):
            if data is None:
                return callback(None, b"")
            count, kind = struct.unpack_from("=I", data, 16)[0], data[1]
            callback(kind, data[32:32 + count * kind // 8])
        self.request(20, 0, struct.pack("=IIIII", window, atom, 0, 0, length), done)

    def select(self, window, mask):
        self.request(2, 0, struct.pack("=III", window, 0x800, mask))

    def client_message(self, window, atom, *values):
        """To the root window, for the window manager."""
        event = struct.pack("=BBHII5I", 33, 32, 0, window, atom, *(list(values) + [0] * 5)[:5])
        self.request(25, 0, struct.pack("=II", self.root, 0x180000) + event)


class Window:
    def __init__(self, owner, number):
        self._owner, self.key = owner, number
        self.app_id, self.title, self.instance = "", "", ""
        self.states, self.outputs, self.parent = frozenset(), frozenset(), None
        self.known = self.closed = self.skipped = False
        self._open = 0

    activated = property(lambda self: "activated" in self.states)
    minimized = property(lambda self: "minimized" in self.states)
    maximized = property(lambda self: "maximized" in self.states)
    fullscreen = property(lambda self: "fullscreen" in self.states)

    def __repr__(self):
        return "<Window 0x%x %s %r %s>" % (self.key, self.app_id, self.title, sorted(self.states))

    def activate(self):
        self._owner._tell(self, "_NET_ACTIVE_WINDOW", 2, 0, 0)

    def close(self):
        self._owner._tell(self, "_NET_CLOSE_WINDOW", 0, 2)

    def minimize(self, on=True):
        if on:
            self._owner._tell(self, "WM_CHANGE_STATE", 3)
        else:
            self.activate()

    def maximize(self, on=True):
        atoms = self._owner.atoms
        self._owner._tell(self, "_NET_WM_STATE", int(on), atoms["_NET_WM_STATE_MAXIMIZED_VERT"],
                          atoms["_NET_WM_STATE_MAXIMIZED_HORZ"], 2)

    def set_fullscreen(self, on=True):
        self._owner._tell(self, "_NET_WM_STATE", int(on), self._owner.atoms["_NET_WM_STATE_FULLSCREEN"], 0, 2)


class Toplevels:
    def __init__(self, on_change=None, display=None):
        self.on_change, self.display = on_change, display
        self.connection, self.atoms, self._windows = None, {}, {}
        self.supported = self.ready = False
        self.outputs, self._active, self._source = [], 0, 0

    @property
    def windows(self):
        return [w for w in self._windows.values() if w.known and not w.skipped]

    def connect(self):
        self.connection = con = Connection(self.display)
        con.on_event = self._event
        for name in ATOMS:
            con.intern(name, lambda atom, name=name: self.atoms.__setitem__(name, atom))
        con.select(con.root, 0x400000)
        con.get_property(con.root, 1, lambda *_: self._start())
        con.flush()

    def _start(self):
        def supported(kind, data):
            self.supported = bool(data)
        con = self.connection
        con.get_property(con.root, self.atoms["_NET_SUPPORTED"], supported)
        self._ask_active()
        self._ask_list()

    def _ask_list(self):
        con = self.connection
        con.get_property(con.root, self.atoms["_NET_CLIENT_LIST"], self._list, 4096)

    def _ask_active(self):
        def active(kind, data):
            self._active = struct.unpack_from("=I", data)[0] if len(data) >= 4 else 0
            for window in list(self._windows.values()):
                self._set(window, states=(window.states - {"activated"}) |
                          ({"activated"} if window.key == self._active else frozenset()))
        self.connection.get_property(self.connection.root, self.atoms["_NET_ACTIVE_WINDOW"], active)

    def _list(self, kind, data):
        numbers = struct.unpack("=%dI" % (len(data) // 4), data[:len(data) // 4 * 4])
        for number in [n for n in self._windows if n not in numbers]:
            window = self._windows.pop(number)
            window.closed = True
            if window.known and not window.skipped:
                self._emit("removed", window, frozenset())
        for number in numbers:
            if number not in self._windows:
                window = self._windows[number] = Window(self, number)
                self.connection.select(number, 0x400000)
                for atom in (WM_CLASS, WM_NAME, self.atoms["_NET_WM_NAME"], self.atoms["_NET_WM_STATE"],
                             self.atoms["_NET_WM_WINDOW_TYPE"], WM_TRANSIENT_FOR):
                    self._ask(window, atom)
        if not self.ready:
            self.connection.get_property(self.connection.root, 1, lambda *_: self._complete())

    def _complete(self):
        self.ready = True
        self._emit("ready", None, frozenset())

    def _ask(self, window, atom):
        window._open += 1

        def answer(kind, data):
            window._open -= 1
            if window.closed:
                return
            a = self.atoms
            if atom == WM_CLASS:
                parts = data.split(b"\0")
                if len(parts) > 1:
                    window.instance = parts[0].decode("latin-1")
                    self._set(window, app_id=parts[1].decode("latin-1"))
            elif atom == a["_NET_WM_NAME"] and data:
                window._utf8 = True
                self._set(window, title=data.decode("utf-8", "replace"))
            elif atom == WM_NAME and not getattr(window, "_utf8", False):
                self._set(window, title=data.decode("latin-1"))
            elif atom in (a["_NET_WM_STATE"], a["_NET_WM_WINDOW_TYPE"]):
                values = set(struct.unpack("=%dI" % (len(data) // 4), data[:len(data) // 4 * 4]))
                if atom == a["_NET_WM_WINDOW_TYPE"]:
                    window._panel = bool(values & {a["_NET_WM_WINDOW_TYPE_DOCK"], a["_NET_WM_WINDOW_TYPE_DESKTOP"]})
                else:
                    window._hint = a["_NET_WM_STATE_SKIP_TASKBAR"] in values
                    states = {"activated"} if window.key == self._active else set()
                    if a["_NET_WM_STATE_HIDDEN"] in values:
                        states.add("minimized")
                    if {a["_NET_WM_STATE_MAXIMIZED_VERT"], a["_NET_WM_STATE_MAXIMIZED_HORZ"]} <= values:
                        states.add("maximized")
                    if a["_NET_WM_STATE_FULLSCREEN"] in values:
                        states.add("fullscreen")
                    self._set(window, states=frozenset(states))
                window.skipped = getattr(window, "_panel", False) or getattr(window, "_hint", False)
            elif atom == WM_TRANSIENT_FOR and len(data) >= 4:
                self._set(window, parent=self._windows.get(struct.unpack_from("=I", data)[0]))
            if not window._open and not window.known:
                window.known = True
                if not window.skipped:
                    self._emit("added", window, {"app_id", "title", "states"})
        self.connection.get_property(window.key, atom, answer)

    def _set(self, window, **values):
        fields = {name for name, value in values.items() if getattr(window, name) != value}
        for name in fields:
            setattr(window, name, frozenset(values[name]) if name == "states" else values[name])
        if fields and window.known and not window.skipped:
            self._emit("changed", window, fields)

    def _event(self, code, data):
        if code != 28:
            return
        number, atom = struct.unpack_from("=II", data, 4)
        if number == self.connection.root:
            if atom == self.atoms.get("_NET_CLIENT_LIST"):
                self._ask_list()
            elif atom == self.atoms.get("_NET_ACTIVE_WINDOW"):
                self._ask_active()
        elif number in self._windows and atom in (WM_CLASS, WM_NAME, WM_TRANSIENT_FOR, *self.atoms.values()):
            self._ask(self._windows[number], atom)

    def _emit(self, kind, window, fields):
        if self.on_change:
            try:
                self.on_change(kind, window, fields)
            except Exception:
                import traceback
                traceback.print_exc()

    def _tell(self, window, name, *values):
        if not window.closed:
            self.connection.client_message(window.key, self.atoms[name], *values)
            self.connection.flush()

    def roundtrip(self, timeout=5):
        import select
        done = []
        while not self.ready:
            self._wait(select, timeout)
        self.connection.get_property(self.connection.root, 1, lambda *_: done.append(1))
        while not done:
            self._wait(select, timeout)

    def _wait(self, select, timeout):
        self.connection.flush()
        if not select.select([self.connection.sock], [], [], timeout)[0]:
            raise WireError("no answer from the X server")
        self.connection.read()

    def attach(self):
        from gi.repository import GLib
        self.connect()
        self._source = GLib.io_add_watch(self.connection.sock.fileno(), GLib.PRIORITY_DEFAULT,
                                         GLib.IOCondition.IN | GLib.IOCondition.HUP, self._readable)

    def detach(self):
        from gi.repository import GLib
        if self._source:
            GLib.source_remove(self._source)
            self._source = 0
        self.connection.sock.close()

    def _readable(self, *_):
        try:
            self.connection.read()
            self.connection.flush()
        except WireError:
            self._source, self.ready = 0, False
            self._emit("lost", None, frozenset())
            return False
        return True


def main(argv):
    command = argv[1] if len(argv) > 1 else "list"
    wins = Toplevels()
    if command == "watch":
        from gi.repository import GLib
        wins.on_change = lambda kind, win, fields: print(kind, win or "", " ".join(sorted(fields)), flush=True)
        wins.attach()
        return GLib.MainLoop().run()
    wins.connect()
    wins.roundtrip()
    if command == "list":
        for w in wins.windows:
            print("0x%x  %-22s %s  %s" % (w.key, w.app_id, w.title, sorted(w.states)))
        return 0
    actions = {"activate": Window.activate, "close": Window.close, "minimize": Window.minimize,
               "unminimize": lambda w: w.minimize(False), "maximize": Window.maximize,
               "unmaximize": lambda w: w.maximize(False), "fullscreen": Window.set_fullscreen,
               "unfullscreen": lambda w: w.set_fullscreen(False)}
    hits = [w for w in wins.windows if len(argv) > 2 and argv[2] in ("0x%x" % w.key, w.app_id)]
    for window in hits:
        actions[command](window)
    wins.roundtrip()
    return 0 if hits else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
