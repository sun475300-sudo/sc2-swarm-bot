"""초반 공격을 뒷받침하고 이어받는 경제: 일벌레 배치, 여왕, 가스, 바퀴, 확장."""

from dataclasses import dataclass

from sc2.ids.ability_id import AbilityId
from sc2.ids.unit_typeid import UnitTypeId as Unit

from strategy.rush_army import IGNORED, power


@dataclass
class Plan:
    """한 스텝의 생산에 쓰는 남은 자원과, 생산 중인 것까지 센 수."""

    minerals: int
    gas: int
    supply: int
    drones: float
    roaches: float
    queens: float
    bases: float
    danger: bool
    # 여왕이나 건물을 위해 애벌레가 쓰지 않고 남기는 광물
    reserved: int = 0


def _tier(count, limits, last):
    """(한도, 값) 가운데 count보다 큰 첫 한도의 값을 고른다."""
    return next((value for limit, value in limits if count < limit), last)


class RushGrowth:
    QUEEN_DRONES = 8

    def __init__(self, bot):
        self.bot = bot
        self.last = {}
        # 공격이 끝났을 때 일벌레가 충분했는지에 따라 기술 건물 시점이 달라진다.
        self.rich = None

    def _due(self, job, pause) -> bool:
        """같은 명령은 정한 시간(초)이 지난 뒤에만 다시 내린다."""
        now = self.bot.time
        if now - self.last.get(job, -99) < pause:
            return False
        self.last[job] = now
        return True

    async def _build(self, kind, near, **options) -> None:
        # bot.build는 관리자끼리 겹치지 않도록 같은 건물을 30초 동안 막는다.
        # 여기서는 혼자 명령하며 실패한 건설을 바로 다시 시도해야 하므로 원래 메서드를 쓴다.
        b = self.bot
        await type(b).build(b, kind, near=near, placement_step=1, **options)

    def pool_missing(self) -> bool:
        b = self.bot
        return not b.structures(Unit.SPAWNINGPOOL) and not b.already_pending(
            Unit.SPAWNINGPOOL
        )

    async def build_pool(self, home) -> None:
        if self._due("pool", 2):
            center = self.bot.game_info.map_center
            await self._build(Unit.SPAWNINGPOOL, home.position.towards(center, 6))

    async def _expand(self) -> None:
        site = await self.bot.get_next_expansion()
        if site:
            await self._build(
                Unit.HATCHERY, site, max_distance=10, random_alternative=False
            )

    def total(self, kind) -> float:
        return self.bot.units(kind).amount + self.bot.already_pending(kind)

    async def produce(self, home, squad) -> None:
        """공격대(squad)를 뺀 일벌레로 일벌레, 바퀴 8기, 여왕, 확장 순으로 키운다."""
        b = self.bot
        pool = b.structures(Unit.SPAWNINGPOOL)
        warren = b.structures(Unit.ROACHWARREN)
        miners = b.workers.tags_not_in(squad)
        plan = Plan(
            minerals=b.minerals,
            gas=b.vespene,
            supply=b.supply_left,
            drones=miners.amount + b.already_pending(Unit.DRONE),
            roaches=self.total(Unit.ROACH),
            queens=self.total(Unit.QUEEN),
            bases=b.townhalls.ready.amount + b.already_pending(Unit.HATCHERY),
            danger=self._in_danger(home),
        )
        if self.rich is None:
            self.rich = plan.drones >= 11
        tech_drones = 14 if self.rich else 10

        if self.pool_missing() and plan.minerals >= 200:
            await self.build_pool(home)
        if pool.ready:
            self._first_queen(plan)
            if (
                not warren
                and not b.already_pending(Unit.ROACHWARREN)
                and plan.drones >= tech_drones
            ):
                await self._build_warren(home, plan)
        self._build_gas(miners, tech_drones, plan)
        if warren.ready and plan.roaches >= 6:
            await self._widen(plan)
        self._train_larvae(pool, warren, plan)

    def _in_danger(self, home) -> bool:
        b = self.bot
        attack = sum(
            power(e)
            for e in b.enemy_units
            if e.type_id not in IGNORED
            and any(e.distance_to(base) < 25 for base in b.townhalls)
        )
        guards = b.units.of_type({Unit.ROACH, Unit.QUEEN, Unit.ZERGLING})
        defence = sum(power(u) for u in guards if u.distance_to(home) < 40)
        return attack > 0.5 + 0.9 * defence

    def _train_queen(self, plan) -> None:
        self.bot.townhalls.ready.idle[0].train(Unit.QUEEN)
        plan.minerals -= 150
        plan.supply -= 2

    def _first_queen(self, plan) -> None:
        if (
            not self.rich
            or plan.queens >= 1
            or plan.drones < self.QUEEN_DRONES
            or not self.bot.townhalls.ready.idle
        ):
            return
        if plan.minerals >= 150 and plan.supply >= 2:
            self._train_queen(plan)
            plan.queens += 1
        else:
            plan.reserved = 150

    async def _build_warren(self, home, plan) -> None:
        plan.reserved += 150
        if plan.minerals >= 150 and self._due("warren", 2):
            center = self.bot.game_info.map_center
            await self._build(Unit.ROACHWARREN, home.position.towards(center, 8))
            plan.minerals -= 150

    def _build_gas(self, miners, tech_drones, plan) -> None:
        b = self.bot
        wanted = _tier(plan.drones, ((tech_drones, 0), (15, 1), (24, 2), (32, 3)), 5)
        extractors = b.gas_buildings.ready.amount + b.already_pending(Unit.EXTRACTOR)
        if (
            extractors >= wanted
            or plan.minerals < 25
            or plan.gas >= 200
            or not self._due("gas", 3)
        ):
            return
        for base in b.townhalls.ready:
            free = b.vespene_geyser.closer_than(10, base).filter(
                lambda g: not b.gas_buildings.closer_than(1, g)
            )
            if free and miners:
                miners.closest_to(free.first).build_gas(free.first)
                plan.minerals -= 25
                break

    async def _widen(self, plan) -> None:
        """첫 바퀴가 나온 뒤 기지마다 여왕을 두고 일벌레 수에 맞춰 확장한다."""
        ready = self.bot.townhalls.ready
        if (
            plan.queens < ready.amount + (plan.drones > 24)
            and ready.idle
            and plan.supply >= 2
        ):
            if plan.roaches >= 8:
                plan.reserved += 150
            if plan.minerals >= 150:
                self._train_queen(plan)
        bases = _tier(plan.drones, ((16, 1), (30, 2)), 3)
        if plan.bases < bases and plan.roaches >= 8:
            plan.reserved += 150
            if plan.minerals >= 275 and self._due("hatchery", 2):
                await self._expand()
                plan.minerals -= 275

    def _train_larvae(self, pool, warren, plan) -> None:
        b = self.bot
        cap = b.supply_cap + 8 * b.already_pending(Unit.OVERLORD)
        drones = min(
            _tier(plan.roaches, ((8, 13), (14, 20), (30, 32)), 46),
            16 * max(1, plan.bases) + 3 * b.gas_buildings.amount + 2,
        )
        for larva in b.larva:
            margin = _tier(cap, ((22, 1), (36, 3), (70, 6)), 12)
            if cap - b.supply_used <= margin and cap < 200:
                if plan.minerals >= 100:
                    larva.train(Unit.OVERLORD)
                    plan.minerals -= 100
                    cap += 8
                    continue
            if plan.supply < 1:
                break
            spare = plan.minerals - plan.reserved
            if plan.danger and not warren.ready and pool.ready:
                if plan.minerals < 50:
                    break
                larva.train(Unit.ZERGLING)
                plan.minerals -= 50
                plan.supply -= 1
            elif (
                warren.ready
                and plan.supply >= 2
                and plan.gas >= 25
                and (
                    plan.drones >= drones
                    or (plan.roaches < 8 and plan.drones >= 9)
                    or plan.danger
                )
            ):
                if plan.minerals < 75:
                    break
                larva.train(Unit.ROACH)
                plan.minerals -= 75
                plan.gas -= 25
                plan.supply -= 2
                plan.roaches += 1
            elif plan.drones < drones + (0 if warren.ready else 6) and spare >= 50:
                larva.train(Unit.DRONE)
                plan.drones += 1
                plan.minerals -= 50
                plan.supply -= 1
            elif spare > 350 and pool.ready:
                larva.train(Unit.ZERGLING)
                plan.minerals -= 50
                plan.supply -= 1

    def assign_workers(self) -> None:
        """가스와 기지 사이의 일벌레 수를 맞추고 쉬는 일벌레를 보낸다."""
        b = self.bot
        bases = b.townhalls.ready
        if not bases:
            return
        busy = b.unit_tags_received_action
        gas = {x.tag: x for x in b.gas_buildings.ready if x.has_vespene}
        free = [
            w
            for w in b.workers
            if w.tag not in busy
            and not w.is_carrying_resource
            and (w.is_gathering or w.is_idle)
        ]
        per_gas = 3 if b.vespene < 200 or b.minerals > 2 * b.vespene else 1
        for extractor in gas.values():
            wanted = per_gas - extractor.assigned_harvesters
            if wanted > 0:
                candidates = [
                    w
                    for w in free
                    if w.order_target not in gas and w.distance_to(extractor) < 14
                ]
                if candidates:
                    worker = min(candidates, key=lambda w: w.distance_to(extractor))
                    worker.gather(extractor)
                    free.remove(worker)
            elif wanted < 0:
                worker = next(
                    (w for w in free if w.order_target == extractor.tag), None
                )
                if worker is not None:
                    self._mine(worker, bases.closest_to(worker))
                    free.remove(worker)

        load = {h.tag: h.assigned_harvesters - h.ideal_harvesters for h in bases}
        fullest = max(bases, key=lambda h: load[h.tag])
        emptiest = min(bases, key=lambda h: load[h.tag])
        for worker in b.workers.idle:
            if worker.tag not in busy:
                self._mine(worker, emptiest)
        if load[fullest.tag] > 0 and load[emptiest.tag] < -1:
            movable = [
                w
                for w in free
                if w.distance_to(fullest) < 10 and w.order_target not in gas
            ]
            for worker in movable[:2]:
                self._mine(worker, emptiest)

    def _mine(self, worker, base) -> None:
        fields = self.bot.mineral_field
        patches = fields.closer_than(10, base)
        if patches:
            worker.gather(min(patches, key=lambda p: p.distance_to(worker)))
        else:
            worker.gather(fields.closest_to(worker))

    def command_queens(self) -> None:
        """기지마다 가까운 여왕 하나가 애벌레를 만들고 나머지는 바깥 기지를 지킨다."""
        b = self.bot
        bases = b.townhalls.ready
        center = b.game_info.map_center
        queens = list(b.units(Unit.QUEEN))
        foes = [
            e
            for e in b.enemy_units
            if e.type_id not in IGNORED
            and any(e.distance_to(base) < 22 for base in b.townhalls)
        ]
        for base in bases:
            if not queens:
                break
            queen = min(queens, key=lambda q: q.distance_to(base))
            queens.remove(queen)
            if self._repel(queen, foes, 9):
                continue
            pause = 29 if queen.distance_to(base) < 8 else 3
            if queen.energy >= 25 and self._due(("inject", base.tag), pause):
                queen(AbilityId.EFFECT_INJECTLARVA, base)
            elif queen.is_idle and queen.distance_to(base) > 8:
                queen.move(base.position.towards(center, 4))
        for queen in queens:
            if self._repel(queen, foes, 20) or not bases or not queen.is_idle:
                continue
            outer = bases.furthest_to(b.start_location)
            if queen.distance_to(outer) > 9:
                queen.move(outer.position.towards(center, 6))

    @staticmethod
    def _repel(queen, foes, sight) -> bool:
        close = [e for e in foes if e.distance_to(queen) < sight]
        if close:
            queen.attack(min(close, key=lambda e: e.distance_to(queen)))
        return bool(close)
