# -*- coding: utf-8 -*-
"""
Formation Manager - 지형 활용 및 대형 제어

주요 기능:
1. 오목한 대형(Concave): 원거리 유닛을 부채꼴 모양으로 배치하여 화력 극대화
2. 길목 제어(Choke Point): 좁은 입구에서의 방어적 위치 선택
3. 고저차 활용: 언덕, 경사로 등을 활용한 전술
"""

from math import cos, pi, sin
from typing import List, Optional, Tuple

from sc2.game_info import GameInfo
from sc2.ids.unit_typeid import UnitTypeId
from sc2.position import Point2
from sc2.unit import Unit
from sc2.units import Units


class FormationManager:
    """대형 관리자 - 지형 활용, 길목 제어, 고저 활용"""

    def __init__(self, bot):
        self.bot = bot

        # 원거리 유닛 타입
        self.ranged_units = {
            UnitTypeId.HYDRALISK,
            UnitTypeId.ROACH,
            UnitTypeId.RAVAGER,
            UnitTypeId.CORRUPTOR,
            UnitTypeId.MUTALISK,
            UnitTypeId.BROODLORD,
            UnitTypeId.QUEEN,
        }

        # 근접 유닛 타입
        self.melee_units = {
            UnitTypeId.ZERGLING,
            UnitTypeId.ULTRALISK,
            UnitTypeId.BANELING,
            UnitTypeId.LURKERMP,
        }

    @staticmethod
    def _check_exists(units) -> bool:
        """Check if units exist, handling both Units objects and plain lists."""
        if hasattr(units, "exists"):
            return bool(units.exists)
        return bool(units)

    def _friendly_direction(self, units, enemy_center: Point2) -> Point2:
        if self.bot.townhalls.exists:
            home = self.bot.townhalls.first.position - enemy_center
            if home.length:
                return home.normalized
        allies = Point2.center([unit.position for unit in units]) - enemy_center
        return allies.normalized if allies.length else Point2((-1, 0))

    def form_concave(
        self, units: Units, enemy_center: Point2, formation_radius: float = 8.0
    ) -> List[Tuple[Unit, Point2]]:
        """적 중심에서 아군 쪽 반원에 원거리 유닛을 배치한다."""
        if not self._check_exists(units) or enemy_center is None:
            return []

        back = self._friendly_direction(units, enemy_center)
        side = Point2((-back.y, back.x))
        ranged = [u for u in units if u.type_id in self.ranged_units]
        # 현재의 좌우 순서를 유지해 반대편 유닛끼리 이동 경로가 겹치지 않게 한다.
        ranged.sort(key=lambda u: u.position.x * side.x + u.position.y * side.y)
        assignments = []
        for index, unit in enumerate(ranged):
            angle = pi * ((index + 0.5) / len(ranged) - 0.5)
            offset = back * cos(angle) + side * sin(angle)
            assignments.append((unit, enemy_center + offset * formation_radius))

        front = enemy_center + back * 3.0
        assignments.extend((u, front) for u in units if u.type_id in self.melee_units)
        return assignments

    def find_choke_points(self, map_info: GameInfo) -> List[Point2]:
        """
        길목(Choke Point) 찾기

        맵의 경사로 및 입구를 찾아 방어적 위치를 활용

        Args:
            map_info: 게임 맵 정보

        Returns:
            길목 위치 리스트
        """
        choke_points = []

        # 간단한 구현: 우리 본진과 적 본진 사이의 중요 길목
        if self.bot.townhalls.exists and self.bot.enemy_start_locations:
            our_base = self.bot.townhalls.first
            enemy_start = self.bot.enemy_start_locations[0]

            # 중간 지점에서 길목 후보지 생성
            mid_point = our_base.position.towards(enemy_start, 20.0)
            choke_points.append(mid_point)

        return choke_points

    def find_chokepoint(self, enemy_units: Units, our_base: Point2) -> Optional[Point2]:
        """단일 길목 찾기 (CombatManager 호환용)"""
        # 적군과 아군 본진 사이의 중간 지점
        if self._check_exists(enemy_units):
            enemy_center = enemy_units.center
            return our_base.towards(enemy_center, 15.0)
        return None

    def should_avoid_choke(self, units: Units, enemy_units: Units) -> bool:
        """
        길목에서 피해야 하는지 판단

        적이 길목에서 우세할 경우 피하는 것이 유리하므로 회피 결정

        Args:
            units: 아군 유닛
            enemy_units: 적 유닛

        Returns:
            회피가 필요하면 True
        """
        if not self._check_exists(units) or not self._check_exists(enemy_units):
            return False

        # 아군과 적군의 병력 확인
        our_count = len(units)
        enemy_count = len(enemy_units)

        # 적이 병력 우위 상황이면 회피해야 함
        if enemy_count > our_count * 1.5:
            # 적군이 모여있는지 확인
            if self._check_exists(enemy_units):
                enemy_positions = [e.position for e in enemy_units]
                avg_enemy_pos = Point2(
                    (
                        sum(p.x for p in enemy_positions) / len(enemy_positions),
                        sum(p.y for p in enemy_positions) / len(enemy_positions),
                    )
                )

                # 적군이 모여있는 정도 (표준편차)
                distances = [p.distance_to(avg_enemy_pos) for p in enemy_positions]
                avg_distance = sum(distances) / len(distances) if distances else 0

                # 적군이 매우 밀집했으면 (길목 방어) 피해야 함
                if avg_distance < 5.0:
                    return True

        return False

    def should_avoid_chokepoint(
        self, units: Units, chokepoint: Point2, enemy_units: Units
    ) -> bool:
        """Alias for should_avoid_choke"""
        return self.should_avoid_choke(units, enemy_units)

    def get_retreat_position(
        self, units: Units, enemy_units: Units, our_base: Point2
    ) -> Optional[Point2]:
        """후퇴 위치 계산 (넓은 곳으로)"""
        # 단순히 본진 쪽으로 후퇴
        return our_base

    def get_optimal_position(
        self, unit: Unit, enemy_center: Point2, formation_type: str = "concave"
    ) -> Point2:
        """
        최적 위치 계산

        Args:
            unit: 유닛
            enemy_center: 적군 중심 위치
            formation_type: 대형 타입 ("concave", "line", "surround")

        Returns:
            최적 위치
        """
        if formation_type == "concave":
            distance = 8.0 if unit.type_id in self.ranged_units else 3.0
            return (
                enemy_center + self._friendly_direction([unit], enemy_center) * distance
            )

        # 기본: 적군을 향하는 위치
        return enemy_center
