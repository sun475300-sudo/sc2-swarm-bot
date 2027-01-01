"""첫 저글링 부대가 관문에 전력을 공급하는 수정탑을 찾는다."""

from sc2.ids.unit_typeid import UnitTypeId as Unit


class GatewayPressure:
    END_TIME = 135
    POWER_RADIUS = 6.5

    def __init__(self):
        self.tag = None
        self.target = None
        self.scouting = False

    def observe(self, bot, spawn, active):
        approaching = self.scouting
        self.target = None
        self.scouting = False
        if not active or bot.time > self.END_TIME:
            return

        structures = [
            s for s in bot.enemy_structures if s.is_visible and s.distance_to(spawn) < 20
        ]
        pylons = [s for s in structures if s.type_id == Unit.PYLON and s.is_ready]
        sources = [
            [p for p in pylons if gate.distance_to(p) < self.POWER_RADIUS]
            for gate in structures
            if gate.type_id == Unit.GATEWAY
        ]
        self.target = self._power_source(sources, pylons)
        if self.target is not None:
            self.tag = self.target.tag
        elif self.tag is None:
            # 연결체가 먼저 보여도 관문 뒤의 전력원은 아직 시야 밖일 수 있다.
            known = any(s.type_id == Unit.NEXUS for s in structures)
            self.scouting = not any(sources) and (
                (approaching and bool(pylons))
                or (not known and not bot.is_visible(spawn))
            )

    def _power_source(self, sources, pylons):
        # 다른 수정탑에서도 전력을 받는 관문은 파괴 효과에 포함하지 않는다.
        scores = {p.tag: 0 for p in pylons}
        for power in sources:
            if len(power) == 1:
                scores[power[0].tag] += 1
        if self.tag is not None:
            return next((p for p in pylons if p.tag == self.tag and scores[p.tag]), None)
        return max(
            (p for p in pylons if scores[p.tag]),
            key=lambda p: scores[p.tag],
            default=None,
        )

    def direct(self, unit, spawn, goal):
        if self.tag is not None and self.target is None:
            if unit.order_target == self.tag:
                return unit.attack(goal) is not False
            return False
        if self.target is None and not self.scouting:
            return False
        distance = unit.distance_to(spawn)
        if distance >= 38:
            return False
        if self.target is not None:
            return unit.order_target == self.tag or unit.attack(self.target) is not False
        if distance > 6:
            return unit.is_moving or unit.move(spawn) is not False
        return False
