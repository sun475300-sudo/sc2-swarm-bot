"""Regression checks for the real, resumable SC2 difficulty trials."""

import json
import sys
from collections import Counter
from pathlib import Path
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from local_training import difficulty_trial as runner
from local_training import trial_evidence as trial

SHA = "a" * 40


def make_plan(stage=1, attempt=0):
    return trial.Plan(stage, attempt, SHA)


@pytest.mark.parametrize("stage", range(1, 9))
def test_schedule_uses_every_seed_once_and_rotates_extra_race(stage):
    plan = make_plan(stage)
    fixtures = [plan.match(number) for number in range(1, 101)]
    assert [f["random_seed"] for f in fixtures] == list(
        range(stage * 10000, stage * 10000 + 100)
    )
    assert {f["difficulty"] for f in fixtures} == {trial.STAGES[stage - 1].name}
    counts = Counter(f["race"] for f in fixtures)
    assert sorted(counts.values()) == [33, 33, 34]
    assert counts[("Terran", "Zerg", "Protoss")[(stage - 1) % 3]] == 34
    assert plan.match(1)["map"] == "AbyssalReefLE"
    assert plan.match(1)["game_time_limit"] == 1800
    assert make_plan(stage, 1).match(1)["random_seed"] == stage * 10000 + 100


@pytest.mark.parametrize("stage,attempt", [(0, 0), (9, 0), (1, -1), (1, 100)])
def test_no_invalid_stage_or_overlapping_seed_ranges(stage, attempt):
    with pytest.raises(ValueError):
        make_plan(stage, attempt)


@pytest.mark.parametrize(
    "wins,losses,ties,passed",
    [(99, 0, 0, False), (79, 21, 0, False), (80, 15, 5, True), (100, 0, 0, True)],
)
def test_decision_on_full_sample_only(wins, losses, ties, passed):
    plan = make_plan()
    rows = []
    for n, outcome in enumerate(["WIN"] * wins + ["LOSS"] * losses + ["TIE"] * ties, 1):
        rows.append(
            {
                "number": n,
                **plan.match(n),
                "result": outcome,
                "game_version": "4.10",
                "packages": {},
                "replay_sha256": f"{n:064x}",
                "finished_at": "2026-12-29T05:40:00+00:00",
                "attempts": 1,
            }
        )
    summary = trial.summarize(plan, rows)
    assert summary["gate_passed"] is passed
    assert summary["completed_games"] == len(rows)
    assert summary["wins"] == wins and summary["ties"] == ties
    assert sum(v["wins"] for v in summary["by_race"].values()) == wins
    assert summary["remaining_games"] == 100 - len(rows)


@pytest.fixture
def outcome(tmp_path, monkeypatch):
    plan = make_plan()
    folder = tmp_path / "001" / "run-01"
    folder.mkdir(parents=True)
    replay = folder / "game_0001.SC2Replay"
    replay.write_bytes(b"test fixture")
    game = {
        **plan.match(1),
        "replay_path": str(replay),
        "time_seconds": 20.0,
        "result": "WIN",
        "won": True,
    }
    report = {
        "games": [game],
        "evidence": "real_game",
        "source_dirty": False,
        "source_commit": SHA,
        "packages": {"burnysc2": "7.3.0"},
        "total_games": 1,
        "completed_games": 1,
        "wins": 1,
        "losses": 0,
        "ties": 0,
        "errors": 0,
        "finished_at": "2026-12-29T05:40:00+00:00",
        "status": "passed",
        "settings": plan.settings(1),
    }
    metadata = {
        "MapName": "Ladder2017Season2/AbyssalReefLE.SC2Map",
        "GameVersion": "4.10.0.75689",
        "InitData": {
            "m_userInitialData": [{"m_randomSeed": 10000}],
            "m_lobbyState": {
                "m_slots": [
                    {
                        "m_control": 2,
                        "m_userId": 0,
                        "m_handicap": 100,
                        "m_teamId": 0,
                        "m_racePref": {"m_race": 1},
                    },
                    {
                        "m_control": 3,
                        "m_userId": None,
                        "m_handicap": 100,
                        "m_teamId": 1,
                        "m_difficulty": 3,
                        "m_racePref": {"m_race": 0},
                        "m_aiBuild": 1,
                    },
                ]
            },
        },
        "Players": [
            {"AssignedRace": "Zerg", "Result": "Win"},
            {"AssignedRace": "Terr", "Result": "Loss"},
        ],
    }
    monkeypatch.setattr(trial, "replay_metadata", lambda path: metadata)
    return plan, folder, report, metadata


