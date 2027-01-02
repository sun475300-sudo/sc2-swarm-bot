"""초반 일꾼 러시 방어. 러시 동안 일벌레 명령은 이 모듈 한 곳에서만 내린다."""

from sc2.ids.ability_id import AbilityId
from sc2.ids.unit_typeid import UnitTypeId

RAIDERS = {UnitTypeId.PROBE, UnitTypeId.SCV, UnitTypeId.DRONE, UnitTypeId.MULE}
# 일벌레를 옮기거나 싸우게 하는 명령. 건물 짓기는 여기에 없으므로 막지 않는다.
STEERING = {
    AbilityId.MOVE,
    AbilityId.MOVE_MOVE,
    AbilityId.ATTACK,
    AbilityId.ATTACK_ATTACK,
    AbilityId.HARVEST_GATHER,
    AbilityId.HARVEST_GATHER_DRONE,
    AbilityId.HARVEST_RETURN,
    AbilityId.HARVEST_RETURN_DRONE,
    AbilityId.STOP,
    AbilityId.STOP_STOP,
    AbilityId.PATROL,
    AbilityId.PATROL_PATROL,
    AbilityId.HOLDPOSITION,
    AbilityId.HOLDPOSITION_HOLD,
}


class WorkerRushDefense:
    LAST_START = 180  # 이 시각(초) 이후에는 새로 시작하지 않는다
    MIN_RAIDERS = 4  # 정찰 일꾼 한두 기에는 반응하지 않는다
    START_RADIUS = 18
    HOLD_RADIUS = 20
    WEAK_HEALTH = 10

    def __init__(self, bot):
        self.bot = bot
        self.active = False
        self._commanding = False

    def _home(self):
        """본진. 기지 목록의 순서는 경기 중에 바뀌므로 첫 번째 것을 쓰지 않는다."""
        return min(
            self.bot.townhalls,
            key=lambda base: base.distance_to(self.bot.start_location),
            default=None,
        )

    def _raiders(self, radius):
        home = self._home()
        if home is None:
            return []
        return [
            e
            for e in self.bot.enemy_units
            if e.type_id in RAIDERS and e.distance_to(home) < radius
        ]

    def on_step(self):
        raiders = self._raiders(self.HOLD_RADIUS if self.active else self.START_RADIUS)
        if not self.active:
            if self.bot.time > self.LAST_START or len(raiders) < self.MIN_RAIDERS:
                return
            self.active = True
        # 건강한 일벌레만으로 적보다 많지 않으면 약한 일벌레도 끝까지 싸운다.
        healthy = sum(drone.health > self.WEAK_HEALTH for drone in self.bot.workers)
        weak_may_leave = healthy > len(raiders)
        self._commanding = True
        try:
            for drone in self.bot.workers:
                if self._is_builder(drone):
                    continue
                weak = drone.health <= self.WEAK_HEALTH
                if raiders and not (weak and weak_may_leave):
                    self._fight(drone, raiders)
                else:
                    self._mine(drone, raiders)
        finally:
            self._commanding = False
        self.active = bool(raiders)

    def allows(self, action) -> bool:
        """러시 동안 다른 관리자가 일벌레를 움직이는 명령은 내보내지 않는다."""
        return (
            not self.active
            or self._commanding
            or action.unit.type_id != UnitTypeId.DRONE
            or action.ability not in STEERING
        )

    @staticmethod
    def _is_builder(drone) -> bool:
        """건물을 지으러 가는 일벌레에 새 명령을 내리면 건설이 취소된다."""
        return any(
            order.ability.exact_id.name.startswith("ZERGBUILD_")
            for order in drone.orders
        )

    def _fight(self, drone, raiders):
        reach = drone.radius + drone.ground_range
        near = [e for e in raiders if drone.distance_to(e) <= reach + e.radius]
        if near:
            target = min(near, key=lambda e: e.health + e.shield)
        else:
            target = min(raiders, key=lambda e: e.distance_to(drone))
        if not (drone.is_attacking and drone.order_target == target.tag):
            drone.attack(target)

    def _mine(self, drone, raiders):
        """약한 일벌레는 적에게서 가장 먼 광물로 보낸다. 채광 중에는 유닛을 통과한다."""
        home = self._home()
        fields = [
            m for m in self.bot.mineral_field if home and m.distance_to(home) < 10
        ]
        if not fields:
            return
        if raiders:
            field = max(
                fields, key=lambda m: min(m.distance_to(e) for e in raiders)
            )
        else:
            field = min(fields, key=lambda m: m.distance_to(drone))
        if drone.order_target != field.tag:
            drone.gather(field)
