"""How a window of Orion asks for a change that needs root.

    from orion_shell import rootcall
    rootcall.run("login", "on", why="Change the login screen", done=lambda ok, text: ...)

The work runs in a thread, `done` is called in the GTK loop. `text` is a sentence
for the user, empty when he pressed Cancel.
"""
import os
import shutil
import subprocess
import threading

HELPER = "/usr/local/lib/orion/orion-root"
ASKPASS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "orion-askpass")


def sudo_can_ask():
    """Early versions of sudo-rs (Ubuntu 25.10) have no -A."""
    if not shutil.which("sudo"):
        return False
    p = subprocess.run(["sudo", "--help"], stdin=subprocess.DEVNULL, capture_output=True, check=False)
    return b"--askpass" in p.stdout + p.stderr


def command(program, why):
    env = dict(os.environ)
    if sudo_can_ask():
        for program in (ASKPASS, "/usr/bin/sudopwd", "/usr/bin/ssh-askpass"):
            if os.access(program, os.X_OK):
                env["SUDO_ASKPASS"] = program
                break
        # sudo itself decides whether it has to ask: not with NOPASSWD and not
        # when the password was given a few minutes ago. "%" is special in -p.
        return ["sudo", "-A", "-p", why.replace("%", "%%"), "--", *program], env
    return ["pkexec", *program], env


def call(*action, why="", data=None, program=None):
    """Runs one action of the helper, or another program, and waits. Returns (worked, text)."""
    if not program and not os.access(HELPER, os.X_OK):
        return False, "The system part of Orion is not installed."
    cmd, env = command(program or [HELPER, *action], why)
    try:
        p = subprocess.run(cmd, env=env, input=data if data is not None else b"", capture_output=True,
                           timeout=900, check=False)
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, "This did not work: %s" % e
    if p.returncode == 0:
        return True, p.stdout.decode(errors="replace").strip()
    said = p.stderr.decode(errors="replace").strip()
    ours = [x[len("orion-root: "):] for x in said.splitlines() if x.startswith("orion-root: ")]
    if ours:
        return False, ours[0]
    if "incorrect password" in said:
        return False, "The password was not right."
    if "not in the sudoers" in said or "not allowed" in said:
        return False, "This user may not change the system."
    if program and said and "password" not in said and "dismissed" not in said:
        return False, "This did not work: %s" % said.splitlines()[-1]
    return False, ""


def run(*action, why="", data=None, done=None, program=None):
    from gi.repository import GLib

    def work():
        result = call(*action, why=why, data=data, program=program)
        if done:
            GLib.idle_add(lambda: done(*result) and False)

    threading.Thread(target=work, daemon=True).start()
