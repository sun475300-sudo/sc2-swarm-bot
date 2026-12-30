import asyncio
import os
from pathlib import Path
import sys
from types import SimpleNamespace
from sc2.ids.unit_typeid import UnitTypeId

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(
    0, os.path.join(str(Path(__file__).resolve().parents[1]), "wicked_zerg_challenger")
)
from wicked_zerg_challenger.battle_preparation_system import BattlePreparationSystem


class Units(list):
    def filter(self, fn):
        return Units(filter(fn, self))

    def closest_to(self, position):
        return self[0]


def make_unit(h=0.4):
    return SimpleNamespace(
        type_id=UnitTypeId.ZERGLING,
        distance_to=lambda p: 0,
        health_percentage=h,
        move=lambda p: ("move", p),
    )


def make_bot(bases, h=0.4):
    return SimpleNamespace(
        units=Units([make_unit(h)]), townhalls=Units(bases), actions=[]
    )


def run(bot):
    bot.do = bot.actions.append
    asyncio.run(
        BattlePreparationSystem(bot)._prepare_retreat(SimpleNamespace(center=(0, 0)))
    )


def test_no_townhall():
    bot = make_bot([])
    run(bot)
    assert bot.actions == []


def test_retreat_to_townhall():
    bot = make_bot([SimpleNamespace(position="base")])
    run(bot)
    assert bot.actions == [("move", "base")]


def test_healthy_unit_stays():
    bot = make_bot([SimpleNamespace(position="base")], 0.8)
    run(bot)
    assert bot.actions == []
