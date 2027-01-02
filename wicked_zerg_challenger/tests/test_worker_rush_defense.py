"""Early worker rush: one owner for every drone order until the raiders are gone."""

import inspect
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from sc2.bot_ai import BotAI
from sc2.ids.ability_id import AbilityId as A
from sc2.ids.unit_typeid import UnitTypeId as U
from sc2.position import Point2
from sc2.unit_command import UnitCommand

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import wicked_zerg_bot_pro_impl as impl
from worker_rush_defense import WorkerRushDefense


class Unit:  # UnitCommand accepts only a class with this name
    def __init__(self, tag, kind, x, y=0.0, health=40.0, shield=0.0):
        self.tag, self.type_id, self.position = tag, kind, Point2((x, y))
        self.health, self.shield = health, shield
        self.radius, self.ground_range = 0.375, 0.1
        self.is_attacking, self.order_target = False, None
        self.orders = []
        self.got = []

    def distance_to(self, other):
        return self.position.distance_to(getattr(other, "position", other))

    def attack(self, target):
        self.got.append(("attack", target))

    def gather(self, target):
        self.got.append(("gather", target))


class Bot:
    def __init__(self, drones=12, foes=12, foe_x=6.0, kind=U.PROBE, time=44.0):
        self.time = time
        self.start_location = Point2((0.0, 0.0))
        self.townhalls = [Unit(1, U.HATCHERY, 0.0)]
        self.workers = [Unit(100 + i, U.DRONE, 5.0, i * 0.5) for i in range(drones)]
        self.enemy_units = [
            Unit(500 + i, kind, foe_x, i * 0.5, 20.0, 20.0) for i in range(foes)
        ]
        self.mineral_field = [
            Unit(900 + i, U.MINERALFIELD, -7.0 + i, 7.0) for i in range(4)
        ]


def defence(bot):
    system = WorkerRushDefense(bot)
    system.on_step()
    return system


def jobs(bot):
    return [w.got[-1][0] if w.got else None for w in bot.workers]


@pytest.mark.parametrize("kind", [U.PROBE, U.SCV, U.DRONE])
def test_every_healthy_drone_attacks_the_raiders(kind):
    bot = Bot(kind=kind)
    assert defence(bot).active
    assert jobs(bot) == ["attack"] * 12
    assert all(w.got[-1][1] in bot.enemy_units for w in bot.workers)


@pytest.mark.parametrize(
    "quiet",
    [
        {"foes": 0},
        {"foes": 2},
        {"foe_x": 40.0},
        {"time": 400.0},
        {"kind": U.ROACH},
    ],
    ids=["nobody", "two scouts", "far away", "late game", "an army"],
)
def test_it_stays_out_of_the_way_otherwise(quiet):
    bot = Bot(**quiet)
    system = defence(bot)
    assert not system.active
    assert jobs(bot) == [None] * 12
    assert system.allows(UnitCommand(A.MOVE_MOVE, bot.workers[0]))


def test_the_drones_go_out_together_before_the_raiders_reach_the_mineral_line():
    """Waiting until the raiders are 12 away costs the first drones one by one."""
    bot = Bot(foe_x=16.0)
    assert defence(bot).active
    assert jobs(bot) == ["attack"] * 12


def test_the_defence_goes_on_while_the_raiders_step_back_a_little():
    bot = Bot(foe_x=16.0)
    system = defence(bot)
    for foe in bot.enemy_units:
        foe.position = Point2((18.5, 0.0))
    system.on_step()
    assert system.active


def test_a_drone_hits_the_weakest_raider_it_can_reach():
    bot = Bot(drones=1, foes=5)
    strong, weak = bot.enemy_units[0], bot.enemy_units[3]
    strong.position = Point2((5.4, 0.0))
    weak.position, weak.shield, weak.health = Point2((5.5, 0.0)), 0.0, 5.0
    defence(bot)
    assert bot.workers[0].got[-1] == ("attack", weak)


def test_a_nearly_dead_drone_leaves_when_enough_healthy_ones_remain():
    bot = Bot(drones=12, foes=10)
    bot.workers[0].health = 5.0
    defence(bot)
    assert jobs(bot) == ["gather"] + ["attack"] * 11


