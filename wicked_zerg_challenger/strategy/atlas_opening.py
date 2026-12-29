"""AI Arena 시즌 2 Atlas 공개 경기에서 관찰한 확장과 생산 순서."""

from dataclasses import dataclass

from sc2.data import Race
from sc2.ids.ability_id import AbilityId
from sc2.ids.unit_typeid import UnitTypeId as Unit
from sc2.ids.upgrade_id import UpgradeId

from blackboard import ThreatLevel
from local_training.production.expansion_manager import can_start_extractor


@dataclass(frozen=True)
class Matchup:
    workers: tuple
    lings: tuple
    queen_starts: tuple
    fourth: int
    lair_start: int
    second_gas: int
    evolution: int


# 2~6분 활성 일꾼 수와 3~6분 누적 저글링 수. 알 하나에서 두 기가 나온다.
MATCHUPS = {
    Race.Zerg: Matchup(
        (20, 26, 27, 36, 53),
        (4, 36, 70, 80),
        (112, 122, 166, 268, 385),
        fourth=339,
        lair_start=285,
        second_gas=297,
        evolution=152,
    ),
    Race.Terran: Matchup(
        (20, 26, 40, 52, 66),
        (8, 16, 26, 36),
        (112, 122, 155, 175, 204, 227, 347),
        fourth=252,
        lair_start=249,
        second_gas=265,
        evolution=275,
    ),
    Race.Protoss: Matchup(
        (20, 27, 39, 53, 60),
        (6, 12, 24, 48),
        (113, 123, 155, 174, 204, 314, 352),
        fourth=258,
        lair_start=239,
        second_gas=271,
        evolution=270,
    ),
}