def read(outcome):
    plan, folder, report, _ = outcome
    (folder / "result.json").write_text(json.dumps(report), encoding="utf-8")
    return trial.read_match(plan, folder.parent.parent, 1)


def test_replay_evidence_and_result_survive_restart(outcome):
    row = read(outcome)
    assert row["number"] == 1 and row["result"] == "WIN"
    assert row["game_version"] == "4.10.0.75689"
    assert len(row["replay_sha256"]) == 64
    assert "replay_path" not in row
    assert read(outcome) == row


@pytest.mark.parametrize(
    "key,value",
    [
        ("race", "Zerg"),
        ("difficulty", "Hard"),
        ("random_seed", 10023),
        ("map", "Other"),
        ("won", False),
        ("result", "TIE"),
        ("opening", "standard"),
    ],
)
def test_game_must_match_assigned_slot(outcome, key, value):
    outcome[2]["games"][0][key] = value
    with pytest.raises(ValueError):
        read(outcome)


@pytest.mark.parametrize(
    "key,value",
    [
        ("source_dirty", True),
        ("source_commit", "f" * 40),
        ("evidence", "dry_run"),
        ("errors", 1),
        ("completed_games", 0),
        ("total_games", 2),
        ("wins", 0),
    ],
)
def test_only_clean_completed_real_games_count(outcome, key, value):
    outcome[2][key] = value
    with pytest.raises(ValueError):
        read(outcome)


def test_replay_disagreement_blocks_a_win(outcome):
    outcome[3]["Players"][0]["Result"] = "Loss"
    with pytest.raises(ValueError):
        read(outcome)


def test_missing_replay_holds_result_instead_of_rerolling(outcome):
    (outcome[1] / "game_0001.SC2Replay").unlink()
    with pytest.raises(ValueError):
        read(outcome)


def test_engine_failure_keeps_slot_available_with_same_seed(outcome):
    plan, d, report, _ = outcome
    (d / "game_0001.SC2Replay").unlink()
    report.update(errors=1, completed_games=0, wins=0, status="failed")
    report["games"][0].update(result="error", won=False)
    assert read(outcome) is None
    assert trial.next_run(d.parent).name == "run-02"
    assert plan.match(1)["random_seed"] == 10000


def test_duplicate_result_is_not_counted_twice(outcome):
    read(outcome)
    first = outcome[1]
    second = first.parent / "run-02"
    second.mkdir()
    for item in first.iterdir():
        (second / item.name).write_bytes(item.read_bytes())
    with pytest.raises(ValueError):
        read(outcome)


def test_runtime_exit_after_replay_blocks_a_second_match(outcome):
    plan, d, _, _ = outcome
    with pytest.raises(ValueError):
        trial.read_match(plan, d.parent.parent, 1)


def test_dry_run_creates_no_trial(tmp_path, monkeypatch):
    run = Mock()
    monkeypatch.setattr(runner, "play", run)
    assert runner.main(["--dry-run", "--output-dir", str(tmp_path)]) == 0
    assert not list(tmp_path.iterdir())
    run.assert_not_called()


def undecided(outcome, result):
    _, folder, report, metadata = outcome
    for player in metadata["Players"]:
        player["Result"] = "Undecided"
    report.update(wins=0, losses=int(result == "LOSS"), ties=int(result == "TIE"))
    report["games"][0].update(result=result, won=False)
    return folder / "match.log"


@pytest.mark.parametrize("result,message", [("LOSS", "Defeat"), ("TIE", "Tie")])
def test_engine_can_record_surrender_or_timeout_after_replay_save(
    outcome, result, message
):
    log = undecided(outcome, result)
    with pytest.raises(ValueError):
        read(outcome)
    log.write_text(
        f"INFO | sc2.main:_play_game:232 - Result for player 1 - Bot WickedZergBotProImpl(Zerg): {message}\n",
        encoding="utf-8",
    )
    assert read(outcome)["result"] == result


