"""Early pool pressure uses only current game observations."""

import sys
from pathlib import Path

from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from sc2.data import Race
from sc2.ids.ability_id import AbilityId
from sc2.ids.unit_typeid import UnitTypeId as Unit
from sc2.position import Point2
from sc2.units import Units

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from strategy.pool_pressure import PoolPressure


def piece(tag, kind, x=5):
    position = Point2((x, 5))
    unit = Mock(
        tag=tag,
        type_id=kind,
        position=position,
        position_tuple=position,
        is_idle=True,
        is_ready=True,
        is_flying=False,
        is_attacking=False,
        health=1500,
        energy=0,
    )
    unit.train.return_value = True
    unit.distance_to.side_effect = lambda p: position.distance_to(
        getattr(p, "position", p)
    )
    return unit


@pytest.fixture
def bot():
    b = SimpleNamespace(
        enemy_race=Race.Terran,
        state=SimpleNamespace(
            score=SimpleNamespace(
                killed_minerals_economy=0,
                killed_minerals_army=0,
                killed_value_structures=0,
            )
        ),
        enemy_start_locations=[Point2((100, 5))],
        game_info=SimpleNamespace(map_center=Point2((50, 5))),
        time=60,
        minerals=200,
        supply_workers=12,
        supply_left=7,
        supply_cap=22,
        unit_tags_received_action=set(),
        already_pending=Mock(return_value=0),
        can_afford=Mock(return_value=True),
        build=AsyncMock(return_value=True),
        expand_now=AsyncMock(),
        is_visible=Mock(return_value=False),
        expansion_locations_list=[Point2((24, 4)), Point2((76, 4))],
    )
    b._distance_units_to_pos = lambda units, pos: (u.distance_to(pos) for u in units)
    b.workers = Units([piece(i, Unit.DRONE, i) for i in range(12)], b)
    b.units = Units(b.workers, b)
    b.townhalls = Units([piece(20, Unit.HATCHERY)], b)
    b.larva = Units([piece(i, Unit.LARVA) for i in range(21, 25)], b)
    b.structures = Units([piece(30, Unit.SPAWNINGPOOL)], b)
    b.enemy_structures = Units([], b)
    b.enemy_units = Units([], b)
    b.mineral_field = Units([], b)
    return b


@pytest.mark.asyncio
async def test_first_pool_reserves_minerals_and_is_not_reordered(bot):
    bot.structures.clear()
    pressure = PoolPressure(bot)
    bot.minerals = 50
    bot.can_afford.return_value = False
    await pressure.on_step()
    bot.build.assert_not_awaited()
    bot.can_afford.return_value = True
    bot.minerals = 200
    await pressure.on_step()
    assert bot.build.await_args.args == (Unit.SPAWNINGPOOL,)
    bot.already_pending.side_effect = lambda kind: int(kind == Unit.SPAWNINGPOOL)
    await pressure.on_step()
    bot.build.assert_awaited_once()
    assert all(not u.train.called for u in bot.larva)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "race, count",
    [(Race.Terran, 7), (Race.Zerg, 5), (Race.Protoss, 5), (Race.Random, 0)],
)
async def test_opening_sends_a_single_limited_escort(bot, race, count):
    bot.enemy_race = race
    bot.time = 78
    pressure = PoolPressure(bot)
    await pressure.on_step()
    escorts = [w for w in bot.workers if w.attack.called]
    assert len(escorts) == count
    bot.workers = bot.workers.filter(lambda w: w not in escorts)
    await pressure.on_step()
    assert not any(w.attack.called for w in bot.workers)


@pytest.mark.asyncio
async def test_escort_keeps_miners_and_never_takes_a_busy_worker(bot):
    bot.time = 74
    bot.workers = Units(bot.workers[:7], bot)
    bot.unit_tags_received_action.add(6)
    pressure = PoolPressure(bot)
    await pressure.on_step()
    assert sum(w.attack.called for w in bot.workers) == 2
    bot.workers[-1].attack.assert_not_called()


@pytest.mark.asyncio
async def test_first_lings_wait_for_six_and_continue_after_casualties(bot):
    squad = [piece(tag, Unit.ZERGLING) for tag in range(40, 46)]
    bot.units.extend(squad[:5])
    pressure = PoolPressure(bot)
    await pressure.on_step()
    assert not any(u.attack.called for u in squad)
    bot.units.append(squad[5])
    await pressure.on_step()
    assert all(u.attack.called for u in squad)
    bot.units.remove(squad[5])
    squad[0].attack.reset_mock()
    await pressure.on_step()
    squad[0].attack.assert_called_once_with(bot.enemy_start_locations[0])


@pytest.mark.asyncio
async def test_commands_are_not_repeated_or_assigned_to_flying_buildings(bot):
    bot.time = 140
    ling = piece(51, Unit.ZERGLING)
    ling.is_attacking = True
    ling.order_target = bot.enemy_start_locations[0]
    bot.units.append(ling)
    floating = piece(52, Unit.BARRACKSFLYING, 90)
    floating.is_flying = True
    bot.enemy_structures.append(floating)
    await PoolPressure(bot).on_step()
    ling.attack.assert_not_called()


@pytest.mark.asyncio
async def test_single_supply_slot_and_pending_overlord_are_respected(bot):
    bot.supply_left = 1
    bot.already_pending.side_effect = lambda kind: int(kind == Unit.OVERLORD)
    bot.unit_tags_received_action.add(bot.larva[0].tag)
    await PoolPressure(bot).on_step()
    assert sum(u.train.call_count for u in bot.larva) == 1
    bot.larva[1].train.assert_called_once_with(Unit.ZERGLING)


@pytest.mark.asyncio
async def test_one_overlord_is_ordered_when_supply_blocked(bot):
    bot.supply_left = 0
    await PoolPressure(bot).on_step()
    assert sum(u.train.call_count for u in bot.larva) == 1
    bot.larva[0].train.assert_called_once_with(Unit.OVERLORD)


@pytest.mark.asyncio
async def test_cleared_start_leads_to_searching_an_unseen_expansion(bot):
    bot.time = 250
    bot.is_visible.side_effect = lambda pos: pos == bot.enemy_start_locations[0]
    ling = piece(52, Unit.ZERGLING)
    bot.units.append(ling)
    await PoolPressure(bot).on_step()
    ling.attack.assert_called_once_with(Point2((76, 4)))


@pytest.mark.asyncio
async def test_pressure_hands_control_back_after_opening(bot):
    bot.time = 540
    assert await PoolPressure(bot).on_step() is False
    assert all(not u.train.called for u in bot.larva)


@pytest.mark.asyncio
@pytest.mark.parametrize("race", [Race.Protoss, Race.Terran, Race.Zerg])
async def test_first_expansion_cannot_spend_the_opening_army_budget(bot, race):
    bot.enemy_race = race
    bot.time = 62
    bot.minerals = 350
    pool = bot.structures.first
    pool.is_ready = False
    pressure = PoolPressure(bot)
    await pressure.on_step()
    bot.expand_now.assert_not_awaited()
    assert not any(u.train.called for u in bot.larva)

    pool.is_ready = True
    bot.time = 67
    bot.minerals = 400

    def reserve(kind):
        bot.minerals -= {Unit.ZERGLING: 50, Unit.QUEEN: 150}[kind]
        return True

    bot.townhalls.first.train.side_effect = reserve
    bot.larva = Units(bot.larva[:3], bot)
    for larva in bot.larva:
        larva.train.side_effect = reserve
    await pressure.on_step()
    bot.townhalls.first.train.assert_called_once_with(Unit.QUEEN)
    for larva in bot.larva:
        larva.train.assert_called_once_with(Unit.ZERGLING)
    assert bot.minerals == 100
    bot.expand_now.assert_not_awaited()

    bot.townhalls.first.is_idle = False
    bot.larva.clear()
    bot.minerals = 350
    await pressure.on_step()
    bot.expand_now.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("race", [Race.Protoss, Race.Terran, Race.Zerg])
async def test_pool_builder_on_the_way_keeps_the_same_reserve(bot, race):
    bot.enemy_race = race
    bot.minerals = 350
    bot.structures.clear()
    bot.already_pending.side_effect = lambda kind: int(kind == Unit.SPAWNINGPOOL)
    await PoolPressure(bot).on_step()
    bot.build.assert_not_awaited()
    bot.expand_now.assert_not_awaited()


@pytest.mark.parametrize("race", [Race.Protoss, Race.Zerg])
def test_escort_waits_for_the_pool_and_keeps_seven_miners(bot, race):
    bot.enemy_race = race
    bot.time = 78
    bot.structures.first.is_ready = False
    pressure = PoolPressure(bot)
    pressure._assign_workers()
    assert not pressure.escort_sent
    assert not pressure.escorts

    bot.structures.first.is_ready = True
    bot.workers = Units(bot.workers[:10], bot)
    bot.unit_tags_received_action.add(9)
    pressure._assign_workers()
    assert pressure.escorts == {6, 7, 8}
    pressure._advance()
    bot.workers[-1].attack.assert_not_called()
    assert sum(w.attack.called for w in bot.workers) == 3


@pytest.mark.parametrize("race", [Race.Protoss, Race.Zerg])
def test_escort_never_leaves_after_the_first_wave(bot, race):
    bot.enemy_race = race
    bot.time = 150
    pressure = PoolPressure(bot)
    pressure.attacking = True
    pressure._assign_workers()
    assert not pressure.escorts


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "race, count, start",
    [(Race.Terran, 7, 74), (Race.Zerg, 5, 78), (Race.Protoss, 5, 78)],
)
async def test_escort_leaves_shortly_before_the_first_lings(bot, race, count, start):
    bot.enemy_race = race
    pressure = PoolPressure(bot)
    for second in (59, 65, 72, start - 0.1):
        bot.time = second
        await pressure.on_step()
        assert not pressure.escort_sent
        assert not any(worker.attack.called for worker in bot.workers)

    bot.time = start
    await pressure.on_step()
    assert sum(worker.attack.called for worker in bot.workers) == count
    bot.time = 84
    squad = [piece(tag, Unit.ZERGLING) for tag in range(40, 46)]
    bot.units.extend(squad)
    await pressure.on_step()
    assert all(u.attack.called for u in squad)


def protoss_wave(bot):
    bot.enemy_race = Race.Protoss
    pressure = PoolPressure(bot)
    bot.time = 116
    first = [piece(tag, Unit.ZERGLING) for tag in range(40, 52)]
    bot.units.extend(first)
    pressure._advance()
    assert all(ling.attack.called for ling in first)
    return pressure, first


def test_new_pairs_regroup_after_the_first_attack(bot):
    pressure, first = protoss_wave(bot)
    first[0].attack.reset_mock()
    for ling in first[1:]:
        bot.units.remove(ling)
    reserve = [piece(tag, Unit.ZERGLING) for tag in range(52, 58)]
    bot.time = 148
    bot.units.extend(reserve[:2])
    pressure._advance()
    first[0].attack.assert_called_once_with(bot.enemy_start_locations[0])
    assert not any(ling.attack.called for ling in reserve)

    bot.time = 149
    bot.units.remove(first[0])
    bot.units.extend(reserve[2:4])
    pressure._advance()
    assert not any(ling.attack.called for ling in reserve)

    bot.time = 150
    bot.units.extend(reserve[4:])
    pressure._advance()
    for ling in reserve:
        ling.attack.assert_called_once_with(bot.enemy_start_locations[0])


def ground_enemy(bot):
    enemy = piece(70, Unit.ZEALOT, x=7)
    enemy.is_visible = True
    enemy.can_attack_ground = True
    enemy.weapon_cooldown = 0
    enemy.target_in_range.side_effect = lambda unit: unit == bot.townhalls.first
    bot.enemy_units.append(enemy)
    return enemy


def test_reinforcements_handle_a_ground_attack_without_waiting_for_the_squad(bot):
    pressure, _ = protoss_wave(bot)
    defender = piece(60, Unit.ZERGLING)
    enemy = ground_enemy(bot)
    bot.units.append(defender)
    bot.townhalls.first.health = 1486.17
    bot.time = 148
    pressure._advance()
    defender.attack.assert_called_once_with(enemy.position)
    defender.is_attacking = True
    defender.order_target = enemy.position
    pressure._advance()
    defender.order_target = enemy.position.offset((0, 0.344))
    pressure._advance()
    defender.order_target = enemy.tag
    pressure._advance()
    assert defender.attack.call_count == 1


def test_damage_keeps_a_full_wave_home_between_hits_then_expires(bot):
    pressure, _ = protoss_wave(bot)
    enemy = ground_enemy(bot)
    bot.time = 148
    bot.townhalls.first.health = 1486.17
    pressure._advance()
    wave = [piece(tag, Unit.ZERGLING) for tag in range(60, 66)]
    bot.units.extend(wave)
    bot.time = 148.54
    bot.townhalls.first.health = 1486.38
    pressure._advance()
    for ling in wave:
        ling.attack.assert_called_once_with(enemy.position)
    bot.time = 151
    pressure._advance()
    for ling in wave:
        ling.attack.assert_called_with(bot.enemy_start_locations[0])


@pytest.mark.parametrize(
    "condition", ["air", "snapshot", "distant", "harmless", "idle", "other_base"]
)
def test_non_attacker_does_not_redirect_a_waiting_pair(bot, condition):
    other = piece(22, Unit.HATCHERY, x=35)
    bot.townhalls.append(other)
    pressure, _ = protoss_wave(bot)
    ling = piece(60, Unit.ZERGLING)
    enemy = ground_enemy(bot)
    enemy.is_visible = condition != "snapshot"
    enemy.is_flying = condition == "air"
    enemy.can_attack_ground = condition != "harmless"
    if condition == "distant":
        enemy.target_in_range.side_effect = lambda unit: False
    if condition == "other_base":
        other.health -= 14
    elif condition != "idle":
        bot.townhalls.first.health -= 14
    bot.units.append(ling)
    bot.time = 148
    pressure._advance()
    ling.attack.assert_not_called()


def test_protoss_first_six_march_then_the_next_three_pairs_leave_together(bot):
    bot.enemy_race = Race.Protoss
    pressure = PoolPressure(bot)
    first = [piece(tag, Unit.ZERGLING) for tag in range(40, 46)]
    bot.units.extend(first)
    bot.time = 83.6
    pressure._advance()
    assert all(ling.attack.called for ling in first)
    waiting = []
    for index, second in enumerate((94.3, 105, 115.7)):
        bot.time = second
        pair = [piece(50 + 2 * index + j, Unit.ZERGLING) for j in range(2)]
        bot.units.extend(pair)
        waiting.extend(pair)
        pressure._advance()
        assert [ling.attack.called for ling in waiting] == [index == 2] * len(waiting)


def test_small_wave_cannot_wait_forever_or_reuse_a_previous_timer(bot):
    pressure, _ = protoss_wave(bot)
    lost = piece(61, Unit.ZERGLING)
    bot.units.append(lost)
    bot.time = 145
    pressure._advance()
    bot.units.remove(lost)
    bot.time = 155
    pressure._advance()
    reserve = piece(62, Unit.ZERGLING)
    bot.units.append(reserve)
    for second in (171, 202.9):
        bot.time = second
        pressure._advance()
        reserve.attack.assert_not_called()
    bot.time = 203
    pressure._advance()
    reserve.attack.assert_called_once_with(bot.enemy_start_locations[0])


def test_occupied_ling_cannot_trigger_a_short_wave(bot):
    pressure, _ = protoss_wave(bot)
    wave = [piece(tag, Unit.ZERGLING) for tag in range(80, 86)]
    bot.units.extend(wave)
    bot.unit_tags_received_action.add(wave[0].tag)
    bot.time = 150
    pressure._advance()
    assert not any(ling.attack.called for ling in wave)
    bot.unit_tags_received_action.clear()
    pressure._advance()
    assert all(ling.attack.called for ling in wave)


