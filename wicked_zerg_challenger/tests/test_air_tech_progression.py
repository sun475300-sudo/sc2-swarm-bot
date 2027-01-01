"""Air defense should fund a real Lair and keep the Spire request until accepted."""

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from sc2.ids.ability_id import AbilityId
from sc2.ids.unit_typeid import UnitTypeId as Unit
from sc2.position import Point2
from sc2.units import Units

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bot_step_integration import BotStepIntegrator
from local_training.production_resilience import ProductionResilience
from strategy_manager import StrategyManager
from tech_coordinator import TechCoordinator


def structure(kind, tag, ready=True):
    return Mock(
        tag=tag,
        type_id=kind,
        is_ready=ready,
        is_idle=True,
        position=Point2((11, 12)),
        return_value=True,
    )


@pytest.fixture
def bot():
    b = SimpleNamespace(
        time=700,
        iteration=1300,
        minerals=325,
        vespene=105,
        already_pending=Mock(return_value=0),
        build=AsyncMock(return_value=True),
        do=Mock(),
        unit_tags_received_action=set(),
        blackboard=None,
        workers=SimpleNamespace(exists=True),
        enemy_units=[],
    )
    b.can_afford = lambda kind: (
        b.minerals >= 200 and b.vespene >= 200
        if kind == Unit.SPIRE
        else b.minerals >= 150 and b.vespene >= 100
    )
    b.townhalls = Units([structure(Unit.HATCHERY, i) for i in (1, 2)], b)
    b.structures = Units([*b.townhalls, structure(Unit.SPAWNINGPOOL, 3)], b)
    b.tech_coordinator = TechCoordinator(b)
    b.tech_coordinator.request_structure(
        Unit.SPIRE, b.townhalls.first.position, 75, "StrategyManager-AirThreat"
    )
    return b


@pytest.mark.asyncio
async def test_air_request_starts_affordable_lair_before_spire_and_waits_for_completion(
    bot,
):
    tech = bot.tech_coordinator
    bot.unit_tags_received_action.add(1)
    await tech.update()
    bot.townhalls.first.assert_not_called()
    bot.townhalls[1].assert_called_once_with(
        AbilityId.UPGRADETOLAIR_LAIR, subtract_cost=True
    )
    bot.do.assert_not_called()
    bot.build.assert_not_awaited()
    assert Unit.SPIRE in tech.pending_requests

    bot.vespene = 210
    bot.unit_tags_received_action.clear()
    bot.already_pending.side_effect = lambda kind: int(kind == Unit.LAIR)
    await tech.update()
    bot.already_pending.side_effect = None
    bot.structures.append(structure(Unit.LAIR, 4, ready=False))
    await tech.update()
    bot.townhalls.first.assert_not_called()
    assert bot.townhalls[1].call_count == 1
    bot.build.assert_not_awaited()

    bot.structures[-1].is_ready = True
    await tech.update()
    bot.build.assert_awaited_once_with(Unit.SPIRE, near=bot.townhalls.first.position)
    assert Unit.SPIRE not in tech.pending_requests


@pytest.mark.asyncio
@pytest.mark.parametrize("block", ["minerals", "gas", "busy", "pool", "natural"])
async def test_blocked_morph_keeps_request_without_premature_spire(bot, block):
    if block == "minerals":
        bot.minerals = 149
    elif block == "gas":
        bot.vespene = 99
    elif block == "busy":
        for hatch in bot.townhalls:
            hatch.is_idle = False
    elif block == "pool":
        bot.structures[-1].is_ready = False
    else:
        bot.townhalls.pop()
    await bot.tech_coordinator.update()
    assert all(not hatch.called for hatch in bot.townhalls)
    bot.build.assert_not_awaited()
    assert Unit.SPIRE in bot.tech_coordinator.pending_requests


@pytest.mark.asyncio
@pytest.mark.parametrize("response", [False, None])
async def test_rejected_spire_stays_queued_and_does_not_report_success(bot, response):
    bot.townhalls.extend([structure(Unit.HATCHERY, i) for i in (6, 7)])
    bot.structures.append(structure(Unit.HIVE, 8))
    bot.vespene = 210
    bot.build.return_value = response
    await bot.tech_coordinator.update()
    bot.build.assert_awaited_once()
    assert Unit.SPIRE in bot.tech_coordinator.pending_requests
    assert not await ProductionResilience(bot)._build_spire()


@pytest.mark.asyncio
async def test_greater_spire_satisfies_air_request_without_duplicate_morph(bot):
    bot.townhalls.extend([structure(Unit.HATCHERY, i) for i in (6, 7)])
    bot.structures.append(structure(Unit.HIVE, 8))
    bot.structures.append(structure(Unit.GREATERSPIRE, 9))
    bot.vespene = 210
    build = bot.build
    await bot.tech_coordinator.update()
    assert not await ProductionResilience(bot)._build_spire()
    build.assert_not_awaited()
    assert Unit.SPIRE not in bot.tech_coordinator.pending_requests


@pytest.mark.asyncio
async def test_rejected_lair_does_not_start_cooldown_or_resubmit_boolean(bot):
    production = ProductionResilience(bot)
    hatch = bot.townhalls.first
    hatch.return_value = False
    assert not await production._morph_to_lair()
    hatch.return_value = True
    assert await production._morph_to_lair()
    assert hatch.call_count == 2
    hatch.assert_called_with(AbilityId.UPGRADETOLAIR_LAIR, subtract_cost=True)
    bot.do.assert_not_called()
    assert not await production._morph_to_lair()


@pytest.mark.parametrize("route", ["building_manager", "building_coord"])
def test_only_accepted_spire_requests_are_logged(bot, route):
    manager = Mock()
    setattr(bot, route, manager)
    request = (
        manager.request_tech_structure
        if route == "building_manager"
        else manager.request_building
    )
    strategy = SimpleNamespace(bot=bot, logger=Mock())
    request.side_effect = [False, True]
    StrategyManager._request_spire_via_coordinator(strategy, bot.time)
    strategy.logger.info.assert_not_called()
    StrategyManager._request_spire_via_coordinator(strategy, bot.time + 1)
    strategy.logger.info.assert_called_once()


@pytest.mark.asyncio
async def test_flagged_air_construction_requires_completed_tech(bot):
    bot.strategy_manager = SimpleNamespace(_pending_anti_air_tech=True)
    bot.game_info = SimpleNamespace(map_center=Point2((30, 30)))
    bot.vespene = 250
    bot.structures.append(structure(Unit.LAIR, 5, ready=False))
    step = SimpleNamespace(bot=bot, logger=Mock())
    await BotStepIntegrator._build_anti_air_tech_if_needed(step)
    bot.build.assert_not_awaited()
    step.logger.warning.assert_not_called()


@pytest.mark.asyncio
async def test_other_hatchery_does_not_repeat_same_frame_lair_order(bot):
    bot.actions = [SimpleNamespace(ability=AbilityId.UPGRADETOLAIR_LAIR)]
    await bot.tech_coordinator.update()
    assert all(not hatch.called for hatch in bot.townhalls)
    bot.build.assert_not_awaited()


@pytest.mark.asyncio
async def test_macro_spire_cannot_consume_third_base_budget(bot):
    bot.tech_coordinator.pending_requests.clear()
    bot.tech_coordinator.request_structure(
        Unit.SPIRE, bot.townhalls.first.position, 25, "Macro"
    )
    await bot.tech_coordinator.update()
    assert all(not hatch.called for hatch in bot.townhalls)
    bot.build.assert_not_awaited()
