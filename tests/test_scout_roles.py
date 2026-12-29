"""정찰 유닛의 역할이 전투 역할과 섞이지 않는지 확인하는 회귀 테스트"""

import asyncio
import os
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

pytest.importorskip("sc2")

sys.path.insert(
    0,
    os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "wicked_zerg_challenger",
    ),
)

from sc2.ids.unit_typeid import UnitTypeId
from sc2.position import Point2

from combat.harassment_coordinator import HarassmentCoordinator
from combat.multi_prong_coordinator import MultiProngCoordinator
from early_scout_system import EarlyScoutSystem
from micro_controller import BoidsController
from scouting.advanced_scout_system_v2 import (
    AdvancedScoutingSystemV2,
)
from unit_authority_manager import (
    AuthorityLevel,
    UnitAuthorityManager,
)

SCOUT = "AdvancedScoutingV2"


class FakeUnit:
    def __init__(self, tag, type_id=UnitTypeId.ZERGLING, pos=(20, 20)):
        self.tag = tag
        self.type_id = type_id
        self.position = Point2(pos)
        self.is_idle = True
        self.is_burrowed = False
        self.health_percentage = 1.0
        self.shield_percentage = 1.0
        self.sight_range = 8
        self.is_flying = type_id == UnitTypeId.OVERLORD
        self.orders = []

    def distance_to(self, other):
        return self.position.distance_to(getattr(other, "position", other))

    def attack(self, target):
        return (self.tag, target)

    def move(self, target, queue=False):
        return (self.tag, target)


class FakeUnits(list):
    def __call__(self, type_id):
        return FakeUnits(u for u in self if u.type_id == type_id)

    @property
    def amount(self):
        return len(self)

    @property
    def exists(self):
        return bool(self)

    @property
    def first(self):
        return self[0]

    @property
    def idle(self):
        return FakeUnits(u for u in self if u.is_idle)

    def filter(self, pred):
        return FakeUnits(u for u in self if pred(u))

    def take(self, n):
        return FakeUnits(self[:n])

    def tags_in(self, tags):
        return FakeUnits(u for u in self if u.tag in tags)

    def find_by_tag(self, tag):
        return next((u for u in self if u.tag == tag), None)

    def closest_to(self, pos):
        return min(self, key=lambda u: u.distance_to(pos))

    def closer_than(self, dist, pos):
        return FakeUnits(u for u in self if u.distance_to(pos) < dist)


class FakeBot:
    def __init__(self, units, time=100.0, race="Terran"):
        self.units = FakeUnits(units)
        self.time = time
        self.enemy_race = SimpleNamespace(name=race)
        self.enemy_units = FakeUnits()
        self.enemy_structures = FakeUnits()
        self.start_location = Point2((20, 20))
        self.enemy_start_locations = [Point2((140, 140))]
        self.expansion_locations_list = [
            Point2(p) for p in ((20, 20), (45, 30), (80, 80), (115, 130), (140, 140))
        ]
        self.game_info = SimpleNamespace(
            map_center=Point2((80, 80)), map_size=(160, 160)
        )
        self.state = SimpleNamespace(upgrades=set())
        self.workers = FakeUnits()
        self.blackboard = None
        self.issued = []
        self.unit_authority = UnitAuthorityManager(self)

    def structures(self, _type_id):
        return SimpleNamespace(ready=[object()])

    def do(self, action):
        self.issued.append(action)


def make_scouting(bot):
    system = AdvancedScoutingSystemV2(bot)
    system._scout_is_threatened = Mock(return_value=False)
    system._is_path_unsafe = Mock(return_value=False)
    return system


def combat_request(bot, tag, level=AuthorityLevel.COMBAT):
    return bot.unit_authority.request_unit(tag, "CombatManager", level)


def test_combat_does_not_take_a_scouting_zergling():
    bot = FakeBot([FakeUnit(1)])
    assert make_scouting(bot)._send_specific_scout(UnitTypeId.ZERGLING)
    assert not combat_request(bot, 1)


def test_scouting_can_use_a_zergling_the_army_already_holds():
    bot = FakeBot([FakeUnit(1)])
    combat_request(bot, 1)
    assert make_scouting(bot)._send_specific_scout(UnitTypeId.ZERGLING)
    assert bot.unit_authority.has_authority(1, SCOUT)


def test_defense_still_overrides_scouting():
    bot = FakeBot([FakeUnit(1)])
    system = make_scouting(bot)
    system._send_specific_scout(UnitTypeId.ZERGLING)
    assert combat_request(bot, 1, AuthorityLevel.DEFENSE)
    bot.issued.clear()
    system._manage_active_scouts()
    assert 1 not in system.active_scouts
    assert bot.issued == []
    assert bot.unit_authority.has_authority(1, "CombatManager")


def test_scout_role_is_renewed_on_long_trips():
    bot = FakeBot([FakeUnit(1)])
    system = make_scouting(bot)
    system._send_specific_scout(UnitTypeId.ZERGLING)
    for _ in range(10):
        bot.time += 3
        system._manage_active_scouts()
        bot.unit_authority._cleanup_expired_authorities()
    assert bot.unit_authority.has_authority(1, SCOUT)


