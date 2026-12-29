# -*- coding: utf-8 -*-
"""Tests for STRATEGY_PLAN Phase 1 ZvT implementation."""

import os
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from build_order_system import ZVT_BUILDS, BuildOrderSystem, BuildOrderType, UnitTypeId
from combat.micro_combat import ZvTMicroAdjustments
from sc2.ids.ability_id import AbilityId
from sc2.units import Units
from scouting_system import ZVT_SCOUT_PRIORITIES, ZvTScoutingSystem
from unit_morph_manager import UnitMorphManager
from strategy_manager import (
    ZVT_COMPOSITION_TIMELINE,
    EnemyRace,
    GamePhase,
    StrategyManager,
)


class Blackboard:
    def __init__(self, values=None):
        self.values = dict(values or {})

    def get(self, key, default=None):
        return self.values.get(key, default)

    def set(self, key, value):
        self.values[key] = value


class FakeBot:
    def __init__(self, blackboard=None):
        self.time = 0.0
        self.enemy_race = "Race.Terran"
        self.enemy_units = []
        self.enemy_structures = []
        self.blackboard = blackboard or Blackboard()


class BuildBot(FakeBot):
    def __init__(self, blackboard=None):
        super().__init__(blackboard)
        self.supply_used = 12
        self.supply_cap = 14
        self.minerals = 50
        self.vespene = 0


class Point:
    def __init__(self, x, y):
        self.x = float(x)
        self.y = float(y)

    def distance_to(self, other):
        pos = getattr(other, "position", other)
        return ((self.x - pos.x) ** 2 + (self.y - pos.y) ** 2) ** 0.5

    def towards(self, other, distance):
        pos = getattr(other, "position", other)
        total = self.distance_to(pos) or 1.0
        return Point(
            self.x + (pos.x - self.x) / total * distance,
            self.y + (pos.y - self.y) / total * distance,
        )

    def offset(self, delta):
        return Point(self.x + delta[0], self.y + delta[1])


class FakeUnit:
    def __init__(self, tag, unit_type, position):
        self.tag = tag
        self.type_id = unit_type
        self.position = position
        self.health_percentage = 1.0
        self.weapon_cooldown = 0
        self.ground_range = 1
        self.is_biological = True
        self.health = 100

    def distance_to(self, other):
        return self.position.distance_to(other)

    def attack(self, target):
        return ("attack", self.tag, target)

    def move(self, target):
        return ("move", self.tag, target)

    def __call__(self, ability, target=None, *, subtract_cost=False, subtract_supply=False):
        return ("ability", self.tag, ability, target)


class FakeStructure:
    def __init__(self, name, position):
        self.type_id = SimpleNamespace(name=name)
        self.position = position


class TestZvTBuildOrders(unittest.TestCase):
    def test_zvt_default_build_is_hatch_first(self):
        system = BuildOrderSystem(BuildBot())

        self.assertEqual(system.current_build_order, BuildOrderType.HATCH_FIRST_16)
        self.assertEqual(system.current_matchup_build_key, "hatch_first_16")
        self.assertEqual(system.current_build_transition, "roach_hydra_mid")
        self.assertGreater(len(system.build_steps), 0)

    def test_zvt_proxy_selects_aggressive_pool_first(self):
        bot = BuildBot(Blackboard({"enemy_proxy_detected": True}))
        system = BuildOrderSystem(bot)

        self.assertEqual(system._select_zvt_build(), "aggressive_pool_first")
        self.assertEqual(system.current_matchup_build_key, "aggressive_pool_first")

    def test_zvt_safe_expand_selects_fast_lair_macro(self):
        bot = BuildBot(
            Blackboard({"enemy_expand_confirmed": True, "enemy_aggression": False})
        )
        system = BuildOrderSystem(bot)

        self.assertEqual(system._select_zvt_build(), "fast_lair_macro")
        self.assertEqual(system.current_matchup_build_key, "fast_lair_macro")
        self.assertIn("upgrade", {step.action for step in system.build_steps})
        self.assertIn("morph", {step.action for step in system.build_steps})

    def test_zvt_build_catalog_has_three_builds(self):
        self.assertEqual(
            set(ZVT_BUILDS),
            {"hatch_first_16", "aggressive_pool_first", "fast_lair_macro"},
        )


