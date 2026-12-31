#!/usr/bin/env python3
"""toplevels.py (the list of open windows, spoken directly over the Wayland socket) against a fake compositor.
No desktop needed:  python3 tests/test_windows.py"""
import os
import socket
import struct
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "shell"))
from orion_shell import toplevels as wl  # noqa: E402

GLOBALS = [("wl_shm", 1), ("wl_seat", 9), ("wl_output", 4), (wl.MANAGER, 3), ("wl_output", 4)]


class Compositor:
    """The other end: answers just enough and can cut its answers into any pieces."""

    def __init__(self, chunk=None, manager=True):
        self.client, self.sock = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.setblocking(False)
        self.chunk, self.manager = chunk, manager
        self.requests, self.out = [], bytearray()
        self.bound, self._in = {}, bytearray()

    def event(self, obj, opcode, *args):
        self.out += wl.message(obj, opcode, *args)

    def raw(self, obj, opcode, body):
        self.out += struct.pack("=II", obj, (8 + len(body)) << 16 | opcode) + body

    def state(self, obj, *states):
        body = struct.pack("=%dI" % (len(states) + 1), 4 * len(states), *states)
        self.raw(obj, 4, body)

    def serve(self):
        """Read requests and answer registry and sync, like libwayland does."""
        try:
            self._in += self.sock.recv(1 << 20)
        except BlockingIOError:
            pass
        while len(self._in) >= 8:
            obj, word = struct.unpack_from("=II", self._in)
            size, opcode = word >> 16, word & 0xFFFF
            args = wl.Args(bytes(self._in[8:size]))
            del self._in[:size]
            self.requests.append((obj, opcode))
            if (obj, opcode) == (1, 1):
                self.registry = args.uint()
                for name, (interface, version) in enumerate(GLOBALS, 1):
                    if self.manager or interface != wl.MANAGER:
                        self.event(self.registry, 0, name, interface, version)
            elif (obj, opcode) == (1, 0):
                number = args.uint()
                self.event(number, 0, 7)
                self.event(1, 1, number)
            elif obj == getattr(self, "registry", None) and opcode == 0:
                name, interface, version, number = args.uint(), args.string(), args.uint(), args.uint()
                assert args.pos == len(args.data), "padding of the bind request"
                assert interface == GLOBALS[name - 1][0]
                self.bound.setdefault(interface, []).append((number, version))
                if interface == "wl_output":
                    self.event(number, 4, "OUT-%d" % name)
                    self.event(number, 2)

    def send(self, client):
        step = self.chunk or len(self.out) or 1
        while self.out:
            sent = self.sock.send(self.out[:step])
            del self.out[:sent]
            client.dispatch()


def start(chunk=None, **more):
    log, comp = [], Compositor(chunk, **more)
    wins = wl.Toplevels(lambda kind, win, fields: log.append((kind, win and win.key, set(fields))))
    wins.connect(comp.client)
    for _ in range(4):
        comp.serve()
        comp.send(wins)
    return wins, comp, log


