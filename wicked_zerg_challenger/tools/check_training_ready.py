# -*- coding: utf-8 -*-
"""
훈련을 시작하기 전에 신경망이 실제로 켜지고 배우는지 확인한다.

사용법 (wicked_zerg_challenger 폴더에서):
    python tools/check_training_ready.py

훈련 신경망(local_training/rl_agent.py)은 NumPy로 동작한다. PyTorch는 없어도 되며
설치 여부만 알려 준다. 실제 모델 파일은 읽기만 하고 바꾸지 않는다.
"""

import importlib
import sys
import tempfile
from pathlib import Path
from typing import List, NamedTuple

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

MODEL_PATH = PROJECT_ROOT / "local_training" / "models" / "rl_agent_model.npz"


class Check(NamedTuple):
    name: str
    ok: bool
    detail: str
    required: bool = True


def check_pytorch() -> Check:
    try:
        torch = importlib.import_module("torch")
    except Exception as exc:  # 설치가 깨진 경우 ImportError가 아닐 수 있다
        return Check("PyTorch", False, f"사용 불가 ({exc}). 훈련에는 필요 없음", False)
    device = "CUDA 사용 가능" if torch.cuda.is_available() else "CPU만 사용"
    return Check("PyTorch", True, f"{torch.__version__}, {device}", False)


def check_model_file(model_path: Path = MODEL_PATH) -> Check:
    from local_training.rl_agent import RLAgent

    if not model_path.exists():
        return Check("저장된 모델", True, "없음. 새 신경망으로 시작", False)
    agent = RLAgent(model_path=str(model_path))
    if not agent.model_loaded:
        return Check("저장된 모델", False, f"읽지 못함: {model_path}")
    return Check(
        "저장된 모델",
        True,
        f"{agent.episode_count}경기 학습, 무작위 탐험 {agent.epsilon:.0%}",
    )


def check_learning() -> Check:
    """보상을 받은 행동의 확률이 오르고, 벌을 받은 행동의 확률이 내리는지 본다."""
    from local_training.rl_agent import PolicyNetwork

    state = np.linspace(0.1, 1.0, 15)
    changes = []
    for advantage in (1.0, -1.0):
        policy = PolicyNetwork()
        before = policy.forward(state)[0][2]
        _, cache = policy.forward(state)
        policy.backward(cache, 2, advantage)
        policy.update_weights(0.001)
        changes.append(policy.forward(state)[0][2] - before)
    ok = changes[0] > 0 > changes[1]
    return Check("학습 방향", ok, "정상" if ok else "보상과 반대로 학습함")


def check_save_and_load() -> Check:
    from local_training.rl_agent import RLAgent

    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "model.npz"
        agent = RLAgent(model_path=str(path))
        agent.epsilon = 0.4
        saved = agent.save_model() and path.exists()
        loaded = RLAgent(model_path=str(path))
        ok = (
            saved
            and np.array_equal(agent.policy.W1, loaded.policy.W1)
            and loaded.epsilon == agent.epsilon
        )
    return Check("모델 저장", ok, "정상" if ok else "저장한 모델이 이어지지 않음")


def run_checks() -> List[Check]:
    results = [check_pytorch()]
    for name, check in (
        ("저장된 모델", check_model_file),
        ("학습 방향", check_learning),
        ("모델 저장", check_save_and_load),
    ):
        try:
            results.append(check())
        except Exception as exc:
            results.append(Check(name, False, str(exc)))
    return results


def is_ready(results: List[Check]) -> bool:
    return all(result.ok for result in results if result.required)


def print_report(results: List[Check]) -> None:
    for result in results:
        mark = "OK" if result.ok else ("실패" if result.required else "선택")
        print(f"[{mark}] {result.name}: {result.detail}")
    print("훈련 준비 완료" if is_ready(results) else "훈련을 시작하면 안 됨")


def main() -> int:
    results = run_checks()
    print_report(results)
    return 0 if is_ready(results) else 1


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
