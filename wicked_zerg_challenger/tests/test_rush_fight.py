"""Fight control of the zerglings and drones in the early attack."""

import sys
from pathlib import Path

import pytest
from sc2.data import Race
from sc2.ids.unit_typeid import UnitTypeId as Unit
from sc2.position import Point2

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from rush_fakes import HOME, SPAWN, Game, Piece, last_orders
from strategy.eight_worker_rush import SETTINGS
from strategy.rush_fight import RushFight


@pytest.fixture
def game():
    game = Game()
    game.patches = [Piece(game, Unit.MINERALFIELD, 14)]
    game.time = 160.0
    return game


def fight(game, army, race=Race.Protoss, control=None):
    control = control or RushFight(game)
    control.step(army, SPAWN, SETTINGS[race])
    return control


def test_marine_in_reach_dies_before_the_worker_against_terran(game):
    drone = game.add(Unit.DRONE, 170)
    scv = game.add_foe(Unit.SCV, 170.5)
    marine = game.add_foe(Unit.MARINE, 169.5)
    fight(game, [drone], Race.Terran)
    assert drone.given == [("attack", marine)]

    game.settle()
    drone.order = None
    scv.health = 10
    fight(game, [drone], Race.Terran)
    assert drone.given == [("attack", scv)]


def test_marine_behind_the_workers_is_approached_first_against_terran(game):
    drone = game.add(Unit.DRONE, 170)
    scv = game.add_foe(Unit.SCV, 173)
    marine = game.add_foe(Unit.MARINE, 175.5)
    fight(game, [drone], Race.Terran)
    assert drone.given == [("attack", marine)]

    drone.given.clear()
    fight(game, [drone], Race.Protoss)
    assert drone.given == [("attack", scv)]


def test_terran_targets_are_spread_within_one_step(game):
    drones = game.add(Unit.DRONE, 170, amount=8)
    near, far = game.add_foe(Unit.SCV, 173), game.add_foe(Unit.SCV, 174)
    fight(game, drones, Race.Terran)
    targets = [target for _, target in last_orders(drones)]
    assert near in targets and far in targets

    game.settle()
    for drone in drones:
        drone.order = None
    fight(game, drones, Race.Protoss)
    assert all(order == ("attack", near) for order in last_orders(drones))


def test_drone_steps_back_after_its_hit_and_returns_when_ready(game):
    drone = game.add(Unit.DRONE, 170, weapon_cooldown=20)
    probe = game.add_foe(Unit.PROBE, 170.8)
    control = fight(game, [drone])
    assert drone.given == [("gather", game.patches[0])]

    game.settle()
    fight(game, [drone], control=control)
    assert drone.given == []

    drone.weapon_cooldown = 11
    fight(game, [drone], control=control)
    assert drone.given == [("attack", probe)]


def test_zergling_keeps_hitting_during_its_cooldown(game):
    zergling = game.add(Unit.ZERGLING, 170, weapon_cooldown=12)
    probe = game.add_foe(Unit.PROBE, 170.8)
    fight(game, [zergling])
    assert zergling.given == [("attack", probe)]


def test_zerglings_stay_behind_the_drones_until_four_seconds_after_contact(game):
    zergling = game.add(Unit.ZERGLING, 166)
    drone = game.add(Unit.DRONE, 168)
    probe = game.add_foe(Unit.PROBE, 172)
    control = fight(game, [zergling, drone])
    assert zergling.given == [("move", HOME)]

    drone.place(171)
    zergling.given.clear()
    fight(game, [zergling, drone], control=control)
    assert zergling.given == [("move", drone.position)]

    zergling.place(169)
    zergling.given.clear()
    fight(game, [zergling, drone], control=control)
    assert zergling.given == [("hold", None)]

    game.time += 4
    zergling.given.clear()
    fight(game, [zergling, drone], control=control)
    assert zergling.given == [("attack", probe)]


@pytest.mark.parametrize(
    "zealots, probes, lost", [(1, 0, False), (4, 0, True), (4, 8, False)]
)
def test_group_gives_up_against_stronger_fighters_without_workers(
    game, zealots, probes, lost
):
    army = game.add(Unit.ZERGLING, 170, amount=8)
    game.add_foe(Unit.ZEALOT, 174, amount=zealots)
    game.add_foe(Unit.PROBE, 174, amount=probes)
    assert fight(game, army).lost is lost


