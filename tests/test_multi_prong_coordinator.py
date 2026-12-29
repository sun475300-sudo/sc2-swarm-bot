"""다방향 공격에 실제 투입할 수 있는 병력과 현재 기지에만 명령을 내린다."""

from types import SimpleNamespace

import pytest

from tests.test_scout_roles import FakeBot, FakeUnit, FakeUnits, SCOUT
from combat.multi_prong_coordinator import MultiProngCoordinator
from sc2.ids.unit_typeid import UnitTypeId as Unit


def make_attack(lings=40, roaches=0, mutas=4):
    units = [FakeUnit(tag) for tag in range(1, lings + 1)]
    units.extend(FakeUnit(100 + i, Unit.ROACH) for i in range(roaches))
    units.extend(FakeUnit(200 + i, Unit.MUTALISK) for i in range(mutas))
    bot = FakeBot(units)
    bot.enemy_structures = FakeUnits(
        [
            FakeUnit(300, Unit.COMMANDCENTER, (140, 140)),
            FakeUnit(301, Unit.COMMANDCENTER, (115, 130)),
        ]
    )
    return bot, MultiProngCoordinator(bot)


@pytest.mark.parametrize(
    "lings,roaches,mutas,ready",
    [
        (39, 0, 4, False),
        (40, 0, 4, True),
        (3, 9, 4, False),
        (4, 9, 4, True),
        (40, 0, 3, False),
    ],
)
async def test_attack_needs_twenty_ground_supply_and_four_mutalisks(
    lings, roaches, mutas, ready
):
    bot, coord = make_attack(lings, roaches, mutas)
    await coord.on_step(44)
    assert coord.attack_active is ready
    assert len(bot.issued) == (len(bot.units) if ready else 0)


@pytest.mark.parametrize("role", ["scout", "retreat", "defense"])
async def test_unavailable_units_do_not_count_toward_attack_threshold(role):
    bot, coord = make_attack()
    if role == "scout":
        bot.unit_authority.reserve_unit(1, SCOUT)
    elif role == "retreat":
        bot.combat = SimpleNamespace(retreating_tags={1})
    else:
        bot.blackboard = {"defense_unit_tags": {1}}
    await coord.on_step(44)
    assert bot.issued == []
    assert not coord.attack_active


async def test_observation_order_does_not_swap_squads_or_base_targets():
    bot, coord = make_attack()
    await coord.on_step(44)
    initial_targets = dict(bot.issued)
    assert initial_targets[200] == bot.enemy_start_locations[0]
    assert sum(pos == (115, 130) for pos in initial_targets.values()) == 12

    bot.issued.clear()
    bot.units.reverse()
    bot.enemy_structures.reverse()
    await coord.on_step(88)
    assert dict(bot.issued) == initial_targets


async def test_replanning_after_losses_assigns_each_living_unit_once():
    bot, coord = make_attack(lings=41)
    await coord.on_step(44)
    bot.issued.clear()
    bot.units.pop(0)
    bot.time += 3
    await coord.on_step(88)
    assigned = [tag for tag, _ in bot.issued]
    assert len(assigned) == len(set(assigned)) == len(bot.units)
    assert 1 not in coord.prong_assignments["main_army"]
    assert coord.attack_start_time == 100


@pytest.mark.parametrize("change", ["harassment", "losses", "no_targets"])
async def test_active_attack_stops_when_conditions_change(change):
    bot, coord = make_attack()
    await coord.on_step(44)
    assert bot.issued
    bot.issued.clear()
    if change == "harassment":
        bot.harassment_coord = SimpleNamespace(zergling_runby_active=True)
    elif change == "losses":
        bot.units.pop()
    else:
        bot.enemy_structures.clear()
    bot.time += 1
    await coord.on_step(88)
    assert not coord.attack_active
    assert not any(coord.prong_assignments.values())
    assert not any(coord.prong_targets.values())
    assert bot.issued == []


@pytest.mark.parametrize(
    "upgraded", [Unit.ORBITALCOMMAND, Unit.PLANETARYFORTRESS, Unit.LAIR, Unit.HIVE]
)
async def test_rediscovered_base_can_be_upgraded_and_lost_target_is_removed(upgraded):
    bot, coord = make_attack()
    await coord.on_step(44)
    bot.issued.clear()
    bot.enemy_structures = FakeUnits([FakeUnit(302, upgraded, (80, 80))])
    await coord.on_step(88)
    assert len(bot.issued) == len(bot.units)
    assert {pos for _, pos in bot.issued} == {(80, 80)}
    assert coord.prong_targets["zergling_runby"] is None
