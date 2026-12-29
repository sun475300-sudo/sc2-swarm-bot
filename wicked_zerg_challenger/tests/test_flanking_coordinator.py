"""포위 명령은 실제 참가 병력과 현재 보이는 적을 기준으로 내린다."""

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from sc2.ids.unit_typeid import UnitTypeId as U
from sc2.position import Point2
from sc2.units import Units

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from combat.flanking_coordinator import FlankingCoordinator
from unit_authority_manager import UnitAuthorityManager


class Fighter:
    def __init__(self, tag, kind, position=(20, 20)):
        self.tag = tag
        self.type_id = kind
        self.position = Point2(position)
        self.can_attack = True
        self.is_structure = False
        self.is_visible = True

    @property
    def _proto(self):
        return SimpleNamespace(pos=self.position)

    def distance_to(self, position):
        return self.position.distance_to(position)

    def move(self, target):
        return ("move", self.tag, target)

    def attack(self, target):
        return ("attack", self.tag, target)


def scenario(count=36, kind=U.ZERGLING):
    bot = SimpleNamespace(
        time=314.0,
        units=Units([Fighter(i, kind) for i in range(count)], None),
        enemy_units=Units([Fighter(101, U.MARINE, (70, 60))], None),
        townhalls=Units([Fighter(100, U.HATCHERY)], None),
        combat=SimpleNamespace(retreating_tags=set(), harass_units=set()),
        harassment_coord=SimpleNamespace(locked_units=set()),
        blackboard={},
        unit_tags_received_action=set(),
        do=Mock(),
    )
    bot.unit_authority = UnitAuthorityManager(bot)
    return FlankingCoordinator(bot)


@pytest.mark.parametrize(
    ("count", "kind", "expected"),
    [
        (18, U.ZERGLING, False),
        (29, U.ZERGLING, False),
        (30, U.ZERGLING, True),
        (8, U.ROACH, True),
    ],
)
async def test_required_supply_counts_completed_units(count, kind, expected):
    flank = scenario(count, kind)
    await flank.on_step(1)
    assert flank.is_flanking is expected


@pytest.mark.parametrize("kind", [U.SCV, U.DRONE, U.PROBE, U.OVERLORD])
async def test_isolated_worker_or_unarmed_scout_is_not_an_army(kind):
    flank = scenario()
    enemy = flank.bot.enemy_units.first
    enemy.type_id = kind
    enemy.can_attack = kind != U.OVERLORD
    await flank.on_step(1)
    assert not flank.is_flanking


async def test_existing_harassment_assignments_leave_too_little_supply_to_flank():
    flank = scenario()
    flank.bot.combat.harass_units.update(range(7))
    await flank.on_step(1)
    assert not flank.is_flanking


@pytest.mark.parametrize("phase", ["APPROACH", "ATTACK"])
async def test_changed_roles_are_rechecked_before_each_order(phase):
    flank = scenario(40)
    bot = flank.bot
    await flank.on_step(1)
    assert flank.is_flanking
    flank._phase = phase
    assert bot.unit_authority.reserve_unit(0, "Scout")
    bot.combat.retreating_tags.add(1)
    bot.combat.harass_units.add(2)
    bot.blackboard["defense_unit_tags"] = {3}
    bot.harassment_coord.locked_units.add(4)
    bot.unit_tags_received_action.add(5)

    await flank.on_step(2)

    actions = [call.args[0] for call in bot.do.call_args_list]
    assert {action[1] for action in actions} == set(range(6, 40))
    assert {action[0] for action in actions} == {
        "move" if phase == "APPROACH" else "attack"
    }


@pytest.mark.parametrize(
    "reason", ["lost", "hidden", "moved", "defense", "one_side", "expired"]
)
async def test_stale_flank_is_released_without_another_move(reason):
    flank = scenario()
    bot = flank.bot
    await flank.on_step(1)
    assert flank.is_flanking

    if reason == "lost":
        bot.enemy_units.clear()
    elif reason == "hidden":
        bot.enemy_units.first.is_visible = False
    elif reason == "moved":
        bot.enemy_units.first.position = Point2((120, 120))
    elif reason == "defense":
        bot.combat._base_defense_active = True
    elif reason == "one_side":
        lost = set(flank._groups[0])
        bot.units = bot.units.filter(lambda unit: unit.tag not in lost)
    else:
        bot.time += flank.COOLDOWN

    await flank.on_step(2)

    bot.do.assert_not_called()
    assert flank.get_status() == {
        "phase": "IDLE",
        "groups": 0,
        "units_per_group": {},
        "active": False,
    }


async def test_arrived_groups_attack_together_then_release():
    flank = scenario()
    await flank.on_step(1)
    assert flank.is_flanking
    for group, tags in flank._groups.items():
        for tag in tags:
            flank.bot.units[tag].position = flank._approach_points[group]

    await flank.on_step(2)
    flank.bot.do.assert_not_called()
    await flank.on_step(3)

    assert flank.bot.do.call_count == 36
    assert all(call.args[0][0] == "attack" for call in flank.bot.do.call_args_list)
    assert not flank.is_flanking
