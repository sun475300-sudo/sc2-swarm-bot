# -*- coding: utf-8 -*-
import asyncio
import os
import sys
import unittest
from unittest.mock import MagicMock, Mock
from types import SimpleNamespace

os.environ["PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION"] = "python"
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from blackboard import AuthorityMode, GameStateBlackboard
from core.manager_factory import ManagerFactory
from core.manager_registry import get_all_manager_configs
from local_training.production_resilience import ProductionResilience
from production_controller import ProductionController
from sc2.ids.ability_id import AbilityId
from sc2.ids.unit_typeid import UnitTypeId
from sc2.units import Units
from strategy_manager import EnemyRace, GamePhase, StrategyManager

SUPPLY_COST = {
    UnitTypeId.ROACH: 2,
    UnitTypeId.QUEEN: 2,
    UnitTypeId.DRONE: 1,
    UnitTypeId.ZERGLING: 1,
    UnitTypeId.OVERLORD: 0,
    UnitTypeId.OVERSEER: 0,
}


class TestProductionControllerThirdBaseReserve(unittest.TestCase):
    def _make_bot(self, time=150.0, ready_bases=1, pending_hatcheries=1):
        bot = MagicMock()
        bot.time = time
        bot.minerals = 200
        bot.vespene = 100
        bot.supply_left = 8
        bot.supply_cap = 30
        bot.calculate_supply_cost.side_effect = SUPPLY_COST.__getitem__
        bot.can_afford.return_value = True
        bot.supply_army = 0

        larva_unit = MagicMock()
        larva_unit.train.side_effect = lambda unit_type: ("train", unit_type)
        larvae = MagicMock()
        larvae.__bool__.return_value = True
        larvae.__len__.return_value = 1
        larvae.__iter__.return_value = iter([larva_unit])
        bot.larva = larvae

        townhalls = MagicMock()
        townhalls.amount = ready_bases
        townhalls.ready.amount = ready_bases
        townhalls.__iter__.return_value = iter([])
        bot.townhalls = townhalls
        bot.already_pending.side_effect = lambda unit_type: (
            pending_hatcheries if unit_type == UnitTypeId.HATCHERY else 0
        )
        bot.enemy_units.closer_than.return_value.amount = 0

        def units_by_type(unit_type):
            group = MagicMock()
            group.amount = 0
            return group

        bot.units.side_effect = units_by_type
        return bot

    def _make_blackboard(self, request):
        blackboard = MagicMock()
        blackboard.build_order_complete = False
        blackboard.get_next_production.side_effect = [request, None]
        blackboard.get_authority_priority.return_value = 0
        return blackboard

    def test_reserve_blocks_queen_while_natural_is_pending(self):
        bot = self._make_bot(time=150.0, ready_bases=1, pending_hatcheries=1)
        blackboard = self._make_blackboard((UnitTypeId.QUEEN, 1, "DefenseCoordinator"))
        controller = ProductionController(bot, blackboard)

        asyncio.run(controller._process_production_queue())

        bot.can_afford.assert_not_called()
        blackboard.request_production.assert_called_with(
            UnitTypeId.QUEEN, 1, "DefenseCoordinator", 0
        )

    def test_pending_natural_in_townhall_amount_still_blocks_queen(self):
        bot = self._make_bot(time=150.0, ready_bases=1, pending_hatcheries=1)
        bot.townhalls.amount = 2
        bot.townhalls.ready.amount = 1
        blackboard = self._make_blackboard((UnitTypeId.QUEEN, 1, "DefenseCoordinator"))
        controller = ProductionController(bot, blackboard)

        asyncio.run(controller._process_production_queue())

        bot.can_afford.assert_not_called()
        blackboard.request_production.assert_called_with(
            UnitTypeId.QUEEN, 1, "DefenseCoordinator", 0
        )

    def test_pending_third_releases_queen_production(self):
        bot = self._make_bot(time=190.0, ready_bases=2, pending_hatcheries=1)
        townhall = MagicMock()
        bot.townhalls.ready.idle = [townhall]
        blackboard = self._make_blackboard((UnitTypeId.QUEEN, 1, "DefenseCoordinator"))
        controller = ProductionController(bot, blackboard)

        asyncio.run(controller._process_production_queue())

        townhall.train.assert_called_once_with(UnitTypeId.QUEEN)
        bot.do.assert_called_once()

    def test_fourth_base_reserve_blocks_queen_on_three_bases(self):
        bot = self._make_bot(time=370.0, ready_bases=3, pending_hatcheries=0)
        blackboard = self._make_blackboard((UnitTypeId.QUEEN, 1, "DefenseCoordinator"))
        controller = ProductionController(bot, blackboard)

        asyncio.run(controller._process_production_queue())

        bot.can_afford.assert_not_called()
        blackboard.request_production.assert_called_with(
            UnitTypeId.QUEEN, 1, "DefenseCoordinator", 0
        )

    def test_pending_fourth_releases_queen_production(self):
        bot = self._make_bot(time=370.0, ready_bases=3, pending_hatcheries=1)
        townhall = MagicMock()
        bot.townhalls.ready.idle = [townhall]
        blackboard = self._make_blackboard((UnitTypeId.QUEEN, 1, "DefenseCoordinator"))
        controller = ProductionController(bot, blackboard)

        asyncio.run(controller._process_production_queue())

        townhall.train.assert_called_once_with(UnitTypeId.QUEEN)

    def test_overlord_is_allowed_during_third_base_reserve(self):
        bot = self._make_bot(time=150.0, ready_bases=1, pending_hatcheries=1)
        blackboard = self._make_blackboard((UnitTypeId.OVERLORD, 1, "UnitFactory"))
        controller = ProductionController(bot, blackboard)

        self.assertTrue(controller._should_reserve_third_base_minerals())
        self.assertTrue(
            controller._can_spend_during_third_base_reserve(
                UnitTypeId.OVERLORD, "UnitFactory"
            )
        )

    def test_zergling_is_allowed_to_restore_minimum_defense(self):
        bot = self._make_bot(time=230.0, ready_bases=2, pending_hatcheries=0)
        blackboard = self._make_blackboard((UnitTypeId.ZERGLING, 1, "UnitFactory"))
        controller = ProductionController(bot, blackboard)

        asyncio.run(controller._process_production_queue())

        bot.do.assert_called_once_with(
            ("train", UnitTypeId.ZERGLING), subtract_cost=True
        )
        blackboard.request_production.assert_not_called()

    def test_zergling_is_blocked_after_minimum_defense_is_met(self):
        bot = self._make_bot(time=230.0, ready_bases=2, pending_hatcheries=0)
        bot.supply_army = 10
        blackboard = self._make_blackboard((UnitTypeId.ZERGLING, 1, "UnitFactory"))
        controller = ProductionController(bot, blackboard)

        asyncio.run(controller._process_production_queue())

        bot.do.assert_not_called()
        blackboard.request_production.assert_called_with(
            UnitTypeId.ZERGLING, 1, "UnitFactory", 0
        )

    def _run_queen_then_roach(self, idle_hatcheries, affordable):
        bot = self._make_bot(time=190.0, ready_bases=2, pending_hatcheries=1)
        bot.townhalls.ready.idle = idle_hatcheries
        bot.can_afford.side_effect = lambda unit_type: unit_type in affordable
        blackboard = GameStateBlackboard()
        blackboard.request_production(UnitTypeId.QUEEN, 1, "DefenseCoordinator", 0)
        blackboard.request_production(UnitTypeId.ROACH, 1, "UnitFactory", 1)

        asyncio.run(ProductionController(bot, blackboard)._process_production_queue())
        return bot, blackboard

    def test_queen_waiting_for_a_busy_hatchery_does_not_block_the_queue(self):
        """해처리가 모두 퀸을 만드는 동안에도 뒤에 있는 유닛은 생산해야 한다."""
        bot, blackboard = self._run_queen_then_roach(
            idle_hatcheries=[], affordable={UnitTypeId.QUEEN, UnitTypeId.ROACH}
        )

        bot.do.assert_called_once_with(("train", UnitTypeId.ROACH), subtract_cost=True)
        self.assertEqual(
            blackboard.get_next_production(),
            (UnitTypeId.QUEEN, 1, "DefenseCoordinator"),
        )

    def test_queue_saves_minerals_for_a_queen_that_can_start(self):
        """쉬는 해처리가 있으면 뒤의 유닛이 퀸에 쓸 미네랄을 먼저 쓰지 않는다."""
        bot, _ = self._run_queen_then_roach(
            idle_hatcheries=[MagicMock()], affordable={UnitTypeId.ROACH}
        )

        bot.do.assert_not_called()


