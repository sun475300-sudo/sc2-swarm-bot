# -*- coding: utf-8 -*-
"""학습 루프가 승패를 제대로 기록하는지 확인한다."""

import os
import sys
from unittest.mock import Mock

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import run_training_loop
from sc2.data import Difficulty, Result


@pytest.mark.parametrize(
    ("result", "won"),
    [(Result.Victory, True), (Result.Defeat, False), (Result.Tie, False)],
)
def test_result_is_recorded_for_difficulty_progression(monkeypatch, result, won):
    progression = Mock()
    progression.get_recommended_difficulty.return_value = Difficulty.Easy
    monkeypatch.setattr(run_training_loop, "run_game", Mock(return_value=result))
    monkeypatch.setattr(run_training_loop.maps, "get", Mock(return_value="map"))

    assert run_training_loop.run_single_game(1, progression) == (True, won)
    assert progression.record_game.call_args.args[-1] is won
    assert progression.record_game.call_args.kwargs["tied"] is (result == Result.Tie)


@pytest.mark.parametrize("result", [None, Result.Undecided, "error"])
def test_missing_or_failed_outcome_does_not_change_the_window(monkeypatch, result):
    progression = Mock()
    progression.get_recommended_difficulty.return_value = Difficulty.Medium
    monkeypatch.setattr(run_training_loop, "run_game", Mock(return_value=result))
    monkeypatch.setattr(run_training_loop.maps, "get", Mock(return_value="map"))

    assert run_training_loop.run_single_game(1, progression) == (False, None)
    progression.record_game.assert_not_called()
