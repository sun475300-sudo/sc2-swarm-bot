"""첫 저글링 부대가 관문에 전력을 공급하는 수정탑을 찾는다."""

from sc2.ids.unit_typeid import UnitTypeId as Unit
from sc2.position import Point2


class GatewayPressure:
    SCOUT_UNTIL = 127
    END_TIME = 135
    FINISH_GRACE = 6
    FOLLOW_UNTIL = 184
    POWER_RADIUS = 6.5

    def __init__(self):
        self.tag = None
        self.target = None
        self.scouting = False
        self.scout_gate = None
        self.guards = None
        self.breached = False
        self.duels = {}

    def observe(self, bot, spawn, army, active):
        approaching = self.scouting
        engaged = self.target is not None
        finishing = bot.time > self.END_TIME
        self.target = None
        self.scouting = False
        self.scout_gate = None
        self.guards = None
        if not active:
            return
        if engaged and self.tag in getattr(bot.state, "dead_units", ()):
            self.breached = True
        if self.breached:
            if bot.time <= self.FOLLOW_UNTIL:
                self.guards = self._defenders(bot)
            return
        if finishing and not engaged:
            return
        if bot.time > self.END_TIME + self.FINISH_GRACE:
            return

        structures = [
            s
            for s in bot.enemy_structures
            if s.is_visible and s.distance_to(spawn) < 20
        ]
        pylons = [s for s in structures if s.type_id == Unit.PYLON and s.is_ready]
        gates = [s for s in structures if s.type_id == Unit.GATEWAY]
        sources = [
            [p for p in pylons if gate.distance_to(p) < self.POWER_RADIUS]
            for gate in gates
        ]
        target = self._power_source(sources, pylons)
        if finishing and not self._can_finish(target, army):
            return
        self.target = target
        if self.target is not None:
            self.tag = self.target.tag
            self.guards = self._escort_targets(bot, spawn, army)
        elif self.tag is None and not any(sources):
            # 연결체로 직진하면 관문 뒤의 전력원이 시야에 들어오지 않을 수 있다.
            self.scout_gate = self._scout_gate(bot, spawn, army, gates)
            known = any(s.type_id == Unit.NEXUS for s in structures)
            self.scouting = (
                self.scout_gate is not None
                or (approaching and bool(pylons))
                or (not known and not bot.is_visible(spawn))
            )

    def _scout_gate(self, bot, spawn, army, gates):
        if not gates or bot.time > self.SCOUT_UNTIL:
            return None
        approaching = sum(
            u.type_id == Unit.ZERGLING and u.distance_to(spawn) < 38 for u in army
        )
        if approaching < 3:
            return None
        return min(gates, key=bot.townhalls.first.distance_to).position

    @staticmethod
    def _can_finish(target, army):
        # 남은 내구도가 1/5 이하이고 실제로 붙어서 치던 병력이 있어야 한다.
        if target is None or 5 * (target.health + target.shield) > (
            target.health_max + target.shield_max
        ):
            return False
        return any(
            u.order_target == target.tag and u.distance_to(target) < 3 for u in army
        )

    def _power_source(self, sources, pylons):
        # 다른 수정탑에서도 전력을 받는 관문은 파괴 효과에 포함하지 않는다.
        scores = {p.tag: 0 for p in pylons}
        for power in sources:
            if len(power) == 1:
                scores[power[0].tag] += 1
        if self.tag is not None:
            return next(
                (p for p in pylons if p.tag == self.tag and scores[p.tag]), None
            )
        return max(
            (p for p in pylons if scores[p.tag]),
            key=lambda p: scores[p.tag],
            default=None,
        )

    def _escort_targets(self, bot, spawn, army):
        # 입구 쪽 수정탑에 일벌레가 먼저 붙으면 뒤의 저글링이 공격하지 못한다.
        home = bot.townhalls.first
        if self.target.distance_to(home) + 3 > spawn.distance_to(home):
            return None
        nearby = sum(
            u.type_id == Unit.ZERGLING and u.distance_to(self.target) < 24 for u in army
        )
        if nearby < 3:
            return None
        return self._defenders(bot)

    @staticmethod
    def _defenders(bot):
        return [
            e
            for e in bot.enemy_units
            if e.is_visible
            and not e.is_flying
            and e.type_id in {Unit.ZEALOT, Unit.ADEPT, Unit.STALKER}
        ]

    def _escort(self, worker, goal):
        enemy = min(self.guards, key=worker.distance_to, default=None)
        if enemy is not None and worker.distance_to(enemy) < 3:
            return worker.order_target == enemy.tag or worker.attack(enemy) is not False
        order = worker.order_target
        if (
            worker.is_attacking
            and isinstance(order, Point2)
            and order.distance_to(goal) < 2
        ):
            return True
        return worker.attack(goal) is not False

    def _follow_up(self, unit, spawn, goal):
        previous = self.duels.pop(unit.tag, None)
        if self.guards and unit.distance_to(spawn) < 28:
            defender = min(self.guards, key=unit.distance_to)
            if unit.distance_to(defender) < 6:
                if unit.order_target != defender.tag and unit.attack(defender) is False:
                    return False
                self.duels[unit.tag] = defender.tag
                return True
        if unit.order_target == self.tag or (
            previous is not None and unit.order_target == previous
        ):
            return unit.attack(goal) is not False
        return False

    def direct(self, unit, spawn, goal):
        if self.tag is not None and self.target is None:
            return self._follow_up(unit, spawn, goal)
        if self.target is None and not self.scouting:
            return False
        distance = unit.distance_to(spawn)
        if distance >= 38:
            return False
        if self.target is not None:
            if (
                self.guards is not None
                and unit.type_id == Unit.DRONE
                and unit.distance_to(self.target) <= 12
            ):
                return self._escort(unit, goal)
            return (
                unit.order_target == self.tag or unit.attack(self.target) is not False
            )
        if self.scout_gate is not None and unit.distance_to(self.scout_gate) > 3:
            return self._approach(unit, self.scout_gate)
        if distance > 6:
            return self._approach(unit, spawn)
        return False

    @staticmethod
    def _approach(unit, destination):
        if unit.is_moving:
            order = unit.order_target
            if not isinstance(order, Point2) or order.distance_to(destination) < 1:
                return True
        return unit.move(destination) is not False
