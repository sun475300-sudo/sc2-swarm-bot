"""일벌레 8기로 시작하는 경기의 초반 공격과 그 뒤의 운영.

저글링 8기와 일벌레 10기가 적 앞마당 근처에서 모여 함께 들어간다. 싸움이 끝나면
저글링 부대를 더 보내고, 그마저 사라지면 경제를 키워 바퀴로 마무리한다.
"""

import logging
import math
from dataclasses import dataclass

from sc2.data import Race
from sc2.ids.unit_typeid import UnitTypeId as Unit
from sc2.position import Point2

from strategy.rush_army import (
    DEFAULT_STRENGTH,
    IGNORED,
    STRENGTH,
    RushArmy,
    power,
)
from strategy.rush_fight import HALLS, WORKERS, RushFight, can_be_fought
from strategy.rush_growth import RushGrowth

logger = logging.getLogger("WickedZergBot")
# 초당 이동 거리
DRONE_SPEED = 3.94
LING_SPEED = 4.13
COSTS = {
    Unit.DRONE: 50,
    Unit.ZERGLING: 50,
    Unit.OVERLORD: 100,
    Unit.SPAWNINGPOOL: 200,
}


@dataclass(frozen=True)
class RushSettings:
    """종족마다 실제 경기로 맞추는 값."""

    # 함께 출발하는 일벌레 수와 공격을 시작할 저글링 수
    drones: int = 10
    zerglings: int = 8
    # 일벌레가 본진을 떠나는 가장 늦은 시각(초)
    departure: float = 103.0
    # 일벌레가 적 본진에 닿아야 하는 시각(초)
    arrival: float = 163.0
    # 공격 중 본진에 남길 일벌레 수
    home_drones: int = 2
    # 표적을 고를 때 전투 병력의 체력과 거리에 더하는 값. 음수면 일꾼보다 먼저 친다.
    fighter_health: float = 0.0
    fighter_distance: float = 0.0
    # 같은 순간에 한 적에게 몰리지 않도록 표적 수를 바로 갱신한다.
    spread_targets: bool = False
    # 두 번째 저글링 부대가 앞마당 근처 대신 적 기지에서 떨어진 집결지에 모인다.
    gather_outside: bool = False


SETTINGS = {
    Race.Terran: RushSettings(
        fighter_health=-30.0, fighter_distance=-3.0, spread_targets=True
    ),
    Race.Protoss: RushSettings(gather_outside=True),
    Race.Zerg: RushSettings(arrival=146.0),
}


def _ring(center, radius) -> list:
    return [
        Point2(
            (
                center.x + radius * math.cos(k * math.pi / 8),
                center.y + radius * math.sin(k * math.pi / 8),
            )
        )
        for k in range(16)
    ]


def _ordered_to(unit, goal) -> bool:
    order = unit.order_target
    return isinstance(order, Point2) and order.distance_to(goal) < 1


