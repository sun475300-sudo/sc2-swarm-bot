"""Atlas 공개 리플레이에서 뽑은 주요 분기와 생산 권한 검증."""

import asyncio
import csv
import math
import sys
from pathlib import Path
from statistics import median
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from sc2.bot_ai import BotAI
from sc2.data import Race
from sc2.ids.ability_id import AbilityId
from sc2.ids.unit_typeid import UnitTypeId as Unit
from sc2.ids.upgrade_id import UpgradeId
from sc2.position import Point2
from sc2.units import Units

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from blackboard import Blackboard, ThreatLevel
from early_scout_system import EarlyScoutSystem
from production_controller import ProductionController
from strategy.atlas_opening import AtlasOpening, MATCHUPS, target_at
from strategy_manager import StrategyManager, StrategyMode


def piece(kind, tag, ready=True):
    position = Point2((4, 4))
    item = Mock(
        tag=tag,
        type_id=kind,
        position=position,
        position_tuple=position,
        is_ready=ready,
        is_idle=True,
        can_attack_air=True,
        is_flying=False,
    )
    item.train.return_value = True
    return item


@pytest.fixture
def bot():
    b = BotAI()
    b.blackboard = Blackboard()
    b.enemy_race = Race.Terran
    b.game_info = SimpleNamespace(
        player_start_location=Point2((0, 0)), map_center=Point2((50, 50))
    )
    b.state = SimpleNamespace(game_loop=0, upgrades=set())
    b.supply_cap = b.supply_used = 14
    b.supply_left = 0
    b.minerals, b.vespene = 350, 0
    b.larva = Units([piece(Unit.LARVA, 1)], b)
    b.townhalls.append(piece(Unit.HATCHERY, 2))
    b.vespene_geyser = Mock()
    b.vespene_geyser.closer_than.return_value = [piece(Unit.VESPENEGEYSER, 3)]
    b.units.extend(piece(Unit.DRONE, tag) for tag in range(100, 118))
    b.build = AsyncMock(return_value=True)
    b.get_next_expansion = AsyncMock(return_value=Point2((12, 10)))
    b.can_afford = Mock(return_value=True)
    b.calculate_supply_cost = lambda unit: {
        Unit.OVERLORD: 0,
        Unit.OVERSEER: 0,
        Unit.DRONE: 1,
        Unit.ZERGLING: 1,
    }.get(unit, 2)
    b.tech_requirement_progress = Mock(return_value=1)
    b.already_pending = Mock(return_value=0)
    b.already_pending_upgrade = Mock(return_value=0)
    b.research = Mock(return_value=True)
    b.atlas_opening = AtlasOpening(b)
    b.production_controller = ProductionController(b, b.blackboard)
    return b


def step(bot, second):
    bot.state.game_loop = round(second * 22.4)
    asyncio.run(bot.production_controller.execute(1))


def test_extractor_trick_cancels_only_after_extra_drone(bot):
    step(bot, 12)
    assert bot.build.await_args.args == (Unit.EXTRACTOR,)
    gas = piece(Unit.EXTRACTOR, 4, ready=False)
    bot.gas_buildings.append(gas)
    bot.supply_used, bot.supply_left = 13, 1
    bot.larva.first.train.return_value = False
    step(bot, 13)
    gas.assert_not_called()
    bot.larva.first.train.return_value = True
    step(bot, 14)
    bot.larva.first.train.assert_called_with(Unit.DRONE)
    gas.assert_called_once_with(AbilityId.CANCEL_BUILDINPROGRESS)
    step(bot, 15)
    bot.larva.first.train.assert_called_with(Unit.OVERLORD)
    assert bot.atlas_opening.active


