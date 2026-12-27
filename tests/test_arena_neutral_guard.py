import os
from pathlib import Path
import sys
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from wicked_zerg_challenger.intel_manager import IntelManager

class Unknown:
    is_mine = False
    is_enemy = False
    @property
    def type_id(self):
        raise ValueError("2009 is not a valid UnitTypeId")

def test_unknown_neutral_does_not_abort_scan(caplog):
    rock_type = SimpleNamespace(name="DESTRUCTIBLEROCK6X6")
    rock = SimpleNamespace(is_mine=False, is_enemy=False, type_id=rock_type)
    bot = SimpleNamespace(time=10, iteration=100, all_units=[Unknown(), rock])
    mgr = IntelManager(bot)
    mgr._update_destructible_structures()
    assert mgr.destructible_rocks == [rock]
    bot.time = 16
    mgr._update_destructible_structures()
    assert mgr.destructible_rocks == [rock]
    assert sum("Unknown neutral type" in r.message for r in caplog.records) == 1