def test_undecided_replay_cannot_claim_victory(outcome):
    for player in outcome[3]["Players"]:
        player["Result"] = "Undecided"
    with pytest.raises(ValueError):
        read(outcome)


@pytest.mark.parametrize(
    "kind", ["number", "version", "packages", "digest", "seed", "result"]
)
def test_invalid_series_cannot_promote(outcome, kind):
    row = read(outcome)
    plan = outcome[0]
    other = {**row, **plan.match(2), "number": 2, "replay_sha256": "a" * 64}
    changes = {
        "number": {"number": 1},
        "version": {"game_version": "other"},
        "packages": {"packages": {}},
        "digest": {"replay_sha256": row["replay_sha256"]},
        "seed": {"random_seed": 10000},
        "result": {"result": "error"},
    }
    other.update(changes[kind])
    with pytest.raises(ValueError):
        trial.summarize(plan, [row, other])


def test_resume_incomplete_attempt_rejects_a_source_change(tmp_path):
    plan = make_plan()
    runner.new_trial(tmp_path, plan)
    with pytest.raises(ValueError):
        runner.resolve_plan(1, "e" * 40, False, list(runner._history(tmp_path, 1)))
    assert (
        runner.resolve_plan(1, SHA, False, list(runner._history(tmp_path, 1))) == plan
    )


@pytest.fixture
def series(tmp_path, monkeypatch):
    """메모리 안의 시험 자료로 단계 전환만 검사한다."""
    games = {}

    def read_slot(plan, directory, number):
        return games.get((plan, number))

    def simulate(source, directory, plan, number):
        assert (plan, number) not in games
        game = plan.match(number)
        row = {
            **game,
            "number": number,
            "result": "WIN" if number <= 80 else "LOSS",
            "replay_sha256": f"{game['random_seed']:064x}",
            "game_version": "fixture",
            "finished_at": runner._now(),
            "packages": {},
            "attempts": 1,
        }
        games[plan, number] = row
        return row

    monkeypatch.setattr(runner, "_source_commit", lambda _: SHA)
    monkeypatch.setattr(runner, "play", simulate)
    monkeypatch.setattr(runner, "read_match", read_slot)
    return ["--output-dir", str(tmp_path)], games, simulate


def test_all_eight_stages_pass_once_and_can_be_audited(series):
    args, games, _ = series
    assert runner.main(args) == 0
    assert [(p.stage, n) for p, n in games] == [
        (s, n) for s in range(1, 9) for n in range(1, 101)
    ]
    assert runner.main([*args, "--audit-only"]) == 0
    assert runner.main(args) == 0


def test_failed_sample_stays_locked_until_a_new_revision(series, monkeypatch):
    args, games, simulate = series

    def lose_one(*a):
        row = simulate(*a)
        if a[2].stage == 1 and a[2].attempt == 0 and a[3] == 80:
            row["result"] = "TIE"
        return row

    monkeypatch.setattr(runner, "play", lose_one)
    assert runner.main(args) == 1
    assert len(games) == 100
    assert runner.main(args) == 1
    assert runner.main([*args, "--retry-failed"]) == 2
    assert len(games) == 100
    monkeypatch.setattr(runner, "_source_commit", lambda _: "e" * 40)
    assert runner.main([*args, "--through", "MediumHard", "--retry-failed"]) == 0
    assert len(games) == 300
    assert Counter((p.stage, p.attempt) for p, n in games) == {
        (1, 0): 100,
        (1, 1): 100,
        (2, 0): 100,
    }
    assert runner.main([*args, "--audit-only", "--through", "MediumHard"]) == 0


def test_interruption_restarts_only_the_missing_slots_and_keeps_losses(
    series, monkeypatch
):
    args, games, simulate = series

    def stop(source, directory, plan, n):
        if n == 91:
            raise OSError("test interruption")
        return simulate(source, directory, plan, n)

    monkeypatch.setattr(runner, "play", stop)
    assert runner.main(args) == 2
    assert len(games) == 90
    assert runner.main([*args, "--audit-only"]) == 1
    monkeypatch.setattr(runner, "play", simulate)
    assert runner.main([*args, "--through", "Medium", "--workers", "3"]) == 0
    assert len(games) == 100
    assert sum(r["result"] == "LOSS" for r in games.values()) == 20
    del games[make_plan(), 100]
    assert runner.main(args) == 2
    assert len(games) == 99


