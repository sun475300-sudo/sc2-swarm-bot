"""중간 난이도부터 순서대로 실행하고 중단한 번호에서 재개한다."""

import argparse
import json
import os
import re
import subprocess
import sys
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

import psutil
from filelock import FileLock

from difficulty_progression import STAGES, WINDOW_SIZE
from local_training.trial_evidence import (
    MAX_SERIES,
    Plan,
    next_run,
    read_match,
    summarize,
)

DEFAULT_SOURCE = Path(__file__).resolve().parents[2]
RUNNER = Path("wicked_zerg_challenger/run_mass_test.py")
NUMBERS = range(1, WINDOW_SIZE + 1)
STARTUP_CHECK_SECONDS = 120
INIT_LINE = "Client status changed to Status.init_game (was Status.launched)"
LOCAL_API_404 = re.compile(
    r"404, message='Invalid response status', "
    r"url='ws://127\.0\.0\.1:[0-9]{1,5}/sc2api'"
)


def _now():
    return datetime.now(timezone.utc).isoformat()


def _save(path, data):
    temp = path.with_suffix(".tmp")
    temp.write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    temp.replace(path)


@contextmanager
def _exclusive(root):
    root.mkdir(parents=True, exist_ok=True)
    with FileLock(root / ".trial.lock", timeout=0):
        yield


def _source_commit(source):
    def git(*args):
        return subprocess.check_output(
            ["git", *args], cwd=source, text=True, timeout=15
        ).strip()

    if not (source / RUNNER).is_file() or git("status", "--porcelain"):
        raise ValueError("Use a clean checkout of the bot for --bot-root")
    return git("rev-parse", "HEAD")


def new_trial(root, plan):
    directory = plan.folder(root)
    directory.mkdir(parents=True)
    _save(directory / "plan.json", {**plan.as_dict(), "started_at": _now()})


def _read_plan(root, stage, attempt):
    path = Plan(stage, attempt, "0" * 40).folder(root) / "plan.json"
    config = json.loads(path.read_text(encoding="utf-8"))
    plan = Plan(stage, attempt, config["source_commit"], config.get("series", 1))
    datetime.fromisoformat(config.pop("started_at"))
    if config != plan.as_dict():
        raise ValueError(f"Changed trial definition at {path}")
    return plan


def _add_times(report, directory):
    config = json.loads((directory / "plan.json").read_text(encoding="utf-8"))
    start = datetime.fromisoformat(config["started_at"])
    games = report["games"]
    if start.tzinfo is None or any(
        datetime.fromisoformat(row.get("started_at", row["finished_at"])) < start
        for row in games
    ):
        raise ValueError(f"Game started before its trial at {directory}")
    report["started_at"] = start.isoformat()
    if games:
        end = max(datetime.fromisoformat(row["finished_at"]) for row in games)
        report["last_game_at"] = end.isoformat()
        report["elapsed_seconds"] = round((end - start).total_seconds(), 3)


def _load(root, plan):
    directory = plan.folder(root)
    valid = {f"{n:03}" for n in NUMBERS}
    if any(p.is_dir() and p.name not in valid for p in directory.iterdir()):
        raise ValueError(f"Unknown game directory in {directory}")
    rows = [read_match(plan, directory, n) for n in NUMBERS]
    report = summarize(plan, [row for row in rows if row is not None])
    _add_times(report, directory)
    saved = directory / "summary.json"
    if saved.is_file():
        last = json.loads(saved.read_text(encoding="utf-8"))
        # 이미 기록된 패배와 리플레이는 재개할 때 삭제·교체할 수 없다.
        if any(row not in report["games"] for row in last["games"]):
            raise ValueError(f"Prior evidence changed at {directory}")
    return report


def _history(root, stage):
    parent = Plan(stage, 0, "0" * 40).folder(root).parent
    attempts = sorted(p for p in parent.glob("*") if p.is_dir())
    previous = None
    for i, folder in enumerate(attempts):
        if folder.name != f"{i:02}" or previous and previous["status"] != "failed":
            raise ValueError(f"Invalid trial sequence in {parent}")
        plan = _read_plan(root, stage, i)
        report = _load(root, plan)
        if previous and (
            previous["source_commit"] == plan.source_commit
            or datetime.fromisoformat(report["started_at"])
            < datetime.fromisoformat(previous["last_game_at"])
        ):
            raise ValueError(f"Invalid retry at {folder}")
        yield plan, report
        previous = report