@pytest.mark.parametrize("race", [Race.Terran, Race.Zerg])
def test_other_races_keep_continuous_reinforcement(bot, race):
    bot.enemy_race = race
    bot.time = 140
    ling = piece(61, Unit.ZERGLING)
    bot.units.append(ling)
    PoolPressure(bot)._advance()
    ling.attack.assert_called_once_with(bot.enemy_start_locations[0])


def test_reinforcements_keep_searching_once_enemy_start_is_cleared(bot):
    pressure, _ = protoss_wave(bot)
    pressure.spawn_cleared = True
    ling = piece(85, Unit.ZERGLING)
    bot.time = 160
    bot.units.append(ling)
    pressure._advance()
    ling.attack.assert_called_once_with(Point2((76, 4)))


def test_late_first_wave_keeps_the_opening_time_limit(bot):
    bot.enemy_race = Race.Protoss
    pressure = PoolPressure(bot)
    ling = piece(85, Unit.ZERGLING)
    bot.units.append(ling)
    bot.time = 130
    pressure._advance()
    ling.attack.assert_not_called()
    bot.time = 131
    pressure._advance()
    ling.attack.assert_called_once_with(bot.enemy_start_locations[0])


@pytest.mark.parametrize(
    "time, survivors, supply, expected",
    [
        (139.6, 0, 7, Unit.ZERGLING),
        (150, 2, 9, Unit.ZERGLING),
        (150, 2, 8, Unit.DRONE),
        (150, 0, 6, Unit.DRONE),
        (209.9, 0, 7, Unit.ZERGLING),
        (210, 0, 7, Unit.DRONE),
    ],
)
@pytest.mark.parametrize("race", [Race.Zerg, Race.Terran, Race.Protoss])
def test_only_fallen_escorts_can_wait_for_replacements(
    bot, time, survivors, supply, expected, race
):
    bot.enemy_race = race
    bot.time = time
    pressure = PoolPressure(bot)
    pressure.escorts = {7, 8, 9, 10, 11}
    pressure.escort_sent = True
    bot.supply_workers = supply
    miners = bot.workers[: supply - survivors]
    bot.workers = Units(miners + bot.workers[7 : 7 + survivors], bot)
    bot.larva = Units(bot.larva[:1], bot)

    pressure._train_larvae(pool_ready=True)
    bot.larva.first.train.assert_called_once_with(expected)


@pytest.mark.parametrize("race", [Race.Terran, Race.Zerg, Race.Protoss])
def test_worker_losses_without_an_escort_are_replaced_immediately(bot, race):
    bot.enemy_race = race
    bot.time = 150
    bot.supply_workers = 10
    bot.workers = Units(bot.workers[:10], bot)
    pressure = PoolPressure(bot)

    pressure._train_larvae(pool_ready=True)
    for larva in bot.larva[:2]:
        larva.train.assert_called_once_with(Unit.DRONE)
    bot.larva[2].train.assert_called_once_with(Unit.ZERGLING)


@pytest.mark.parametrize("race", [Race.Zerg, Race.Terran, Race.Protoss])
def test_escort_keeps_pending_worker_and_supply_orders(bot, race):
    bot.enemy_race = race
    bot.time = 160
    bot.supply_workers = 6
    bot.supply_left = 2
    bot.workers = Units(bot.workers[:6], bot)
    bot.larva = Units(bot.larva[:2], bot)
    bot.already_pending.side_effect = lambda kind: int(kind == Unit.DRONE)
    pressure = PoolPressure(bot)
    pressure.escorts = {7, 8, 9, 10, 11}
    pressure.escort_sent = True
    pressure._train_larvae(pool_ready=True)
    bot.larva[0].train.assert_called_once_with(Unit.OVERLORD)
    bot.larva[1].train.assert_called_once_with(Unit.ZERGLING)


@pytest.mark.parametrize(
    "time, miners, pending, first",
    [
        (131.8, 5, 0, Unit.ZERGLING),
        (150, 4, 0, Unit.DRONE),
        (150, 4, 1, Unit.ZERGLING),
        (209.9, 5, 0, Unit.ZERGLING),
        (210, 5, 0, Unit.DRONE),
    ],
)
def test_terran_escort_losses_leave_larvae_for_the_marine_fight(
    bot, time, miners, pending, first
):
    bot.time = 74
    pressure = PoolPressure(bot)
    pressure._assign_workers()
    assert pressure.escorts == set(range(5, 12))

    bot.time = time
    bot.workers = Units(bot.workers[:miners], bot)
    bot.supply_workers = miners
    bot.already_pending.side_effect = lambda kind: pending if kind == Unit.DRONE else 0
    pressure._train_larvae(pool_ready=True)

    bot.larva.first.train.assert_called_once_with(first)
    expected = Unit.DRONE if time >= 210 else Unit.ZERGLING
    for larva in bot.larva[1:]:
        larva.train.assert_called_once_with(expected)


@pytest.mark.asyncio
@pytest.mark.parametrize("damaged", [True, False])
async def test_protoss_escort_checks_for_actual_damage_at_departure(bot, damaged):
    bot.enemy_race = Race.Protoss
    bot.time = 77
    pressure = PoolPressure(bot)
    ground_enemy(bot)
    await pressure.on_step()

    bot.time = 78
    if damaged:
        bot.townhalls.first.health -= 14
    await pressure.on_step()
    if damaged:
        assert not pressure.escorts
        assert not any(w.attack.called for w in bot.workers)
        bot.time = 78.5
        await pressure.on_step()
        assert not pressure.escorts
        bot.time = 80
        await pressure.on_step()
    assert len(pressure.escorts) == 5
    assert sum(w.attack.called for w in bot.workers) == 5


@pytest.mark.asyncio
async def test_protoss_escort_does_not_count_toward_the_first_six_lings(bot):
    bot.enemy_race = Race.Protoss
    bot.time = 78
    pressure = PoolPressure(bot)
    await pressure.on_step()
    assert len(pressure.escorts) == 5
    bot.time = 83
    lings = [piece(i, Unit.ZERGLING) for i in range(40, 46)]
    bot.units.extend(lings[:4])
    await pressure.on_step()
    assert not any(ling.attack.called for ling in lings)
    bot.time = 84
    bot.units.extend(lings[4:])
    await pressure.on_step()
    for ling in lings:
        ling.attack.assert_called_once_with(bot.enemy_start_locations[0])


def show_roaches(bot, visible):
    for i in range(2):
        roach = piece(70 + i, Unit.ROACH)
        roach.is_visible = i < visible
        bot.enemy_units.append(roach)


@pytest.mark.parametrize(
    "race, miners, survivors, pending, drones",
    [
        (Race.Zerg, 7, 0, 0, 1),
        (Race.Zerg, 7, 0, 1, 0),
        (Race.Zerg, 7, 2, 0, 1),
        (Race.Zerg, 5, 2, 0, 2),
        (Race.Zerg, 5, 2, 1, 1),
        (Race.Zerg, 5, 5, 0, 2),
        (Race.Protoss, 7, 0, 0, 4),
        (Race.Terran, 5, 0, 0, 4),
    ],
)
def test_rebuilding_zerg_escorts_leaves_larvae_for_reinforcements(
    bot, race, miners, survivors, pending, drones
):
    bot.enemy_race = race
    bot.time = 78
    pressure = PoolPressure(bot)
    pressure._assign_workers()

    bot.time = 210
    show_roaches(bot, 2)
    bot.workers = Units(bot.workers[:miners] + bot.workers[7 : 7 + survivors], bot)
    bot.supply_workers = miners + survivors
    bot.already_pending.side_effect = lambda kind: pending if kind == Unit.DRONE else 0
    pressure._train_larvae(pool_ready=True)

    for index, larva in enumerate(bot.larva):
        expected = Unit.DRONE if index < drones else Unit.ZERGLING
        larva.train.assert_called_once_with(expected)


@pytest.mark.parametrize("recovered", [3, 5])
def test_recovered_zerg_escort_losses_do_not_delay_new_miner_replacements(
    bot, recovered
):
    bot.enemy_race = Race.Zerg
    bot.time = 78
    pressure = PoolPressure(bot)
    pressure._assign_workers()

    bot.time = 290
    show_roaches(bot, 2)
    bot.workers = Units(
        bot.workers[:7] + [piece(100 + i, Unit.DRONE) for i in range(recovered)], bot
    )
    bot.supply_workers = len(bot.workers)
    assert pressure._worker_target() == min(12, bot.supply_workers + 1)

    bot.time = 300
    bot.workers = Units(bot.workers[2:], bot)
    bot.supply_workers = len(bot.workers)
    pressure._train_larvae(pool_ready=True)
    for larva in bot.larva[:2]:
        larva.train.assert_called_once_with(Unit.DRONE)
    bot.larva[2].train.assert_called_once_with(Unit.ZERGLING)


@pytest.mark.parametrize("visible", [0, 1])
def test_incomplete_roach_sightings_keep_normal_drone_recovery(bot, visible):
    bot.enemy_race = Race.Zerg
    bot.time = 78
    pressure = PoolPressure(bot)
    pressure._assign_workers()
    bot.workers = Units(bot.workers[:7], bot)
    bot.supply_workers = 7
    bot.time = 210
    show_roaches(bot, visible)
    pressure._train_larvae(pool_ready=True)
    for larva in bot.larva:
        larva.train.assert_called_once_with(Unit.DRONE)


def test_roach_response_survives_lost_sight_until_the_escort_is_rebuilt(bot):
    bot.enemy_race = Race.Zerg
    bot.time = 78
    pressure = PoolPressure(bot)
    pressure._assign_workers()

    bot.time = 210
    bot.workers = Units(bot.workers[:7], bot)
    bot.supply_workers = 7
    assert pressure._worker_target() == 12
    bot.time = 211.1
    show_roaches(bot, 2)
    assert pressure._worker_target() == 8
    bot.time = 226.6
    bot.enemy_units.clear()
    bot.workers.append(piece(90, Unit.DRONE))
    bot.supply_workers = 8
    bot.already_pending.side_effect = lambda kind: int(kind == Unit.DRONE)
    pressure._train_larvae(pool_ready=True)
    for larva in bot.larva:
        larva.train.assert_called_once_with(Unit.ZERGLING)


def test_a_later_escort_loss_needs_a_new_roach_sighting(bot):
    bot.enemy_race = Race.Zerg
    bot.time = 78
    pressure = PoolPressure(bot)
    pressure._assign_workers()
    bot.workers = Units(bot.workers[:9], bot)
    bot.supply_workers = 9
    bot.time = 215
    show_roaches(bot, 2)
    assert pressure._worker_target() == 10

    bot.enemy_units.clear()
    bot.time = 290
    bot.workers.extend(piece(i, Unit.DRONE) for i in range(90, 93))
    bot.supply_workers = 12
    assert pressure._worker_target() == 12

    bot.time = 300
    bot.workers = bot.workers.filter(lambda worker: worker.tag not in {7, 8})
    bot.supply_workers = 10
    assert pressure._worker_target() == 12


def zerg_escort_at_expansion(bot):
    bot.enemy_race = Race.Zerg
    pressure = PoolPressure(bot)
    bot.time = 78
    pressure._assign_workers()
    drone = bot.workers[-1]
    assert drone.tag in pressure.escorts
    hatch = piece(60, Unit.HATCHERY, x=1)
    bot.enemy_structures.append(hatch)
    wave = [piece(i, Unit.ZERGLING, x=2) for i in range(40, 46)]
    bot.units.extend(wave)
    for ling in wave:
        ling.is_attacking = True
        ling.order_target = hatch.tag
    return pressure, drone, hatch, wave


@pytest.mark.parametrize(
    "situation",
    [
        "attack",
        "intact",
        "other_enemy",
        "distant",
        "unseen",
        "miner",
        "no_escort",
        "completed_hatchery",
        "no_enemy",
        "already_fighting",
        "other_race",
        "busy",
    ],
)
def test_zerglings_leave_the_expansion_only_for_an_attacked_escort(bot, situation):
    pressure, drone, hatch, wave = zerg_escort_at_expansion(bot)
    if situation == "no_escort":
        pressure.escorts.clear()
    if situation == "other_race":
        bot.enemy_race = Race.Protoss
    hatch.is_ready = situation == "completed_hatchery"
    bot.time = 117.8
    pressure._advance()

    worker = bot.workers.first if situation == "miner" else drone
    enemy = piece(
        70,
        Unit.DRONE if situation == "other_enemy" else Unit.ZERGLING,
        x=worker.position.x,
    )
    enemy.is_visible = situation != "unseen"
    enemy.target_in_range.side_effect = (
        lambda unit: unit == worker and situation != "distant"
    )
    if situation != "no_enemy":
        bot.enemy_units.append(enemy)
    if situation != "intact":
        worker.health -= 5
    if situation == "already_fighting":
        for ling in wave:
            ling.order_target = enemy.tag
    if situation == "busy":
        bot.unit_tags_received_action.update(ling.tag for ling in wave)

    bot.time = 118.4
    pressure._advance()
    for ling in wave:
        if situation == "attack":
            ling.attack.assert_called_once_with(enemy)
        else:
            ling.attack.assert_not_called()


async def begin_assault(bot, race=Race.Zerg, count=14, now=180):
    bot.time = now
    bot.enemy_race = race
    bot.vespene = 0
    bot.vespene_geyser = Units([piece(500, Unit.VESPENEGEYSER, 8)], bot)
    bot.larva.clear()
    bot.units.append(piece(31, Unit.QUEEN))
    bot.units.extend(piece(i, Unit.ZERGLING, 94) for i in range(40, 40 + count))
    enemy = piece(80, Unit.MARINE if race == Race.Terran else Unit.ROACH, 95)
    enemy.is_visible = True
    enemy.can_attack_ground = True
    enemy.target_in_range.return_value = True
    bot.enemy_units.append(enemy)
    pressure = PoolPressure(bot)
    pressure.escort_sent = True
    await pressure.on_step()
    return pressure


async def lose_wave(bot, pressure, lost=12):
    bot.time = 219
    await pressure.on_step()
    bot.time = 219.5
    bot.units = bot.units.filter(lambda u: not 40 <= u.tag < 40 + lost)
    await pressure.on_step()


@pytest.mark.asyncio
@pytest.mark.parametrize("race", [Race.Zerg, Race.Terran, Race.Protoss])
async def test_stalled_attack_starts_gas_before_the_macro_handoff(bot, race):
    pressure = await begin_assault(bot, race)
    await lose_wave(bot, pressure)
    assert bot.build.await_args is not None
    assert bot.build.await_args.args == (Unit.EXTRACTOR,)
    assert bot.build.await_args.kwargs["near"] == bot.vespene_geyser.first


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "case", ["hidden", "distant", "worker", "progress", "structure", "few", "cleared"]
)
async def test_successful_or_uncontested_attacks_keep_their_opening(bot, case):
    pressure = await begin_assault(bot)
    enemy = bot.enemy_units.first
    if case == "hidden":
        enemy.is_visible = False
    elif case == "distant":
        enemy.target_in_range.return_value = False
    elif case == "worker":
        enemy.type_id = Unit.DRONE
    elif case == "progress":
        bot.state.score.killed_minerals_economy = 50
    elif case == "structure":
        bot.state.score.killed_value_structures = 150
    elif case == "cleared":
        pressure.spawn_cleared = True
    await lose_wave(bot, pressure, lost=6 if case == "few" else 12)
    bot.build.assert_not_awaited()


@pytest.mark.asyncio
async def test_marine_wipe_regroups_reinforcements_but_defends_home(bot):
    pressure = await begin_assault(bot, Race.Terran, count=6)
    bot.state.score.killed_minerals_economy = 950
    await lose_wave(bot, pressure, lost=6)
    bot.enemy_units.clear()
    pair = [piece(tag, Unit.ZERGLING) for tag in (90, 91)]
    bot.units.extend(pair)
    pressure._advance()
    assert not any(ling.attack.called for ling in pair)
    enemy = ground_enemy(bot)
    enemy.type_id = Unit.MARINE
    bot.townhalls.first.health -= 6
    pressure._advance()
    for ling in pair:
        ling.attack.assert_called_once_with(enemy.position)


