"""The opponent record of a finished game must reach the disk."""

import json
import logging
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from opponent_modeling import OpponentModeling, StrategySignal
from wicked_zerg_bot_pro_impl import WickedZergBotProImpl


@pytest.fixture
def modeling(tmp_path):
    bot = SimpleNamespace(time=100.0)
    system = OpponentModeling(
        bot, intel_manager=object(), data_file=str(tmp_path / "models.json")
    )
    system.on_game_start("somebody")
    return system


def test_a_game_with_an_observed_signal_is_saved(modeling):
    modeling._add_signal(StrategySignal.FAST_EXPAND)
    modeling.on_game_end(False, True)
    assert modeling.current_game_history.early_signals == ["fast_expand"]
    saved = json.loads(Path(modeling.data_file).read_text(encoding="utf-8"))
    assert "somebody" in json.dumps(saved)


def test_the_result_is_recorded_without_an_error(modeling, capsys):
    bot = SimpleNamespace(
        opponent_modeling=modeling, logger=logging.getLogger("result")
    )
    WickedZergBotProImpl._record_opponent_result(bot, "Defeat")
    assert "Traceback" not in capsys.readouterr().err
    assert modeling.opponent_models["somebody"].games_played == 1