@pytest.mark.parametrize("foes", [5, 6], ids=["even", "outnumbered"])
def test_nearly_dead_drones_keep_fighting_when_the_healthy_ones_are_too_few(foes):
    bot = Bot(drones=9, foes=foes)
    for drone in bot.workers[:4]:
        drone.health = 5.0
    defence(bot)
    assert jobs(bot) == ["attack"] * 9


def test_the_same_attack_order_is_not_repeated():
    bot = Bot(drones=1)
    system = defence(bot)
    drone = bot.workers[0]
    drone.is_attacking, drone.order_target = True, drone.got[-1][1].tag
    system.on_step()
    assert len(drone.got) == 1


@pytest.mark.parametrize("health", [40.0, 5.0], ids=["healthy", "weak"])
def test_a_drone_on_its_way_to_build_keeps_its_order(health):
    bot = Bot(drones=2)
    builder, fighter = bot.workers
    builder.health = health
    builder.orders = [
        SimpleNamespace(ability=SimpleNamespace(exact_id=A.ZERGBUILD_SPAWNINGPOOL))
    ]
    fighter.orders = [SimpleNamespace(ability=SimpleNamespace(exact_id=A.MOVE_MOVE))]
    system = defence(bot)
    system.on_step()
    assert builder.got == []
    assert fighter.got[-1][0] == "attack"


def test_the_rush_is_still_seen_when_a_new_hatchery_is_listed_first():
    """SC2 lists the bases in any order, and the order changes during the game."""
    bot = Bot()
    system = defence(bot)
    bot.townhalls.insert(0, Unit(2, U.HATCHERY, 29.0))
    system.on_step()
    assert system.active
    assert jobs(bot) == ["attack"] * 12


def test_drones_mine_at_the_main_base_when_a_new_hatchery_is_listed_first():
    bot = Bot()
    system = defence(bot)
    bot.townhalls.insert(0, Unit(2, U.HATCHERY, 29.0))
    bot.enemy_units = []
    system.on_step()
    assert jobs(bot) == ["gather"] * 12


def test_drones_go_back_to_mining_when_the_raiders_are_gone():
    bot = Bot()
    system = defence(bot)
    bot.enemy_units = []
    system.on_step()
    assert not system.active
    assert jobs(bot) == ["gather"] * 12


@pytest.mark.parametrize(
    "ability", [A.MOVE_MOVE, A.ATTACK, A.HARVEST_GATHER, A.HARVEST_RETURN, A.STOP]
)
def test_other_managers_cannot_steer_drones_during_the_rush(ability):
    bot = Bot()
    assert not defence(bot).allows(UnitCommand(ability, bot.workers[0]))


def test_buildings_and_other_units_are_still_allowed():
    bot = Bot()
    system = defence(bot)
    assert system.allows(UnitCommand(A.ZERGBUILD_SPAWNINGPOOL, bot.workers[0]))
    assert system.allows(UnitCommand(A.ATTACK, Unit(7, U.ZERGLING, 1.0)))
    assert system.allows(UnitCommand(A.LARVATRAIN_DRONE, Unit(8, U.LARVA, 1.0)))


def test_its_own_orders_pass_the_gate():
    bot = Bot(drones=1)
    system, drone, seen = WorkerRushDefense(bot), bot.workers[0], []
    drone.attack = lambda t: seen.append(system.allows(UnitCommand(A.ATTACK, drone)))
    system.on_step()
    assert seen == [True]


def test_the_bot_runs_it_first_and_every_order_passes_the_gate():
    bot = impl.WickedZergBotProImpl.__new__(impl.WickedZergBotProImpl)
    BotAI.__init__(bot)
    bot.actions, bot.unit_tags_received_action = [], set()
    game = Bot()
    bot.worker_rush = defence(game)
    assert bot.do(UnitCommand(A.MOVE_MOVE, game.workers[0])) is False
    assert bot.actions == []
    step = inspect.getsource(impl.WickedZergBotProImpl.on_step)
    assert 0 < step.find("worker_rush.on_step") < step.find("pool_pressure")