@pytest.mark.asyncio
async def test_recovery_builds_warren_and_trains_an_affordable_roach(bot):
    pressure = await begin_assault(bot)
    gas = piece(501, Unit.EXTRACTOR, 8)
    gas.assigned_harvesters = 3
    bot.structures.append(gas)
    await lose_wave(bot, pressure)
    assert bot.build.await_args is not None
    assert bot.build.await_args.args == (Unit.ROACHWARREN,)
    bot.structures.append(piece(502, Unit.ROACHWARREN))
    bot.build.reset_mock()
    bot.time = 287
    bot.vespene = 25
    bot.supply_workers = 19
    bot.supply_left = 2
    bot.already_pending.side_effect = lambda kind: int(kind == Unit.OVERLORD)
    bot.larva.extend([piece(51, Unit.LARVA), piece(52, Unit.LARVA)])
    await pressure.on_step()
    bot.larva.first.train.assert_called_once_with(Unit.ROACH)
    bot.larva[1].train.assert_not_called()
    bot.build.assert_not_awaited()


@pytest.mark.asyncio
async def test_two_failed_waves_can_start_tech_before_regular_escort_rebuild(bot):
    pressure = await begin_assault(bot)
    bot.time = 181
    await pressure.on_step()
    bot.time = 181.5
    bot.units = bot.units.filter(lambda u: not 40 <= u.tag < 52)
    await pressure.on_step()
    assert bot.build.await_args is not None
    assert bot.build.await_args.args == (Unit.EXTRACTOR,)


def recovery_army(bot):
    pressure = PoolPressure(bot)
    pressure.recovery.active = True
    pressure.escort_sent = True
    pressure.attacking = True
    bot.time = 300
    bot.vespene = 100
    bot.structures.append(piece(502, Unit.ROACHWARREN))
    return pressure


def test_first_roaches_protect_the_rebuilding_mineral_line(bot):
    pressure = recovery_army(bot)
    bot.supply_workers = 14
    bot.supply_left = 4
    bot.already_pending.side_effect = lambda kind: int(kind == Unit.OVERLORD)
    pressure._train_larvae(True)
    assert [larva.train.call_count for larva in bot.larva] == [1, 1, 0, 0]
    for larva in bot.larva[:2]:
        larva.train.assert_called_once_with(Unit.ROACH)


@pytest.mark.parametrize("missing", ["gas", "ready", "miner", "protected"])
def test_drone_recovery_continues_without_an_urgent_roach_order(bot, missing):
    pressure = recovery_army(bot)
    bot.supply_workers = 14
    if missing == "gas":
        bot.vespene = 24
    elif missing == "ready":
        bot.structures[-1].is_ready = False
    elif missing == "miner":
        bot.supply_workers = 11
    else:
        bot.units.extend(piece(i, Unit.ROACH) for i in range(80, 84))
    pressure._train_larvae(True)
    bot.larva.first.train.assert_called_once_with(Unit.DRONE)


def test_mixed_squad_needs_roaches_and_a_full_wave(bot):
    pressure = recovery_army(bot)
    squad = [piece(i, Unit.ZERGLING) for i in range(40, 44)]
    squad.extend(piece(i, Unit.ROACH) for i in range(44, 46))
    bot.units.extend(squad)
    pressure._advance()
    assert not any(u.attack.called for u in squad)
    bot.units.append(piece(46, Unit.ROACH))
    pressure._advance()
    for unit in bot.units({Unit.ZERGLING, Unit.ROACH}):
        unit.attack.assert_called_once_with(pressure.spawn)


def test_in_flight_lings_do_not_count_as_new_reinforcements(bot):
    pressure = PoolPressure(bot)
    bot.time = 180
    front = [piece(i, Unit.ZERGLING, 95) for i in range(40, 46)]
    bot.units.extend(front)
    pressure._advance()
    bot.time = 300
    pressure.recovery.active = True
    fresh = [piece(i, Unit.ROACH) for i in range(60, 63)]
    bot.units.extend(fresh)
    pressure._advance()
    assert not any(u.attack.called for u in fresh)


def test_recovery_wave_has_a_deadline_if_gas_is_cut_off(bot):
    pressure = recovery_army(bot)
    ling = piece(55, Unit.ZERGLING)
    bot.units.append(ling)
    pressure._advance()
    ling.attack.assert_not_called()
    bot.time += 3 * pressure.MAX_WAIT
    pressure._advance()
    ling.attack.assert_called_once_with(pressure.spawn)


@pytest.mark.asyncio
async def test_extractor_skips_taken_geyser_and_busy_miners(bot):
    pressure = recovery_army(bot)
    bot.vespene_geyser = Units(
        [piece(500, Unit.VESPENEGEYSER, 7), piece(501, Unit.VESPENEGEYSER, 11)], bot
    )
    bot.enemy_structures.append(piece(90, Unit.REFINERY, 7))
    bot.unit_tags_received_action.add(11)
    pressure.escorts = {10}
    await pressure.on_step()
    assert bot.build.await_args.kwargs["near"] == bot.vespene_geyser[1]
    assert bot.build.await_args.kwargs["build_worker"].tag == 9


@pytest.mark.asyncio
@pytest.mark.parametrize("pending", [Unit.EXTRACTOR, Unit.ROACHWARREN])
async def test_tech_builder_en_route_does_not_receive_duplicate_orders(bot, pending):
    pressure = recovery_army(bot)
    bot.already_pending.side_effect = lambda kind: int(kind == pending)
    if pending == Unit.ROACHWARREN:
        bot.structures.pop()
        gas = piece(501, Unit.EXTRACTOR, 8)
        gas.assigned_harvesters = 3
        bot.structures.append(gas)
    await pressure.on_step()
    bot.build.assert_not_awaited()


def test_gas_assignment_accounts_for_existing_orders_and_escorts(bot):
    pressure = recovery_army(bot)
    gas = piece(501, Unit.EXTRACTOR, 8)
    gas.assigned_harvesters = 1
    bot.structures.append(gas)
    for i in (0, 1):
        bot.workers[i].order_target = gas.tag
        bot.workers[i].is_idle = False
    pressure.escorts = {8}
    bot.unit_tags_received_action.add(7)
    pressure._assign_workers()
    assigned = [w.tag for w in bot.workers if w.gather.called]
    assert assigned == [9]
    bot.workers[9].gather.assert_called_once_with(gas)


@pytest.mark.asyncio
async def test_warren_reserves_minerals_but_failed_placement_does_not_freeze_larvae(
    bot,
):
    pressure = recovery_army(bot)
    bot.structures.pop()
    gas = piece(501, Unit.EXTRACTOR, 8)
    gas.assigned_harvesters = 3
    bot.structures.append(gas)
    bot.units.append(piece(62, Unit.QUEEN))
    bot.can_afford.side_effect = lambda kind: kind != Unit.ROACHWARREN
    await pressure.on_step()
    assert not any(larva.train.called for larva in bot.larva)
    bot.can_afford.side_effect = None
    bot.build.return_value = False
    await pressure.on_step()
    bot.build.assert_awaited_once()
    bot.larva.first.train.assert_called_once_with(Unit.DRONE)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "visible, losses, structure_value, economy, expected",
    [
        (6, 6, 0, 0, True),
        (6, 3, 0, 0, True),
        (6, 2, 0, 0, False),
        (6, 6, 350, 350, True),
        (6, 6, 350, 400, False),
        (5, 6, 0, 0, False),
        (6, 0, 0, 0, False),
    ],
)
async def test_swarm_contact_recovers_early_unless_workers_are_falling(
    bot, visible, losses, structure_value, economy, expected
):
    pressure = await begin_assault(bot, count=12, now=120)
    bot.enemy_units.clear()
    for n in range(6):
        ling = piece(80 + n, Unit.ZERGLING, 95)
        ling.is_visible = n < visible
        ling.can_attack_ground = True
        ling.target_in_range.return_value = True
        bot.enemy_units.append(ling)
    bot.time = 130
    await pressure.on_step()
    bot.enemy_units.clear()
    bot.time = 130.5
    bot.state.score.killed_value_structures = structure_value
    bot.state.score.killed_minerals_economy = economy
    bot.units = bot.units.filter(lambda u: not 40 <= u.tag < 40 + losses)
    await pressure.on_step()
    assert pressure.recovery.active is expected


def test_enemy_ling_pack_keeps_first_roaches_home_through_the_short_timeout(bot):
    pressure = recovery_army(bot)
    bot.enemy_race = Race.Zerg
    pressure.recovery.ling_swarm = True
    bot.units.extend(piece(i, Unit.ZERGLING) for i in range(40, 50))
    pressure._advance()
    bot.time += 3 * pressure.MAX_WAIT
    bot.units.extend(piece(i, Unit.ROACH) for i in range(65, 70))
    pressure._advance()
    assert not any(u.attack.called for u in bot.units)
    bot.units.append(piece(70, Unit.ROACH))
    pressure._advance()
    assert not any(u.attack.called for u in bot.units)
    bot.units.extend(piece(i, Unit.ROACH) for i in range(71, 77))
    pressure._advance()
    for unit in bot.units({Unit.ZERGLING, Unit.ROACH}):
        unit.attack.assert_called_once_with(pressure.spawn)


@pytest.mark.asyncio
async def test_gas_comes_first_with_two_spare_workers_and_a_builder(bot):
    pressure = recovery_army(bot)
    bot.enemy_race = Race.Zerg
    pressure.recovery.ling_swarm = True
    bot.structures.pop()
    bot.vespene_geyser = Units([piece(501, Unit.VESPENEGEYSER, 8)], bot)
    bot.supply_workers = 9
    await pressure.on_step()
    bot.build.assert_not_awaited()
    bot.supply_workers = 10
    await pressure.on_step()
    assert bot.build.await_args.args == (Unit.EXTRACTOR,)
    gas = piece(502, Unit.EXTRACTOR)
    gas.is_ready = False
    bot.structures.append(gas)
    await pressure.on_step()
    assert bot.build.await_args.args == (Unit.ROACHWARREN,)


@pytest.mark.asyncio
async def test_marine_contact_groups_new_pairs_even_when_vision_is_lost(bot):
    pressure = await begin_assault(bot, Race.Terran, count=6)
    pair = [piece(tag, Unit.ZERGLING) for tag in (90, 91)]
    bot.units.extend(pair)
    bot.time += 1
    await pressure.on_step()
    bot.enemy_units.clear()
    bot.time += 10
    await pressure.on_step()
    assert not any(u.attack.called for u in pair)
    bot.units.extend(piece(tag, Unit.ZERGLING) for tag in (92, 93))
    await pressure.on_step()
    for ling in bot.units(Unit.ZERGLING)[-4:]:
        ling.attack.assert_called_once_with(pressure.spawn)


@pytest.mark.asyncio
async def test_marine_rally_does_not_hold_a_stranded_pair_forever(bot):
    pressure = await begin_assault(bot, Race.Terran, count=6)
    pair = [piece(tag, Unit.ZERGLING) for tag in (90, 91)]
    bot.units.extend(pair)
    await pressure.on_step()
    assert not any(u.attack.called for u in pair)
    bot.time += pressure.MAX_WAIT
    await pressure.on_step()
    for ling in pair:
        ling.attack.assert_called_once_with(pressure.spawn)


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", [Unit.SCV, Unit.MARINE])
async def test_working_pressure_keeps_advancing_against_workers_or_hidden_marines(
    bot, kind
):
    pressure = await begin_assault(bot, Race.Terran, count=6)
    enemy = bot.enemy_units.first
    enemy.type_id = kind
    enemy.is_visible = kind != Unit.MARINE
    ling = piece(90, Unit.ZERGLING)
    bot.units.append(ling)
    await pressure.on_step()
    ling.attack.assert_called_once_with(pressure.spawn)


@pytest.mark.asyncio
async def test_escorts_away_from_home_do_not_fund_gas_or_builders(bot):
    pressure = recovery_army(bot)
    pressure.escorts = {7, 8, 9, 10, 11}
    bot.vespene_geyser = Units([piece(501, Unit.VESPENEGEYSER, 8)], bot)
    await pressure.on_step()
    bot.build.assert_not_awaited()
    gas = piece(502, Unit.EXTRACTOR)
    gas.assigned_harvesters = 0
    bot.structures.append(gas)
    pressure.recovery.assign_gas(pressure.escorts)
    assert not any(w.gather.called for w in bot.workers)
    pressure.escorts.remove(7)
    pressure.recovery.assign_gas(pressure.escorts)
    assert sum(w.gather.called for w in bot.workers) == 1


@pytest.mark.parametrize("ling_swarm", [False, True])
def test_zerg_recovery_holds_two_waves_until_a_dozen_roaches_are_ready(bot, ling_swarm):
    pressure = recovery_army(bot)
    bot.enemy_race = Race.Zerg
    pressure.recovery.ling_swarm = ling_swarm
    bot.units.extend(piece(i, Unit.ROACH) for i in range(40, 51))
    front = piece(61, Unit.ROACH, 95)
    bot.units.append(front)
    pressure.deployed.add(front.tag)
    pressure._advance()
    front.attack.assert_called_once_with(pressure.spawn)
    assert not any(u.attack.called for u in bot.units(Unit.ROACH)[:-1])
    bot.units.append(piece(62, Unit.ROACH))
    pressure._advance()
    for unit in bot.units(Unit.ROACH):
        assert unit.attack.called


def test_zerg_recovery_has_a_deadline_even_when_roach_production_stops(bot):
    pressure = recovery_army(bot)
    bot.enemy_race = Race.Zerg
    bot.time = 175
    roach = piece(44, Unit.ROACH)
    bot.units.append(roach)
    pressure._advance()
    bot.time += 223
    pressure._advance()
    roach.attack.assert_not_called()
    bot.time += 1
    pressure._advance()
    roach.attack.assert_called_once_with(pressure.spawn)


def test_waiting_roaches_defend_damage_without_chasing_a_scout(bot):
    pressure = recovery_army(bot)
    bot.enemy_race = Race.Zerg
    roach = piece(93, Unit.ROACH)
    bot.units.append(roach)
    enemy = ground_enemy(bot)
    enemy.type_id = Unit.ROACH
    pressure._advance()
    roach.attack.assert_not_called()
    bot.townhalls.first.health -= 16
    pressure._advance()
    roach.attack.assert_called_once_with(enemy.position)
    assert roach.tag not in pressure.deployed


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "lost, left, roaches, army_gain, recover",
    [
        (12, 17, 0, 225, False),
        (14, 3, 0, 75, False),
        (16, 6, 1, 25, False),
        (12, 17, 1, 0, True),
        (12, 17, 2, 225, True),
        (12, 0, 0, 225, True),
    ],
)
async def test_zerg_attack_can_continue_after_killing_defenders(
    bot, lost, left, roaches, army_gain, recover
):
    pressure = await begin_assault(bot, count=lost + left)
    bot.time = 181
    score = bot.state.score
    score.killed_minerals_economy = 550
    score.killed_minerals_army = 300
    await pressure.on_step()
    bot.time = 219
    await pressure.on_step()

    bot.time = 219.5
    bot.units = bot.units.filter(lambda u: not 40 <= u.tag < 40 + lost)
    if not roaches:
        bot.enemy_units.clear()
    if roaches == 2:
        second = piece(81, Unit.ROACH, 97)
        second.is_visible = True
        bot.enemy_units.append(second)
    score.killed_minerals_army += army_gain
    await pressure.on_step()

    assert pressure.recovery.active is recover
    assert bot.build.await_count == int(recover)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "race, worker_score, delay, recover",
    [
        (Race.Zerg, 550, 31.5, False),
        (Race.Zerg, 550, 32, True),
        (Race.Zerg, 0, 1, True),
        (Race.Terran, 550, 1, True),
        (Race.Protoss, 550, 1, True),
    ],
)
async def test_defender_kills_only_buy_time_for_productive_zerg_attacks(
    bot, race, worker_score, delay, recover
):
    pressure = await begin_assault(bot, race)
    bot.time = 181
    bot.state.score.killed_minerals_economy = worker_score
    await pressure.on_step()
    bot.time = 219.5 - delay
    bot.state.score.killed_minerals_army = 75
    await pressure.on_step()
    hidden = piece(81, Unit.ROACH, 97)
    hidden.is_visible = False
    bot.enemy_units.append(hidden)
    await lose_wave(bot, pressure)

    assert pressure.recovery.active is recover
    assert bot.build.await_count == int(recover)