def test_hatch_gas_pool_third_with_natural_pending(bot):
    bot.supply_cap = 22
    step(bot, 41)
    bot.already_pending.side_effect = lambda kind: int(kind == Unit.HATCHERY)
    step(bot, 62)
    bot.structures.append(piece(Unit.EXTRACTOR, 3))
    step(bot, 67)
    bot.structures.append(piece(Unit.SPAWNINGPOOL, 4, ready=False))
    step(bot, 98)
    assert bot.atlas_opening.active
    assert [call.args[0] for call in bot.build.await_args_list] == [
        Unit.HATCHERY,
        Unit.EXTRACTOR,
        Unit.SPAWNINGPOOL,
        Unit.HATCHERY,
    ]


def test_blocked_expansion_yields_to_standard_production(bot):
    bot.supply_cap = 22
    bot.supply_left = 8
    bot.get_next_expansion.return_value = None
    step(bot, 45)
    bot.build.assert_not_awaited()
    step(bot, 91)
    assert not bot.atlas_opening.active


async def test_first_empty_scout_report_does_not_abort_atlas(bot):
    bot.iteration = 3
    bot.state.game_loop = 12
    bot.supply_used, bot.supply_left = 13, 1
    manager = StrategyManager(bot, bot.blackboard)
    await EarlyScoutSystem(bot).execute(bot.iteration)
    assert bot.blackboard.get("early_scout_last_report_time") == bot.time
    manager.update()
    await bot.production_controller.execute(bot.iteration)

    assert not bot.blackboard.threat.is_rushing
    assert not manager.early_scout_pressure_active
    assert not manager.early_scout_greed_suppressed
    assert not manager.emergency_spine_requested
    assert bot.atlas_opening.active
    bot.larva.first.train.assert_called_once_with(Unit.DRONE)


@pytest.mark.parametrize(
    "structure, rush", [(Unit.REFINERY, False), (Unit.SPAWNINGPOOL, True)]
)
async def test_early_gas_warns_but_early_pool_stops_atlas(bot, structure, rush):
    bot.iteration = 380
    bot.state.game_loop = round(68 * 22.4)
    bot.game_info.start_locations = []
    bot.enemy_structures.append(piece(structure, 900))
    manager = StrategyManager(bot, bot.blackboard)
    await EarlyScoutSystem(bot).execute(bot.iteration)
    manager.update()

    assert manager.current_mode == StrategyMode.DEFENSIVE
    assert manager.early_scout_pressure_active
    assert bot.blackboard.threat.is_rushing is rush
    assert bot.atlas_opening.should_exit() is rush
    if structure == Unit.REFINERY:
        assert manager.emergency_spore_requested


async def test_empty_scout_report_does_not_mask_an_attack_at_home(bot):
    bot.iteration = 120
    bot.state.game_loop = 480
    bot.intel = SimpleNamespace(
        is_under_attack=lambda: True, has_tech_alert=lambda _: False
    )
    manager = StrategyManager(bot, bot.blackboard)
    await EarlyScoutSystem(bot).execute(bot.iteration)
    manager.update()

    assert manager.emergency_active
    assert bot.blackboard.threat.is_rushing
    assert bot.atlas_opening.should_exit()


def test_rush_disables_opening_and_trains_emergency_queen_without_larva(bot):
    bot.larva.clear()
    bot.supply_cap, bot.supply_left = 22, 8
    bot.blackboard.set("is_rush_detected", True)
    bot.blackboard.request_production(Unit.QUEEN, 1, "DefenseCoordinator", 0)
    bot.townhalls.append(piece(Unit.HATCHERY, 4))
    step(bot, 156)
    assert not bot.atlas_opening.active
    bot.townhalls.first.train.assert_called_once_with(Unit.QUEEN)
    bot.build.assert_not_awaited()


