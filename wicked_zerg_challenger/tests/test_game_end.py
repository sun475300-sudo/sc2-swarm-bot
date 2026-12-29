import asyncio
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from sc2.data import Race, Result
from sc2.ids.unit_typeid import UnitTypeId
from sc2.position import Point2
from sc2.units import Units

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import run_single_game
import wicked_zerg_bot_pro_impl as implementation
from game_data_logger import GameDataLogger
from game_result_reporter import GameResultReporter


@pytest.mark.parametrize(
    "outcome,name,label",
    [
        (Result.Victory, "Victory", "win"),
        (Result.Defeat, "Defeat", "loss"),
        (Result.Tie, "Tie", "tie"),
        ("Result.Undecided", "Unknown", "unknown"),
    ],
)
def test_game_end_records_before_reset_and_skips_training(
    tmp_path, monkeypatch, outcome, name, label
):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(implementation, "__file__", str(tmp_path / "bot.py"))
    bot = implementation.WickedZergBotProImpl(train_mode=False)
    bot.logger = Mock()
    bot.state = SimpleNamespace(game_loop=13440)
    bot.game_info = SimpleNamespace(map_name="Test")
    bot.enemy_race = Race.Protoss
    bot.game_data_logger = GameDataLogger(bot)
    bot.game_data_logger.initialize_game_meta()
    bot.game_result_reporter = GameResultReporter()
    bot._organize_replay = Mock()
    bot.curriculum = Mock()
    bot.scoring_system = Mock()
    bot.scoring_system.on_game_end.return_value = {}
    bot.intel = Mock()
    bot.intel.save_data.side_effect = OSError("optional file unavailable")
    bot._units_lost = [{"type": "DRONE"}]
    bot._build_order_log = [{"type": "HATCHERY", "time": 41}]
    asyncio.run(bot.on_end(outcome))

    results = json.loads((tmp_path / "logs/game_results.json").read_text())
    assert results[-1]["result"] == label
    assert results[-1]["units_lost"] == 1
    build = next((tmp_path / "logs").glob("build_order_*.json"))
    assert json.loads(build.read_text())["build_order"][0]["time"] == 41
    game = next((tmp_path / "data/games").glob("*.json"))
    saved = json.loads(game.read_text())["game_result"]
    assert saved["result"] == name
    assert saved["duration"] == 600
    assert saved["wall_time_seconds"] >= 0
    assert bot._game_quick_summary.startswith(label.upper() + " ")
    assert f"GAME RESULT REPORT - {name.upper()}" in bot._game_report_text
    assert not bot._units_lost and not bot._build_order_log
    assert not bot.curriculum.mock_calls
    bot.scoring_system.on_game_end.assert_called_once_with(label)


def test_old_result_strings_and_draw_analysis(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    reporter = GameResultReporter()
    assert reporter.generate_quick_summary({"result": "Result.Victory"}).startswith(
        "WIN "
    )
    assert "DEFEAT" not in reporter.generate_report(
        {"result": "Draw", "game_time": 100}
    )


def test_resource_and_map_samples_and_expansion_tags():
    def base(tag, ready):
        return SimpleNamespace(
            tag=tag,
            is_ready=ready,
            type_id=UnitTypeId.HATCHERY,
            position=Point2((tag, tag)),
        )

    bot = SimpleNamespace(
        game_info=SimpleNamespace(map_name="Map", map_center=Point2((50, 50))),
        supply_used=20,
        supply_army=2,
        supply_workers=18,
        supply_cap=28,
        minerals=300,
        vespene=25,
        expansion_locations_list=[],
    )
    bot.units = bot.enemy_units = bot.workers = Units([], bot)
    bot.townhalls = bot.structures = Units([base(1, True)], bot)
    log = GameDataLogger(bot)
    for t in (0, 60, 90, 96, 120):
        if t == 90:
            bot.townhalls.append(base(2, False))
        bot.time = t
        asyncio.run(log.on_step(t))
    assert [row["time"] for row in log.game_data["expansions"]] == [90]
    assert [row["time"] for row in log.game_data["build_order"]] == [90]
    for key in ("map_control", "resource_snapshots"):
        assert [row["time"] for row in log.game_data[key]] == [60, 120]


@pytest.mark.parametrize(
    "result,status", [(Result.Victory, 0), (Result.Tie, 0), (None, 1)]
)
def test_single_game_only_retries_its_own_session(monkeypatch, result, status):
    monkeypatch.setattr(sys, "argv", ["run_single_game.py"])
    monkeypatch.setattr(run_single_game.maps, "get", Mock(return_value=object()))
    monkeypatch.setattr(run_single_game.time, "sleep", Mock())
    monkeypatch.setattr(run_single_game, "_ensure_sc2_path", Mock())
    launch = Mock(side_effect=[RuntimeError("websocket closed"), result])
    monkeypatch.setattr(run_single_game, "run_game", launch)
    other_processes = Mock()
    monkeypatch.setattr("subprocess.run", other_processes)
    assert run_single_game.main() == status
    assert launch.call_count == 2
    other_processes.assert_not_called()