def test_only_one_writer(tmp_path):
    with runner._exclusive(tmp_path), pytest.raises(OSError):
        with runner._exclusive(tmp_path):
            pytest.fail("a writer already holds the trial")


def test_engine_error_with_orphan_replay_is_held(outcome):
    report = outcome[2]
    report.update(errors=1, completed_games=0, wins=0, status="failed")
    report["games"][0].update(result="error", won=False)
    with pytest.raises(ValueError):
        read(outcome)


def test_malformed_settings_do_not_count(outcome):
    outcome[2]["settings"]["train_mode"] = True
    with pytest.raises(ValueError):
        read(outcome)


def test_time_order_must_be_checked_when_resuming_a_later_stage(series, tmp_path):
    args, _, _ = series
    assert runner.main([*args, "--through", "MediumHard"]) == 0
    file = make_plan(2).folder(tmp_path) / "plan.json"
    config = json.loads(file.read_text(encoding="utf-8"))
    config["started_at"] = "2001-01-01T00:00:00+00:00"
    file.write_text(json.dumps(config), encoding="utf-8")
    assert runner.main([*args, "--audit-only", "--through", "MediumHard"]) == 2
    assert runner.main([*args, "--through", "Hard"]) == 2


def test_orphan_log_alone_blocks_reroll_of_a_recorded_defeat(outcome):
    plan, d, _, _ = outcome
    (d / "game_0001.SC2Replay").unlink()
    (d / "match.log").write_text("INFO: Result: LOSS\n", encoding="utf-8")
    with pytest.raises(ValueError):
        trial.read_match(plan, d.parent.parent, 1)


def test_other_terran_victory_cannot_replace_the_assigned_replay(outcome):
    outcome[3]["InitData"]["m_userInitialData"][0]["m_randomSeed"] = 10003
    with pytest.raises(ValueError, match="seed"):
        read(outcome)


@pytest.mark.parametrize(
    "player,field,value",
    [
        (1, "m_difficulty", 2),
        (1, "m_difficulty", 4),
        (1, "m_handicap", 75),
        (0, "m_handicap", 125),
        (1, "m_teamId", 0),
        (1, "m_aiBuild", 3),
        (1, "m_racePref", {"m_race": 2}),
        (1, "m_control", 2),
        (1, "m_userId", 1),
        (0, "m_userId", 1),
        (0, "m_control", 3),
    ],
)
def test_replay_lobby_checks_actual_opponent_and_settings(
    outcome, player, field, value
):
    outcome[3]["InitData"]["m_lobbyState"]["m_slots"][player][field] = value
    with pytest.raises(ValueError):
        read(outcome)


def test_missing_init_data_holds_a_report(outcome):
    del outcome[3]["InitData"]
    with pytest.raises(ValueError):
        read(outcome)


def test_protocol_support_for_tested_linux_build():
    assert callable(trial._decoder("Base75689"))


@pytest.mark.parametrize(
    "build", ["Base.../malformed", "Base0", "../../../foo", "Base75689.py"]
)
def test_rejects_unknown_builds(build):
    with pytest.raises(ValueError):
        trial._decoder(build)


def test_independent_series_cannot_reuse_a_seed_from_previous_attempts():
    assert "series" not in make_plan().as_dict()
    old_last = trial.Plan(8, 99, SHA).match(100)["random_seed"]
    fresh = trial.Plan(1, 0, SHA, series=2)
    assert old_last < fresh.match(1)["random_seed"] == 110000
    assert fresh.as_dict()["series"] == 2
    assert fresh.match(100)["race"] == make_plan().match(100)["race"]
    assert trial.Plan(8, 99, SHA, series=2).match(100)["random_seed"] == 189999


@pytest.mark.parametrize("value", [0, -1, True, 1.1, 21475])
def test_invalid_series_cannot_steal_or_overflow_seeds(value):
    with pytest.raises(ValueError):
        trial.Plan(1, 0, SHA, series=value)


