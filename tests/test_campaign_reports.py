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


def _check_rematch_metrics(row):
    dead = row["roaches_lost_270_540"]
    away = row["away_roaches_lost_270_540"]
    assert 0 <= away <= dead
    assert (
        0 <= row["killed_by_marauders_270_540"] + row["killed_by_tanks_270_540"] <= dead
    )
    extra = row["reinforcements_after_wipe"]
    assert 0 <= row["away_reinforcements_lost"] <= min(away, extra)
    if row["first_wave_wipe"] is None:
        assert extra == 0
    else:
        assert 0 < row["first_wave_wipe"] <= 540
    if row["first_mutalisk"] is not None:
        assert (
            row["spire_started"] < row["first_mutalisk"] <= row["game_seconds"] + 0.01
        )
    if row.get("first_mutalisk_lost") is not None:
        assert (
            row["first_mutalisk"]
            <= row["first_mutalisk_lost"]
            <= row["game_seconds"] + 0.01
        )
        assert row["mutalisks"] >= 1 and row["mutalisk_kills"] >= 0
    if row["spire_started"] is not None:
        assert 0 < row["lair_ready"] <= row["spire_started"]


def _check_additional_matches(pair, limit, hashes):
    old = pair["before"]
    prior_end = datetime.fromisoformat(old["finished_at"])
    for new in (pair["after"], pair["follow_up"]):
        assert old["game_version"] == new["game_version"]
        assert re.fullmatch("[a-f0-9]{40}", new["source_commit"])
        assert new["replay_result"] in HEADERS[new["result"]]
        assert 0 < new["game_seconds"] <= limit + 2
        assert new["time_seconds"] > 0
        start = datetime.fromisoformat(new["started_at"])
        assert prior_end < start
        assert start < datetime.fromisoformat(new["finished_at"])
        digest = new["replay_sha256"]
        assert re.fullmatch("[a-f0-9]{64}", digest) and digest not in hashes
        hashes.add(digest)
        prior_end = datetime.fromisoformat(new["finished_at"])
        if "overseer_after_move" in new:
            moments = new["overseer_after_move"]
            assert moments == sorted(set(moments))
            assert all(
                new["first_mutalisk"] <= t <= new["game_seconds"] for t in moments
            )
    for row in (old, pair["after"], pair["follow_up"]):
        assert not {"replay_path", "report_path", "log", "error"} & row.keys()
        _check_rematch_metrics(row)


def test_insane_rematches_reference_prior_samples_without_changing_the_gate():
    report = _read(REPORTS / "2027-01-01-insane-rematches.json")
    money = _read(REPORTS / "2027-01-01-terran.json")["independent_cheatmoney"]
    insane = _read(REPORTS / "long-campaign/s1/001.json")
    assert report["evidence"] == "real_game" and report["qualifying"] is False
    assert report["sample"] == "selected_rematches" and "gate_passed" not in report
    for field in (
        "player",
        "game_step",
        "train_mode",
        "realtime",
        "show_debug_overlay",
    ):
        assert money[field] == report[field] == insane[field]
    originals = {
        g["random_seed"]: dict(g, source_commit=data["source_commit"])
        for data in (money, insane)
        for g in data["games"]
    }
    hashes = {row["replay_sha256"] for row in originals.values()}
    pairs = report["pairs"]
    assert len({p["seed"] for p in pairs}) == len(pairs) == 16
    revisions = set()
    for stage in ("before", "after", "follow_up"):
        commits = {pair[stage]["source_commit"] for pair in pairs}
        assert len(commits) == 1
        revisions.update(commits)
    assert len(revisions) == 3
    for pair in pairs:
        source = originals[pair["seed"]]
        for key in ("map", "opening", "game_time_limit"):
            assert source[key] == report[key]
        for key in ("race", "difficulty"):
            assert source[key] == pair[key]
        old = pair["before"]
        for field in source.keys() & old.keys():
            assert old[field] == source[field]
        assert old["replay_sha256"] == source["replay_sha256"]
        assert old["result"] == source["result"]
        _check_additional_matches(pair, report["game_time_limit"], hashes)


def _check_opening_games(sample, report, hashes):
    rows = sample["games"]
    assert sample["total_games"] == len(rows) == len({g["seed"] for g in rows})
    assert sample["source_dirty"] is False and sample["errors"] == 0
    assert re.fullmatch("[a-f0-9]{40}", sample["source_commit"])
    counts = Counter(g["result"] for g in rows)
    for code, key in (("WIN", "wins"), ("LOSS", "losses"), ("TIE", "ties")):
        assert counts[code] == sample[key]
    for number, row in enumerate(rows, 1):
        assert row["number"] == number
        assert row["replay_result"] in HEADERS[row["result"]]
        assert 0 < row["game_seconds"] <= report["game_time_limit"] + 2
        assert row["time_seconds"] > 0
        assert datetime.fromisoformat(row["started_at"]) < datetime.fromisoformat(
            row["finished_at"]
        )
        assert not {"replay_path", "report_path", "log", "error"} & row.keys()
        digest = row["replay_sha256"]
        assert re.fullmatch("[a-f0-9]{64}", digest) and digest not in hashes
        hashes.add(digest)
    return [(r["race"], r["seed"]) for r in rows]