@pytest.mark.asyncio
@pytest.mark.parametrize("age, recover", [(4, True), (31.5, True), (32, False)])
async def test_recent_roach_pair_is_still_dangerous_after_one_dies(bot, age, recover):
    pressure = await begin_assault(bot)
    bot.time = 181
    bot.state.score.killed_minerals_economy = 400
    await pressure.on_step()

    bot.time = 219.5 - age
    second = piece(81, Unit.ROACH, 97)
    second.is_visible = True
    bot.enemy_units.append(second)
    await pressure.on_step()
    bot.enemy_units.remove(second)
    bot.state.score.killed_minerals_army = 75
    await lose_wave(bot, pressure)

    assert pressure.recovery.active is recover
    assert bot.build.await_count == int(recover)


def saturated_home(bot):
    pressure = recovery_army(bot)
    bot.time = 420
    bot.workers.extend(piece(i, Unit.DRONE) for i in range(120, 127))
    bot.supply_workers = 19
    bot.townhalls.first.is_idle = False
    bot.structures.append(piece(503, Unit.EXTRACTOR))
    bot.structures[-1].assigned_harvesters = 3
    bot.units.extend(piece(i, Unit.ROACH) for i in range(90, 94))
    bot.get_next_expansion = AsyncMock(return_value=bot.expansion_locations_list[0])
    bot.can_afford.side_effect = (
        lambda kind: kind != Unit.HATCHERY or bot.minerals >= 300
    )
    return pressure


@pytest.mark.asyncio
async def test_recovered_terran_reserves_first_expansion_before_spending_on_larvae(bot):
    pressure = saturated_home(bot)
    bot.minerals = 215
    await pressure.on_step()
    assert not any(larva.train.called for larva in bot.larva)
    bot.build.assert_not_awaited()
    bot.time += 7
    bot.minerals = 300
    await pressure.on_step()
    bot.build.assert_awaited_once_with(
        Unit.HATCHERY,
        near=bot.expansion_locations_list[0],
        max_distance=10,
        placement_step=1,
        random_alternative=False,
    )
    bot.expand_now.assert_not_awaited()
    assert not any(larva.train.called for larva in bot.larva)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "situation",
    [
        "other_race",
        "scout_damage",
        "approaching",
        "flying_attack",
        "already_ordered",
        "second_base",
        "worker_shortage",
        "not_enough_guards",
        "guards_at_front",
        "still_building",
        "no_site",
        "order_rejected",
    ],
)
async def test_expansion_saving_yields_to_defense_or_unready_home(bot, situation):
    pressure = saturated_home(bot)
    bot.minerals = 300
    if situation == "other_race":
        bot.enemy_race = Race.Protoss
    elif situation == "scout_damage":
        pressure.base_health[bot.townhalls.first.tag] = 1500
        bot.townhalls.first.health = 1480
    elif situation in ("approaching", "flying_attack"):
        enemy = ground_enemy(bot)
        enemy.is_flying = situation == "flying_attack"
    elif situation == "already_ordered":
        bot.already_pending.side_effect = lambda kind: int(kind == Unit.HATCHERY)
    elif situation == "second_base":
        bot.townhalls.append(piece(24, Unit.HATCHERY))
    elif situation == "worker_shortage":
        bot.supply_workers -= 1
    elif situation == "not_enough_guards":
        bot.units.pop()
    elif situation == "guards_at_front":
        pressure.deployed.update(bot.units(Unit.ROACH).tags)
    elif situation == "still_building":
        bot.units[-1].is_ready = False
    elif situation == "no_site":
        bot.get_next_expansion.return_value = None
    else:
        bot.build.return_value = False
    await pressure.on_step()
    assert any(larva.train.called for larva in bot.larva)
    if situation == "order_rejected":
        bot.build.assert_awaited_once()
    else:
        bot.build.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("sighting", ["scout", "hidden", "distant"])
async def test_non_threatening_sightings_allow_the_first_recovery_expansion(
    bot, sighting
):
    pressure = saturated_home(bot)
    enemy = ground_enemy(bot)
    enemy.is_visible = sighting != "hidden"
    enemy.can_attack_ground = sighting != "scout"
    if sighting == "distant":
        enemy.distance_to.side_effect = lambda target: 95
        enemy.target_in_range.return_value = False
        enemy.target_in_range.side_effect = None
    bot.minerals = 300
    await pressure.on_step()
    bot.build.assert_awaited_once()
    assert bot.build.await_args.args == (Unit.HATCHERY,)


@pytest.mark.asyncio
async def test_actual_attack_interrupts_reservation_and_sends_home_guards(bot):
    pressure = saturated_home(bot)
    await pressure.on_step()
    assert not any(larva.train.called for larva in bot.larva)
    enemy = ground_enemy(bot)
    bot.time += 1
    bot.townhalls.first.health -= 6
    await pressure.on_step()
    assert any(larva.train.called for larva in bot.larva)
    bot.build.assert_not_awaited()
    for roach in bot.units(Unit.ROACH):
        roach.attack.assert_called_once_with(enemy.position)
        assert roach.tag not in pressure.deployed


@pytest.mark.asyncio
async def test_a_full_wave_stays_until_the_first_expansion_order(bot):
    pressure = saturated_home(bot)
    bot.units.extend(piece(tag, Unit.ZERGLING) for tag in (94, 95))
    army = bot.units({Unit.ROACH, Unit.ZERGLING})
    await pressure.on_step()
    assert not any(unit.attack.called for unit in army)
    bot.time += 8
    bot.minerals = 305
    await pressure.on_step()
    bot.build.assert_awaited_once()
    assert pressure.deployed == army.tags


@pytest.mark.asyncio
async def test_an_interrupted_income_cannot_lock_the_army_or_larvae(bot):
    pressure = saturated_home(bot)
    bot.units.extend(piece(tag, Unit.ZERGLING) for tag in (94, 95))
    await pressure.on_step()
    bot.time += pressure.MAX_WAIT
    await pressure.on_step()
    assert any(larva.train.called for larva in bot.larva)
    assert pressure.deployed == bot.units({Unit.ROACH, Unit.ZERGLING}).tags
    bot.build.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("escort", [False, True])
async def test_worker_supply_includes_gas_miners_but_not_deployed_escorts(bot, escort):
    pressure = saturated_home(bot)
    bot.workers.pop()
    assert bot.supply_workers == 19 and bot.workers.amount == 18
    if escort:
        pressure.escorts.add(bot.workers.first.tag)
    bot.minerals = 300
    await pressure.on_step()
    if escort:
        bot.build.assert_not_awaited()
        assert any(larva.train.called for larva in bot.larva)
    else:
        bot.build.assert_awaited_once()
        assert bot.build.await_args.args == (Unit.HATCHERY,)


@pytest.mark.parametrize(
    "block",
    ["none", "building", "damage", "attack", "other_race", "mined_out", "no_guards"],
)
def test_only_a_working_safe_natural_gets_an_extra_miner_per_patch(bot, block):
    pressure = saturated_home(bot)
    natural = piece(25, Unit.HATCHERY, 34)
    bot.townhalls.append(natural)
    bot.mineral_field.extend(piece(i, Unit.MINERALFIELD, 39) for i in range(200, 208))
    bot.mineral_field.append(piece(208, Unit.MINERALFIELD, 5))
    if block == "building":
        natural.is_ready = False
    elif block == "damage":
        pressure.base_health[natural.tag] = natural.health
        natural.health -= 10
    elif block == "attack":
        enemy = ground_enemy(bot)
        enemy.distance_to.side_effect = lambda base: 3 if base == natural else 32
    elif block == "other_race":
        bot.enemy_race = Race.Zerg
    elif block == "mined_out":
        bot.mineral_field = Units([bot.mineral_field[-1]], bot)
    elif block == "no_guards":
        bot.units.pop()
    assert pressure._worker_target() == (27 if block == "none" else 19)
    pressure._train_larvae(True)
    bot.larva.first.train.assert_called_once_with(
        Unit.DRONE if block == "none" else Unit.ROACH
    )


def test_natural_saturation_counts_workers_already_in_production(bot):
    pressure = saturated_home(bot)
    bot.townhalls.append(piece(24, Unit.HATCHERY, 34))
    bot.mineral_field.extend(piece(i, Unit.MINERALFIELD, 39) for i in range(200, 202))
    bot.already_pending.side_effect = lambda kind: int(kind == Unit.DRONE)
    pressure._train_larvae(True)
    bot.larva.first.train.assert_called_once_with(Unit.DRONE)
    bot.larva[1].train.assert_called_once_with(Unit.ROACH)


@pytest.mark.asyncio
@pytest.mark.parametrize("scenario", ["incoming", "rejected", "no_location"])
async def test_surplus_minerals_do_not_bypass_the_first_recovery_order(bot, scenario):
    pressure = saturated_home(bot)
    bot.minerals = 450
    if scenario == "incoming":
        ground_enemy(bot)
    elif scenario == "rejected":
        bot.build.return_value = False
    else:
        bot.get_next_expansion.return_value = None
    await pressure.on_step()
    assert any(larva.train.called for larva in bot.larva)
    bot.expand_now.assert_not_awaited()
    assert bot.build.await_count == int(scenario == "rejected")


def protoss_roach_assault(bot, x=91):
    bot.enemy_race = Race.Protoss
    pressure = recovery_army(bot)
    bot.time = 343
    bot.state.score.killed_minerals_economy = 550
    bot.state.score.killed_minerals_army = 100
    bot.units.extend(piece(i, Unit.ROACH) for i in range(40, 44))
    bot.units.extend(piece(i, Unit.ZERGLING) for i in range(44, 46))
    pressure._advance()
    assert pressure.deployed == set(range(40, 46))
    bot.time = 384
    bot.units = Units([piece(i, Unit.ROACH, x) for i in range(40, 44)], bot)
    pressure._advance()
    return pressure


def wipe_roaches(bot, pressure):
    bot.time = 392
    bot.units.clear()
    pressure._advance()
    bot.time = 418
    bot.units.extend(piece(i, Unit.ROACH) for i in range(81, 87))
    pressure._advance()


def test_failed_away_wave_needs_larger_reinforcements_even_after_losing_vision(bot):
    pressure = protoss_roach_assault(bot)
    bot.state.score.killed_minerals_army += 100
    wipe_roaches(bot, pressure)
    assert not pressure.deployed
    assert not any(r.attack.called for r in bot.units)
    bot.units.extend(piece(i, Unit.ROACH) for i in range(87, 93))
    pressure._advance()
    assert pressure.deployed == bot.units.tags


def test_second_wave_waits_for_the_first_result_without_recalling_the_front(bot):
    pressure = protoss_roach_assault(bot)
    reserves = [piece(i, Unit.ROACH) for i in range(81, 87)]
    bot.units.extend(reserves)
    pressure._advance()
    assert not any(r.attack.called for r in reserves)
    assert pressure.deployed == set(range(40, 44))
    bot.state.score.killed_minerals_economy += 50
    pressure._advance()
    assert all(r.attack.called for r in reserves)


@pytest.mark.parametrize("progress", ["workers", "structures", "trade", "home"])
def test_productive_or_home_defense_losses_keep_the_normal_wave(bot, progress):
    pressure = protoss_roach_assault(bot, 9 if progress == "home" else 91)
    score = bot.state.score
    if progress == "workers":
        score.killed_minerals_economy += 50
    elif progress == "structures":
        score.killed_value_structures += 150
    elif progress == "trade":
        score.killed_minerals_army += 300
    wipe_roaches(bot, pressure)
    assert pressure.deployed == bot.units.tags


@pytest.mark.parametrize("release", ["defense", "cleared", "deadline", "progress"])
def test_failed_wave_still_protects_home_and_releases_reserves(bot, release):
    pressure = protoss_roach_assault(bot)
    wipe_roaches(bot, pressure)
    assert not pressure.deployed
    if release == "defense":
        enemy = ground_enemy(bot)
        pressure._advance()
        assert not any(r.attack.called for r in bot.units)
        bot.townhalls.first.health -= 10
        pressure._advance()
        for r in bot.units:
            r.attack.assert_called_once_with(enemy.position)
        assert not pressure.deployed
        return
    if release == "cleared":
        pressure.spawn_cleared = True
    elif release == "deadline":
        bot.time += 3 * pressure.MAX_WAIT
    else:
        bot.state.score.killed_value_structures += 100
    pressure._advance()
    assert pressure.deployed == bot.units.tags


def terran_front(bot, kind, count=1, *, visible=True, x=93):
    pressure = recovery_army(bot)
    bot.time = 335
    bot.units = Units([piece(i, Unit.ROACH, 84) for i in range(40, 46)], bot)
    pressure.deployed.update(bot.units.tags)
    for i in range(count):
        enemy = piece(100 + i, kind, x)
        enemy.is_visible = visible
        enemy.can_attack_ground = True
        bot.enemy_units.append(enemy)
    return pressure


@pytest.mark.parametrize(
    "kind, count", [(Unit.MARAUDER, 2), (Unit.SIEGETANKSIEGED, 1), (Unit.SIEGETANK, 1)]
)
def test_exposed_roaches_regroup_against_visible_armored_defenders(bot, kind, count):
    pressure = terran_front(bot, kind, count)
    bot.unit_tags_received_action.add(40)
    pressure._advance()
    bot.units.first.move.assert_not_called()
    for roach in bot.units[1:]:
        roach.move.assert_called_once_with(bot.townhalls.first.position)
        roach.attack.assert_not_called()
    bot.enemy_units.clear()
    bot.unit_tags_received_action.clear()
    bot.time += 1
    pressure._advance()
    assert not any(u.attack.called for u in bot.units)
    bot.time += pressure.MAX_WAIT
    pressure._advance()
    assert all(r.attack.called for r in bot.units)


@pytest.mark.parametrize(
    "kind, count, visible, x",
    [
        (Unit.MARAUDER, 1, True, 91),
        (Unit.MARAUDER, 3, False, 91),
        (Unit.MARINE, 4, True, 91),
        (Unit.SIEGETANKSIEGED, 1, False, 92),
        (Unit.SIEGETANKSIEGED, 1, True, 57),
        (Unit.SIEGETANKSIEGED, 1, True, 86),
    ],
)
def test_scouts_fog_and_a_tank_already_in_reach_do_not_recall_the_army(
    bot, kind, count, visible, x
):
    pressure = terran_front(bot, kind, count, visible=visible, x=x)
    pressure._advance()
    for roach in bot.units:
        roach.move.assert_not_called()
        roach.attack.assert_called_once_with(pressure.spawn)


def test_ling_support_and_actual_base_damage_have_priority_over_regrouping(bot):
    pressure = terran_front(bot, Unit.MARAUDER, 3)
    pressure._advance()
    assert not pressure.deployed
    bot.units = Units([piece(i, Unit.ROACH) for i in range(40, 46)], bot)
    bot.enemy_units.clear()
    enemy = ground_enemy(bot)
    enemy.type_id = Unit.MARAUDER
    bot.townhalls.first.health -= 20
    bot.time += 1
    pressure._advance()
    assert not pressure.deployed
    for unit in bot.units:
        unit.attack.assert_called_once_with(enemy.position)
    bot.enemy_units.clear()
    bot.time += 3
    bot.units.extend(piece(i, Unit.ZERGLING) for i in range(60, 66))
    pressure._advance()
    assert pressure.deployed == bot.units.tags