def test_new_series_has_new_seeds_and_cannot_mix_with_first_series(series):
    args, games, _ = series
    fresh = [*args, "--through", "MediumHard", "--series", "2"]
    assert runner.main(fresh) == 0
    assert [g["random_seed"] for g in games.values()] == [
        *range(110000, 110100),
        *range(120000, 120100),
    ]
    assert runner.main([*fresh, "--audit-only"]) == 0
    assert runner.main([*args, "--audit-only", "--through", "Medium"]) == 2
    assert runner.main(args) == 2
    assert len(games) == 200


def test_retry_keeps_original_series_seed_range():
    plan = trial.Plan(1, 0, SHA, series=2)
    history = [(plan, {"status": "failed"})]
    retry = runner.resolve_plan(1, "b" * 40, True, history, series=2)
    assert retry.match(1)["random_seed"] == 110100


def test_dry_run_displays_new_series_schedule(capsys):
    assert runner.main(["--dry-run", "--series", "2"]) == 0
    lines = capsys.readouterr().out.strip().splitlines()
    assert lines[0] == "Medium 110000 110099"
    assert lines[-1] == "CheatInsane 180000 180099"


@pytest.mark.parametrize(
    "message",
    [
        "INFO: Result: LOSS",
        "INFO: Result: TIE",
        "INFO: Result: WIN",
        "sc2.main:_play_game:232 - Result for player 1 - Bot (Zerg): Defeat",
        "[GAME_RESULT] Saved structured result: Defeat",
    ],
)
def test_engine_error_after_game_end_cannot_reopen_the_slot(outcome, message):
    _, folder, report, _ = outcome
    (folder / trial.REPLAY).unlink()
    (folder / "match.log").write_text(
        f"{message}\nERROR: Match failed: replay not saved\n", encoding="utf-8"
    )
    report.update(errors=1, completed_games=0, wins=0, status="failed")
    report["games"][0].update(result="error", won=False)
    with pytest.raises(ValueError):
        read(outcome)


def test_failed_launch_is_retryable_when_log_has_no_result(outcome):
    _, folder, report, _ = outcome
    (folder / trial.REPLAY).unlink()
    (folder / "match.log").write_text(
        "ERROR: Match failed: connection lost during launch\n", encoding="utf-8"
    )
    report.update(errors=1, completed_games=0, wins=0, status="failed")
    report["games"][0].update(result="error", won=False)
    assert read(outcome) is None


INIT_LINE = "Client status changed to Status.init_game (was Status.launched)\n"
IN_GAME = "Client status changed to Status.in_game (was None)\n"


def startup_process(monkeypatch, folder):
    process = Mock(pid=121)
    process.poll.return_value = None
    slow = runner.subprocess.TimeoutExpired(["runner"], 120)
    process.wait.side_effect = [slow, slow, 1]
    engine = Mock()
    engine.exe.return_value = "/sc2/Versions/Base75689/SC2_x64"
    engine.ppid.return_value = process.pid
    parent = Mock()
    parent.children.return_value = [engine]
    monkeypatch.setattr("psutil.Process", lambda pid: parent)
    (folder / "match.log").write_text(INIT_LINE, encoding="utf-8")
    return process, engine, parent


def test_only_unstarted_engine_is_stopped_after_repeated_idle_checks(
    monkeypatch, tmp_path
):
    process, engine, _ = startup_process(monkeypatch, tmp_path)
    assert runner._wait_for_match(process, tmp_path)
    engine.terminate.assert_called_once_with()
    process.terminate.assert_not_called()
    assert sum(c.kwargs.get("timeout", 0) for c in process.wait.call_args_list) >= 240


