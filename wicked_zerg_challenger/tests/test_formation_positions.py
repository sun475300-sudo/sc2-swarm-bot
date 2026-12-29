"""Formation targets using the engine's Point2 implementation."""

import asyncio
import os
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from sc2.ids.unit_typeid import UnitTypeId
from sc2.position import Point2

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from combat.formation_manager import FormationManager
from combat_manager import CombatManager


def make_bot(home=(2, 10)):
    return SimpleNamespace(
        townhalls=SimpleNamespace(
            exists=home is not None,
            first=SimpleNamespace(position=Point2(home)) if home else None,
        ),
        do=Mock(),
        iteration=50,
    )


def fighter(tag, x, y, kind=UnitTypeId.ROACH):
    return SimpleNamespace(
        type_id=kind, tag=tag, position=Point2((x, y)), move=Mock(return_value=True)
    )


def test_manager_issues_three_distinct_positions_on_friendly_side():
    manager = CombatManager.__new__(CombatManager)
    manager.bot = make_bot()
    manager.logger = Mock()
    enemy = Point2((20, 10))
    units = [
        fighter(1, 8, 12),
        fighter(2, 8, 10, UnitTypeId.HYDRALISK),
        fighter(3, 8, 8, UnitTypeId.RAVAGER),
    ]
    asyncio.run(manager._form_formation(units, [SimpleNamespace(position=enemy)]))
    manager.logger.warning.assert_not_called()
    for unit in units:
        unit.move.assert_called_once()
    points = [unit.move.call_args.args[0] for unit in units]
    assert points[0].y > points[1].y > points[2].y
    assert points[1].x == pytest.approx(12)
    for point in points:
        assert point.x < enemy.x
        assert point.distance_to(enemy) == pytest.approx(8)


@pytest.mark.parametrize("home", [(2, 10), (20, 10), None])
def test_single_unit_targets_match_formation_even_when_base_is_lost(home):
    formations = FormationManager(make_bot(home))
    enemy = Point2((20, 10))
    roach = fighter(1, 8, 10)
    ling = fighter(2, 8, 10, UnitTypeId.ZERGLING)
    assigned = formations.form_concave([roach, ling], enemy)
    assert assigned == [(roach, Point2((12, 10))), (ling, Point2((17, 10)))]
    for unit, point in assigned:
        assert formations.get_optimal_position(unit, enemy) == point


def test_diagonal_arc_separates_equal_offsets_and_respects_radius():
    formations = FormationManager(make_bot((4, 4)))
    enemy = Point2((20, 20))
    units = [fighter(i, 10, 10) for i in range(4)]
    points = [p for _, p in formations.form_concave(units, enemy, formation_radius=6)]
    assert len(set(points)) == 4
    for point in points:
        assert point.x + point.y < 40
        assert point.distance_to(enemy) == pytest.approx(6)
    assert sum(p.x for p in points) == pytest.approx(sum(p.y for p in points))


def test_coincident_units_and_target_do_not_normalize_a_zero_vector():
    formations = FormationManager(make_bot((20, 20)))
    unit = fighter(1, 20, 20)
    target = formations.get_optimal_position(unit, unit.position)
    assert target.distance_to(unit.position) == pytest.approx(8)
    assert formations.form_concave([], unit.position) == []
