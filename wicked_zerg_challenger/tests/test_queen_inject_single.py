"""Queen assignments and per-step inject commands across both managers."""

import os
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from economy.queen_inject_optimizer import QueenInjectOptimizer, QueenRole
from economy.queen_specialization import QueenSpecializationManager
from sc2.ids.ability_id import AbilityId
from sc2.ids.buff_id import BuffId
from sc2.position import Point2


class Queens(list):
    def __call__(self, kind):
        return self

    @property
    def idle(self):
        return self

    def find_by_tag(self, tag):
        return next((q for q in self if q.tag == tag), None)


def queen(tag, x):
    unit = Mock(tag=tag, energy=25, position=Point2((x, 0)))
    unit.distance_to.side_effect = lambda h: unit.position.distance_to(h.position)
    unit.side_effect = lambda ability, target: SimpleNamespace(
        ability=ability, unit=unit, target=target
    )
    return unit


class TestInjectCommands(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.first = queen(101, 0)
        self.second = queen(102, 3)
        self.halls = [
            SimpleNamespace(tag=tag, position=Point2((x, 0)), buffs=set())
            for tag, x in [(1, 0), (2, 4)]
        ]
        self.bot = SimpleNamespace(
            time=210.18,
            units=Queens([self.first]),
            townhalls=SimpleNamespace(ready=self.halls),
            actions=[],
        )
        self.bot.do = Mock(side_effect=self.bot.actions.append)
        self.opt = QueenInjectOptimizer(self.bot)
        self.opt.hatchery_queens[1].add(self.first.tag)
        self.pump = QueenSpecializationManager(self.bot)
        self.pump.pump_assignments[self.first.tag] = 1

    def orders(self):
        return [(a.unit.tag, a.target.tag) for a in self.bot.actions]

    async def test_one_queen_cannot_start_two_injects(self):
        await self.opt._execute_injects()
        self.assertEqual(self.orders(), [(101, 1)])
        self.assertEqual(self.opt.inject_cooldowns, {1: self.bot.time})
        self.assertEqual(self.opt.total_injects, 1)

    async def test_use_second_idle_queen_for_second_hall(self):
        self.second.position = Point2((12, 0))
        self.bot.units.append(self.second)
        await self.opt._execute_injects()
        self.assertEqual(self.orders(), [(101, 1), (102, 2)])

    async def test_both_managers_cannot_issue_the_same_inject(self):
        self.halls.pop()
        await self.opt._execute_injects()
        await self.pump.execute_pump_queen(self.first, self.halls)
        self.assertEqual(self.orders(), [(101, 1)])

    async def test_previous_pump_cast_reserves_target_and_queen(self):
        self.bot.units.append(self.second)
        self.opt.hatchery_queens[1] = {102}
        await self.pump.execute_pump_queen(self.first, self.halls)
        await self.opt._execute_injects()
        self.assertEqual(self.orders(), [(101, 1), (102, 2)])

    async def test_pump_move_does_not_cancel_an_earlier_inject(self):
        self.halls[1].position = Point2((7, 0))
        self.pump.pump_assignments[101] = 2
        await self.opt._execute_injects()
        await self.pump.execute_pump_queen(self.first, self.halls)
        self.first.move.assert_not_called()

    async def test_injected_base_keeps_queen_free_for_next_base(self):
        self.halls[0].buffs.add(BuffId.QUEENSPAWNLARVATIMER)
        await self.pump.execute_pump_queen(self.first, self.halls)
        await self.opt._execute_injects()
        self.assertEqual(self.orders(), [(101, 2)])

    async def test_rejection_does_not_start_optimizer_cooldown(self):
        self.halls.pop()
        self.bot.do.side_effect = [False, True]
        await self.opt._execute_injects()
        self.assertFalse(self.opt.inject_cooldowns)
        self.assertFalse(self.opt.expected_inject_times)
        self.assertEqual(self.opt.total_injects, 0)
        await self.opt._execute_injects()
        self.assertEqual(self.opt.total_injects, 1)

    async def test_rejected_automatic_command_can_retry_without_double_dispatch(self):
        self.first.side_effect = [False, True]
        await self.pump.execute_pump_queen(self.first, self.halls)
        self.assertFalse(self.pump.last_inject_time)
        await self.pump.execute_pump_queen(self.first, self.halls)
        self.assertEqual(self.pump.last_inject_time, {1: self.bot.time})
        self.bot.do.assert_not_called()

    async def test_next_step_releases_queen_for_another_hall(self):
        await self.opt._execute_injects()
        self.bot.actions.clear()
        self.bot.time += 1
        await self.opt._execute_injects()
        self.assertEqual(self.orders(), [(101, 2)])

    async def test_idle_fallback_keeps_defense_queen_free(self):
        self.bot.units.append(self.second)
        self.opt.queen_roles[101] = QueenRole.DEFENSE
        self.opt.hatchery_queens.clear()
        await self.opt._execute_injects()
        self.assertEqual(self.orders(), [(102, 1)])
