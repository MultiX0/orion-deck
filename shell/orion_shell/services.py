"""Background services that people switch on and off: Bluetooth, SSH, printing and so on.

Reading the state needs no rights. A change runs systemctl as root and asks for the password like the start screen does.
"""
import os
import re
import shutil
import subprocess

from . import rootcall

OWN = "/etc/systemd/system"

# key: (title, what it does, group, units). The first unit that exists is the one whose state counts.
KNOWN = {
    "bluetooth": ("Bluetooth", "Keyboards, mice, headphones and phones", "Devices", ("bluetooth.service",)),
    "printing": ("Printing", "Printers and the print queue", "Devices",
                 ("cups.service", "cups.socket", "cups.path", "cups-browsed.service")),
    "modem": ("Mobile modems", "SIM cards and USB modems", "Devices", ("ModemManager.service",)),
    "keys": ("Hotkey daemon", "triggerhappy, for buttons wired to the board", "Devices",
             ("triggerhappy.service", "triggerhappy.socket")),
    "ssh": ("SSH", "Sign in from another computer. Use a strong password.", "Network",
            ("ssh.service", "sshd.service", "ssh.socket")),
    "vnc": ("Screen sharing", "See and control this screen over VNC", "Network", ("wayvnc.service",)),
    "names": ("Local names", "Find this computer as %s.local" % os.uname().nodename, "Network",
              ("avahi-daemon.service", "avahi-daemon.socket")),
    "files": ("File sharing", "Shared folders for Windows, Mac and Linux", "Network",
              ("smbd.service", "smb.service", "nmbd.service", "nmb.service")),
    "tailscale": ("Tailscale", "Your private network", "Network", ("tailscaled.service",)),
    "firewall": ("Firewall", "Blocks connections from outside", "Network", ("ufw.service", "firewalld.service")),
    "docker": ("Docker", "Containers", "Servers", ("docker.service", "docker.socket")),
    "nginx": ("nginx", "Web server", "Servers", ("nginx.service",)),
    "apache": ("Apache", "Web server", "Servers", ("apache2.service", "httpd.service")),
    "mosquitto": ("Mosquitto", "MQTT messages for smart home devices", "Servers", ("mosquitto.service",)),
    "jellyfin": ("Jellyfin", "Media server", "Servers", ("jellyfin.service",)),
    "cron": ("Scheduled jobs", "Runs cron jobs at their times", "System", ("cron.service", "cronie.service", "crond.service")),
    "updates": ("Automatic updates", "Installs security updates on its own", "System", ("unattended-upgrades.service",)),
}
GROUPS = ("Devices", "Network", "Servers", "System", "Your own")
SAFE = re.compile(r"[A-Za-z0-9][A-Za-z0-9:_.\\@-]*\.service")


def available():
    return bool(shutil.which("systemctl")) and os.path.isdir("/run/systemd/system")


def show(units):
    """{unit: {property: value}} of the units that are installed."""
    if not units:
        return {}
    said = subprocess.run(["systemctl", "show", "-p", "Id,LoadState,ActiveState,UnitFileState,Description", "--", *units],
                          stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60, check=False).stdout
    found = {}
    for unit, block in zip(units, said.strip().split("\n\n")):
        values = dict(line.split("=", 1) for line in block.splitlines() if "=" in line)
        if values.get("LoadState") in ("loaded", "masked"):
            found[unit] = values
    return found


def own_units():
    """Services somebody wrote for this computer. Packages put theirs in /usr/lib, and links here are not files."""
    try:
        names = sorted(os.listdir(OWN))
    except OSError:
        return []
    return [name for name in names if SAFE.fullmatch(name) and "@" not in name and not name.startswith("orion-")
            and os.path.isfile(os.path.join(OWN, name)) and not os.path.islink(os.path.join(OWN, name))]


def read(only=None):
    """[{key, title, note, group, units, on, failed}, ...] of everything installed here, or of one."""
    if not available():
        return []
    mine = [name for name in own_units() if not any(name in entry[3] for entry in KNOWN.values())]
    entries = dict(KNOWN)
    entries.update((name, (name.removesuffix(".service"), "", "Your own", (name,))) for name in mine)
    if only:
        entries = {key: entry for key, entry in entries.items() if key == only}
    states = show([unit for entry in entries.values() for unit in entry[3]])
    found = []
    for key, (title, note, group, units) in entries.items():
        here = [unit for unit in units if unit in states]
        if not any(unit.endswith(".service") for unit in here):
            continue
        ours = [states[unit] for unit in here]
        if group == "Your own":
            note = ours[0].get("Description", "")
            if ours[0].get("UnitFileState") == "static":
                continue
        found.append({"key": key, "title": title, "note": note, "group": group, "units": here,
                      "on": any(state["ActiveState"] in ("active", "activating", "reloading") for state in ours),
                      "failed": any(state["ActiveState"] == "failed" and state["UnitFileState"] == "enabled" for state in ours)})
    return sorted(found, key=lambda service: GROUPS.index(service["group"]))


def command(units, on):
    """What root runs. Several units go together: a socket left on would start its service again."""
    if on:
        return ["sh", "-c", 'systemctl unmask -- "$@" && systemctl enable --now -- "$@"', "orion", *units]
    return ["systemctl", "disable", "--now", "--", *units]


def switch(service, on, done):
    """done(worked, sentence)"""
    why = "%s %s" % ("Turn on" if on else "Turn off", service["title"])
    rootcall.run(why=why, done=done, program=command(service["units"], on))


def find(key):
    return next(iter(read(key)), None)