@pytest.mark.parametrize("race", [Race.Zerg, Race.Terran, Race.Protoss])
def test_production_targets_match_replay_medians(race):
    source = Path(__file__).resolve().parents[2] / "docs" / "atlas-observations.csv"
    with source.open(encoding="utf-8") as stream:
        games = [row for row in csv.DictReader(stream) if row["race"] == race.name[0]]
    assert len({row["match"] for row in games}) == 16
    assert all(float(row["hatch"]) < float(row["pool"]) for row in games)
    assert all(bool(row["warren"]) == (race == Race.Terran) for row in games)
    plan = MATCHUPS[race]
    for seconds in range(120, 361, 60):
        key = f"workers{seconds}"
        workers = median(int(row[key]) for row in games if row[key])
        assert target_at(seconds, 120, plan.workers) == math.floor(workers + 0.5)
        if seconds >= 180:
            key = f"lings{seconds}"
            lings = median(int(row[key]) for row in games if row[key])
            assert target_at(seconds, 180, plan.lings) == 2 * math.ceil(lings / 2)


@pytest.mark.parametrize(
    "race,expected", [(Race.Zerg, Unit.ZERGLING), (Race.Terran, Unit.DRONE)]
)
def test_larva_allocation_depends_on_matchup(bot, race, expected):
    bot.enemy_race = race
    bot.supply_cap, bot.supply_left = 65, 12
    bot.townhalls.extend([piece(Unit.HATCHERY, 4), piece(Unit.HATCHERY, 5)])
    bot.structures.extend(
        [
            piece(Unit.EXTRACTOR, 6),
            piece(Unit.SPAWNINGPOOL, 7),
            piece(Unit.EVOLUTIONCHAMBER, 17),
        ]
    )
    bot.units.extend(piece(Unit.QUEEN, tag) for tag in range(8, 15))
    bot.units.extend(piece(Unit.ZERGLING, tag) for tag in range(20, 36))
    bot.atlas_opening.lings_ordered = 20
    step(bot, 240)
    assert bot.atlas_opening.active
    bot.larva.first.train.assert_called_once_with(expected)


@pytest.fixture
def behind_worker_target(bot):
    bot.enemy_race = Race.Zerg
    bot.supply_cap, bot.supply_left = 42, 7
    bot.townhalls.extend(piece(Unit.HATCHERY, i) for i in (4, 5))
    bot.structures.extend(
        [
            piece(Unit.EXTRACTOR, 6),
            piece(Unit.SPAWNINGPOOL, 7),
            piece(Unit.EVOLUTIONCHAMBER, 8),
        ]
    )
    del bot.units[16:]
    bot.units.extend(piece(Unit.QUEEN, tag) for tag in (20, 21))
    bot.units.extend(piece(Unit.ZERGLING, tag) for tag in range(30, 36))
    bot.already_pending.side_effect = lambda kind: 4 if kind == Unit.ZERGLING else 0
    bot.atlas_opening.lings_ordered = 14
    bot.minerals = 54
    bot.can_afford.side_effect = lambda kind: kind in (Unit.DRONE, Unit.ZERGLING)
    return bot


def test_peaceful_ling_wave_leaves_larvae_for_workers(behind_worker_target):
    bot = behind_worker_target
    step(bot, 196.61)
    bot.larva.first.train.assert_called_once_with(Unit.DRONE)
    assert bot.atlas_opening.lings_ordered == 14


def test_pending_drones_reduce_worker_deficit_before_next_egg(behind_worker_target):
    bot = behind_worker_target
    bot.already_pending.side_effect = lambda kind: {
        Unit.DRONE: 2,
        Unit.ZERGLING: 4,
    }.get(kind, 0)
    step(bot, 196.61)
    bot.larva.first.train.assert_called_once_with(Unit.ZERGLING)
    assert bot.atlas_opening.lings_ordered == 16


def test_worker_catchup_does_not_delay_defense_under_threat(behind_worker_target):
    bot = behind_worker_target
    bot.blackboard.threat.level = ThreatLevel.MEDIUM
    step(bot, 196.61)
    bot.larva.first.train.assert_called_once_with(Unit.ZERGLING)


