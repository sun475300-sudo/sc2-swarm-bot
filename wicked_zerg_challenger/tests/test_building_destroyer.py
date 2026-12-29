"""건물 정리는 전투와 정찰에 배정되지 않은 병력만 사용한다."""

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from sc2.ids.unit_typeid import UnitTypeId
from sc2.position import Point2
from sc2.units import Units

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from building_destroyer import BuildingDestroyer
from unit_authority_manager import UnitAuthorityManager


def ling(tag):
    return SimpleNamespace(
        tag=tag,
        type_id=UnitTypeId.ZERGLING,
        is_idle=True,
        attack=lambda point: (tag, point),
    )


def structure(tag, kind, pos):
    return SimpleNamespace(
        tag=tag,
        type_id=kind,
        position=Point2(pos),
        health=1000,
        health_max=1000,
        is_visible=True,
    )


@pytest.fixture
def bot():
    bot = SimpleNamespace(
        time=600,
        iteration=1,
        state=SimpleNamespace(dead_units=set()),
        is_visible=Mock(return_value=False),
        units=Units([ling(tag) for tag in range(10)], None),
        enemy_structures=Units(
            [
                structure(101, UnitTypeId.BARRACKS, (47, 119)),
                structure(102, UnitTypeId.COMMANDCENTER, (44, 119)),
            ],
            None,
        ),
        townhalls=Units([], None),
        blackboard={},
        combat=SimpleNamespace(
            _victory_push_active=True,
            _base_defense_active=False,
            retreating_tags=set(),
            harass_units=set(),
        ),
        unit_tags_received_action=set(),
        do=Mock(),
    )
    bot.unit_authority = UnitAuthorityManager(bot)
    return bot


async def test_enemy_building_sighting_does_not_launch_a_solo_rush(bot):
    bot.combat._victory_push_active = False
    bot.units = Units([bot.units[0]], None)
    manager = BuildingDestroyer(bot)
    await manager.on_step(1)

    assert set(manager.known_enemy_buildings) == {101, 102}
    bot.do.assert_not_called()


async def test_mandatory_defense_pauses_building_cleanup(bot):
    bot.combat._base_defense_active = True
    await BuildingDestroyer(bot).on_step(1)
    bot.do.assert_not_called()


async def test_cleanup_respects_current_orders_and_reserved_roles(bot):
    bot.units[0].is_idle = False
    bot.unit_tags_received_action.add(1)
    bot.blackboard["defense_unit_tags"] = {2}
    bot.combat.retreating_tags.add(3)
    bot.combat.harass_units.add(4)
    assert bot.unit_authority.reserve_unit(5, "Scout")
    manager = BuildingDestroyer(bot)

    await manager.on_step(1)

    assert [call.args[0][0] for call in bot.do.call_args_list] == [6, 7, 8, 9]

    bot.do.reset_mock()
    bot.unit_authority.release_unit(5, "Scout")
    await manager.on_step(2)
    assert [call.args[0][0] for call in bot.do.call_args_list] == [5, 6, 7, 8, 9]


async def test_cleanup_still_prioritizes_the_townhall_and_splits_idle_units(bot):
    await BuildingDestroyer(bot).on_step(1)

    targets = [call.args[0][1] for call in bot.do.call_args_list]
    assert targets == [Point2((44, 119))] * 7 + [Point2((47, 119))] * 3


def test_fog_snapshots_cannot_multiply_observed_buildings(bot):
    manager = BuildingDestroyer(bot)
    manager._update_known_buildings()
    barracks, command = bot.enemy_structures
    for tag in range(201, 301):
        snapshot = structure(tag, barracks.type_id, barracks.position)
        snapshot.is_visible = False
        bot.enemy_structures = Units([snapshot, command], None)
        manager._update_known_buildings()

    assert manager.known_enemy_buildings == {101: barracks.position, 102: command.position}
    manager.logger = Mock()
    manager._log_status()
    assert "1 visible, 2 total known" in manager.logger.info.call_args.args[0]


def test_hidden_buildings_last_until_destruction_or_revisiting_site(bot):
    manager = BuildingDestroyer(bot)
    manager._update_known_buildings()
    barracks, command = bot.enemy_structures
    bot.enemy_structures = Units([], None)
    bot.state.dead_units.add(command.tag)
    manager._update_known_buildings()
    assert manager.known_enemy_buildings == {101: barracks.position}

    bot.state.dead_units.clear()
    bot.is_visible.side_effect = lambda position: position == barracks.position
    manager._update_known_buildings()
    assert not manager.known_enemy_buildings


def test_landed_building_updates_location_and_replaces_old_site_info(bot):
    manager = BuildingDestroyer(bot)
    manager._update_known_buildings()
    barracks, command = bot.enemy_structures
    barracks.position = command.position
    bot.enemy_structures = Units([barracks], None)
    bot.is_visible.return_value = True
    manager._update_known_buildings()
    assert manager.known_enemy_buildings == {101: command.position}