class Wire(unittest.TestCase):
    def test_strings_are_padded(self):
        for text, size in (("", 4), ("abc", 4), ("abcd", 8), ("\u0634", 4)):
            raw = wl.message(5, 1, text)
            self.assertEqual(len(raw), 8 + 4 + size)
            self.assertEqual(wl.Args(bytes(raw[8:])).string(), text)
        self.assertEqual(wl.message(5, 1, None), wl.message(5, 1, 0))

    def test_order_of_binds_and_versions(self):
        wins, comp, log = start()
        self.assertEqual([len(comp.bound[i]) for i in ("wl_output", "wl_seat", wl.MANAGER)], [2, 1, 1])
        self.assertEqual(comp.bound["wl_seat"][0][1], 1)
        self.assertEqual(comp.bound[wl.MANAGER][0][1], 3)
        self.assertEqual(log, [("ready", None, set())])
        self.assertEqual(wins.outputs, ["OUT-3", "OUT-5"])

    def test_no_manager(self):
        wins, comp, log = start(manager=False)
        self.assertTrue(wins.ready)
        self.assertFalse(wins.supported)

    def windows(self, chunk):
        wins, comp, log = start(chunk)
        manager, output = comp.bound[wl.MANAGER][0][0], comp.bound["wl_output"][0][0]
        first, second, title = 0xFF000000, 0xFF000001, "\u0646\u0635 " * 9000
        comp.event(manager, 0, first)
        comp.event(first, 0, title)
        comp.event(first, 1, "chromium")
        comp.event(first, 2, output)
        comp.state(first, 0, 2, 77)
        self.assertEqual(wins.windows, [])
        comp.send(wins)
        self.assertEqual(wins.windows, [], "nothing shows before done")
        comp.event(first, 5)
        comp.event(manager, 0, second)
        comp.event(second, 7, first)
        comp.raw(second, 0, struct.pack("=I", 0))
        comp.event(second, 5)
        comp.send(wins)
        one, two = wins.windows
        self.assertEqual((one.app_id, one.title, one.states, one.outputs),
                         ("chromium", title, {"maximized", "activated"}, {"OUT-3"}))
        self.assertEqual((two.title, two.app_id, two.parent), ("", "", one))
        return wins, comp, log, one, two, first, second, manager

    def test_windows_in_one_piece(self):
        self.windows(None)

    def test_windows_in_small_pieces(self):
        for chunk in (1, 3, 7, 4096):
            with self.subTest(chunk=chunk):
                if chunk == 1:
                    self.windows(5)
                else:
                    self.windows(chunk)

    def test_requests_and_reuse_of_a_number(self):
        wins, comp, log, one, two, first, second, manager = self.windows(None)
        comp.serve()
        comp.requests.clear()
        one.activate(), one.minimize(), one.minimize(False), one.maximize(), one.maximize(False)
        one.set_fullscreen(), one.set_fullscreen(False), one.close()
        comp.serve()
        self.assertEqual(comp.requests, [(first, n) for n in (4, 2, 3, 0, 1, 8, 9, 5)])
        comp.event(first, 6)
        comp.event(first, 0, "late event for a dead handle")
        comp.send(wins)
        comp.serve()
        self.assertEqual(comp.requests[-1], (first, 7), "the handle is given back")
        self.assertIsNone(two.parent)
        one.activate()
        comp.requests.clear()
        comp.serve()
        self.assertEqual(comp.requests, [])
        comp.event(manager, 0, first)
        comp.event(first, 1, "foot")
        comp.event(first, 5)
        comp.send(wins)
        self.assertEqual([w.app_id for w in wins.windows], ["", "foot"])
        self.assertNotEqual(wins.windows[1].key, one.key)

    def test_monitor_comes_and_goes(self):
        wins, comp, log, one, *_ = self.windows(None)
        comp.event(comp.registry, 1, 3)
        comp.send(wins)
        self.assertEqual((one.outputs, wins.outputs), (frozenset(), ["OUT-5"]))
        comp.event(comp.registry, 0, 3, "wl_output", 4)
        comp.send(wins)
        comp.serve()
        comp.send(wins)
        self.assertEqual(wins.outputs, ["OUT-3", "OUT-5"])

    def test_errors(self):
        wins, comp, log = start()
        comp.event(1, 0, 5, 2, "you did something wrong")
        with self.assertRaisesRegex(wl.WireError, "error 2 on object 5: you did"):
            comp.send(wins)
        wins, comp, log = start()
        comp.out += struct.pack("=II", 9, 4 << 16)
        with self.assertRaises(wl.WireError):
            comp.send(wins)
        wins, comp, log = start()
        comp.sock.close()
        with self.assertRaisesRegex(wl.WireError, "closed"):
            wins.dispatch()

    def test_a_broken_callback_does_not_stop_the_list(self):
        wins, comp, log = start()
        wins.on_change = lambda *a: 1 / 0
        manager = comp.bound[wl.MANAGER][0][0]
        for number in (0xFF000000, 0xFF000001):
            comp.event(manager, 0, number)
            comp.event(number, 5)
        err, sys.stderr = sys.stderr, open(os.devnull, "w")
        try:
            comp.send(wins)
        finally:
            sys.stderr.close()
            sys.stderr = err
        self.assertEqual(len(wins.windows), 2)

    def test_full_socket(self):
        wins, comp, log, one, *_ = self.windows(None)
        comp.serve()
        comp.requests.clear()
        comp.client.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 4096)
        for _ in range(5000):
            one.activate()
        self.assertTrue(wins.connection._out, "the rest waits in our own buffer")
        while wins.connection._out:
            comp.serve()
            wins.connection.flush()
        for _ in range(3):
            comp.serve()
        self.assertEqual(len(comp.requests), 5000)


if __name__ == "__main__":
    unittest.main(warnings="ignore")
