#!/usr/bin/env python3
"""Tests for system/powerbank that need no power bank and no Raspberry Pi.  python3 test_powerbank.py"""
import importlib.machinery
import importlib.util
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.dont_write_bytecode = True


def load():
    loader = importlib.machinery.SourceFileLoader("powerbank", os.path.join(HERE, "../system/powerbank/powerbank"))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader("powerbank", loader))
    loader.exec_module(module)
    return module


class Case(unittest.TestCase):
    def setUp(self):
        self.m = load()
        self.programs, self.written = [], []
        self.bank = {0x7E: 0xBC, 0x8D: 0x0A, 0xB0: 0x15, 0xB1: 0x7C, 0xA1: 0x22, 0xC8: 0}
        self.m.run = lambda program: self.programs.append(program) or ""
        self.m.open_port = lambda: True
        self.m.log = lambda words: None
        self.m.read = lambda reg: ("read", reg)
        self.m.write = lambda reg, value: ("write", reg, value)
        self.m.DOWN = ()
        self.m.talk = self.talk

    def talk(self, *commands):
        """A bank that keeps what is written into it."""
        out = []
        for command in commands:
            word, reg, *value = [x for x in command if x != ()]
            if word == "write":
                self.written.append((reg, value[0]))
                self.bank[reg] = value[0]
                if reg == 0xCA:
                    self.bank[0xC8] = value[0]
                out.append([])
            else:
                out.append([self.bank[reg]])
        return out

    def test_what_is_sent_can_be_read_back(self):
        m = load()
        for data in ([8, 0xBC], [8, 0x00], [8, 0xFF, 0x55]):
            pulses = m.frame([*data, m.crc(data)])
            said = "e 800:2569 0:100 " + " ".join("%x:%d" % (level << 11, us) for level, us in [[1, 40], *pulses])
            self.assertEqual(m.decode(said), data[1:])
        self.assertIsNone(m.decode("e 0:12500"))
        self.assertIsNone(m.decode("e 800:2569 0:100 800:40 0:160 800:4000"))

    def test_asks_for_no_more_than_it_may(self):
        self.assertEqual(self.m.ask(), "ok")
        self.assertEqual(self.written, [(0xA1, 0x20), (0xCA, 230)])
        self.assertLessEqual(self.m.TARGET, 5300)

    def test_leaves_every_other_supply_alone(self):
        for reg, value in ((0x7E, 0xBB), (0x8D, 0x0B), (0xB0, 0x2E)):
            self.setUp()
            self.bank[reg] = value
            self.assertEqual(self.m.ask(), "another supply")
            self.assertEqual(self.written, [])
            self.assertEqual(self.programs, [self.m.OFF])

    def test_lets_go_when_the_bank_gives_too_much(self):
        talk = self.talk

        def wrong(*commands):
            answer = talk(*commands)
            self.bank[0xC8] = 255
            return [*answer[:-1], [255]] if len(commands) == 4 else answer
        self.m.talk = wrong
        self.assertEqual(self.m.ask(), "wrong voltage")
        self.assertEqual(self.programs[-1], self.m.OFF)

    def test_touches_nothing_without_the_controller(self):
        with tempfile.TemporaryDirectory() as folder:
            m = self.m
            m.PLACE, m.GOOD, m.TRYING, m.NOW = folder, folder + "/good", folder + "/trying", folder + "/now"
            m.CONTROLLER = folder + "/*.usb/driver"
            m.controller = lambda _seconds, real=m.controller: real(0)
            open(m.GOOD, "w").close()
            m.watch()
            self.assertEqual(self.programs, [])
            with open(m.NOW, encoding="ascii") as f:
                self.assertIn('"missing"', f.read())

    def test_the_mark_goes_when_asking_is_over(self):
        with tempfile.TemporaryDirectory() as folder:
            self.m.TRYING = folder + "/trying"
            seen = []
            self.m.ask = lambda: seen.append(os.path.exists(self.m.TRYING)) or "no answer"
            self.assertEqual(self.m.ask_marked(), "no answer")
            self.assertEqual(seen, [True])
            self.assertEqual(os.listdir(folder), [])


