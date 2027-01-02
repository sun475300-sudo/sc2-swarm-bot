"""초반 공격이 끝난 뒤 본진 수비와 바퀴 부대의 집결, 진격, 수색."""

import math

from sc2.ids.unit_typeid import UnitTypeId as Unit

from strategy.rush_fight import BYSTANDERS, WORKERS

# 전력으로 세지 않는 유닛
IGNORED = BYSTANDERS | {
    Unit.CREEPTUMOR,
    Unit.KD8CHARGE,
    Unit.AUTOTURRET,
    Unit.OBSERVER,
}
# 초당 피해와 체력을 곱한 값의 제곱근. 바퀴 하나가 1이다.
STRENGTH = {
    Unit.ROACH: 1,
    Unit.ZERGLING: 0.45,
    Unit.QUEEN: 1.1,
    Unit.HYDRALISK: 1.1,
    Unit.RAVAGER: 1.2,
    Unit.BANELING: 0.8,
    Unit.LURKERMP: 2,
    Unit.ZEALOT: 1.2,
    Unit.ADEPT: 0.9,
    Unit.STALKER: 1.05,
    Unit.SENTRY: 0.7,
    Unit.IMMORTAL: 3,
    Unit.COLOSSUS: 2.6,
    Unit.ARCHON: 3,
    Unit.DARKTEMPLAR: 2,
    Unit.HIGHTEMPLAR: 0.6,
    Unit.VOIDRAY: 1.8,
    Unit.ORACLE: 0.8,
    Unit.PHOENIX: 0.3,
    Unit.MARINE: 0.55,
    Unit.MARAUDER: 1.15,
    Unit.REAPER: 0.6,
    Unit.HELLION: 0.7,
    Unit.HELLIONTANK: 1.1,
    Unit.SIEGETANK: 1.5,
    Unit.SIEGETANKSIEGED: 2.6,
    Unit.CYCLONE: 1.5,
    Unit.THOR: 4,
    Unit.BANSHEE: 1.6,
    Unit.WIDOWMINE: 0.8,
    Unit.WIDOWMINEBURROWED: 1.2,
    Unit.GHOST: 0.8,
    Unit.MUTALISK: 0.9,
    Unit.SPINECRAWLER: 2.2,
    Unit.PHOTONCANNON: 2,
    Unit.BUNKER: 2.4,
    Unit.PLANETARYFORTRESS: 5,
    Unit.SHIELDBATTERY: 0.8,
    Unit.PROBE: 0.28,
    Unit.SCV: 0.3,
    Unit.DRONE: 0.28,
    Unit.MULE: 0,
}
DEFAULT_STRENGTH = 1.2


def power(unit) -> float:
    """남은 체력까지 반영한 유닛 하나의 전력."""
    share = (unit.health + unit.shield) / max(1, unit.health_max + unit.shield_max)
    return STRENGTH.get(unit.type_id, DEFAULT_STRENGTH) * math.sqrt(max(0.05, share))


