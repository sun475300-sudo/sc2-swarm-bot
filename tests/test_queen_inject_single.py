"""Check inject reservations with assigned and idle queens in one pass."""

import asyncio
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "wicked_zerg_challenger"))

from economy.queen_inject_optimizer import QueenInjectOptimizer
from sc2.position import Point2


class Unit:
    def __init__(self, tag, x, buff=False):
        self.tag, self.position, self.buff = tag, Point2((x, 0)), buff
        self.energy = 50

    def __call__(self, ability, hatch):
        return (self.tag, hatch.tag)


class Units(list):
    @property
    def idle(self):
        return self

    @property
    def ready(self):
        return self

    def __call__(self, _):
        return self

    def find_by_tag(self, tag):
        return next((x for x in self if x.tag == tag), None)


class Bot:
    def __init__(self, queens, halls):
        self.units, self.townhalls = Units(queens), Units(halls)
        self.time, self.calls = 100, []

    def do(self, action):
        self.calls.append(action)


def make(queens, halls, assignments):
    bot = Bot(queens, halls)
    opt = QueenInjectOptimizer(bot)
    opt.hatchery_priorities = {hall.tag: hall.tag for hall in halls}
    opt.hatchery_queens = assignments
    opt._is_hatchery_already_injected = lambda hall: hall.buff
    opt.can_queen_do_inject = lambda tag: True
    return opt, bot


def execute(queens, buff=False):
    opt, bot = make(queens, [Unit(1, 0, buff), Unit(2, 10)], {1: {101}})
    asyncio.run(opt._execute_injects())
    return bot.calls


class InjectTests(unittest.TestCase):
    def test_one_queen(self):
        self.assertEqual(execute([Unit(101, 0)]), [(101, 1)])

    def test_unused_queen(self):
        calls = execute([Unit(101, 0), Unit(102, 100)])
        self.assertEqual(calls, [(101, 1), (102, 2)])

    def test_skipped_hatchery(self):
        self.assertEqual(execute([Unit(101, 0)], True), [(101, 2)])


# Duplicate assignment is a synthetic stress case.
class BoundaryTests(unittest.TestCase):
    def test_assigned_queen_only_once(self):
        opt, bot = make([Unit(101, 0)], [Unit(1, 0), Unit(2, 10)], {1: [101], 2: [101]})
        asyncio.run(opt._execute_injects())
        self.assertEqual(bot.calls, [(101, 1)])

    def test_used_set_resets_between_calls(self):
        opt, bot = make([Unit(101, 0)], [Unit(1, 0)], {})
        # Ignore the separate hatchery cooldown to isolate per-pass reservations.
        opt._can_inject = lambda hall, time: True
        asyncio.run(opt._execute_injects())
        asyncio.run(opt._execute_injects())
        self.assertEqual(bot.calls, [(101, 1), (101, 1)])


if __name__ == "__main__":
    unittest.main()
