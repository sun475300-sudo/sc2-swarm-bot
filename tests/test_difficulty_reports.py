"""공개한 경기별 수치와 단계 순서를 원본 리플레이 없이도 다시 검산한다."""

import json
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import pytest
from scripts.update_readme_status import benchmark_summary

ROOT = Path(__file__).resolve().parents[1] / "data/reports/difficulty"
STAGES = (
    "Medium",
    "MediumHard",
    "Hard",
    "Harder",
    "VeryHard",
    "CheatVision",
    "CheatMoney",
    "CheatInsane",
)
RACES = ("Terran", "Zerg", "Protoss")


def check_matches(report, hashes):
    stage = report["stage"]
    offset = (report.get("series", 1) - 1) * 100000
    attempt = report["attempt"]
    assert 0 <= attempt < 100
    games = report["games"]
    assert len(games) == 100
    start = datetime.fromisoformat(report["timestamp"])
    end = datetime.fromisoformat(report["finished_at"])
    for n, game in enumerate(games):
        assert game["number"] == n + 1
        assert game["random_seed"] == offset + stage * 10000 + attempt * 100 + n
        assert game["race"] == RACES[(stage + n - 1) % 3]
        assert game["map"] == report["map"]
        assert game["difficulty"] == report["difficulty"]
        assert game["attempts"] >= 1
        assert (
            start
            <= datetime.fromisoformat(game["started_at"])
            <= datetime.fromisoformat(game["finished_at"])
            <= end
        )
        assert (
            game["replay_result"]
            in {
                "WIN": {"Win"},
                "LOSS": {"Loss", "Undecided"},
                "TIE": {"Tie", "Undecided"},
            }[game["result"]]
        )
        digest = game["replay_sha256"]
        assert re.fullmatch("[0-9a-f]{64}", digest) and digest not in hashes
        hashes.add(digest)
        assert not {"replay_path", "log", "error"} & game.keys()
    assert report["retries"] == sum(g["attempts"] - 1 for g in games)
    for race in RACES:
        counts = Counter(g["result"] for g in games if g["race"] == race)
        data = report["by_race"][race]
        assert (data["wins"], data["losses"], data["ties"]) == (
            counts["WIN"],
            counts["LOSS"],
            counts["TIE"],
        )
        assert data["completed_games"] == sum(counts.values())
        assert data["win_rate"] == pytest.approx(
            100 * counts["WIN"] / sum(counts.values())
        )


def check_sequence(directory):
    files = sorted(directory.glob("*.json"))
    assert files
    stage, attempt = 1, 0
    previous = None
    hashes = set()
    for path in files:
        data = json.loads(path.read_text(encoding="utf-8"))
        assert directory.name == f"s{data.get('series', 1)}"
        expected = STAGES[stage - 1]
        assert path.name == f"{stage:02}-{expected}-{attempt:02}.json"
        assert (data["stage"], data["difficulty"], data["attempt"]) == (
            stage,
            expected,
            attempt,
        )
        status = benchmark_summary(
            path, data["source_commit"], datetime.now(timezone.utc).isoformat()
        )
        assert status["status"] == "current"
        assert not status["source_dirty"] and status["errors"] == 0
        assert status["completed_games"] == 100 and status["min_win_rate"] == 80
        assert status["gate_passed"] is (status["wins"] >= 80)
        assert data["map"] == "AbyssalReefLE" and data["max_game_time"] == 1800
        assert (
            data["realtime"]
            is data["train_mode"]
            is data["show_debug_overlay"]
            is False
        )
        if previous:
            assert datetime.fromisoformat(data["timestamp"]) >= datetime.fromisoformat(
                previous["finished_at"]
            )
            if not previous["gate_passed"]:
                assert previous["source_commit"] != data["source_commit"]
        check_matches(data, hashes)
        previous = data
        if status["gate_passed"]:
            stage += 1
            attempt = 0
        else:
            attempt += 1


def test_published_samples_are_complete_and_sequential():
    series = sorted(path for path in ROOT.glob("*") if path.is_dir())
    assert series
    for directory in series:
        check_sequence(directory)


def test_offline_board_includes_all_s1_matches_and_their_replay_clocks():
    html = (ROOT.parent / "sc2-difficulty.html").read_text(encoding="utf-8")
    match = re.search(
        r'<script id="data" type="application/json">(.*?)</script>', html, re.S
    )
    assert match
    board = json.loads(match.group(1))
    assert board["stages"] == list(STAGES)
    reports = [
        json.loads(path.read_text(encoding="utf-8"))
        for path in sorted((ROOT / "s1").glob("*.json"))
    ]
    records = board["records"]
    assert len(records) == len(reports)
    clocks = board["replayLoops"]
    expected = set()
    for record, report in zip(records, reports):
        assert {k: v for k, v in record.items() if k != "note"} == report
        for row in report["games"]:
            seed = str(row["random_seed"])
            assert seed not in expected
            expected.add(seed)
            loops = clocks[seed]
            assert (
                type(loops) is int and 0 < loops <= (report["max_game_time"] + 2) * 22.4
            )
    assert set(clocks) == expected
