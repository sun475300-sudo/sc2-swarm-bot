"""SC2 열거형, 문자열 및 이전 로그의 결과를 같은 기준으로 읽는다."""

_NAMES = {
    "VICTORY": "Victory",
    "WIN": "Victory",
    "DEFEAT": "Defeat",
    "LOSS": "Defeat",
    "DRAW": "Tie",
    "TIE": "Tie",
}
_LABELS = {"Victory": "win", "Defeat": "loss", "Tie": "tie"}


def normalize_result(result) -> str:
    name = str(getattr(result, "name", result)).rsplit(".", 1)[-1]
    return _NAMES.get(name.strip().upper(), "Unknown")


def outcome_label(result) -> str:
    return _LABELS.get(normalize_result(result), "unknown")