def test_screen_uses_larvae_after_roaches_are_safe_without_spending_the_last_guard(bot):
    pressure = terran_front(bot, Unit.SIEGETANKSIEGED)
    pressure._advance()
    bot.enemy_units.clear()
    bot.supply_workers = 19
    bot.units = Units([piece(i, Unit.ROACH) for i in range(40, 46)], bot)
    bot.larva = Units(bot.larva[:1], bot)
    pressure._train_larvae(True)
    bot.larva.first.train.assert_called_once_with(Unit.ZERGLING)
    bot.larva.first.train.reset_mock()
    bot.units = Units(bot.units[:3], bot)
    pressure._train_larvae(True)
    bot.larva.first.train.assert_called_once_with(Unit.ROACH)


def guarded_zerg_base(bot):
    pressure = saturated_home(bot)
    bot.enemy_race = Race.Zerg
    bot.townhalls.first.is_idle = True
    bot.townhalls.first.return_value = True
    bot.structures.append(bot.townhalls.first)
    bot.units.append(piece(505, Unit.QUEEN))
    bot.minerals = 195
    bot.vespene = 153
    bot.can_afford.side_effect = lambda kind: {
        Unit.LAIR: bot.minerals >= 150 and bot.vespene >= 100,
        Unit.SPIRE: bot.minerals >= 200 and bot.vespene >= 200,
    }.get(kind, True)
    return pressure


@pytest.mark.asyncio
async def test_recovered_zerg_uses_safe_income_before_it_goes_into_more_roaches(bot):
    pressure = guarded_zerg_base(bot)
    await pressure.on_step()
    bot.townhalls.first.assert_called_once_with(
        AbilityId.UPGRADETOLAIR_LAIR, subtract_cost=True
    )
    assert not any(larva.train.called for larva in bot.larva)

    bot.time += 1
    bot.vespene = 53
    bot.minerals = 70
    bot.already_pending.side_effect = lambda kind: int(kind == Unit.LAIR)
    bot.can_afford.side_effect = lambda kind: kind == Unit.ZERGLING
    await pressure.on_step()
    bot.larva.first.train.assert_called_once_with(Unit.ZERGLING)
    bot.build.assert_not_awaited()
    assert bot.townhalls.first.call_count == 1

    bot.time += 61
    bot.townhalls.first.type_id = Unit.LAIR
    bot.already_pending.side_effect = None
    bot.can_afford.side_effect = None
    bot.vespene = 205
    bot.minerals = 220
    await pressure.on_step()
    assert bot.build.await_args.args == (Unit.SPIRE,)
    assert bot.build.await_count == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "block",
    ["damage", "nearby", "workers", "deployed", "queen", "busy", "rejected", "gas"],
)
async def test_zerg_lair_never_stalls_defense_or_an_unready_economy(bot, block):
    pressure = guarded_zerg_base(bot)
    home = bot.townhalls.first
    if block == "damage":
        pressure.base_health[home.tag] = home.health + 12
    elif block == "nearby":
        ground_enemy(bot)
    elif block == "workers":
        bot.supply_workers -= 1
    elif block == "deployed":
        pressure.deployed.add(90)
    elif block == "queen":
        home.is_idle = False
    elif block == "busy":
        bot.unit_tags_received_action.add(home.tag)
    elif block == "rejected":
        home.return_value = False
    else:
        bot.vespene = 35
        bot.structures(Unit.EXTRACTOR).first.assigned_harvesters = 0
    await pressure.on_step()
    assert home.call_count == int(block == "rejected")
    assert any(larva.train.called for larva in bot.larva)
    bot.build.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "block", ["pending", "greater", "defending", "failed", "gas", "deadline"]
)
async def test_zerg_spire_budget_has_an_exit_and_respects_real_orders(bot, block):
    pressure = guarded_zerg_base(bot)
    bot.townhalls.first.type_id = Unit.LAIR
    bot.minerals = 201
    bot.vespene = 205
    if block == "pending":
        bot.already_pending.side_effect = lambda kind: int(kind == Unit.SPIRE)
    elif block == "greater":
        bot.structures.append(piece(507, Unit.GREATERSPIRE))
    elif block == "defending":
        enemy = ground_enemy(bot)
        pressure.base_health[bot.townhalls.first.tag] = bot.townhalls.first.health + 9
    elif block == "failed":
        bot.build.return_value = False
    elif block == "gas":
        bot.vespene = 170
        bot.structures(Unit.EXTRACTOR).first.assigned_harvesters = 0
    else:
        bot.minerals = 150
        await pressure.on_step()
        assert not any(larva.train.called for larva in bot.larva)
        bot.time += pressure.MAX_WAIT
    await pressure.on_step()
    assert bot.build.await_count == int(block == "failed")
    bot.larva.first.train.assert_called_once_with(Unit.ROACH)
    if block == "defending":
        for roach in bot.units(Unit.ROACH):
            roach.attack.assert_called_once_with(enemy.position)


@pytest.mark.asyncio
async def test_stalled_zerg_gas_cannot_disable_roaches_permanently(bot):
    pressure = guarded_zerg_base(bot)
    bot.townhalls.first.type_id = Unit.LAIR
    bot.vespene = 100
    await pressure.on_step()
    bot.larva.first.train.assert_called_once_with(Unit.ZERGLING)
    bot.larva.first.train.reset_mock()
    bot.time += 3 * pressure.MAX_WAIT
    await pressure.on_step()
    bot.larva.first.train.assert_called_once_with(Unit.ROACH)


@pytest.mark.asyncio
async def test_overlord_can_still_start_while_waiting_for_spire_gas(bot):
    pressure = guarded_zerg_base(bot)
    bot.townhalls.first.type_id = Unit.LAIR
    bot.supply_left = 0
    await pressure.on_step()
    bot.larva.first.train.assert_called_once_with(Unit.OVERLORD)


def terran_entry(bot):
    bot.enemy_race = Race.Terran
    bot.time = 118
    pressure = PoolPressure(bot)
    pressure.attacking = True
    pressure.escort_sent = True
    drone = piece(101, Unit.DRONE, 95)
    bot.workers.append(drone)
    pressure.escorts.add(drone.tag)
    ling = piece(102, Unit.ZERGLING, 92)
    bot.units = Units([ling], bot)
    pressure.deployed.add(ling.tag)
    return pressure, drone, ling


def frontline(bot, kind=Unit.MARINE, x=96):
    defender = piece(210 + len(bot.enemy_units), kind, x)
    defender.is_visible = True
    defender.can_attack_ground = True
    bot.enemy_units.append(defender)
    return defender


def test_terran_opening_engages_the_nearest_defender_instead_of_the_barracks(bot):
    pressure, drone, ling = terran_entry(bot)
    frontline(bot, Unit.SCV, 94)
    near_drone = frontline(bot, x=96)
    near_ling = frontline(bot, Unit.MARAUDER, x=91)
    bot.enemy_structures.append(piece(350, Unit.BARRACKS, 99))
    pressure._advance()
    for unit, target in ((drone, near_drone), (ling, near_ling)):
        unit.attack.assert_called_once_with(target)
        unit.is_attacking = True
        unit.order_target = target.tag
    pressure._advance()
    assert ling.attack.call_count == drone.attack.call_count == 1


@pytest.mark.parametrize("change", ["gone", "hidden", "outside"])
def test_terran_opening_never_chases_a_lost_or_distant_target(bot, change):
    pressure, drone, ling = terran_entry(bot)
    marine = frontline(bot)
    pressure._advance()
    for unit in (drone, ling):
        unit.attack.assert_called_once_with(marine)
        unit.is_attacking = True
        unit.order_target = marine.tag
        unit.attack.reset_mock()
    if change == "gone":
        bot.enemy_units.clear()
    elif change == "hidden":
        marine.is_visible = False
    else:
        bot.enemy_units.clear()
        frontline(bot, x=102)
    bot.time += 1
    pressure._advance()
    for unit in (drone, ling):
        unit.attack.assert_called_once_with(pressure.spawn)


@pytest.mark.parametrize(
    "skip", ["worker", "far", "hidden", "air", "busy", "recovery", "stale", "ramp"]
)
def test_terran_interception_only_redirects_available_melee_units_in_contact(bot, skip):
    pressure, drone, ling = terran_entry(bot)
    marine = frontline(bot, x=112 if skip == "far" else 96)
    if skip == "worker":
        marine.type_id = Unit.SCV
    elif skip == "hidden":
        marine.is_visible = False
    elif skip == "air":
        marine.is_flying = True
    elif skip == "busy":
        bot.unit_tags_received_action.update([drone.tag, ling.tag])
    elif skip == "recovery":
        pressure.recovery.active = True
    elif skip == "stale":
        bot.time = 220
    elif skip == "ramp":
        pressure.spawn = Point2((160, 5))
    pressure._advance()
    for unit in (drone, ling):
        if skip == "busy":
            unit.attack.assert_not_called()
        else:
            unit.attack.assert_called_once_with(pressure.spawn)


def test_terran_opening_keeps_a_retreating_marine_on_the_approach_to_spawn(bot):
    pressure, drone, ling = terran_entry(bot)
    marine = frontline(bot, x=96)
    pressure._advance()
    ling.attack.assert_called_once_with(marine)
    ling.attack.reset_mock()
    drone.is_attacking = True
    drone.order_target = marine.tag
    ling.is_attacking = True
    ling.order_target = marine.tag
    bot.enemy_units.clear()
    moving = frontline(bot, x=99)
    moving.tag = marine.tag
    bot.time += 0.54
    pressure._advance()
    ling.attack.assert_not_called()
    drone.attack.assert_called_once_with(marine)


def test_confirmed_kill_finishes_the_melee_order_before_resuming(bot):
    pressure, drone, ling = terran_entry(bot)
    marine = frontline(bot)
    pressure._advance()
    bot.state.dead_units = {marine.tag}
    bot.enemy_units.clear()
    for unit in (drone, ling):
        unit.is_attacking = True
        unit.order_target = marine.tag
        unit.attack.reset_mock()
    bot.time += 0.54
    pressure._advance()
    for unit in (drone, ling):
        unit.attack.assert_not_called()
        unit.is_attacking = False
        unit.order_target = None
    bot.time += 0.54
    pressure._advance()
    for unit in (drone, ling):
        unit.attack.assert_called_once_with(pressure.spawn)


@pytest.mark.asyncio
async def test_nearly_funded_spire_precedes_the_gas_starvation_deadline(bot):
    pressure = guarded_zerg_base(bot)
    bot.townhalls.first.type_id = Unit.LAIR
    bot.units.extend(piece(i, Unit.ROACH) for i in range(94, 98))
    pressure.reserve_since = 159.64
    bot.time = 384.1
    bot.minerals = 320
    bot.vespene = 192
    await pressure.on_step()
    assert not pressure.deployed
    assert not any(u.attack.called for u in bot.units(Unit.ROACH))
    bot.time += 3
    bot.vespene = 201
    await pressure.on_step()
    assert bot.build.await_args.args == (Unit.SPIRE,)
    assert pressure.deployed == bot.units(Unit.ROACH).tags


@pytest.mark.asyncio
async def test_last_seconds_of_spire_saving_do_not_prevent_defense(bot):
    pressure = guarded_zerg_base(bot)
    bot.townhalls.first.type_id = Unit.LAIR
    bot.vespene = 192
    pressure.reserve_since = 180
    await pressure.on_step()
    assert not pressure.deployed
    enemy = ground_enemy(bot)
    bot.townhalls.first.health -= 10
    bot.time += 0.54
    await pressure.on_step()
    for unit in bot.units(Unit.ROACH):
        unit.attack.assert_called_once_with(enemy.position)
    bot.build.assert_not_awaited()
    bot.larva.first.train.assert_called_once_with(Unit.ROACH)


async def start_recovery_spire(bot):
    pressure = guarded_zerg_base(bot)
    bot.townhalls.first.type_id = Unit.LAIR
    bot.minerals = 220
    bot.vespene = 200
    await pressure.on_step()
    assert bot.build.await_args.args == (Unit.SPIRE,)
    bot.structures.append(piece(506, Unit.SPIRE))
    bot.can_afford.side_effect = None
    return pressure


@pytest.mark.asyncio
async def test_protect_first_mutalisk_gas_and_order_one_after_the_spire(bot):
    pressure = await start_recovery_spire(bot)
    bot.time += 30
    bot.vespene = 80
    bot.structures[-1].is_ready = False
    await pressure.on_step()
    bot.larva.first.train.assert_called_once_with(Unit.ZERGLING)
    for larva in bot.larva:
        larva.train.reset_mock()
    bot.structures[-1].is_ready = True
    bot.time += 42
    bot.vespene = 105
    bot.minerals = 105
    await pressure.on_step()
    bot.larva.first.train.assert_called_once_with(Unit.MUTALISK)
    assert sum(larva.train.called for larva in bot.larva) == 1
    bot.larva.first.train.reset_mock()
    bot.time += 0.54
    await pressure.on_step()
    bot.larva.first.train.assert_called_once_with(Unit.ROACH)


@pytest.mark.asyncio
@pytest.mark.parametrize("block", ["pending", "existing", "attack", "supply", "rejected"])
async def test_first_air_unit_yields_to_real_orders_and_base_defense(bot, block):
    pressure = await start_recovery_spire(bot)
    bot.time += 73
    bot.vespene = 110
    if block == "pending":
        bot.already_pending.side_effect = lambda kind: int(kind == Unit.MUTALISK)
    elif block == "existing":
        bot.units.append(piece(603, Unit.MUTALISK))
    elif block == "attack":
        ground_enemy(bot)
        bot.townhalls.first.health -= 10
    elif block == "supply":
        bot.supply_left = 0
    else:
        bot.larva.first.train.side_effect = lambda kind: kind != Unit.MUTALISK
    await pressure.on_step()
    if block == "rejected":
        assert bot.larva.first.train.call_args_list[0].args == (Unit.MUTALISK,)
    bot.larva.first.train.assert_called_with(
        Unit.OVERLORD if block == "supply" else Unit.ROACH
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "mode", ["serve", "expired", "under_attack", "building", "pending", "urgent"]
)
async def test_air_order_survives_handoff_without_bypassing_a_defense_order(bot, mode):
    from production_controller import ProductionController

    pressure = await start_recovery_spire(bot)
    bot.time = 540
    bot.vespene = 125
    bot.calculate_supply_cost = Mock(return_value=2)
    board = Mock(production_queue={0: []})
    controller = ProductionController(bot, board)
    controller._process_production_queue = AsyncMock()
    controller.produce_overlords = AsyncMock()
    bot.production_controller = controller
    if mode == "expired":
        bot.time += 120
    elif mode == "under_attack":
        ground_enemy(bot)
    elif mode == "building":
        bot.structures[-1].is_ready = False
    elif mode == "pending":
        bot.already_pending.side_effect = lambda kind: int(kind == Unit.MUTALISK)
    elif mode == "urgent":
        board.production_queue[0].append((Unit.QUEEN, 1, "defense"))
    assert not await pressure.on_step()
    await controller.execute(1001)
    controller._process_production_queue.assert_awaited_once()
    if mode == "serve":
        assert controller._free_supply == bot.supply_left - 2
        await controller.execute(1002)
        bot.larva.first.train.assert_called_once_with(Unit.MUTALISK)
    else:
        assert not any(larva.train.called for larva in bot.larva)


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["refunded", "attacked", "paid", "timeout", "pending"])
async def test_retry_refunded_spire_at_another_site_once_after_guards_leave(bot, mode):
    pressure = guarded_zerg_base(bot)
    bot.townhalls.first.type_id = Unit.LAIR
    bot.units.extend(piece(i, Unit.ROACH) for i in range(94, 98))
    pressure.reserve_since = 159.64
    bot.time = 387.32
    bot.minerals, bot.vespene = 355, 200
    await pressure.on_step()
    assert bot.build.await_args.args == (Unit.SPIRE,)
    first = bot.build.await_args.kwargs["near"]
    assert pressure.deployed == bot.units(Unit.ROACH).tags

    # 이동 중에는 엔진이 비용을 먼저 차감한다. 저글링을 계속 뽑을 수 있다.
    bot.already_pending.side_effect = lambda kind: int(kind == Unit.SPIRE)
    bot.time += 0.54
    bot.minerals, bot.vespene = 170, 0
    await pressure.on_step()
    bot.larva.first.train.assert_called_once_with(Unit.ZERGLING)
    assert bot.build.await_count == 1

    bot.time = 387.32 + pressure.MAX_WAIT if mode == "timeout" else 392.68
    if mode != "pending":
        bot.already_pending.side_effect = None
    if mode == "attacked":
        ground_enemy(bot)
        bot.townhalls.first.health -= 10
    if mode == "paid":
        bot.structures.append(piece(507, Unit.SPIRE))
        bot.structures[-1].is_ready = False
    bot.minerals, bot.vespene = 240, 212
    await pressure.on_step()
    if mode == "refunded":
        assert bot.build.await_count == 2
        assert bot.build.await_args.args == (Unit.SPIRE,)
        assert bot.build.await_args.kwargs["near"].distance_to(first) > 3
        bot.time += 5
        await pressure.on_step()
        assert bot.build.await_count == 2
    else:
        assert bot.build.await_count == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["save", "danger", "guards", "timeout"])