def resolve_plan(stage, sha, retry, history, series=1):
    if not history:
        return Plan(stage, 0, sha, series)
    plan, report = history[-1]
    if report["status"] == "pending" and sha != plan.source_commit:
        raise ValueError(f"Resume with --bot-root at {plan.source_commit}")
    if report["status"] == "failed" and retry:
        if sha == plan.source_commit:
            raise ValueError(
                "Fix the failed strategy before retrying with a new revision"
            )
        return Plan(stage, plan.attempt + 1, sha, plan.series)
    return plan


def _pre_game_log(target):
    log = target / "match.log"
    if not log.is_file() or log.stat().st_size > 65536:
        return None
    text = log.read_text(encoding="utf-8", errors="replace")
    if any(
        mark in text
        for mark in (
            "Status.in_game",
            "sc2.main:_play_game:",
            "on_start",
            "[BUILD_COMPLETE]",
            "Result for player",
            "Result:",
            "[GAME_RESULT]",
        )
    ):
        return None
    if any(p.suffix.lower() == ".sc2replay" for p in target.iterdir()):
        return None
    return text


def _startup_log(target):
    text = _pre_game_log(target)
    return text if text and INIT_LINE in text else None


def _local_api_rejected(target):
    text = _pre_game_log(target)
    if not text or "Status." in text or "Creating new game" in text:
        return False
    path = target / "result.json"
    if not path.is_file():
        return False
    report = json.loads(path.read_text(encoding="utf-8"))
    (game,) = report["games"]
    error = game.get("error")
    return (
        report["status"] == "failed"
        and game["result"] == "error"
        and isinstance(error, str)
        and LOCAL_API_404.fullmatch(error) is not None
        and f"ERROR: Match failed: {error}" in text.splitlines()
    )


def _stop_stalled_engine(process, target, prior):
    try:
        children = psutil.Process(process.pid).children()
        if len(children) != 1:
            return False
        engine = children[0]
        if (
            Path(engine.exe()).name.casefold() not in {"sc2_x64", "sc2_x64.exe"}
            or engine.ppid() != process.pid
            or process.poll() is not None
            or (target / "result.json").exists()
            or _startup_log(target) != prior
        ):
            return False
        engine.terminate()
        return True
    except psutil.Error:
        return False


def _wait_for_match(process, target):
    """실행 120초와 240초에 같은 초기화 메시지에서 멈춘 엔진만 종료한다."""
    try:
        process.wait(timeout=STARTUP_CHECK_SECONDS)
        return False
    except subprocess.TimeoutExpired:
        prior = _startup_log(target)

    stopped = False
    if prior and prior.rstrip().endswith(INIT_LINE):
        try:
            process.wait(timeout=STARTUP_CHECK_SECONDS)
            return False
        except subprocess.TimeoutExpired:
            stopped = _stop_stalled_engine(process, target, prior)
    process.wait()
    return stopped


def _execute_game(command, target):
    env = {**os.environ, "LOGURU_LEVEL": "INFO", "PYTHONDONTWRITEBYTECODE": "1"}
    with (target / "match.log").open("w", encoding="utf-8") as log:
        print(_now(), *command, file=log, flush=True)
        with subprocess.Popen(
            command, cwd=target, stdout=log, stderr=subprocess.STDOUT, env=env
        ) as process:
            stopped = _wait_for_match(process, target)
            if process.returncode and not stopped:
                raise subprocess.CalledProcessError(process.returncode, command)
    return stopped


def _game_command(source, game, target):
    return [
        sys.executable,
        str(source / RUNNER),
        "--opponent",
        game["race"],
        "--difficulty",
        game["difficulty"],
        "--opening",
        game["opening"],
        "--games",
        "1",
        "--seed",
        str(game["random_seed"]),
        "--maps",
        game["map"],
        "--max-game-time",
        str(game["game_time_limit"]),
        "--output",
        str(target / "result.json"),
        "--replay-dir",
        str(target),
    ]


def _run_and_check_retry(command, target):
    """경기가 시작되기 전 멈춤이나 로컬 연결 거부만 재시도 후보로 둔다."""
    try:
        return _execute_game(command, target) and bool(_startup_log(target))
    except subprocess.CalledProcessError as exc:
        if exc.returncode == 2 and _local_api_rejected(target):
            return True
        raise


def play(source, directory, plan, number):
    game = plan.match(number)
    for attempt in range(2):
        target = next_run(directory / f"{number:03}")
        target.mkdir(parents=True)
        retry = _run_and_check_retry(_game_command(source, game, target), target)
        row = read_match(plan, directory, number)
        if row is not None:
            return row
        if attempt or not retry:
            break
        print(_now(), "Retrying SC2 startup", game["random_seed"], flush=True)
    raise ValueError(f"No result at {target}")


