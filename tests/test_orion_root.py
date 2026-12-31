#!/usr/bin/env python3
"""Tests for orion-root that need no root and no Raspberry Pi.  python3 test_orion_root.py"""
import importlib.machinery
import importlib.util
import os
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PI = ("console=serial0,115200 console=tty1 root=PARTUUID=8c5d30bf-02 rootfstype=ext4 "
      "fsck.repair=yes rootwait resize quiet splash plymouth.ignore-serial-consoles")


def load(folder):
    loader = importlib.machinery.SourceFileLoader("orion_root", os.path.join(HERE, "../lib/root/orion-root"))
    loader_spec = importlib.util.spec_from_loader("orion_root", loader)
    m = importlib.util.module_from_spec(loader_spec)
    import sys
    sys.dont_write_bytecode = True
    loader.exec_module(m)
    m.BOOT_DIRS = (os.path.join(folder, "boot/firmware"), os.path.join(folder, "boot"))
    m.SAVE = os.path.join(folder, "save")
    m.CONF = os.path.join(folder, "etc/system.conf")
    os.makedirs(m.BOOT_DIRS[0])
    return m


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.m = load(self.tmp.name)
        self.cmd = os.path.join(self.m.BOOT_DIRS[0], "cmdline.txt")
        self.cfg = os.path.join(self.m.BOOT_DIRS[0], "config.txt")

    def tearDown(self):
        self.tmp.cleanup()

    def put(self, path, text):
        with open(path, "w", newline="") as f:
            f.write(text)

    def get(self, path):
        with open(path, newline="") as f:
            return f.read()

    def refuses(self, text, **kw):
        self.put(self.cmd, text)
        with self.assertRaises(self.m.Problem):
            self.m.edit_cmdline(**(kw or {"add": ["splash"]}))
        self.assertEqual(self.get(self.cmd), text, "the file must not change")
        self.assertEqual(sorted(os.listdir(self.m.BOOT_DIRS[0])), ["cmdline.txt"])

    # Cmdline.txt
    def test_nothing_to_do(self):
        self.put(self.cmd, PI + "\n")
        self.assertFalse(self.m.edit_cmdline(add=self.m.SPLASH_WORDS))
        self.assertEqual(os.listdir(self.m.BOOT_DIRS[0]), ["cmdline.txt"])

    def test_add_and_take_back(self):
        plain = PI.replace(" quiet splash plymouth.ignore-serial-consoles", "")
        self.put(self.cmd, plain + "\n")
        self.assertTrue(self.m.edit_cmdline(add=self.m.SPLASH_WORDS))
        self.assertEqual(self.get(self.cmd), PI + "\n")
        self.assertEqual(self.get(self.cmd + ".before-orion"), plain + "\n")
        self.assertTrue(self.m.edit_cmdline(drop=self.m.SPLASH_WORDS))
        self.assertEqual(self.get(self.cmd), plain + "\n")

    def test_no_final_newline_and_blank_line(self):
        for tail in ("", "\n\n"):
            self.put(self.cmd, PI.replace(" splash", "") + tail)
            self.assertTrue(self.m.edit_cmdline(add=["splash"]))
            self.assertEqual(self.get(self.cmd), PI.replace(" splash", "") + " splash\n")

    def test_edited_on_windows(self):
        self.put(self.cmd, PI.replace(" splash", "") + "\r\n")
        self.assertTrue(self.m.edit_cmdline(add=["splash"]))
        self.assertEqual(self.get(self.cmd), PI.replace(" splash", "") + " splash\n")
        self.put(self.cfg, "a=1\r\n[pi5]\r\nb=2\r\n")
        self.m.edit_config(["disable_splash=1"])
        self.assertTrue(self.get(self.cfg).startswith("a=1\r\n[pi5]\r\nb=2\r\n"))
        self.put(self.cfg, self.get(self.cfg).replace("\r\n", "\n").replace("\n", "\r\n"))
        self.assertFalse("\n" in self.get(self.cfg).replace("\r\n", ""))
        self.m.edit_config([])
        self.assertEqual(self.get(self.cfg), "a=1\r\n[pi5]\r\nb=2\r\n")

    def test_backup_is_the_first_state(self):
        self.put(self.cmd, "root=/dev/sda2 ro\n")
        self.m.edit_cmdline(add=["quiet"])
        self.m.edit_cmdline(add=["splash"])
        self.assertEqual(self.get(self.cmd + ".before-orion"), "root=/dev/sda2 ro\n")

    def test_refuses_doubt(self):
        self.refuses("")
        self.refuses("\n\n")
        self.refuses(PI + "\nsecond line\n")
        self.refuses(PI.replace(" ", "\r", 1) + "\n")
        self.refuses("console=tty1 quiet\n")
        self.refuses("root=/dev/sda1 root=/dev/sda2\n")
        self.refuses("root= quiet\n")
        self.refuses(PI + "\n", drop=["root=PARTUUID=8c5d30bf-02"])
        self.refuses(PI + "\n", add=["init=/bin/sh"])
        self.refuses(PI + "\n", add=["a b"])
        self.refuses(PI + "\n", add=["x\ny"])
        self.refuses(PI + " x=" + "y" * 1000 + "\n", add=["z"])

    def test_no_file_and_link(self):
        self.assertFalse(self.m.edit_cmdline(add=["splash"]))
        self.put(self.cfg, "x")
        os.symlink(self.cfg, self.cmd)
        self.assertFalse(self.m.edit_cmdline(add=["splash"]))

    def test_write_error_leaves_the_old_file(self):
        self.put(self.cmd, "root=/dev/sda2 ro\n")
        rename, os.rename = os.rename, lambda *a: (_ for _ in ()).throw(OSError(28, "No space left"))
        try:
            with self.assertRaises(OSError):
                self.m.edit_cmdline(add=["quiet"])
        finally:
            os.rename = rename
        self.assertEqual(self.get(self.cmd), "root=/dev/sda2 ro\n")
        self.assertNotIn("cmdline.txt.orion-new", os.listdir(self.m.BOOT_DIRS[0]))

    # Config.txt
    def test_config_block(self):
        for old in ("dtparam=audio=on\n\n[pi4]\narm_boost=1\n", "a=1", "# caf\u00e9\n[all]\n", ""):
            self.put(self.cfg, old)
            self.assertTrue(self.m.edit_config(["disable_splash=1"]))
            now = self.get(self.cfg)
            self.assertTrue(now.startswith(old))
            self.assertTrue(now.endswith("\n# orion begin\n[all]\ndisable_splash=1\n# orion end\n"))
            self.assertFalse(self.m.edit_config(["disable_splash=1"]))
            self.assertTrue(self.m.edit_config([]))
            self.assertEqual(self.get(self.cfg).rstrip("\n"), old.rstrip("\n"))
            self.assertFalse(self.m.edit_config([]))

    def test_config_with_lines_after_the_block(self):
        self.put(self.cfg, "a=1\n")
        self.m.edit_config(["disable_splash=1"])
        self.put(self.cfg, self.get(self.cfg) + "[pi5]\nb=2\n")
        self.m.edit_config([])
        self.assertEqual(self.get(self.cfg), "a=1\n[pi5]\nb=2\n")

    def test_config_edited_by_hand(self):
        self.put(self.cfg, "a=1\n# orion begin\n[all]\n")
        with self.assertRaises(self.m.Problem):
            self.m.edit_config([])
        with self.assertRaises(self.m.Problem):
            self.m.edit_config(["kernel=/tmp/x\nb=1"])

    # Power bank and speed
    def pi5(self, bootloader="[all]\nBOOT_ORDER=0xf461\n"):
        """A Raspberry Pi 5 whose programs only write down what they were told."""
        m = self.m
        m.MODEL, m.LIB, m.CPU = (os.path.join(self.tmp.name, name) for name in ("model", "lib", "cpu/"))
        m.WIRE, m.CONTROLLER = m.LIB + "/powerbank-wire", self.tmp.name + "/controller"
        os.makedirs(m.LIB)
        os.makedirs(m.CPU)
        self.put(m.MODEL, "Raspberry Pi 5 Model B Rev 1.1\0")
        self.put(m.WIRE + ".c", "int main;")
        self.put(m.CPU + "cpuinfo_max_freq", "2400000\n")
        self.put(m.CPU + "scaling_max_freq", "2400000\n")
        self.put(self.cfg, "a=1\n")
        self.bootloader, self.told = bootloader, []

        def run(*command, check=True):
            self.told.append(" ".join(command[:3]))
            if command[0] == "gcc":
                self.put(command[3], "program")
            elif command[:2] == ("rpi-eeprom-config", "--apply"):
                self.bootloader = self.get(command[2])
            elif command[0] == "rpi-eeprom-config":
                return self.bootloader
            return ""
        m.run, m.build_wire = run, lambda: self.put(m.WIRE, "program")
        return m

    def test_power_bank_on_and_off(self):
        m = self.pi5()
        m.rainbow(False)
        m.powerbank(True)
        m.speed("1500")
        self.assertIn("[all]\ndisable_splash=1\n[pi5]\ndtoverlay=dwc2,dr_mode=peripheral\narm_freq=1500\n[all]\n", self.get(self.cfg))
        self.assertEqual(self.bootloader, "[all]\nBOOT_ORDER=0xf461\nPSU_MAX_CURRENT=3000\n")
        self.assertIn("systemctl enable orion-powerbank.service", self.told)
        self.assertNotIn("systemctl restart orion-powerbank.service", self.told, "there is no controller before the restart")
        self.assertEqual(self.get(m.CPU + "scaling_max_freq"), "1500000")
        said = m.status()
        for words in ('"powerbank": "on"', '"speed": "1500"', '"restart": "needed"'):
            self.assertIn(words, said)
        m.powerbank(True)
        m.powerbank(False)
        self.assertEqual(self.bootloader, "[all]\nBOOT_ORDER=0xf461\n")
        self.assertIn("[all]\ndisable_splash=1\n[pi5]\narm_freq=1500\n[all]\n", self.get(self.cfg))
        self.assertFalse(os.path.exists(m.WIRE))
        m.speed(None)
        m.rainbow(True)
        self.assertEqual(self.get(self.cfg), "a=1\n")

    def test_power_bank_keeps_the_value_from_before(self):
        m = self.pi5("[all]\nBOOT_ORDER=0xf461\nPSU_MAX_CURRENT=5000\n")
        m.powerbank(True)
        m.powerbank(True)
        self.assertIn("PSU_MAX_CURRENT=3000", self.bootloader)
        m.powerbank(False)
        self.assertEqual(self.bootloader, "[all]\nBOOT_ORDER=0xf461\nPSU_MAX_CURRENT=5000\n")

    def test_power_bank_after_the_card_was_written_anew(self):
        m = self.pi5("[all]\nBOOT_ORDER=0xf461\nPSU_MAX_CURRENT=3000\n")
        m.powerbank(True)
        m.powerbank(False)
        self.assertEqual(self.bootloader, "[all]\nBOOT_ORDER=0xf461\n")

    def test_power_bank_after_the_bootloader_was_reset(self):
        m = self.pi5()
        m.powerbank(True)
        self.bootloader = "[all]\nBOOT_ORDER=0xf461\n"
        m.powerbank(True)
        self.assertIn("PSU_MAX_CURRENT=3000", self.bootloader)
        m.powerbank(False)
        self.assertEqual(self.bootloader, "[all]\nBOOT_ORDER=0xf461\n")

    def test_power_bank_needs_a_readable_bootloader(self):
        m = self.pi5("")
        with self.assertRaises(m.Problem):
            m.powerbank(True)
        self.assertEqual(self.get(self.cfg), "a=1\n")
        self.assertNotIn("powerbank", m.state())

    def test_only_a_raspberry_pi_5(self):
        m = self.pi5()
        self.put(m.MODEL, "Raspberry Pi 4 Model B")
        for change in (lambda: m.powerbank(True), lambda: m.speed("1500")):
            with self.assertRaises(m.Problem):
                change()
        self.assertIn('"speed": "not here"', m.status())

    def test_speed(self):
        m = self.pi5()
        m.speed("1800")
        self.assertEqual(self.get(m.CPU + "scaling_max_freq"), "1800000")
        self.assertIn('"restart": "no"', m.status(), "lower works at once")
        self.put(m.CPU + "cpuinfo_max_freq", "1800000")
        m.speed("2400")
        self.assertIn('"restart": "needed"', m.status())
        self.assertIn("arm_freq=2400", self.get(self.cfg))
        self.assertNotIn(("speed", "2500"), m.ACTIONS)
        self.assertNotIn(("speed", "1550"), m.ACTIONS)

    # Start image
    def test_an_image_for_every_new_start_screen(self):
        m, made = self.m, []
        m.THEMES = os.path.join(self.tmp.name, "themes")
        m.PIX = m.THEMES + "/pix/pix.plymouth"
        os.makedirs(m.THEMES + "/orion")
        script = m.THEMES + "/orion/orion.script"
        self.put(script, "one")
        m.place_theme, m.rebuild = lambda: False, lambda: made.append(self.get(script))
        m.image()
        self.assertEqual(made, [], "the start screen is not on")
        m.save_state(boot="on")
        m.image()
        m.image()
        self.assertEqual(made, ["one"])
        self.put(script, "two")

        def cut_off():
            raise m.Problem("no room")
        good, m.rebuild = m.rebuild, cut_off
        with self.assertRaises(m.Problem):
            m.image()
        m.rebuild = good
        m.image()
        m.image()
        self.assertEqual(made, ["one", "two"])

    # Login screen
    def test_greeter(self):
        stock = "[greeter]\nwallpaper=/x.png\ngtk-font-name=Nunito 12\nwallpaper=/y.png\n"
        text = self.m.greeter_text(stock)
        self.assertEqual(text.count("wallpaper="), 1)
        self.assertIn("gtk-font-name=Nunito 12\n", text)
        self.assertIn("wallpaper_mode=crop\n", text)
        self.assertEqual(self.m.greeter_text(text), text)
        self.assertTrue(self.m.greeter_text("").startswith("[greeter]\n"))

    def test_picture_size(self):
        from io import BytesIO
        from PIL import Image
        for kind in ("PNG", "JPEG"):
            b = BytesIO()
            Image.new("RGB", (1920, 1080)).save(b, kind)
            self.assertEqual(self.m.picture_size(b.getvalue()), (1920, 1080))
        for bad in (b"", b"root:x:0:0", b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n", b"<svg/>"):
            self.assertIsNone(self.m.picture_size(bad))


if __name__ == "__main__":
    unittest.main(verbosity=1)
