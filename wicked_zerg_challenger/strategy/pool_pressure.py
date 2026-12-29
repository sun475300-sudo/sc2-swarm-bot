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
    MIN_MINERS = 5
    ESCORT_START = 74

    def __init__(self, bot):
        self.bot = bot
        self.spawn = bot.enemy_start_locations[0]
        self.escorts = set()
        self.escort_sent = False
        self.attacking = False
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
        if b.enemy_race in {Race.Protoss, Race.Terran} and not pool_ready:
            return
        if (
            b.minerals >= 340
            and b.townhalls.amount < 3
            and not b.already_pending(Unit.HATCHERY)
        ):
            await b.expand_now()

    def _train_larvae(self, pool_ready):
        b = self.bot
        supply = b.supply_left
        pending_overlords = b.already_pending(Unit.OVERLORD)
        workers = b.supply_workers + b.already_pending(Unit.DRONE)
        for larva in b.larva:
            if b.minerals < 50:
                break
            if larva.tag in b.unit_tags_received_action or not larva.is_ready:
                continue
            if workers < self.WORKER_TARGET and supply >= 1:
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

    def _assign_workers(self):
        b = self.bot
        if (
            b.enemy_race == Race.Terran
            and not self.escort_sent
            and b.time >= self.ESCORT_START
        ):
            self.escort_sent = True
            limit = min(7, max(0, b.workers.amount - self.MIN_MINERS))
            free = [w for w in b.workers if w.tag not in b.unit_tags_received_action]
            free.sort(key=lambda worker: worker.distance_to(self.spawn))
            self.escorts = {worker.tag for worker in free[:limit]}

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

    def _advance(self):
        b = self.bot
        lings = b.units(Unit.ZERGLING)
        self.attacking = self.attacking or len(lings) >= 6 or b.time > 130
        army = [w for w in b.workers if w.tag in self.escorts]
        if self.attacking:
            army.extend(lings)
        if not army:
            return
        goal = self._target()
        for unit in army:
            if unit.tag in b.unit_tags_received_action:
                continue
            if unit.is_attacking:
                if unit.distance_to(goal) < 12:
                    continue
                order = unit.order_target
                if isinstance(order, Point2) and order.distance_to(goal) < 2:
                    continue
            unit.attack(goal)
