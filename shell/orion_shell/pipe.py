"""Lets key bindings and scripts talk to the running shell through a named pipe, without any package.

In the shell:       CommandPipe("orion-shell", call)          # call("launcher", ["arg", ...])
In labwc's rc.xml:  <action name="Execute" command="orion-cmd launcher" />
orion-cmd is:       #!/bin/sh
                    p=${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/orion-shell
                    [ -p "$p" ] && echo "$*" 1<>"$p"
"1<>" opens the pipe for reading and writing: unlike ">" it never waits when nobody reads.
"""
import os
import stat

from gi.repository import GLib


def pipe_path(name):
    return os.path.join(os.environ.get("XDG_RUNTIME_DIR") or "/run/user/%d" % os.getuid(), name)


class CommandPipe:
    def __init__(self, name, call):
        self.path, self.call, self.rest = pipe_path(name), call, b""
        try:
            if not stat.S_ISFIFO(os.lstat(self.path).st_mode):
                os.unlink(self.path)
        except FileNotFoundError:
            pass
        try:
            os.mkfifo(self.path, 0o600)
        except FileExistsError:
            pass
        # reading AND writing: so there is always a writer and the pipe never reports its end
        self.fd = os.open(self.path, os.O_RDWR | os.O_NONBLOCK | os.O_CLOEXEC)
        # Not PRIORITY_HIGH: above GDK's own source it runs while GDK has a read of the Wayland socket prepared, and every
        # call that waits for the compositor (showing a window, gtk_main_quit) would then wait for ourselves, for ever.
        self.source = GLib.io_add_watch(self.fd, GLib.PRIORITY_DEFAULT, GLib.IOCondition.IN, self._read)

    def _read(self, _channel, _condition):
        try:
            data = self.rest + os.read(self.fd, 4096)
        except BlockingIOError:
            return True
        *lines, self.rest = data.split(b"\n")
        self.rest = self.rest[-4096:]
        for line in lines:
            words = line.decode("utf-8", "replace").split()
            if words:
                try:
                    self.call(words[0], words[1:])
                except Exception:
                    import traceback
                    traceback.print_exc()
        return True

    def close(self):
        GLib.source_remove(self.source)
        os.close(self.fd)
        try:
            os.unlink(self.path)
        except FileNotFoundError:
            pass