class TestZvTCompositionTimeline(unittest.TestCase):
    def test_terran_bio_sets_midgame_baneling_ratio(self):
        bot = FakeBot()
        bot.time = 360.0
        manager = StrategyManager(bot, bot.blackboard)
        manager.detected_enemy_race = EnemyRace.TERRAN
        manager.game_phase = GamePhase.MID
        manager._cached_enemy_composition = {"MARINE": 8, "MARAUDER": 2}

        manager._apply_zvt_composition_timeline()

        ratios = manager.get_unit_ratios()
        self.assertEqual(bot.blackboard.get("zvt_enemy_composition"), "vs_bio")
        self.assertAlmostEqual(ratios["baneling"], 0.25)
        self.assertIn("hydralisk", ratios)

    def test_terran_fusion_core_sets_late_bc_ratio(self):
        bot = FakeBot()
        bot.time = 700.0
        bot.enemy_structures = [FakeStructure("FUSIONCORE", Point(50, 50))]
        manager = StrategyManager(bot, bot.blackboard)
        manager.detected_enemy_race = EnemyRace.TERRAN
        manager.game_phase = GamePhase.LATE
        manager._cached_enemy_composition = {}

        manager._apply_zvt_composition_timeline()

        ratios = manager.get_unit_ratios()
        self.assertEqual(bot.blackboard.get("zvt_enemy_composition"), "vs_bc")
        self.assertAlmostEqual(ratios["corruptor"], 0.40)

    def test_timeline_constant_contains_required_phases(self):
        self.assertIn("early", ZVT_COMPOSITION_TIMELINE)
        self.assertIn("mid", ZVT_COMPOSITION_TIMELINE)
        self.assertIn("late", ZVT_COMPOSITION_TIMELINE)


