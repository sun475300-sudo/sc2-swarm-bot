import asyncio
import os
from pathlib import Path
import sys
from types import SimpleNamespace as NS
import pytest
from sc2.ids.unit_typeid import UnitTypeId as U

sys.path.insert(
    0, os.path.join(str(Path(__file__).resolve().parents[1]), "wicked_zerg_challenger")
)
from tech_coordinator import TechCoordinator


class FakeBot:
    def __init__(self):
        self.pool_ready = False
        self.result = False
        self.workers = NS(exists=True)
        self.placement_helper = None
        self.calls = []

    def already_pending(self, stype):
        return 0

    def structures(self, stype):
        return NS(ready=NS(exists=stype == U.SPAWNINGPOOL and self.pool_ready))

    def can_afford(self, stype):
        return True

    async def build(self, stype, near):
        self.calls.append((stype, near))
        return self.result


def coordinator(bot, stype):
    c = TechCoordinator(bot)
    c._is_opening_hatch_request_active = lambda: False
    c._is_opening_natural_reserve_active = lambda: False
    c._is_expansion_recovery_reserve_active = lambda: False
    c.pending_requests[stype] = (100, "base", 0, "test")
    return c


@pytest.mark.parametrize("stype", [U.SPINECRAWLER, U.SPORECRAWLER])
def test_defense_waits_and_retries(stype):
    bot = FakeBot()
    c = coordinator(bot, stype)
    asyncio.run(c.update())
    assert bot.calls == []
    assert stype in c.pending_requests
    bot.pool_ready = True
    asyncio.run(c.update())
    assert bot.calls == [(stype, "base")]
    assert stype in c.pending_requests
    bot.result = True
    asyncio.run(c.update())
    assert len(bot.calls) == 2
    assert stype not in c.pending_requests


def test_other_build_retries_without_pool():
    bot = FakeBot()
    c = coordinator(bot, U.ROACHWARREN)
    asyncio.run(c.update())
    assert len(bot.calls) == 1
    assert U.ROACHWARREN in c.pending_requests
    bot.result = True
    asyncio.run(c.update())
    assert len(bot.calls) == 2
    assert U.ROACHWARREN not in c.pending_requests