class TestProductionIntegration(unittest.TestCase):
    def setUp(self):
        self.hatch = Mock(tag=1)
        self.bot = SimpleNamespace(
            time=100,
            minerals=500,
            vespene=100,
            supply_left=10,
            supply_cap=40,
            already_pending=Mock(return_value=0),
            calculate_supply_cost=SUPPLY_COST.__getitem__,
            larva=[],
            townhalls=SimpleNamespace(ready=SimpleNamespace(idle=[self.hatch])),
            can_afford=Mock(return_value=True),
            do=Mock(return_value=True),
            tech_requirement_progress=Mock(return_value=1),
            structures=Mock(return_value=SimpleNamespace(ready=True, exists=True)),
        )
        names = {
            "blackboard",
            "defense_coordinator",
            "production_controller",
            "unit_factory",
        }
        factory = ManagerFactory(self.bot)
        factory.register_managers(
            [cfg for cfg in get_all_manager_configs() if cfg.attribute_name in names]
        )
        self.assertEqual(factory.initialize_all(verbose=False)["succeeded"], len(names))
        self.board = self.bot.blackboard
        self.controller = self.bot.production_controller

    def _ranged_deficit(self, lings=29, hydras=0, tech=UnitTypeId.HYDRALISKDEN):
        bot = self.bot
        bot.time, bot.minerals, bot.vespene = 403, 54, 310
        bot.supply_army, bot.supply_workers, bot.supply_left = 19, 41, 6
        bot.townhalls.ready.amount = 4
        bot.state = SimpleNamespace(score=SimpleNamespace(collection_rate_minerals=1651))
        bot.enemy_units, bot.actions = [], []
        self.board.build_order_complete = True
        self.board.set("unit_ratios", {"zergling": 0.1, "hydralisk": 0.25, "roach": 0.25})
        counts = {UnitTypeId.ZERGLING: lings, UnitTypeId.HYDRALISK: hydras}
        bot.units = lambda kind: SimpleNamespace(amount=counts.get(kind, 0))
        bot.structures = lambda kind: SimpleNamespace(
            ready=SimpleNamespace(exists=kind == tech)
        )
        costs = {
            UnitTypeId.ZERGLING: (50, 0),
            UnitTypeId.ROACH: (75, 25),
            UnitTypeId.HYDRALISK: (100, 50),
        }
        bot.calculate_cost = lambda kind: SimpleNamespace(
            minerals=costs[kind][0], vespene=costs[kind][1]
        )
        bot.can_afford = lambda kind: (
            bot.minerals >= costs[kind][0] and bot.vespene >= costs[kind][1]
        )
        return ProductionResilience(bot), Mock(tag=2)

    def _late_zvz_fallback(self, lings=17, roaches=9, distance=130):
        fallback, larva = self._ranged_deficit(tech=UnitTypeId.ROACHWARREN)
        bot = self.bot
        bot.time, bot.minerals, bot.vespene = 703.4, 50, 221
        bot.supply_army, bot.supply_left = 49, 25
        counts = {UnitTypeId.ZERGLING: lings, UnitTypeId.ROACH: roaches}
        bot.units = lambda kind: SimpleNamespace(amount=counts.get(kind, 0))
        bot.structures = Units(
            [
                SimpleNamespace(type_id=UnitTypeId.ROACHWARREN, is_ready=True),
                SimpleNamespace(type_id=UnitTypeId.HYDRALISKDEN, is_ready=False),
            ],
            bot,
        )
        bot.enemy_units = Units(
            [
                SimpleNamespace(type_id=UnitTypeId.ROACH, is_visible=True)
                for _ in range(10)
            ],
            bot,
        )
        bot._distance_units_to_pos = lambda units, base: [distance] * len(units)
        strategy = StrategyManager(bot, self.board)
        strategy.detected_enemy_race = EnemyRace.ZERG
        strategy.game_phase = GamePhase.LATE
        strategy._cached_enemy_composition = {"ROACH": 10}
        strategy._apply_zvz_composition_timeline()
        return fallback, larva

    def test_late_zvz_saves_one_roach_payment_while_hydra_den_is_building(self):
        fallback, larva = self._late_zvz_fallback()
        self.assertFalse(asyncio.run(fallback._produce_army_unit(larva)))
        larva.train.assert_not_called()
        self.bot.minerals = 75
        self.assertTrue(asyncio.run(fallback._produce_army_unit(larva)))
        larva.train.assert_called_once_with(UnitTypeId.ROACH)

    def _depleted_zvz(self, distance=128):
        fallback, larva = self._late_zvz_fallback(10, 1, distance)
        self.bot.time, self.bot.minerals, self.bot.vespene = 722.1, 59, 164
        self.bot.supply_army = 29
        self.bot.townhalls = [self.hatch]
        return fallback, larva

    def test_late_zvz_distant_roaches_allow_rebuilding_the_ranged_line(self):
        fallback, larva = self._depleted_zvz()
        self.assertFalse(asyncio.run(fallback._produce_army_unit(larva)))
        larva.train.assert_not_called()
        self.bot.minerals = 75
        self.assertTrue(asyncio.run(fallback._produce_army_unit(larva)))
        larva.train.assert_called_once_with(UnitTypeId.ROACH)

    def test_late_zvz_threat_at_the_hatchery_keeps_immediate_lings(self):
        fallback, larva = self._depleted_zvz(distance=6)
        self.assertTrue(fallback._has_active_base_threat())
        self._expect_lings(fallback, larva)

    def test_late_zvz_reported_base_attack_overrides_distant_roaches(self):
        fallback, larva = self._depleted_zvz()
        self.board.attacked_bases.add(self.hatch.tag)
        self._expect_lings(fallback, larva)

    def test_late_zvz_hidden_roaches_do_not_delay_the_first_defenders(self):
        fallback, larva = self._depleted_zvz()
        for enemy in self.bot.enemy_units:
            enemy.is_visible = False
        self._expect_lings(fallback, larva)

    def test_late_zvz_last_free_supply_after_other_orders_still_allows_lings(self):
        fallback, larva = self._depleted_zvz()
        self.controller._reserved_supply = self.bot.supply_left - 1
        self._expect_lings(fallback, larva)

    def test_late_zvz_low_total_army_uses_immediate_defense(self):
        fallback, larva = self._depleted_zvz()
        self.bot.supply_army = 7
        self._expect_lings(fallback, larva)

    def test_late_zvz_no_mineral_income_keeps_available_defenders(self):
        fallback, larva = self._depleted_zvz()
        self.bot.state.score.collection_rate_minerals = 0
        self._expect_lings(fallback, larva)

    def test_balancer_saves_for_missing_hydra_instead_of_another_ling_pair(self):
        fallback, larva = self._ranged_deficit()
        self.assertFalse(asyncio.run(fallback._produce_army_unit(larva)))
        larva.train.assert_not_called()
        self.bot.minerals = 100
        self.assertTrue(asyncio.run(fallback._produce_army_unit(larva)))
        larva.train.assert_called_once_with(UnitTypeId.HYDRALISK)

    def test_balancer_saves_for_roach_with_only_warren_and_one_gas_payment(self):
        fallback, larva = self._ranged_deficit(tech=UnitTypeId.ROACHWARREN)
        self.bot.vespene = 25
        self.assertFalse(asyncio.run(fallback._produce_army_unit(larva)))
        self.bot.minerals = 75
        self.assertTrue(asyncio.run(fallback._produce_army_unit(larva)))
        larva.train.assert_called_once_with(UnitTypeId.ROACH)

    def _expect_lings(self, fallback, larva):
        self.assertTrue(asyncio.run(fallback._produce_army_unit(larva)))
        larva.train.assert_called_once_with(UnitTypeId.ZERGLING)

    def test_incomplete_opening_keeps_its_ling_order(self):
        fallback, larva = self._ranged_deficit()
        self.board.build_order_complete = False
        self._expect_lings(fallback, larva)

    def test_ranged_reserve_needs_a_minimum_defense(self):
        self._expect_lings(*self._ranged_deficit(lings=8))

    def test_ranged_reserve_requires_mineral_income(self):
        fallback, larva = self._ranged_deficit()
        self.bot.state.score.collection_rate_minerals = 0
        self._expect_lings(fallback, larva)

    def test_ranged_reserve_requires_gas(self):
        fallback, larva = self._ranged_deficit()
        self.bot.vespene = 49
        self._expect_lings(fallback, larva)

    def test_ranged_reserve_counts_supply_used_by_queue(self):
        fallback, larva = self._ranged_deficit()
        self.controller._reserved_supply = 5
        self._expect_lings(fallback, larva)

    def test_reaching_hydra_cost_does_not_double_spend_reserved_supply(self):
        fallback, larva = self._ranged_deficit()
        self.bot.minerals = 100
        self.controller._reserved_supply = 5
        self._expect_lings(fallback, larva)

    def test_no_larva_order_when_queue_has_reserved_last_supply(self):
        fallback, larva = self._ranged_deficit(lings=8)
        self.controller._reserved_supply = self.bot.supply_left
        self.assertFalse(asyncio.run(fallback._produce_army_unit(larva)))
        larva.train.assert_not_called()

    def test_ranged_reserve_requires_finished_tech(self):
        self._expect_lings(*self._ranged_deficit(tech=None))

    def test_ranged_reserve_respects_ling_strategy(self):
        fallback, larva = self._ranged_deficit()
        self.board.set("unit_ratios", {"zergling": 1.0})
        self._expect_lings(fallback, larva)

    def test_ranged_reserve_counts_hydra_eggs(self):
        fallback, larva = self._ranged_deficit(lings=24, hydras=7)
        self.bot.already_pending.side_effect = lambda kind: int(
            kind == UnitTypeId.HYDRALISK
        )
        self._expect_lings(fallback, larva)

    def test_ranged_reserve_counts_hydra_order_in_same_step(self):
        fallback, larva = self._ranged_deficit(lings=24, hydras=7)
        self.bot.actions.append(SimpleNamespace(ability=AbilityId.LARVATRAIN_HYDRALISK))
        self._expect_lings(fallback, larva)

    def _tank_defense(self, minerals=59):
        bot = self.bot
        bot.time = 706
        bot.minerals = minerals
        bot.vespene = 578
        bot.supply_army = 12
        bot.supply_workers = 30
        bot.state = SimpleNamespace(
            score=SimpleNamespace(collection_rate_minerals=1100)
        )
        bot.enemy_units = [
            SimpleNamespace(type_id=UnitTypeId.SIEGETANKSIEGED, is_visible=True)
        ]
        bot.structures = Mock(
            return_value=SimpleNamespace(ready=SimpleNamespace(exists=True))
        )
        bot.actions = []
        bot.larva = [Mock(tag=2)]
        bot.units = lambda kind: SimpleNamespace(
            amount=8 if kind == UnitTypeId.ZERGLING else 0
        )
        bot.can_afford = lambda kind: bot.minerals >= (
            75 if kind == UnitTypeId.ROACH else 50
        )
        self.board.request_production(UnitTypeId.ZERGLING, 3, "DefenseCoordinator", 0)
        return bot.larva[0]

    def test_two_producers_save_for_first_roach_without_losing_defense_order(self):
        larva = self._tank_defense()
        fallback = ProductionResilience(self.bot)
        asyncio.run(self.controller._process_production_queue())
        self.assertFalse(asyncio.run(fallback._produce_army_unit(larva)))
        larva.train.assert_not_called()
        self.bot.minerals = 79
        asyncio.run(self.controller._process_production_queue())
        larva.train.assert_called_once_with(UnitTypeId.ROACH)
        self.assertEqual(self.controller.units_produced[UnitTypeId.ROACH], 1)
        self.assertEqual(
            self.board.production_queue[0],
            [(UnitTypeId.ZERGLING, 3, "DefenseCoordinator")],
        )

    def test_balancer_can_start_roach_while_rebuilding_defense(self):
        larva = self._tank_defense(75)
        self.bot.enemy_units[0].type_id = UnitTypeId.SIEGETANK
        self.assertTrue(
            asyncio.run(ProductionResilience(self.bot)._produce_army_unit(larva))
        )
        larva.train.assert_called_once_with(UnitTypeId.ROACH)

    def test_queued_roach_releases_reserve_within_same_step(self):
        larva = self._tank_defense()
        self.bot.actions.append(SimpleNamespace(ability=AbilityId.LARVATRAIN_ROACH))
        asyncio.run(self.controller._process_production_queue())
        larva.train.assert_called_once_with(UnitTypeId.ZERGLING)

    def test_roach_egg_releases_defense_queue(self):
        larva = self._tank_defense()
        self.bot.already_pending.side_effect = lambda kind: int(
            kind == UnitTypeId.ROACH
        )
        asyncio.run(self.controller._process_production_queue())
        larva.train.assert_called_once_with(UnitTypeId.ZERGLING)

    def test_ravager_cocoon_releases_defense_queue(self):
        larva = self._tank_defense()
        self.bot.units = lambda kind: SimpleNamespace(
            amount=int(kind == UnitTypeId.RAVAGERCOCOON)
        )
        asyncio.run(self.controller._process_production_queue())
        larva.train.assert_called_once_with(UnitTypeId.ZERGLING)

    def test_hidden_tank_does_not_delay_defense(self):
        larva = self._tank_defense()
        self.bot.enemy_units[0].is_visible = False
        asyncio.run(self.controller._process_production_queue())
        larva.train.assert_called_once_with(UnitTypeId.ZERGLING)

    def test_no_mining_does_not_stall_defense(self):
        larva = self._tank_defense()
        self.bot.state.score.collection_rate_minerals = 0
        asyncio.run(self.controller._process_production_queue())
        larva.train.assert_called_once_with(UnitTypeId.ZERGLING)

    def test_no_standing_army_keeps_emergency_lings(self):
        larva = self._tank_defense()
        self.bot.supply_army = 0
        asyncio.run(self.controller._process_production_queue())
        larva.train.assert_called_once_with(UnitTypeId.ZERGLING)

    def test_no_warren_keeps_emergency_lings(self):
        larva = self._tank_defense()
        self.bot.structures.return_value.ready.exists = False
        asyncio.run(self.controller._process_production_queue())
        larva.train.assert_called_once_with(UnitTypeId.ZERGLING)

    def test_no_morph_gas_keeps_emergency_lings(self):
        larva = self._tank_defense()
        self.bot.vespene = 99
        asyncio.run(self.controller._process_production_queue())
        larva.train.assert_called_once_with(UnitTypeId.ZERGLING)

    def test_reserved_supply_protects_other_orders(self):
        larva = self._tank_defense()
        self.controller._reserved_supply = self.bot.supply_left - 1
        asyncio.run(self.controller._process_production_queue())
        larva.train.assert_called_once_with(UnitTypeId.ZERGLING)

    def test_rush_trains_first_queen_without_larvae(self):
        self.assertIs(self.bot.unit_factory.blackboard, self.board)
        self.assertIs(self.controller.blackboard, self.board)
        self.board.set("is_rush_detected", True)
        self.bot.supply_used = 20
        asyncio.run(self.bot.defense_coordinator._early_game_defense())
        asyncio.run(self.controller.execute(1))
        self.assertEqual(self.board.authority_mode, AuthorityMode.EMERGENCY)
        self.hatch.train.assert_called_once_with(UnitTypeId.QUEEN)
        self.assertEqual(self.board.get_next_production()[0], UnitTypeId.ZERGLING)
        self.assertIsNone(self.board.get_next_production())

    def test_larvae_are_used_once_and_unfilled_orders_keep_priority(self):
        first, second = Mock(tag=2), Mock(tag=3)
        self.bot.larva = [first, second]
        self.board.request_production(UnitTypeId.ZERGLING, 1, "DefenseCoordinator", 0)
        self.board.request_production(UnitTypeId.ROACH, 3, "UnitFactory", 1)
        asyncio.run(self.controller.execute(1))
        first.train.assert_called_once_with(UnitTypeId.ZERGLING)
        second.train.assert_called_once_with(UnitTypeId.ROACH)
        self.assertEqual(
            self.board.production_queue[1], [(UnitTypeId.ROACH, 2, "UnitFactory")]
        )
        self.board.request_production(UnitTypeId.ROACH, 1, "UnitFactory", 2)
        self.assertEqual(
            self.board.get_next_production(), (UnitTypeId.ROACH, 1, "UnitFactory")
        )
        self.assertIsNone(self.board.get_next_production())

    def test_issued_and_failed_commands_do_not_inflate_production(self):
        busy, rejected, free = Mock(tag=2), Mock(tag=3), Mock(tag=4)
        self.bot.unit_tags_received_action = {2}
        rejected.train.return_value = False
        free.train.return_value = True
        self.bot.larva = [busy, rejected, free]
        self.controller.request_unit(UnitTypeId.ROACH, count=2)
        asyncio.run(self.controller.execute(1))
        busy.train.assert_not_called()
        self.bot.do.assert_not_called()
        self.assertEqual(self.controller.units_produced[UnitTypeId.ROACH], 1)
        self.assertEqual(self.board.get_next_production()[1], 1)

    def test_supply_limits_a_batch_and_keeps_unfilled_orders_for_next_step(self):
        self.bot.supply_left = 2
        self.bot.already_pending.return_value = 1
        first, second, third = Mock(tag=2), Mock(tag=3), Mock(tag=4)
        for larva in (first, second, third):
            larva.train.return_value = True
        self.bot.larva = [first, second, third]
        self.board.request_production(UnitTypeId.ROACH, 3, "UnitFactory", 1)

        asyncio.run(self.controller.execute(1))
        self.assertEqual(self.controller.units_produced, {UnitTypeId.ROACH: 1})
        self.assertEqual(
            self.board.production_queue[1], [(UnitTypeId.ROACH, 2, "UnitFactory")]
        )
        second.train.assert_not_called()
        third.train.assert_not_called()

        self.bot.supply_left = 4
        self.bot.larva = [second, third]
        asyncio.run(self.controller.execute(2))
        self.assertEqual(self.controller.units_produced, {UnitTypeId.ROACH: 3})
        self.assertIsNone(self.board.get_next_production())

    def test_queen_and_larvae_share_supply_even_after_a_rejected_order(self):
        self.bot.supply_left = 3
        self.bot.already_pending.return_value = 1
        rejected, free, extra = Mock(tag=2), Mock(tag=3), Mock(tag=4)
        rejected.train.return_value = False
        self.bot.larva = [rejected, free, extra]
        self.board.request_production(UnitTypeId.QUEEN, 1, "DefenseCoordinator", 0)
        self.board.request_production(UnitTypeId.ZERGLING, 2, "UnitFactory", 1)

        asyncio.run(self.controller.execute(1))
        self.hatch.train.assert_called_once_with(UnitTypeId.QUEEN)
        free.train.assert_called_once_with(UnitTypeId.ZERGLING)
        extra.train.assert_not_called()
        self.assertEqual(self.controller.production_failures, 1)
        self.assertEqual(
            self.board.get_next_production(), (UnitTypeId.ZERGLING, 1, "UnitFactory")
        )

    def test_automatic_overlord_uses_supply_after_queued_orders(self):
        self.bot.supply_left = 6
        first, second = Mock(tag=2), Mock(tag=3)
        self.bot.larva = [first, second]
        self.controller.request_unit(UnitTypeId.ROACH)
        asyncio.run(self.controller.execute(1))
        first.train.assert_called_once_with(UnitTypeId.ROACH)
        second.train.assert_called_once_with(UnitTypeId.OVERLORD)

    def test_overlord_can_recover_negative_supply(self):
        self.bot.supply_left = -2
        self.bot.larva = [Mock(tag=2)]
        asyncio.run(self.controller.execute(1))
        self.bot.larva[0].train.assert_called_once_with(UnitTypeId.OVERLORD)

    def test_one_pending_overlord_covers_an_eight_supply_deficit(self):
        self.bot.supply_left = -2
        self.bot.already_pending.return_value = 1
        self.bot.larva = [Mock(tag=2)]
        asyncio.run(self.controller.execute(1))
        self.bot.larva[0].train.assert_not_called()

    def test_overseer_morph_uses_an_overlord_instead_of_a_larva(self):
        overlord = Mock(tag=8)
        self.bot.units = Mock(
            return_value=SimpleNamespace(ready=SimpleNamespace(idle=[overlord]))
        )
        self.controller.request_unit(UnitTypeId.OVERSEER)
        asyncio.run(self.controller.execute(1))
        self.bot.units.assert_called_with(UnitTypeId.OVERLORD)
        overlord.train.assert_called_once_with(UnitTypeId.OVERSEER)
        self.assertIsNone(self.board.get_next_production())

    def test_auto_supply_skips_larva_used_by_queue(self):
        self.bot.supply_left = 2
        self.bot.already_pending = Mock(return_value=0)
        first, second = Mock(tag=2), Mock(tag=3)
        self.bot.larva = [first, second]
        self.controller.request_unit(UnitTypeId.DRONE)
        asyncio.run(self.controller.execute(1))
        first.train.assert_called_once_with(UnitTypeId.DRONE)
        second.train.assert_called_once_with(UnitTypeId.OVERLORD)


if __name__ == "__main__":
    unittest.main()