class TestRavagerResponse(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.bot = FakeBot()
        self.bot.time = 738.0
        self.bot.enemy_units = [
            FakeUnit(100, UnitTypeId.SIEGETANK, Point(45, 45)),
            FakeUnit(101, UnitTypeId.SIEGETANKSIEGED, Point(50, 50)),
        ]
        self.roaches = [
            FakeUnit(tag, UnitTypeId.ROACH, Point(tag, 0)) for tag in (1, 2)
        ]
        self.units = list(self.roaches)
        self.bot.units = lambda kind: Units(
            [u for u in self.units if u.type_id == kind], self.bot
        )
        self.bot.structures = Mock()
        self.bot.structures.return_value.ready.exists = True
        self.bot.can_afford = Mock(return_value=True)
        self.bot.do = Mock(return_value=True)
        self.manager = UnitMorphManager(self.bot)

    async def morph(self):
        await self.manager._morph_ravagers("Terran", 4400)

    async def _check_first_ravager(self, tank):
        self.bot.enemy_units = [tank]
        await self.morph()
        self.bot.do.assert_called_once()
        action = self.bot.do.call_args.args[0]
        self.assertEqual(action[2], AbilityId.MORPHTORAVAGER_RAVAGER)
        self.assertEqual(self.manager.last_ravager_morph, self.bot.time)
        await self.morph()
        self.bot.do.assert_called_once()

    async def test_first_ravager_against_tank_before_five_roaches(self):
        await self._check_first_ravager(self.bot.enemy_units[0])

    async def test_first_ravager_against_sieged_tank_before_five_roaches(self):
        await self._check_first_ravager(self.bot.enemy_units[1])

    async def test_small_group_waits_without_confirmed_tank(self):
        self.bot.enemy_units[0].is_visible = False
        self.bot.enemy_units[1].type_id = UnitTypeId.MARINE
        await self.morph()
        self.bot.do.assert_not_called()

    async def test_existing_ravager_covers_first_morph(self):
        self.units.append(FakeUnit(9, UnitTypeId.RAVAGER, Point(0, 0)))
        await self.morph()
        self.bot.do.assert_not_called()

    async def test_cocoon_covers_first_morph(self):
        self.units.append(FakeUnit(9, UnitTypeId.RAVAGERCOCOON, Point(0, 0)))
        await self.morph()
        self.bot.do.assert_not_called()

    async def test_retreat_and_resources_take_priority_over_morph(self):
        self.bot.combat = SimpleNamespace(retreating_tags={1, 2})
        await self.morph()
        self.bot.do.assert_not_called()
        self.bot.combat.retreating_tags.remove(2)
        self.bot.can_afford.return_value = False
        await self.morph()
        self.bot.do.assert_not_called()
        self.bot.can_afford.return_value = True
        await self.morph()
        self.bot.do.assert_called_once()
        self.assertEqual(self.bot.do.call_args.args[0][1], 2)

    async def test_first_morph_avoids_roach_in_range_of_a_tank(self):
        tank = self.bot.enemy_units[1]
        tank.can_attack_ground = True
        tank.target_in_range = lambda roach: roach.tag == 1
        await self.morph()
        self.bot.do.assert_called_once()
        self.assertEqual(self.bot.do.call_args.args[0][1], 2)

    async def test_normal_group_keeps_ratio_and_counts_cocoons(self):
        self.bot.enemy_units = []
        self.units = [FakeUnit(i, UnitTypeId.ROACH, Point(i, 0)) for i in range(9)]
        self.units.append(FakeUnit(10, UnitTypeId.RAVAGERCOCOON, Point(0, 0)))
        await self.morph()
        self.assertEqual(self.bot.do.call_count, 2)

    async def test_auto_submitted_morph_is_not_sent_twice(self):
        roach = Mock(tag=7, type_id=UnitTypeId.ROACH, return_value=True)
        self.units = [roach]
        await self.morph()
        roach.assert_called_once_with(
            AbilityId.MORPHTORAVAGER_RAVAGER, subtract_cost=True, subtract_supply=True
        )
        self.bot.do.assert_not_called()
        self.assertEqual(self.manager.last_ravager_morph, self.bot.time)

    async def test_rejected_morph_does_not_start_cooldown(self):
        self.units = [FakeUnit(i, UnitTypeId.ROACH, Point(i, 0)) for i in range(5)]
        self.bot.do.return_value = False
        await self.morph()
        self.bot.do.assert_called_once()
        self.assertEqual(self.manager.last_ravager_morph, 0)


class TestZvTMicroAdjustments(unittest.TestCase):
    def test_banelings_attack_six_marine_clump(self):
        bot = FakeBot()
        bot.actions = []
        bot.townhalls = []
        bot.units = []
        bot.do = lambda action: bot.actions.append(action)
        marines = [
            FakeUnit(100 + index, UnitTypeId.MARINE, Point(index * 0.2, 0))
            for index in range(6)
        ]
        bane = FakeUnit(1, UnitTypeId.BANELING, Point(1, 1))

        handled = ZvTMicroAdjustments(bot).apply([bane], marines)

        self.assertIn(1, handled)
        self.assertTrue(any(action[0] == "attack" for action in bot.actions))


class TestZvTScoutingSystem(unittest.TestCase):
    def test_priorities_follow_phase_windows(self):
        bot = FakeBot()
        bot.enemy_start_locations = [Point(50, 50)]
        bot.expansion_locations_list = [Point(50, 50), Point(44, 44), Point(35, 35)]
        bot.game_info = SimpleNamespace(map_center=Point(25, 25))
        scout = ZvTScoutingSystem(bot)

        self.assertEqual(scout.get_priorities(100), ZVT_SCOUT_PRIORITIES["early"])
        self.assertEqual(scout.get_priorities(240), ZVT_SCOUT_PRIORITIES["mid"])
        self.assertEqual(scout.get_priorities(500), ZVT_SCOUT_PRIORITIES["late"])

    def test_terran_structures_update_blackboard(self):
        bot = FakeBot()
        bot.enemy_start_locations = [Point(50, 50)]
        bot.expansion_locations_list = [Point(50, 50), Point(44, 44)]
        bot.game_info = SimpleNamespace(map_center=Point(25, 25))
        scout = ZvTScoutingSystem(bot)

        scout.record_scouted_structure(FakeStructure("FACTORY", Point(50, 50)))
        scout.record_scouted_structure(FakeStructure("STARPORT", Point(50, 50)))
        scout.record_scouted_structure(FakeStructure("FUSIONCORE", Point(50, 50)))

        self.assertEqual(bot.blackboard.get("factory_count"), 1)
        self.assertTrue(bot.blackboard.get("starport_existence"))
        self.assertTrue(bot.blackboard.get("fusion_core"))
        self.assertTrue(bot.blackboard.get("AIR_THREAT_INCOMING"))


if __name__ == "__main__":
    unittest.main()
