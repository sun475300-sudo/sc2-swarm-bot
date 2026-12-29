"""Early scout evidence must expire instead of latching defensive strategy."""

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from blackboard import GameStateBlackboard
from strategy_manager import StrategyManager, StrategyMode
from strategy_manager_v2 import StrategyManagerV2


def make_manager():
    blackboard = GameStateBlackboard()
    blackboard.set("early_scout_last_report_time", 100.0)
    blackboard.set("early_scout_gas_time", 75.0)
    blackboard.set("early_scout_cheese_suspected", True)
    blackboard.set("early_scout_natural_confirmed", False)
    bot = SimpleNamespace(time=120.0, units=[], enemy_units=[], supply_army=40)
    return StrategyManager(bot, blackboard), blackboard


@pytest.mark.parametrize("new_report", [100.0, 600.0])
def test_old_opening_pressure_releases_defensive_latch(new_report):
    manager, blackboard = make_manager()
    manager._apply_early_scout_signals()
    assert manager.current_mode == StrategyMode.DEFENSIVE
    assert manager.early_scout_pressure_active is True

    manager.bot.time = 600.0
    blackboard.set("early_scout_last_report_time", new_report)
    manager._apply_early_scout_signals()
    manager._update_strategy_mode()

    assert manager.early_scout_pressure_active is False
    assert manager.early_scout_cheese_active is False
    assert manager.early_scout_fast_gas is False
    assert manager.current_mode == StrategyMode.AGGRESSIVE


def test_scout_pressure_expires_when_report_stops_during_opening():
    manager, _ = make_manager()
    manager._apply_early_scout_signals()

    manager.bot.time = 180.0
    manager._apply_early_scout_signals()

    assert manager.early_scout_pressure_active is False


def test_future_report_does_not_activate_opening_pressure():
    manager, blackboard = make_manager()
    blackboard.set("early_scout_last_report_time", 150.0)

    manager._apply_early_scout_signals()

    assert manager.early_scout_pressure_active is False
    assert manager.current_mode == StrategyMode.NORMAL


def test_live_emergency_is_preserved_when_opening_pressure_expires():
    manager, _ = make_manager()
    manager._apply_early_scout_signals()
    manager.bot.time = 600.0
    manager.emergency_active = True
    manager.current_mode = StrategyMode.EMERGENCY

    manager._apply_early_scout_signals()
    manager._update_strategy_mode()

    assert manager.early_scout_pressure_active is False
    assert manager.current_mode == StrategyMode.EMERGENCY


def test_defensive_entry_at_a_disadvantage_starts_its_own_timeout():
    manager, _ = make_manager()
    manager.bot.supply_army = 0
    manager.bot.enemy_units = [SimpleNamespace(can_attack=True) for _ in range(6)]
    manager.bot.time = 228.0
    manager._update_strategy_mode()
    assert manager.current_mode == StrategyMode.DEFENSIVE
    manager.emergency_spine_requested = True

    for t in (228.2, 229.0, 347.9):
        manager.bot.time = t
        manager._check_defense_mode_timeout()
        assert manager.current_mode == StrategyMode.DEFENSIVE
        assert manager.emergency_spine_requested
        manager._update_strategy_mode()

    manager.bot.time = 348.0
    manager._check_defense_mode_timeout()
    assert manager.current_mode == StrategyMode.NORMAL
    assert not manager.emergency_spine_requested

    manager._update_strategy_mode()
    manager.bot.time = 348.2
    manager._check_defense_mode_timeout()
    assert manager.current_mode == StrategyMode.DEFENSIVE


def test_scout_defense_waits_for_the_latest_attack_to_expire():
    manager, _ = make_manager()
    manager._apply_early_scout_signals()
    manager.bot.time = 120.1
    manager._check_defense_mode_timeout()
    assert manager.current_mode == StrategyMode.DEFENSIVE

    manager.bot.time = 172.0
    manager._activate_defense_mode(manager.bot.time)
    manager.bot.time = 291.9
    manager._check_defense_mode_timeout()
    assert manager.current_mode == StrategyMode.DEFENSIVE
    manager.bot.time = 292.0
    manager._check_defense_mode_timeout()
    assert manager.current_mode == StrategyMode.NORMAL


@pytest.mark.parametrize("pattern", ["proxy", "baneling_bust"])
def test_intel_defense_does_not_inherit_an_expired_timer(pattern):
    bot = SimpleNamespace(time=887.0, units=[], enemy_units=[])
    board = GameStateBlackboard()
    board.set("enemy_build_pattern", pattern)
    board.set("enemy_build_confidence", 0.9)
    manager = StrategyManagerV2(bot, board)
    manager._apply_intel_driven_strategy()
    assert manager.current_mode == StrategyMode.DEFENSIVE

    bot.time = 887.2
    manager._check_defense_mode_timeout()
    assert manager.current_mode == StrategyMode.DEFENSIVE

    manager._activate_defense_mode(910.0)
    manager.reset()
    assert manager.defense_mode_start_time == manager.last_major_attack_time == 0