def test_damaged_fighters_count_less_and_the_decision_is_taken_back(game):
    army = game.add(Unit.ZERGLING, 170, amount=8)
    zealots = game.add_foe(Unit.ZEALOT, 174, amount=4)
    control = fight(game, army)
    assert control.lost
    for zealot in zealots:
        zealot.health, zealot.shield = 50, 0
    assert not fight(game, army, control=control).lost


def test_zerglings_of_a_lost_fight_avoid_the_fighters(game):
    hunted, hunter, raider = game.add(Unit.ZERGLING, 170, amount=3)
    hunter.place(176, 60)
    raider.place(190, 20)
    game.add_foe(Unit.ZEALOT, 171, amount=4)
    fight(game, [hunted, hunter, raider])
    (name, goal), *_ = hunted.given
    assert name == "move" and goal.x < 168
    assert hunter.given == raider.given == []

    probe = game.add_foe(Unit.PROBE, 178, 60)
    hunter.given.clear()
    fight(game, [hunted, hunter])
    assert hunter.given == [("attack", probe)]

    game.foes.remove(probe)
    nexus = game.add_foe(Unit.NEXUS, 185)
    fight(game, [raider])
    assert raider.given == [("attack", nexus)]


def test_zergling_flees_only_onto_open_ground(game):
    zergling = game.add(Unit.ZERGLING, 170)
    game.add_foe(Unit.ZEALOT, 171, amount=4)
    game.in_pathing_grid = lambda spot: spot[0] > 169
    fight(game, [zergling])
    ((name, goal),) = zergling.given
    assert name == "move" and goal.x > 169


def test_fleeing_worker_is_not_followed_out_of_the_base(game):
    zergling = game.add(Unit.ZERGLING, 160)
    game.add_foe(Unit.PROBE, 163)
    nexus = game.add_foe(Unit.NEXUS, 180)
    game.seen = {SPAWN}
    fight(game, [zergling])
    assert zergling.given == [("attack", nexus)]


def test_main_building_goes_first_and_then_the_closest_one(game):
    zergling = game.add(Unit.ZERGLING, 172)
    pylon = game.add_foe(Unit.PYLON, 171, 60)
    nexus = game.add_foe(Unit.NEXUS, 180)
    game.seen = {SPAWN}
    fight(game, [zergling])
    assert zergling.given == [("attack", nexus)]

    game.foes.remove(nexus)
    zergling.given.clear()
    fight(game, [zergling])
    assert zergling.given == [("attack", pylon)]


def test_last_buildings_are_searched_at_places_out_of_sight(game):
    zergling = game.add(Unit.ZERGLING, 178)
    game.add_foe(Unit.BARRACKSFLYING, 179, is_flying=True)
    natural, home_natural = Point2((160, 50)), Point2((40, 50))
    fight(game, [zergling])
    assert zergling.given == [("attack", SPAWN)]

    game.seen = {SPAWN}
    zergling.given.clear()
    fight(game, [zergling])
    assert zergling.given == [("attack", natural)]

    game.seen = {SPAWN, natural}
    zergling.given.clear()
    fight(game, [zergling])
    assert zergling.given == [("attack", home_natural)]


@pytest.mark.parametrize("width, walks", [(0.5, True), (9, False)])
def test_stuck_unit_walks_around_only_over_open_ground(game, width, walks):
    zergling = game.add(Unit.ZERGLING, 168)
    game.add_foe(Unit.PROBE, 172, amount=4)
    blocked = [(x, y) for x in range(172, 180) for y in range(40, 61)]
    blocked = {(x, y) for x, y in blocked if abs(y - 50) <= width}
    game.in_pathing_grid = lambda spot: (int(spot[0]), round(spot[1])) not in blocked
    control = fight(game, [zergling])
    game.settle()
    game.time += 0.8
    fight(game, [zergling], control=control)
    goals = [goal for name, goal in zergling.given if name == "move"]
    assert len(goals) == walks
    assert all(game.in_pathing_grid(goal) for goal in goals)


def test_stuck_unit_walks_around_the_enemy_workers(game):
    zergling = game.add(Unit.ZERGLING, 168)
    probes = game.add_foe(Unit.PROBE, 172, amount=4)
    control = fight(game, [zergling])
    game.settle()
    game.time += 0.8
    fight(game, [zergling], control=control)
    (name, goal), *_ = zergling.given
    assert name == "move"
    assert goal.distance_to(probes[0]) == pytest.approx(4.5)
    assert goal.x > probes[0].position.x

    game.settle()
    fight(game, [zergling], control=control)
    assert zergling.given == []
    game.time += 3
    fight(game, [zergling], control=control)
    assert zergling.given == [("attack", probes[0])]
