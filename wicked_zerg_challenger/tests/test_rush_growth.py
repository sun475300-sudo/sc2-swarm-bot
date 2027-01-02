"""Economy behind and after the early attack."""

import sys
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from sc2.ids.ability_id import AbilityId
from sc2.ids.unit_typeid import UnitTypeId as Unit
from sc2.position import Point2

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from rush_fakes import Game, Piece, last_orders
from strategy.rush_growth import RushGrowth


@pytest.fixture
def game():
    """One base after the attack: a pool, eight drones and enough supply."""
    game = Game()
    game.patches = [Piece(game, Unit.MINERALFIELD, 14)]
    game.hatchery = game.add(Unit.HATCHERY, 20, ideal_harvesters=16)
    game.pool = game.add(Unit.SPAWNINGPOOL, 26)
    game.drones = game.add(Unit.DRONE, 16, amount=8)
    game.time = 400.0
    game.supply_cap, game.supply_used = 30, 12
    return game


def trained(pieces):
    return [p.given[-1][1] if p.given else None for p in pieces]


async def produce(game, growth=None, squad=(), minerals=0, gas=0):
    growth = growth or RushGrowth(game)
    game.minerals, game.vespene = minerals, gas
    await growth.produce(game.hatchery, set(squad))
    return growth


async def test_few_drones_come_back_before_any_building(game):
    larvae = game.add(Unit.LARVA, 20, amount=3)
    await produce(game, minerals=150)
    assert trained(larvae) == [Unit.DRONE] * 3
    assert game.built == [] and game.hatchery.given == []


async def test_drones_of_the_attack_group_are_not_counted_at_home(game):
    game.add(Unit.DRONE, 16, amount=2)
    squad = [d.tag for d in game.drones[:5]]
    await produce(game, squad=squad, minerals=200)
    assert game.built == []
    await produce(game, minerals=200)
    assert [kind for kind, _ in game.built] == [Unit.ROACHWARREN]


async def test_lost_pool_is_replaced_first(game):
    game.own.remove(game.pool)
    await produce(game, minerals=200)
    assert [kind for kind, _ in game.built] == [Unit.SPAWNINGPOOL]


async def test_failed_building_is_ordered_again_after_two_seconds(game):
    # ProductionResilience puts a wrapper on the bot that blocks this for 30 seconds.
    game.build = AsyncMock(return_value=None)
    game.own.remove(game.pool)
    growth = await produce(game, minerals=200)
    game.time += 1.9
    await produce(game, growth, minerals=200)
    assert len(game.built) == 1
    game.time += 0.1
    await produce(game, growth, minerals=200)
    assert len(game.built) == 2
    game.build.assert_not_awaited()


async def test_rich_start_adds_a_queen_before_the_warren(game):
    game.add(Unit.DRONE, 16, amount=6)
    await produce(game, minerals=150)
    assert game.hatchery.given == [("train", Unit.QUEEN)]
    assert game.built == []


async def test_rich_start_waits_for_fourteen_drones_before_the_warren(game):
    game.add(Unit.QUEEN, 20)
    game.add(Unit.DRONE, 16, amount=5)
    growth = await produce(game, minerals=150)
    assert game.built == []
    game.add(Unit.DRONE, 16)
    await produce(game, growth, minerals=150)
    assert [kind for kind, _ in game.built] == [Unit.ROACHWARREN]


async def test_gas_follows_the_number_of_drones(game):
    game.geysers = [Piece(game, Unit.VESPENEGEYSER, 20, y) for y in (43, 57)]
    growth = await produce(game, minerals=25)
    assert all(d.given == [] for d in game.drones)

    game.add(Unit.DRONE, 16, amount=2)
    await produce(game, growth, minerals=25)
    assert [d.given for d in game.drones if d.given] == [
        [("build_gas", game.geysers[0])]
    ]

    game.settle()
    game.add(Unit.EXTRACTOR, 20, 43)
    game.time += 3
    await produce(game, growth, minerals=25)
    assert game.orders == []