async def test_started_spire_keeps_first_mutalisk_gas_after_departure(bot, mode):
    pressure = await start_recovery_spire(bot)
    bot.structures[-1].is_ready = False
    if mode == "timeout":
        pressure.recovery.first_muta.deadline = bot.time + 34
    bot.time += 34
    bot.vespene = 68
    if mode == "guards":
        bot.units.remove(bot.units(Unit.ROACH).first)
    pressure.deployed = bot.units(Unit.ROACH).tags
    if mode == "danger":
        ground_enemy(bot)
        bot.townhalls.first.health -= 10
    await pressure.on_step()
    kind = Unit.ZERGLING if mode == "save" else Unit.ROACH
    bot.larva.first.train.assert_called_once_with(kind)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "failure", ["unreachable", "other_drone", "other_order", "new_booking", "no_error"]
)
async def test_only_a_confirmed_failed_spire_order_releases_its_reservation(bot, failure):
    from sc2.data import ActionResult

    from local_training.production_resilience import ProductionResilience

    pressure = guarded_zerg_base(bot)
    bot.townhalls.first.type_id = Unit.LAIR
    bot.time, bot.minerals, bot.vespene = 387.32, 355, 200
    bot.actions = []
    builder = bot.workers.first
    actual_build = bot.build

    def issue(kind, **kwargs):
        bot.actions.append(SimpleNamespace(ability=AbilityId.ZERGBUILD_SPIRE, unit=builder))
        return True

    actual_build.side_effect = issue
    ProductionResilience(bot)
    await pressure.on_step()
    assert actual_build.await_count == 1
    assert bot.build_reservations == {Unit.SPIRE: bot.time}

    bot.actions.clear()
    pressure.deployed = bot.units(Unit.ROACH).tags
    error = SimpleNamespace(
        ability_id=AbilityId.ZERGBUILD_SPIRE.value,
        unit_tag=builder.tag,
        result=ActionResult.CouldntReachTarget.value,
    )
    bot.time, bot.minerals, bot.vespene = 392.68, 240, 212
    if failure == "other_drone":
        error.unit_tag = bot.workers[-1].tag
    elif failure == "other_order":
        error.ability_id = AbilityId.ZERGBUILD_ROACHWARREN.value
    elif failure == "new_booking":
        bot.build_reservations[Unit.SPIRE] = 390.0
    bot.state.action_errors = [] if failure == "no_error" else [error]
    stamp = bot.build_reservations[Unit.SPIRE]
    await pressure.on_step()
    if failure == "unreachable":
        assert actual_build.await_count == 2
        assert bot.build_reservations == {Unit.SPIRE: bot.time}
        assert actual_build.await_args_list[0].kwargs["near"].distance_to(
            actual_build.await_args_list[1].kwargs["near"]
        ) > 3
    else:
        assert actual_build.await_count == 1
        assert bot.build_reservations == {Unit.SPIRE: stamp}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "mode", ["needed", "both", "expired", "no_spire", "attack", "urgent", "pending"]
)
async def test_speed_upgrade_respects_the_first_muta_after_the_opening(bot, mode):
    from production_controller import ProductionController
    from strict_upgrade_priority import StrictUpgradePriority

    pressure = await start_recovery_spire(bot)
    bot.structures[-1].is_ready = False
    bot.time = 540
    bot.minerals, bot.vespene = 340, 127
    bot.state.upgrades = set()
    board = Mock(production_queue={0: []})
    controller = ProductionController(bot, board)
    bot.production_controller = controller
    manager = StrictUpgradePriority(bot)
    pool = bot.structures(Unit.SPAWNINGPOOL).first
    if mode == "both":
        bot.vespene = 200
    elif mode == "expired":
        bot.time += 20
    elif mode == "no_spire":
        bot.structures.pop()
    elif mode == "attack":
        ground_enemy(bot)
    elif mode == "urgent":
        board.production_queue[0].append((Unit.QUEEN, 1, "defense"))
    elif mode == "pending":
        bot.already_pending.side_effect = lambda kind: int(kind == Unit.MUTALISK)

    assert not await pressure.on_step()
    await manager.on_step()
    if mode == "needed":
        pool.research.assert_not_called()
        assert manager.reserved_gas == 0
        bot.time += 5
        bot.structures[-1].is_ready = True
        bot.calculate_supply_cost = Mock(return_value=2)
        controller.first_muta.handoff(controller)
        bot.larva.first.train.assert_called_once_with(Unit.MUTALISK)
        await manager.on_step()
    pool.research.assert_called_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("spare", ["available", "busy", "gas", "escort", "across_map"])
async def test_failed_spire_builder_is_not_sent_along_the_same_blocked_path(bot, spare):
    from sc2.data import ActionResult

    pressure = guarded_zerg_base(bot)
    recovery = pressure.recovery
    home = bot.townhalls.first
    home.type_id = Unit.LAIR
    bot.time, bot.minerals, bot.vespene = 392.68, 240, 212
    recovery.spire_retry_until = 419.32
    failed = bot.workers.first
    other = piece(661, Unit.DRONE, 65 if spare == "across_map" else 6)
    bot.workers.append(other)
    bot.unit_tags_received_action = bot.workers.tags - {failed.tag, other.tag}
    if spare == "busy":
        bot.unit_tags_received_action.add(other.tag)
    if spare == "escort":
        bot.supply_workers = 20
        pressure.escorts.add(other.tag)
    if spare == "gas":
        other.is_idle = False
        other.is_gathering = True
        other.order_target = bot.structures(Unit.EXTRACTOR).first.tag

    recovery.spire_builder = (387.32, failed.tag)
    bot.build_reservations = {Unit.SPIRE: 387.32}
    bot.state.action_errors = [
        SimpleNamespace(
            ability_id=AbilityId.ZERGBUILD_SPIRE.value,
            unit_tag=failed.tag,
            result=ActionResult.CouldntReachTarget.value,
        )
    ]
    await pressure.on_step()
    if spare == "available":
        assert bot.build.await_args.args == (Unit.SPIRE,)
        assert bot.build.await_args.kwargs.get("build_worker") is other
    else:
        bot.build.assert_not_awaited()
        assert bot.larva.first.train.called


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["ready", "empty", "under_attack", "unbuilt"])
async def test_paid_natural_does_not_block_training_from_a_ready_spire(bot, mode):
    pressure = await start_recovery_spire(bot)
    bot.time = 481.61
    bot.minerals, bot.vespene = 125, 102
    bot.already_pending.side_effect = lambda kind: int(kind == Unit.HATCHERY)
    if mode == "empty":
        bot.units.remove(bot.units(Unit.ROACH).first)
    if mode == "under_attack":
        ground_enemy(bot)
        bot.townhalls.first.health -= 10
    if mode == "unbuilt":
        bot.structures.pop()
        pressure.recovery.spire_retry_until = bot.time + 8
        bot.minerals, bot.vespene = 240, 212

    await pressure.on_step()
    assert bot.build.await_count == 1
    kind = Unit.MUTALISK if mode == "ready" else Unit.ROACH
    bot.larva.first.train.assert_called_once_with(kind)


def flank_contact(bot, marine_position):
    pressure, drone, _ = terran_entry(bot)
    pressure.spawn = Point2((38.5, 122.5))
    bot.time = 120.54
    drone.position = Point2((44.6, 124.44))
    drone.distance_to.side_effect = lambda p: drone.position.distance_to(p.position)
    defender = frontline(bot)
    defender.position = Point2(marine_position)
    defender.distance_to.side_effect = lambda p: defender.position.distance_to(p.position)
    drone.is_attacking = True
    drone.order_target = defender.tag
    pressure.intercepts[drone.tag] = defender.tag
    return pressure, drone, defender


def test_flanking_marine_can_stay_on_the_approach_outside_melee_contact(bot):
    pressure, drone, marine = flank_contact(bot, (40.65, 118.41))
    assert drone.distance_to(marine.position) > drone.distance_to(pressure.spawn) > 6
    pressure._advance()
    drone.attack.assert_not_called()
    assert pressure.intercepts[drone.tag] == marine.tag
    marine.is_visible = False
    pressure._advance()
    drone.attack.assert_called_once_with(pressure.spawn)


@pytest.mark.parametrize("position", [(36, 122), (40, 115), (39, 116.7)])
def test_lateral_pursuit_stops_beyond_spawn_or_outside_the_fight(bot, position):
    pressure, drone, _ = flank_contact(bot, position)
    pressure._advance()
    drone.attack.assert_called_once_with(pressure.spawn)
    assert drone.tag not in pressure.intercepts


def test_an_unengaged_escort_does_not_start_a_long_flank_chase(bot):
    pressure, drone, _ = flank_contact(bot, (40.65, 118.41))
    pressure.intercepts.clear()
    drone.is_attacking = False
    drone.order_target = None
    pressure._advance()
    drone.attack.assert_called_once_with(pressure.spawn)


def gateway_entry(bot):
    bot.enemy_race = Race.Protoss
    bot.time = 122
    pressure = PoolPressure(bot)
    pressure.escort_sent = pressure.attacking = True
    drone = piece(130, Unit.DRONE, 97)
    bot.workers.append(drone)
    pressure.escorts.add(drone.tag)
    ling = piece(131, Unit.ZERGLING, 89)
    bot.units = Units([ling], bot)
    pressure.deployed.add(ling.tag)
    base = piece(148, Unit.NEXUS, 100)
    gate = piece(149, Unit.GATEWAY, 94)
    pylon = piece(150, Unit.PYLON, 91)
    pylon.health = pylon.health_max = 200
    pylon.shield = pylon.shield_max = 200
    for building in (base, gate, pylon):
        building.is_visible = True
        bot.enemy_structures.append(building)
    return pressure, drone, ling, gate, pylon


def test_first_wave_cuts_the_single_power_source_of_two_gateways(bot):
    pressure, drone, ling, gate, pylon = gateway_entry(bot)
    other = piece(159, Unit.PYLON, 106)
    other.is_visible = True
    other_gate = piece(160, Unit.GATEWAY, 109)
    other_gate.is_visible = True
    nearby = piece(161, Unit.GATEWAY, 92)
    nearby.is_visible = True
    bot.enemy_structures.extend([other, other_gate, nearby])
    pressure._advance()
    for unit in (drone, ling):
        unit.attack.assert_called_once_with(pylon)
        unit.order_target = pylon.tag
        unit.is_attacking = True
    pressure._advance()
    for unit in (drone, ling):
        unit.attack.assert_called_once_with(pylon)


@pytest.mark.parametrize(
    "skip",
    [
        "hidden",
        "unknown",
        "unready",
        "no_gate",
        "replacement",
        "late",
        "busy",
        "recovery",
        "other_race",
        "cleared",
    ],
)
def test_power_cut_does_not_override_normal_orders(bot, skip):
    pressure, drone, ling, gate, pylon = gateway_entry(bot)
    if skip == "hidden":
        pylon.is_visible = False
    elif skip == "unknown":
        gate.is_visible = False
    elif skip == "unready":
        pylon.is_ready = False
    elif skip == "no_gate":
        gate.type_id = Unit.ASSIMILATOR
    elif skip == "replacement":
        backup = piece(159, Unit.PYLON, 93)
        backup.is_visible = True
        bot.enemy_structures.append(backup)
    elif skip == "late":
        bot.time = 141
    elif skip == "busy":
        bot.unit_tags_received_action.update([drone.tag, ling.tag])
    elif skip == "recovery":
        pressure.recovery.active = True
    elif skip == "other_race":
        bot.enemy_race = Race.Terran
    elif skip == "cleared":
        pressure.spawn_cleared = True
    pressure._advance()
    for unit in (drone, ling):
        if skip == "busy":
            unit.attack.assert_not_called()
        else:
            unit.attack.assert_called_once_with(pressure.spawn)
        unit.move.assert_not_called()


def test_power_cut_switches_back_to_the_base_after_target_loss(bot):
    pressure, drone, ling, gate, pylon = gateway_entry(bot)
    pressure._advance()
    for unit in (drone, ling):
        unit.attack.assert_called_once_with(pylon)
        unit.order_target = pylon.tag
        unit.is_attacking = True
        unit.attack.reset_mock()
    pylon.is_visible = False
    backup = piece(155, Unit.PYLON, 90)
    backup.is_visible = True
    bot.enemy_structures.append(backup)
    pressure._advance()
    for unit in (drone, ling):
        unit.attack.assert_called_once_with(pressure.spawn)


def test_failed_power_cut_order_falls_back_to_normal_attack(bot):
    pressure, drone, ling, gate, pylon = gateway_entry(bot)
    ling.attack.side_effect = [False, True]
    pressure._advance()
    assert [call.args[0] for call in ling.attack.call_args_list] == [
        pylon,
        pressure.spawn,
    ]
    drone.attack.assert_called_once_with(pylon)


def test_unseen_gateway_approach_ends_on_entering_the_base(bot):
    pressure, drone, ling, _, _ = gateway_entry(bot)
    bot.enemy_structures.clear()
    ling.is_moving = False
    pressure._advance()
    ling.move.assert_called_once_with(pressure.spawn)
    ling.attack.assert_not_called()
    drone.attack.assert_called_once_with(pressure.spawn)
    ling.is_moving = True
    pressure._advance()
    ling.move.assert_called_once_with(pressure.spawn)


def test_gateway_target_never_takes_units_from_damaged_home(bot):
    pressure, drone, ling, gate, pylon = gateway_entry(bot)
    defender = piece(159, Unit.ZERGLING)
    bot.units.append(defender)
    enemy = ground_enemy(bot)
    pressure._advance()
    bot.townhalls.first.health -= 20
    pressure._advance()
    defender.attack.assert_called_once_with(enemy.position)
    assert defender.tag not in pressure.deployed


@pytest.mark.parametrize("change", ["backup", "gate_destroyed", "timeout"])
def test_power_cut_ends_when_disabling_the_gateway_is_no_longer_possible(bot, change):
    pressure, drone, ling, gate, pylon = gateway_entry(bot)
    pressure._advance()
    for unit in (drone, ling):
        unit.attack.assert_called_once_with(pylon)
        unit.order_target = pylon.tag
        unit.is_attacking = True
        unit.attack.reset_mock()
    if change == "backup":
        backup = piece(155, Unit.PYLON, 93)
        backup.is_visible = True
        bot.enemy_structures.append(backup)
    elif change == "gate_destroyed":
        bot.enemy_structures.remove(gate)
    else:
        bot.time = 136
    pressure._advance()
    for unit in (drone, ling):
        unit.attack.assert_called_once_with(pressure.spawn)