@pytest.mark.parametrize(
    "case",
    ["unknown", "started", "other", "detached", "multiple", "result", "replay", "win"],
)
def test_long_match_or_uncertain_process_is_left_alone(monkeypatch, tmp_path, case):
    process, engine, parent = startup_process(monkeypatch, tmp_path)
    log = tmp_path / "match.log"
    if case == "unknown":
        log.write_text("Loading map\n")
    elif case == "started":
        log.write_text(INIT_LINE + IN_GAME)
    elif case == "other":
        engine.exe.return_value = "/usr/bin/python"
    elif case == "detached":
        engine.ppid.return_value = process.pid + 1
    elif case == "multiple":
        parent.children.return_value.append(Mock())
    elif case == "result":
        (tmp_path / "result.json").write_text("{}")
    elif case == "replay":
        (tmp_path / "game_0001.SC2Replay").touch()
    elif case == "win":
        log.write_text("INFO: Result: WIN\n" + INIT_LINE)
    process.wait.side_effect = lambda **kw: (timeout() if kw.get("timeout") else 0)
    assert not runner._wait_for_match(process, tmp_path)
    engine.terminate.assert_not_called()


def timeout():
    raise runner.subprocess.TimeoutExpired(["runner"], 120)


def test_joining_between_checks_disarms_the_startup_timeout(monkeypatch, tmp_path):
    process, engine, _ = startup_process(monkeypatch, tmp_path)

    def wait(**kwargs):
        if kwargs.get("timeout"):
            if process.wait.call_count == 2:
                (tmp_path / "match.log").write_text(INIT_LINE + IN_GAME)
            timeout()
        return 0

    process.wait.side_effect = wait
    assert not runner._wait_for_match(process, tmp_path)
    engine.terminate.assert_not_called()


def test_timed_out_start_preserves_history_and_retries_the_same_game(
    monkeypatch, outcome
):
    plan, _, report, _ = outcome
    directory = plan.folder(Path(outcome[1]).parents[1])
    calls = []

    def execute(command, target):
        calls.append((command, target))
        if len(calls) == 1:
            (target / "match.log").write_text(INIT_LINE)
            return True
        (target / "result.json").write_text(json.dumps(report))
        (target / "game_0001.SC2Replay").write_bytes(b"test fixture")
        return False

    monkeypatch.setattr(runner, "_execute_game", execute)
    row = runner.play(directory, directory, plan, 1)
    assert row["result"] == "WIN" and row["attempts"] == 2
    assert [p.name for cmd, p in calls] == ["run-01", "run-02"]
    assert calls[0][0][:-3] == calls[1][0][:-3]
    assert (calls[0][1] / "match.log").read_text() == INIT_LINE


@pytest.mark.parametrize("started,expected", [(False, 2), (True, 1)])
def test_startup_retry_is_bounded_and_never_replays_an_active_game(
    monkeypatch, tmp_path, started, expected
):
    def execute(command, target):
        (target / "match.log").write_text(INIT_LINE + (IN_GAME if started else ""))
        return True

    monkeypatch.setattr(runner, "_execute_game", execute)
    with pytest.raises(ValueError, match="No result"):
        runner.play(tmp_path, tmp_path, make_plan(), 1)
    assert len(trial.runs(tmp_path / "001")) == expected


@pytest.mark.parametrize("stopped", [False, True])
def test_existing_loss_is_kept_even_if_shutdown_was_slow(monkeypatch, outcome, stopped):
    plan, first, report, metadata = outcome
    directory = plan.folder(first.parents[1])
    report.update(wins=0, losses=1)
    report["games"][0].update(result="LOSS", won=False)
    metadata["Players"][0]["Result"] = "Loss"
    metadata["Players"][1]["Result"] = "Win"

    def execute(command, target):
        (target / "match.log").write_text(INIT_LINE + IN_GAME)
        (target / "result.json").write_text(json.dumps(report))
        (target / "game_0001.SC2Replay").write_bytes(b"test fixture")
        return stopped

    monkeypatch.setattr(runner, "_execute_game", execute)
    row = runner.play(directory, directory, plan, 1)
    assert row["result"] == "LOSS" and row["attempts"] == 1


def test_unrelated_engine_errors_are_not_auto_retried(monkeypatch, tmp_path):
    def execute(command, target):
        (target / "match.log").write_text(INIT_LINE + "Map failed to load\n")
        return False

    monkeypatch.setattr(runner, "_execute_game", execute)
    with pytest.raises(ValueError, match="No result"):
        runner.play(tmp_path, tmp_path, make_plan(), 1)
    assert len(trial.runs(tmp_path / "001")) == 1