async def test_first_roaches_come_before_more_drones(game):
    game.add(Unit.DRONE, 16)
    game.add(Unit.ROACHWARREN, 28)
    larvae = game.add(Unit.LARVA, 20, amount=3)
    await produce(game, minerals=175, gas=50)
    assert trained(larvae) == [Unit.ROACH, Unit.ROACH, None]


async def test_eight_roaches_allow_a_queen_and_a_second_base(game):
    game.add(Unit.ROACHWARREN, 28)
    game.add(Unit.ROACH, 27, amount=8)
    game.add(Unit.DRONE, 16, amount=8)
    growth = await produce(game, minerals=450)
    assert game.hatchery.given == [("train", Unit.QUEEN)]
    assert game.built == [(Unit.HATCHERY, Point2((40, 50)))]

    game.time += 1.9
    game.pending[Unit.QUEEN] = 1
    await produce(game, growth, minerals=300)
    assert len(game.built) == 1


async def test_drones_and_zerglings_wait_for_the_reserved_minerals(game):
    game.add(Unit.DRONE, 16, amount=6)
    larva = game.add(Unit.LARVA, 20)
    await produce(game, minerals=149)
    assert larva.given == []


async def test_attacked_base_makes_fighters_instead_of_drones(game):
    larvae = game.add(Unit.LARVA, 20, amount=2)
    game.add_foe(Unit.ZEALOT, 30)
    await produce(game, minerals=100)
    assert trained(larvae) == [Unit.ZERGLING] * 2


async def test_overlord_comes_before_the_supply_is_used_up(game):
    game.supply_used = 27
    larvae = game.add(Unit.LARVA, 20, amount=2)
    await produce(game, minerals=150)
    assert trained(larvae) == [Unit.OVERLORD, Unit.DRONE]


def test_gas_takes_three_drones_until_the_gas_runs_ahead(game):
    extractor = game.add(Unit.EXTRACTOR, 20, 43, assigned_harvesters=2)
    for drone in game.drones:
        drone.order = ("gather", game.patches[0])
    growth = RushGrowth(game)
    growth.assign_workers()
    assert [target for _, _, target in game.orders] == [extractor]

    game.settle()
    extractor.assigned_harvesters = 3
    game.vespene, game.minerals = 200, 300
    growth.assign_workers()
    assert [target for _, _, target in game.orders] == [game.patches[0]]


def test_idle_drones_go_to_the_base_with_free_patches(game):
    for drone in game.drones:
        drone.order = ("gather", game.patches[0])
    natural = game.add(Unit.HATCHERY, 40, ideal_harvesters=16)
    patch = Piece(game, Unit.MINERALFIELD, 46)
    game.patches.append(patch)
    game.hatchery.assigned_harvesters = 18
    idle = game.add(Unit.DRONE, 30)
    RushGrowth(game).assign_workers()
    assert natural.given == []
    assert idle.given == [("gather", patch)]
    assert last_orders(game.drones).count(("gather", patch)) == 2


def test_queen_injects_once_per_cycle_and_defends_first(game):
    queen = game.add(Unit.QUEEN, 22, energy=25)
    growth = RushGrowth(game)
    growth.command_queens()
    assert queen.given == [(AbilityId.EFFECT_INJECTLARVA, game.hatchery)]

    queen.given.clear()
    game.time += 28
    growth.command_queens()
    assert queen.given == []

    zergling = game.add_foe(Unit.ZERGLING, 28)
    game.time += 1
    growth.command_queens()
    assert queen.given == [("attack", zergling)]


def test_spare_queen_guards_the_outer_base(game):
    game.add(Unit.HATCHERY, 40)
    queens = game.add(Unit.QUEEN, 21, amount=3)
    queens[1].place(41)
    RushGrowth(game).command_queens()
    assert queens[0].given == queens[1].given == []
    assert queens[2].given == [("move", Point2((46, 50)))]
