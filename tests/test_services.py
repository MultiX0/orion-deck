#!/usr/bin/env python3
"""services.py with a systemctl of our own that keeps its units in a file."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

FOLDER = tempfile.mkdtemp()
STATE = FOLDER + "/units.json"
FAKE = '''#!/usr/bin/env python3
import json, sys
words = [w for w in sys.argv[1:] if w != "--"]
units = json.load(open("%s"))
if words[0] == "show":
    names = words[3:]
    print("\\n\\n".join("Id=%%s\\nLoadState=%%s\\nActiveState=%%s\\nUnitFileState=%%s\\nDescription=About %%s" %% (
        n, *(units.get(n) or ["not-found", "inactive", ""]), n) for n in names))
else:
    for name in [w for w in words[1:] if w != "--now"]:
        if words[0] == "unmask":
            units[name][0] = "loaded"
        elif units[name][0] == "masked":
            sys.exit("Unit %%s is masked." %% name)
        else:
            units[name][1:] = ["active", "enabled"] if words[0] == "enable" else ["inactive", "disabled"]
    json.dump(units, open("%s", "w"))
''' % (STATE, STATE)
with open(FOLDER + "/systemctl", "w") as file:
    file.write(FAKE)
os.chmod(FOLDER + "/systemctl", 0o755)
os.environ["PATH"] = FOLDER + ":" + os.environ["PATH"]
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "shell"))
from orion_shell import services  # noqa: E402


class Services(unittest.TestCase):
    def setUp(self):
        self.write({"bluetooth.service": ["loaded", "inactive", "disabled"], "ssh.service": ["masked", "inactive", "masked"],
                    "cups.service": ["loaded", "inactive", "disabled"], "cups.socket": ["loaded", "active", "enabled"],
                    "cron.service": ["loaded", "failed", "enabled"], "docker.socket": ["loaded", "active", "enabled"],
                    "garden.service": ["loaded", "active", "enabled"]})
        services.available = lambda: True
        services.OWN = tempfile.mkdtemp()
        for name in ("garden.service", "orion-keep.service", "x@.service", "-bad.service"):
            open(os.path.join(services.OWN, name), "w").close()
        os.symlink("/dev/null", services.OWN + "/masked.service")

    @staticmethod
    def write(units):
        with open(STATE, "w") as file:
            json.dump(units, file)

    @staticmethod
    def run_it(key, on):
        return subprocess.run(services.command(services.find(key)["units"], on), check=False).returncode

    def test_list(self):
        found = {service["key"]: service for service in services.read()}
        self.assertEqual(list(found), ["bluetooth", "printing", "ssh", "cron", "garden.service"])
        self.assertEqual([found[key]["on"] for key in found], [False, True, False, False, True])
        self.assertTrue(found["cron"]["failed"])
        self.assertEqual((found["garden.service"]["title"], found["garden.service"]["note"]), ("garden", "About garden.service"))

    def test_switch(self):
        for key in ("bluetooth", "ssh", "printing", "garden.service"):
            for on in (True, False, True):
                self.assertEqual(self.run_it(key, on), 0)
                self.assertEqual(services.find(key)["on"], on, key)

    def test_without_systemd(self):
        services.available = lambda: False
        self.assertEqual(services.read(), [])


if __name__ == "__main__":
    unittest.main()
