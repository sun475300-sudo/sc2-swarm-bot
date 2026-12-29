"""
Multi-Prong Attack Coordinator - 다방향 동시 공격 시스템

적의 병력을 분산시키고 멀티태스킹을 강요합니다:
- Main Army: 정면 압박
- Mutalisk: 미네랄 라인 견제
- Zergling: 확장 타격
- Nydus/Drop: 후방 교란

Features:
- 3방향 이상 동시 공격
- 타겟 우선순위 자동 할당
- 공격 타이밍 동기화
- 실시간 위협 레벨 평가
"""

from typing import Dict, Optional, Set

from unit_authority_manager import can_join_combat
from utils.logger import get_logger

try:
    from sc2.bot_ai import BotAI
    from sc2.ids.unit_typeid import UnitTypeId
    from sc2.position import Point2
except ImportError:

    class BotAI:
        pass

    class UnitTypeId:
        ZERGLING = "ZERGLING"
        ROACH = "ROACH"
        MUTALISK = "MUTALISK"

    Point2 = tuple


GROUND_BASES = {
    "HATCHERY",
    "LAIR",
    "HIVE",
    "COMMANDCENTER",
    "ORBITALCOMMAND",
    "PLANETARYFORTRESS",
    "NEXUS",
}


class MultiProngCoordinator:
    """다방향 동시 공격 조율"""

    def __init__(self, bot: BotAI):
        self.bot = bot
        self.logger = get_logger("MultiProng")

        # Attack prongs
        self.prong_assignments: Dict[str, Set[int]] = {
            "main_army": set(),
            "mutalisk_harass": set(),
            "zergling_runby": set(),
            "drop_squad": set(),
        }

        # Target assignments
        self.prong_targets: Dict[str, Optional[Point2]] = {
            "main_army": None,
            "mutalisk_harass": None,
            "zergling_runby": None,
            "drop_squad": None,
        }

        # Attack state
        self.attack_active = False
        self.attack_start_time = 0

    async def on_step(self, iteration: int):
        if iteration % 44 != 0:
            return
        try:
            if not self._plan_multi_prong_attack():
                self._clear_attack()
                return
            if not self.attack_active:
                self.attack_start_time = self.bot.time
                self.logger.info(
                    f"[{int(self.bot.time)}s] MULTI-PRONG ATTACK INITIATED"
                )
            self.attack_active = True
            await self._execute_multi_prong()
        except Exception:
            self._clear_attack()
            self.logger.exception("Multi-prong attack failed")

    def _clear_attack(self):
        self.attack_active = False
        self.attack_start_time = 0
        for name, tags in self.prong_assignments.items():
            tags.clear()
            self.prong_targets[name] = None

    def _plan_multi_prong_attack(self) -> bool:
        harassment = getattr(self.bot, "harassment_coord", None)
        if getattr(harassment, "zergling_runby_active", False):
            return False

        board = getattr(self.bot, "blackboard", None)
        defenders = board.get("defense_unit_tags", set()) if board else set()

        def available_tags(unit_type):
            return [
                unit.tag
                for unit in self.bot.units(unit_type)
                if unit.tag not in defenders and can_join_combat(self.bot, unit.tag)
            ]

        mutalisks = available_tags(UnitTypeId.MUTALISK)
        if len(mutalisks) < 4:
            return False
        zerglings = available_tags(UnitTypeId.ZERGLING)
        roaches = available_tags(UnitTypeId.ROACH)
        if len(zerglings) * 0.5 + len(roaches) * 2 < 20:
            return False
        if not self._assign_targets_to_prongs():
            return False
        self._assign_units_to_prongs(zerglings, roaches, mutalisks)
        return True

    def _assign_units_to_prongs(self, zerglings, roaches, mutalisks):
        """매번 살아 있는 병력으로 공격조를 새로 편성해 중복 명령을 막는다."""
        zerglings = sorted(zerglings)
        split = int(len(zerglings) * 0.7)
        if self.prong_targets["zergling_runby"] is None:
            split = len(zerglings)
        self.prong_assignments["main_army"] = set(zerglings[:split]).union(roaches)
        self.prong_assignments["zergling_runby"] = set(zerglings[split:])
        self.prong_assignments["mutalisk_harass"] = set(mutalisks)

    def _assign_targets_to_prongs(self) -> bool:
        bases = [
            structure.position
            for structure in getattr(self.bot, "enemy_structures", ())
            if structure.type_id.name in GROUND_BASES
        ]
        if not bases:
            return False
        starts = getattr(self.bot, "enemy_start_locations", ())
        if len(starts) == 1:
            bases.sort(key=lambda pos: (pos.distance_to(starts[0]), pos))
        else:
            bases.sort()
        self.prong_targets["main_army"] = bases[0]
        self.prong_targets["mutalisk_harass"] = bases[0]
        self.prong_targets["zergling_runby"] = bases[1] if len(bases) > 1 else None
        return True

    async def _execute_multi_prong(self):
        """다방향 공격 실행"""
        units_by_tag = {unit.tag: unit for unit in self.bot.units}
        for prong_name, unit_tags in self.prong_assignments.items():
            target = self.prong_targets.get(prong_name)
            if target is None:
                continue
            for tag in unit_tags:
                unit = units_by_tag.get(tag)
                if unit is None or not can_join_combat(self.bot, tag):
                    continue
                action = unit.attack(target)
                if not isinstance(action, bool):
                    self.bot.do(action)