@pytest.mark.parametrize("reason", ["dead", "retreat"])
def test_role_is_released_when_scouting_ends(reason):
    bot = FakeBot([FakeUnit(1)])
    system = make_scouting(bot)
    system._send_specific_scout(UnitTypeId.ZERGLING)
    if reason == "dead":
        bot.units = FakeUnits()
    else:
        system._scout_is_threatened.return_value = True
    system._manage_active_scouts()
    assert system.active_scouts == {}
    assert 1 not in bot.unit_authority.authorities
    if system.roadmap_scouting:
        assert 1 not in system.roadmap_scouting.zergling_patrol_tags


def test_zergling_patrols_do_not_accumulate():
    bot = FakeBot([FakeUnit(tag) for tag in range(1, 11)])
    system = make_scouting(bot)
    for _ in range(6):
        system._send_specific_scout(UnitTypeId.ZERGLING)
        bot.time += 45
    assert len(system.active_scouts) == 2


@pytest.mark.parametrize("race,expected", [("Terran", 2), ("Protoss", 2), ("Zerg", 0)])
def test_drop_watch_only_against_drop_races(race, expected):
    overlords = [FakeUnit(tag, UnitTypeId.OVERLORD) for tag in range(1, 5)]
    bot = FakeBot(overlords, time=400, race=race)
    system = make_scouting(bot)
    system._drop_watch_positions = [Point2((10, 10)), Point2((40, 10))]
    system._monitor_drop_paths()
    modes = [info["mode"] for info in system.active_scouts.values()]
    assert modes == ["drop_watch"] * expected


def test_scouting_works_without_an_authority_manager():
    bot = FakeBot([FakeUnit(1)])
    bot.unit_authority = None
    assert make_scouting(bot)._send_specific_scout(UnitTypeId.ZERGLING)


def test_passing_unit_is_not_registered_as_watchtower_guard():
    bot = FakeBot([FakeUnit(1, UnitTypeId.ROACH, (80, 80))], time=200)
    system = make_scouting(bot)
    system._watchtower_positions = [Point2((80, 80))]
    system._claim_watchtowers()
    assert system._watchtower_claimers == {}


def test_micro_controller_leaves_reserved_scouts_alone():
    bot = FakeBot([FakeUnit(1), FakeUnit(2)])
    bot.unit_authority.request_unit(1, SCOUT, AuthorityLevel.SCOUTING)
    if hasattr(bot.unit_authority, "reserve_unit"):
        bot.unit_authority.reserve_unit(1, SCOUT, AuthorityLevel.SCOUTING)
    controller = BoidsController.__new__(BoidsController)
    controller.bot = bot
    controller.combat_unit_types = {UnitTypeId.ZERGLING}
    assert [u.tag for u in controller._get_combat_units()] == [2]


def test_multi_prong_rechecks_roles_after_assigning_units():
    bot = FakeBot([FakeUnit(1), FakeUnit(2)])
    coord = MultiProngCoordinator(bot)
    target = bot.enemy_start_locations[0]
    coord.prong_targets["main_army"] = target
    coord.prong_targets["zergling_runby"] = target
    coord._assign_units_to_prongs([1, 2], [], [])
    bot.unit_authority.reserve_unit(1, SCOUT)
    asyncio.run(coord._execute_multi_prong())
    assert bot.issued == [(2, target)]


def test_runby_drops_a_zergling_reassigned_to_scouting():
    bot = FakeBot([FakeUnit(1), FakeUnit(2)])
    coord = HarassmentCoordinator(bot)
    coord.zergling_runby_tags = {1, 2}
    for tag in coord.zergling_runby_tags:
        bot.unit_authority.request_unit(
            tag, "Harassment_Runby", AuthorityLevel.TACTICAL
        )
    bot.unit_authority.reserve_unit(1, SCOUT)
    target = bot.enemy_start_locations[0]
    coord._find_enemy_mineral_line = Mock(return_value=target)
    asyncio.run(coord._manage_zergling_runby())
    assert bot.issued == [(2, target)]
    assert coord.zergling_runby_tags == {2}
    assert coord.zergling_runby_active
    assert bot.unit_authority.has_authority(1, SCOUT)

    bot.issued.clear()
    bot.unit_authority.reserve_unit(2, SCOUT)
    coord.zergling_runby_cooldown = bot.time + 30
    asyncio.run(coord._manage_zergling_runby())
    assert not coord.zergling_runby_tags
    assert not coord.zergling_runby_active
    assert bot.issued == []


def test_early_scouts_keep_half_the_zerglings_home_and_hold_their_role():
    bot = FakeBot([FakeUnit(tag) for tag in (1, 2, 3, 4)])
    system = EarlyScoutSystem(bot)
    asyncio.run(system._assign_zergling_scouts())
    assert len(system.scout_ling_tags) == 2
    assert not any(combat_request(bot, tag) for tag in system.scout_ling_tags)


def test_early_overlord_finishes_its_route_before_a_new_one_is_sent():
    bot = FakeBot([FakeUnit(tag, UnitTypeId.OVERLORD) for tag in (1, 2)])
    system = EarlyScoutSystem(bot)
    asyncio.run(system._send_overlord_scout())
    first = system.scout_overlord_tag
    bot.time += 31
    asyncio.run(system._send_overlord_rescout())
    assert system.scout_overlord_tag == first


def test_early_overlord_resumes_after_fleeing():
    bot = FakeBot([FakeUnit(1, UnitTypeId.OVERLORD)])
    system = EarlyScoutSystem(bot)
    asyncio.run(system._send_overlord_scout())
    bot.issued.clear()
    asyncio.run(system._manage_overlord_scout())
    assert bot.issued == [(1, system.overlord_waypoints[0])]
