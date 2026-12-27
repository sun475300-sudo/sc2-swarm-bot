import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "wicked_zerg_challenger"))
from strategy_manager import StrategyManager, StrategyMode

def test_boundaries_and_threats():
    m = StrategyManager.__new__(StrategyManager)
    m.bot = SimpleNamespace(time=0.0)
    m.current_mode = StrategyMode.DEFENSIVE
    m.last_major_attack_time = m.last_defense_timeout_time = 0.0
    m.defense_mode_timeout = 120.0
    m.emergency_spine_requested = True
    m.logger = Mock()
    m._detect_major_attack = Mock(return_value=False)
    m._has_active_base_threat = Mock(return_value=False)
    m._reset_min_army_for_attack = Mock()
    def tick(t):
        m.bot.time = t
        m._check_defense_mode_timeout()
    tick(119.9); assert m.current_mode == StrategyMode.DEFENSIVE
    tick(120.0); assert m.current_mode == StrategyMode.NORMAL
    assert not m.emergency_spine_requested
    m.current_mode = StrategyMode.DEFENSIVE
    tick(120.1); tick(239.9); assert m.current_mode == StrategyMode.DEFENSIVE
    assert m.logger.info.call_count == 1
    tick(240.0); assert m.current_mode == StrategyMode.NORMAL
    m.current_mode = StrategyMode.DEFENSIVE
    m._detect_major_attack.return_value = True
    tick(300.0); assert m.last_major_attack_time == 300.0
    m._detect_major_attack.return_value = False
    tick(419.9); assert m.current_mode == StrategyMode.DEFENSIVE
    tick(420.0); assert m.current_mode == StrategyMode.NORMAL
    m.current_mode = StrategyMode.DEFENSIVE
    m._has_active_base_threat.return_value = True
    tick(450.0); assert m.last_major_attack_time == 450.0
    m._has_active_base_threat.return_value = False
    tick(569.9); assert m.current_mode == StrategyMode.DEFENSIVE
    tick(570.0); assert m.current_mode == StrategyMode.NORMAL
    assert m.logger.info.call_count == m._reset_min_army_for_attack.call_count == 4
    tick(1000.0); assert m.logger.info.call_count == 4
