"""The page Services: what runs in the background, each with a switch."""
from gi.repository import GLib

from .. import services, ui
from . import Page

TITLE = "Services"
SIGN = "activity"
ABOUT = "On means it runs now and after every restart. A change asks for your password."
NAMES = ()
WORDS = {
    "Devices": "bluetooth printer printing cups modem enable disable service daemon",
    "Network": "ssh vnc remote screen sharing samba avahi tailscale firewall enable disable service daemon",
    "System": "cron updates enable disable service daemon systemd systemctl",
}
PAUSE = 4


class Services(Page):
    def __init__(self, core):
        super().__init__(core)
        self.found, self.busy, self.trouble = None, None, {}
        self.lines, self.switches, self.reading = {}, {}, False
        self.empty = ui.label("One moment.", "muted", wrap=True, width=56)
        self.add(self.empty)
        self.timer = GLib.timeout_add_seconds(PAUSE, self.again)
        self.connect("destroy", lambda *_: GLib.source_remove(self.timer))
        self.connect("map", lambda *_: self.read())
        self.read()

    def again(self):
        if self.get_mapped() and not self.busy:
            self.read()
        return True

    def read(self):
        if self.reading:
            return
        self.reading = True

        def arrived(found):
            self.reading = False
            if found is not None and not self.busy:
                self.take(found)
        self.beside(services.read, arrived)

    def take(self, found):
        names = [service["key"] for service in found]
        if self.found is None or names != [service["key"] for service in self.found]:
            self.build(found)
        self.found = found
        self.show_state()

    def build(self, found):
        for child in self.get_children():
            if child is not self.empty:
                child.destroy()
        self.lines, self.switches = {}, {}
        self.empty.set_text("" if found else "This system starts its services in another way, so there is nothing to switch here.")
        self.empty.set_visible(not found)
        for group in services.GROUPS:
            rows = [self.line(service) for service in found if service["group"] == group]
            if rows:
                self.section(group, ui.card(*rows))
        self.show_all()
        self.empty.set_visible(not found)

    def line(self, service):
        key = service["key"]
        switch = self.switches[key] = ui.switch(service["on"], lambda on: self.change(key, on))
        line = self.lines[key] = self.row(service["title"], switch, " ")
        line.words = line.get_child().get_children()[0].get_children()[1]
        return line

    def show_state(self):
        for service in self.found:
            key = service["key"]
            if self.busy != key:
                self.switches[key].show_value(service["on"])
            note = "It stopped with an error." if service["failed"] else service["note"]
            self.lines[key].words.set_text("One moment." if self.busy == key else self.trouble.get(key) or note)
            self.lines[key].set_sensitive(not self.busy)

    def change(self, key, on):
        if self.busy:
            return
        service = next(service for service in self.found if service["key"] == key)
        self.busy, self.trouble = key, {}
        self.show_state()

        def done(worked, text):
            if self.gone:
                return
            self.busy = None
            if not worked and text:
                self.trouble[key] = text
            self.show_state()
            self.read()
        services.switch(service, on, done)


def build(core):
    return Services(core)
