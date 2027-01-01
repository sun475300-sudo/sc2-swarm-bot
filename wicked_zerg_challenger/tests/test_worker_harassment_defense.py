# -*- coding: utf-8 -*-
"""Sprint 1 worker defense and harassment regression tests."""

import asyncio
import os
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from advanced_micro_controller_v3 import AdvancedMicroControllerV3, FocusFireCoordinator
from combat_manager import CombatManager
from sc2.ids.unit_typeid import UnitTypeId
from sc2.position import Point2
from sc2.units import Units
from unit_authority_manager import UnitAuthorityManager
from worker_combat_system import WorkerCombatSystem


class FakeUnits(list):
    @property
    def center(self):
        return Point2.center([unit.position for unit in self])

    @property
    def exists(self):
        return bool(self)

    @property
    def amount(self):
        return len(self)

    @property
    def ready(self):
        return self

    @property
    def tags(self):
        return {unit.tag for unit in self}

    @property
    def first(self):
        return self[0]

    def filter(self, predicate):
        return FakeUnits([unit for unit in self if predicate(unit)])

    def closer_than(self, distance, target):
        return FakeUnits([unit for unit in self if unit.distance_to(target) < distance])

    def closest_to(self, target):
        return min(self, key=lambda unit: unit.distance_to(target))

    def closest_n_units(self, target, count):
        return FakeUnits(
            sorted(self, key=lambda unit: unit.distance_to(target))[:count]
        )


class UnitSource(FakeUnits):
    def __call__(self, unit_type):
        return FakeUnits([unit for unit in self if unit.type_id == unit_type])


class FakeUnit:
    def __init__(self, tag, unit_type, position, can_attack=False, health=100):
        self.tag = tag
        self.type_id = unit_type
        self.position = position
        self.can_attack = can_attack
        self.health = health
        self.health_max = 100
        self.health_percentage = health / 100
        self.is_attacking = False

    def distance_to(self, target):
        target_pos = getattr(target, "position", target)
        return self.position.distance_to(target_pos)

    def target_in_range(self, target):
        return self.distance_to(target) <= 1

    def attack(self, target):
        self.is_attacking = True
        return ("attack", self.tag, getattr(target, "tag", target))

    def move(self, target):
        return ("move", self.tag, target)

    def gather(self, target):
        self.is_attacking = False
        return ("gather", self.tag, getattr(target, "tag", target))


class FakeBot:
    def __init__(self):
        self.time = 60
        self.iteration = 22
        self.actions = []
        self.start_location = Point2((50, 50))
        self.enemy_start_locations = [Point2((100, 100))]
        self.townhalls = FakeUnits([FakeUnit(1, UnitTypeId.HATCHERY, Point2((50, 50)))])
        self.workers = FakeUnits(
            [FakeUnit(10 + i, UnitTypeId.DRONE, Point2((52 + i, 50))) for i in range(5)]
        )
        self.queen = FakeUnit(30, UnitTypeId.QUEEN, Point2((51, 51)))
        self.units = UnitSource([self.queen])
        self.enemy_units = FakeUnits()
        self.enemy_structures = FakeUnits()
        self.mineral_field = FakeUnits(
            [FakeUnit(100, UnitTypeId.MINERALFIELD, Point2((49, 49)))]
        )

    def do(self, action):
        self.actions.append(action)


