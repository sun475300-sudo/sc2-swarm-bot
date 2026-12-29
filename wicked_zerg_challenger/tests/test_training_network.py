# -*- coding: utf-8 -*-
"""훈련 신경망이 보상 방향으로 배우고, 배운 것이 다음 경기로 이어지는지 확인한다."""

import os
import sys
import time

import numpy as np
import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import run_with_training
from local_training.rl_agent import PolicyNetwork, RLAgent
from tools import check_training_ready
from tools.background_parallel_learner import BackgroundParallelLearner


@pytest.mark.parametrize(("advantage", "direction"), [(1.0, 1), (-1.0, -1)])
def test_policy_moves_toward_reward(advantage, direction):
    np.random.seed(0)
    policy = PolicyNetwork()
    state = np.random.rand(15)
    before, cache = policy.forward(state)
    policy.backward(cache, 2, advantage)
    policy.update_weights(0.01)
    after, _ = policy.forward(state)
    assert (after[2] - before[2]) * direction > 0


def test_saved_model_continues_in_next_game(tmp_path):
    path = tmp_path / "models" / "rl_agent_model.npz"
    agent = RLAgent(model_path=str(path))
    agent.epsilon = 0.4
    agent.episode_count = 7
    assert agent.save_model()
    assert agent.save_model()  # 이미 있는 파일도 덮어쓴다
    assert [p.name for p in path.parent.iterdir()] == ["rl_agent_model.npz"]

    loaded = RLAgent(model_path=str(path))
    assert loaded.model_loaded
    np.testing.assert_array_equal(loaded.policy.W3, agent.policy.W3)
    assert (loaded.epsilon, loaded.episode_count) == (0.4, 7)


def test_model_without_epsilon_still_loads(tmp_path):
    path = tmp_path / "old.npz"
    agent = RLAgent(model_path=str(path))
    np.savez(path, baseline=[0.0], episode_count=[3], **agent.policy.get_weights())
    loaded = RLAgent(model_path=str(path))
    assert (loaded.model_loaded, loaded.episode_count, loaded.epsilon) == (True, 3, 1.0)


@pytest.mark.parametrize("age", [0, 7200])
def test_learner_moves_experience_out_of_buffer(tmp_path, age):
    learner = BackgroundParallelLearner(verbose=False)
    learner.data_dir = tmp_path / "buffer"
    learner.archive_dir = tmp_path / "archive"
    learner.log_dir = tmp_path / "logs"
    learner.model_path = tmp_path / "model.npz"
    for folder in (learner.data_dir, learner.archive_dir, learner.log_dir):
        folder.mkdir()
    exp = learner.data_dir / "exp.npz"
    np.savez(exp, states=np.ones((3, 15)), actions=np.arange(3), rewards=np.ones(3))
    os.utime(exp, (time.time() - age,) * 2)

    assert learner._process_new_data() is (age == 0)
    assert not list(learner.data_dir.iterdir())
    assert len(list(learner.archive_dir.iterdir())) == 1


def test_missing_pytorch_does_not_block_training(monkeypatch):
    monkeypatch.setitem(sys.modules, "torch", None)
    results = check_training_ready.run_checks()
    assert not results[0].ok
    assert check_training_ready.is_ready(results)


def test_broken_model_file_blocks_training(tmp_path):
    path = tmp_path / "broken.npz"
    path.write_bytes(b"broken")
    result = check_training_ready.check_model_file(path)
    assert not check_training_ready.is_ready([result])


def test_training_stops_when_check_fails(monkeypatch):
    failed = check_training_ready.Check("학습 방향", False, "반대")
    monkeypatch.setattr(check_training_ready, "run_checks", lambda: [failed])
    with pytest.raises(SystemExit):
        run_with_training.main()