SC2_API_ERROR = (
    "404, message='Invalid response status', url='ws://127.0.0.1:43483/sc2api'"
)


def api_failure(target, report, error=SC2_API_ERROR, prefix="", status=2):
    game = dict(report["games"][0], result="error", won=False, error=error)
    failed = dict(
        report,
        games=[game],
        status="failed",
        evidence="unvalidated",
        errors=1,
        completed_games=0,
        wins=0,
    )
    (target / "result.json").write_text(json.dumps(failed))
    (target / "match.log").write_text(f"{prefix}ERROR: Match failed: {error}\n")
    raise runner.subprocess.CalledProcessError(status, ["runner"])


def test_local_api_rejection_retries_same_slot_and_counts_the_loss(monkeypatch, outcome):
    plan, folder, report, metadata = outcome
    directory = plan.folder(folder.parents[1])
    calls = []

    def execute(command, target):
        calls.append((command, target))
        if len(calls) == 1:
            api_failure(target, report)
        report.update(wins=0, losses=1)
        report["games"][0].update(result="LOSS", won=False)
        metadata["Players"][0]["Result"] = "Loss"
        metadata["Players"][1]["Result"] = "Win"
        (target / "result.json").write_text(json.dumps(report))
        (target / trial.REPLAY).write_bytes(b"test fixture")
        return False

    monkeypatch.setattr(runner, "_execute_game", execute)
    row = runner.play(directory, directory, plan, 1)
    assert row["result"] == "LOSS" and row["attempts"] == 2
    assert row["random_seed"] == 10000
    assert [p.name for _, p in calls] == ["run-01", "run-02"]
    assert calls[0][0][:-3] == calls[1][0][:-3]
    assert trial.read_match(plan, directory, 1) == row
    assert SC2_API_ERROR in (calls[0][1] / "result.json").read_text()


@pytest.mark.parametrize(
    "prefix",
    [
        "Client status changed to Status.launched (was None)\n",
        "Creating new game\n",
        INIT_LINE,
        IN_GAME,
        "sc2.main:_play_game:225 - Player 1 - Bot (Zerg)\n",
        "on_start complete. Enemy race: None\n",
        "on_start: Initializing all managers...\n",
        "INFO: Result: LOSS\n",
    ],
)
def test_local_api_error_after_launch_stops_the_trial(monkeypatch, outcome, prefix):
    plan, folder, report, _ = outcome
    directory = plan.folder(folder.parents[1])

    def execute(command, target):
        api_failure(target, report, prefix=prefix)

    monkeypatch.setattr(runner, "_execute_game", execute)
    with pytest.raises(runner.subprocess.CalledProcessError):
        runner.play(directory, directory, plan, 1)
    assert len(trial.runs(directory / "001")) == 1


@pytest.mark.parametrize(
    "case",
    [
        "wrong_url",
        "wrong_host",
        "wrong_status",
        "no_report",
        "mismatched",
        "wrong_seed",
        "replay",
        "twice",
    ],
)
def test_local_api_retry_needs_matching_evidence_and_stops_at_two_attempts(
    monkeypatch, outcome, case
):
    plan, folder, report, _ = outcome
    directory = plan.folder(folder.parents[1])

    def execute(command, target):
        error = SC2_API_ERROR
        if case == "wrong_url":
            error = error.replace("/sc2api", "/map")
        if case == "wrong_host":
            error = error.replace("127.0.0.1", "example.invalid")
        if case == "wrong_seed":
            report["games"][0]["random_seed"] += 1
        if case == "replay":
            (target / "other.SC2Replay").touch()
        try:
            status = 1 if case == "wrong_status" else 2
            api_failure(target, report, error=error, status=status)
        finally:
            if case == "no_report":
                (target / "result.json").unlink()
            if case == "mismatched":
                (target / "match.log").write_text("ERROR: Match failed: map error\n")

    monkeypatch.setattr(runner, "_execute_game", execute)
    expected = (
        ValueError
        if case in {"wrong_seed", "twice"}
        else runner.subprocess.CalledProcessError
    )
    with pytest.raises(expected):
        runner.play(directory, directory, plan, 1)
    assert len(trial.runs(directory / "001")) == (2 if case == "twice" else 1)
