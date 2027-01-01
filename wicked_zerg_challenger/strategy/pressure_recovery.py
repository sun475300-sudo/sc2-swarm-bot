"""초반 압박이 막히면 광물 채취를 복구하고 바퀴 생산을 준비한다."""

from sc2.data import ActionResult, Race
from sc2.ids.ability_id import AbilityId
from sc2.ids.unit_typeid import UnitTypeId as Unit

from local_training.production.air_tech import (
    FirstMutalisk,
    lair_ready,
    spire_started,
    start_lair,
)
from local_training.production.expansion_manager import can_start_extractor


class PressureRecovery:
    MIN_MINERS = 7
    WORKER_TARGET = 19
    WORKERS = {Unit.DRONE, Unit.SCV, Unit.PROBE, Unit.MULE}

    def __init__(self, bot):
        self.bot = bot
        self.active = False
        self.spire_retry_until = 0
        self.first_muta = None
        self.spire_builder = None
        self.warren_builder = None
        self.blocked_warren_builder = None
        self._reset_budget()
        self.ling_swarm = False
        self.spine_ordered = False
        self.contact_losses = 0
        self.previous = set()
        self.exposed = set()
        self.progress = 0
        self.progress_at = 0
        self.army_score = 0
        self.last_army_kill_at = 0
        self.roach_pair_until = 0
        self.losses = 0

    def observe(self, earliest, wave, wait):
        b = self.bot
        lings = b.units(Unit.ZERGLING)
        fallen = self.previous - lings.tags
        self.previous = lings.tags
        score = b.state.score
        progress = score.killed_minerals_economy + score.killed_value_structures
        if progress > self.progress:
            self.progress = progress
            self.progress_at = b.time
            self.losses = 0
        else:
            self.losses += len(fallen)

        if b.enemy_race == Race.Zerg:
            self._observe_defenders(score.killed_minerals_army, wait)

        if not self.ling_swarm:
            self.ling_swarm = b.enemy_units(Unit.ZERGLING).visible.amount >= wave

        # 마지막 저글링이 쓰러지면 시야도 끊기므로 직전 관측에서 사거리를 확인한다.
        hit = fallen & self.exposed
        if hit:
            self.contact_losses += len(hit)
            # 건설 중인 부화장 파괴만으로도 경제 피해 점수가 올라간다.
            repelled = (
                self.ling_swarm
                and self.contact_losses >= wave // 2
                and score.killed_minerals_economy <= score.killed_value_structures
            )
            wiped = not lings and self.losses >= wave
            stalled = self._stalled(2 * wave, wait)
            if repelled or (b.time >= earliest and (wiped or stalled)):
                self.active = True
                return
        self.exposed = self._under_fire(lings)

    def _observe_defenders(self, army_score, wait):
        b = self.bot
        if army_score > self.army_score:
            self.army_score = army_score
            self.last_army_kill_at = b.time
        if b.enemy_units(Unit.ROACH).visible.amount >= 2:
            self.roach_pair_until = b.time + wait

    def _stalled(self, threshold, wait):
        b = self.bot
        if self.losses < threshold or b.time - self.progress_at < wait:
            return False
        if b.enemy_race != Race.Zerg or not self.progress:
            return True
        # 바퀴 두 기 중 한 기를 잡거나 시야를 잃어도 전환을 미루지 않는다.
        return b.time < self.roach_pair_until or b.time - self.last_army_kill_at >= wait

    def _under_fire(self, lings):
        defenders = [
            e
            for e in self.bot.enemy_units
            if e.is_visible and e.can_attack_ground and e.type_id not in self.WORKERS
        ]
        return {
            ling.tag
            for ling in lings
            if any(e.target_in_range(ling, bonus_distance=2) for e in defenders)
        }

    def _home_workers(self, escorts):
        b = self.bot
        return min(b.supply_workers, len(b.workers.tags - escorts))

    def _miners(self, escorts):
        b = self.bot
        gas_tags = b.structures(Unit.EXTRACTOR).tags
        return [
            w
            for w in b.workers
            if w.tag not in escorts
            and w.tag not in b.unit_tags_received_action
            and (w.is_idle or (w.is_gathering and w.order_target not in gas_tags))
        ]

    def assign_gas(self, escorts):
        b = self.bot
        gas = b.structures(Unit.EXTRACTOR).ready
        if not gas:
            return
        extractor = gas.first
        target = min(3, self._home_workers(escorts) - self.MIN_MINERS)
        assigned = max(
            extractor.assigned_harvesters,
            sum(w.order_target == extractor.tag for w in b.workers),
        )
        if assigned >= target:
            return
        miners = sorted(self._miners(escorts), key=extractor.distance_to)
        for worker in miners[: target - assigned]:
            worker.gather(extractor)

    async def prepare(self, home, escorts):
        """건설을 명령했거나 건설비를 모으는 동안만 애벌레 지출을 미룬다."""
        b = self.bot
        self._observe_warren_order()
        if self._home_workers(escorts) < self.MIN_MINERS + 3:
            return False
        miners = self._miners(escorts)
        if not miners:
            return False

        gas = b.structures(Unit.EXTRACTOR)
        if not gas and can_start_extractor(b, 0):
            geysers = [
                g
                for g in b.vespene_geyser
                if g.distance_to(home) < 10
                and not any(s.distance_to(g) < 1 for s in b.enemy_structures)
            ]
            if not geysers or not b.can_afford(Unit.EXTRACTOR):
                return False
            target = min(geysers, key=home.distance_to)
            return await b.build(
                Unit.EXTRACTOR,
                near=target,
                build_worker=min(miners, key=target.distance_to),
            )

        if b.structures(Unit.ROACHWARREN) or b.already_pending(Unit.ROACHWARREN):
            return False
        if not b.can_afford(Unit.ROACHWARREN):
            return True
        return await self._order_warren(home, escorts, miners)

    async def guard_minerals(self, home, escorts):
        b = self.bot
        # 첫 바퀴가 도착하기 직전의 저글링 역습만 대비한다.
        if (
            b.enemy_race != Race.Zerg
            or not self.ling_swarm
            or self.spine_ordered
            or b.time >= 208
            or not home.is_ready
            or b.supply_workers - len(b.workers.tags & escorts) < 13
            or not b.structures(Unit.ROACHWARREN)
            or b.structures(Unit.SPINECRAWLER)
            or b.already_pending(Unit.SPINECRAWLER)
        ):
            return False
        fields = b.mineral_field.closer_than(10, home)
        if not fields:
            return False
        minerals = fields.center
        if home.distance_to(minerals) < 1:
            return False
        near = home.position.towards(minerals, 3.4)
        builder = self._replacement_builder(home, near, escorts)
        if builder is None:
            return False
        if not b.can_afford(Unit.SPINECRAWLER):
            return True
        self.spine_ordered = await b.build(
            Unit.SPINECRAWLER,
            near=near,
            build_worker=builder,
            random_alternative=False,
            placement_step=1,
        )
        return self.spine_ordered

    def _observe_warren_order(self):
        b = self.bot
        if self.warren_builder is None and self.blocked_warren_builder is None:
            return
        if b.structures(Unit.ROACHWARREN):
            self.warren_builder = self.blocked_warren_builder = None
        elif self.warren_builder is not None and not b.already_pending(
            Unit.ROACHWARREN
        ):
            failed = self._release_unreachable(
                self.warren_builder, Unit.ROACHWARREN, AbilityId.ZERGBUILD_ROACHWARREN
            )
            if failed is not None:
                self.warren_builder = None
                self.blocked_warren_builder = failed

    async def _order_warren(self, home, escorts, miners):
        b = self.bot
        near = home.position.towards(b.game_info.map_center, 6)
        blocked = self.blocked_warren_builder
        if blocked is None:
            builder = min(miners, key=lambda w: w.distance_to(near))
        else:
            near = self._alternate_site(home, near)
            builder = self._replacement_builder(home, near, escorts | {blocked})
            if builder is None:
                return False
        ordered = await b.build(
            Unit.ROACHWARREN,
            near=near,
            build_worker=builder,
            random_alternative=False,
            placement_step=1,
        )
        if ordered:
            # 대체 경로도 막히면 일반 건설 예약 시간이 지난 뒤 다시 판단한다.
            self.blocked_warren_builder = None
            self.warren_builder = (b.time, builder.tag) if blocked is None else None
        return ordered

    def air_work_remaining(self):
        b = self.bot
        if self.first_muta is None:
            return False
        if b.structures(Unit.SPIRE):
            self.spire_retry_until = 0
            return self.first_muta.needed(b)
        return b.time < self.spire_retry_until and not spire_started(b)

    def _release_unreachable(self, order, structure, ability):
        b = self.bot
        if order is None:
            return None
        issued_at, worker = order
        reservations = getattr(b, "build_reservations", {})
        if reservations.get(structure) != issued_at:
            return None
        for error in getattr(b.state, "action_errors", ()):
            if (
                error.unit_tag == worker
                and error.ability_id == ability.value
                and error.result == ActionResult.CouldntReachTarget.value
            ):
                del reservations[structure]
                return worker
        return None

    @staticmethod
    def _alternate_site(home, near):
        x, y = near - home.position
        return home.position.offset((y, -x))

    def _replacement_builder(self, home, near, excluded):
        workers = (w for w in self._miners(excluded) if w.distance_to(home) < 13)
        return min(workers, key=near.distance_to, default=None)

    async def _order_spire(self, home, wait, escorts):
        b = self.bot
        near = home.position.towards(b.game_info.map_center, 5)
        builder = None
        retry = b.time < self.spire_retry_until
        if retry:
            # 실제 경로 실패만 예약을 풀고, 이동 경로 옆을 한 번 더 확인한다.
            blocked = self._release_unreachable(
                self.spire_builder, Unit.SPIRE, AbilityId.ZERGBUILD_SPIRE
            )
            self.spire_builder = None
            near = self._alternate_site(home, near)
            self.spire_retry_until = 0
            if blocked is not None:
                builder = self._replacement_builder(home, near, escorts | {blocked})
                if builder is None:
                    return False
        ordered = await b.build(
            Unit.SPIRE,
            near=near,
            build_worker=builder,
            random_alternative=False,
            placement_step=1,
        )
        if ordered:
            if not retry:
                self.spire_retry_until = b.time + wait
                self.spire_builder = next(
                    (
                        (b.time, action.unit.tag)
                        for action in getattr(b, "actions", ())
                        if action.ability == AbilityId.ZERGBUILD_SPIRE
                    ),
                    None,
                )
            self.first_muta = FirstMutalisk(b.time + 4 * wait)
        return ordered

    async def air_transition(self, home, protected, wait, escorts):
        """저그전의 첫 수비대가 갖춰지면 바퀴에 쓰던 가스로 대공 기술을 준비한다."""
        b = self.bot
        self.reserve_gas = False
        if not protected:
            self._reset_budget()
            return False
        if spire_started(b):
            return self._use_spire(wait)

        ready = lair_ready(b)
        morphing = (
            b.already_pending(Unit.LAIR)
            or b.structures(Unit.LAIR).exists
            or b.structures(Unit.HIVE).exists
        )
        if ready and b.can_afford(Unit.SPIRE):
            self._reset_budget()
            return await self._order_spire(home, wait, escorts)
        if not ready and not morphing:
            if not home.is_idle or home.tag in b.unit_tags_received_action:
                self._reset_budget()
                return False
            if b.can_afford(Unit.LAIR):
                self._reset_budget()
                return start_lair(b)

        goal = 200 if ready or morphing else 100
        return self._save_for_tech(goal, wait, morphing and not ready)

    def _use_spire(self, wait):
        b = self.bot
        order = self.first_muta
        if order is None or not order.needed(b):
            self._reset_budget()
            return False
        if order.ready(b):
            self._reset_budget()
            for larva in b.larva.ready:
                if larva.tag not in b.unit_tags_received_action:
                    if larva.train(Unit.MUTALISK) is not False:
                        self.first_muta = None
                        return True
                    break
            return False
        if not b.structures(Unit.SPIRE).ready:
            self.reserve_gas = b.vespene < 125
            return False
        return self._save_for_tech(100, wait, False)

    def _reset_budget(self):
        self.minerals_since = None
        self.gas_since = None
        self.reserve_gas = False

    def _save_for_tech(self, goal, wait, morphing):
        b = self.bot
        if not any(
            gas.assigned_harvesters >= 2 for gas in b.structures(Unit.EXTRACTOR).ready
        ):
            self._reset_budget()
            return False
        if self.gas_since is None:
            self.gas_since = b.time
        self.reserve_gas = b.time - self.gas_since < 3 * wait
        # 가스가 한 기 분량 넘게 부족하면 저글링과 대군주는 계속 생산한다.
        if b.vespene < goal - 25 or morphing:
            self.minerals_since = None
            return False
        if self.minerals_since is None:
            self.minerals_since = b.time
        self.reserve_gas &= b.time - self.minerals_since < wait
        return self.reserve_gas
