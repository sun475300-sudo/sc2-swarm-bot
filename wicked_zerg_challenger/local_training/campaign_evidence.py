"""승급 시험과 분리한 CheatInsane 100회 × 100경기 편성·증거·통계."""

import json
import math
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from local_training.trial_evidence import (
    MAP,
    MAX_SERIES,
    OPENING,
    RACES,
    REPLAY,
    SERIES_STRIDE,
    TIME_LIMIT,
    logged_result,
    match_settings,
    read_match,
    runs,
)
from run_mass_test import _counts

WINDOW = 100
TOTAL = WINDOW * 100
MILESTONES = (100, 500, 1000, 5000, TOTAL)


@dataclass(frozen=True)
class Campaign:
    source_commit: str
    series: int = 1

    def __post_init__(self):
        if not re.fullmatch("[a-f0-9]{40}", self.source_commit):
            raise ValueError("Expected a full Git revision")
        if type(self.series) is not int or not 1 <= self.series <= MAX_SERIES:
            raise ValueError("Invalid campaign series")

    def match(self, number):
        if type(number) is not int or not 1 <= number <= TOTAL:
            raise ValueError("Invalid campaign slot")
        # 각 10만 단위 구간의 첫 1만 개는 승급 편성에서 쓰지 않는다.
        return dict(
            race=tuple(RACES)[(number - 1) % len(RACES)],
            difficulty="CheatInsane",
            random_seed=self.series * SERIES_STRIDE + number - 1,
            map=MAP,
            opening=OPENING,
            game_time_limit=TIME_LIMIT,
        )

    def settings(self, number):
        return match_settings(self.match(number))

    def definition(self):
        return dict(
            schema_version=1,
            qualifying=False,
            source_commit=self.source_commit,
            series=self.series,
            total=TOTAL,
            window=WINDOW,
            first_seed=self.match(1)["random_seed"],
            last_seed=self.match(TOTAL)["random_seed"],
            rotation=list(RACES),
            difficulty="CheatInsane",
            map=MAP,
            opening=OPENING,
            player="Zerg",
            game_step=12,
            game_time_limit=TIME_LIMIT,
            handicap=[100, 100],
            realtime=False,
            train_mode=False,
            show_debug_overlay=False,
        )


def read_slot(plan, root, number):
    directory = root / "games"
    folder = directory / f"{number:03}"
    row = read_match(plan, directory, number, details=True)
    attempts = runs(folder)
    failed = attempts[:-1] if row else attempts
    failures = {
        "errors": sum((run / "result.json").exists() for run in failed),
        "interrupted": sum(not (run / "result.json").exists() for run in failed),
    }
    if not row:
        return None, failures
    last = attempts[-1]
    (game,) = json.loads((last / "result.json").read_text(encoding="utf-8"))["games"]
    if Path(game["replay_path"]).resolve() != (last / REPLAY).resolve():
        raise ValueError(f"Replay path does not match its slot at {last}")
    if not logged_result(last / "match.log", row["result"]):
        raise ValueError(f"Missing or inconsistent engine outcome at {last}")
    runtime = json.loads((root / "campaign.json").read_text(encoding="utf-8"))[
        "runtime"
    ]
    return {
        **row,
        "source_commit": plan.source_commit,
        "source_dirty": False,
        "evidence": "real_game",
        "map_sha256": runtime["map_sha256"],
        "engine_sha256": runtime["engine_sha256"],
        "replay_path": (last / REPLAY).relative_to(root).as_posix(),
        "report_path": (last / "result.json").relative_to(root).as_posix(),
        "game_step": 12,
        "train_mode": False,
        "realtime": False,
        "show_debug_overlay": False,
        **failures,
    }, failures


def _time(row, key):
    stamp = datetime.fromisoformat(row[key])
    if stamp.tzinfo is None:
        raise ValueError("Expected a timezone for game times")
    return stamp


def validate(plan, rows):
    seeds, hashes = set(), set()
    # 병렬 실행 중인 마지막 구간만 빈 번호를 허용한다.
    numbers = {row["number"] for row in rows}
    closed = len(rows) // WINDOW * WINDOW
    if not numbers.issuperset(range(1, closed + 1)) or any(
        n > closed + WINDOW for n in numbers
    ):
        raise ValueError("Unfinished earlier checkpoint")
    for row in rows:
        n = row["number"]
        if (
            row["source_commit"] != plan.source_commit
            or any(row[k] != v for k, v in plan.match(n).items())
            or row["result"] not in {"WIN", "LOSS", "TIE"}
            or not row["game_version"]
            or not row["packages"]
            or any(row[k] != rows[0][k] for k in ("game_version", "packages"))
            or _time(row, "started_at") >= _time(row, "finished_at")
            or not math.isfinite(row["time_seconds"])
            or row["time_seconds"] <= 0
        ):
            raise ValueError(f"Changed runtime or invalid result in slot {n}")
        seed, digest = row["random_seed"], row["replay_sha256"]
        if (
            seed in seeds
            or digest in hashes
            or not re.fullmatch("[0-9a-f]{64}", digest)
        ):
            raise ValueError(f"Duplicate seed or invalid replay in slot {n}")
        seeds.add(seed)
        hashes.add(digest)


def _timing(rows):
    if not rows:
        return {}
    events = sorted(
        (_time(row, key), delta)
        for row in rows
        for key, delta in (("started_at", 1), ("finished_at", -1))
    )
    active = peak = 0
    elapsed = 0.0
    first = previous = events[0][0]
    for current, delta in events:
        if active:
            elapsed += (current - previous).total_seconds()
        active += delta
        peak = max(active, peak)
        previous = current
    return dict(
        started_at=first.isoformat(),
        finished_at=previous.isoformat(),
        span_seconds=round((previous - first).total_seconds(), 3),
        active_seconds=round(elapsed, 3),
        peak_parallel=peak,
        match_seconds=round(sum(row["time_seconds"] for row in rows), 3),
    )


def summary(rows, attempts=None):
    n = len(rows)
    result = {
        **_counts(rows),
        **_timing(rows),
        "remaining_games": TOTAL - n,
        "complete_windows": n // WINDOW,
        "milestones": [m for m in MILESTONES if m <= n],
        "by_race": {},
    }
    for race in RACES:
        group = [r for r in rows if r["race"] == race]
        stats = _counts(group)
        for kind in ("errors", "interrupted"):
            if attempts is None:
                stats[kind] = sum(row.get(kind, 0) for row in group)
            else:
                stats[kind] = attempts[race, kind]
        result["by_race"][race] = stats
    for kind in ("errors", "interrupted"):
        result[kind] = sum(s[kind] for s in result["by_race"].values())
    return result
