import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "wicked_zerg_challenger"))

from strategy_manager import StrategyManager, StrategyMode
from strategy_manager_v2 import StrategyManagerV2


def defensive_manager(manager_type=StrategyManager):
    manager = manager_type(SimpleNamespace(time=0.0, units=[], enemy_units=[]))
    manager.current_mode = StrategyMode.DEFENSIVE
    manager.emergency_spine_requested = True
    manager.logger = Mock()
    manager._detect_major_attack = Mock(return_value=False)
    manager._has_active_base_threat = Mock(return_value=False)
    manager._reset_min_army_for_attack = Mock()
    return manager


def tick(manager, time):
    manager.bot.time = time
    manager._check_defense_mode_timeout()


def test_boundaries_and_threats():
    manager = defensive_manager()
    tick(manager, 119.9)
    assert manager.current_mode == StrategyMode.DEFENSIVE
    tick(manager, 120.0)
    assert manager.current_mode == StrategyMode.NORMAL
    assert not manager.emergency_spine_requested

    manager.current_mode = StrategyMode.DEFENSIVE
    tick(manager, 120.1)
    tick(manager, 239.9)
    assert manager.current_mode == StrategyMode.DEFENSIVE
    assert manager.logger.info.call_count == 1
    tick(manager, 240.0)
    assert manager.current_mode == StrategyMode.NORMAL

    manager.current_mode = StrategyMode.DEFENSIVE
    manager._detect_major_attack.return_value = True
    tick(manager, 300.0)
    assert manager.last_major_attack_time == 300.0
    manager._detect_major_attack.return_value = False
    tick(manager, 419.9)
    assert manager.current_mode == StrategyMode.DEFENSIVE
    tick(manager, 420.0)
    assert manager.current_mode == StrategyMode.NORMAL

    manager.current_mode = StrategyMode.DEFENSIVE
    manager._has_active_base_threat.return_value = True
    tick(manager, 450.0)
    assert manager.last_major_attack_time == 450.0
    manager._has_active_base_threat.return_value = False
    tick(manager, 569.9)
    assert manager.current_mode == StrategyMode.DEFENSIVE
    tick(manager, 570.0)
    assert manager.current_mode == StrategyMode.NORMAL
    assert manager.logger.info.call_count == 4
    assert manager._reset_min_army_for_attack.call_count == 4
    tick(manager, 1000.0)
    assert manager.logger.info.call_count == 4


def test_new_defense_starts_its_own_timeout_after_a_previous_exit():
    manager = defensive_manager()
    tick(manager, 120)
    manager._enter_defensive_mode(200)
    tick(manager, 240)
    assert manager.current_mode == StrategyMode.DEFENSIVE
    tick(manager, 320)
    assert manager.current_mode == StrategyMode.NORMAL


def test_timeout_does_not_carry_into_a_new_game():
    manager = defensive_manager(StrategyManagerV2)
    tick(manager, 960)
    assert manager.current_mode == StrategyMode.NORMAL
    manager.reset()
    manager._enter_defensive_mode(0)
    tick(manager, 120)
    assert manager.current_mode == StrategyMode.NORMAL
