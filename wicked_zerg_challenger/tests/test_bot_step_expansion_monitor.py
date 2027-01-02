"""Check the optional one-minute expansion monitor with each opening."""

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from sc2.position import Point2

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import bot_step_integration as integration
from one_min_multi_test import OneMinMultiTest
from strategy.pool_pressure import PoolPressure


@pytest.fixture
def bot(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(integration, "OneMinMultiTest", OneMinMultiTest)
    home = SimpleNamespace(position=Point2((0, 0)), tag=1, is_ready=True)
    bases = [home]
    return SimpleNamespace(
        enemy_start_locations=[Point2((100, 0))],
        start_location=home.position,
        time=0.0,
        minerals=300,
        townhalls=bases,
        structures=lambda kind: bases,
        already_pending=lambda kind: sum(not b.is_ready for b in bases),
    )


def test_pool_pressure_does_not_start_a_one_minute_monitor_at_handoff(bot):
    bot.pool_pressure = PoolPressure(bot)
    integration.BotStepIntegrator(bot)
    bot.time = bot.pool_pressure.END_TIME
    bot.pool_pressure = None

    assert bot.multi_test is None


def test_eight_worker_rush_runs_without_the_one_minute_monitor(bot):
    bot.pool_pressure = None
    bot.eight_worker_rush = object()
    integration.BotStepIntegrator(bot)

    assert bot.multi_test is None


@pytest.mark.asyncio
@pytest.mark.parametrize("expanded", [False, True])
async def test_normal_opening_checks_expansion_on_time(bot, expanded):
    bot.pool_pressure = None
    integration.BotStepIntegrator(bot)
    monitor = bot.multi_test
    await monitor.on_step(0)
    assert monitor.monitoring_active and not monitor.test_completed

    if expanded:
        natural = SimpleNamespace(position=Point2((30, 0)), tag=2, is_ready=False)
        bot.townhalls.append(natural)
    bot.time = 60 if expanded else 66
    await monitor.on_step(1)

    assert monitor.test_completed
    assert monitor.test_passed is expanded
    if expanded:
        assert monitor.expansion_location == Point2((30, 0))
    else:
        assert monitor.failure_reason == "Expansion not placed by 65.0s"


def test_missing_optional_monitor_is_allowed(bot, monkeypatch):
    monkeypatch.setattr(integration, "OneMinMultiTest", None)
    integration.BotStepIntegrator(bot)

    assert bot.multi_test is None
