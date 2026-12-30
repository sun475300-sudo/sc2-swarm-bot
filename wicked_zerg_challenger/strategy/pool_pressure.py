"""내장 AI 대전에서 선택하는 12일벌 산란못 오프닝."""

from sc2.data import Race
from sc2.ids.ability_id import AbilityId
from sc2.ids.buff_id import BuffId
from sc2.ids.unit_typeid import UnitTypeId as Unit
from sc2.position import Point2


class PoolPressure:
    STEP = 12
    END_TIME = 540
    WORKER_TARGET = 12
    # 호위 출발 시각(초), 본진에 남길 최소 일벌레 수
    ESCORT_PLAN = {Race.Terran: (74, 5), Race.Zerg: (78, 7), Race.Protoss: (78, 7)}
    ESCORT_REBUILD_AT = 210
    WAVE_SIZE = 6
    MAX_WAIT = 32
    DEFENSE_GRACE = 2

    def __init__(self, bot):
        self.bot = bot
        self.spawn = bot.enemy_start_locations[0]
        self.escorts = set()
        self.unreplaced_escorts = 0
        self.stagger_replacements = False
        self.escort_sent = False
        self.attacking = False
        self.deployed = set()
        self.reserve_since = None
        self.base_health = {}
        self.escort_health = {}
        self.defend_until = {}
        self.spawn_cleared = False
        self.search_target = None
        self.search_index = 0
        self.search_until = 0.0
        self.last_inject = {}

    async def on_step(self) -> bool:
        """오프닝 중에는 생산과 진군을 함께 관리하고 이후 기존 관리자에게 넘긴다."""
        b = self.bot
        if not b.townhalls or b.time >= self.END_TIME:
            return False
        await self._produce()
        self._assign_workers()
        self._advance()
        return True

    def _train(self, producer, kind) -> bool:
        b = self.bot
        if producer.tag in b.unit_tags_received_action or not b.can_afford(kind):
            return False
        return producer.train(kind) is not False

    async def _produce(self):
        b = self.bot
        home = b.townhalls.first
        pools = b.structures(Unit.SPAWNINGPOOL)
        if not pools and not b.already_pending(Unit.SPAWNINGPOOL):
            if b.can_afford(Unit.SPAWNINGPOOL) and b.workers:
                await b.build(
                    Unit.SPAWNINGPOOL,
                    near=home.position.towards(b.game_info.map_center, 5),
                    placement_step=1,
                    random_alternative=False,
                )
            return

        pool_ready = bool(pools.ready)
        queens = b.units(Unit.QUEEN)
        self._inject(queens)
        if (
            pool_ready
            and b.time > 65
            and not queens
            and not b.already_pending(Unit.QUEEN)
            and home.is_idle
            and b.supply_left >= 2
        ):
            if not self._train(home, Unit.QUEEN):
                if b.units(Unit.ZERGLING).amount >= 6 and b.minerals < 150:
                    return

        self._train_larvae(pool_ready)
        if not pool_ready and b.enemy_race in {Race.Protoss, Race.Terran, Race.Zerg}:
            return
        if (
            b.minerals >= 340
            and b.townhalls.amount < 3
            and not b.already_pending(Unit.HATCHERY)
        ):
            await b.expand_now()

    def _worker_target(self) -> int:
        b = self.bot
        if self.escorts:
            fallen = self.escorts - b.workers.tags
            self.escorts.difference_update(fallen)
            self.unreplaced_escorts += len(fallen)
        if b.time < self.ESCORT_REBUILD_AT:
            return self.WORKER_TARGET - self.unreplaced_escorts
        if b.enemy_race != Race.Zerg or not self.unreplaced_escorts:
            return self.WORKER_TARGET

        # 완성된 일벌레만 호위 보충으로 계산해 이후 본진 손실을 즉시 복구한다.
        shortage = max(0, self.WORKER_TARGET - b.supply_workers)
        self.unreplaced_escorts = min(self.unreplaced_escorts, shortage)
        # 교전 중 시야가 끊겨도 이번 보충이 끝날 때까지 저글링 생산을 유지한다.
        if not self.unreplaced_escorts:
            self.stagger_replacements = False
        elif b.enemy_units(Unit.ROACH).visible.amount >= 2:
            self.stagger_replacements = True
        if self.stagger_replacements:
            immediate = self.WORKER_TARGET - self.unreplaced_escorts
            return max(immediate, b.supply_workers + 1)
        return self.WORKER_TARGET

    def _train_larvae(self, pool_ready):
        b = self.bot
        supply = b.supply_left
        pending_overlords = b.already_pending(Unit.OVERLORD)
        workers = b.supply_workers + b.already_pending(Unit.DRONE)
        worker_target = self._worker_target()
        for larva in b.larva:
            if b.minerals < 50:
                break
            if larva.tag in b.unit_tags_received_action or not larva.is_ready:
                continue
            if workers < worker_target and supply >= 1:
                if self._train(larva, Unit.DRONE):
                    workers += 1
                    supply -= 1
                continue
            need_supply = supply <= 2 or b.supply_cap <= 14
            if need_supply and not pending_overlords and b.supply_cap < 200:
                if b.minerals < 100:
                    break
                if self._train(larva, Unit.OVERLORD):
                    pending_overlords += 1
                continue
            if not pool_ready or supply < 1:
                break
            if self._train(larva, Unit.ZERGLING):
                supply -= 1

    def _inject(self, queens):
        b = self.bot
        for queen in queens:
            if not queen.is_idle or queen.energy < 25:
                continue
            bases = [
                base
                for base in b.townhalls.ready
                if not base.has_buff(BuffId.QUEENSPAWNLARVATIMER)
                and b.time - self.last_inject.get(base.tag, -20) > 2
            ]
            if bases:
                base = min(bases, key=queen.distance_to)
                if queen(AbilityId.EFFECT_INJECTLARVA, base) is not False:
                    self.last_inject[base.tag] = b.time

    def _select_escort(self):
        b = self.bot
        plan = self.ESCORT_PLAN.get(b.enemy_race)
        if plan is None:
            return
        start, miners = plan
        if b.time < start:
            return
        if b.enemy_race in {Race.Protoss, Race.Zerg}:
            if self.attacking or not b.structures(Unit.SPAWNINGPOOL).ready:
                return
        if b.enemy_race == Race.Protoss and self._base_threat() is not None:
            return

        self.escort_sent = True
        limit = max(0, min(self.WORKER_TARGET, b.workers.amount) - miners)
        free = [w for w in b.workers if w.tag not in b.unit_tags_received_action]
        free.sort(key=lambda worker: worker.distance_to(self.spawn))
        self.escorts = {worker.tag for worker in free[:limit]}

    def _assign_workers(self):
        b = self.bot
        if not self.escort_sent:
            self._select_escort()

        for worker in b.workers.idle:
            if (
                worker.tag not in self.escorts
                and worker.tag not in b.unit_tags_received_action
                and b.mineral_field
            ):
                worker.gather(b.mineral_field.closest_to(worker))

    def _target(self):
        b = self.bot
        structures = [
            s
            for s in b.enemy_structures
            if not s.is_flying
            and s.type_id not in {Unit.CREEPTUMORQUEEN, Unit.CREEPTUMORBURROWED}
        ]
        if structures:
            return min(structures, key=lambda s: s.distance_to(self.spawn)).position
        if not self.spawn_cleared and not b.is_visible(self.spawn):
            return self.spawn
        self.spawn_cleared = True
        if (
            self.search_target is None
            or b.is_visible(self.search_target)
            or b.time > self.search_until
        ):
            unseen = [p for p in b.expansion_locations_list if not b.is_visible(p)]
            if not unseen:
                self.search_target = None
                return self.spawn
            unseen.sort(key=lambda pos: pos.distance_to(self.spawn))
            self.search_target = unseen[self.search_index % len(unseen)]
            self.search_index += 1
            self.search_until = b.time + 17
        return self.search_target

    def _base_threat(self):
        b = self.bot
        # 적의 무기 재사용 시간은 보이지 않으므로 실제 피해를 기지별로 확인한다.
        damaged = []
        for base in b.townhalls:
            if base.health < self.base_health.get(base.tag, base.health):
                self.defend_until[base.tag] = b.time + self.DEFENSE_GRACE
            self.base_health[base.tag] = base.health
            if b.time < self.defend_until.get(base.tag, 0):
                damaged.append(base)
        if not damaged:
            return None
        for enemy in b.enemy_units:
            if (
                enemy.is_visible
                and not enemy.is_flying
                and enemy.can_attack_ground
                and any(enemy.target_in_range(base) for base in damaged)
            ):
                return enemy
        return None

    @staticmethod
    def _near_order(order, goal):
        return isinstance(order, Point2) and order.distance_to(goal) < 2

    def _send_reserves(self, waiting):
        threat = self._base_threat()
        if not waiting:
            self.reserve_since = None
            return

        b = self.bot
        if threat is not None:
            for ling in waiting:
                if ling.is_attacking and (
                    ling.order_target == threat.tag
                    or self._near_order(ling.order_target, threat.position)
                ):
                    continue
                ling.attack(threat.position)
            return

        if self.reserve_since is None:
            self.reserve_since = b.time
        expired = (
            b.time - self.reserve_since >= self.MAX_WAIT
            if self.attacking
            else b.time > 130
        )
        if len(waiting) >= self.WAVE_SIZE or expired or self.spawn_cleared:
            self.deployed.update(ling.tag for ling in waiting)
            self.attacking = True
            self.reserve_since = None

    def _attackers(self):
        b = self.bot
        lings = b.units(Unit.ZERGLING)
        if b.enemy_race != Race.Protoss:
            self.attacking = (
                self.attacking or len(lings) >= self.WAVE_SIZE or b.time > 130
            )
            return lings if self.attacking else []

        # 이미 전진 중인 부대와 새로 태어난 증원 병력은 따로 센다.
        self.deployed.intersection_update(lings.tags)
        waiting = [
            ling
            for ling in lings
            if ling.tag not in self.deployed
            and ling.tag not in b.unit_tags_received_action
        ]
        self._send_reserves(waiting)
        return [ling for ling in lings if ling.tag in self.deployed]

    def _escort_threat(self, workers):
        b = self.bot
        if b.enemy_race != Race.Zerg or not workers:
            return None
        hit = [w for w in workers if w.health < self.escort_health.get(w.tag, w.health)]
        self.escort_health = {w.tag: w.health for w in workers}
        if not hit:
            return None
        for enemy in b.enemy_units(Unit.ZERGLING):
            if enemy.is_visible and any(enemy.target_in_range(w) for w in hit):
                return enemy
        return None

    def _advance(self):
        b = self.bot
        army = [w for w in b.workers if w.tag in self.escorts]
        threat = self._escort_threat(army)
        unfinished = (
            b.enemy_structures(Unit.HATCHERY).not_ready.tags if threat else set()
        )
        army.extend(self._attackers())
        if not army:
            return
        goal = self._target()
        for unit in army:
            if unit.tag in b.unit_tags_received_action:
                continue
            if unit.is_attacking:
                if (
                    threat
                    and unit.type_id == Unit.ZERGLING
                    and unit.order_target in unfinished
                ):
                    unit.attack(threat)
                    continue
                if unit.distance_to(goal) < 12:
                    continue
                if self._near_order(unit.order_target, goal):
                    continue
            unit.attack(goal)
