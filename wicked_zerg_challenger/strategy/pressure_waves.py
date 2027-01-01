"""전진한 바퀴의 교전 결과로 다음 증원 시기를 정한다."""

from sc2.data import Race
from sc2.ids.unit_typeid import UnitTypeId as Unit


class PressureWaves:
    ROACH_MINERALS = 75

    def __init__(self, bot):
        self.bot = bot
        self.screen_until = 0.0
        self.front = set()
        self.crossed = set()
        self.progress = 0
        self.army = 0
        self.wiped = False

    def sent(self, squad):
        if self.bot.enemy_race != Race.Protoss:
            return
        self.front = {u.tag for u in squad if u.type_id == Unit.ROACH}
        self.crossed.clear()
        self.wiped = False
        score = self.bot.state.score
        self.progress = score.killed_minerals_economy + score.killed_value_structures
        self.army = score.killed_minerals_army

    def observe(self, army, spawn):
        if not self.front:
            return
        b = self.bot
        score = b.state.score
        progress = score.killed_minerals_economy + score.killed_value_structures
        trade = score.killed_minerals_army - self.army
        if progress > self.progress or trade >= len(self.front) * self.ROACH_MINERALS:
            self.front.clear()
            return

        survivors = [u for u in army if u.tag in self.front]
        home = b.townhalls.first
        self.crossed.update(
            u.tag for u in survivors if u.distance_to(spawn) < u.distance_to(home)
        )
        if not survivors:
            # 본진을 지키다 잃은 부대와 상대 진영에서 전멸한 부대를 구분한다.
            if len(self.crossed) * 2 > len(self.front):
                self.wiped = True
            else:
                self.front.clear()

    def waiting_for_result(self, guards, wave, lings):
        if self.bot.time < self.screen_until and lings < wave:
            return True
        if not self.front:
            return False
        return not self.wiped or guards < 2 * wave

    def _outgunned(self, roach, enemies):
        marauders = 0
        for enemy in enemies:
            distance = roach.distance_to(enemy)
            if enemy.type_id == Unit.SIEGETANKSIEGED and 4 < distance <= 14:
                return True
            if distance <= 10:
                if enemy.type_id == Unit.SIEGETANK and distance > 4:
                    return True
                if enemy.type_id == Unit.MARAUDER:
                    marauders += 1
        return marauders >= 2

    def recall(self, army, deployed, wait, wave):
        b = self.bot
        if b.enemy_race != Race.Terran or not deployed:
            return
        counters = [
            e
            for e in b.enemy_units
            if e.is_visible
            and e.type_id in {Unit.MARAUDER, Unit.SIEGETANK, Unit.SIEGETANKSIEGED}
            and all(e.distance_to(base) >= 18 for base in b.townhalls)
        ]
        if not counters:
            return

        roaches = [u for u in army if u.type_id == Unit.ROACH and u.tag in deployed]
        lings = [u for u in army if u.type_id == Unit.ZERGLING and u.tag in deployed]
        for roach in roaches:
            if not self._outgunned(roach, counters):
                continue
            if sum(ling.distance_to(roach) < 10 for ling in lings) >= wave:
                continue
            self.screen_until = b.time + wait
            for unit in roaches:
                if unit.tag not in b.unit_tags_received_action:
                    if unit.move(b.townhalls.first.position) is False:
                        continue
                deployed.discard(unit.tag)
            return

    def screen_shortage(self, deployed, wave):
        b = self.bot
        if b.time >= self.screen_until:
            return 0
        lings = len(b.units(Unit.ZERGLING).tags - deployed)
        return max(0, wave - lings - 2 * b.already_pending(Unit.ZERGLING))
