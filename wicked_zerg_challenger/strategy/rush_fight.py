"""초반 공격에 나선 저글링과 일벌레의 교전 조종."""

import math
from collections import Counter

from sc2.ids.unit_typeid import UnitTypeId as Unit
from sc2.position import Point2

WORKERS = {Unit.SCV, Unit.PROBE, Unit.DRONE, Unit.MULE}
HALLS = {
    Unit.NEXUS,
    Unit.COMMANDCENTER,
    Unit.ORBITALCOMMAND,
    Unit.PLANETARYFORTRESS,
    Unit.HATCHERY,
    Unit.LAIR,
    Unit.HIVE,
}
# 교전 상대로 세지 않는 유닛
BYSTANDERS = {
    Unit.LARVA,
    Unit.EGG,
    Unit.ADEPTPHASESHIFT,
    Unit.OVERLORD,
    Unit.OVERSEER,
    Unit.CHANGELING,
    Unit.CREEPTUMORBURROWED,
    Unit.BROODLING,
}
# 온전한 적 하나를 상대하는 데 필요한 저글링 수
LINGS_NEEDED = {
    Unit.ZEALOT: 3.6,
    Unit.ADEPT: 3.2,
    Unit.STALKER: 3,
    Unit.SENTRY: 1.5,
    Unit.MARINE: 1.3,
    Unit.REAPER: 1.8,
    Unit.MARAUDER: 3,
    Unit.HELLION: 3,
    Unit.HELLIONTANK: 5,
    Unit.QUEEN: 4,
    Unit.ZERGLING: 1,
    Unit.ROACH: 3.5,
    Unit.BANELING: 3,
    Unit.BUNKER: 7,
    Unit.SPINECRAWLER: 7,
    Unit.PHOTONCANNON: 7,
    Unit.SIEGETANK: 4,
    Unit.CYCLONE: 4,
    Unit.HYDRALISK: 3,
    Unit.IMMORTAL: 7,
}


def can_be_fought(enemy) -> bool:
    return enemy.type_id not in BYSTANDERS and not enemy.is_flying


def _toughness(unit) -> float:
    return unit.health + unit.shield


def _condition(unit) -> float:
    """남은 체력만큼 줄어든 전투력의 비율."""
    share = _toughness(unit) / max(1, unit.health_max + unit.shield_max)
    return max(0.05, share) ** 0.5


