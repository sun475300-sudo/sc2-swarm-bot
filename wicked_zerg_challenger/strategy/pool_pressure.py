"""내장 AI 대전에서 선택하는 12일벌 산란못 오프닝."""

from sc2.data import Race
from sc2.ids.ability_id import AbilityId
from sc2.ids.buff_id import BuffId
from sc2.ids.unit_typeid import UnitTypeId as Unit
from sc2.position import Point2

from strategy.gateway_pressure import GatewayPressure
from strategy.pressure_recovery import PressureRecovery
from strategy.pressure_waves import PressureWaves


class PoolPressure:
    STEP = 12
    END_TIME = 540
    WORKER_TARGET = 12
    # 호위 출발 시각(초), 본진에 남길 최소 일벌레 수
    ESCORT_PLAN = {Race.Terran: (74, 5), Race.Zerg: (78, 7), Race.Protoss: (78, 7)}
    ESCORT_REBUILD_AT = 210
    RECOVERY_AT = 180
    WAVE_SIZE = 6
    REINFORCEMENT_SIZE = 4
    HOME_GUARDS = 4
    ZERG_ROACH_WAVE = 12
    ZERG_RALLY_TIMEOUT = 224
    MAX_WAIT = 32
    DEFENSE_GRACE = 2

    def __init__(self, bot):
        self.bot = bot
        self.spawn = bot.enemy_start_locations[0]
        self.escorts = set()
        self.unreplaced_escorts = 0
        self.stagger_replacements = False
        self.escort_sent = False
        self.attacking = False
        self.deployed = set()
        self.reserve_since = None
        self.base_health = {}
        self.natural_since = None
        self.escort_health = {}
        self.defend_until = {}
        self.marine_until = 0
        self.intercepts = {}
        self.spawn_cleared = False
        self.search_target = None
        self.search_index = 0
        self.search_until = 0.0
        self.last_inject = {}
        self.recovery = PressureRecovery(bot)
        self.waves = PressureWaves(bot)
        self.gateway = GatewayPressure()

    async def on_step(self) -> bool:
        """오프닝 중에는 생산과 진군을 함께 관리하고 이후 기존 관리자에게 넘긴다."""
        b = self.bot
        if not b.townhalls or b.time >= self.END_TIME:
            controller = getattr(b, "production_controller", None)
            if controller is not None and b.townhalls:
                controller.first_muta = self.recovery.first_muta
            return False
        if self.attacking and not self.spawn_cleared and not self.recovery.active:
            self.recovery.observe(self.RECOVERY_AT, self.WAVE_SIZE, self.MAX_WAIT)
        await self._produce()
        self._assign_workers()
        self._advance()
        return True

    def _train(self, producer, kind) -> bool:
        b = self.bot
        if producer.tag in b.unit_tags_received_action or not b.can_afford(kind):
            return False
        return producer.train(kind) is not False

    async def _produce(self):
        b = self.bot
        home = b.townhalls.first
        pools = b.structures(Unit.SPAWNINGPOOL)
        if not pools and not b.already_pending(Unit.SPAWNINGPOOL):
            if b.can_afford(Unit.SPAWNINGPOOL) and b.workers:
                await b.build(
                    Unit.SPAWNINGPOOL,
                    near=home.position.towards(b.game_info.map_center, 5),
                    placement_step=1,
                    random_alternative=False,
                )
            return

        pool_ready = bool(pools.ready)
        queens = b.units(Unit.QUEEN)
        self._inject(queens)
        if (
            pool_ready
            and b.time > 65
            and not queens
            and not b.already_pending(Unit.QUEEN)
            and home.is_idle
            and b.supply_left >= 2
        ):
            if not self._train(home, Unit.QUEEN):
                if b.units(Unit.ZERGLING).amount >= 6 and b.minerals < 150:
                    return

        if pool_ready and self.recovery.active:
            if await self.recovery.prepare(home, self.escorts):
                return
            if not self.spawn_cleared and await self.recovery.guard_minerals(
                home, self.escorts
            ):
                return
            if b.enemy_race == Race.Zerg and await self.recovery.air_transition(
                home, self._safe_recovery_budget(home), self.MAX_WAIT, self.escorts
            ):
                return
            if b.enemy_race == Race.Terran and b.townhalls.amount == 1:
                if not await self._reserve_natural(home):
                    self._train_larvae(pool_ready)
                return
        self.natural_since = None
        self._train_larvae(pool_ready)
        if not pool_ready and b.enemy_race in {Race.Protoss, Race.Terran, Race.Zerg}:
            return
        if (
            b.minerals >= 340
            and b.townhalls.amount < 3
            and not b.already_pending(Unit.HATCHERY)
        ):
            await b.expand_now()

    def _safe_recovery_budget(self, home):
        b = self.bot
        # 추출장 안의 일벌레도 보급량에 포함된다. 살아 있는 호위만 제외한다.
        home_workers = b.supply_workers - len(b.workers.tags & self.escorts)
        if (
            not home.is_ready
            or home_workers < self.recovery.WORKER_TARGET
            or (b.already_pending(Unit.HATCHERY) and not b.structures(Unit.SPIRE).ready)
        ):
            return False
        guards = b.units(Unit.ROACH).ready
        if len(guards) < self.HOME_GUARDS or not self._safe_to_invest(home):
            return False
        if self.recovery.air_work_remaining():
            return True
        at_home = sum(
            r.tag not in self.deployed and r.distance_to(home) < 15 for r in guards
        )
        return at_home >= self.HOME_GUARDS

    def _safe_to_invest(self, base):
        b = self.bot
        if base.health < self.base_health.get(base.tag, base.health):
            return False
        return b.time >= self.defend_until.get(base.tag, 0) and not any(
            e.is_visible and e.can_attack_ground and e.distance_to(base) < 18
            for e in b.enemy_units
        )

    def _natural_miners(self):
        b = self.bot
        if b.enemy_race != Race.Terran or b.townhalls.ready.amount < 2:
            return 0
        if b.units(Unit.ROACH).ready.amount < self.HOME_GUARDS:
            return 0
        if not all(self._safe_to_invest(base) for base in b.townhalls):
            return 0
        natural = b.townhalls.ready[1]
        return sum(patch.distance_to(natural) < 10 for patch in b.mineral_field)

    async def _reserve_natural(self, home):
        b = self.bot
        if not self._safe_recovery_budget(home):
            self.natural_since = None
            return False
        # 광물을 모으던 중 같은 바퀴들이 증원으로 출발하면 다음 프레임에 저축이 끊긴다.
        if not b.can_afford(Unit.HATCHERY):
            if self.natural_since is None:
                self.natural_since = b.time
            return b.time - self.natural_since < self.MAX_WAIT
        self.natural_since = None
        site = await b.get_next_expansion()
        if not site:
            return False
        return await b.build(
            Unit.HATCHERY,
            near=site,
            max_distance=10,
            placement_step=1,
            random_alternative=False,
        )

    def _worker_target(self) -> int:
        b = self.bot
        if self.escorts:
            fallen = self.escorts - b.workers.tags
            self.escorts.difference_update(fallen)
            self.unreplaced_escorts += len(fallen)
        if self.recovery.active:
            return self.recovery.WORKER_TARGET + self._natural_miners()
        if b.time < self.ESCORT_REBUILD_AT:
            return self.WORKER_TARGET - self.unreplaced_escorts
        if b.enemy_race != Race.Zerg or not self.unreplaced_escorts:
            return self.WORKER_TARGET

        # 완성된 일벌레만 호위 보충으로 계산해 이후 본진 손실을 즉시 복구한다.
        shortage = max(0, self.WORKER_TARGET - b.supply_workers)
        self.unreplaced_escorts = min(self.unreplaced_escorts, shortage)
        # 교전 중 시야가 끊겨도 이번 보충이 끝날 때까지 저글링 생산을 유지한다.
        if not self.unreplaced_escorts:
            self.stagger_replacements = False
        elif b.enemy_units(Unit.ROACH).visible.amount >= 2:
            self.stagger_replacements = True
        if self.stagger_replacements:
            immediate = self.WORKER_TARGET - self.unreplaced_escorts
            return max(immediate, b.supply_workers + 1)
        return self.WORKER_TARGET

    def _supply_buffer(self, pool_ready):
        b = self.bot
        # 첫 호위가 교전할 때는 남는 두 칸을 저글링 증원에 먼저 쓴다.
        gateway_attack = b.enemy_race == Race.Protoss and (
            self.gateway.scouting
            or self.gateway.target is not None
            or self.gateway.breached
        )
        if (
            pool_ready
            and (b.enemy_race == Race.Terran or gateway_attack)
            and self.escort_sent
            and self.attacking
            and self.deployed
            and not self.spawn_cleared
            and not self.recovery.active
            and b.time < self.RECOVERY_AT
        ):
            return 0
        return 2

    def _train_larvae(self, pool_ready):
        b = self.bot
        supply = b.supply_left
        buffer = self._supply_buffer(pool_ready)
        pending_overlords = b.already_pending(Unit.OVERLORD)
        workers = b.supply_workers + b.already_pending(Unit.DRONE)
        worker_target = self._worker_target()
        warren = self.recovery.active and b.structures(Unit.ROACHWARREN).ready
        guards = 0
        screen = self.waves.screen_shortage(self.deployed, self.WAVE_SIZE)
        if warren:
            guards = b.units(Unit.ROACH).amount + b.already_pending(Unit.ROACH)
        for larva in b.larva:
            if b.minerals < 50:
                break
            if larva.tag in b.unit_tags_received_action or not larva.is_ready:
                continue
            can_guard = warren and supply >= 2 and b.vespene >= 25
            urgent = (
                can_guard
                and workers >= self.WORKER_TARGET
                and guards < self.HOME_GUARDS
            )
            if workers < worker_target and supply >= 1 and not urgent:
                if self._train(larva, Unit.DRONE):
                    workers += 1
                    supply -= 1
                continue
            need_supply = supply <= buffer or b.supply_cap <= 14
            if need_supply and not pending_overlords and b.supply_cap < 200:
                if b.minerals < 100:
                    break
                if self._train(larva, Unit.OVERLORD):
                    pending_overlords += 1
                continue
            if not pool_ready or supply < 1:
                break
            if can_guard and (
                guards < self.HOME_GUARDS
                or (screen <= 0 and not self.recovery.reserve_gas)
            ):
                if not self._train(larva, Unit.ROACH):
                    break
                supply -= 2
                guards += 1
                continue
            if self._train(larva, Unit.ZERGLING):
                supply -= 1
                screen -= 2

    def _inject(self, queens):
        b = self.bot
        for queen in queens:
            if not queen.is_idle or queen.energy < 25:
                continue
            bases = [
                base
                for base in b.townhalls.ready
                if not base.has_buff(BuffId.QUEENSPAWNLARVATIMER)
                and b.time - self.last_inject.get(base.tag, -20) > 2
            ]
            if bases:
                base = min(bases, key=queen.distance_to)
                if queen(AbilityId.EFFECT_INJECTLARVA, base) is not False:
                    self.last_inject[base.tag] = b.time

    def _select_escort(self):
        b = self.bot
        plan = self.ESCORT_PLAN.get(b.enemy_race)
        if plan is None:
            return
        start, miners = plan
        if b.time < start:
            return
        if b.enemy_race in {Race.Protoss, Race.Zerg}:
            if self.attacking or not b.structures(Unit.SPAWNINGPOOL).ready:
                return
        if b.enemy_race == Race.Protoss and self._base_threat() is not None:
            return

        self.escort_sent = True
        limit = max(0, min(self.WORKER_TARGET, b.workers.amount) - miners)
        free = [w for w in b.workers if w.tag not in b.unit_tags_received_action]
        free.sort(key=lambda worker: worker.distance_to(self.spawn))
        self.escorts = {worker.tag for worker in free[:limit]}

    def _assign_workers(self):
        b = self.bot
        if not self.escort_sent:
            self._select_escort()

        if self.recovery.active:
            self.recovery.assign_gas(self.escorts)
        for worker in b.workers.idle:
            if (
                worker.tag not in self.escorts
                and worker.tag not in b.unit_tags_received_action
                and b.mineral_field
            ):
                worker.gather(b.mineral_field.closest_to(worker))

    def _target(self):
        b = self.bot
        structures = [
            s
            for s in b.enemy_structures
            if not s.is_flying
            and s.type_id not in {Unit.CREEPTUMORQUEEN, Unit.CREEPTUMORBURROWED}
        ]
        if structures:
            return min(structures, key=lambda s: s.distance_to(self.spawn)).position
        if not self.spawn_cleared and not b.is_visible(self.spawn):
            return self.spawn
        self.spawn_cleared = True
        if (
            self.search_target is None
            or b.is_visible(self.search_target)
            or b.time > self.search_until
        ):
            unseen = [p for p in b.expansion_locations_list if not b.is_visible(p)]
            if not unseen:
                self.search_target = None
                return self.spawn
            unseen.sort(key=lambda pos: pos.distance_to(self.spawn))
            self.search_target = unseen[self.search_index % len(unseen)]
            self.search_index += 1
            self.search_until = b.time + 17
        return self.search_target

    def _base_threat(self):
        b = self.bot
        # 적의 무기 재사용 시간은 보이지 않으므로 실제 피해를 기지별로 확인한다.
        damaged = []
        for base in b.townhalls:
            if base.health < self.base_health.get(base.tag, base.health):
                self.defend_until[base.tag] = b.time + self.DEFENSE_GRACE
            self.base_health[base.tag] = base.health
            if b.time < self.defend_until.get(base.tag, 0):
                damaged.append(base)
        if not damaged:
            return None
        for enemy in b.enemy_units:
            if (
                enemy.is_visible
                and not enemy.is_flying
                and enemy.can_attack_ground
                and any(enemy.target_in_range(base) for base in damaged)
            ):
                return enemy
        return None

    @staticmethod
    def _near_order(order, goal):
        return isinstance(order, Point2) and order.distance_to(goal) < 2

    def _send_reserves(self, waiting):
        threat = self._base_threat()
        if not waiting:
            self.reserve_since = None
            return

        b = self.bot
        if threat is not None:
            for ling in waiting:
                if ling.is_attacking and (
                    ling.order_target == threat.tag
                    or self._near_order(ling.order_target, threat.position)
                ):
                    continue
                ling.attack(threat.position)
            return

        if (
            self.natural_since is not None
            and b.time - self.natural_since < self.MAX_WAIT
        ):
            return
        if (
            not self.spawn_cleared
            and self.recovery.minerals_since is not None
            and self.recovery.reserve_gas
            and b.time - self.recovery.minerals_since < self.MAX_WAIT
        ):
            return
        if self.reserve_since is None:
            self.reserve_since = b.time
        if self.spawn_cleared or self._wave_ready(waiting):
            if self.recovery.active:
                self.waves.sent(waiting)
            self.deployed.update(ling.tag for ling in waiting)
            self.attacking = True
            self.reserve_since = None

    def _wave_ready(self, waiting):
        b = self.bot
        full = len(waiting) >= self.WAVE_SIZE
        age = b.time - self.reserve_since
        if self.recovery.active:
            guards = sum(u.type_id == Unit.ROACH for u in waiting)
            if b.enemy_race == Race.Zerg:
                return guards >= self.ZERG_ROACH_WAVE or age >= self.ZERG_RALLY_TIMEOUT
            if age >= 3 * self.MAX_WAIT:
                return True
            return full and guards >= 3 and not self.waves.waiting_for_result(
                guards, self.WAVE_SIZE, len(waiting) - guards
            )
        after_pylon = (
            b.enemy_race == Race.Protoss
            and self.attacking
            and self.gateway.breached
            and b.time < self.RECOVERY_AT
        )
        if b.enemy_race == Race.Terran or after_pylon:
            return len(waiting) >= self.REINFORCEMENT_SIZE or age >= self.MAX_WAIT
        return full or (age >= self.MAX_WAIT if self.attacking else b.time > 130)

    def _regroup(self):
        b = self.bot
        if self.recovery.active or b.enemy_race == Race.Protoss:
            return True
        if b.enemy_race != Race.Terran or not self.attacking:
            return False
        if b.enemy_units(Unit.MARINE).visible:
            self.marine_until = b.time + self.MAX_WAIT
        return b.time < self.marine_until

    def _attackers(self):
        b = self.bot
        if not self._regroup():
            self.reserve_since = None
            lings = b.units(Unit.ZERGLING)
            self.attacking = (
                self.attacking or len(lings) >= self.WAVE_SIZE or b.time > 130
            )
            if self.attacking:
                self.deployed = lings.tags - b.unit_tags_received_action
            return lings if self.attacking else []

        # 이미 전진 중인 부대와 새로 태어난 증원 병력은 따로 센다.
        army = b.units({Unit.ZERGLING, Unit.ROACH})
        self.waves.observe(army, self.spawn)
        self.deployed.intersection_update(army.tags)
        if self.recovery.active and not self.spawn_cleared:
            self.waves.recall(army, self.deployed, self.MAX_WAIT, self.WAVE_SIZE)
        waiting = [
            unit
            for unit in army
            if unit.tag not in self.deployed
            and unit.tag not in b.unit_tags_received_action
        ]
        self._send_reserves(waiting)
        return [unit for unit in army if unit.tag in self.deployed]

    def _escort_threat(self, workers):
        b = self.bot
        if b.enemy_race != Race.Zerg or not workers:
            return None
        hit = [w for w in workers if w.health < self.escort_health.get(w.tag, w.health)]
        self.escort_health = {w.tag: w.health for w in workers}
        if not hit:
            return None
        enemies = b.enemy_units(Unit.ZERGLING).visible
        for enemy in enemies:
            if any(enemy.target_in_range(w) for w in hit):
                return self._escort_target(enemy, enemies)
        return None

    def _escort_target(self, attacker, enemies):
        b = self.bot
        if self.recovery.active or self.spawn_cleared or b.time >= self.RECOVERY_AT:
            return attacker
        # 호위병을 문 저글링이 무리 안쪽에 있으면 진입 방향의 앞줄부터 교전한다.
        pack = enemies.closer_than(9, attacker)
        if pack.amount < self.WAVE_SIZE:
            return attacker
        return pack.closest_to(b.townhalls.first)

    def _terran_defenders(self):
        b = self.bot
        if (
            b.enemy_race != Race.Terran
            or self.recovery.active
            or self.spawn_cleared
            or b.time >= self.ESCORT_REBUILD_AT
        ):
            return []
        return [
            e
            for e in b.enemy_units
            if e.is_visible
            and not e.is_flying
            and e.type_id in {Unit.MARINE, Unit.MARAUDER, Unit.REAPER}
            and e.distance_to(self.spawn) < 35
        ]

    def _on_approach(self, unit, target, goal):
        remaining = unit.distance_to(goal)
        if remaining >= 12:
            return False
        chase = unit.distance_to(target)
        if chase <= remaining:
            return True
        offset = target.distance_to(goal)
        if offset > 6 or chase >= 10:
            return False
        # 사령부 중심을 가로지르는 선 너머로 해병이 이동한 거리를 진군 방향에 투영한다.
        beyond = chase**2 - remaining**2 - offset**2
        if beyond <= 0:
            return True
        if target.type_id != Unit.MARINE or not remaining:
            return False
        depth = beyond / (2 * remaining)
        return any(
            base.type_id
            in {Unit.COMMANDCENTER, Unit.ORBITALCOMMAND, Unit.PLANETARYFORTRESS}
            and base.is_visible
            and not base.is_flying
            and base.position == goal
            and depth <= base.radius
            for base in self.bot.enemy_structures
        )

    def _intercept(self, unit, defenders, goal):
        previous = self.intercepts.pop(unit.tag, None)
        if previous is None and not defenders:
            return False
        target = min(defenders, key=unit.distance_to, default=None)
        if target and unit.distance_to(target) < 6:
            if unit.order_target != target.tag and unit.attack(target) is False:
                return False
            self.intercepts[unit.tag] = target.tag
            return True
        if previous is not None and unit.order_target == previous:
            if previous in getattr(self.bot.state, "dead_units", ()):
                return True
            if (
                target
                and target.tag == previous
                and self._on_approach(unit, target, goal)
            ):
                self.intercepts[unit.tag] = previous
                return True
            return unit.attack(goal) is not False
        return False

    def _advance(self):
        b = self.bot
        army = [w for w in b.workers if w.tag in self.escorts]
        threat = self._escort_threat(army)
        unfinished = (
            b.enemy_structures(Unit.HATCHERY).not_ready.tags if threat else set()
        )
        army.extend(self._attackers())
        if not army:
            return
        goal = self._target()
        defenders = self._terran_defenders()
        self.gateway.observe(
            b,
            self.spawn,
            army,
            b.enemy_race == Race.Protoss
            and not self.recovery.active
            and not self.spawn_cleared,
        )
        for unit in army:
            if unit.tag in b.unit_tags_received_action:
                continue
            if self.gateway.direct(unit, self.spawn, goal):
                continue
            if self._intercept(unit, defenders, goal):
                continue
            if unit.is_attacking:
                if (
                    threat
                    and unit.type_id == Unit.ZERGLING
                    and unit.order_target in unfinished
                ):
                    unit.attack(threat)
                    continue
                if unit.distance_to(goal) < 12:
                    continue
                if self._near_order(unit.order_target, goal):
                    continue
            unit.attack(goal)
