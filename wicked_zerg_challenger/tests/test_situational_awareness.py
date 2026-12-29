import os
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock

from sc2.units import Units

# Add project root to path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from blackboard import Blackboard, ThreatLevel as DefenseThreat
from core.situational_awareness import (
    OpportunityIndex,
    SituationalAwareness,
    ThreatLevel,
)


class MockStrategyManagerV2:
    pass


class TestSituationalAwareness(unittest.TestCase):
    def setUp(self):
        self.bot = MagicMock()
        self.bot.logger = MagicMock()
        self.bot.time = 100.0
        self.bot.iteration = 2200
        self.bot.minerals = 500
        self.bot.vespene = 200
        self.bot.supply_used = 100
        self.bot.supply_cap = 200

        # Mock StrategyManager as instance of dummy class
        self.bot.strategy_manager = MockStrategyManagerV2()
        self.bot.strategy_manager.current_win_condition = MagicMock()
        self.bot.strategy_manager.current_win_condition.name = "WINNING_ECONOMY"
        self.bot.strategy_manager.strategy_scores = {"ZergRush": 0.8, "Macro": 0.2}
        self.bot.strategy_manager.current_build_phase = MagicMock()
        self.bot.strategy_manager.current_build_phase.name = "MIDGAME"

        # Mock Blackboard
        self.bot.blackboard = MagicMock()

        self.sa = SituationalAwareness(self.bot)

    def test_sitrep_structure(self):
        """Test if SITREP JSON has correct structure"""
        # Patch the class in the module with our dummy class
        with unittest.mock.patch(
            "core.situational_awareness.StrategyManagerV2", MockStrategyManagerV2
        ):
            self.sa.update_sitrep()
            sitrep = self.sa.get_latest_sitrep()

        self.assertIn("timestamp", sitrep)
        self.assertIn("status", sitrep)
        self.assertIn("economy", sitrep)
        self.assertIn("military", sitrep)

        self.assertEqual(sitrep["status"]["win_condition"], "WINNING_ECONOMY")
        self.assertEqual(sitrep["economy"]["minerals"], 500)
        self.assertEqual(sitrep["military"]["strategy_scores"]["ZergRush"], 0.8)

    def test_throttling(self):
        """Test if updates are throttled"""
        self.sa.update_sitrep = MagicMock()

        # First call
        self.sa.on_step(100)
        self.sa.update_sitrep.assert_called_once()

        # Immediate second call (should be skipped)
        self.sa.on_step(100)
        self.sa.update_sitrep.assert_called_once()

        # Call after interval
        self.bot.time += 3.0
        self.sa.on_step(100)
        self.assertEqual(self.sa.update_sitrep.call_count, 2)

    def _base_with_scout(self):
        self.bot.blackboard = Blackboard()
        self.bot.blackboard.threat.level = DefenseThreat.LOW
        base = SimpleNamespace(
            tag=1, is_ready=False, health_percentage=216 / 1500, build_progress=0.05
        )
        self.bot.townhalls = Units([base], None)
        scout = MagicMock(is_visible=True, can_attack_ground=True)
        scout.target_in_range.return_value = False
        self.bot.enemy_units.closer_than.return_value = Units([scout], None)
        return base, scout

    def test_building_hatchery_is_not_reported_as_a_damaged_base(self):
        base, scout = self._base_with_scout()
        scout.target_in_range.return_value = True
        for hp, progress in ((216, 0.05), (247, 0.072)):
            base.health_percentage = hp / 1500
            base.build_progress = progress
            self.sa.update_sitrep()
            status = self.sa.get_latest_sitrep()["status"]
            self.assertEqual(status["threat_level"], "LOW")

    def test_attack_can_still_interrupt_unfinished_hatchery(self):
        base, attacker = self._base_with_scout()
        base.build_progress = 0.6
        attacker.target_in_range.return_value = True
        self.assertEqual(self.sa._assess_threat_level(), ThreatLevel.CRITICAL)

    def test_old_damage_requires_an_attacker_in_range(self):
        base, scout = self._base_with_scout()
        base.build_progress = 1.0
        base.is_ready = True
        self.assertEqual(self.sa._assess_threat_level(), ThreatLevel.LOW)
        scout.target_in_range.return_value = True
        self.assertEqual(self.sa._assess_threat_level(), ThreatLevel.CRITICAL)
        scout.is_visible = False
        self.assertEqual(self.sa._assess_threat_level(), ThreatLevel.LOW)

    def test_defense_warning_survives_without_a_damaged_townhall(self):
        self.bot.blackboard = Blackboard()
        self.bot.townhalls = []
        self.bot.blackboard.threat.level = DefenseThreat.HIGH
        self.assertEqual(self.sa._assess_threat_level(), ThreatLevel.HIGH)
        self.bot.blackboard.threat.level = DefenseThreat.CRITICAL
        self.assertEqual(self.sa._assess_threat_level(), ThreatLevel.CRITICAL)

    def test_opportunity_assessment(self):
        """Test opportunity calculation"""
        self.bot.strategy_manager.current_win_condition.name = "WINNING_ARMY"

        # Patch and execute
        with unittest.mock.patch(
            "core.situational_awareness.StrategyManagerV2", MockStrategyManagerV2
        ):
            self.sa.update_sitrep()

        self.assertEqual(self.sa.opportunity_index, OpportunityIndex.HIGH)


if __name__ == "__main__":
    unittest.main()
