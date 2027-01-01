# -*- coding: utf-8 -*-
"""
Production Controller - 통합 생산 관리 시스템

Dynamic Authority 기반 생산 관리:
- Blackboard의 생산 요청 큐를 우선순위에 따라 처리
- 권한 모드에 따라 애벌레 할당 우선순위 조정
- 중복 생산 방지 및 자원 최적화

아키텍처 개선:
- 여러 시스템의 생산 요청을 중앙에서 조율
- 충돌 제거 및 일관된 생산 우선순위 보장

참고: LOGIC_IMPROVEMENT_REPORT.md - Section 3 (Dynamic Authority)
"""

from math import ceil
from typing import Any, Dict, Optional

from local_training.production.counter_units import should_prioritize_tank_roach
from utils.logger import get_logger

try:
    from sc2.bot_ai import BotAI
    from sc2.ids.unit_typeid import UnitTypeId
except ImportError:
    BotAI = None
    UnitTypeId = None

try:
    from blackboard import AuthorityMode
    from blackboard import Blackboard as GameStateBlackboard
except ImportError:
    GameStateBlackboard = None
    AuthorityMode = None


class ProductionController:
    """
    통합 생산 컨트롤러

    책임:
    1. Blackboard 생산 요청 큐 처리
    2. Dynamic Authority 기반 우선순위 적용
    3. 애벌레 할당 및 생산 실행
    4. 중복 생산 방지
    5. 자원 효율 최적화
    """

    def __init__(self, bot: BotAI, blackboard: Optional[GameStateBlackboard] = None):
        self.bot = bot
        self.blackboard = blackboard
        self.logger = get_logger("ProductionController")

        # 생산 통계
        self.units_produced: Dict[Any, int] = {}
        self.production_failures: int = 0
        self.max_produced_per_frame = 0  # 프레임당 최대 생산 기록
        self._used_producers = set()
        self.first_muta = None
        self._overlords_ordered = 0
        self._reserved_supply = 0

    def request_unit(
        self,
        unit_type: Any,
        count: int = 1,
        requester: str = "External",
        priority: int = 2,
    ) -> bool:
        """
        Public method for external systems to request unit production.

        Args:
            unit_type: UnitTypeId to produce
            count: How many to produce
            requester: Name of the requesting system
            priority: 0=URGENT, 1=HIGH, 2=NORMAL

        Returns:
            True if request was registered
        """
        if count <= 0 or priority not in range(4):
            return False
        if self.blackboard and hasattr(self.blackboard, "request_production"):
            accepted = self.blackboard.request_production(
                unit_type=unit_type,
                count=count,
                requester=requester,
                priority=priority,
            )
            return accepted is not False
        return False

    async def execute(self, iteration: int) -> None:
        """생산 로직 실행"""
        if not self.bot or not self.blackboard:
            return

        self._used_producers.clear()
        self._overlords_ordered = 0
        self._reserved_supply = 0

        # 1. Authority 모드 자동 조정
        self.blackboard.auto_adjust_authority()

        opening = getattr(self.bot, "atlas_opening", None)
        if opening and opening.active is True:
            try:
                if self.blackboard.production_queue[0] and not opening.should_exit():
                    await self._process_production_queue(urgent_only=True)
                    if self._used_producers:
                        return
                await opening.execute(self)
            except Exception:
                opening.active = False
                self.logger.exception(
                    "Atlas opening stopped, resuming standard production"
                )
            if opening.active:
                return

        if self.first_muta is not None:
            self.first_muta.handoff(self)
            if self.bot.time >= self.first_muta.deadline:
                self.first_muta = None

        # 2. 생산 요청 처리
        await self._process_production_queue()

        # 3. Overlord 자동 생산 (보급 차단 방지)
        await self.produce_overlords()

        # 4. * Phase 13: 비율 기반 군대 자동 생산 *
        if iteration % 4 == 0:  # 4프레임마다
            await self._auto_produce_army_by_ratio()

        # 5. * Phase 19: 미네랄 뱅킹 소비 - 1500+ 시 저글링 스팸 *
        if iteration % 8 == 0:
            await self._consume_mineral_bank()

    def _production_limit(self) -> Optional[int]:
        from game_config import GameConfig

        if GameConfig.PRODUCTION_UNLIMITED_REMAX:
            return None
        if self.bot.minerals > 1500 or self.bot.vespene > 1000:
            return GameConfig.PRODUCTION_MAX_PER_FRAME_EMERGENCY
        return GameConfig.PRODUCTION_MAX_PER_FRAME_DEFAULT

    def _available_producers(self, unit_type):
        if unit_type == UnitTypeId.QUEEN:
            producers = self.bot.townhalls.ready.idle
        elif unit_type == UnitTypeId.OVERSEER:
            producers = self.bot.units(UnitTypeId.OVERLORD).ready.idle
        else:
            producers = self.bot.larva
        issued = getattr(self.bot, "unit_tags_received_action", ())
        return [
            unit
            for unit in producers
            if unit.tag not in self._used_producers and unit.tag not in issued
        ]

    def _tech_ready(self, unit_type) -> bool:
        check = getattr(self.bot, "tech_requirement_progress", None)
        progress = check(unit_type) if check else 1
        return not isinstance(progress, (int, float)) or progress >= 1

    def train_available(self, unit_type) -> bool:
        if not self._tech_ready(unit_type):
            return False
        return bool(self._train(self._available_producers(unit_type), unit_type, 1))

    async def _process_production_queue(self, urgent_only=False) -> None:
        if not self.blackboard:
            return

        limit = self._production_limit()
        processed = 0
        waiting = []
        # 같은 프레임에 보류한 요청을 다시 꺼내지 않는다.
        while limit is None or processed < limit:
            if urgent_only and not self.blackboard.production_queue[0]:
                break
            request = self.blackboard.get_next_production(include_priority=True)
            if not request:
                break
            unit_type, count, requester, *priority = request
            if not priority:
                priority = [self.blackboard.get_authority_priority(requester)]
            if (
                not urgent_only
                and self._should_reserve_third_base_minerals()
                and not self._can_spend_during_third_base_reserve(unit_type, requester)
            ):
                waiting.append((unit_type, count, requester, *priority))
                continue

            producers = self._available_producers(unit_type)
            if not producers or not self._tech_ready(unit_type):
                waiting.append((unit_type, count, requester, *priority))
                continue

            if (
                not urgent_only
                and unit_type == UnitTypeId.ZERGLING
                and should_prioritize_tank_roach(self.bot, self._free_supply)
            ):
                waiting.append((unit_type, count, requester, *priority))
                processed += self._train(producers, UnitTypeId.ROACH, 1)
                break

            if unit_type == UnitTypeId.OVERLORD:
                if self.bot.supply_cap >= 200:
                    continue
                count = max(0, count - self._overlords_ordered)
                if not count:
                    continue

            batch = count if limit is None else min(count, limit - processed)
            produced = self._train(producers, unit_type, batch)
            processed += produced
            if produced < count:
                waiting.append((unit_type, count - produced, requester, *priority))
                # 생산 가능한 고우선 요청의 자원을 보전한다.
                if produced < min(batch, len(producers)):
                    break

        for request in waiting:
            self.blackboard.request_production(*request)
        self.max_produced_per_frame = max(self.max_produced_per_frame, processed)

    @property
    def _free_supply(self) -> float:
        # burnysc2의 train은 자원만 차감하므로 이번 프레임에 주문한 보급도 반영한다.
        return self.bot.supply_left - self._reserved_supply

    def _train(self, producers, unit_type, count: int) -> int:
        if not producers or count <= 0:
            return 0
        supply_cost = max(0, self.bot.calculate_supply_cost(unit_type))
        produced = 0
        for producer in producers:
            if produced >= count or (supply_cost and supply_cost > self._free_supply):
                break
            if not self.bot.can_afford(unit_type):
                break
            try:
                action = producer.train(unit_type)
                # burnysc2는 기본 모드에서 train 호출과 동시에 명령을 등록한다.
                accepted = (
                    action
                    if isinstance(action, bool)
                    else self.bot.do(action, subtract_cost=True)
                )
                if accepted is False:
                    self.production_failures += 1
                    continue
            except (AttributeError, TypeError, ValueError, RuntimeError) as exc:
                self.production_failures += 1
                self.logger.warning(f"Production failed for {unit_type}: {exc}")
                continue
            self._used_producers.add(producer.tag)
            self._reserved_supply += supply_cost
            produced += 1
        if produced:
            self.units_produced[unit_type] = (
                self.units_produced.get(unit_type, 0) + produced
            )
            if unit_type == UnitTypeId.OVERLORD:
                self._overlords_ordered += produced
        return produced

    def _should_reserve_third_base_minerals(self) -> bool:
        """Hold non-essential production while saving the third Hatchery."""
        if UnitTypeId is None:
            return False
        if (
            self.blackboard
            and self.blackboard.authority_mode == AuthorityMode.EMERGENCY
        ):
            return False

        try:
            game_time = float(getattr(self.bot, "time", 0.0) or 0.0)
        except (TypeError, ValueError):
            return False
        if game_time < 145.0:
            return False

        ready_bases = self._ready_base_count()
        pending_hatch = self._pending_hatchery_count()

        if ready_bases >= 3:
            if game_time >= 360.0 and ready_bases < 4 and pending_hatch == 0:
                return not self._has_active_base_threat()
            return False
        if ready_bases < 2:
            return pending_hatch > 0 and not self._has_active_base_threat()
        if pending_hatch > 0:
            return False

        return not self._has_active_base_threat()

    def _can_spend_during_third_base_reserve(
        self, unit_type: Any, requester: str
    ) -> bool:
        """Allow supply safety and a small defensive floor during third reserve."""
        if unit_type == UnitTypeId.OVERLORD:
            return True
        if unit_type in (UnitTypeId.ZERGLING, UnitTypeId.ROACH):
            return self._needs_minimum_defense_before_third()
        return False

    def _needs_minimum_defense_before_third(self) -> bool:
        try:
            game_time = float(getattr(self.bot, "time", 0.0) or 0.0)
        except (TypeError, ValueError):
            return False

        zerglings = self._unit_count(UnitTypeId.ZERGLING)
        roaches = self._unit_count(UnitTypeId.ROACH)
        army_floor_score = zerglings + roaches * 2
        supply_army = getattr(self.bot, "supply_army", None)
        if isinstance(supply_army, (int, float)):
            army_floor_score = max(army_floor_score, int(supply_army))

        if game_time >= 300.0:
            return army_floor_score < 12
        if game_time >= 210.0:
            return army_floor_score < 8
        return False

    def _unit_count(self, unit_type: Any) -> int:
        units = getattr(self.bot, "units", None)
        if units is None:
            return 0

        try:
            matching = units(unit_type)
        except Exception:
            return 0

        amount = getattr(matching, "amount", None)
        if isinstance(amount, (int, float)):
            return int(amount)

        try:
            return len(list(matching))
        except TypeError:
            return 0

    def _ready_base_count(self) -> int:
        townhalls = getattr(self.bot, "townhalls", None)
        if not townhalls:
            return 0

        ready = getattr(townhalls, "ready", None)
        for source in (ready, townhalls):
            if not source:
                continue
            amount = getattr(source, "amount", None)
            if isinstance(amount, (int, float)):
                return int(amount)
            if amount is not None:
                continue
            try:
                return len(list(source))
            except TypeError:
                pass

        return 1

    def _pending_hatchery_count(self) -> int:
        already_pending = getattr(self.bot, "already_pending", lambda unit_type: 0)
        try:
            return int(already_pending(UnitTypeId.HATCHERY) or 0)
        except (TypeError, ValueError):
            return 0

    def _has_active_base_threat(self, min_enemies: int = 4) -> bool:
        enemy_units = getattr(self.bot, "enemy_units", None)
        townhalls = getattr(self.bot, "townhalls", None)
        if enemy_units is None or townhalls is None:
            return False

        try:
            bases = list(townhalls)
        except TypeError:
            first_base = getattr(townhalls, "first", None)
            bases = [first_base] if first_base else []

        for base in bases:
            if not base:
                continue
            try:
                nearby = enemy_units.closer_than(12, base)
            except Exception:
                continue

            raw_amount = getattr(nearby, "amount", None)
            if raw_amount is None:
                try:
                    raw_amount = len(nearby)
                except TypeError:
                    raw_amount = 0
            try:
                amount = int(raw_amount or 0)
            except (TypeError, ValueError):
                amount = 0
            if amount >= min_enemies:
                return True

        return False

    async def produce_overlords(self) -> None:
        """
        Overlord 자동 생산 (보급 차단 방지)

        Authority 모드와 무관하게 항상 실행
        (보급 차단은 게임 진행을 완전히 멈추므로 최우선)
        """
        supply_left = self._free_supply
        supply_cap = self.bot.supply_cap

        # 보급 200 도달 시 중단
        if supply_cap >= 200:
            return

        # * Phase 23: 서플라이 블록 완전 제거 - 선행 생산 *
        supply_used = supply_cap - supply_left

        # 동적 버퍼: 서플라이 사용량에 비례
        if supply_used < 30:
            buffer = 4  # 초반: 4 여유
        elif supply_used < 80:
            buffer = 6  # 중반: 6 여유
        elif supply_used < 150:
            buffer = 8  # 후반: 8 여유
        else:
            buffer = 10  # 200 근접: 10 여유

        should_build = supply_left < buffer

        if not should_build:
            return

        # 이미 생산 중인 오버로드 수 대비 필요량 계산
        pending_overlords = self.bot.already_pending(UnitTypeId.OVERLORD)
        needed = ceil((buffer - supply_left) / 8)
        if pending_overlords + self._overlords_ordered >= needed:
            return

        self._train(
            self._available_producers(UnitTypeId.OVERLORD), UnitTypeId.OVERLORD, 1
        )

    # ========== * Phase 13: 비율 기반 군대 자동 생산 * ==========

    async def _auto_produce_army_by_ratio(self) -> None:
        """
        StrategyManager의 유닛 비율을 기반으로 군대 자동 생산.

        빌드오더 종료 후(5분+), 라바가 있고 자원이 있으면
        현재 비율에 맞춰 부족한 유닛을 자동 생산합니다.
        """
        # * Phase 25: Blackboard 기반 전환 (빌드오더 완료 전이면 대기)
        bo_complete = True  # 기본값: 빌드오더 없으면 항상 생산
        if self.blackboard:
            bo_complete = getattr(
                self.blackboard, "build_order_complete", self.bot.time >= 300
            )
        if not bo_complete:
            return
        if self._should_reserve_third_base_minerals():
            return

        # 라바 확인
        larvae = self.bot.larva
        if not larvae or len(larvae) < 1:
            return

        # 서플라이 여유 확인
        if self._free_supply < 2:
            return

        # Blackboard에서 unit_ratios 가져오기
        ratios = self.blackboard.get("unit_ratios", None) if self.blackboard else None

        # Strategy Manager에서도 시도
        if not ratios:
            strategy = getattr(self.bot, "strategy_manager", None)
            if strategy and hasattr(strategy, "get_unit_ratios"):
                ratios = strategy.get_unit_ratios()

        if not ratios:
            return

        # 유닛 타입 매핑
        unit_type_map = {
            "zergling": UnitTypeId.ZERGLING,
            "roach": UnitTypeId.ROACH,
            "hydralisk": UnitTypeId.HYDRALISK,
            "mutalisk": UnitTypeId.MUTALISK,
            "baneling": UnitTypeId.BANELING,
            "ravager": UnitTypeId.RAVAGER,
            "corruptor": UnitTypeId.CORRUPTOR,
            "lurker": UnitTypeId.LURKERMP,
            "infestor": UnitTypeId.INFESTOR,
            "ultralisk": UnitTypeId.ULTRALISK,
            "broodlord": UnitTypeId.BROODLORD,
            "viper": UnitTypeId.VIPER,
        }

        # 건물 요구사항 매핑
        # * Phase 37: GREATERSPIRE 추가 (SPIRE -> GREATERSPIRE 변이 후 뮤탈/코럽터 생산 불가 수정)
        # * Phase 37: VIPER -> HIVE 요구사항 추가 (이전: 없어서 Hive 없이 생산 시도)
        tech_requirements = {
            UnitTypeId.ROACH: UnitTypeId.ROACHWARREN,
            UnitTypeId.HYDRALISK: UnitTypeId.HYDRALISKDEN,
            UnitTypeId.MUTALISK: UnitTypeId.SPIRE,  # GREATERSPIRE도 허용 (아래 별도 체크)
            UnitTypeId.CORRUPTOR: UnitTypeId.SPIRE,  # GREATERSPIRE도 허용 (아래 별도 체크)
            UnitTypeId.INFESTOR: UnitTypeId.INFESTATIONPIT,
            UnitTypeId.ULTRALISK: UnitTypeId.ULTRALISKCAVERN,
            UnitTypeId.VIPER: UnitTypeId.HIVE,  # * Phase 37: Viper requires Hive
        }

        # 현재 유닛 수 계산
        total_army = 0
        current_counts = {}
        for name, uid in unit_type_map.items():
            try:
                count = self.bot.units(uid).amount
                current_counts[name] = count
                total_army += count
            except Exception:
                current_counts[name] = 0

        if total_army < 1:
            total_army = 1  # 0으로 나누기 방지

        # 가장 부족한 유닛 찾기
        max_deficit = -1.0
        best_unit = None
        best_uid = None

        for name, target_ratio in ratios.items():
            if name not in unit_type_map or target_ratio <= 0:
                continue

            uid = unit_type_map[name]
            current_ratio = current_counts.get(name, 0) / total_army

            deficit = target_ratio - current_ratio

            # 테크 건물 확인
            if uid in tech_requirements:
                req_building = tech_requirements[uid]
                has_building = self.bot.structures(req_building).ready.exists
                # * Phase 37: SPIRE 요구 유닛은 GREATERSPIRE도 허용 (변이 후 생산 차단 수정)
                if not has_building and req_building == UnitTypeId.SPIRE:
                    has_building = self.bot.structures(
                        UnitTypeId.GREATERSPIRE
                    ).ready.exists
                if not has_building:
                    continue

            # 바네링/럴커는 변이 유닛이라 라바에서 직접 생산 불가
            if uid in (
                UnitTypeId.BANELING,
                UnitTypeId.LURKERMP,
                UnitTypeId.BROODLORD,
                UnitTypeId.RAVAGER,
            ):
                continue  # 이들은 별도 변이 로직이 필요

            if deficit > max_deficit:
                max_deficit = deficit
                best_unit = name
                best_uid = uid

        if best_uid and max_deficit > -0.05 and self._tech_ready(best_uid):
            self._train(self._available_producers(best_uid), best_uid, 1)

    async def _consume_mineral_bank(self):
        """
        * Phase 19: 미네랄 뱅킹 소비 *

        미네랄 1500+ 누적 시:
        - 저글링 스팸 (라바 있는 만큼)
        - 추가 스파인 크롤러 건설 (전방)
        - 추가 확장 시도
        미네랄 800+ & 가스 200+ 시:
        - 울트라리스크/히드라 등 고비용 유닛 우선
        """
        minerals = getattr(self.bot, "minerals", 0)
        if minerals < 1000:
            return
        if self._should_reserve_third_base_minerals():
            return

        if minerals >= 1500 and self._free_supply >= 2:
            if self.bot.structures(UnitTypeId.SPAWNINGPOOL).ready.exists:
                self._train(
                    self._available_producers(UnitTypeId.ZERGLING),
                    UnitTypeId.ZERGLING,
                    5,
                )
        elif self.bot.vespene >= 200 and self._free_supply >= 6:
            if self.bot.structures(UnitTypeId.ULTRALISKCAVERN).ready.exists:
                self._train(
                    self._available_producers(UnitTypeId.ULTRALISK),
                    UnitTypeId.ULTRALISK,
                    1,
                )

    # ========== 상태 조회 ==========

    def get_production_stats(self) -> dict:
        """생산 통계 반환"""
        return {
            "authority_mode": (
                self.blackboard.authority_mode.value if self.blackboard else "unknown"
            ),
            "units_produced": {str(k): v for k, v in self.units_produced.items()},
            "production_failures": self.production_failures,
            "queue_size": (
                sum(len(q) for q in self.blackboard.production_queue.values())
                if self.blackboard
                else 0
            ),
        }