def test_opening_comparison_keeps_paired_seeds_out_of_promotion_and_campaign_totals():
    report = _read(REPORTS / "2027-01-01-insane-opening.json")
    assert report["evidence"] == "real_game"
    assert report["record"] == "opening_comparison"
    assert report["campaign"] is report["qualifying"] is False
    assert "gate_passed" not in report
    first = _read(REPORTS / "long-campaign/s1/001.json")
    for key in (
        "difficulty",
        "map",
        "opening",
        "game_time_limit",
        "game_step",
        "train_mode",
        "realtime",
        "show_debug_overlay",
    ):
        assert report[key] == first[key]
    hashes = {g["replay_sha256"] for g in first["games"]}
    samples = {
        key: _check_opening_games(block, report, hashes)
        for key, block in report["samples"].items()
    }
    assert samples["pylon"] == samples["escort"]
    assert len(samples["pylon"]) == 16 and len(samples["approach"]) == 8
    assert set(samples["approach"]) <= set(samples["pylon"])
    assert all(race == "Protoss" for race, _ in samples["pylon"])
    assert samples["terran_baseline"] == [("Terran", n) for n in range(752000, 752016)]
    prior = _read(REPORTS / "2027-01-01-insane-rematches.json")
    terran_seeds = {
        (p["race"], p["seed"]) for p in prior["pairs"] if p["race"] == "Terran"
    }
    assert len(samples["terran_rematch"]) == 4
    assert set(samples["terran_rematch"]) <= terran_seeds
    assert all(
        not 80000 <= seed < 90000 for rows in samples.values() for _, seed in rows
    )


def test_reinforcement_comparisons_use_common_seeds_and_preserve_earlier_games():
    report = _read(REPORTS / "2027-01-01-insane-reinforcements.json")
    opening = _read(REPORTS / "2027-01-01-insane-opening.json")
    assert report["record"] == "reinforcement_comparison"
    for key, value in opening.items():
        if key not in {"record", "samples"}:
            assert report[key] == value
    assert "gate_passed" not in report
    hashes = set()
    samples = report["samples"]
    expected = {
        "protoss": ("Protoss", 16),
        "terran": ("Terran", 20),
        "protoss_fresh": ("Protoss", 16),
    }
    assert samples.keys() == expected.keys()
    prior = {
        row["seed"]: row
        for key in ("escort", "terran_rematch")
        for row in opening["samples"][key]["games"]
    }
    seeds = set()
    for name, (race, size) in expected.items():
        before, after = samples[name]["before"], samples[name]["after"]
        assert before["source_commit"] != after["source_commit"]
        pairs = _check_opening_games(before, report, hashes)
        assert pairs == _check_opening_games(after, report, hashes)
        assert len(pairs) == size
        for side, seed in pairs:
            assert side == race and seed not in seeds
            assert not 80000 <= seed < 90000
            seeds.add(seed)
        for row in before["games"]:
            if row["seed"] in prior:
                old = prior.pop(row["seed"])
                for key in (
                    "result",
                    "race",
                    "replay_sha256",
                    "enemy_workers_lost_180",
                ):
                    assert row[key] == old[key]
        for row in before["games"] + after["games"]:
            assert 0 < row["ling_14"] <= row["game_seconds"]
            assert row["enemy_workers_lost_180"] <= row["enemy_workers_lost_240"]
    assert not prior


def _check_followup_metrics(row):
    assert (
        0
        <= row["enemy_workers_lost_160"]
        <= row["enemy_workers_lost_180"]
        <= row["enemy_workers_lost_210"]
        <= row["enemy_workers_lost_240"]
    )
    if row["race"] == "Zerg":
        assert (
            0 <= row["drones_lost_to_banelings_180_270"] <= row["drones_lost_180_270"]
        )
        assert 0 <= row["enemy_lings_lost_135"] <= row["enemy_lings_lost_180"]
    else:
        assert row["ling_14"] <= row["first_order_lings_13_to_16"] < row["game_seconds"]
        assert row["ling_group_size"] >= 2


