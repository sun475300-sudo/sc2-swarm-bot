"""고급 전투 제어가 연속 실패할 때만 기본 제어로 전환한다."""

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from sc2.bot_ai import BotAI
from sc2.ids.unit_typeid import UnitTypeId
from sc2.position import Point2
from sc2.units import Units

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import bot_step_integration as integration
from combat_manager import CombatManager
from core.manager_factory import ManagerFactory
from core.manager_registry import get_all_manager_configs
from error_handler import ErrorHandler


@pytest.fixture
def game(monkeypatch):
    errors = ErrorHandler(debug_mode=False)
    monkeypatch.setattr(integration, "error_handler", errors)
    bot = SimpleNamespace(
        time=60,
        train_mode=False,
        build_order_system=None,
        supply_used=12,
        early_scout=None,
        tech_coordinator=None,
        production=None,
        intel=None,
        economy=None,
        combat=None,
        queen_manager=None,
        units=Units([], None),
        enemy_units=Units([], None),
    )
    factory = ManagerFactory(bot)
    factory.register_managers(
        [
            c
            for c in get_all_manager_configs()
            if c.attribute_name in {"micro", "micro_v3"}
        ]
    )
    assert factory.initialize_all(verbose=False)["succeeded"] == 2
    step = integration.BotStepIntegrator.__new__(integration.BotStepIntegrator)
    step.bot = bot
    step.logger = Mock()
    step._logic_tracker = integration.LogicActivityTracker()
    step._micro_v3_failures = 0
    step.draw_debug_info = AsyncMock()
    return step, errors


async def test_building_cleanup_runs_after_combat_and_micro_orders(game):
    step, errors = game
    calls = []
    step.bot.combat = SimpleNamespace(
        on_step=AsyncMock(side_effect=lambda _: calls.append("combat"))
    )
    step.bot.micro_v3.on_step = AsyncMock(side_effect=lambda _: calls.append("micro"))
    step.bot.building_destroyer = SimpleNamespace(
        on_step=AsyncMock(side_effect=lambda _: calls.append("cleanup"))
    )

    await step.execute_game_logic(8)

    assert calls == ["combat", "micro", "cleanup"]
    assert not errors.error_counts["GameLogic"]


async def test_successful_updates_break_the_failure_streak(game):
    step, errors = game
    micro = step.bot.micro_v3
    micro._execute_ravager_micro = AsyncMock(
        side_effect=[RuntimeError("failed"), None] * 5
    )
    for iteration in range(8, 81, 8):
        await step.execute_game_logic(iteration)
    assert errors.error_counts["MicroV3"] == 5
    assert step.bot.micro_v3 is micro
    assert micro._execute_ravager_micro.await_count == 10
    assert "Micro" not in step._logic_tracker.active_logics


async def test_prior_game_errors_do_not_disable_a_new_controller(game):
    step, errors = game
    errors.error_counts["MicroV3"] = 4
    micro = step.bot.micro_v3
    micro._execute_ravager_micro = AsyncMock(side_effect=RuntimeError("failed"))
    await step.execute_game_logic(8)
    assert errors.error_counts["MicroV3"] == 5
    assert step.bot.micro_v3 is micro
    assert step._logic_tracker.active_logics["MicroV3"]["status"] == "error"


async def test_skips_do_not_interrupt_five_failures_then_fallback_runs(game):
    step, errors = game
    step.bot.micro_v3._execute_ravager_micro = AsyncMock(
        side_effect=RuntimeError("failed")
    )
    for iteration in range(1, 40):
        await step.execute_game_logic(iteration)
    assert errors.error_counts["MicroV3"] == 4
    assert step.bot.micro_v3 is not None

    await step.execute_game_logic(40)
    assert errors.error_counts["MicroV3"] == 5
    assert step.bot.micro_v3 is None
    assert "Micro" not in step._logic_tracker.active_logics

    enemy = SimpleNamespace(
        tag=100,
        type_id=UnitTypeId.MARINE,
        position=Point2((12, 10)),
        position_tuple=(12, 10),
    )
    roach = SimpleNamespace(
        tag=1,
        type_id=UnitTypeId.ROACH,
        position=Point2((10, 10)),
        is_attacking=True,
        weapon_cooldown=0,
        attack=Mock(return_value=("attack", enemy.tag)),
    )
    step.bot.iteration = 41
    step.bot.units.append(roach)
    step.bot.enemy_units = Units([enemy], BotAI())
    step.bot.do = Mock()
    await step.execute_game_logic(41)
    assert step._logic_tracker.active_logics["Micro"]["status"] == "done"
    roach.attack.assert_called_once_with(enemy)
    step.bot.do.assert_called_once_with(("attack", enemy.tag))


async def test_fallback_burrow_waits_for_v3_to_stop(game):
    step, _ = game
    bot = step.bot
    bot.units.append(SimpleNamespace(tag=7, type_id=UnitTypeId.BANELING))
    combat = CombatManager(bot)
    combat.baneling_tactics = Mock(manage_land_mines=AsyncMock())
    burrow = AsyncMock()
    bot.micro.burrow_controller.handle_burrow = burrow

    await combat._ensure_baneling_burrow(40)
    combat.baneling_tactics.manage_land_mines.assert_awaited_once()
    burrow.assert_not_awaited()

    bot.micro_v3 = None
    await combat._ensure_baneling_burrow(41)
    burrow.assert_awaited_once()


async def test_debug_mode_propagates_micro_errors(game):
    step, errors = game
    errors.debug_mode = True
    step.bot.micro_v3._execute_ravager_micro = AsyncMock(
        side_effect=RuntimeError("failed")
    )
    with pytest.raises(RuntimeError, match="failed"):
        await step.execute_game_logic(8)
    assert step.bot.micro_v3 is not None
    assert step._logic_tracker.active_logics["MicroV3"]["status"] == "error"


async def test_status_reporting_failure_cannot_disable_working_micro(game):
    step, errors = game
    micro = step.bot.micro_v3
    micro.get_status = Mock(side_effect=RuntimeError("status unavailable"))
    for iteration in range(1320, 6601, 1320):
        await step.execute_game_logic(iteration)
    assert micro.get_status.call_count == 5
    assert not errors.error_counts["MicroV3"]
    assert step.bot.micro_v3 is micro