class RushFight:
    """한 부대의 표적, 후퇴와 우회를 유닛마다 정한다."""

    SIGHT = 9
    # 적 본진에서 이보다 멀리 달아난 일꾼은 쫓지 않는다.
    WORKER_CHASE = 12.0
    # 첫 접촉 뒤 이 시간 동안 저글링은 일벌레 뒤에 선다.
    DRONE_LEAD = 4.0
    GIVE_UP = 0.6
    DRONE_WORTH = 0.7
    WORKER_WORTH = 0.45
    # 방금 때린 일벌레는 무기가 이만큼 회복될 때까지 물러난다(게임 루프).
    STEP_BACK_COOLDOWN = 11.0
    STEP_BACK_GAP = 1.3
    DETOUR_TIME = 3.0

    def __init__(self, bot):
        self.bot = bot
        self.lost = False
        self.contact = None
        self.stuck = {}
        self.detours = {}

    def step(self, army, spawn, settings) -> None:
        """부대 전체의 판단을 먼저 내린 뒤 유닛마다 명령한다."""
        b = self.bot
        enemies = [e for e in b.enemy_units if can_be_fought(e)]
        aim = Counter(u.order_target for u in army if isinstance(u.order_target, int))
        drones = [u for u in army if u.type_id == Unit.DRONE]
        if self.contact is None:
            if not drones or any(e.distance_to(d) < 2 for d in drones for e in enemies):
                self.contact = b.time
        fighters = [
            e
            for e in enemies
            if e.type_id not in WORKERS and e.distance_to(spawn) < 60
        ]
        self.lost = self._outmatched(army, enemies, fighters, spawn)

        for unit in army:
            near = [e for e in enemies if self._worth_chasing(unit, e, spawn)]
            if self.lost and unit.type_id == Unit.ZERGLING:
                self._avoid(unit, enemies, fighters)
            elif not near:
                self._raze(unit, enemies, spawn)
            elif not (
                self._wait_for_drones(unit, drones, near, spawn)
                or self._step_back(unit, near)
            ):
                self._engage(unit, near, aim, settings)

    def _outmatched(self, army, enemies, fighters, spawn) -> bool:
        """저글링만 달아나면 일벌레도 잃으므로 부대 전체가 함께 판단한다."""
        if not fighters:
            return False
        workers = [
            e
            for e in enemies
            if e.type_id in WORKERS
            and any(e.distance_to(u) < self.SIGHT for u in army)
        ]
        have = sum(
            _condition(u) * (self.DRONE_WORTH if u.type_id == Unit.DRONE else 1)
            for u in army
            if u.distance_to(spawn) < 45
        )
        need = sum(LINGS_NEEDED.get(e.type_id, 3) * _condition(e) for e in fighters)
        need += self.WORKER_WORTH * sum(_condition(e) for e in workers)
        return have < self.GIVE_UP * need and len(workers) < 8

    def _worth_chasing(self, unit, enemy, spawn) -> bool:
        distance = enemy.distance_to(unit)
        if distance >= self.SIGHT:
            return False
        return (
            enemy.type_id not in WORKERS
            or enemy.distance_to(spawn) < self.WORKER_CHASE
            or distance < unit.radius + enemy.radius + 0.3
        )

    def _flee(self, unit, threats) -> None:
        b = self.bot
        best = None
        for k in range(12):
            angle = k * math.pi / 6
            spot = Point2(
                (
                    unit.position.x + 3 * math.cos(angle),
                    unit.position.y + 3 * math.sin(angle),
                )
            )
            if not b.in_pathing_grid(spot):
                continue
            gap = min(e.distance_to(spot) for e in threats)
            score = gap - 0.15 * spot.distance_to(b.start_location)
            if best is None or score > best[0]:
                best = (score, spot)
        unit.move(best[1] if best else b.start_location)

    def _avoid(self, unit, enemies, fighters) -> None:
        """질 싸움에서는 전투 병력을 피해 떨어진 일꾼과 건물만 친다."""
        hot = [
            e
            for e in fighters
            if e.distance_to(unit)
            < 2.6 + e.ground_range + (1.2 if e.ground_range < 1 else 0.6)
        ]
        if hot:
            self._flee(unit, hot)
            return
        reach = fighters[0].ground_range
        workers = [
            e
            for e in enemies
            if e.type_id in WORKERS
            and min(e.distance_to(f) for f in fighters) > 2.5 + reach
        ]
        if workers:
            target = min(
                workers, key=lambda e: e.distance_to(unit) + _toughness(e) / 20
            )
            if unit.order_target != target.tag:
                unit.attack(target)
            return
        structures = self.bot.enemy_structures.filter(
            lambda s: (
                not s.is_flying
                and min(s.distance_to(f) for f in fighters) > 7 + reach
            )
        )
        if structures:
            if not (unit.is_attacking and isinstance(unit.order_target, int)):
                unit.attack(
                    min(
                        structures,
                        key=lambda s: _toughness(s) / 200 + s.distance_to(unit) / 5,
                    )
                )
        elif min(f.distance_to(unit) for f in fighters) < self.SIGHT:
            self._flee(unit, fighters)

    def _raze(self, unit, enemies, spawn) -> None:
        """주변에 적이 없으면 일꾼, 본진 건물, 남은 건물, 안 보이는 확장 순으로 찾는다."""
        b = self.bot
        structures = b.enemy_structures.filter(lambda s: not s.is_flying)
        workers = [
            e
            for e in enemies
            if e.type_id in WORKERS
            and e.distance_to(unit) < 25
            and e.distance_to(spawn) < self.WORKER_CHASE
        ]
        if workers:
            unit.attack(min(workers, key=lambda e: e.distance_to(unit)).position)
        elif unit.distance_to(spawn) > 8 and not b.is_visible(spawn):
            unit.attack(spawn)
        elif structures:
            # 본진 건물을 먼저 부수면 복구가 끝나고 새 일꾼도 부대 옆에서 나온다.
            hall = next(
                (
                    s
                    for s in structures
                    if s.type_id in HALLS and s.distance_to(spawn) < 12
                ),
                None,
            )
            goal = hall or structures.closest_to(unit)
            busy = unit.is_attacking and isinstance(unit.order_target, int)
            if unit.order_target != goal.tag and (hall or not busy):
                unit.attack(goal)
        elif unit.is_idle or unit.distance_to(spawn) < 6:
            hidden = [p for p in b.expansion_locations_list if not b.is_visible(p)]
            unit.attack(min(hidden, key=lambda p: p.distance_to(unit), default=spawn))

    def _wait_for_drones(self, unit, drones, near, spawn) -> bool:
        b = self.bot
        if (
            unit.type_id != Unit.ZERGLING
            or not drones
            or (self.contact is not None and b.time - self.contact >= self.DRONE_LEAD)
            or min(e.distance_to(unit) for e in near) <= 2
        ):
            return False
        lead = min(drones, key=lambda d: d.distance_to(spawn))
        if unit.distance_to(spawn) >= lead.distance_to(spawn) + 3:
            unit.move(lead.position)
        elif self.contact is None:
            unit.move(b.start_location)
        else:
            unit.hold_position()
        return True

    def _step_back(self, unit, near) -> bool:
        """방금 때린 일벌레는 자원을 캐러 가는 척하며 아군 사이로 빠져나온다."""
        if (
            unit.type_id != Unit.DRONE
            or unit.weapon_cooldown <= self.STEP_BACK_COOLDOWN
            or not any(
                e.distance_to(unit) < unit.radius + e.radius + self.STEP_BACK_GAP
                for e in near
            )
        ):
            return False
        patch = self.bot.mineral_field.closest_to(self.bot.start_location)
        if unit.order_target != patch.tag:
            unit.gather(patch)
        return True

    def _engage(self, unit, near, aim, settings) -> None:
        reach = unit.ground_range + unit.radius + 0.1
        in_reach = [e for e in near if e.distance_to(unit) <= reach + e.radius]
        if self._walk_around(unit, in_reach, near):
            return
        if in_reach:
            target = min(
                in_reach,
                key=lambda e: (
                    _toughness(e)
                    + (settings.fighter_health if e.type_id not in WORKERS else 0),
                    e.tag,
                ),
            )
        else:
            target = min(
                near,
                key=lambda e: (
                    e.distance_to(unit)
                    + _toughness(e) / 40
                    + 0.4 * (aim[e.tag] - (unit.order_target == e.tag))
                    + (settings.fighter_distance if e.type_id not in WORKERS else 0)
                ),
            )
        if unit.order_target == target.tag:
            return
        if settings.spread_targets:
            aim[unit.order_target] -= 1
            aim[target.tag] += 1
        unit.attack(target)

    def _walk_around(self, unit, in_reach, near) -> bool:
        """아군 뒤에 막혀 아무도 때리지 못하는 유닛은 적 일꾼의 반대편으로 돈다."""
        b = self.bot
        detour = self.detours.get(unit.tag)
        if detour:
            until, goal = detour
            arrived = unit.distance_to(goal) <= 1
            found = in_reach and b.time > until - self.DETOUR_TIME + 1
            if b.time < until and not arrived and not found:
                if not unit.is_moving:
                    unit.move(goal)
                return True
            self.detours.pop(unit.tag)
            self.stuck.pop(unit.tag, None)
        since, place = self.stuck.get(unit.tag, (None, None))
        if (
            in_reach
            or unit.weapon_cooldown > 0
            or since is None
            or unit.distance_to(place) > 0.8
        ):
            self.stuck[unit.tag] = (b.time, unit.position)
            return False
        workers = [e for e in near if e.type_id in WORKERS and e.distance_to(unit) < 7]
        if b.time - since < 0.8 or len(workers) < 4:
            return False
        goal = self._far_side(unit, workers)
        if goal is None:
            self.stuck[unit.tag] = (b.time, unit.position)
            return False
        self.detours[unit.tag] = (b.time + self.DETOUR_TIME, goal)
        unit.move(goal)
        return True

    def _far_side(self, unit, workers):
        b = self.bot
        x = sum(e.position.x for e in workers) / len(workers)
        y = sum(e.position.y for e in workers) / len(workers)
        ahead = math.atan2(y - unit.position.y, x - unit.position.x)
        side = 1 if (unit.tag >> 18) % 2 else -1
        for turn in (0, side * 0.7, -side * 0.7, side * 1.3, -side * 1.3):
            spot = Point2(
                (x + 4.5 * math.cos(ahead + turn), y + 4.5 * math.sin(ahead + turn))
            )
            around = [spot.offset(step) for step in ((1, 0), (-1, 0), (0, 1), (0, -1))]
            if all(b.in_pathing_grid(p) for p in [spot, *around]):
                return spot
        return None