def test_worker_catchup_does_not_replace_last_defenders(behind_worker_target):
    bot = behind_worker_target
    bot.units = bot.units.filter(lambda unit: unit.type_id != Unit.ZERGLING)
    bot.already_pending.side_effect = None
    step(bot, 196.61)
    bot.larva.first.train.assert_called_once_with(Unit.ZERGLING)


def test_failed_worker_order_falls_back_to_due_ling_pair(behind_worker_target):
    bot = behind_worker_target
    bot.larva.first.train.side_effect = [False, True]
    step(bot, 196.61)
    assert [cmd.args[0] for cmd in bot.larva.first.train.call_args_list] == [
        Unit.DRONE,
        Unit.ZERGLING,
    ]
    assert bot.atlas_opening.lings_ordered == 16


def test_speed_then_lair(bot):
    bot.supply_cap, bot.supply_left = 80, 10
    bot.vespene = 100
    bot.townhalls.extend([piece(Unit.HATCHERY, 4), piece(Unit.HATCHERY, 5)])
    bot.structures.extend(
        [bot.townhalls.first, piece(Unit.EXTRACTOR, 6), piece(Unit.SPAWNINGPOOL, 7)]
    )
    step(bot, 140)
    bot.research.assert_called_once_with(UpgradeId.ZERGLINGMOVEMENTSPEED)
    bot.state.upgrades.add(UpgradeId.ZERGLINGMOVEMENTSPEED)
    step(bot, 249)
    bot.townhalls.first.assert_called_once_with(
        AbilityId.UPGRADETOLAIR_LAIR, subtract_cost=True
    )


@pytest.mark.parametrize(
    "race,anti_air,expected",
    [
        (Race.Zerg, 6, Unit.MUTALISK),
        (Race.Protoss, 6, Unit.HYDRALISK),
        (Race.Terran, 0, Unit.MUTALISK),
    ],
)
def test_transition_and_handoff(bot, race, anti_air, expected):
    bot.enemy_race = race
    bot.enemy_units.extend(piece(Unit.MARINE, tag) for tag in range(anti_air))
    bot.townhalls.extend(piece(Unit.HATCHERY, i) for i in (4, 5, 6))
    bot.supply_cap, bot.supply_left = 120, 15
    bot.state.upgrades.add(UpgradeId.ZERGLINGMOVEMENTSPEED)
    bot.structures.extend(
        [
            piece(Unit.LAIR, 2),
            piece(Unit.SPAWNINGPOOL, 8),
            piece(Unit.EVOLUTIONCHAMBER, 9),
        ]
    )
    bot.state.upgrades.add(UpgradeId.ZERGMELEEWEAPONSLEVEL1)
    if race == Race.Terran:
        bot.structures.append(piece(Unit.ROACHWARREN, 18))
        bot.units.append(piece(Unit.OVERSEER, 19))
    bot.structures.extend(piece(Unit.EXTRACTOR, i) for i in range(10, 15))
    bot.vespene = 300
    step(bot, 385)
    tech = Unit.SPIRE if expected == Unit.MUTALISK else Unit.HYDRALISKDEN
    assert bot.build.await_args.args == (tech,)
    bot.structures.append(piece(tech, 16))
    step(bot, 469)
    bot.larva.first.train.assert_called_with(expected)
    bot.units.extend(piece(expected, tag) for tag in range(60, 66))
    step(bot, 470)
    assert not bot.atlas_opening.active


def test_terran_warren_follows_fourth_base(bot):
    bot.supply_cap, bot.supply_left = 90, 20
    bot.townhalls.extend(piece(Unit.HATCHERY, i) for i in (4, 5, 6))
    bot.structures.extend([piece(Unit.EXTRACTOR, 10), piece(Unit.SPAWNINGPOOL, 11)])
    step(bot, 262)
    assert bot.build.await_args.args == (Unit.ROACHWARREN,)


