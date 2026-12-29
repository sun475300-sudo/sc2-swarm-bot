"""정찰 전용 저글링이 모든 정찰 시스템을 합쳐 2마리로 유지되는지 확인한다."""

import asyncio
import sys
from pathlib import Path

import pytest

pytest.importorskip("sc2")

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "wicked_zerg_challenger"))

from blackboard import GameStateBlackboard
from early_scout_system import EarlyScoutSystem
from sc2.ids.unit_typeid import UnitTypeId
from sc2.position import Point2

from tests.test_scout_roles import (
    FakeBot,
    FakeUnit,
    FakeUnits,
    combat_request,
    make_scouting,
)


def lings(count):
    return [FakeUnit(tag) for tag in range(1, count + 1)]


def reserved(bot):
    return [u.tag for u in bot.units if bot.unit_authority.is_reserved(u.tag)]


def send_every_kind_of_scout(bot, system, early):
    asyncio.run(early._assign_zergling_scouts())
    early._last_rescout_time = -100.0
    asyncio.run(early._mid_game_rescouting())
    for _ in range(4):
        system._send_specific_scout(UnitTypeId.ZERGLING)
        system._send_specific_scout()
    system._watchtower_positions = [Point2((30, 30)), Point2((40, 40))]
    system._claim_watchtowers()
    system._patrol_routes = {"defense": [Point2((25, 25)), Point2((30, 20))]}
    system._assign_patrol("defense", UnitTypeId.ZERGLING)


def test_all_scouting_together_uses_two_zerglings():
    bot = FakeBot(lings(12), time=700)
    send_every_kind_of_scout(bot, make_scouting(bot), EarlyScoutSystem(bot))
    assert len(reserved(bot)) == 2
    army = [u.tag for u in bot.units if combat_request(bot, u.tag)]
    assert len(army) == 10


def test_general_scout_borrows_one_patrol_zergling_and_it_returns():
    bot = FakeBot(lings(6))
    system = make_scouting(bot)
    system._send_specific_scout(UnitTypeId.ZERGLING)
    system._send_specific_scout(UnitTypeId.ZERGLING)
    assert system._count_scouts("ZERGLING", "patrol") == 2

    assert system._send_specific_scout()
    assert not system._send_specific_scout()
    assert system._count_scouts("ZERGLING") == 1
    assert system._count_scouts("ZERGLING", "patrol") == 1
    (tag,) = [t for t, i in system.active_scouts.items() if i["mode"] == "scout"]
    assert tag not in system.roadmap_scouting.zergling_patrol_tags

    bot.units.find_by_tag(tag).position = system.active_scouts[tag]["target"]
    system._manage_active_scouts()
    assert system._send_specific_scout(UnitTypeId.ZERGLING)
    assert system._count_scouts("ZERGLING", "patrol") == 2
    assert len(reserved(bot)) == 2


def test_dead_scout_is_replaced():
    bot = FakeBot(lings(5))
    system = make_scouting(bot)
    system._send_specific_scout(UnitTypeId.ZERGLING)
    system._send_specific_scout(UnitTypeId.ZERGLING)
    lost = reserved(bot)[0]
    bot.units = FakeUnits(u for u in bot.units if u.tag != lost)
    system._manage_active_scouts()
    assert system._send_specific_scout(UnitTypeId.ZERGLING)
    assert len(reserved(bot)) == 2


def test_overlord_scouts_do_not_use_zergling_slots():
    bot = FakeBot([FakeUnit(9, UnitTypeId.OVERLORD), *lings(4)])
    system = make_scouting(bot)
    assert system._send_specific_scout(UnitTypeId.OVERLORD)
    assert system._send_specific_scout(UnitTypeId.ZERGLING)
    assert system._send_specific_scout(UnitTypeId.ZERGLING)


def test_fresh_intel_ends_emergency_scouting():
    bot = FakeBot(lings(2), time=500)
    bot.blackboard = GameStateBlackboard()
    system = make_scouting(bot)
    assert system._is_emergency_mode()
    bot.blackboard.set("last_enemy_seen_time", 490.0)
    assert not system._is_emergency_mode()