class RushArmy:
    """바퀴 8기가 모이면 집결지를 거쳐 진격하고 밀리면 다시 모인다."""

    ATTACK_SIZE = 8
    REINFORCEMENT_SIZE = 4
    RETREAT = 0.6
    ADVANCE = 1.15
    # 바퀴는 재장전이 이보다 많이 남았을 때만 움직인다(게임 루프).
    RELOAD = 0.25 * 22.4

    def __init__(self, bot):
        self.bot = bot
        self.stage = None
        self.attacking = False
        self.pushing = False
        self.front = set()

    def step(self, home, spawn, squad, seen) -> None:
        """초반 공격대(squad)를 뺀 병력을 지휘한다."""
        b = self.bot
        army = b.units.of_type({Unit.ROACH, Unit.ZERGLING}).tags_not_in(squad)
        ground = [
            e for e in b.enemy_units if e.type_id not in IGNORED and not e.is_flying
        ]
        near = [
            e for e in ground if any(e.distance_to(base) < 24 for base in b.townhalls)
        ]
        self.front.intersection_update(army.tags)
        self._defend_with_drones(home, army, near, squad)
        if not army:
            return

        natural = max(b.townhalls, key=lambda base: base.distance_to(b.start_location))
        gate = natural.position.towards(spawn, 7)
        reserve = [u for u in army if u.tag not in self.front]
        if not self.attacking:
            roaches = sum(u.type_id == Unit.ROACH for u in army)
            if roaches < self.ATTACK_SIZE or near:
                self._hold(army, near, gate)
                return
            self.attacking = True
            self.front = set(army.tags)
        front = [u for u in army if u.tag in self.front]
        if not near:
            ready = [u.tag for u in reserve if u.distance_to(gate) < 9]
            if len(ready) >= self.REINFORCEMENT_SIZE:
                self.front.update(ready)
        self._hold(reserve, near, gate)
        if front:
            self._advance(front, ground, spawn, seen)
        elif len(army) < self.ATTACK_SIZE:
            self.attacking = False

    def _defend_with_drones(self, home, army, near, squad) -> None:
        """부대가 없을 때 들어온 소수의 적은 일벌레가 막는다."""
        b = self.bot
        few = [e for e in near if e.distance_to(home) < 12]
        if (
            few
            and army.amount < 3
            and not b.structures(Unit.ROACHWARREN).ready
            and sum(power(e) for e in few) < 3
        ):
            target = min(few, key=lambda e: e.distance_to(home))
            needed = sum(power(e) / STRENGTH[Unit.DRONE] for e in few)
            guards = b.workers.sorted_by_distance_to(target)
            for worker in guards[: int(4 * needed / 3) + 1]:
                worker.attack(target)
            return
        for worker in b.workers:
            if worker.is_attacking and worker.tag not in squad:
                worker.gather(b.mineral_field.closest_to(home))

    def _hold(self, units, near, gate) -> None:
        if near:
            self._shoot(units, near)
            return
        for unit in units:
            if unit.distance_to(gate) > 6 and not unit.is_moving:
                unit.move(gate)

    def _advance(self, front, ground, spawn, seen) -> None:
        b = self.bot
        core = min(
            front, key=lambda u: sum(1 for o in front if o.distance_to(u) > 8)
        ).position
        group = [u for u in front if u.distance_to(core) < 14]
        close = [
            e
            for e in ground
            if e.distance_to(core) < 17
            and (e.type_id not in WORKERS or e.distance_to(core) < 9)
        ]
        close += [
            e
            for e in b.enemy_structures.ready
            if e.type_id in STRENGTH and e.distance_to(core) < 15
        ]
        if self.pushing:
            ours = sum(power(u) for u in group)
            theirs = sum(power(e) for e in close)
            if theirs > 1 and ours < self.RETREAT * theirs and ours < 30:
                self.pushing = False
                for unit in front:
                    unit.move(self.stage)
                return
            self._push(front, group, close, core, spawn)
        else:
            self._gather(front, group, close, core, seen)
        for unit in front:
            if unit.distance_to(core) >= 14:
                unit.attack(core)

    def _gather(self, front, group, close, core, seen) -> None:
        """집결지에 거의 다 모였고 최근에 본 적보다 강하면 진격한다."""
        if close:
            self._shoot(group, close)
        else:
            for unit in group:
                if unit.distance_to(self.stage) > 5 and not unit.is_attacking:
                    unit.attack(self.stage)
        known = sum(
            strength
            for when, strength, flying in seen.values()
            if self.bot.time - when < 60 and not flying
        )
        self.pushing = (
            core.distance_to(self.stage) < 12
            and len(group) >= 0.85 * len(front)
            and len(front) >= self.ATTACK_SIZE - 2
            and sum(power(u) for u in front) > self.ADVANCE * known
        )

    def _push(self, front, group, close, core, spawn) -> None:
        if close:
            self._shoot(group, close)
            return
        goal = self._goal(core, spawn)
        scattered = len(group) < 0.7 * len(front)
        for unit in group:
            order = unit.order_target
            if scattered and unit.distance_to(core) > 4:
                unit.attack(core)
            elif not (
                unit.is_attacking
                and (isinstance(order, int) or order and order.distance_to(goal) < 3)
            ):
                unit.attack(goal)

    def _goal(self, core, spawn):
        b = self.bot
        structures = b.enemy_structures.filter(lambda s: not s.is_flying)
        if structures:
            return structures.closest_to(core).position
        if not b.is_visible(spawn):
            return spawn
        hidden = [p for p in b.expansion_locations_list if not b.is_visible(p)]
        return min(hidden, key=lambda p: p.distance_to(core), default=spawn)

    def _shoot(self, units, enemies) -> None:
        for unit in units:
            reach = unit.ground_range + unit.radius
            in_reach = [
                e for e in enemies if e.distance_to(unit) <= reach + e.radius + 0.1
            ]
            if unit.weapon_cooldown > self.RELOAD and unit.type_id == Unit.ROACH:
                if not in_reach:
                    closest = min(enemies, key=lambda e: e.distance_to(unit))
                    unit.move(closest.position)
                continue
            if in_reach:
                target = min(in_reach, key=self._kill_order)
            else:
                target = min(
                    enemies,
                    key=lambda e: (
                        e.distance_to(unit)
                        + (4 if e.type_id in WORKERS else 0)
                        + (3 if e.is_structure else 0)
                    ),
                )
            if unit.order_target != target.tag:
                unit.attack(target)

    @staticmethod
    def _kill_order(enemy):
        """적은 피해로 적의 화력을 가장 많이 줄이는 순서."""
        strength = STRENGTH.get(enemy.type_id, DEFAULT_STRENGTH)
        return (
            enemy.type_id in WORKERS or enemy.is_structure,
            (enemy.health + enemy.shield) / max(0.1, strength),
            enemy.tag,
        )