def test_followup_pairs_link_previous_protoss_replays_and_include_new_zerg_seeds():
    report = _read(REPORTS / "2027-01-01-insane-followup.json")
    previous = _read(REPORTS / "2027-01-01-insane-reinforcements.json")
    assert report["record"] == "post_breach_and_escort_comparison"
    assert "gate_passed" not in report
    for key, value in previous.items():
        if key not in {"samples", "record"}:
            assert report[key] == value

    samples = report["samples"]
    assert set(samples) == {"protoss", "zerg"}
    assert (
        samples["protoss"]["after"]["source_commit"]
        == samples["zerg"]["before"]["source_commit"]
    )
    for name in ("protoss", "protoss_fresh"):
        source = previous["samples"][name]["after"]
        assert samples["protoss"]["before"]["source_commit"] == source["source_commit"]
    earlier = {
        row["seed"]: row
        for name in ("protoss", "protoss_fresh")
        for row in previous["samples"][name]["after"]["games"]
    }
    expected = {
        "Protoss": sorted(earlier),
        "Zerg": [
            100016,
            100040,
            100064,
            100100,
            100109,
            100130,
            100154,
            100184,
            *range(756000, 756016),
        ],
    }
    hashes = set()
    for race, seeds in expected.items():
        block = samples[race.lower()]
        assert block["before"]["source_commit"] != block["after"]["source_commit"]
        for key in ("before", "after"):
            group = block[key]
            assert _check_opening_games(group, report, hashes) == [
                (race, seed) for seed in seeds
            ]
            for row in group["games"]:
                if race == "Protoss" and key == "before":
                    prior = earlier[row["seed"]]
                    assert all(row[k] == v for k, v in prior.items() if k != "number")
                _check_followup_metrics(row)


def test_warren_rematches_include_failed_orders_and_unchanged_controls():
    report = _read(REPORTS / "2027-01-01-insane-recovery.json")
    assert report["record"] == "recovery_comparison"
    assert report["evidence"] == "real_game"
    assert report["qualifying"] is report["campaign"] is False
    assert "gate_passed" not in report
    gate = _read(REPORTS / "difficulty/s1/08-CheatInsane-01.json")
    pair = report["samples"]["warren"]
    before, after = pair["before"], pair["after"]
    assert gate["source_commit"] == before["source_commit"] != after["source_commit"]
    hashes = {r["replay_sha256"] for r in gate["games"]}
    seeds = _check_opening_games(before, report, hashes)
    assert seeds == _check_opening_games(after, report, hashes)
    assert len(seeds) == 8
    for race, seed in seeds:
        assert race == ("Terran" if seed == 100063 else "Zerg")
        assert 100000 <= seed < 100300
    for a, b in zip(before["games"], after["games"], strict=True):
        for row in (a, b):
            orders = row["warren_orders"]
            if orders:
                assert orders == sorted(set(orders))
                assert 0 < orders[-1] < row["warren_start"] < row["game_seconds"]
            else:
                assert row["warren_start"] is None
            if row["first_roach"] is not None:
                assert row["warren_start"] < row["first_roach"] < row["game_seconds"]
        if b["changed_warren_site"]:
            start, retry = b["warren_orders"]
            assert 0 < retry - start < 30
            assert a["warren_orders"][1] - start >= 30
            assert b["warren_start"] < a["warren_start"]
        else:
            assert len(b["warren_orders"]) <= 1
    changed = [r["seed"] for r in after["games"] if r["changed_warren_site"]]
    assert changed == [100244]


def _scout_seeds(previous):
    protoss = previous["protoss"]["after"]["games"]
    zerg = previous["zerg"]["after"]["games"]
    return {
        "Protoss": sorted([g["seed"] for g in protoss] + list(range(758000, 758016))),
        "Zerg": sorted(
            [g["seed"] for g in zerg if g["seed"] < 756000]
            + [100166, 100181, 100190, 100244, 100304, 100331, 756003, 756014]
            + list(range(757000, 757016))
        ),
    }


def _check_scout_metrics(row):
    _check_followup_metrics(row)
    end = row["game_seconds"] + 0.01
    if row["race"] == "Protoss":
        assert 0 <= row["roaches_lost_270_540"] <= row["roaches_born_by_540"]
        first = row["initial_pylon_lost_by_260"]
        assert first is None or 0 < first <= min(260, end)
        return
    start = row["early_spine_started"]
    complete = row["early_spine_completed"]
    assert start is None or 0 < start <= min(220, end)
    if complete is not None:
        assert start is not None and start < complete <= end
    main = row["main_lost_by_340"]
    assert main is None or 0 < main <= min(340, end)
    if row["first_muta"] is None:
        assert row["first_muta_death"] is row["first_muta_killer"] is None
        assert row["first_muta_kills"] == 0
    elif row["first_muta_death"] is not None:
        assert row["first_muta"] <= row["first_muta_death"] <= end
    assert (
        0
        <= row["drones_lost_to_banelings_180_270"]
        <= row["drones_lost_to_banelings_180_340"]
        <= row["drones_lost_180_340"]
    )