@pytest.mark.parametrize(
    "workers,existing,allowed",
    [(16, 1, False), (24, 1, True), (27, 2, False), (40, 2, True)],
)
def test_atlas_gas_expansion_requires_mineral_workers(bot, workers, existing, allowed):
    bot.enemy_race = Race.Zerg
    bot.state.game_loop = round(342 * 22.4)
    bot.workers = Units((piece(Unit.DRONE, i) for i in range(100, 100 + workers)), bot)
    bot.townhalls.extend(piece(Unit.HATCHERY, i) for i in (4, 5, 6))
    bot.structures.append(piece(Unit.EVOLUTIONCHAMBER, 10))
    bot.structures.extend(piece(Unit.EXTRACTOR, 20 + i) for i in range(existing))
    assert asyncio.run(bot.atlas_opening._tech()) is allowed
    if allowed:
        assert bot.build.await_args.args == (Unit.EXTRACTOR,)
    else:
        bot.build.assert_not_awaited()


def prepare_warren(bot):
    bot.supply_cap, bot.supply_left, bot.supply_workers = 90, 20, 29
    bot.state.score = SimpleNamespace(collection_rate_minerals=1427)
    bot.townhalls.extend(piece(Unit.HATCHERY, i) for i in (4, 5, 6))
    bot.structures.extend([piece(Unit.EXTRACTOR, 10), piece(Unit.SPAWNINGPOOL, 11)])
    bot.units.extend(piece(Unit.QUEEN, i) for i in (14, 15))
    bot.minerals = 54
    bot.can_afford.side_effect = lambda kind: (
        bot.minerals >= 150 if kind in {Unit.ROACHWARREN, Unit.QUEEN} else True
    )


def test_terran_warren_holds_larva_spending_until_construction_can_start(bot):
    prepare_warren(bot)
    step(bot, 262)
    bot.build.assert_not_awaited()
    bot.larva.first.train.assert_not_called()
    bot.minerals = 150
    step(bot, 267)
    assert bot.build.await_args.args == (Unit.ROACHWARREN,)
    bot.larva.first.train.assert_not_called()


@pytest.mark.parametrize("workers,rate", [(0, 1427), (29, 0)])
def test_stalled_mining_does_not_lock_larvae_for_warren(bot, workers, rate):
    prepare_warren(bot)
    bot.supply_workers = workers
    bot.state.score.collection_rate_minerals = rate
    step(bot, 262)
    bot.larva.first.train.assert_called_once_with(Unit.ZERGLING)


def test_warren_under_construction_releases_reserve(bot):
    prepare_warren(bot)
    bot.structures.append(piece(Unit.ROACHWARREN, 16, ready=False))
    step(bot, 262)
    bot.larva.first.train.assert_called_once_with(Unit.ZERGLING)


def test_failed_warren_placement_still_allows_production(bot):
    prepare_warren(bot)
    bot.minerals = 150
    bot.build.return_value = False
    step(bot, 262)
    assert bot.build.await_args.args == (Unit.ROACHWARREN,)
    bot.townhalls.first.train.assert_called_once_with(Unit.QUEEN)


def test_warren_reserve_does_not_delay_overlord(bot):
    prepare_warren(bot)
    bot.supply_left = 1
    bot.minerals = 100
    step(bot, 262)
    bot.larva.first.train.assert_called_once_with(Unit.OVERLORD)


def test_queen_targets_wait_for_their_opening_window(bot):
    bot.supply_cap, bot.supply_left = 45, 9
    bot.townhalls.extend(piece(Unit.HATCHERY, i) for i in (4, 5))
    bot.structures.extend([piece(Unit.EXTRACTOR, 10), piece(Unit.SPAWNINGPOOL, 11)])
    bot.units.extend(piece(Unit.QUEEN, i) for i in (14, 15))
    step(bot, 135)
    bot.townhalls.first.train.assert_not_called()
    step(bot, 155)
    bot.townhalls.first.train.assert_called_once_with(Unit.QUEEN)
