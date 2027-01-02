"""The early attack for games that start with eight workers."""

import json
import math
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from sc2.data import Race, Result
from sc2.ids.ability_id import AbilityId
from sc2.ids.unit_typeid import UnitTypeId as Unit
from sc2.position import Point2
from sc2.units import Units

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import core.manager_factory as manager_factory
import wicked_zerg_bot_pro_impl as implementation
from game_config import GameConfig
from rush_fakes import HOME, SPAWN, Game, Piece, last_orders
from strategy.eight_worker_rush import SETTINGS, EightWorkerRush


def rush_log(caplog):
    return [r.message for r in caplog.records if r.message.startswith("[RUSH]")]


@pytest.fixture
def start_bot(monkeypatch, tmp_path):
    """Run the real on_start with a given start, without the other managers."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(implementation, "BotStepIntegrator", Mock())
    factory = Mock()
    factory.return_value.initialize_all.return_value = {"succeeded": 0, "total": 0}
    factory.return_value.get_all_managers.return_value = {}
    monkeypatch.setattr(manager_factory, "ManagerFactory", factory)

    async def start(workers=8, supply_cap=12, enemy_starts=(SPAWN,), **options):
        bot = implementation.WickedZergBotProImpl(**options)
        bot.game_info = SimpleNamespace(
            map_name="Test",
            start_locations=list(enemy_starts),
            player_start_location=HOME,
        )
        bot.state = SimpleNamespace(game_loop=0)
        bot.enemy_race = Race.Protoss
        bot.supply_cap = supply_cap
        bot.workers = Units([Mock(tag=i) for i in range(workers)], bot)
        bot.client = SimpleNamespace(game_step=8)
        bot.production_controller = Mock()
        await bot.on_start()
        return bot

    return start


async def test_rush_starts_with_eight_workers_by_default(start_bot):
    bot = await start_bot()
    assert isinstance(bot.eight_worker_rush, EightWorkerRush)


async def test_requested_opening_is_played_with_eight_workers(start_bot):
    bot = await start_bot(opening="pool-pressure")
    assert bot.eight_worker_rush is None
    assert bot.pool_pressure is not None
    assert bot.client.game_step == 12


async def test_map_with_several_enemy_starts_keeps_the_normal_bot(start_bot):
    starts = (SPAWN, Point2((20, 90)), Point2((180, 90)))
    bot = await start_bot(enemy_starts=starts)
    assert bot.eight_worker_rush is None
    assert bot.atlas_opening is not None


@pytest.mark.parametrize("workers, cap", [(12, 14), (7, 12), (9, 12), (8, 14)])
@pytest.mark.parametrize("opening", ["standard", "pool-pressure"])
async def test_any_other_start_keeps_the_normal_opening(
    start_bot, workers, cap, opening
):
    bot = await start_bot(workers, cap, opening=opening)
    assert bot.eight_worker_rush is None
    assert (bot.pool_pressure is not None) == (opening == "pool-pressure")
    assert (bot.atlas_opening is not None) == (opening == "standard")
    assert bot.client.game_step == (12 if opening == "pool-pressure" else 8)


async def test_training_games_never_rush(start_bot):
    bot = await start_bot(train_mode=True)
    assert bot.eight_worker_rush is None


async def test_configuration_can_switch_the_rush_off(start_bot, monkeypatch):
    monkeypatch.setattr(GameConfig, "USE_EIGHT_WORKER_RUSH", False)
    bot = await start_bot()
    assert bot.eight_worker_rush is None
    assert bot.atlas_opening is not None


@pytest.fixture
async def playing_bot(start_bot):
    """A started rush; the next manager in line only counts its steps."""
    bot = await start_bot()
    bot.units = Units([], bot)
    bot.pool_pressure = SimpleNamespace(on_step=AsyncMock(return_value=True))
    bot.logger = Mock()
    return bot


async def test_saved_result_names_the_rush_as_the_opening(
    playing_bot, monkeypatch, tmp_path
):
    bot = playing_bot
    monkeypatch.setattr(implementation, "__file__", str(tmp_path / "bot.py"))
    bot._organize_replay = Mock()
    bot.eight_worker_rush.on_step = AsyncMock(return_value=True)
    await bot.on_step(0)
    await bot.on_end(Result.Victory)
    saved = json.loads((tmp_path / "logs/game_results.json").read_text())
    assert saved[-1]["opening"] == "eight-worker-rush"


async def test_normal_openings_wait_while_the_rush_is_in_control(playing_bot):
    bot = playing_bot
    bot.eight_worker_rush.on_step = AsyncMock(return_value=True)
    await bot.on_step(0)
    await bot.on_step(1)
    assert bot.eight_worker_rush.on_step.await_count == 2
    bot.pool_pressure.on_step.assert_not_awaited()


async def test_worker_defence_waits_while_the_rush_commands_the_drones(playing_bot):
    bot = playing_bot
    bot.worker_rush = Mock()
    bot.eight_worker_rush.on_step = AsyncMock(side_effect=[True, False])
    await bot.on_step(0)
    bot.worker_rush.on_step.assert_not_called()

    await bot.on_step(1)
    bot.worker_rush.on_step.assert_called_once()


async def test_error_in_the_rush_hands_the_game_to_the_normal_bot(playing_bot):
    bot = playing_bot
    rush = bot.eight_worker_rush

    async def fail():
        rush.set_game_step()
        raise RuntimeError("no path")

    rush.on_step = fail
    bot.client.game_step = 12
    await bot.on_step(0)
    assert bot.eight_worker_rush is None
    assert bot.played_opening == "standard"
    assert bot.client.game_step == 12
    bot.logger.exception.assert_called_once()
    bot.pool_pressure.on_step.assert_awaited_once()


async def test_rush_that_ends_itself_hands_the_game_to_the_normal_bot(playing_bot):
    bot = playing_bot
    rush = bot.eight_worker_rush
    bot.client.game_step = 12
    rush.set_game_step()
    rush.on_step = AsyncMock(side_effect=[True, False])
    await bot.on_step(0)
    assert bot.client.game_step == 4
    bot.pool_pressure.on_step.assert_not_awaited()

    await bot.on_step(1)
    assert bot.eight_worker_rush is None
    assert bot.client.game_step == 12
    bot.pool_pressure.on_step.assert_awaited_once()
    assert bot.played_opening == "eight-worker-rush"
    bot.logger.exception.assert_not_called()


async def test_error_while_preparing_the_rush_keeps_the_normal_opening(
    start_bot, monkeypatch, caplog
):
    monkeypatch.setattr(EightWorkerRush, "__init__", Mock(side_effect=ValueError))
    bot = await start_bot()
    assert bot.eight_worker_rush is None
    assert bot.atlas_opening is not None
    (error,) = [r for r in caplog.records if r.levelname == "ERROR"]
    assert error.message.startswith("[RUSH]") and error.exc_info[0] is ValueError


async def test_log_names_the_chosen_rush_and_its_settings(start_bot, caplog):
    caplog.set_level("INFO")
    await start_bot(opening="pool-pressure")
    assert rush_log(caplog) == []
    await start_bot()
    (line,) = rush_log(caplog)
    assert "Protoss" in line and str(SETTINGS[Race.Protoss]) in line


async def test_results_of_a_rush_contain_the_real_counts(
    playing_bot, monkeypatch, tmp_path
):
    bot = playing_bot
    monkeypatch.setattr(implementation, "__file__", str(tmp_path / "bot.py"))
    bot._organize_replay = Mock()
    bot.eight_worker_rush.on_step = AsyncMock(return_value=True)
    base, second = (Piece(None, Unit.HATCHERY, 20) for _ in range(2))
    pool = Piece(None, Unit.SPAWNINGPOOL, 26)
    drones = [Piece(None, Unit.DRONE, 17) for _ in range(9)]
    bot._starting_base_tags = {base.tag}
    bot.units, bot.structures = Units(drones[:8], bot), Units([base], bot)
    await bot.on_step(0)
    bot.units, bot.structures = Units(drones, bot), Units([base, second, pool], bot)
    await bot.on_step(22)
    await bot.on_unit_destroyed(drones[0].tag)
    await bot.on_end(Result.Victory)

    saved = json.loads((tmp_path / "logs/game_results.json").read_text())[-1]
    assert saved["workers_created"] == 9
    assert saved["units_lost"] == 1
    assert saved["expansions_built"] == 1
    build = next((tmp_path / "logs").glob("build_order_*.json"))
    built = [row["structure"] for row in json.loads(build.read_text())["build_order"]]
    assert built == ["HATCHERY", "HATCHERY", "SPAWNINGPOOL"]


async def test_rush_does_not_survive_into_the_next_game(playing_bot):
    playing_bot.eight_worker_rush.on_step = AsyncMock(return_value=True)
    await playing_bot.on_step(0)
    playing_bot._reset_all_managers()
    assert playing_bot.eight_worker_rush is None
    assert playing_bot.played_opening == "standard"


def new_game(race=Race.Protoss):
    game = Game(race)
    game.patches = [Piece(game, Unit.MINERALFIELD, 14)]
    game.hatchery = game.add(Unit.HATCHERY, 20)
    return game


async def started(race=Race.Protoss, drones=8, way=134.0, leg=18.0):
    """A rush after its first step, with the given walking distances."""
    game = new_game(race)
    game.add(Unit.DRONE, 17, amount=drones)
    game.client.query_pathing = AsyncMock(return_value=leg)

    async def paths(pairs):
        return [way + start.distance_to(end) / 1000 for start, end in pairs]

    game.client.query_pathings = paths
    rush = EightWorkerRush(game)
    assert await rush.on_step()
    game.settle()
    return game, rush


async def attacking(race=Race.Protoss):
    """Ten drones and eight zerglings have just started the attack."""
    game, rush = await started(race, drones=13)
    game.add(Unit.SPAWNINGPOOL, 26)
    game.time = rush.last_departure
    await rush.on_step()
    group = [u for u in game.workers if u.tag in rush.drones]
    group += game.add(Unit.ZERGLING, 30, amount=8)
    for unit in group:
        unit.place(*rush.rally)
    game.time = 150.0
    await rush.on_step()
    game.settle()
    return game, rush, group


def trained(pieces):
    return [p.given[-1][1] if p.given else None for p in pieces]


async def test_first_step_splits_the_drones_and_shortens_the_game_step():
    game = new_game()
    far = Piece(game, Unit.MINERALFIELD, 14, 56)
    game.patches.append(far)
    upper = game.add(Unit.DRONE, 17, 55)
    lower = game.add(Unit.DRONE, 17, 49)
    rush = EightWorkerRush(game)
    assert await rush.on_step() is True
    assert game.client.game_step == 4
    assert upper.given[0] == ("gather", far)
    assert lower.given[0] == ("gather", game.patches[0])

    game.client.game_step = 6
    await rush.on_step()
    assert game.client.game_step == 6


async def test_build_order_is_drone_pool_drones_overlord_zerglings():
    game, rush = await started()
    drone, pool, overlord = Unit.DRONE, Unit.SPAWNINGPOOL, Unit.OVERLORD
    for minerals, supply, expected in (
        (49, 8, None),
        (50, 8, drone),
        (199, 9, None),
    ):
        game.minerals, game.supply_used = minerals, supply
        larva = game.add(Unit.LARVA, 20)
        await rush.on_step()
        assert trained([larva]) == [expected]
        game.own.remove(larva)
    assert game.built == []

    game.minerals, game.time = 200, 20.0
    await rush.on_step()
    assert [kind for kind, _ in game.built] == [pool]
    game.pending[pool] = 1
    await rush.on_step()
    assert len(game.built) == 1

    game.minerals, game.supply_used = 300, 8
    larvae = game.add(Unit.LARVA, 20, amount=4)
    await rush.on_step()
    assert trained(larvae) == [overlord, drone, drone, drone]


async def test_pool_is_ordered_again_when_its_drone_was_lost():
    game, rush = await started()
    drone, pool = Unit.DRONE, Unit.SPAWNINGPOOL
    rush.order = [pool, drone]
    game.minerals, game.time = 200, 20.0
    await rush.on_step()
    game.pending[pool] = 1
    await rush.on_step()
    assert rush.order == [drone]

    game.pending[pool] = 0
    game.minerals, game.time = 199, 24.0
    larva = game.add(Unit.LARVA, 20)
    await rush.on_step()
    assert larva.given == [] and len(game.built) == 1
    game.minerals = 200
    await rush.on_step()
    assert [kind for kind, _ in game.built] == [pool, pool]

    game.pending[pool] = 1
    await rush.on_step()
    await rush.on_step()
    assert trained([larva]) == [drone] and len(game.built) == 2


@pytest.mark.parametrize("departed", [False, True])
async def test_destroyed_pool_is_replaced_during_the_opening(departed):
    game, rush = await started(drones=13)
    rush.order = []
    pool = game.add(Unit.SPAWNINGPOOL, 26)
    game.time = rush.last_departure if departed else 60.0
    await rush.on_step()
    assert rush.departed is departed
    game.own.remove(pool)
    game.minerals = 200
    await rush.on_step()
    assert [kind for kind, _ in game.built] == [Unit.SPAWNINGPOOL]


@pytest.mark.parametrize("at_home", [0, 1])
async def test_drones_come_before_a_new_pool_when_too_few_are_at_home(at_home):
    game, rush = await started(drones=10 + at_home)
    rush.order = []
    pool = game.add(Unit.SPAWNINGPOOL, 26)
    game.time = rush.last_departure
    await rush.on_step()
    assert rush.departed
    game.own.remove(pool)
    larva = game.add(Unit.LARVA, 20)
    game.minerals = 200
    await rush.on_step()
    assert trained([larva]) == [Unit.DRONE] and game.built == []

    game.own.remove(larva)
    game.add(Unit.DRONE, 16, amount=2 - at_home)
    game.minerals = 200
    await rush.on_step()
    assert [kind for kind, _ in game.built] == [Unit.SPAWNINGPOOL]


async def test_zerglings_wait_for_the_pool_and_for_supply():
    game, rush = await started()
    rush.order = []
    pool = game.add(Unit.SPAWNINGPOOL, 26, is_ready=False)
    game.minerals, game.supply_used = 400, 10
    larvae = game.add(Unit.LARVA, 20, amount=3)
    await rush.on_step()
    assert trained(larvae) == [None] * 3

    pool.is_ready = True
    await rush.on_step()
    assert trained(larvae) == [Unit.OVERLORD, Unit.ZERGLING, Unit.ZERGLING]

    game.settle()
    game.pending[Unit.OVERLORD] = 1
    game.minerals, game.supply_used = 400, 12
    await rush.on_step()
    assert all(not larva.given for larva in larvae)


@pytest.mark.parametrize(
    "race, way, leg, departure, latest_start",
    [
        # arrival - leg / 3.94 - 1 limits the start, the way there the departure
        (Race.Protoss, 197.0, 39.4, 101.0, 152.0),
        (Race.Zerg, 118.2, 19.7, 103.0, 140.0),
        (Race.Zerg, 197.0, 39.4, 145.7 - 51.0, 145.7),
        (Race.Terran, 118.2, 19.7, 103.0, 157.0),
    ],
)
async def test_drones_leave_early_enough_for_the_walk(
    race, way, leg, departure, latest_start
):
    _, rush = await started(race, way=way, leg=leg)
    assert rush.latest_start == pytest.approx(latest_start, abs=0.06)
    assert rush.last_departure == pytest.approx(departure, abs=0.06)


async def test_rally_is_the_closest_open_place_around_the_enemy_natural():
    game = new_game()
    game.add(Unit.DRONE, 17, amount=8)
    game.in_pathing_grid = lambda p: not (150 < p[0] < 154 and 48 < p[1] < 52)
    rush = EightWorkerRush(game)
    await rush.on_step()
    natural = Point2((160, 50))
    assert rush.rally.distance_to(natural) == pytest.approx(8)
    assert rush.rally.x == pytest.approx(natural.x - 8 * math.cos(math.pi / 8))


async def test_stage_and_rally_are_reachable_without_a_detour():
    game = new_game()
    game.add(Unit.DRONE, 17, amount=8)
    door = HOME.offset((5, 0))

    async def paths(pairs):
        """No way from our base to the north and a long one to the south."""
        return [
            (
                0
                if start == door and end.y > 50
                else start.distance_to(end) + 30 * (start == door and end.y < 45)
            )
            for start, end in pairs
        ]

    game.client.query_pathings = paths
    rush = EightWorkerRush(game)
    await rush.on_step()
    stage = rush.army.stage
    assert stage.distance_to(SPAWN.offset((-5, 0))) == pytest.approx(55, abs=1)
    assert 45 <= stage.y <= 50
    assert 45 <= rush.rally.y <= 50


@pytest.mark.parametrize("left, unit", [(1, Unit.DRONE), (2, Unit.ZERGLING)])
async def test_two_drones_keep_mining_during_the_attack(left, unit):
    game, rush = await started(drones=10 + left)
    game.add(Unit.SPAWNINGPOOL, 26)
    game.time = rush.last_departure
    await rush.on_step()
    larva = game.add(Unit.LARVA, 20)
    game.minerals, game.supply_cap = 50, 20
    await rush.on_step()
    assert trained([larva]) == [unit]


async def test_ten_drones_that_carry_nothing_leave_together():
    game, rush = await started(drones=14)
    game.time = rush.last_departure
    await rush.on_step()
    assert not rush.departed
    game.add(Unit.SPAWNINGPOOL, 26, is_ready=False)
    carrying = list(game.workers)[:2]
    for drone in carrying:
        drone.is_carrying_resource = True
    game.time = rush.last_departure - 0.1
    await rush.on_step()
    assert not any(d.given for d in game.workers)

    game.time = rush.last_departure
    await rush.on_step()
    leaving = [d for d in game.workers if d.given == [("move", rush.rally)]]
    assert len(leaving) == 10
    assert not set(carrying) & set(leaving)


async def test_attack_waits_for_eight_zerglings_and_all_but_one_drone():
    game, rush = await started(drones=13)
    game.add(Unit.SPAWNINGPOOL, 26)
    game.time = rush.last_departure
    await rush.on_step()
    drones = [d for d in game.workers if d.tag in rush.drones]
    zerglings = game.add(Unit.ZERGLING, 30, amount=8)
    for unit in drones + zerglings[:7]:
        unit.place(*rush.rally)
    game.time += 30
    await rush.on_step()
    assert not rush.squad

    zerglings[7].place(*rush.rally)
    drones[0].place(100)
    await rush.on_step()
    assert rush.squad == {u.tag for u in drones[1:] + zerglings}
    late = game.add(Unit.ZERGLING, 30)
    game.time += 11
    await rush.on_step()
    assert rush.squad == {u.tag for u in [*drones, *zerglings, late]}


@pytest.mark.parametrize("enemies", [1, 2])
async def test_two_enemies_at_the_rally_point_start_the_attack(enemies):
    game, rush = await started(drones=13)
    game.add(Unit.SPAWNINGPOOL, 26)
    game.time = rush.last_departure
    await rush.on_step()
    early = [d for d in game.workers if d.tag in rush.drones][:3]
    for drone in early:
        drone.place(*rush.rally)
    game.add_foe(Unit.ZEALOT, rush.rally.x + 5, rush.rally.y, amount=enemies)
    await rush.on_step()
    assert rush.squad == ({d.tag for d in early} if enemies == 2 else set())


async def test_waiting_zerglings_attack_an_intruder_before_they_leave():
    game, rush = await started()
    zergling = game.add(Unit.ZERGLING, 30)
    probe = game.add_foe(Unit.PROBE, 24)
    await rush.on_step()
    assert zergling.given == [("attack", probe)]
    game.foes.clear()
    game.settle()
    await rush.on_step()
    assert zergling.given == [("move", rush.rally)]


async def test_enemy_army_is_remembered_until_it_dies():
    game, rush = await started()
    zealot = game.add_foe(Unit.ZEALOT, 100)
    ray = game.add_foe(Unit.VOIDRAY, 100, is_flying=True)
    game.add_foe(Unit.PROBE, 100)
    game.add_foe(Unit.OBSERVER, 100, is_flying=True)
    game.time = 80.0
    await rush.on_step()
    assert rush.seen == {zealot.tag: (80.0, 1.2, False), ray.tag: (80.0, 1.8, True)}

    game.foes.clear()
    game.time = 90.0
    game.state.dead_units = {zealot.tag}
    await rush.on_step()
    assert list(rush.seen) == [ray.tag]


async def test_attack_starts_with_four_zerglings_after_the_latest_start():
    game, rush = await started(drones=3)
    game.add(Unit.SPAWNINGPOOL, 26)
    zerglings = game.add(Unit.ZERGLING, rush.rally.x, rush.rally.y, amount=4)
    game.time = rush.latest_start
    await rush.on_step()
    assert not rush.squad
    game.time += 0.1
    await rush.on_step()
    assert rush.squad == {u.tag for u in zerglings}


async def test_drones_go_home_when_the_first_fight_is_lost():
    game, rush, group = await attacking()
    for unit in group:
        unit.place(174)
    game.add_foe(Unit.ZEALOT, 178, amount=9)
    game.time += 3.9
    await rush.on_step()
    drones = [u for u in group if u.type_id == Unit.DRONE]
    home = ("gather", game.patches[0])
    assert home not in last_orders(drones)

    game.settle()
    game.time += 0.1
    await rush.on_step()
    assert last_orders(drones) == [home] * 10
    assert rush.squad == {u.tag for u in group if u.type_id == Unit.ZERGLING}

    game.settle()
    await rush.on_step()
    assert not any(d.given for d in drones)


async def test_drones_go_home_once_the_enemy_base_is_cleared():
    game, rush, group = await attacking()
    game.time += 12.1
    await rush.on_step()
    for unit in group:
        unit.place(178)
    game.time += 0.2
    await rush.on_step()
    game.settle()
    game.time += 3.1
    await rush.on_step()
    drones = [u for u in group if u.type_id == Unit.DRONE]
    assert {d.tag for d in drones} <= rush.squad
    game.seen = {SPAWN}
    await rush.on_step()
    zerglings = [u for u in group if u.type_id == Unit.ZERGLING]
    assert last_orders(drones) == [("gather", game.patches[0])] * 10
    hidden = min(
        (p for p in game.expansion_locations_list if p != SPAWN),
        key=lambda p: p.distance_to(zerglings[0]),
    )
    assert last_orders(zerglings) == [("attack", hidden)] * 8


async def waiting_at_home(race=Race.Protoss):
    """The first fight is over and lost; the first wave gathers at home."""
    game, rush, group = await attacking(race)
    game.time += 12.1
    await rush.on_step()
    for unit in group:
        game.own.remove(unit)
    rush.fight.lost = True
    game.settle()
    return game, rush


@pytest.mark.parametrize("seconds, joins", [(59.9, True), (60.0, False)])
async def test_new_zerglings_join_the_first_fight_for_a_minute(seconds, joins):
    game, rush, _ = await attacking()
    game.time = rush.started_at + 12
    await rush.on_step()
    assert rush.opening
    game.time += 0.1
    await rush.on_step()
    assert not rush.opening
    zergling = game.add(Unit.ZERGLING, 30)
    game.time = rush.started_at + seconds
    await rush.on_step()
    assert (zergling.tag in rush.squad) is joins


async def test_only_zerglings_near_home_leave_a_lost_fight():
    game, rush, group = await attacking()
    zerglings = [u for u in group if u.type_id == Unit.ZERGLING]
    zerglings[0].place(90)
    game.add_foe(Unit.ZEALOT, 174, amount=20)
    game.time += 12.1
    await rush.on_step()
    await rush.on_step()
    assert rush.squad == {z.tag for z in zerglings[1:]}


@pytest.mark.parametrize("time, size", [(371.9, 22), (372.0, 8)])
async def test_second_wave_leaves_with_enough_zerglings(time, size):
    game, rush = await waiting_at_home()
    zerglings = game.add(Unit.ZERGLING, 27, amount=size - 1)
    game.time = time
    await rush.on_step()
    assert not any(z.given for z in zerglings)

    zerglings.append(game.add(Unit.ZERGLING, 27))
    await rush.on_step()
    assert last_orders(zerglings) == [("attack", rush.army.stage)] * size


async def test_second_wave_gathers_before_it_fights():
    game, rush = await waiting_at_home()
    zerglings = game.add(Unit.ZERGLING, 27, amount=22)
    await rush.on_step()
    for zergling in zerglings[:18]:
        zergling.place(*rush.army.stage)
    await rush.on_step()
    assert not rush.squad
    zerglings[18].place(*rush.army.stage)
    await rush.on_step()
    assert rush.squad == {z.tag for z in zerglings}


async def test_second_wave_meets_at_the_rally_point_against_terran():
    game, rush = await waiting_at_home(Race.Terran)
    zerglings = game.add(Unit.ZERGLING, 27, amount=22)
    await rush.on_step()
    await rush.on_step()
    assert last_orders(zerglings) == [("move", rush.rally)] * 22


@pytest.mark.parametrize("race, follows", [(Race.Terran, True), (Race.Protoss, False)])
async def test_defender_follows_its_wave_only_to_the_rally_point(race, follows):
    game, rush = await waiting_at_home(race)
    zerglings = game.add(Unit.ZERGLING, 27, amount=22)
    await rush.on_step()
    meeting = rush.rally if race == Race.Terran else rush.army.stage
    for zergling in zerglings[1:]:
        zergling.place(*meeting)
    game.add_foe(Unit.ZERGLING, 24, health=1)
    await rush.on_step()
    assert rush.squad == {z.tag for z in zerglings[1:]}

    game.foes.clear()
    game.settle()
    await rush.on_step()
    assert zerglings[0].given == ([("move", meeting)] if follows else [])


async def test_waiting_zerglings_send_only_as_many_defenders_as_needed():
    game, rush = await waiting_at_home()
    game.add(Unit.QUEEN, 20)
    zerglings = game.add(Unit.ZERGLING, 27, amount=10)
    probe = game.add_foe(Unit.PROBE, 24)
    await rush.on_step()
    assert last_orders(zerglings).count(("attack", probe)) == 2


@pytest.mark.parametrize("helper", [None, Unit.QUEEN])
async def test_drones_defend_only_without_a_queen_and_zerglings(helper):
    game, rush = await waiting_at_home()
    if helper:
        game.add(helper, 20)
    zealot = game.add_foe(Unit.ZEALOT, 28)
    await rush.on_step()
    drones = list(game.workers)
    attacks = last_orders(drones).count(("attack", zealot))
    assert attacks == (0 if helper else len(drones))

    game.foes.clear()
    game.settle()
    await rush.on_step()
    mining = last_orders(drones).count(("gather", game.patches[0]))
    assert helper or mining == len(drones)


async def test_idle_zerglings_wait_in_front_of_the_hatchery():
    game, rush = await waiting_at_home()
    zergling = game.add(Unit.ZERGLING, 20)
    await rush.on_step()
    assert zergling.given == [("move", Point2((27, 50)))]


async def test_wave_makes_an_overlord_before_the_supply_is_used_up():
    game, rush = await waiting_at_home()
    larvae = game.add(Unit.LARVA, 20, amount=2)
    game.minerals, game.supply_used = 150, 11
    await rush.on_step()
    assert trained(larvae) == [Unit.OVERLORD, Unit.DRONE]


async def test_larvae_restore_six_drones_before_the_next_zerglings():
    game, rush = await waiting_at_home()
    larvae = game.add(Unit.LARVA, 20, amount=5)
    game.minerals, game.supply_cap, game.supply_used = 250, 30, 5
    await rush.on_step()
    assert trained(larvae) == [Unit.DRONE] * 3 + [Unit.ZERGLING] * 2


async def test_destroyed_pool_is_replaced_while_the_wave_gathers():
    game, rush = await waiting_at_home()
    await rush.on_step()
    game.own.remove(game.structures(Unit.SPAWNINGPOOL).first)
    game.add(Unit.DRONE, 16, amount=3)
    larva = game.add(Unit.LARVA, 20)
    game.minerals, game.supply_cap = 199, 20
    await rush.on_step()
    assert larva.given == [] and game.built == []
    game.minerals = 200
    await rush.on_step()
    assert [kind for kind, _ in game.built] == [Unit.SPAWNINGPOOL]
    assert larva.given == [] and not rush.growing

    game.add(Unit.SPAWNINGPOOL, 26)
    await rush.on_step()
    assert trained([larva]) == [Unit.ZERGLING]


async def test_drones_and_overlords_are_made_while_the_new_pool_is_built():
    game, rush = await waiting_at_home()
    await rush.on_step()
    game.own.remove(game.structures(Unit.SPAWNINGPOOL).first)
    game.add(Unit.SPAWNINGPOOL, 26, is_ready=False)
    larvae = game.add(Unit.LARVA, 20, amount=8)
    game.minerals, game.supply_used, game.supply_cap = 1000, 20, 30
    await rush.on_step()
    kinds = trained(larvae)
    assert Unit.DRONE in kinds and Unit.ZERGLING not in kinds

    game, rush = await waiting_at_home()
    await rush.on_step()
    game.own.remove(game.structures(Unit.SPAWNINGPOOL).first)
    game.add(Unit.SPAWNINGPOOL, 26, is_ready=False)
    larva = game.add(Unit.LARVA, 20)
    game.minerals, game.supply_used, game.supply_cap = 100, 20, 20
    await rush.on_step()
    assert trained([larva]) == [Unit.OVERLORD]


async def test_drones_return_first_when_pool_and_drones_are_lost():
    game, rush = await waiting_at_home()
    game.own = [u for u in game.own if u.type_id == Unit.HATCHERY]
    larva = game.add(Unit.LARVA, 20)
    game.minerals, game.supply_used = 200, 0
    await rush.on_step()
    assert trained([larva]) == [Unit.DRONE]


async def test_growth_starts_when_the_second_wave_is_gone():
    game, rush = await waiting_at_home()
    zerglings = game.add(Unit.ZERGLING, 27, amount=22)
    await rush.on_step()
    assert not rush.growing
    for zergling in zerglings:
        game.own.remove(zergling)
    await rush.on_step()
    assert rush.growing

    game.minerals, game.supply_cap = 200, 30
    game.add(Unit.DRONE, 16, amount=7)
    await rush.on_step()
    assert [kind for kind, _ in game.built] == [Unit.ROACHWARREN]


async def test_log_follows_the_course_of_the_attack(caplog):
    caplog.set_level("INFO")
    game, rush, group = await attacking()
    for unit in group:
        unit.place(174)
    zealots = game.add_foe(Unit.ZEALOT, 178, amount=9)
    game.time = 155.0
    await rush.on_step()
    await rush.on_step()
    for piece in group:
        game.own.remove(piece)
    for zealot in zealots:
        game.foes.remove(zealot)
    game.time = 300.0
    await rush.on_step()
    zerglings = game.add(Unit.ZERGLING, 27, amount=22)
    await rush.on_step()
    await rush.on_step()
    for zergling in zerglings:
        game.own.remove(zergling)
    game.time = 400.0
    await rush.on_step()
    await rush.on_step()
    game.add_foe(Unit.BARRACKSFLYING, 180, is_flying=True)
    await rush.on_step()
    game.seen = {SPAWN}
    game.time = 460.0
    assert await rush.on_step() is False

    plan, attack, retreat, wave, growth, handover = rush_log(caplog)
    assert f"{rush.last_departure:.0f} s" in plan
    assert f"{rush.latest_start:.0f} s" in plan
    assert "150 s" in attack and "8 zerglings" in attack and "10 drones" in attack
    assert "155 s" in retreat and "10 drones" in retreat and "lost" in retreat
    assert "300 s" in wave and "22 zerglings" in wave
    assert "400 s" in growth and "3 drones" in growth
    assert "460 s" in handover and "normal bot" in handover


@pytest.mark.parametrize("size", [5, 6])
async def test_six_new_zerglings_follow_a_lost_wave(size):
    game, rush = await waiting_at_home()
    lost = game.add(Unit.ZERGLING, 27, amount=22)
    await rush.on_step()
    for zergling in lost:
        game.own.remove(zergling)
    fresh = game.add(Unit.ZERGLING, 27, amount=size)
    await rush.on_step()
    assert rush.growing is (size == 5)
    leaving = last_orders(fresh).count(("attack", rush.army.stage))
    assert leaving == (size if size == 6 else 0)


async def test_growing_rush_commands_drones_queens_and_roaches():
    game, rush = await waiting_at_home()
    game.time = 700.0
    await rush.on_step()
    game.settle()
    drone = game.add(Unit.DRONE, 16)
    queen = game.add(Unit.QUEEN, 21, energy=25)
    roaches = game.add(Unit.ROACH, 40, amount=8)
    await rush.on_step()
    await rush.on_step()
    assert ("gather", game.patches[0]) in drone.given
    assert queen.given == [(AbilityId.EFFECT_INJECTLARVA, game.hatchery)]
    assert last_orders(roaches) == [("attack", rush.army.stage)] * 8


async def test_growth_starts_at_700_seconds_at_the_latest():
    game, rush = await waiting_at_home()
    game.time = 699.9
    await rush.on_step()
    assert not rush.growing
    game.time = 700.0
    await rush.on_step()
    assert rush.growing


async def test_everything_attacks_after_the_last_hatchery_fell():
    game, rush = await started()
    game.own.remove(game.hatchery)
    assert await rush.on_step() is True
    assert last_orders(game.units) == [("attack", SPAWN)] * 8


async def test_flying_buildings_are_left_to_the_normal_bot_after_a_minute():
    game, rush = await started(Race.Terran)
    center = game.add_foe(Unit.COMMANDCENTER, 180)
    barracks = game.add_foe(Unit.BARRACKSFLYING, 150, 90, is_flying=True)
    game.seen = {SPAWN}
    game.time = 300.0
    assert await rush.on_step() is True
    game.time = 400.0
    game.foes.remove(center)
    assert await rush.on_step() is True

    # out of sight, and only the main base is in view at the right moment
    game.foes.remove(barracks)
    game.time = 459.9
    assert await rush.on_step() is True
    game.time = 460.0
    game.seen = set()
    assert await rush.on_step() is True
    game.seen = {SPAWN}
    game.settle()
    assert await rush.on_step() is False
    assert game.orders == []


async def test_building_on_the_ground_keeps_the_rush_in_control():
    game, rush = await started(Race.Terran)
    barracks = game.add_foe(Unit.BARRACKSFLYING, 150, 90, is_flying=True)
    game.seen = {SPAWN}
    game.time = 400.0
    await rush.on_step()
    barracks.is_flying = False
    game.time = 430.0
    await rush.on_step()
    barracks.is_flying = True
    for time in (440.0, 499.9):
        game.time = time
        assert await rush.on_step() is True
    game.time = 500.0
    assert await rush.on_step() is False


async def test_enemy_without_known_buildings_is_still_searched():
    game, rush = await started(Race.Terran)
    game.seen = {SPAWN}
    for time in (400.0, 500.0):
        game.time = time
        assert await rush.on_step() is True


def test_races_have_their_own_settings():
    terran, protoss, zerg = (
        EightWorkerRush(new_game(race)).settings
        for race in (Race.Terran, Race.Protoss, Race.Zerg)
    )
    assert terran.fighter_health < 0 and terran.fighter_distance < 0
    assert protoss.fighter_health == protoss.fighter_distance == 0
    assert protoss.gather_outside and not (terran.gather_outside or zerg.gather_outside)
    assert zerg.arrival < protoss.arrival == terran.arrival


async def test_random_opponent_uses_protoss_settings_until_the_race_is_seen():
    game, rush = await started(Race.Random, way=197.0, leg=39.4)
    assert rush.settings is SETTINGS[Race.Protoss]
    before = rush.last_departure
    game.enemy_race = Race.Zerg
    assert rush.settings is SETTINGS[Race.Zerg]
    assert rush.last_departure < before