def test_scout_and_spine_comparison_keeps_same_opponents_and_separate_new_seeds():
    report = _read(REPORTS / "2027-01-01-insane-scout.json")
    previous = _read(REPORTS / "2027-01-01-insane-followup.json")
    assert report["record"] == "gateway_scout_and_mineral_defense"
    assert "gate_passed" not in report
    for key, value in previous.items():
        if key not in {"samples", "record"}:
            assert report[key] == value

    samples = report["samples"]
    assert set(samples) == {"protoss", "zerg"}
    protoss = samples["protoss"]
    zerg = samples["zerg"]
    assert protoss["after"]["source_commit"] == zerg["before"]["source_commit"]
    expected = _scout_seeds(previous["samples"])
    hashes = {
        r["replay_sha256"]
        for group in previous["samples"].values()
        for side in group.values()
        for r in side["games"]
    }
    for race, seeds in expected.items():
        block = samples[race.lower()]
        assert block["before"]["source_commit"] != block["after"]["source_commit"]
        for group in block.values():
            assert _check_opening_games(group, report, hashes) == [
                (race, n) for n in seeds
            ]
            for row in group["games"]:
                _check_scout_metrics(row)
    assert not any(r["early_spine_started"] for r in zerg["before"]["games"])
    assert any(r["early_spine_completed"] for r in zerg["after"]["games"])


def _check_holdout_observations(row):
    obs = row["observations"]
    assert (
        0
        <= obs["enemy_workers_lost_180"]
        <= obs["enemy_workers_lost_210"]
        <= obs["enemy_workers_lost_270"]
    )
    if row["race"] == "Protoss":
        first = obs["initial_pylon_lost_by_260"]
        assert first is None or 0 < first <= 260
    elif row["race"] == "Terran":
        assert obs["roaches_lost_to_marauders_270_540"] >= 0
        assert obs["roaches_lost_to_tanks_270_540"] >= 0
    else:
        assert obs["drones_lost_to_banelings_180_270"] >= 0
        if obs["first_muta"] is not None:
            assert (
                obs["first_spire_started"]
                < obs["first_spire_completed"]
                < obs["first_muta"]
            )
            if obs["first_muta_lost"] is not None:
                assert (
                    obs["first_muta"]
                    <= obs["first_muta_lost"]
                    <= row["game_seconds"] + 0.01
                )


def _check_holdout_schedule(data, passed):
    assert data["record"] == "independent_confirmation"
    assert data["campaign"] is data["qualifying"] is False
    assert "gate_passed" not in data
    assert passed["gate_passed"] and passed["wins"] >= 80
    for key in (
        "evidence",
        "stage",
        "difficulty",
        "source_commit",
        "source_dirty",
        "map",
        "opening",
        "game_step",
        "packages",
        "realtime",
        "train_mode",
        "show_debug_overlay",
    ):
        assert data[key] == passed[key]
    assert data["game_time_limit"] == passed["max_game_time"]
    assert data["reference_attempt"] == passed["attempt"]
    assert (
        datetime.fromisoformat(passed["finished_at"])
        < datetime.fromisoformat(data["assigned_at"])
        < datetime.fromisoformat(data["started_at"])
    )
    assert data["first_seed"] == 754000 and data["last_seed"] == 754099
    assert data["rotation"] == ["Zerg", "Protoss", "Terran"]
    for row in data["games"]:
        assert row["game_version"] == passed["game_version"]
        _check_holdout_observations(row)
    assert min(row["started_at"] for row in data["games"]) == data["started_at"]
    assert max(row["finished_at"] for row in data["games"]) == data["finished_at"]


def test_independent_confirmation_follows_the_pass_without_reusing_its_games():
    report = _read(REPORTS / "2027-01-01-insane-confirmation.json")
    trials = sorted((REPORTS / "difficulty/s1").glob("08-CheatInsane-*.json"))
    _check_holdout_schedule(report, _read(trials[-1]))
    earlier = sorted((REPORTS / "difficulty/s1").glob("*.json"))
    earlier.extend((REPORTS / "long-campaign/s1").glob("*.json"))
    hashes = set()
    for path in earlier:
        for row in _read(path)["games"]:
            assert not report["first_seed"] <= row["random_seed"] <= report["last_seed"]
            hashes.add(row["replay_sha256"])
    assert _check_opening_games(report, report, hashes) == [
        (report["rotation"][i % 3], report["first_seed"] + i) for i in range(100)
    ]
    assert set(report["by_race"]) == set(report["rotation"])
    for race, sample in report["by_race"].items():
        group = [r for r in report["games"] if r["race"] == race]
        assert sample["total_games"] == len(group)
        assert not sample["errors"]
        for status, key in (("WIN", "wins"), ("LOSS", "losses"), ("TIE", "ties")):
            assert sample[key] == sum(g["result"] == status for g in group)
