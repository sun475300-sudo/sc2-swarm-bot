# -*- coding: utf-8 -*-
"""
Flanking Coordinator - 양각 포위(샌드위치) 전술

병력을 2~3개 그룹으로 분리하여 적 진형의 양옆/뒤에서
동시에 덮치는 포위 공격 로직.

- 아군 서플라이 15+ 시 포위 기동 개시
- 적 중심에서 +/-60도 오프셋으로 접근 웨이포인트 생성
- 모든 그룹이 접근 지점 도달 시 동시 돌격
"""

from __future__ import annotations

import logging
import math
from typing import Dict, List

from combat.assignment_manager import unit_supply
from unit_authority_manager import can_join_combat

logger = logging.getLogger(__name__)

try:
    from sc2.ids.unit_typeid import UnitTypeId
    from sc2.position import Point2
except ImportError:
    UnitTypeId = None
    Point2 = None


class FlankingCoordinator:
    """
    양각 포위 전술 코디네이터

    아군 -> 적 기본 벡터에서 +/-ANGLE_OFFSET 만큼 회전하여
    2~3개 접근 경로를 생성하고, 유닛을 각 경로로 분배.
    모든 그룹이 접근 완료되면 동시 공격.
    """

    # 설정
    MIN_ARMY_SUPPLY = 15  # 포위 최소 보급
    NUM_GROUPS = 2  # 분할 그룹 수 (2 = 양각, 3 = 삼각)
    ANGLE_OFFSET_DEG = 60  # 기본 벡터에서의 편향 각도
    APPROACH_DISTANCE = 15.0  # 적으로부터 접근 웨이포인트 거리
    SYNC_TOLERANCE = 8.0  # 동시 돌격 허용 거리
    COOLDOWN = 30.0  # 포위 재시도 쿨다운(초)

    def __init__(self, bot):
        self.bot = bot
        self._flanking_active = False
        self._groups: Dict[int, List] = {}  # group_id -> [unit_tags]
        self._approach_points: Dict[int, object] = {}  # group_id -> Point2
        self._target_center = None
        self._last_flank_time = 0.0
        self._phase = "IDLE"  # IDLE, APPROACH, ATTACK

    async def on_step(self, iteration: int) -> None:
        """매 프레임 호출"""
        try:
            game_time = getattr(self.bot, "time", 0.0)

            if getattr(
                getattr(self.bot, "combat", None), "_base_defense_active", False
            ):
                self._clear_flank()
                return

            if self._phase == "IDLE":
                if game_time - self._last_flank_time < self.COOLDOWN:
                    return
                if self._check_flanking_opportunity():
                    self._phase = "APPROACH"
                    self._last_flank_time = game_time
                return

            center = self._get_enemy_center()
            if (
                center is None
                or self._target_center.distance_to(center) > self.SYNC_TOLERANCE
                or game_time - self._last_flank_time >= self.COOLDOWN
            ):
                self._clear_flank()
                return

            groups = self._remaining_groups()
            if len(groups) < 2 or not all(groups.values()):
                self._clear_flank()
            elif self._phase == "APPROACH":
                if self._execute_approach(groups):
                    self._phase = "ATTACK"
            elif self._phase == "ATTACK":
                self._sync_attack(groups, center)
                self._clear_flank()

        except Exception as e:
            logger.warning(f"[FlankingCoordinator] on_step suppressed: {e}")
            self._clear_flank()

    def _clear_flank(self) -> None:
        self._phase = "IDLE"
        self._flanking_active = False
        self._groups.clear()
        self._approach_points.clear()
        self._target_center = None

    def _remaining_groups(self) -> dict:
        """편성 이후 정찰·후퇴·방어로 전환된 유닛은 포위조에서 제외한다."""
        available = {unit.tag: unit for unit in self._get_combat_units()}
        groups = {}
        for group_id, tags in self._groups.items():
            remaining = [tag for tag in tags if tag in available]
            self._groups[group_id] = remaining
            groups[group_id] = [available[tag] for tag in remaining]
        return groups

    def _check_flanking_opportunity(self) -> bool:
        """포위 기동 개시 조건 확인"""
        if not hasattr(self.bot, "units") or not Point2:
            return False

        enemy_center = self._get_enemy_center()
        if enemy_center is None:
            return False

        army = self._get_combat_units()
        if not army:
            return False

        army_supply = sum(unit_supply(u) for u in army)
        if army_supply < self.MIN_ARMY_SUPPLY:
            return False

        # 그룹 분할 및 접근 지점 생성
        self._split_army_into_groups(army, enemy_center)
        return len(self._groups) >= 2

    def _split_army_into_groups(self, army: list, enemy_center) -> None:
        """
        병력을 NUM_GROUPS 개로 분리하고 각 그룹의 접근 웨이포인트 생성.

        기본 벡터(아군->적)에서 +/-ANGLE_OFFSET 만큼 회전하여
        적의 양옆으로 접근 경로를 만듦.
        """
        if not army or not hasattr(self.bot, "townhalls") or not self.bot.townhalls:
            return

        our_base = self.bot.townhalls.first.position

        # 아군->적 기본 벡터
        dx = enemy_center.x - our_base.x
        dy = enemy_center.y - our_base.y
        base_angle = math.atan2(dy, dx)

        # 그룹별 접근 각도 계산
        offsets = []
        if self.NUM_GROUPS == 2:
            offsets = [-self.ANGLE_OFFSET_DEG, self.ANGLE_OFFSET_DEG]
        elif self.NUM_GROUPS == 3:
            offsets = [-self.ANGLE_OFFSET_DEG, 0, self.ANGLE_OFFSET_DEG]

        # 접근 웨이포인트 생성 (적 중심에서 APPROACH_DISTANCE 거리)
        for i, offset_deg in enumerate(offsets):
            angle = base_angle + math.radians(offset_deg)
            wx = enemy_center.x - self.APPROACH_DISTANCE * math.cos(angle)
            wy = enemy_center.y - self.APPROACH_DISTANCE * math.sin(angle)
            self._approach_points[i] = Point2((wx, wy))

        # 유닛을 라운드로빈으로 그룹에 배분
        for i in range(self.NUM_GROUPS):
            self._groups[i] = []

        for idx, unit in enumerate(army):
            group_id = idx % self.NUM_GROUPS
            self._groups[group_id].append(unit.tag)

        self._target_center = enemy_center
        self._flanking_active = True

    def _execute_approach(self, groups) -> bool:
        """양쪽 모두 60% 이상 도착하면 다음 단계에서 동시에 공격한다."""
        ready = True
        commanded = getattr(self.bot, "unit_tags_received_action", set())
        for group_id, units in groups.items():
            target = self._approach_points[group_id]
            arrived = 0
            for unit in units:
                if unit.distance_to(target) <= self.SYNC_TOLERANCE:
                    arrived += 1
                elif unit.tag not in commanded:
                    self.bot.do(unit.move(target))
            if arrived / len(units) < 0.6:
                ready = False
        return ready

    def _sync_attack(self, groups, center) -> None:
        commanded = getattr(self.bot, "unit_tags_received_action", set())
        for units in groups.values():
            for unit in units:
                if unit.tag not in commanded:
                    self.bot.do(unit.attack(center))

    def _get_combat_units(self) -> list:
        """전투 가능 유닛 반환 (퀸/드론 제외)"""
        if not hasattr(self.bot, "units") or not UnitTypeId:
            return []

        exclude = {
            UnitTypeId.DRONE,
            UnitTypeId.OVERLORD,
            UnitTypeId.QUEEN,
            UnitTypeId.LARVA,
        }

        board = getattr(self.bot, "blackboard", None)
        defenders = board.get("defense_unit_tags", set()) if board else set()
        harassers = getattr(getattr(self.bot, "combat", None), "harass_units", set())
        locked = getattr(
            getattr(self.bot, "harassment_coord", None), "locked_units", set()
        )
        return [
            unit
            for unit in self.bot.units
            if unit.type_id not in exclude
            and unit.can_attack
            and unit.tag not in locked
            and unit.tag not in harassers
            and unit.tag not in defenders
            and can_join_combat(self.bot, unit.tag)
        ]

    def _get_enemy_center(self):
        """시야 안의 전투 유닛만 포위 대상으로 삼는다."""
        enemies = getattr(self.bot, "enemy_units", None)
        if not enemies:
            return None
        workers = {UnitTypeId.SCV, UnitTypeId.PROBE, UnitTypeId.DRONE, UnitTypeId.MULE}
        combat_enemies = enemies.filter(
            lambda enemy: enemy.is_visible
            and enemy.can_attack
            and not enemy.is_structure
            and enemy.type_id not in workers
        )
        return combat_enemies.center if combat_enemies else None

    @property
    def is_flanking(self) -> bool:
        return self._flanking_active

    def get_status(self) -> Dict:
        return {
            "phase": self._phase,
            "groups": len(self._groups),
            "units_per_group": {k: len(v) for k, v in self._groups.items()},
            "active": self._flanking_active,
        }