@pytest.mark.parametrize("visible_gate", [False, True])
def test_approach_reveals_gateway_power_beyond_the_nexus(bot, visible_gate):
    pressure, drone, ling, gate, pylon = gateway_entry(bot)
    base = bot.enemy_structures(Unit.NEXUS).first
    outer = piece(177, Unit.PYLON, 84)
    outer.is_visible = True
    bot.enemy_structures = Units([outer], bot)
    bot.time = 118.93
    ling.is_moving = False
    pressure._advance()
    ling.move.assert_called_once_with(pressure.spawn)
    drone.attack.reset_mock()

    bot.time = 119.46
    bot.is_visible.return_value = True
    bot.enemy_structures.append(base)
    if visible_gate:
        bot.enemy_structures.append(gate)
    ling.is_moving = True
    ling.order_target = pressure.spawn
    pressure._advance()
    ling.attack.assert_not_called()
    ling.move.assert_called_once_with(pressure.spawn)
    drone.attack.assert_called_once_with(pressure.spawn)

    bot.time = 122.14
    if not visible_gate:
        bot.enemy_structures.append(gate)
    bot.enemy_structures.append(pylon)
    pressure._advance()
    ling.attack.assert_called_once_with(pylon)


@pytest.mark.parametrize("stop", ["backup", "timeout", "recovery", "cleared"])
def test_gateway_scout_does_not_keep_moving_when_the_attack_ends(bot, stop):
    pressure, _, ling, _, pylon = gateway_entry(bot)
    buildings = bot.enemy_structures
    bot.enemy_structures = Units([], bot)
    ling.is_moving = False
    pressure._advance()
    ling.move.assert_called_once_with(pressure.spawn)
    ling.is_moving = True
    ling.order_target = pressure.spawn
    if stop == "backup":
        spare = piece(180, Unit.PYLON, 93)
        spare.is_visible = True
        buildings.append(spare)
    else:
        buildings.remove(pylon)
        if stop == "timeout":
            bot.time = 140
        elif stop == "recovery":
            pressure.recovery.active = True
        else:
            pressure.spawn_cleared = True
    bot.enemy_structures = buildings
    pressure._advance()
    ling.attack.assert_called_once_with(pressure.spawn)


def gateway_wave(bot):
    pressure, drone, ling, gate, pylon = gateway_entry(bot)
    group = [piece(tag, Unit.ZERGLING, 82) for tag in range(181, 186)]
    bot.units.extend(group)
    pressure.deployed.update(u.tag for u in group)
    return pressure, drone, ling, pylon


def test_escorts_make_room_for_lings_hitting_a_forward_pylon(bot):
    pressure, drone, ling, pylon = gateway_wave(bot)
    zealot = frontline(bot, Unit.ZEALOT, 96)
    pressure._advance()
    drone.attack.assert_called_once_with(zealot)
    ling.attack.assert_called_once_with(pylon)
    drone.is_attacking = ling.is_attacking = True
    drone.order_target, ling.order_target = zealot.tag, pylon.tag
    pressure._advance()
    assert drone.attack.call_count == ling.attack.call_count == 1


@pytest.mark.parametrize("scenario", ["hidden", "far", "air", "worker"])
def test_screening_drone_uses_attack_move_without_a_close_guard(bot, scenario):
    pressure, drone, ling, pylon = gateway_wave(bot)
    guard = frontline(bot, Unit.ZEALOT, 93 if scenario == "far" else 96)
    if scenario == "hidden":
        guard.is_visible = False
    elif scenario == "air":
        guard.is_flying = True
    elif scenario == "worker":
        guard.type_id = Unit.PROBE
    pressure._advance()
    drone.attack.assert_called_once_with(pressure.spawn)
    ling.attack.assert_called_once_with(pylon)


@pytest.mark.parametrize("scenario", ["rear", "no_wave", "outside", "busy"])
def test_escort_screen_depends_on_an_approaching_wave_and_exposed_power(bot, scenario):
    pressure, drone, ling, pylon = gateway_wave(bot)
    frontline(bot, Unit.ZEALOT, 96)
    if scenario == "rear":
        bot.enemy_structures.remove(pylon)
        pylon = piece(192, Unit.PYLON, 99)
        pylon.is_visible = True
        bot.enemy_structures.append(pylon)
    elif scenario == "no_wave":
        bot.units.clear()
        bot.units.append(ling)
    elif scenario == "outside":
        bot.workers.remove(drone)
        drone = piece(193, Unit.DRONE, 77)
        pressure.escorts.add(drone.tag)
        bot.workers.append(drone)
    else:
        bot.unit_tags_received_action.add(drone.tag)
    pressure._advance()
    if scenario == "busy":
        drone.attack.assert_not_called()
    else:
        drone.attack.assert_called_once_with(pylon)
    ling.attack.assert_called_once_with(pylon)


@pytest.mark.parametrize("change", ["hidden", "retreat", "duplicate"])
def test_pylon_escort_releases_a_guard_without_chasing_it_out_of_reach(bot, change):
    pressure, drone, ling, pylon = gateway_wave(bot)
    guard = frontline(bot, Unit.ADEPT, 96)
    pressure._advance()
    drone.attack.assert_called_once_with(guard)
    ling.attack.assert_called_once_with(pylon)
    drone.is_attacking = True
    drone.order_target = guard.tag
    drone.attack.reset_mock()
    guard.is_visible = False
    if change == "retreat":
        moving = frontline(bot, Unit.ADEPT, 91)
        moving.tag = guard.tag
    elif change == "duplicate":
        drone.order_target = pressure.spawn
    pressure._advance()
    if change == "duplicate":
        drone.attack.assert_not_called()
    else:
        drone.attack.assert_called_once_with(pressure.spawn)


def test_escort_rejoins_pylon_attack_when_the_ling_wave_is_lost(bot):
    pressure, drone, ling, pylon = gateway_wave(bot)
    pressure._advance()
    drone.attack.assert_called_once_with(pressure.spawn)
    drone.is_attacking = True
    drone.order_target = pressure.spawn
    drone.attack.reset_mock()
    bot.units.clear()
    bot.units.append(ling)
    pressure._advance()
    drone.attack.assert_called_once_with(pylon)


def command_center_contact(bot, kind=Unit.COMMANDCENTER):
    pressure, worker, marine = flank_contact(bot, (40.52, 117.77))
    worker.position = Point2((44.27, 125.15))
    bot.time = 121.61
    base = piece(209, kind)
    base.is_visible = True
    base.radius = 2.5
    base.position = pressure.spawn
    base.distance_to.side_effect = base.position.distance_to
    bot.enemy_structures.append(base)
    return pressure, worker, marine, base


@pytest.mark.parametrize(
    "kind", [Unit.COMMANDCENTER, Unit.ORBITALCOMMAND, Unit.PLANETARYFORTRESS]
)
def test_engaged_marine_rounding_a_visible_base_is_not_dropped_at_the_midline(bot, kind):
    pressure, worker, marine, base = command_center_contact(bot, kind)
    assert 6 < worker.distance_to(marine) < 10
    assert worker.distance_to(marine) ** 2 > (
        worker.distance_to(base) ** 2 + marine.distance_to(base) ** 2
    )
    pressure._advance()
    worker.attack.assert_not_called()
    assert pressure.intercepts[worker.tag] == marine.tag


@pytest.mark.parametrize(
    "change",
    ["hidden", "lifted", "depot", "far_edge", "lost", "moved", "different", "reaper"],
)
def test_approach_grace_is_limited_to_the_visible_command_center_fight(bot, change):
    pressure, worker, marine, base = command_center_contact(bot)
    if change == "hidden":
        base.is_visible = False
    elif change == "lifted":
        base.is_flying = True
    elif change == "depot":
        base.type_id = Unit.SUPPLYDEPOT
    elif change == "far_edge":
        marine.position = pressure.spawn.towards(worker.position, -3)
    elif change == "lost":
        marine.is_visible = False
    elif change == "moved":
        marine.position = Point2((40.52, 116.75))
    elif change == "different":
        marine.tag += 1
    elif change == "reaper":
        marine.type_id = Unit.REAPER
    pressure._advance()
    worker.attack.assert_called_once_with(pressure.spawn)
    assert worker.tag not in pressure.intercepts


def first_escort_wave(bot, supply):
    bot.time = 109.3
    bot.supply_left = supply
    bot.larva = Units(bot.larva[:1], bot)
    pressure = PoolPressure(bot)
    pressure.escort_sent = True
    pressure.attacking = True
    pressure.deployed = set(range(50, 60))
    return pressure


@pytest.mark.parametrize("left", [1, 2])
def test_terran_reinforcements_use_open_slots_before_another_overlord(bot, left):
    pressure = first_escort_wave(bot, left)
    bot.minerals = 75
    pressure._train_larvae(pool_ready=True)
    bot.larva.first.train.assert_called_once_with(Unit.ZERGLING)


def test_last_terran_slot_is_spent_once_and_then_supply_recovers(bot):
    larvae = bot.larva
    pressure = first_escort_wave(bot, 1)
    bot.larva = larvae
    pressure._train_larvae(pool_ready=True)
    larvae[0].train.assert_called_once_with(Unit.ZERGLING)
    larvae[1].train.assert_called_once_with(Unit.OVERLORD)
    assert not any(u.train.called for u in larvae[2:])


@pytest.mark.parametrize(
    "case",
    [
        "zerg",
        "protoss",
        "not_ready",
        "no_escort",
        "waiting",
        "wiped",
        "lost_overlord",
        "blocked",
        "recovery",
        "cleared",
        "late",
    ],
)
def test_ordinary_supply_buffer_outside_the_first_terran_wave(bot, case):
    pressure = first_escort_wave(bot, 2)
    if case == "zerg":
        bot.enemy_race = Race.Zerg
    elif case == "protoss":
        bot.enemy_race = Race.Protoss
    elif case == "no_escort":
        pressure.escort_sent = False
    elif case == "waiting":
        pressure.attacking = False
    elif case == "wiped":
        pressure.deployed.clear()
    elif case == "lost_overlord":
        bot.supply_cap = 14
    elif case == "blocked":
        bot.supply_left = 0
    elif case == "recovery":
        pressure.recovery.active = True
        bot.supply_workers = pressure.recovery.WORKER_TARGET
    elif case == "cleared":
        pressure.spawn_cleared = True
    elif case == "late":
        bot.time = pressure.RECOVERY_AT
    pressure._train_larvae(pool_ready=case != "not_ready")
    bot.larva.first.train.assert_called_once_with(Unit.OVERLORD)


def finishing_attack(bot):
    pressure, _, ling, gate, pylon = gateway_entry(bot)
    pylon.health = 36
    pylon.shield = 0
    pressure._advance()
    ling.attack.assert_called_once_with(pylon)
    ling.is_attacking = True
    ling.order_target = pylon.tag
    ling.attack.reset_mock()
    bot.time = 135.54
    return pressure, ling, gate, pylon


def test_finish_a_damaged_pylon_in_contact_instead_of_resetting_the_order(bot):
    pressure, ling, _, pylon = finishing_attack(bot)
    pressure._advance()
    assert pressure.gateway.target is pylon
    pylon.health = 12
    bot.time = 137.68
    pressure._advance()
    ling.attack.assert_not_called()
    bot.time = 138.21
    bot.enemy_structures.remove(pylon)
    pressure._advance()
    ling.attack.assert_called_once_with(pressure.spawn)


@pytest.mark.parametrize(
    "change",
    [
        "shield",
        "late",
        "hidden",
        "gate_lost",
        "backup",
        "far",
        "new_tag",
        "cleared",
        "recovery",
        "no_order",
        "lost_contact",
    ],
)
def test_pylon_finish_needs_the_same_exposed_target_and_melee_contact(bot, change):
    pressure, ling, gate, pylon = finishing_attack(bot)
    if change == "shield":
        pylon.shield = 90
    elif change == "late":
        bot.time = 141.1
    elif change == "hidden":
        pylon.is_visible = False
    elif change == "gate_lost":
        gate.is_visible = False
    elif change == "backup":
        other = piece(201, Unit.PYLON, 96)
        other.is_visible = True
        bot.enemy_structures.append(other)
    elif change == "far":
        ling.distance_to.side_effect = lambda _: 4
    elif change == "new_tag":
        pylon.tag = 189
    elif change == "cleared":
        pressure.spawn_cleared = True
    elif change == "recovery":
        pressure.recovery.active = True
    elif change == "no_order":
        ling.order_target = pressure.spawn
    elif change == "lost_contact":
        pylon.is_visible = False
        pressure._advance()
        pylon.is_visible = True
        bot.time += 0.54
    pressure._advance()
    assert pressure.gateway.target is None
    assert not pressure.gateway.scouting
    assert all(call.args != (pylon,) for call in ling.attack.call_args_list)


def after_pylon_falls(bot, kind=Unit.ZEALOT):
    pressure, ling, _, pylon = finishing_attack(bot)
    bot.enemy_structures.remove(pylon)
    bot.state.dead_units = {pylon.tag}
    enemy = piece(189, kind, x=92)
    enemy.is_visible = True
    bot.enemy_units.append(enemy)
    return pressure, ling, enemy


@pytest.mark.parametrize("kind", [Unit.ZEALOT, Unit.ADEPT, Unit.STALKER])
def test_confirmed_pylon_loss_frees_lings_to_fight_nearby_defenders(bot, kind):
    pressure, ling, enemy = after_pylon_falls(bot, kind)
    pressure._advance()
    ling.attack.assert_called_once_with(enemy)
    ling.order_target = enemy.tag
    bot.time = 154
    bot.state.dead_units.clear()
    pressure._advance()
    ling.attack.assert_called_once_with(enemy)

    enemy.is_visible = False
    pressure._advance()
    assert ling.attack.call_count == 2
    assert ling.attack.call_args.args == (pressure.spawn,)


@pytest.mark.parametrize(
    "change",
    [
        "unconfirmed",
        "hidden",
        "flyer",
        "probe",
        "far",
        "away",
        "late",
        "recovery",
        "cleared",
        "busy",
        "replacement",
    ],
)
def test_lost_sight_or_unrelated_targets_do_not_turn_the_opening_into_a_chase(
    bot, change
):
    pressure, ling, enemy = after_pylon_falls(bot)
    if change == "unconfirmed":
        bot.state.dead_units.clear()
    elif change == "hidden":
        enemy.is_visible = False
    elif change == "flyer":
        enemy.is_flying = True
    elif change == "probe":
        enemy.type_id = Unit.PROBE
    elif change == "far":
        enemy.position = Point2((95, 5))
    elif change == "away":
        ling.distance_to.side_effect = lambda u: 28 if u == pressure.spawn else 2
    elif change == "late":
        bot.time = 185
    elif change == "recovery":
        pressure.recovery.active = True
    elif change == "cleared":
        pressure.spawn_cleared = True
    elif change == "busy":
        bot.unit_tags_received_action.add(ling.tag)
    elif change == "replacement":
        bot.state.dead_units = {190}
    pressure._advance()
    if change == "busy":
        ling.attack.assert_not_called()
    else:
        ling.attack.assert_called_once_with(pressure.spawn)


@pytest.mark.parametrize("scouting", [True, False])
def test_supply_for_an_active_gateway_attack_is_available_before_the_next_overlord(
    bot, scouting
):
    pressure = first_escort_wave(bot, 2)
    bot.enemy_race = Race.Protoss
    if scouting:
        pressure.gateway.scouting = True
    else:
        pressure.gateway.tag = 85
        pressure.gateway.target = piece(85, Unit.PYLON)
    pressure._train_larvae(pool_ready=True)
    bot.larva.first.train.assert_called_once_with(Unit.ZERGLING)


def test_a_protoss_escort_does_not_delay_a_supply_blocked_larva(bot):
    pressure = first_escort_wave(bot, 0)
    bot.enemy_race = Race.Protoss
    pressure.gateway.scouting = True
    pressure._train_larvae(pool_ready=True)
    bot.larva.first.train.assert_called_once_with(Unit.OVERLORD)


def test_old_pylon_tag_alone_is_not_a_reason_to_delay_supply(bot):
    pressure = first_escort_wave(bot, 2)
    bot.enemy_race = Race.Protoss
    pressure.gateway.tag = 85
    pressure._train_larvae(pool_ready=True)
    bot.larva.first.train.assert_called_once_with(Unit.OVERLORD)


