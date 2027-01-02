"""Roaches after the early attack: home defence, gathering, the push and the search."""

import sys
from pathlib import Path

import pytest
from sc2.ids.unit_typeid import UnitTypeId as Unit
from sc2.position import Point2

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from rush_fakes import HOME, SPAWN, Game, Piece, last_orders
from strategy.rush_army import RushArmy, power

STAGE = Point2((125, 50))
GATE = Point2((27, 50))


@pytest.fixture
def game():
    game = Game()
    game.patches = [Piece(game, Unit.MINERALFIELD, 14)]
    game.hatchery = game.add(Unit.HATCHERY, 20)
    game.time = 400.0
    return game


@pytest.fixture
def army(game):
    army = RushArmy(game)
    army.stage = STAGE
    return army


def command(army, squad=(), seen=None):
    army.step(army.bot.hatchery, SPAWN, set(squad), seen or {})


def test_power_falls_with_the_square_root_of_the_health(game):
    roach = game.add(Unit.ROACH, 30)
    assert power(roach) == 1
    roach.health = roach.health_max / 4
    assert power(roach) == pytest.approx(0.5)


def test_drones_stop_a_few_early_units_only_without_an_army(game, army):
    drones = game.add(Unit.DRONE, 16, amount=9)
    zergling = game.add_foe(Unit.ZERGLING, 22)
    command(army)
    assert sum(order == ("attack", zergling) for order in last_orders(drones)) == 3

    game.settle()
    game.add(Unit.ROACH, 22, amount=3)
    command(army)
    assert last_orders(drones).count(("gather", game.patches[0])) == 3
    assert not any(order and order[0] == "attack" for order in last_orders(drones))


def test_drones_of_the_attack_group_keep_attacking(game, army):
    raider = game.add(Unit.DRONE, 170, order=("attack", SPAWN))
    command(army, squad=[raider.tag])
    assert raider.given == []


def test_seven_roaches_hold_the_gate_and_eight_leave_together(game, army):
    roaches = game.add(Unit.ROACH, 40, amount=7)
    command(army)
    assert last_orders(roaches) == [("move", GATE)] * 7

    roaches.append(game.add(Unit.ROACH, 40))
    command(army)
    assert last_orders(roaches) == [("attack", STAGE)] * 8


def test_nobody_leaves_while_the_base_is_under_attack(game, army):
    roaches = game.add(Unit.ROACH, 22, amount=8)
    zealot = game.add_foe(Unit.ZEALOT, 30)
    command(army)
    assert last_orders(roaches) == [("attack", zealot)] * 8
    assert not army.attacking


def test_reinforcements_follow_in_groups_of_four(game, army):
    front = game.add(Unit.ROACH, 60, amount=8)
    command(army)
    late = game.add(Unit.ROACH, 27, amount=3)
    command(army)
    assert army.front == {u.tag for u in front}
    late.append(game.add(Unit.ROACH, 27))
    command(army)
    assert army.front == {u.tag for u in front + late}


def test_straggler_returns_to_the_group(game, army):
    roaches = game.add(Unit.ROACH, 60, amount=8)
    command(army)
    for roach in roaches[1:]:
        roach.place(*STAGE)
    game.settle()
    command(army)
    assert roaches[0].given == [("attack", STAGE)]


def test_gathered_group_pushes_unless_the_known_enemy_is_stronger(game, army):
    game.add(Unit.ROACH, 125, amount=8)
    command(army, seen={1: (350.0, 9.0, False)})
    assert not army.pushing
    command(army, seen={1: (330.0, 9.0, False), 2: (399.0, 9.0, True)})
    assert army.pushing


def test_push_turns_back_against_a_much_stronger_army(game, army):
    roaches = game.add(Unit.ROACH, 125, amount=8)
    command(army)
    assert army.pushing
    game.add_foe(Unit.ZEALOT, 135, amount=12)
    game.settle()
    command(army)
    assert last_orders(roaches) == [("move", STAGE)] * 8
    assert not army.pushing


def test_roach_closes_in_between_shots_but_keeps_its_place_in_range(game, army):
    roaches = game.add(Unit.ROACH, 125, amount=8, ground_range=4, weapon_cooldown=20)
    command(army)
    far = game.add_foe(Unit.ZEALOT, 135)
    game.settle()
    command(army)
    assert last_orders(roaches) == [("move", far.position)] * 8
    far.place(129)
    game.settle()
    command(army)
    assert last_orders(roaches) == [None] * 8


def test_shots_go_to_fighters_before_workers_and_to_the_weakest(game, army):
    roaches = game.add(Unit.ROACH, 125, amount=8, ground_range=4)
    command(army)
    game.add_foe(Unit.PROBE, 126)
    game.add_foe(Unit.ZEALOT, 127)
    weak = game.add_foe(Unit.ZEALOT, 128, health=20, shield=0)
    game.settle()
    command(army)
    assert last_orders(roaches) == [("attack", weak)] * 8


def test_push_goes_to_the_next_building_and_then_searches(game, army):
    roaches = game.add(Unit.ROACH, 125, amount=8)
    command(army)
    pylon = game.add_foe(Unit.PYLON, 150, 70)
    game.settle()
    command(army)
    assert last_orders(roaches) == [("attack", pylon.position)] * 8

    game.foes.clear()
    game.settle()
    command(army)
    assert last_orders(roaches) == [("attack", SPAWN)] * 8

    game.seen = {SPAWN, HOME}
    game.settle()
    command(army)
    assert last_orders(roaches) == [("attack", Point2((160, 50)))] * 8


def test_group_returns_home_after_the_attackers_died(game, army):
    roaches = game.add(Unit.ROACH, 60, amount=8)
    command(army)
    for roach in roaches:
        game.own.remove(roach)
    late = game.add(Unit.ROACH, 40)
    command(army)
    assert not army.attacking
    command(army)
    assert late.given[-1] == ("move", GATE)