class Left(unittest.TestCase):
    """How full the bank is, with a clock that this test moves."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.m = m = load()
        m.PLACE, m.LEVEL, m.SYNCED = folder.name, folder.name + "/level", folder.name + "/synced"
        m.LOG, m.SHOWN = folder.name + "/log", folder.name + "/shown"
        m.log = lambda _words: None
        open(m.SYNCED, "w").close()
        self.now, self.began, self.start = 1e9, 1e9 - 600, 1
        m.time = type("Clock", (), {"time": lambda: self.now, "monotonic": lambda: self.now, "sleep": lambda _s: None})
        m.uptime, m.this_start = lambda: self.now - self.began, lambda: str(self.start)
        self.zero = 0  # when the clock on the board began
        m.board_clock, m.rests = lambda: int(self.now - self.zero), lambda: 1.4
        m.run = self.fail  # every word to the bank lowers its voltage for a while
        self.level = m.Level(True)

    def know(self, percent):
        self.level.set_to(percent)

    def use(self, minutes, raised=True):
        """The machine takes 5.3 W."""
        for _ in range(int(minutes * 6)):
            self.now += 10
            self.level.step(5.3 - self.m.OHMS, 5.3, raised)

    def off(self, minutes, closed, power=False):
        """The machine goes off, and comes back later. power: the bank gave power all the time."""
        if closed:
            self.level.save(closed=True)
        self.now += minutes * 60
        if not power:
            self.zero = self.now
        self.began, self.start = self.now, self.start + 1
        self.level = self.m.Level(True)
        self.level.settle()

    def shown(self):
        left = self.level.left()
        return left["left"], left["word"]

    def test_the_first_start_takes_it_for_full(self):
        self.assertEqual(self.shown(), (100, "about"))
        self.use(60)
        self.assertEqual(self.shown(), (82, "about"))
        self.off(240, closed=False)
        self.assertEqual(self.shown(), (100, ""))

    def test_counts_what_the_bank_gives(self):
        self.know(83)
        self.assertEqual(self.shown(), (83, ""))
        self.use(60)
        self.assertEqual(self.shown(), (round(83 - 5.3 / 30 * 100), ""))
        self.assertAlmostEqual(self.level.left()["hours"], (0.83 * 30 - 5.3) / 5.3, 1)

    def test_a_second_number_tells_how_much_fits_in(self):
        self.know(90)
        self.use(60)
        self.know(90 - 5.3 / 26.5 * 100)
        self.assertAlmostEqual(self.level.full, 26.5, 1)
        self.assertEqual(self.shown(), (70, ""))
        self.use(10)
        self.know(68)  # too close to the last one to say anything
        self.assertAlmostEqual(self.level.full, 26.5, 1)

    def test_a_charge_while_it_was_on(self):
        self.know(50)
        self.use(1)
        self.off(30, closed=False)
        self.assertEqual(self.shown(), (69, ""))
        self.use(1)
        self.off(200, closed=False)
        self.assertEqual(self.shown(), (100, ""))

    def test_a_charge_of_an_hour_is_only_about(self):
        self.know(20)
        self.use(1)
        self.off(80, closed=False)
        self.assertEqual(self.shown(), (72, "about"))

    def test_shut_down_for_a_while(self):
        self.know(70)
        self.use(1)
        self.off(10, closed=True)
        self.assertEqual(self.shown(), (76, ""))  # the power was away, so its charger was in
        self.off(600, closed=True)
        self.assertEqual(self.shown(), (100, "about"))

    def test_shut_down_while_the_power_stays(self):
        self.know(70)
        self.use(1)
        os.unlink(self.m.SYNCED)
        self.off(600, closed=True, power=True)
        self.assertEqual(self.shown(), (round(70 - (5.3 / 60 + 14) / 30 * 100), ""))
        self.assertAlmostEqual(self.level.used, 14 + 5.3 / 60, 1)
        self.use(5)
        self.off(300, closed=False, power=True)  # it hung and was switched off by hand
        self.assertEqual(self.shown()[1], "")

    def test_the_clock_on_the_board(self):
        with tempfile.TemporaryDirectory() as folder:
            m = load()
            m.CLOCK = folder
            self.assertIsNone(m.board_clock())
            for name, text, clock in (("since_epoch", "1798411843\n", 1798411843), ("battery_voltage", "0\n", 1798411843),
                                      ("battery_voltage", "2985000\n", None)):
                with open(f"{folder}/{name}", "w", encoding="ascii") as f:
                    f.write(text)
                self.assertEqual(m.board_clock(), clock)

    def test_a_restart_changes_nothing(self):
        self.know(70)
        self.use(1)
        self.off(0.5, closed=True)
        self.assertEqual(self.shown(), (70, ""))
        self.assertIsNotNone(self.level.used)

    def test_another_supply_is_not_the_bank(self):
        self.know(70)
        self.use(1)
        self.level.elsewhere()
        self.use(300)
        self.assertEqual(self.level.left(), {})
        self.off(1, closed=True)
        self.assertEqual(self.shown(), (70, "about"))

    def test_a_supply_that_does_not_answer_is_never_counted_as_the_bank(self):
        self.know(70)
        self.level.ours = False
        self.use(60, raised=False)
        self.assertAlmostEqual(self.level.high, 0.7 * 30)
        self.assertLess(self.level.low, 0.7 * 30)
        self.assertEqual(self.level.left(), {})

    def test_a_good_wall_supply_costs_the_bank_nothing(self):
        self.know(70)
        self.level.ours = False
        self.use(300)
        self.assertEqual(self.level.left(), {})
        self.assertGreater(self.level.low, 0.69 * 30)
        self.off(1, closed=True)
        self.assertEqual(self.shown(), (71, "about"))

    def test_days_without_the_right_clock(self):
        self.know(90)
        self.use(1)
        os.unlink(self.m.SYNCED)
        self.off(300, closed=True)
        self.use(60)
        self.assertEqual(self.shown(), (72, ""))
        self.off(300, closed=True)
        open(self.m.SYNCED, "w").close()
        self.level.settle()
        self.assertEqual(self.shown(), (100, "about"))

    def test_learns_from_a_bank_that_went_empty(self):
        self.know(80)
        self.level.full = 30
        self.use(0.8 * 30 / 5.3 * 60 - 5)
        self.off(5, closed=False)
        self.assertTrue(29 < self.level.full < 30, self.level.full)
        self.assertLessEqual(self.shown()[0], 5)

    def test_learns_that_there_is_more_in_it(self):
        self.know(100)
        self.use(33 / 5.3 * 60)
        self.assertAlmostEqual(self.level.full, 33, 0)

    def test_an_empty_bank_that_was_charged(self):
        self.know(30)
        self.use(0.3 * 30 / 5.3 * 60)
        self.off(100, closed=False)
        self.assertTrue(64 <= self.shown()[0] <= 67 and self.shown()[1] == "about", self.shown())
        self.off(240, closed=False)
        self.assertEqual(self.shown()[0], 100)

    def test_the_first_long_charge_is_a_beginning(self):
        self.use(5)
        self.off(240, closed=False)
        self.assertEqual(self.shown(), (100, ""))
        self.off(1, closed=True)
        self.assertEqual(self.shown(), (100, ""))

    def test_waits_for_the_right_clock(self):
        self.know(50)
        self.use(1)
        os.unlink(self.m.SYNCED)
        self.off(200, closed=False)
        self.assertEqual(self.shown(), (50, ""))  # what was known last
        self.use(30)
        open(self.m.SYNCED, "w").close()
        self.level.settle()
        self.assertEqual(self.shown(), (round(100 - 2.65 / 30 * 100), ""))

    def test_the_service_alone_starts_again(self):
        self.know(50)
        self.use(1)
        self.level.save(closed=True)
        self.now += 3600
        self.level = self.m.Level(True)
        self.assertEqual(self.shown(), (50, ""))

    def test_a_broken_note_is_no_note(self):
        for words in ("", "[]", "{}", '{"low": "x"}', "null", '{"low": 1, "high": 2, "full": 27, "used": 0, "start": "1"}'):
            with open(self.m.LEVEL, "w", encoding="ascii") as f:
                f.write(words)
            self.assertEqual(self.m.Level(True).left()["left"], 100)

    @unittest.skipIf(os.name == "nt", "needs the files of Linux")
    def test_hears_what_the_display_shows(self):
        self.m.listen()
        self.assertEqual(os.stat(self.m.SHOWN).st_mode & 0o777, 0o666)
        self.assertIsNone(self.m.heard())
        for said, number in (("83", 83), ("7\n", 7), ("100", 100), ("101", None), ("-3", None), ("x", None), ("9" * 300, None)):
            with open(self.m.SHOWN, "w", encoding="ascii") as f:
                f.write(said)
            self.assertEqual(self.m.heard(), number, said)
            self.assertIsNone(self.m.heard())
        os.unlink(self.m.SHOWN)
        self.assertIsNone(self.m.heard())
        os.symlink(self.m.LOG, self.m.SHOWN)
        self.assertIsNone(self.m.heard())


if __name__ == "__main__":
    unittest.main(verbosity=1)