class EightWorkerRush:
    STEP = 4
    BUILD = (
        Unit.DRONE,
        Unit.SPAWNINGPOOL,
        Unit.DRONE,
        Unit.DRONE,
        Unit.DRONE,
        Unit.OVERLORD,
        Unit.ZERGLING,
        Unit.ZERGLING,
        Unit.ZERGLING,
        Unit.ZERGLING,
    )
    # 첫 저글링이 알에서 나오는 시각(초)
    FIRST_LINGS = 92
    # 공격을 시작한 뒤 뒤따라온 유닛을 받아 주는 시간과 첫 싸움으로 보는 시간(초)
    JOIN_TIME = 14
    OPENING_TIME = 12
    REINFORCE_TIME = 60
    # 첫 부대는 이 수가 모이면, 늦어지면 적은 수로도 떠난다.
    WAVE_SIZE = 22
    LATE_WAVE_AT = 372.0
    LATE_WAVE_SIZE = 8
    NEXT_WAVE_SIZE = 6
    WAVES_UNTIL = 700.0
    # 집결지에서 적 본진까지의 이동 거리
    STAGE_DISTANCE = 55.0
    # 떠 있는 건물만 남았다고 판단하기까지의 시간(초)
    FLYING_ONLY_TIME = 60

    def __init__(self, bot):
        self.bot = bot
        self.spawn = bot.enemy_start_locations[0]
        self.fight = RushFight(bot)
        self.growth = RushGrowth(bot)
        self.army = RushArmy(bot)
        self.normal_step = None
        self.steps = 0
        self.order = list(self.BUILD)
        self.rally = None
        # 본진에서 집결지까지, 집결지에서 적 본진까지의 이동 거리
        self.way = 0.0
        self.leg = 0.0
        self.seen = {}
        self.drones = set()
        self.retired = set()
        self.squad = set()
        self.departed = False
        self.started_at = None
        self.opening = True
        self.cleared_at = None
        self.flying_since = None
        self.worker_target = None
        self.wave = set()
        self.wave_sent = False
        self.growing = False

    @staticmethod
    def fits(bot) -> bool:
        """일벌레 8기, 보급 한도 12 이하로 시작했고 적 위치가 하나뿐인지 확인한다."""
        return (
            bot.workers.amount == 8
            and bot.supply_cap <= 12
            # 후보가 여럿이면 정찰 없이 빈 기지로 모두 보낼 수 있다.
            and len(bot.enemy_start_locations) == 1
        )

    @property
    def settings(self) -> RushSettings:
        """무작위 상대는 종족이 보일 때까지 프로토스로 본다."""
        return SETTINGS.get(self.bot.enemy_race, SETTINGS[Race.Protoss])

    @property
    def latest_start(self) -> float:
        """저글링이 모자라도 집결지를 떠나는 시각(초)."""
        arrival = self.settings.arrival - self.leg / DRONE_SPEED - 1
        return max(arrival, self.FIRST_LINGS + self.way / LING_SPEED + 6)

    @property
    def last_departure(self) -> float:
        """일벌레가 집결지에 늦지 않도록 본진을 떠나는 시각(초)."""
        walk = self.latest_start - self.way / DRONE_SPEED - 1
        return min(self.settings.departure, walk)

    def set_game_step(self) -> None:
        """교전을 세밀하게 조종하도록 경기 진행 간격을 줄인다."""
        self.normal_step = self.bot.client.game_step
        self.bot.client.game_step = self.STEP

    def restore_game_step(self) -> None:
        if self.normal_step is not None:
            self.bot.client.game_step = self.normal_step

    def _log(self, text, *values) -> None:
        logger.info(f"[RUSH] {self.bot.time:.0f} s: {text}", *values)

    async def on_step(self) -> bool:
        """모든 유닛을 직접 운영한다. 일반 운영에 넘길 때만 False를 돌려준다."""
        b = self.bot
        if self._only_flying_left():
            self._log("only flying buildings are left, the normal bot takes over")
            return False
        step = self.steps
        self.steps += 1
        if not b.townhalls:
            for unit in b.units:
                unit.attack(self.spawn)
            return True
        home = b.townhalls.closest_to(b.start_location)
        if step == 0:
            self.set_game_step()
            await self._prepare(home)
        foes = self._observe()
        if self.opening:
            await self._train_opening(home)
            self._attack(home, foes)
            return True

        if not self.growing and b.time < self.WAVES_UNTIL:
            await self._train_wave(home)
        else:
            await self.growth.produce(home, self.squad)
        if not self.growing:
            self._send_wave(home, foes)
        if step % 2 == 0:
            self.growth.assign_workers()
        self.growth.command_queens()
        self._command_squad(home, foes)
        if self.growing:
            self.army.step(home, self.spawn, self.squad, self.seen)
        return True

    def _only_flying_left(self) -> bool:
        """저글링과 바퀴가 칠 수 없는 떠 있는 건물만 남은 채 1분이 지났는지 본다."""
        b = self.bot
        if any(not s.is_flying for s in b.enemy_structures):
            self.flying_since = None
        elif self.flying_since is None and b.enemy_structures:
            self.flying_since = b.time
        return (
            self.flying_since is not None
            and b.time - self.flying_since >= self.FLYING_ONLY_TIME
            and b.is_visible(self.spawn)
        )

    async def _prepare(self, home) -> None:
        b = self.bot
        patches = b.mineral_field.closer_than(10, home)
        for worker in b.workers:
            worker.gather(patches.sorted_by_distance_to(worker)[0])
        door = home.position.towards(b.game_info.map_center, 5)
        self.army.stage = await self._find_stage(home, door)
        self.way, self.rally = await self._find_rally(door)
        front = min(
            (p for p in _ring(self.spawn, 6) if b.in_pathing_grid(p)),
            key=lambda p: p.distance_to(self.rally),
        )
        self.leg = await b.client.query_pathing(self.rally, front) or 40
        self._log(
            "rally %s, drones leave at %.0f s, attack at %.0f s at the latest",
            self.rally,
            self.last_departure,
            self.latest_start,
        )

    async def _find_stage(self, home, door):
        """적 본진까지 이동 거리가 55에 가깝고 돌아가지 않는 넓은 곳을 고른다."""
        b = self.bot
        spawn = self.spawn
        area = b.game_info.playable_area
        goal = spawn.towards(b.game_info.map_center, 5)
        grid = range(-80, 81, 4)
        places = [
            Point2((round(spawn.x) + x + 0.5, round(spawn.y) + y + 0.5))
            for x in grid
            for y in grid
        ]
        places = [
            p
            for p in places
            if 15 < p.distance_to(spawn) < 80
            and area.x < p.x < area.right
            and area.y < p.y < area.top
            and self._open_ground(p, 2)
        ]
        direct = await b.client.query_pathing(door, goal) or 999
        there = await b.client.query_pathings([[door, p] for p in places])
        onward = await b.client.query_pathings([[p, goal] for p in places])
        scores = [
            (
                abs(rest - self.STAGE_DISTANCE)
                + 2 * max(0, first + rest - direct - 4),
                place,
            )
            for first, rest, place in zip(there, onward, places)
            if first > 0 and rest > 0
        ]
        if not scores:
            return spawn.towards(home, 50)
        return min(scores, key=lambda s: s[0])[1]

    async def _find_rally(self, door):
        """적 앞마당 둘레에서 우리 본진과 가장 가까운 곳과 그 이동 거리를 구한다."""
        b = self.bot
        natural = min(
            (p for p in b.expansion_locations_list if p.distance_to(self.spawn) > 6),
            key=lambda p: p.distance_to(self.spawn),
        )
        places = [p for p in _ring(natural, 8.0) if self._open_ground(p, 1)]
        ways = await b.client.query_pathings([[door, p] for p in places])
        reachable = [(way, p) for way, p in zip(ways, places) if way > 0]
        if not reachable:
            return 150, natural.towards(b.start_location, 8.0)
        return min(reachable, key=lambda w: w[0])

    def _open_ground(self, place, margin) -> bool:
        steps = (-margin, 0, margin)
        return all(
            self.bot.in_pathing_grid(place.offset((x, y))) for x in steps for y in steps
        )

    def _observe(self) -> list:
        """본 적 병력을 기억하고 지금 싸울 수 있는 적을 돌려준다."""
        b = self.bot
        for enemy in b.enemy_units:
            if enemy.type_id not in WORKERS and enemy.type_id not in IGNORED:
                strength = STRENGTH.get(enemy.type_id, DEFAULT_STRENGTH)
                self.seen[enemy.tag] = (b.time, strength, enemy.is_flying)
        for tag in b.state.dead_units:
            self.seen.pop(tag, None)
        return [e for e in b.enemy_units if can_be_fought(e)]

    async def _train_opening(self, home) -> None:
        b = self.bot
        pools = b.structures(Unit.SPAWNINGPOOL)
        miners = b.workers.tags_not_in(self.drones)
        for worker in miners.idle:
            worker.gather(b.mineral_field.closest_to(home))
        minerals, supply, larvae = b.minerals, b.supply_left, list(b.larva)
        if self.growth.pool_missing():
            if Unit.SPAWNINGPOOL not in self.order:
                # 산란못이나 지으러 가던 일벌레를 잃었다.
                self.order.insert(0, Unit.SPAWNINGPOOL)
            at_home = miners.amount + b.already_pending(Unit.DRONE)
            if (
                at_home < self.settings.home_drones
                and supply >= 1
                and self.order[0] != Unit.DRONE
            ):
                # 채광할 일벌레가 없으면 산란못 값도 모이지 않는다.
                self.order.insert(0, Unit.DRONE)
        while True:
            kind = self.order[0] if self.order else self._next_unit(miners, supply)
            if minerals < COSTS[kind]:
                break
            if kind == Unit.SPAWNINGPOOL:
                await self.growth.build_pool(home)
                break
            if (
                not larvae
                or (kind != Unit.OVERLORD and supply < 1)
                or (kind == Unit.ZERGLING and not pools.ready)
            ):
                break
            larvae.pop().train(kind)
            minerals -= COSTS[kind]
            supply -= kind != Unit.OVERLORD
            if self.order:
                self.order.pop(0)
        if (
            self.order
            and self.order[0] == Unit.SPAWNINGPOOL
            and not self.growth.pool_missing()
        ):
            self.order.pop(0)

    def _next_unit(self, miners, supply):
        """정해진 순서가 끝나면 보급과 남은 일벌레만 지키고 저글링을 만든다."""
        b = self.bot
        if supply < 1 and not b.already_pending(Unit.OVERLORD):
            return Unit.OVERLORD
        at_home = miners.amount + b.already_pending(Unit.DRONE)
        if self.departed and at_home < self.settings.home_drones:
            return Unit.DRONE
        return Unit.ZERGLING

    def _attack(self, home, foes) -> None:
        b = self.bot
        if (
            not self.departed
            and b.time >= self.last_departure
            and b.structures(Unit.SPAWNINGPOOL)
        ):
            self._choose_drones()
        self.drones -= self.retired
        drones = b.workers.tags_in(self.drones)
        group = b.units(Unit.ZERGLING) | drones
        waiting = [u for u in group if u.tag not in self.squad]
        if self.started_at is None:
            self._start_attack(waiting, drones, foes)
        elif b.time - self.started_at < self.JOIN_TIME:
            self.squad.update(u.tag for u in waiting)
        self._walk_to_rally(home, waiting, foes)
        squad = [u for u in group if u.tag in self.squad]
        if squad:
            self.fight.step(squad, self.spawn, self.settings)
            self._retire_drones(home)
        if (
            self.started_at is not None
            and b.time - self.started_at > self.OPENING_TIME
        ):
            self.opening = False
            self.squad.update(
                u.tag
                for u in group
                if u.distance_to(home) > 30 and u.tag not in self.retired
            )

    def _choose_drones(self) -> None:
        """자원을 들고 있지 않은 일벌레부터 적에게 가까운 순서로 보낸다."""
        b = self.bot
        wanted = self.settings.drones
        free = b.workers.filter(lambda w: not w.is_carrying_resource)
        free = free.sorted(lambda w: w.distance_to(self.spawn))
        self.drones = {w.tag for w in free[:wanted]}
        missing = wanted - len(self.drones)
        if missing > 0:
            others = b.workers.tags_not_in(self.drones)
            self.drones |= others.closest_n_units(self.spawn, missing).tags
        self.departed = True
        self.order = []

    def _start_attack(self, waiting, drones, foes) -> None:
        """다 모였거나, 더 기다릴 수 없거나, 집결지에서 적을 만나면 들어간다."""
        inside = self.rally.distance_to(self.spawn) - 2
        arrived = [
            u
            for u in waiting
            if u.distance_to(self.rally) < 9 or u.distance_to(self.spawn) < inside
        ]
        s = self.settings
        zerglings = sum(u.type_id == Unit.ZERGLING for u in arrived)
        complete = (
            self.departed
            and zerglings >= s.zerglings
            and len(arrived) - zerglings >= min(len(drones), s.drones) - 1
        )
        late = self.bot.time > self.latest_start and zerglings >= 4
        met = sum(any(e.distance_to(u) < 6 for u in arrived) for e in foes)
        if complete or late or met >= 2:
            self.started_at = self.bot.time
            self.squad.update(u.tag for u in arrived)
            self._log(
                "attack with %d zerglings and %d drones",
                zerglings,
                len(arrived) - zerglings,
            )

    def _walk_to_rally(self, home, waiting, foes) -> None:
        intruders = [e for e in foes if e.distance_to(home) < 22]
        for unit in waiting:
            if unit.tag in self.squad:
                continue
            if intruders and unit.distance_to(home) < 30:
                unit.attack(min(intruders, key=lambda e: e.distance_to(unit)))
            elif unit.distance_to(self.rally) > 3 and not (
                unit.is_moving and _ordered_to(unit, self.rally)
            ):
                unit.move(self.rally)

    def _retire_drones(self, home) -> None:
        """지는 싸움에서 일벌레를 빼내 복구에 쓴다."""
        b = self.bot
        drones = [u for u in b.units if u.tag in self.squad and u.type_id == Unit.DRONE]
        if not drones or b.time - self.started_at < 4 or not self.fight.lost:
            return
        self._send_home(drones, home, "the fight is lost")
        self.retired = {d.tag for d in drones}

    def _send_home(self, drones, home, reason) -> None:
        if drones:
            self._log("%d drones go home, %s", len(drones), reason)
        patch = self.bot.mineral_field.closest_to(home)
        for drone in drones:
            drone.gather(patch)
            self.squad.discard(drone.tag)

    def _command_squad(self, home, foes) -> None:
        b = self.bot
        squad = [u for u in b.units if u.tag in self.squad]
        self.squad = {u.tag for u in squad}
        if not squad:
            return
        defended = any(e.distance_to(self.spawn) < 40 for e in foes) or any(
            s.type_id in HALLS and s.distance_to(self.spawn) < 12 and not s.is_flying
            for s in b.enemy_structures
        )
        if defended:
            self.cleared_at = None
        elif self.cleared_at is None:
            self.cleared_at = b.time
        elif b.time - self.cleared_at > 3 and b.is_visible(self.spawn):
            # 적 본진이 비면 일벌레는 돌아가고 저글링만 남은 건물을 찾는다.
            drones = [u for u in squad if u.type_id == Unit.DRONE]
            self._send_home(drones, home, "the enemy base is clear")
            squad = [u for u in squad if u.tag in self.squad]
        if squad:
            self.fight.step(squad, self.spawn, self.settings)
        self._retire_drones(home)

    async def _train_wave(self, home) -> None:
        """본진 일벌레를 조금만 채우고 나머지 애벌레는 저글링으로 바꾼다."""
        b = self.bot
        if self.growth.pool_missing() and b.minerals >= 200 and b.workers:
            await self.growth.build_pool(home)
            return
        pool_ready = b.structures(Unit.SPAWNINGPOOL).ready
        minerals, supply = b.minerals, b.supply_left
        drones = b.workers.tags_not_in(self.squad).amount
        drones += b.already_pending(Unit.DRONE)
        if self.worker_target is None:
            self.worker_target = 6 if drones <= 5 else drones + 1
        cap = b.supply_cap + 8 * b.already_pending(Unit.OVERLORD)
        for larva in b.larva:
            margin = 1 if cap < 30 else 3
            if cap - b.supply_used <= margin and cap < 200 and minerals >= 100:
                larva.train(Unit.OVERLORD)
                minerals -= 100
                cap += 8
                continue
            if supply < 1 or minerals < 50:
                break
            if drones < self.worker_target:
                larva.train(Unit.DRONE)
                drones += 1
            elif not pool_ready:
                break
            else:
                larva.train(Unit.ZERGLING)
            minerals -= 50
            supply -= 1

    def _send_wave(self, home, foes) -> None:
        """본진에 모인 저글링을 한 부대로 집결지에 보내고 다 모이면 들어간다."""
        b = self.bot
        zerglings = [u for u in b.units(Unit.ZERGLING) if u.tag not in self.squad]
        zerglings = self._defend_home(home, zerglings, foes)
        if not self.wave_sent:
            zerglings = self._reinforce(home, zerglings)
        outside = self.settings.gather_outside
        meeting = self.army.stage if outside else self.rally
        wave = [u for u in zerglings if u.tag in self.wave]
        rest = [u for u in zerglings if u.tag not in self.wave]
        if not wave:
            ready = {u.tag for u in rest if u.distance_to(home) < 22}
            if len(ready) >= self._wave_size():
                self.wave |= ready
                self.wave_sent = True
                self._log("wave of %d zerglings leaves", len(ready))
                if outside:
                    wave = [u for u in rest if u.tag in ready]
                    rest = [u for u in rest if u.tag not in ready]
        gate = home.position.towards(self.spawn, 7)
        for unit in rest:
            if unit.distance_to(gate) > 5 and not unit.is_moving:
                unit.move(gate)
        arrived = sum(u.distance_to(meeting) < 9 for u in wave)
        if wave and arrived >= 0.85 * len(wave):
            self.squad.update(u.tag for u in wave)
            # 앞마당 집결에서는 본진을 지키느라 빠진 저글링이 나중에 혼자 뒤따라간다.
            if outside:
                self.wave = set()
        else:
            self._walk_to_meeting(wave, meeting, outside)
        beaten = (
            self.wave_sent and not self.squad and len(zerglings) < self.NEXT_WAVE_SIZE
        )
        if beaten or b.time >= self.WAVES_UNTIL:
            self.growing = True
            drones = b.workers.tags_not_in(self.squad).amount
            self._log("growth starts with %d drones", drones)

    def _wave_size(self) -> int:
        if self.wave_sent:
            return self.NEXT_WAVE_SIZE
        if self.bot.time < self.LATE_WAVE_AT:
            return self.WAVE_SIZE
        return self.LATE_WAVE_SIZE

    @staticmethod
    def _walk_to_meeting(wave, meeting, outside) -> None:
        for unit in wave:
            walking = unit.is_moving or unit.is_attacking
            if unit.distance_to(meeting) <= 3 or (
                walking and _ordered_to(unit, meeting)
            ):
                continue
            if outside:
                unit.attack(meeting)
            else:
                unit.move(meeting)

    def _defend_home(self, home, zerglings, foes) -> list:
        """필요한 만큼만 막으러 보내고 남은 저글링을 돌려준다."""
        b = self.bot
        near = [e for e in foes if any(e.distance_to(h) < 24 for h in b.townhalls)]
        if not near:
            for worker in b.workers:
                if worker.is_attacking and worker.tag not in self.squad:
                    worker.gather(b.mineral_field.closest_to(home))
            return zerglings
        target = min(near, key=lambda e: e.distance_to(home))
        needed = 3 * sum(power(e) for e in near) / STRENGTH[Unit.ZERGLING]
        guards = sorted(zerglings, key=lambda u: u.distance_to(target))
        guards = guards[: int(needed) + 1]
        for unit in guards:
            unit.attack(target)
        zerglings = [u for u in zerglings if u not in guards]
        if (
            not b.units(Unit.QUEEN)
            and len(zerglings) < 3
            and target.distance_to(home) < 12
        ):
            workers = b.workers.tags_not_in(self.squad)
            for worker in workers.sorted_by_distance_to(target)[:5]:
                worker.attack(target)
        return zerglings

    def _reinforce(self, home, zerglings) -> list:
        """새 저글링은 첫 싸움이 지고 있지 않을 때만 바로 합류한다."""
        b = self.bot
        if self.fight.lost:
            self.squad -= {
                u.tag
                for u in b.units(Unit.ZERGLING)
                if u.distance_to(home) < u.distance_to(self.spawn)
            }
        elif self.squad and b.time - self.started_at < self.REINFORCE_TIME:
            self.squad.update(u.tag for u in zerglings)
            return []
        return zerglings