class TestHarassmentMission(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.bot = FakeBot()
        self.bot.time = 320
        self.bot.state = SimpleNamespace(dead_units=set())
        self.bot.townhalls.extend(
            FakeUnit(tag, UnitTypeId.HATCHERY, Point2((50, 50 + tag))) for tag in (2, 3)
        )
        self.ling = FakeUnit(40, UnitTypeId.ZERGLING, Point2((95, 95)), True)
        self.bot.units.append(self.ling)
        self.manager = CombatManager(self.bot)
        self.manager.harass_units = {40}
        self.manager.creep_denial = None

    async def test_lost_vision_is_not_a_worker_kill(self):
        self.bot.enemy_units.extend(
            FakeUnit(tag, UnitTypeId.SCV, Point2((96, 98))) for tag in (300, 301, 302)
        )
        await self.manager.manage_harass_units(22)
        self.bot.enemy_units.clear()
        self.bot.actions.clear()
        await self.manager.manage_harass_units(23)
        self.assertEqual(self.manager.harass_kill_count, 0)
        self.assertEqual(self.manager.harass_returning_units, set())
        self.assertEqual(
            self.bot.actions, [("attack", 40, self.bot.enemy_start_locations[0])]
        )

    async def test_only_confirmed_local_worker_deaths_count(self):
        self.bot.enemy_units.extend(
            [
                FakeUnit(300, UnitTypeId.SCV, Point2((96, 98))),
                FakeUnit(301, UnitTypeId.DRONE, Point2((5, 5))),
                FakeUnit(302, UnitTypeId.MARINE, Point2((96, 99)), True),
            ]
        )
        await self.manager.manage_harass_units(22)
        self.bot.enemy_units.clear()
        self.bot.state.dead_units = {300, 301, 302}
        await self.manager.manage_harass_units(23)
        await self.manager.manage_harass_units(24)
        self.assertEqual(self.manager.harass_kill_count, 1)

    async def test_early_harassers_do_not_receive_main_army_orders(self):
        await self.manager.manage_harass_units(22)
        self.assertFalse(self.manager._available_for_attack([self.ling]))

    async def test_returning_harassers_keep_retreat_order_until_home(self):
        self.manager.harass_returning_units.add(self.ling.tag)
        await self.manager.manage_harass_units(22)
        self.assertEqual(
            self.bot.actions, [("move", 40, self.bot.townhalls[-1].position)]
        )
        self.assertFalse(self.manager._available_for_attack([self.ling]))
        self.ling.position = self.bot.start_location
        await self.manager.manage_harass_units(23)
        self.assertEqual(self.manager._available_for_attack([self.ling]), [self.ling])

    async def test_mission_expires_after_the_early_window(self):
        self.bot.time = 421
        await self.manager.manage_harass_units(22)
        self.assertEqual(
            self.bot.actions, [("move", 40, self.bot.townhalls[-1].position)]
        )

    async def test_visible_ground_defenders_send_the_ling_home(self):
        self.bot.enemy_units.extend(
            FakeUnit(tag, UnitTypeId.MARINE, Point2((96, 98)), True)
            for tag in (300, 301, 302)
        )
        await self.manager.manage_harass_units(22)
        self.assertEqual(
            self.bot.actions, [("move", 40, self.bot.townhalls[-1].position)]
        )
        self.assertIn(40, self.manager.harass_returning_units)

    async def test_harassment_yields_to_an_assigned_defender(self):
        self.bot.blackboard = {"defense_unit_tags": {40}}
        await self.manager.manage_harass_units(22)
        self.assertFalse(self.bot.actions)
        self.assertFalse(self.manager.harass_units)

    async def test_harasser_advances_without_ignoring_intervening_enemies(self):
        self.ling.position = Point2((65, 65))
        await self.manager.manage_harass_units(22)
        self.assertEqual(
            self.bot.actions, [("attack", 40, self.bot.enemy_start_locations[0])]
        )

    async def test_confirmed_attack_order_is_not_reissued_until_target_changes(self):
        self.ling.is_attacking = True
        self.ling.order_target = self.bot.enemy_start_locations[0]
        await self.manager.manage_harass_units(22)
        self.assertFalse(self.bot.actions)
        self.bot.enemy_units.append(FakeUnit(300, UnitTypeId.SCV, Point2((96, 96))))
        await self.manager.manage_harass_units(23)
        self.assertEqual(self.bot.actions, [("attack", 40, 300)])

    async def test_confirmed_return_is_not_reissued_unless_home_changes(self):
        self.manager.harass_returning_units.add(40)
        self.ling.is_moving = True
        self.ling.order_target = self.bot.townhalls[-1].position
        await self.manager.manage_harass_units(22)
        self.assertFalse(self.bot.actions)
        self.bot.townhalls.pop()
        await self.manager.manage_harass_units(23)
        self.assertEqual(
            self.bot.actions, [("move", 40, self.bot.townhalls[-1].position)]
        )

    async def test_new_mission_leaves_reinforcements_and_uses_a_single_order_path(self):
        self.manager.harass_units.clear()
        self.manager._offensive_attack = AsyncMock()
        self.bot.units.extend(
            FakeUnit(tag, UnitTypeId.ZERGLING, Point2((55, 55)), True)
            for tag in range(51, 61)
        )
        army = self.bot.units(UnitTypeId.ZERGLING)
        await self.manager._execute_multitasking(army, [], self.bot.enemy_units, 22)
        self.assertEqual(len(self.manager.harass_units), 6)
        self.assertEqual(len(self.bot.actions), 6)
        self.assertEqual(len(self.manager._available_for_attack(army)), 5)
        self.assertEqual({a[1] for a in self.bot.actions}, self.manager.harass_units)

    async def check_ground_only_harass(self, game_time):
        self.bot.time = game_time
        self.manager.harass_units.clear()
        self.bot.units.extend(
            FakeUnit(tag, UnitTypeId.ZERGLING, Point2((55, 55)), True)
            for tag in range(51, 56)
        )
        army = self.bot.units(UnitTypeId.ZERGLING)
        await self.manager._execute_multitasking(army, [], self.bot.enemy_units, 22)
        self.assertEqual(self.manager.harass_units, army.tags)
        self.assertCountEqual(
            self.bot.actions,
            [("attack", unit.tag, self.bot.enemy_start_locations[0]) for unit in army],
        )

    async def test_ground_only_harassment_before_first_pressure_window(self):
        await self.check_ground_only_harass(165)

    async def test_ground_only_harassment_between_timing_windows(self):
        await self.check_ground_only_harass(285)

    async def test_previous_scout_order_is_not_overwritten_in_same_observation(self):
        self.bot.unit_tags_received_action = {40}
        await self.manager.manage_harass_units(22)
        self.assertFalse(self.bot.actions)

    async def test_existing_mission_is_not_reassigned_to_a_second_squad(self):
        self.bot.units.extend(
            FakeUnit(tag, UnitTypeId.ZERGLING, Point2((55, 55)), True)
            for tag in range(51, 59)
        )
        self.manager._offensive_attack = AsyncMock()
        await self.manager.manage_harass_units(22)
        army = self.manager._available_for_attack(self.bot.units(UnitTypeId.ZERGLING))
        await self.manager._execute_multitasking(army, [], self.bot.enemy_units, 22)
        self.assertEqual(self.manager.harass_units, {40})
        self.assertEqual(
            self.bot.actions, [("attack", 40, self.bot.enemy_start_locations[0])]
        )


class TestDetectorHunt(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.bot = FakeBot()
        self.bot.time = 562.5
        self.bot.unit_tags_received_action = set()
        self.manager = CombatManager(self.bot)
        self.manager.creep_denial = None
        self.hunter = FakeUnit(101, UnitTypeId.MUTALISK, Point2((126, 41)), True)
        self.bot.units.append(self.hunter)
        self.air = FakeUnits([self.hunter])
        self.target = FakeUnit(151, UnitTypeId.OVERSEER, Point2((132, 35)))
        self.target.is_visible = True
        self.bot.enemy_units.append(self.target)

    async def dispatch(self):
        await self.manager._execute_multitasking([], self.air, self.bot.enemy_units, 22)

    def cover(self, kind=UnitTypeId.HYDRALISK, point=(131, 38)):
        enemy = FakeUnit(175, kind, Point2(point), True)
        enemy.is_visible = enemy.is_ready = True
        enemy.can_attack_air = kind != UnitTypeId.ROACH
        enemy.air_range = 5 if enemy.can_attack_air else 0
        if kind == UnitTypeId.SPORECRAWLER:
            self.bot.enemy_structures.append(enemy)
        else:
            self.bot.enemy_units.append(enemy)
        return enemy

    async def test_overseer_hunt_keeps_the_retreat_order_in_the_same_frame(self):
        retreat = self.hunter.move(Point2((114, 38)))
        self.bot.do(retreat)
        self.bot.unit_tags_received_action.add(self.hunter.tag)
        await self.dispatch()
        self.assertEqual(self.bot.actions, [retreat])
        self.bot.unit_tags_received_action.clear()
        await self.dispatch()
        self.assertEqual(self.bot.actions[-1], ("attack", 101, 151))

    async def test_visible_hydralisk_cover_stops_a_lonely_mutalisk(self):
        self.cover()
        await self.dispatch()
        self.assertFalse(self.bot.actions)

    async def test_hunter_under_fire_does_not_chase_a_distant_detector(self):
        self.cover(point=(124, 42))
        await self.dispatch()
        self.assertFalse(self.bot.actions)

    async def test_ready_spore_at_the_destination_protects_the_overseer(self):
        spore = self.cover(UnitTypeId.SPORECRAWLER, (134, 33))
        await self.dispatch()
        self.assertFalse(self.bot.actions)
        spore.is_ready = False
        await self.dispatch()
        self.assertEqual(self.bot.actions, [("attack", 101, 151)])

    async def test_hidden_detector_and_locked_corruptor_do_not_get_an_order(self):
        self.target.is_visible = False
        await self.dispatch()
        self.assertFalse(self.bot.actions)
        self.target.is_visible = True
        self.hunter.type_id = UnitTypeId.CORRUPTOR
        self.bot.harassment_coordinator = SimpleNamespace(locked_units={101})
        await self.dispatch()
        self.assertFalse(self.bot.actions)

    async def test_hidden_or_distant_anti_air_and_roaches_allow_the_hunt(self):
        self.cover().is_visible = False
        self.cover(point=(140, 18))
        self.cover(UnitTypeId.ROACH)
        await self.dispatch()
        self.assertEqual(self.bot.actions, [("attack", 101, 151)])

    async def test_new_cover_breaks_an_active_chase_but_keeps_unrelated_orders(self):
        self.hunter.is_attacking = True
        self.hunter.order_target = self.target.tag
        self.cover()
        await self.dispatch()
        self.assertEqual(self.bot.actions, [("move", 101, self.bot.start_location)])
        self.bot.actions.clear()
        self.hunter.order_target = 175
        await self.dispatch()
        self.assertFalse(self.bot.actions)

    async def test_air_harassment_also_keeps_an_earlier_retreat_order(self):
        self.air.extend(
            FakeUnit(tag, UnitTypeId.MUTALISK, Point2((126, 41)))
            for tag in range(102, 106)
        )
        self.bot.unit_tags_received_action.add(self.hunter.tag)
        self.manager._find_harass_target = lambda: self.target.position
        self.manager._handle_air_combat = AsyncMock()
        await self.dispatch()
        self.manager._handle_air_combat.assert_awaited_once_with(
            self.air[1:], self.bot.enemy_units, 22
        )
        self.assertFalse(self.bot.actions)

    async def test_rejected_order_leaves_room_for_another_hunter(self):
        self.manager._find_harass_target = lambda: None
        self.hunter.attack = lambda target: False
        self.air.extend(
            FakeUnit(tag, UnitTypeId.CORRUPTOR, Point2((126, 41)))
            for tag in range(102, 106)
        )
        await self.dispatch()
        self.assertEqual(
            self.bot.actions, [("attack", tag, 151) for tag in (102, 103, 104)]
        )

    async def test_a_boolean_success_is_not_submitted_as_another_command(self):
        self.hunter.attack = lambda target: True
        await self.dispatch()
        self.assertFalse(self.bot.actions)

    async def test_free_hunters_fill_the_three_slots_without_reissuing_orders(self):
        self.manager._find_harass_target = lambda: None
        self.target.type_id = UnitTypeId.OBSERVER
        self.bot.unit_tags_received_action.add(self.hunter.tag)
        for tag in range(102, 107):
            self.air.append(FakeUnit(tag, UnitTypeId.CORRUPTOR, Point2((126, 41))))
        self.air[1].is_attacking = True
        self.air[1].order_target = self.target.tag
        await self.dispatch()
        self.assertEqual(
            self.bot.actions, [("attack", 103, 151), ("attack", 104, 151)]
        )


class TestExpansionRaid(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.bot = FakeBot()
        self.bot.time = 525
        self.bot.townhalls.extend(
            FakeUnit(tag, UnitTypeId.HATCHERY, Point2((50, 50 + tag))) for tag in (2, 3)
        )
        self.bot.enemy_start_locations = [Point2((140, 140))]
        self.expansion = FakeUnit(400, UnitTypeId.COMMANDCENTER, Point2((101, 100)))
        self.worker = FakeUnit(401, UnitTypeId.SCV, Point2((104, 100)))
        self.bot.enemy_structures.append(self.expansion)
        self.bot.enemy_units.append(self.worker)
        self.squad = FakeUnits(
            FakeUnit(tag, UnitTypeId.ZERGLING, Point2((55, 54)), True)
            for tag in range(51, 59)
        )
        self.bot.units.extend(self.squad)
        self.manager = CombatManager(self.bot)
        self.manager.creep_denial = None
        self.manager._execute_combat = AsyncMock()
        self.manager._execute_defense_task = AsyncMock()
        self.manager._offensive_attack = AsyncMock()

    async def step(self):
        await self.manager._execute_multitasking(
            self.squad, [], self.bot.enemy_units, self.bot.iteration
        )

    async def test_raid_advances_by_position_until_each_ling_reaches_the_worker(self):
        self.squad[0].position = Point2((103, 100))
        await self.step()
        self.assertIn(("attack", 51, 401), self.bot.actions)
        for unit in self.squad[1:]:
            self.assertIn(
                ("attack", unit.tag, self.expansion.position), self.bot.actions
            )
        self.assertEqual(len(self.bot.actions), 8)

    async def test_raid_does_not_focus_workers_through_a_marine_screen(self):
        self.squad[0].position = Point2((103, 100))
        self.bot.enemy_units.append(
            FakeUnit(402, UnitTypeId.MARINE, Point2((102, 101)), True)
        )
        await self.step()
        self.assertNotIn(("attack", 51, 401), self.bot.actions)

    async def test_worker_outside_weapon_range_does_not_pull_a_ling_into_the_base(self):
        self.squad[0].position = Point2((96, 100))
        await self.step()
        self.assertIn(("attack", 51, self.expansion.position), self.bot.actions)

    async def test_rejected_order_keeps_unit_available_for_other_tasks(self):
        self.squad[0].attack = lambda position: False
        await self.step()
        self.assertEqual(len(self.bot.actions), 7)
        self.manager._execute_combat.assert_awaited_once_with(
            [self.squad[0]], self.bot.enemy_units
        )

    async def test_unseen_expansion_does_not_claim_the_main_army(self):
        self.expansion.is_visible = False
        await self.step()
        self.assertEqual(self.bot.actions, [])
        self.manager._execute_combat.assert_awaited_once()

    async def test_lifted_expansion_does_not_claim_ground_units(self):
        self.expansion.type_id = UnitTypeId.COMMANDCENTERFLYING
        self.expansion.is_flying = True
        await self.step()
        self.assertEqual(self.bot.actions, [])
        self.manager._execute_combat.assert_awaited_once()

    async def test_raid_does_not_strip_the_last_reinforcement(self):
        self.squad = self.squad[:1]
        await self.step()
        self.assertEqual(self.bot.actions, [])
        self.manager._execute_combat.assert_awaited_once()

    async def test_home_defense_precedes_raiding_even_in_aggressive_mode(self):
        self.bot.strategy_manager = SimpleNamespace(
            current_mode=SimpleNamespace(value="aggressive")
        )
        self.bot.enemy_units.append(
            FakeUnit(402, UnitTypeId.MARINE, Point2((54, 52)), True)
        )
        await self.step()
        self.manager._execute_defense_task.assert_awaited_once()
        self.assertEqual(self.bot.actions, [])


class TestOffensiveOrderCadence(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.bot = FakeBot()
        self.bot.state = SimpleNamespace(game_loop=1344)
        self.manager = CombatManager(self.bot)
        self.manager._last_rally_update = self.bot.time
        self.manager._rally_point = Point2((60, 60))
        self.manager._find_multiple_attack_targets = (
            lambda: self.bot.enemy_start_locations
        )
        self.army = [
            FakeUnit(tag, UnitTypeId.ROACH, Point2((60, 60)), True)
            for tag in range(40, 44)
        ]

    async def step(self, iteration, elapsed_loops):
        self.bot.state.game_loop = 1344 + elapsed_loops
        self.bot.time = self.bot.state.game_loop / 22.4
        self.bot.actions.clear()
        await self.manager._offensive_attack(self.army, iteration)
        return [action[0] for action in self.bot.actions]

    async def test_attack_can_start_between_frame_multiples(self):
        for iteration in (5, 15, 25, 35):
            self.assertFalse(self.manager._should_skip_combat_frame(iteration))
            self.assertEqual(await self.step(iteration, iteration), ["attack"] * 4)

    async def test_rally_repeats_after_twenty_two_game_loops(self):
        self.army = self.army[:1]
        self.army[0].position = Point2((20, 20))
        self.army[0].is_idle = True
        self.assertEqual(await self.step(5, 0), ["move"])
        self.assertEqual(await self.step(15, 10), [])
        self.assertEqual(await self.step(25, 20), [])
        self.assertEqual(await self.step(35, 30), ["move"])

    async def test_attack_cooldown_uses_game_loops_and_resets_between_matches(self):
        self.assertEqual(await self.step(10, 0), ["attack"] * 4)
        self.assertEqual(await self.step(11, 4), [])
        self.assertEqual(await self.step(12, 8), [])
        self.assertEqual(await self.step(13, 12), ["attack"] * 4)
        self.manager.reset()
        self.assertEqual(await self.step(5, 0), ["attack"] * 4)

    async def test_rally_does_not_delay_attack_once_army_arrives(self):
        self.army[0].position = Point2((20, 20))
        self.army[1].position = Point2((20, 20))
        self.assertEqual(await self.step(5, 0), ["move", "move"])
        for unit in self.army:
            unit.position = self.manager._rally_point
        self.assertEqual(await self.step(10, 5), ["attack"] * 4)


class TestWorkerHarassmentDefense(unittest.TestCase):
    def test_harassment_checks_follow_game_time(self):
        for step in (1, 4):
            bot = FakeBot()
            combat = CombatManager(bot)
            combat._last_combat_frame = 1000
            combat.respond_to_worker_harassment = AsyncMock()

            async def advance():
                for loop in range(0, 112, step):
                    bot.time = loop / 22.4
                    await combat.on_step(loop // step)

            asyncio.run(advance())
            self.assertEqual(combat.respond_to_worker_harassment.await_count, 5)

    def test_focus_fire_uses_weapon_and_range(self):
        roach = FakeUnit(1, UnitTypeId.ROACH, Point2((0, 0)), True)
        roach.ground_range = 4
        roach.can_attack_air = False
        marine = FakeUnit(2, UnitTypeId.MARINE, Point2((2, 0)))
        medivac = FakeUnit(3, UnitTypeId.MEDIVAC, Point2((4, 0)))
        medivac.is_flying = True
        focus = FocusFireCoordinator()
        self.assertIs(focus.select_focus_target(roach, [medivac, marine]), marine)
        marine.position = Point2((6, 0))
        self.assertIsNone(focus.select_focus_target(roach, [medivac, marine]))

    def test_scout_skips_attack_and_focus_fire_until_released(self):
        bot = FakeBot()
        bot.combat = CombatManager(bot)
        bot.unit_authority = UnitAuthorityManager(bot)
        bot.units = UnitSource(
            FakeUnit(tag, UnitTypeId.ZERGLING, Point2((91, 90)), True)
            for tag in (40, 41)
        )
        for ling in bot.units:
            ling.ground_range = 1
        bot.enemy_units.append(FakeUnit(200, UnitTypeId.MARINE, Point2((92, 90)), True))
        micro = AdvancedMicroControllerV3(bot)
        bot.unit_authority.reserve_unit(40, "AdvancedScoutingV2")

        asyncio.run(micro._execute_focus_fire(bot.units, bot.enemy_units))
        self.assertEqual(bot.actions, [("attack", 41, 200)])
        self.assertEqual(micro.focus_fire.target_assignments, {41: 200})
        self.assertEqual(micro._available_units(UnitTypeId.ZERGLING).tags, {41})
        self.assertEqual(bot.combat._available_for_attack(bot.units).tags, {41})

        bot.unit_authority.release_unit(40, "AdvancedScoutingV2")
        bot.actions.clear()
        asyncio.run(micro._execute_focus_fire(bot.units, bot.enemy_units))
        self.assertEqual(bot.actions, [("attack", 40, 200), ("attack", 41, 200)])
        self.assertEqual(bot.combat._available_for_attack(bot.units).tags, {40, 41})

    def test_retreat_and_old_harassment_orders_leave_a_scout_alone(self):
        bot = FakeBot()
        bot.combat = CombatManager(bot)
        bot.unit_authority = UnitAuthorityManager(bot)
        bot.units = UnitSource(
            FakeUnit(tag, UnitTypeId.ROACH, Point2((90, 90)), True)
            for tag in (41, 42, 43)
        )
        bot.units.append(FakeUnit(40, UnitTypeId.ZERGLING, Point2((90, 90)), True))
        bot.enemy_units = FakeUnits(
            FakeUnit(tag, UnitTypeId.MARINE, Point2((92, 90)), True)
            for tag in range(200, 220)
        )
        bot.combat.harass_units = {40}
        bot.unit_authority.reserve_unit(40, "AdvancedScoutingV2")

        asyncio.run(bot.combat._evaluate_army_retreat(1))
        asyncio.run(bot.combat.manage_harass_units(1))
        self.assertEqual(bot.combat.retreating_tags, {41, 42, 43})
        self.assertEqual([action[1] for action in bot.actions], [41, 42, 43])

    def test_retreat_survives_attack_and_micro_until_safe(self):
        bot = FakeBot()
        bot.time = 400
        bot.townhalls.extend(
            FakeUnit(i, UnitTypeId.HATCHERY, Point2((50, 50 + i))) for i in (2, 3)
        )
        bot.units = UnitSource(
            FakeUnit(i, UnitTypeId.ROACH, Point2((90, 90)), True) for i in range(5, 10)
        )
        for unit in bot.units:
            unit.ground_range = 4
        bot.enemy_units = FakeUnits(
            FakeUnit(i, UnitTypeId.MARINE, Point2((92, 90)), True)
            for i in range(200, 220)
        )
        bot.combat = CombatManager(bot)
        micro = AdvancedMicroControllerV3(bot)
        asyncio.run(bot.combat.on_step(2200))
        asyncio.run(micro._execute_focus_fire(bot.units, bot.enemy_units))
        self.assertEqual(bot.combat.retreating_tags, bot.units.tags)
        self.assertEqual([cmd[0] for cmd in bot.actions], ["move"] * 5)

        bot.time += 1
        bot.enemy_units.clear()
        asyncio.run(bot.combat.on_step(2222))
        self.assertFalse(bot.combat.retreating_tags)
        self.assertEqual(len(bot.combat._available_for_attack(bot.units)), 5)

    def _terran_push(self):
        bot = FakeBot()
        bot.time = 441
        bot.enemy_units = FakeUnits(
            FakeUnit(
                200 + i,
                UnitTypeId.MARINE if i < 10 else UnitTypeId.MARAUDER,
                Point2((55, 50 + i % 4)),
                can_attack=True,
            )
            for i in range(14)
        )
        bot.townhalls.append(FakeUnit(2, UnitTypeId.HATCHERY, Point2((90, 50))))
        bot.mineral_field.append(
            FakeUnit(101, UnitTypeId.MINERALFIELD, Point2((92, 50)))
        )
        return bot

    def test_terran_push_evacuates_workers_without_defense_overriding_orders(self):
        bot = self._terran_push()
        manager = CombatManager(bot)
        bot.workers.append(FakeUnit(40, UnitTypeId.DRONE, Point2((92, 50))))

        asyncio.run(manager.respond_to_worker_harassment())
        asyncio.run(manager._worker_defense(bot.enemy_units.center, bot.enemy_units, 22))

        self.assertIn(("attack", 30, 201), bot.actions)
        self.assertEqual(
            [action for action in bot.actions if action[1] in bot.workers.tags],
            [("gather", worker.tag, 101) for worker in bot.workers[:-1]],
        )

    def test_marine_on_perimeter_does_not_lure_miners_out_of_defense_range(self):
        bot = self._terran_push()
        bot.enemy_units = FakeUnits(bot.enemy_units[:4])
        for marine in bot.enemy_units:
            marine.position = Point2((50, 63))

        asyncio.run(CombatManager(bot).respond_to_worker_harassment())

        self.assertEqual(bot.actions, [("attack", bot.queen.tag, 200)])

    def test_perimeter_units_do_not_increase_miner_pull_for_one_intruder(self):
        bot = self._terran_push()
        bot.enemy_units = FakeUnits(bot.enemy_units[:4])
        for marine in bot.enemy_units[1:]:
            marine.position = Point2((62, 50))

        asyncio.run(CombatManager(bot).respond_to_worker_harassment())

        self.assertCountEqual(
            [a for a in bot.actions if a[1] in bot.workers.tags],
            [("attack", 13, 200), ("attack", 12, 200), ("attack", 14, 200)],
        )

    def test_miners_return_when_marine_reaches_perimeter_but_queen_keeps_fighting(self):
        bot = self._terran_push()
        bot.enemy_units = FakeUnits(bot.enemy_units[:1])
        manager = CombatManager(bot)
        asyncio.run(manager.respond_to_worker_harassment())
        pulled = manager._worker_harass_defender_tags.copy()
        self.assertEqual(len(pulled), 3)

        bot.actions.clear()
        bot.enemy_units[0].position = Point2((63, 50))
        asyncio.run(manager.respond_to_worker_harassment())

        self.assertCountEqual(
            bot.actions,
            [("attack", bot.queen.tag, 200)] + [("gather", tag, 100) for tag in pulled],
        )
        self.assertFalse(manager._worker_harass_defender_tags)

    def test_large_push_still_triggers_evacuation_on_perimeter(self):
        bot = self._terran_push()
        for enemy in bot.enemy_units:
            enemy.position = Point2((63, 50))

        asyncio.run(CombatManager(bot).respond_to_worker_harassment())

        self.assertEqual(
            [a for a in bot.actions if a[1] in bot.workers.tags],
            [("gather", worker.tag, 101) for worker in bot.workers],
        )

    def test_worker_surround_does_not_recall_evacuating_or_remote_miners(self):
        bot = self._terran_push()
        bot.structures = UnitSource()
        bot.workers.append(FakeUnit(40, UnitTypeId.DRONE, Point2((92, 50))))
        bot.workers = Units(bot.workers, bot)
        bot._distance_units_to_pos = lambda units, pos: [
            u.distance_to(pos) for u in units
        ]
        for worker in bot.workers:
            worker.ground_range = 0.1
        system = WorkerCombatSystem(bot)
        system.combat_mode = True
        system.last_threat_time = bot.time

        asyncio.run(system.on_step())

        self.assertEqual(bot.actions, [])
        bot.enemy_units = FakeUnits(bot.enemy_units[:1])
        asyncio.run(system.on_step())
        self.assertTrue(bot.actions)
        self.assertNotIn(40, [action[1] for action in bot.actions])

    def test_terran_push_keeps_defenders_when_other_base_is_unsafe(self):
        bot = self._terran_push()
        bot.enemy_units.append(
            FakeUnit(300, UnitTypeId.MARINE, Point2((108, 50)), can_attack=True)
        )
        asyncio.run(CombatManager(bot).respond_to_worker_harassment())

        worker_actions = [a for a in bot.actions if a[1] in bot.workers.tags]
        self.assertTrue(worker_actions)
        self.assertTrue(all(a[0] == "attack" for a in worker_actions))

    def test_distant_units_do_not_turn_one_marine_into_a_base_assault(self):
        bot = self._terran_push()
        for enemy in bot.enemy_units[1:]:
            enemy.position = Point2((8, 8))
        asyncio.run(CombatManager(bot).respond_to_worker_harassment())

        self.assertCountEqual(
            [a for a in bot.actions if a[1] in bot.workers.tags],
            [("attack", 13, 200), ("attack", 12, 200), ("attack", 14, 200)],
        )

    def test_air_harassment_evacuates_workers_and_uses_anti_air_queen(self):
        bot = FakeBot()
        oracle = FakeUnit(200, UnitTypeId.ORACLE, Point2((55, 55)), can_attack=True)
        oracle.is_flying = True
        oracle.can_attack_ground = True
        bot.queen.can_attack_air = True
        bot.enemy_units = FakeUnits([oracle])
        manager = CombatManager(bot)

        asyncio.run(manager.respond_to_worker_harassment())

        self.assertIn(("attack", 30, 200), bot.actions)
        worker_actions = [action for action in bot.actions if 10 <= action[1] < 20]
        self.assertEqual(len(worker_actions), len(bot.workers))
        self.assertTrue(all(action[0] == "move" for action in worker_actions))
        for worker, action in zip(bot.workers, worker_actions):
            self.assertGreater(
                action[2].distance_to(oracle.position), worker.distance_to(oracle)
            )

        bot.actions.clear()
        bot.enemy_units.clear()
        asyncio.run(manager.respond_to_worker_harassment())
        self.assertEqual(
            len([action for action in bot.actions if action[0] == "gather"]), 5
        )
        self.assertEqual(manager._worker_harass_defender_tags, set())

    def test_air_harassment_evacuates_to_minerals_at_safe_base(self):
        bot = FakeBot()
        oracle = FakeUnit(200, UnitTypeId.ORACLE, Point2((55, 55)), can_attack=True)
        oracle.is_flying = True
        bot.enemy_units = FakeUnits([oracle])
        bot.townhalls.append(FakeUnit(2, UnitTypeId.HATCHERY, Point2((90, 50))))
        bot.mineral_field.append(
            FakeUnit(101, UnitTypeId.MINERALFIELD, Point2((92, 50)))
        )
        bot.queen.can_attack_air = True
        manager = CombatManager(bot)

        asyncio.run(manager.respond_to_worker_harassment())

        worker_actions = [action for action in bot.actions if 10 <= action[1] < 20]
        self.assertEqual(
            worker_actions, [("gather", worker.tag, 101) for worker in bot.workers]
        )

    def test_queen_without_air_attack_does_not_attack_flyer(self):
        bot = FakeBot()
        oracle = FakeUnit(200, UnitTypeId.ORACLE, Point2((55, 55)), can_attack=True)
        oracle.is_flying = True
        bot.enemy_units = FakeUnits([oracle])
        bot.queen.can_attack_air = False

        asyncio.run(CombatManager(bot).respond_to_worker_harassment())

        self.assertFalse(any(action[0] == "attack" for action in bot.actions))

    def test_mixed_harassment_workers_attack_only_ground_threats(self):
        bot = FakeBot()
        oracle = FakeUnit(200, UnitTypeId.ORACLE, Point2((53, 51)), can_attack=True)
        oracle.is_flying = True
        marine = FakeUnit(201, UnitTypeId.MARINE, Point2((55, 55)), can_attack=True)
        bot.enemy_units = FakeUnits([oracle, marine])
        bot.queen.can_attack_air = True

        asyncio.run(CombatManager(bot).respond_to_worker_harassment())

        worker_attacks = [
            action
            for action in bot.actions
            if action[0] == "attack" and 10 <= action[1] < 20
        ]
        self.assertEqual(len(worker_attacks), 3)
        self.assertTrue(all(action[2] == 201 for action in worker_attacks))

    def test_air_only_weapon_does_not_trigger_worker_pull(self):
        bot = FakeBot()
        phoenix = FakeUnit(200, UnitTypeId.PHOENIX, Point2((55, 55)), can_attack=True)
        phoenix.is_flying = True
        phoenix.can_attack_ground = False
        bot.enemy_units = FakeUnits([phoenix])

        asyncio.run(CombatManager(bot).respond_to_worker_harassment())

        self.assertEqual(bot.actions, [])

    def test_worker_harassment_pulls_three_workers_per_threat_and_queen(self):
        bot = FakeBot()
        bot.enemy_units = FakeUnits(
            [FakeUnit(200, UnitTypeId.MARINE, Point2((55, 55)), can_attack=True)]
        )
        manager = CombatManager(bot)

        asyncio.run(manager.respond_to_worker_harassment())

        attack_actions = [action for action in bot.actions if action[0] == "attack"]
        worker_attacks = [action for action in attack_actions if 10 <= action[1] < 20]
        queen_attacks = [action for action in attack_actions if action[1] == 30]

        self.assertEqual(len(worker_attacks), 3)
        self.assertEqual(len(queen_attacks), 1)
        self.assertEqual(len(manager._worker_harass_defender_tags), 3)

    def test_worker_harassment_returns_tagged_workers_when_clear(self):
        bot = FakeBot()
        manager = CombatManager(bot)
        manager._worker_harass_defender_tags = {10, 11}
        bot.workers[0].is_attacking = True
        bot.workers[1].is_attacking = True

        asyncio.run(manager.respond_to_worker_harassment())

        gather_actions = [action for action in bot.actions if action[0] == "gather"]
        self.assertEqual(len(gather_actions), 2)
        self.assertEqual(manager._worker_harass_defender_tags, set())

    def test_tagged_harass_units_attack_workers_then_return_after_three_kills(self):
        bot = FakeBot()
        ling = FakeUnit(40, UnitTypeId.ZERGLING, Point2((95, 95)), can_attack=True)
        bot.units = UnitSource([bot.queen, ling])
        bot.enemy_units = FakeUnits(
            FakeUnit(300 + i, UnitTypeId.SCV, Point2((98 + i, 98)), can_attack=False)
            for i in range(3)
        )
        manager = CombatManager(bot)
        manager.harass_units = {ling.tag}

        asyncio.run(manager.manage_harass_units(22))
        self.assertIn(("attack", 40, 300), bot.actions)

        bot.actions.clear()
        bot.enemy_units = FakeUnits()
        bot.state = SimpleNamespace(dead_units={300, 301, 302})
        asyncio.run(manager.manage_harass_units(23))

        move_actions = [action for action in bot.actions if action[0] == "move"]
        self.assertEqual(manager.harass_kill_count, 3)
        self.assertEqual(len(move_actions), 1)
        self.assertIn(40, manager.harass_returning_units)


if __name__ == "__main__":
    unittest.main()