def target_at(seconds, start, values):
    """분 경계에서 생산이 한꺼번에 몰리지 않도록 목표를 보간한다."""
    elapsed = max(0, seconds - start)
    index = int(elapsed // 60)
    if index >= len(values) - 1:
        return values[-1]
    delta = values[index + 1] - values[index]
    return round(values[index] + delta * (elapsed % 60) / 60)


class AtlasOpening:
    def __init__(self, bot):
        self.bot = bot
        self.active = True
        self.trick_started = False
        self.trick_target = None
        self.trick_done = False
        self.transition = None
        self.next_build_attempt = 0.0
        self.lings_ordered = 0
        self.expansion_worker = None
        self.expansion_site = None

    @property
    def matchup(self):
        return MATCHUPS.get(self.bot.enemy_race, MATCHUPS[Race.Terran])

    def _total(self, unit):
        return self.bot.units(unit).amount + self.bot.already_pending(unit)

    def _structures(self, unit):
        structures = self.bot.structures(unit)
        return max(
            structures.amount, structures.ready.amount + self.bot.already_pending(unit)
        )

    def _bases(self):
        bases = self.bot.townhalls
        return max(
            bases.amount, bases.ready.amount + self.bot.already_pending(Unit.HATCHERY)
        )

    def should_exit(self):
        b = self.bot
        threat = b.blackboard.threat
        return (
            threat.is_rushing
            or threat.level >= ThreatLevel.HIGH
            or b.time >= 510
            or (b.time >= 90 and self._bases() < 2)
            or (b.time >= 155 and self._bases() < 3)
            or (b.time >= 150 and not self._structures(Unit.SPAWNINGPOOL))
            or (self.transition is not None and self._total(self.transition) >= 6)
        )

    async def execute(self, production):
        if self.should_exit():
            self.active = False
            return
        b = self.bot
        train = production.train_available
        if not self.trick_done and b.time < 24:
            if await self._extra_drone(train):
                return
        if b.supply_cap < 22 and not b.already_pending(Unit.OVERLORD):
            train(Unit.OVERLORD)
            return
        if self._bases() < 2:
            await self._expand()
            return
        if await self._early_structures(train):
            return
        if b.time >= 120:
            await production.produce_overlords()
        if not b.structures(Unit.SPAWNINGPOOL).ready:
            if self._total(Unit.DRONE) < 20:
                train(Unit.DRONE)
            return
        if self._research() or await self._tech():
            return
        self._produce(train)

    async def _extra_drone(self, train):
        b = self.bot
        if b.supply_used < 14 and not self.trick_started:
            train(Unit.DRONE)
            return True
        if not self.trick_started:
            if b.time >= 18 or self._structures(Unit.EXTRACTOR):
                self.trick_done = True
                return False
            if b.time >= 9 and b.minerals >= 25 and b.larva:
                self.trick_started = await self._build(Unit.EXTRACTOR)
            return True

        # 처음에 직접 지시한 임시 가스만 취소한다. 실패해도 대군주 생산을 막지 않는다.
        gas = b.gas_buildings.not_ready.closer_than(1, self.trick_target)
        if gas and (train(Unit.DRONE) or b.time >= 22):
            gas.first(AbilityId.CANCEL_BUILDINPROGRESS)
            self.trick_done = True
        return True

    async def _early_structures(self, train):
        b = self.bot
        if not self._structures(Unit.SPAWNINGPOOL):
            if self._total(Unit.DRONE) < 18 and b.time < 58:
                train(Unit.DRONE)
            elif not self._structures(Unit.EXTRACTOR) and b.time < 68:
                await self._build(Unit.EXTRACTOR)
            else:
                await self._build(Unit.SPAWNINGPOOL)
            return True
        if not self._structures(Unit.EXTRACTOR) and b.time < 85:
            await self._build(Unit.EXTRACTOR)
            return True
        if self._bases() < 3:
            if self._total(Unit.DRONE) < 19 and b.time < 87:
                train(Unit.DRONE)
            else:
                await self._expand()
            return True
        return False

    async def _expand(self):
        b = self.bot
        if b.minerals < 200 or b.time < self.next_build_attempt:
            return False
        if self.expansion_site is None:
            self.expansion_site = await b.get_next_expansion()
        site = self.expansion_site
        if site is None or b.enemy_units.closer_than(8, site):
            self.next_build_attempt = b.time + 2
            self.expansion_site = None
            self.expansion_worker = None
            return False
        worker = (
            b.workers.find_by_tag(self.expansion_worker)
            if self.expansion_worker
            else None
        )
        if not b.can_afford(Unit.HATCHERY):
            if worker is None:
                worker = b.select_build_worker(site)
                if worker:
                    worker.move(site)
                    self.expansion_worker = worker.tag
            return False
        self.next_build_attempt = b.time + 1
        self.expansion_site = None
        self.expansion_worker = None
        return await b.build(
            Unit.HATCHERY,
            near=site,
            build_worker=worker,
            max_distance=1,
            random_alternative=False,
        )

    async def _build(self, unit):
        b = self.bot
        if b.time < self.next_build_attempt or not b.can_afford(unit):
            return False
        self.next_build_attempt = b.time + 0.7
        if unit == Unit.EXTRACTOR:
            for base in b.townhalls.ready:
                for geyser in b.vespene_geyser.closer_than(10, base):
                    if not b.gas_buildings.closer_than(1, geyser):
                        if b.time < 18:
                            self.trick_target = geyser.position
                        return await b.build(unit, near=geyser)
            return False
        return await b.build(
            unit, near=b.start_location.towards(b.game_info.map_center, 5)
        )

    def _research(self):
        b = self.bot
        if b.vespene < 100:
            return False
        speed = UpgradeId.ZERGLINGMOVEMENTSPEED
        melee = UpgradeId.ZERGMELEEWEAPONSLEVEL1
        if speed not in b.state.upgrades and not b.already_pending_upgrade(speed):
            return not b.can_afford(speed) or b.research(speed)
        if b.structures(Unit.EVOLUTIONCHAMBER).ready and (
            b.enemy_race == Race.Zerg or self.transition
        ):
            if melee not in b.state.upgrades and not b.already_pending_upgrade(melee):
                return b.can_afford(melee) and b.research(melee)
        return False

    async def _tech(self):
        b = self.bot
        if b.time >= self.matchup.lair_start and not self._structures(Unit.LAIR):
            idle = b.structures(Unit.HATCHERY).ready.idle
            if idle and b.vespene >= 100:
                if b.can_afford(Unit.LAIR):
                    idle.first(AbilityId.UPGRADETOLAIR_LAIR, subtract_cost=True)
                return True
        if b.time >= self.matchup.fourth and self._bases() == 3:
            started = await self._expand()
            if started or b.minerals < 300:
                return True
        if (
            b.enemy_race == Race.Terran
            and b.time >= 261
            and not self._structures(Unit.ROACHWARREN)
        ):
            if (
                not b.can_afford(Unit.ROACHWARREN)
                and b.supply_workers
                and b.state.score.collection_rate_minerals > 0
            ):
                return True
            if await self._build(Unit.ROACHWARREN):
                return True
        if b.time >= self.matchup.evolution and not self._structures(
            Unit.EVOLUTIONCHAMBER
        ):
            if await self._build(Unit.EVOLUTIONCHAMBER):
                return True
        gas_target = 1 + sum(
            b.time >= self.matchup.second_gas + offset for offset in (0, 40, 70, 100)
        )
        gas_count = self._structures(Unit.EXTRACTOR)
        if (
            gas_count < gas_target
            and can_start_extractor(b, gas_count)
            and await self._build(Unit.EXTRACTOR)
        ):
            return True
        return await self._transition_tech()

    async def _transition_tech(self):
        b = self.bot
        if not b.structures(Unit.LAIR).ready:
            return False
        if self.transition is None:
            self.transition = self._choose_transition()
        tech = Unit.SPIRE if self.transition == Unit.MUTALISK else Unit.HYDRALISKDEN
        if self._structures(tech) or b.vespene < (200 if tech == Unit.SPIRE else 100):
            return False
        return not b.can_afford(tech) or await self._build(tech)

    def _choose_transition(self):
        b = self.bot
        # 관측된 두 후속 조합 중 지상 대공이 밀집한 상대에게는 히드라를 선택한다.
        if b.enemy_race != Race.Zerg:
            anti_air = b.enemy_units.filter(
                lambda unit: unit.can_attack_air and not unit.is_flying
            )
            if anti_air.amount >= 5:
                return Unit.HYDRALISK
        return Unit.MUTALISK

    def _produce(self, train):
        b = self.bot
        match = self.matchup
        if (
            b.enemy_race == Race.Terran
            and b.structures(Unit.LAIR).ready
            and not self._total(Unit.OVERSEER)
        ):
            if train(Unit.OVERSEER):
                return
        if self.transition and train(self.transition):
            return
        queens = self._total(Unit.QUEEN)
        queen_target = sum(b.time >= t for t in match.queen_starts)
        if queens < queen_target and b.townhalls.ready.idle:
            if train(Unit.QUEEN) or queens < 2:
                return
        self._produce_larva(train)

    def _produce_larva(self, train):
        b = self.bot
        match = self.matchup
        lings = max(2, target_at(b.time + 17, 120, (0, *match.lings)))
        drones = target_at(b.time + 12, 120, match.workers)
        workers = self._total(Unit.DRONE)
        has_lings = self._total(Unit.ZERGLING) > 0
        need_lings = self.lings_ordered < lings or not has_lings
        need_drone = workers < drones

        # 두 목표가 함께 밀리면 급격히 늘어나는 저글링 목표가 일꾼 생산을 독점할 수 있다.
        if (
            need_drone
            and need_lings
            and has_lings
            and b.blackboard.threat.level < ThreatLevel.MEDIUM
            and workers / drones < self.lings_ordered / lings
        ):
            if train(Unit.DRONE):
                return
            need_drone = False

        if need_lings and train(Unit.ZERGLING):
            self.lings_ordered += 2
            return
        if need_drone and train(Unit.DRONE):
            return
        if b.minerals >= 350 and train(Unit.ZERGLING):
            self.lings_ordered += 2