def _show(report):
    print(
        _now(),
        report["difficulty"],
        report["attempt"],
        report["status"],
        f'{report["completed_games"]}/{WINDOW_SIZE}',
        f'{report["wins"]}W {report["losses"]}L {report["ties"]}T',
        f'need={report["needed_wins"]} retries={report["retries"]}',
        flush=True,
    )


def _run_missing(args, plan, report):
    directory = plan.folder(args.output_dir)
    rows = list(report["games"])
    completed = {r["number"] for r in rows}
    todo = iter(n for n in NUMBERS if n not in completed)
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        pending = set()
        while True:
            while len(pending) < args.workers and (n := next(todo, None)) is not None:
                pending.add(pool.submit(play, args.bot_root, directory, plan, n))
            if not pending:
                break
            done, pending = wait(pending, return_when=FIRST_COMPLETED)
            for future in done:
                row = future.result()
                rows.append(row)
                report = summarize(plan, rows)
                _add_times(report, directory)
                _save(directory / "summary.json", report)
                print(row["random_seed"], row["race"], row["result"], end=" ")
                _show(report)
    return _load(args.output_dir, plan)


def _check_order(history, previous, seen):
    for plan, report in history:
        if previous and datetime.fromisoformat(report["started_at"]) < previous:
            raise ValueError(
                f"{plan.difficulty} started before the previous stage finished"
            )
        hashes = {r["replay_sha256"] for r in report["games"]}
        if seen.intersection(hashes):
            raise ValueError(f"Reused replay in {plan.difficulty}")
        if report["status"] == "failed":
            seen.update(hashes)


def _stages(args, sha=None):
    root = args.output_dir
    previous = None
    seen = set()
    for stage, diff in enumerate(STAGES, 1):
        history = list(_history(root, stage))
        if any(plan.series != args.series for plan, _ in history):
            raise ValueError("Use a separate --output-dir for each series")
        _check_order(history, previous, seen)
        if args.audit_only:
            if not history:
                print(diff.name, "not started")
                return 1
            for _, report in history:
                _show(report)
        else:
            plan = resolve_plan(stage, sha, args.retry_failed, history, args.series)
            directory = plan.folder(root)
            if not directory.exists():
                new_trial(root, plan)
                report = _load(root, plan)
            else:
                report = history[-1][1]
            _show(report)
            if report["remaining_games"]:
                if _source_commit(args.bot_root) != plan.source_commit:
                    raise ValueError("Source changed before running this stage")
                report = _run_missing(args, plan, report)
                _check_order([(plan, report)], previous, seen)
            _save(directory / "summary.json", report)
        if not report["gate_passed"]:
            return 1
        seen.update(r["replay_sha256"] for r in report["games"])
        previous = datetime.fromisoformat(report["last_game_at"])
        if diff.name == args.through:
            return 0
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    flags = parser.add_mutually_exclusive_group()
    flags.add_argument("--dry-run", action="store_true")
    flags.add_argument("--audit-only", action="store_true")
    flags.add_argument("--retry-failed", action="store_true")
    parser.add_argument("--output-dir", type=Path, default=Path("test_results/trials"))
    parser.add_argument("--bot-root", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument(
        "--through", choices=[s.name for s in STAGES], default=STAGES[-1].name
    )
    parser.add_argument(
        "--series", type=int, default=1, help="독립된 시험 번호. 별도 결과 폴더 사용"
    )
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args(argv)
    if not 1 <= args.series <= MAX_SERIES:
        parser.error(f"--series must be between 1 and {MAX_SERIES}")
    if args.workers < 1:
        parser.error("--workers must be positive")
    args.output_dir = args.output_dir.resolve()
    args.bot_root = args.bot_root.resolve()
    if args.dry_run:
        for stage, diff in enumerate(STAGES, 1):
            plan = Plan(stage, 0, "0" * 40, args.series)
            print(
                diff.name,
                plan.match(1)["random_seed"],
                plan.match(WINDOW_SIZE)["random_seed"],
            )
            if diff.name == args.through:
                break
        return 0
    try:
        if args.audit_only:
            return _stages(args)
        sha = _source_commit(args.bot_root)
        with _exclusive(args.output_dir):
            return _stages(args, sha)
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        subprocess.SubprocessError,
    ) as exc:
        print(f"Trial on hold: {exc}", file=sys.stderr)
        return 2
