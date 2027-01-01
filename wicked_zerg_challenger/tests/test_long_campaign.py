"""Independent CheatInsane fixtures. No SC2 engine is launched by these tests."""

import json
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import difficulty_progression as ladder
import run_campaign as run
from local_training import campaign_evidence as evidence
from local_training import trial_evidence as trial
from sc2.data import Difficulty

SHA = "a" * 40
START = datetime(2027, 1, 1, tzinfo=timezone.utc)
PACKAGES = {"burnysc2": "7.3.0", "s2clientprotocol": "5", "numpy": "2"}


def test_long_schedule_rotates_the_extra_race_and_does_not_use_promotion_seeds():
    p = evidence.Campaign(SHA)
    fixtures = [p.match(i) for i in range(1, 10001)]
    assert {m["difficulty"] for m in fixtures} == {"CheatInsane"}
    assert Counter(m["race"] for m in fixtures) == {
        "Terran": 3334,
        "Zerg": 3333,
        "Protoss": 3333,
    }
    for start in range(0, 10000, 100):
        races = Counter(m["race"] for m in fixtures[start : start + 100])
        assert sorted(races.values()) == [33, 33, 34]
        assert races[("Terran", "Zerg", "Protoss")[start // 100 % 3]] == 34
    seeds = [m["random_seed"] for m in fixtures]
    assert seeds == list(range(100000, 110000))
    assert evidence.Campaign(SHA, 2).match(1)["random_seed"] == 200000
    assert trial.Plan(8, 99, SHA).match(100)["random_seed"] < seeds[0]
    assert trial.Plan(1, 0, SHA, 2).match(1)["random_seed"] > seeds[-1]
    assert ladder.WINDOW_SIZE == 100
    assert ladder.passes_stage(80, 100) and not ladder.passes_stage(8000, 10000)
    assert not p.definition()["qualifying"]


@pytest.mark.parametrize("number", [0, -1, 10001, True, 3.5])
def test_slot_boundaries(number):
    with pytest.raises(ValueError):
        evidence.Campaign(SHA).match(number)


def sample(n, result="WIN", start=None):
    t = START + timedelta(seconds=10 * (n - 1) if start is None else start)
    return {
        **evidence.Campaign(SHA).match(n),
        "source_commit": SHA,
        "number": n,
        "result": result,
        "started_at": t.isoformat(),
        "finished_at": (t + timedelta(seconds=10)).isoformat(),
        "replay_sha256": f"{n:064x}",
        "game_version": "4.10.0.75689",
        "time_seconds": 9.5,
        "packages": PACKAGES,
        "attempts": 1,
    }


def test_100_windows_are_not_a_win_rate_gate_and_draws_are_not_errors():
    p = evidence.Campaign(SHA)
    rows = [sample(n, ("WIN", "LOSS", "TIE")[n % 3]) for n in range(1, 10001)]
    evidence.validate(p, rows)
    summary = evidence.summary(rows)
    assert summary["completed_games"] == 10000
    assert summary["wins"] == summary["ties"] == 3333
    assert summary["losses"] == 3334 and summary["win_rate"] == pytest.approx(33.33)
    assert summary["complete_windows"] == 100 and summary["remaining_games"] == 0
    assert "gate_passed" not in summary
    assert summary["milestones"] == [100, 500, 1000, 5000, 10000]


@pytest.mark.parametrize(
    "field",
    [
        "number",
        "random_seed",
        "race",
        "replay_sha256",
        "game_version",
        "packages",
        "source_commit",
        "difficulty",
        "opening",
        "game_time_limit",
        "map",
        "result",
    ],
)
def test_cross_window_duplicates_or_changed_conditions_fail(field):
    rows = [sample(i) for i in range(1, 102)]
    if field in ("number", "random_seed", "race", "replay_sha256"):
        rows[-1][field] = rows[0][field]
    else:
        rows[-1][field] = "error"
    with pytest.raises(ValueError):
        evidence.validate(evidence.Campaign(SHA), rows)


def test_resume_fills_holes_without_crossing_a_checkpoint():
    rows = [sample(i) for i in range(1, 101) if i not in (3, 76)]
    assert run.next_slots(rows, 10) == [3, 76]
    assert run.next_slots(rows, 1) == [3]
    assert run.next_slots(rows + [sample(3), sample(76)], 2) == [101, 102]


def test_elapsed_span_excludes_breaks_from_active_time_and_overlap_from_serial_time():
    timing = evidence.summary([sample(1), sample(2, start=5), sample(3, start=200)])
    assert timing["span_seconds"] == 210
    assert timing["active_seconds"] == 25
    assert timing["match_seconds"] == 28.5
    assert timing["peak_parallel"] == 2


def _lobby(fixture, result):
    def player(user, team, control, race):
        return {
            "m_userId": user,
            "m_teamId": team,
            "m_control": control,
            "m_handicap": 100,
            "m_racePref": {"m_race": trial.LOBBY_RACES[race]},
            "m_difficulty": Difficulty.CheatInsane.value,
            "m_aiBuild": 1,
        }

    race = fixture["race"]
    return {
        "MapName": "Ladder2017Season2/AbyssalReefLE.SC2Map",
        "ElapsedGameLoops": 2240,
        "GameVersion": "4.10.0.75689",
        "InitData": {
            "m_userInitialData": [{"m_randomSeed": fixture["random_seed"]}],
            "m_lobbyState": {
                "m_slots": [player(0, 0, 2, "Zerg"), player(None, 1, 3, race)]
            },
        },
        "Players": [
            {
                "AssignedRace": "Zerg",
                "Result": "Win" if result == "WIN" else "Undecided",
            },
            {
                "AssignedRace": trial.RACES[race],
                "Result": "Loss" if result == "WIN" else "Undecided",
            },
        ],
    }


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    plan = evidence.Campaign(SHA)
    runtime = {
        "build": "Base75689",
        "map_file": "Ladder2017Season2/AbyssalReefLE.SC2Map",
        "map_sha256": "b" * 64,
        "engine_sha256": "c" * 64,
        "packages": PACKAGES,
    }
    monkeypatch.setattr(run, "_runtime", lambda: runtime)
    monkeypatch.setattr(run, "_resources", lambda *_: None)
    monkeypatch.setattr(run.trial, "_now", lambda: START.isoformat())
    monkeypatch.setattr(run.trial, "_source_commit", lambda _: SHA)
    calls = []
    results = {}

    def execute(command, target):
        seed = int(command[command.index("--seed") + 1])
        n = seed - 99999
        fixture = plan.match(n)
        assert command[command.index("--games") + 1] == "1"
        assert command[command.index("--opponent") + 1] == fixture["race"]
        assert command[command.index("--difficulty") + 1] == "CheatInsane"
        assert Path(command[command.index("--replay-dir") + 1]) == target
        assert target == tmp_path / "games" / f"{n:03}" / target.name
        calls.append(n)
        result = results.get(n, "WIN")
        log = target / "match.log"
        if result == "interrupted":
            log.write_text("Status.in_game")
            return True
        error = result == "error"
        game = {
            **fixture,
            "result": result,
            "time_seconds": 9.5,
            "won": result == "WIN",
            "replay_path": str(target / trial.REPLAY),
        }
        ref = sample(n)
        report = {
            "games": [game],
            "settings": plan.settings(n),
            "packages": PACKAGES,
            "evidence": "unvalidated" if error else "real_game",
            "status": "failed" if error else "passed",
            "source_dirty": False,
            "source_commit": SHA,
            "total_games": 1,
            "timestamp": ref["started_at"],
            "finished_at": ref["finished_at"],
            "wins": int(result == "WIN"),
            "losses": int(result == "LOSS"),
            "ties": int(result == "TIE"),
            "completed_games": int(not error),
            "errors": int(error),
        }
        (target / "result.json").write_text(json.dumps(report))
        if error:
            log.write_text("ERROR: Match failed")
            raise run.subprocess.CalledProcessError(2, command)
        outcome = {"WIN": "Victory", "LOSS": "Defeat", "TIE": "Tie"}[result]
        log.write_text(
            f"sc2.main:_play_game:232 - Result for player 1 - Bot(Zerg): {outcome}\n"
        )
        (target / trial.REPLAY).write_text(json.dumps(_lobby(fixture, result)))
        return False

    monkeypatch.setattr(run.trial, "_execute_game", execute)
    monkeypatch.setattr(
        trial, "replay_metadata", lambda path: json.loads(path.read_text())
    )
    return ["--output-dir", str(tmp_path)], calls, results, runtime


def test_dry_run_creates_nothing_and_limits_are_mandatory(tmp_path, capsys):
    assert run.main(["--dry-run", "--output-dir", str(tmp_path)]) == 0
    assert not any(tmp_path.iterdir())
    assert json.loads(capsys.readouterr().out)["by_race"] == {
        "Terran": 3334,
        "Protoss": 3333,
        "Zerg": 3333,
    }
    for flag, value in [
        ("--batch-size", 101),
        ("--batch-size", 0),
        ("--workers", 5),
        ("--max-minutes", 0),
    ]:
        with pytest.raises(SystemExit):
            run.main(["--dry-run", flag, str(value)])


def test_one_checkpoint_then_same_slot_numbers_in_next_window(sandbox, tmp_path):
    args, calls, results, _ = sandbox
    results.update({1: "LOSS", 3: "TIE"})
    assert run.main(args + ["--batch-size", "5", "--workers", "2"]) == 0
    assert sorted(calls) == list(range(1, 6))
    first = tmp_path / "games/001/run-01/game_0001.SC2Replay"
    saved = first.read_bytes()
    assert run.main(args + ["--batch-size", "100", "--workers", "3"]) == 0
    assert sorted(calls) == list(range(1, 101))
    proof = tmp_path / "checkpoints/001.json"
    snapshot = proof.read_bytes()
    records = json.loads(snapshot)
    assert records["wins"] == 98 and records["losses"] == records["ties"] == 1
    assert records["games"][0]["replay_result"] == "Undecided"
    assert run.main(args + ["--batch-size", "2"]) == 0
    assert calls[-2:] == [101, 102]
    assert first.read_bytes() == saved and proof.read_bytes() == snapshot
    assert (tmp_path / "games/101/run-01/game_0001.SC2Replay").read_bytes() != saved
    assert run.main(args + ["--audit-only"]) == 0
    assert len(calls) == 102
    assert json.loads((tmp_path / "summary.json").read_text())["milestones"] == [100]
    proof.write_text("{}")
    assert run.main(args + ["--audit-only"]) == 2
    assert proof.read_text() == "{}"


def test_failures_and_interruptions_use_new_paths_for_the_same_seed(sandbox, tmp_path):
    args, calls, results, _ = sandbox
    results[2] = "error"
    assert run.main(args + ["--batch-size", "4"]) == 2
    results[2] = "interrupted"
    assert run.main(args) == 2
    results[2] = "LOSS"
    assert run.main(args) == 0
    assert calls == [1, 2, 2, 2]
    tally = json.loads((tmp_path / "summary.json").read_text())
    assert tally["completed_games"] == 2
    assert (
        tally["errors"] == tally["interrupted"] == tally["losses"] == tally["wins"] == 1
    )
    slot = json.loads((tmp_path / "games/002/verified.json").read_text())
    assert slot["attempts"] == 3 and slot["random_seed"] == 100001
    assert slot["replay_path"] == "games/002/run-03/game_0001.SC2Replay"
    assert slot["report_path"] == "games/002/run-03/result.json"
    assert (tmp_path / "games/002/run-01/result.json").is_file()
    assert run.main(args + ["--audit-only"]) == 0


@pytest.mark.parametrize(
    "problem",
    [
        "orphan",
        "edited",
        "log_conflict",
        "changed_map",
        "changed_sha",
        "unknown_path",
        "missing",
        "changed_slot",
        "other_series",
        "wrong_build",
        "dirty",
        "undecided_win",
    ],
)
def test_never_replay_a_completed_slot_or_silently_mix_versions(
    sandbox, tmp_path, monkeypatch, problem
):
    args, calls, results, runtime = sandbox
    assert run.main(args) == 0
    folder = tmp_path / "games/001/run-01"
    report = folder / "result.json"
    if problem == "orphan":
        report.unlink()
    elif problem == "edited":
        (folder / trial.REPLAY).write_text("invalid replay")
    elif problem == "log_conflict":
        (folder / "match.log").write_text(
            "sc2.main:_play_game:232 - Result for player 1 - Zerg: Defeat"
        )
    elif problem == "changed_map":
        runtime["map_sha256"] = "f" * 64
    elif problem == "changed_sha":
        monkeypatch.setattr(run.trial, "_source_commit", lambda _: "d" * 40)
    elif problem == "unknown_path":
        (tmp_path / "games/50").mkdir()
    elif problem == "missing":
        run.shutil.rmtree(folder.parent)
    elif problem == "changed_slot":
        (folder.parent / "verified.json").write_text("{}")
    elif problem == "other_series":
        args += ["--series", "2"]
    elif problem == "wrong_build":
        runtime["build"] = "Base99999"
    elif problem == "dirty":
        data = json.loads(report.read_text())
        data["source_dirty"] = True
        report.write_text(json.dumps(data))
    else:
        (folder / trial.REPLAY).write_text(
            json.dumps(_lobby(evidence.Campaign(SHA).match(1), "LOSS"))
        )
    assert run.main(args) == 2
    assert calls == [1]


def test_unsealed_success_after_crash_is_checked_not_replayed(sandbox, tmp_path):
    args, calls, _, _ = sandbox
    assert run.main(args) == 0
    (tmp_path / "summary.json").unlink()
    (tmp_path / "games/001/verified.json").unlink()
    assert run.main(args + ["--audit-only"]) == 2
    assert run.main(args) == 0
    assert calls == [1, 2]
    assert run.main(args + ["--audit-only"]) == 0


def test_never_append_to_a_promotion_directory(sandbox, tmp_path):
    args, calls, _, _ = sandbox
    (tmp_path / "08-CheatInsane").mkdir()
    assert run.main(args) == 2
    assert not calls and not (tmp_path / "campaign.json").exists()


def test_corrupt_checkpoint_stops_before_new_matches(sandbox, tmp_path):
    args, calls, _, _ = sandbox
    assert run.main(args + ["--batch-size", "100"]) == 0
    (tmp_path / "checkpoints/001.json").write_text("{}")
    assert run.main(args) == 2
    assert len(calls) == 100


def test_report_must_point_to_its_own_slot(sandbox, tmp_path):
    args, calls, _, _ = sandbox
    assert run.main(args) == 0
    path = tmp_path / "games/001/run-01/result.json"
    saved = json.loads(path.read_text())
    saved["games"][0]["replay_path"] = str(tmp_path / "different" / trial.REPLAY)
    path.write_text(json.dumps(saved))
    assert run.main(args) == 2
    assert calls == [1]


@pytest.mark.parametrize("last_slot", [101, 102, 198, 300])
def test_missing_slot_cannot_be_backfilled_from_a_later_checkpoint(last_slot):
    rows = [sample(n) for n in range(1, last_slot + 1) if n != 33]
    with pytest.raises(ValueError):
        evidence.validate(evidence.Campaign(SHA), rows)


def test_partial_slot_audit_never_creates_a_new_run(sandbox, tmp_path):
    args, calls, _, _ = sandbox
    assert run.main(args) == 0
    (tmp_path / "games/002/run-01").mkdir(parents=True)
    assert run.main(args + ["--audit-only"]) == 2
    assert calls == [1]


def test_report_write_failure_keeps_earlier_data(monkeypatch, tmp_path):
    import run_mass_test

    target = tmp_path / "old.json"
    target.write_text("previous")

    def fail(path, destination):
        assert path.parent == target.parent and destination == target
        raise OSError("disk error")

    monkeypatch.setattr(Path, "replace", fail)
    with pytest.raises(OSError):
        run_mass_test._write_report(target, {"attempt": 1})
    assert target.read_text() == "previous"
    assert list(tmp_path.iterdir()) == [target]


def test_busy_host_and_insufficient_space_do_not_launch(monkeypatch, tmp_path):
    from types import SimpleNamespace

    monkeypatch.setattr(
        run.psutil,
        "process_iter",
        lambda fields: [SimpleNamespace(info={"name": "SC2_x64"})],
    )
    with pytest.raises(ValueError, match="Another SC2"):
        run._resources(tmp_path, 1)
    monkeypatch.setattr(run.psutil, "process_iter", lambda fields: [])
    monkeypatch.setattr(
        run.shutil, "disk_usage", lambda path: SimpleNamespace(free=2048)
    )
    with pytest.raises(ValueError, match="GiB"):
        run._resources(tmp_path, 1)


def test_linux_engine_thread_name_does_not_hide_a_running_game(tmp_path, monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setattr(
        run.psutil,
        "process_iter",
        lambda fields: [
            SimpleNamespace(
                info={
                    "name": "Main_Thread",
                    "exe": "/opt/StarCraftII/Versions/Base75689/SC2_x64",
                }
            )
        ],
    )
    with pytest.raises(ValueError, match="Another SC2"):
        run._resources(tmp_path, 1)


def test_campaign_records_replayed_map_and_actual_game_time(sandbox, tmp_path):
    args, calls, _, _ = sandbox
    assert run.main(args) == 0
    row = json.loads((tmp_path / "games/001/verified.json").read_text())
    assert row["map_file"] == "Ladder2017Season2/AbyssalReefLE.SC2Map"
    assert row["game_seconds"] == 100
    assert row["map_sha256"] == "b" * 64
    assert row["time_seconds"] == 9.5


@pytest.mark.parametrize("change", ["season", "duration", "manifest"])
def test_do_not_mix_different_seasons_of_the_same_map_or_late_replays(
    sandbox, tmp_path, monkeypatch, change
):
    args, calls, _, _ = sandbox
    read = trial.replay_metadata

    def changed(path):
        details = read(path)
        if change == "season":
            details["MapName"] = "Ladder2017Season4/AbyssalReefLE.SC2Map"
        else:
            details["ElapsedGameLoops"] = 2250 * 22.4
        return details

    if change == "manifest":
        assert run.main(args) == 0
        path = tmp_path / "campaign.json"
        data = json.loads(path.read_text())
        data["runtime"]["map_sha256"] = "f" * 64
        path.write_text(json.dumps(data))
        assert run.main(args + ["--audit-only"]) == 2
    else:
        monkeypatch.setattr(trial, "replay_metadata", changed)
        assert run.main(args) == 2
    assert calls == [1]


def test_projection_uses_only_closed_windows_and_separates_time_and_storage(tmp_path):
    root = tmp_path / "games"
    root.mkdir()
    (root / "sample.bin").write_bytes(b"x" * 1500)
    rows = [sample(n) for n in range(1, 101)]
    assert run.projection(tmp_path, evidence.summary(rows[:-1])) is None
    rate = run.projection(tmp_path, evidence.summary(rows))
    assert rate["active_seconds_per_100"] == 1000
    assert rate["forecast_active_hours"] == pytest.approx(100000 / 3600, abs=0.001)
    assert rate["forecast_serial_hours"] == pytest.approx(95000 / 3600, abs=0.001)
    assert rate["forecast_game_bytes"] == 150000
    assert "gate_passed" not in rate


def test_start_failure_keeps_the_opponent_breakdown(sandbox, tmp_path):
    args, calls, results, _ = sandbox
    results[1] = "error"
    assert run.main(args) == 2
    report = json.loads((tmp_path / "summary.json").read_text())
    assert report["by_race"]["Terran"]["errors"] == 1
    assert report["completed_games"] == 0
    assert report["win_rate"] is None
    results[1] = "WIN"
    assert run.main(args) == 0
    report = json.loads((tmp_path / "summary.json").read_text())
    assert report["by_race"]["Terran"]["errors"] == 1
    assert report["completed_games"] == 1
    assert report["win_rate"] == 100


def test_exports_only_sealed_windows_without_local_paths(sandbox, tmp_path):
    from scripts.export_campaign_checkpoints import _share, export

    args, calls, results, _ = sandbox
    out = tmp_path.parent / (tmp_path.name + "-public")
    results.update({1: "LOSS", 2: "TIE"})
    assert run.main(args + ["--batch-size", "99"]) == 0
    with pytest.raises(ValueError, match="No complete"):
        export(tmp_path, out, 1)
    assert not out.exists()

    assert run.main(args) == 0
    assert run.main(args + ["--batch-size", "2"]) == 0
    assert export(tmp_path, out, 1) == 1
    first = out / "s1/001.json"
    snapshot = first.read_bytes()
    assert str(tmp_path).encode() not in snapshot
    assert b"replay_path" not in snapshot and b"report_path" not in snapshot
    assert b"match.log" not in snapshot and b"SC2Replay" not in snapshot
    report = json.loads(snapshot)
    assert report["window_number"] == 1
    assert report["completed_games"] == 100
    assert not report["qualifying"] and "gate_passed" not in report
    assert report["wins"] == 98 and report["ties"] == report["losses"] == 1
    assert report["games"][-1]["number"] == 100
    original = json.loads((tmp_path / "games/001/verified.json").read_text())
    assert _share({**original, "debug_log": "private"}) == report["games"][0]

    assert run.main(args + ["--batch-size", "100"]) == 0
    assert export(tmp_path, out, 1) == 2
    assert first.read_bytes() == snapshot and len(calls) == 200
    second = json.loads((out / "s1/002.json").read_text())
    assert [r["number"] for r in second["games"]] == list(range(101, 201))
    assert second["completed_games"] == 200 and second["wins"] == 198
    assert export(tmp_path, out, 1) == 2
    first.write_text("{}")
    with pytest.raises(ValueError, match="changed"):
        export(tmp_path, out, 1)
    assert first.read_text() == "{}"


def test_export_rechecks_original_replays(sandbox, tmp_path):
    from scripts.export_campaign_checkpoints import export

    args, calls, _, _ = sandbox
    out = tmp_path.parent / (tmp_path.name + "-public")
    assert run.main(args + ["--batch-size", "100"]) == 0
    (tmp_path / "games/001/run-01" / trial.REPLAY).unlink()
    with pytest.raises(ValueError, match="Incomplete evidence"):
        export(tmp_path, out, 1)
    assert not out.exists() and len(calls) == 100
