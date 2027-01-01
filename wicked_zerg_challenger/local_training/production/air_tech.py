"""대공 건물의 선행 기술과 번식지 변이 명령을 한 곳에서 확인한다."""

from sc2.ids.ability_id import AbilityId
from sc2.ids.unit_typeid import UnitTypeId as Unit


def lair_ready(bot) -> bool:
    return bot.structures(Unit.LAIR).ready.exists or bot.structures(Unit.HIVE).ready.exists


def spire_started(bot) -> bool:
    return bool(
        bot.structures(Unit.SPIRE).exists
        or bot.structures(Unit.GREATERSPIRE).exists
        or bot.already_pending(Unit.SPIRE)
    )


def start_lair(bot) -> bool:
    morph = AbilityId.UPGRADETOLAIR_LAIR
    if (
        bot.structures(Unit.LAIR).exists
        or bot.structures(Unit.HIVE).exists
        or bot.already_pending(Unit.LAIR)
        or not bot.structures(Unit.SPAWNINGPOOL).ready.exists
        or not bot.can_afford(Unit.LAIR)
        or any(action.ability == morph for action in getattr(bot, "actions", ()))
    ):
        return False
    for hatch in bot.structures(Unit.HATCHERY).ready.idle:
        if hatch.tag not in bot.unit_tags_received_action:
            return hatch(morph, subtract_cost=True) is True
    return False


class FirstMutalisk:
    """둥지탑을 지은 오프닝의 첫 생산 한 건만 일반 생산 관리자에게 넘긴다."""

    def __init__(self, deadline):
        self.deadline = deadline

    def needed(self, bot):
        if bot.time >= self.deadline:
            return False
        if bot.units(Unit.MUTALISK) or bot.already_pending(Unit.MUTALISK):
            self.deadline = 0
            return False
        return bot.supply_workers >= 12 and bot.supply_left >= 2

    def ready(self, bot):
        return (
            self.needed(bot)
            and bot.structures(Unit.SPIRE).ready.exists
            and bot.can_afford(Unit.MUTALISK)
        )

    def _can_wait_for_air(self, controller):
        b = controller.bot
        return not controller.blackboard.production_queue[0] and not any(
            e.is_visible
            and e.can_attack_ground
            and any(e.distance_to(base) < 18 for base in b.townhalls)
            for e in b.enemy_units
        )

    def reserves_gas(self, controller):
        b = controller.bot
        return (
            b.vespene < 200
            and self.needed(b)
            and b.structures(Unit.SPIRE).exists
            and self._can_wait_for_air(controller)
        )

    def handoff(self, controller):
        if not self.ready(controller.bot) or not self._can_wait_for_air(controller):
            return
        if controller.train_available(Unit.MUTALISK):
            self.deadline = 0
