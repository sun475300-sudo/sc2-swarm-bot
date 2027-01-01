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
