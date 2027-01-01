"""대회 승급 표본과 분리된 공개 검증 자료를 원본 리플레이 없이 검산한다."""

import json
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "wicked_zerg_challenger"))

from local_training.campaign_evidence import Campaign, WINDOW, summary, validate
from local_training.trial_evidence import Plan, summarize
from scripts.export_campaign_checkpoints import PUBLIC_FIELDS

REPORTS = ROOT / "data" / "reports"
HEADERS = {"WIN": {"Win"}, "LOSS": {"Loss", "Undecided"}, "TIE": {"Tie", "Undecided"}}


def _read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _check_game(row, runtime):
    assert row["replay_result"] in HEADERS[row["result"]]
    assert not {"replay_path", "report_path", "log", "error"} & row.keys()
    assert type(row["attempts"]) is int and row["attempts"] > 0
    assert row["time_seconds"] > 0
    assert 0 < row["game_seconds"] <= row["game_time_limit"] + 2
    assert row["game_version"].split(".")[-1] == runtime["build"].removeprefix("Base")
    assert row["map_file"] == runtime["map_file"]
    assert row["packages"] == runtime["packages"]


def _check_window(data, plan, first, number):
    runtime = first["runtime"]
    assert data["record"] == "independent_checkpoint"
    for key in ("checkpoint_sha256", "campaign_sha256"):
        assert re.fullmatch("[a-f0-9]{64}", data[key])
    assert data["campaign_sha256"] == first["campaign_sha256"]
    assert data["created_at"] == first["created_at"]
    assigned = datetime.fromisoformat(data["created_at"])
    assert assigned.tzinfo and assigned <= datetime.fromisoformat(data["started_at"])
    assert data["window_number"] == number
    assert data["runtime"] == runtime
    assert data["evidence"] == "real_game" and data["qualifying"] is False
    assert "gate_passed" not in data
    for key, value in plan.definition().items():
        assert data[key] == value
    games = data["games"]
    assert len(games) == WINDOW
    for slot, row in enumerate(games, (number - 1) * WINDOW + 1):
        assert set(row) == set(PUBLIC_FIELDS)
        assert row["number"] == slot and row["source_dirty"] is False
        for key in ("errors", "interrupted"):
            assert type(row[key]) is int and row[key] >= 0
        assert row["attempts"] == 1 + row["errors"] + row["interrupted"]
        assert row["evidence"] == "real_game"
        for key in ("map_sha256", "engine_sha256"):
            assert row[key] == runtime[key] and re.fullmatch("[0-9a-f]{64}", row[key])
        for key in ("game_step", "train_mode", "show_debug_overlay", "realtime"):
            assert row[key] == data[key]
        _check_game(row, runtime)
    return games


def test_published_campaign_windows_keep_one_version_and_all_slots():
    series = sorted((REPORTS / "long-campaign").glob("s*"))
    assert series
    for folder in series:
        first = _read(folder / "001.json")
        plan = Campaign(first["source_commit"], first["series"])
        assert folder.name == f"s{plan.series}"
        rows = []
        for n, path in enumerate(sorted(folder.glob("*.json")), 1):
            assert path.name == f"{n:03}.json"
            data = _read(path)
            rows.extend(_check_window(data, plan, first, n))
            validate(plan, rows)
            for key, value in summary(rows).items():
                assert data[key] == value, (path, key)


def test_terran_rematches_are_separate_from_the_fixed_cheatmoney_sample():
    report = _read(REPORTS / "2027-01-01-terran.json")
    data = report["independent_cheatmoney"]
    assert report["qualifying"] is data["qualifying"] is False
    assert data["evidence"] == "real_game" and data["difficulty"] == "CheatMoney"
    plan = Plan(7, 3, data["source_commit"])
    games = data["games"]
    assert len(games) == 100
    assert "gate_passed" not in data
    assert data["stage"] == 7 and data["attempt"] == 3
    assert data["game_step"] == 12 and data["player"] == "Zerg"
    assert data["train_mode"] is data["show_debug_overlay"] is data["realtime"] is False
    assigned = datetime.fromisoformat(data["assigned_at"])
    assert assigned.tzinfo and assigned < datetime.fromisoformat(data["started_at"])
    assert re.fullmatch("[a-f0-9]{64}", data["schedule_sha256"])
    for number, row in enumerate(games, 1):
        assert row["number"] == number
        assert assigned < datetime.fromisoformat(row["started_at"])
        _check_game(row, data["runtime"])
    result = summarize(plan, games)
    for key in ("wins", "losses", "ties", "by_race", "win_rate", "completed_games"):
        assert result[key] == data[key]
    assert result["retries"] == data["errors"] + data["interrupted"]

    pairs = report["pairs"]
    seeds = {p["seed"] for p in pairs}
    assert len(seeds) == len(pairs) == 7
    assert report["source"] == "real_game"
    assert report["conditions"] == {
        "map": data["map"],
        "difficulty": data["difficulty"],
        "race": "Terran",
        "opening": data["opening"],
        "game_time_limit": data["max_game_time"],
    }
    assert seeds.isdisjoint(r["random_seed"] for r in games)
    assert Counter(p["before"]["result"] for p in pairs) == {
        "WIN": report["selected_win_pairs"],
        "LOSS": report["selected_loss_pairs"],
    }
    archive = _read(REPORTS / "2026-12-30-cheatmoney-comparison.json")
    earlier = {
        row["seed"]: row["after"]
        for sample in archive["samples"]
        if sample["difficulty"] == "CheatMoney"
        for row in sample["records"]
        if row["race"] == "Terran"
    }
    for pair in pairs:
        original = earlier[pair["seed"]]
        for field in ("replay_sha256", "replay_result", "result"):
            assert pair["before"][field] == original[field]

    hashes = {r["replay_sha256"] for r in games}
    assert pairs[0]["before"]["source_commit"] != pairs[0]["after"]["source_commit"]
    for key in ("before", "after"):
        assert len({p[key]["source_commit"] for p in pairs}) == 1
        for pair in pairs:
            row = pair[key]
            assert row["replay_result"] in HEADERS[row["result"]]
            digest = row["replay_sha256"]
            assert digest not in hashes and re.fullmatch("[0-9a-f]{64}", digest)
            hashes.add(digest)