def post_pylon_reserves(bot, count):
    pressure, _, defender = after_pylon_falls(bot)
    defender.target_in_range.return_value = False
    pressure._advance()
    assert pressure.gateway.breached
    bot.state.dead_units.clear()
    bot.time = 137.14
    squad = [piece(i, Unit.ZERGLING) for i in range(201, 201 + count)]
    bot.units.extend(squad)
    return pressure, squad


def test_send_four_reinforcements_after_the_pylon_falls(bot):
    pressure, squad = post_pylon_reserves(bot, 4)
    pressure._advance()
    for ling in squad:
        assert ling.tag in pressure.deployed
        ling.attack.assert_called_once_with(pressure.spawn)


@pytest.mark.parametrize("case", ["pair", "uncertain", "late", "recovery"])
def test_keep_grouping_if_the_pylon_window_is_not_open(bot, case):
    pressure, squad = post_pylon_reserves(bot, 2 if case == "pair" else 4)
    if case == "uncertain":
        pressure.gateway.breached = False
    if case == "late":
        bot.time = pressure.RECOVERY_AT
    if case == "recovery":
        pressure.recovery.active = True
    pressure._advance()
    for ling in squad:
        assert ling.tag not in pressure.deployed
        ling.attack.assert_not_called()


@pytest.mark.parametrize("attack", [True, False])
def test_a_pylon_kill_preserves_home_defense_and_reserve_timeout(bot, attack):
    pressure, squad = post_pylon_reserves(bot, 2)
    enemy = ground_enemy(bot)
    pressure._advance()
    for ling in squad:
        ling.attack.assert_not_called()
    if attack:
        bot.townhalls.first.health -= 25
        bot.time += 1
    else:
        bot.time += pressure.MAX_WAIT + 0.1
    pressure._advance()
    for ling in squad:
        assert (ling.tag in pressure.deployed) is not attack
        ling.attack.assert_called_once_with(enemy.position if attack else pressure.spawn)


def ling_pack_at_expansion(bot):
    pressure, worker, hatch, wave = zerg_escort_at_expansion(bot)
    hatch.is_ready = False
    bot.time = 117.86
    pressure._advance()
    pack = [
        piece(70 + i, Unit.ZERGLING, x)
        for i, x in enumerate((11, 10.5, 10, 11.25, 11.5, 9))
    ]
    for enemy in pack:
        enemy.is_visible = True
        enemy.target_in_range.return_value = False
    pack[0].target_in_range.side_effect = lambda unit: unit == worker
    bot.enemy_units.extend(pack)
    bot.time = 118.39
    return pressure, worker, wave, pack


def test_lings_switch_from_the_hatchery_to_the_near_edge_of_an_attacking_pack(bot):
    pressure, worker, wave, pack = ling_pack_at_expansion(bot)
    worker.health -= 5
    pressure._advance()
    for ling in wave:
        ling.attack.assert_called_once_with(pack[-1])


@pytest.mark.parametrize(
    "condition", ["hidden", "distant", "other_unit", "small", "late", "cleared"]
)
def test_only_a_visible_nearby_ling_pack_changes_the_escort_target(bot, condition):
    pressure, worker, wave, pack = ling_pack_at_expansion(bot)
    if condition == "hidden":
        pack[-1].is_visible = False
    elif condition == "distant":
        bot.enemy_units.remove(pack[-2])
        scout = piece(85, Unit.ZERGLING, x=30)
        scout.is_visible = True
        bot.enemy_units.append(scout)
    elif condition == "other_unit":
        pack[-2].type_id = Unit.DRONE
    elif condition == "small":
        bot.enemy_units.remove(pack[-2])
    elif condition == "late":
        bot.time = pressure.RECOVERY_AT
    elif condition == "cleared":
        pressure.spawn_cleared = True
    worker.health -= 5
    pressure._advance()
    for ling in wave:
        ling.attack.assert_called_once_with(pack[0])


@pytest.mark.parametrize("situation", ["intact", "out_of_range", "attacker_hidden"])
def test_a_ling_pack_without_a_confirmed_hit_does_not_redirect_the_wave(bot, situation):
    pressure, worker, wave, pack = ling_pack_at_expansion(bot)
    if situation != "intact":
        worker.health -= 5
    if situation == "out_of_range":
        pack[0].target_in_range.side_effect = lambda _: False
    elif situation == "attacker_hidden":
        pack[0].is_visible = False
    pressure._advance()
    for ling in wave:
        ling.attack.assert_not_called()


async def en_route_warren(bot):
    from sc2.data import ActionResult

    from local_training.production_resilience import ProductionResilience

    bot.enemy_race = Race.Zerg
    recovery = recovery_army(bot).recovery
    bot.structures.pop()
    bot.structures.append(piece(491, Unit.EXTRACTOR, 7))
    bot.time = 152.68
    build = bot.build
    ProductionResilience(bot)
    home = bot.townhalls.first
    assert await recovery.prepare(home, set())
    order = build.await_args.kwargs
    assert bot.build_reservations == {Unit.ROACHWARREN: bot.time}
    bot.time = 155.89
    bot.already_pending.side_effect = lambda kind: int(kind == Unit.ROACHWARREN)
    assert not await recovery.prepare(home, set())
    build.assert_awaited_once()
    bot.time = 156.96
    bot.already_pending.side_effect = None
    bot.state.action_errors = [
        SimpleNamespace(
            unit_tag=order["build_worker"].tag,
            ability_id=AbilityId.ZERGBUILD_ROACHWARREN.value,
            result=ActionResult.CouldntReachTarget.value,
        )
    ]
    return recovery, build, order


@pytest.mark.asyncio
@pytest.mark.parametrize("delay", ["none", "minerals", "workers"])
async def test_unreachable_warren_retries_once_on_a_different_path(bot, delay):
    recovery, build, first = await en_route_warren(bot)
    home = bot.townhalls.first
    error = bot.state.action_errors[0]
    if delay != "none":
        if delay == "minerals":
            bot.can_afford.return_value = False
        else:
            bot.unit_tags_received_action = bot.workers.tags - {
                first["build_worker"].tag
            }
        await recovery.prepare(home, set())
        build.assert_awaited_once()
        bot.state.action_errors.clear()
        bot.can_afford.return_value = True
        bot.unit_tags_received_action.clear()
        bot.time += 2
    assert await recovery.prepare(home, set())
    assert build.await_count == 2
    assert build.await_args.args == (Unit.ROACHWARREN,)
    second = build.await_args.kwargs
    assert first["build_worker"].tag != second["build_worker"].tag
    assert first["near"].distance_to(second["near"]) > 3
    assert bot.build_reservations == {Unit.ROACHWARREN: bot.time}
    error.unit_tag = second["build_worker"].tag
    bot.state.action_errors = [error]
    retry_at = bot.time
    bot.time += 3
    assert not await recovery.prepare(home, set())
    assert bot.build_reservations == {Unit.ROACHWARREN: retry_at}
    assert build.await_count == 2


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "case",
    [
        "other_worker",
        "other_order",
        "unrelated_error",
        "pending",
        "building",
        "newer",
        "silent",
    ],
)
async def test_unconfirmed_warren_failure_does_not_release_a_reservation(bot, case):
    recovery, build, _ = await en_route_warren(bot)
    error = bot.state.action_errors[0]
    if case == "other_worker":
        error.unit_tag += 1
    elif case == "other_order":
        error.ability_id = AbilityId.ZERGBUILD_SPIRE.value
    elif case == "unrelated_error":
        error.result = 0
    elif case == "pending":
        bot.already_pending.side_effect = lambda kind: int(kind == Unit.ROACHWARREN)
    elif case == "building":
        bot.structures.append(piece(502, Unit.ROACHWARREN))
    elif case == "newer":
        bot.build_reservations[Unit.ROACHWARREN] = 155
    else:
        bot.state.action_errors.clear()
    prior = bot.build_reservations.copy()
    assert not await recovery.prepare(bot.townhalls.first, set())
    build.assert_awaited_once()
    assert bot.build_reservations == prior


def approaching_unpowered_gate(bot):
    pressure, drone, ling, pylon = gateway_wave(bot)
    gate = bot.enemy_structures(Unit.GATEWAY).first
    bot.enemy_structures.remove(pylon)
    outer = piece(399, Unit.PYLON, 84)
    outer.is_visible = True
    bot.enemy_structures.append(outer)
    bot.time = 119.46
    bot.is_visible.return_value = True
    ling.is_moving = True
    ling.order_target = pressure.spawn
    return pressure, drone, ling, gate, pylon


def test_gateway_column_changes_heading_until_the_power_source_appears(bot):
    pressure, _, ling, gate, pylon = approaching_unpowered_gate(bot)
    far = piece(394, Unit.GATEWAY, 97)
    far.is_visible = True
    bot.enemy_structures.insert(0, far)
    pressure._advance()
    ling.move.assert_called_once_with(gate.position)
    ling.attack.assert_not_called()
    ling.order_target = gate.position
    bot.time = 120
    pressure._advance()
    ling.move.assert_called_once_with(gate.position)
    bot.enemy_structures.append(pylon)
    bot.time = 120.54
    pressure._advance()
    ling.attack.assert_called_once_with(pylon)


@pytest.mark.parametrize(
    "stop",
    ["hidden", "late", "busy", "cleared", "recovery", "small", "backup", "distant"],
)
def test_gateway_search_needs_an_active_wave_and_a_visible_unpowered_gate(bot, stop):
    pressure, _, ling, gate, pylon = approaching_unpowered_gate(bot)
    if stop == "hidden":
        gate.is_visible = False
    elif stop == "late":
        bot.time = 130
    elif stop == "busy":
        bot.unit_tags_received_action.add(ling.tag)
    elif stop == "cleared":
        pressure.spawn_cleared = True
    elif stop == "recovery":
        pressure.recovery.active = True
    elif stop == "small":
        bot.units = Units([ling], bot)
    elif stop == "backup":
        spare = piece(400, Unit.PYLON, 93)
        spare.is_visible = True
        bot.enemy_structures.extend([pylon, spare])
    elif stop == "distant":
        bot.enemy_structures.remove(gate)
        unrelated = piece(405, Unit.GATEWAY, 67)
        unrelated.is_visible = True
        bot.enemy_structures.append(unrelated)
    pressure._advance()
    ling.move.assert_not_called()
    if stop == "busy":
        ling.attack.assert_not_called()
    else:
        ling.attack.assert_called_once_with(pressure.spawn)


def test_rejected_gateway_approach_does_not_block_an_attack(bot):
    pressure, _, ling, gate, _ = approaching_unpowered_gate(bot)
    ling.move.return_value = False
    pressure._advance()
    ling.move.assert_called_once_with(gate.position)
    ling.attack.assert_called_once_with(pressure.spawn)


@pytest.mark.parametrize("reason", ["lost_sight", "timeout", "backup", "busy"])
def test_a_gateway_detour_is_released_when_it_is_no_longer_useful(bot, reason):
    pressure, _, ling, gate, pylon = approaching_unpowered_gate(bot)
    pressure._advance()
    ling.move.assert_called_once_with(gate.position)
    ling.order_target = gate.position
    ling.move.reset_mock()
    if reason == "lost_sight":
        gate.is_visible = False
    elif reason == "timeout":
        bot.time = 128.04
    elif reason == "backup":
        spare = piece(408, Unit.PYLON, 93)
        spare.is_visible = True
        bot.enemy_structures.extend([pylon, spare])
    else:
        bot.unit_tags_received_action.add(ling.tag)
    pressure._advance()
    if reason in {"lost_sight", "timeout"}:
        ling.move.assert_called_once_with(pressure.spawn)
        ling.attack.assert_not_called()
    elif reason == "backup":
        ling.move.assert_not_called()
        ling.attack.assert_called_once_with(pressure.spawn)
    else:
        ling.move.assert_not_called()
        ling.attack.assert_not_called()


def rebuilding_mineral_line(bot):
    pressure = recovery_army(bot)
    pressure.recovery.ling_swarm = True
    bot.enemy_race = Race.Zerg
    bot.time = 191.25
    bot.supply_workers = 13
    bot.workers.append(piece(99, Unit.DRONE, 8.5))
    bot.units.append(piece(55, Unit.QUEEN))
    gas = piece(501, Unit.EXTRACTOR, 3)
    gas.assigned_harvesters = 3
    bot.structures.append(gas)
    bot.structures(Unit.ROACHWARREN).first.is_ready = False
    for i, x in enumerate((10, 12, -25), 120):
        patch = piece(i, Unit.MINERALFIELD, x)
        patch._proto.pos = patch.position
        bot.mineral_field.append(patch)
    return pressure


@pytest.mark.asyncio
async def test_repelled_ling_wave_puts_one_spine_between_home_and_its_minerals(bot):
    pressure = rebuilding_mineral_line(bot)
    bot.unit_tags_received_action.add(99)
    await pressure._produce()
    bot.build.assert_awaited_once_with(
        Unit.SPINECRAWLER,
        near=Point2((8.4, 5)),
        build_worker=bot.workers[8],
        random_alternative=False,
        placement_step=1,
    )
    assert not any(larva.train.called for larva in bot.larva)
    bot.already_pending.side_effect = lambda kind: int(kind == Unit.SPINECRAWLER)
    await pressure._produce()
    bot.build.assert_awaited_once()
    bot.larva.first.train.assert_called_once_with(Unit.DRONE)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "case",
    [
        "normal", "other_race", "cleared", "late", "short", "escorting",
        "no_warren", "existing", "distant_minerals", "busy", "building",
    ],
)
async def test_mineral_spine_does_not_interrupt_normal_production(bot, case):
    pressure = rebuilding_mineral_line(bot)
    if case == "normal":
        pressure.recovery.ling_swarm = False
    elif case == "other_race":
        bot.enemy_race = Race.Protoss
    elif case == "cleared":
        pressure.spawn_cleared = True
    elif case == "late":
        bot.time = 208
    elif case == "short":
        bot.supply_workers = 12
    elif case == "escorting":
        pressure.escorts.add(99)
    elif case == "no_warren":
        bot.structures.remove(bot.structures(Unit.ROACHWARREN).first)
        bot.already_pending.side_effect = lambda kind: int(kind == Unit.ROACHWARREN)
    elif case == "existing":
        bot.structures.append(piece(211, Unit.SPINECRAWLER))
    elif case == "distant_minerals":
        bot.mineral_field = Units([bot.mineral_field[-1]], bot)
    elif case == "busy":
        bot.unit_tags_received_action.update(bot.workers.tags)
    elif case == "building":
        bot.townhalls.first.is_ready = False
    await pressure._produce()
    bot.build.assert_not_awaited()
    bot.larva.first.train.assert_called_once_with(Unit.DRONE)


@pytest.mark.asyncio
async def test_mineral_spine_saves_briefly_but_failed_placement_releases_larvae(bot):
    pressure = rebuilding_mineral_line(bot)
    bot.can_afford.side_effect = lambda kind: kind != Unit.SPINECRAWLER
    await pressure._produce()
    bot.build.assert_not_awaited()
    assert not any(larva.train.called for larva in bot.larva)
    bot.can_afford.side_effect = None
    bot.build.return_value = False
    await pressure._produce()
    assert bot.build.await_args.args == (Unit.SPINECRAWLER,)
    bot.larva.first.train.assert_called_once_with(Unit.DRONE)


@pytest.mark.asyncio
async def test_mineral_spine_does_not_save_twice_while_builder_is_walking(bot):
    pressure = rebuilding_mineral_line(bot)
    await pressure._produce()
    bot.build.assert_awaited_once()
    bot.time += 0.54
    bot.can_afford.side_effect = lambda kind: kind != Unit.SPINECRAWLER
    await pressure._produce()
    bot.build.assert_awaited_once()
    bot.larva.first.train.assert_called_once_with(Unit.DRONE)
    bot.time += 0.54
    bot.can_afford.side_effect = None
    await pressure._produce()
    bot.build.assert_awaited_once()
