"""Run one bounded batch of the independent 10,000-game CheatInsane campaign."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from collections import Counter
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from datetime import datetime
from importlib.metadata import version
from pathlib import Path

import psutil

from local_training import difficulty_trial as trial
from local_training.campaign_evidence import (
    Campaign,
    MAP,
    TOTAL,
    WINDOW,
    read_slot,
    summary,
    validate,
)
from local_training.trial_evidence import next_run

GIB = 1024**3


def _read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _runtime():
    from sc2 import maps
    from sc2.paths import Paths

    engine = Path(Paths.EXECUTABLE)
    game_map = maps.get(MAP)
    return dict(
        build=engine.parent.name,
        engine_sha256=_digest(engine),
        map_file=game_map.relative_path.as_posix(),
        map_sha256=_digest(game_map.path),
        packages={k: version(k) for k in ("burnysc2", "s2clientprotocol", "numpy")},
    )


def _resources(root, workers):
    # Linux 엔진의 프로세스 이름은 Main_Thread로 바뀔 수 있다.
    names = {"sc2_x64", "sc2_x64.exe", "sc2"}
    for process in psutil.process_iter(["name", "exe"]):
        if any(
            Path(value).name.lower() in names
            for value in process.info.values()
            if value
        ):
            raise ValueError("Another SC2 process is running")
    _check_space(root)
    cpus = os.cpu_count() or 1
    available = psutil.virtual_memory().available
    cgroup = Path("/sys/fs/cgroup")
    if (cgroup / "cpu.max").is_file():
        quota, period = (cgroup / "cpu.max").read_text().split()
        if quota != "max":
            cpus = min(cpus, max(1, int(quota) // int(period)))
    if (cgroup / "memory.max").is_file():
        limit = (cgroup / "memory.max").read_text().strip()
        if limit != "max":
            available = min(
                available, int(limit) - int((cgroup / "memory.current").read_text())
            )
    if workers > cpus or available < (workers + 1) * GIB:
        raise ValueError("Insufficient CPU or available memory for this batch")


def _check_space(root):
    if shutil.disk_usage(root).free < GIB:
        raise ValueError("Less than 1 GiB free for campaign evidence")


def _pin(root, bot_root, series, audit):
    path = root / "campaign.json"
    if audit:
        manifest = _read(path)
        plan = Campaign(manifest["source_commit"], series)
    else:
        plan = Campaign(trial._source_commit(bot_root), series)
        runtime = _runtime()
        if not path.exists():
            if any(p.name != ".trial.lock" for p in root.iterdir()):
                raise ValueError("Refusing to reuse an unrelated output directory")
            trial._save(
                path,
                {**plan.definition(), "runtime": runtime, "created_at": trial._now()},
            )
        manifest = _read(path)
        if manifest["runtime"] != runtime:
            raise ValueError(
                "Runtime changed. Use the original engine, map and packages"
            )
    if manifest != {
        **plan.definition(),
        "runtime": manifest["runtime"],
        "created_at": manifest["created_at"],
    }:
        raise ValueError(
            "Campaign settings changed. Use the pinned version or a new directory"
        )
    return plan, manifest


def next_slots(rows, size):
    complete = {r["number"] for r in rows}
    end = min((len(complete) // WINDOW + 1) * WINDOW, TOTAL)
    return [n for n in range(1, end + 1) if n not in complete][:size]


def _seal(path, value, audit):
    if path.exists():
        if _read(path) != value:
            raise ValueError(f"Prior evidence changed at {path}")
    elif audit:
        raise ValueError(f"Unsealed evidence at {path}. Resume to verify it")
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        trial._save(path, value)


def _folders(root):
    for folder in (root / "games").glob("*"):
        n = int(folder.name)
        if not folder.is_dir() or folder.name != f"{n:03}" or not 1 <= n <= TOTAL:
            raise ValueError(f"Unknown game slot at {folder}")
        yield n, folder


def _check_runtime(row, manifest):
    runtime = manifest["runtime"]
    if (
        row["packages"] != runtime["packages"]
        or row["map_file"] != runtime["map_file"]
        or not 0 < row["game_seconds"] <= row["game_time_limit"] + 2
        or "Base" + row["game_version"].split(".")[-1] != runtime["build"]
        or datetime.fromisoformat(row["started_at"])
        < datetime.fromisoformat(manifest["created_at"])
    ):
        raise ValueError(f'Runtime or start time changed at {row["number"]}')


def _load(root, plan, manifest, audit=False):
    rows, failures, sealed = [], Counter(), []
    folders = sorted(_folders(root))
    for number, folder in folders:
        row, counts = read_slot(plan, root, number)
        race = plan.match(number)["race"]
        for kind, value in counts.items():
            failures[race, kind] += value
        path = folder / "verified.json"
        if row:
            _check_runtime(row, manifest)
            rows.append(row)
            sealed.append((path, row))
        elif path.exists():
            raise ValueError(f"Missing evidence at {folder}")

    validate(plan, rows)
    if folders and folders[-1][0] > (len(rows) // WINDOW + 1) * WINDOW:
        raise ValueError("Unfinished earlier checkpoint")
    progress = root / "summary.json"
    if progress.exists():
        last = _read(progress)
        current = {str(r["number"]): r["replay_sha256"] for r in rows}
        if (
            len(rows) < last["completed_games"]
            or not last["current_window"].items() <= current.items()
        ):
            raise ValueError("Previously completed evidence is missing")
    for path, row in sealed:
        _seal(path, row, audit)
    return rows, failures


def _publish(root, plan, rows, failures, audit=False):
    rows = sorted(rows, key=lambda r: r["number"])
    count = len(rows) // WINDOW
    windows = root / "checkpoints"
    expected = {f"{k:03}.json" for k in range(1, count + 1)}
    if any(path.name not in expected for path in windows.glob("*.json")):
        raise ValueError("Unexpected checkpoint or missing records")
    for i in range(count):
        group = rows[i * WINDOW : (i + 1) * WINDOW]
        details = summary(group)
        for key in ("remaining_games", "complete_windows", "milestones"):
            del details[key]
        _seal(
            windows / f"{i + 1:03}.json",
            {
                "window": i + 1,
                "source_commit": plan.source_commit,
                **details,
                "games": group,
            },
            audit,
        )
    report = {
        **plan.definition(),
        **summary(rows, failures),
        "current_window": {
            str(r["number"]): r["replay_sha256"] for r in rows[count * WINDOW :]
        },
    }
    if audit:
        _seal(root / "summary.json", report, True)
    else:
        trial._save(root / "summary.json", report)
    return report


def _play(root, source, plan, number):
    if trial._source_commit(source) != plan.source_commit:
        raise ValueError("Bot revision changed during batch")
    _check_space(root)
    folder = root / "games" / f"{number:03}"
    target = next_run(folder)
    target.mkdir(parents=True)
    command = trial._game_command(source, plan.match(number), target)
    try:
        trial._execute_game(command, target)
    except subprocess.CalledProcessError:
        # 다음 실행에서 같은 번호만 재개한다. 종료 결과가 있으면 반드시 검증한다.
        row, _ = read_slot(plan, root, number)
        if row is not None:
            raise
        return None
    row, _ = read_slot(plan, root, number)
    return row


def _batch(args, plan, manifest, rows):
    root = args.output_dir
    slots = iter(next_slots(rows, args.batch_size))
    deadline = time.monotonic() + 60 * args.max_minutes
    pending = set()
    failed = False
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        while True:
            while (
                not failed
                and len(pending) < args.workers
                and time.monotonic() < deadline
            ):
                number = next(slots, None)
                if number is None:
                    break
                pending.add(pool.submit(_play, root, args.bot_root, plan, number))
            if not pending:
                return failed
            done, pending = wait(pending, return_when=FIRST_COMPLETED)
            for task in done:
                row = task.result()
                if row is None:
                    failed = True
                    continue
                _check_runtime(row, manifest)
                validate(plan, [*rows, row])
                n = row["number"]
                _seal(root / "games" / f"{n:03}" / "verified.json", row, False)
                rows.append(row)
                print(
                    f'{len(rows)}/{TOTAL} #{n} {row["random_seed"]} {row["race"]} {row["result"]}',
                    flush=True,
                )


def projection(root, report):
    """경계까지 모두 검증된 경우에만 현재 처리량과 보관 용량을 외삽한다."""
    n = report["completed_games"]
    if not n or n % WINDOW:
        return None
    size = sum(f.stat().st_size for f in (root / "games").rglob("*") if f.is_file())
    return dict(
        active_seconds_per_100=round(report["active_seconds"] * WINDOW / n, 3),
        forecast_active_hours=round(report["active_seconds"] * TOTAL / n / 3600, 3),
        forecast_serial_hours=round(report["match_seconds"] * TOTAL / n / 3600, 3),
        game_bytes=size,
        forecast_game_bytes=round(size * TOTAL / n),
    )


def _run(args):
    root = args.output_dir
    if args.audit_only and not (root / "campaign.json").exists():
        raise ValueError("No campaign to audit")
    with trial._exclusive(root):
        if not args.audit_only:
            _resources(root, args.workers)
        plan, manifest = _pin(root, args.bot_root, args.series, args.audit_only)
        rows, failures = _load(root, plan, manifest, args.audit_only)
        failed = False
        if not args.audit_only and len(rows) < TOTAL:
            _publish(root, plan, rows, failures)
            failed = _batch(args, plan, manifest, rows)
            rows, failures = _load(root, plan, manifest)
        report = _publish(root, plan, rows, failures, args.audit_only)
        report["projection"] = projection(root, report)
        print(json.dumps({k: v for k, v in report.items() if k != "current_window"}))
        return 2 if failed else 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--dry-run", action="store_true")
    modes.add_argument("--audit-only", action="store_true")
    parser.add_argument("--series", type=int, default=1)
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--bot-root", type=Path, default=trial.DEFAULT_SOURCE)
    parser.add_argument("--workers", type=int, choices=range(1, 5), default=1)
    parser.add_argument(
        "--batch-size",
        type=int,
        default=1,
        help="1 to 100, stops at the next checkpoint",
    )
    parser.add_argument(
        "--max-minutes",
        type=int,
        default=90,
        help="Stop starting matches after this many minutes",
    )
    args = parser.parse_args(argv)
    if not 1 <= args.batch_size <= WINDOW or args.max_minutes < 1:
        parser.error("Expected a batch size of 1 to 100 and a positive time budget")
    if not args.dry_run and args.output_dir is None:
        parser.error("--output-dir is required")
    try:
        if args.dry_run:
            plan = Campaign("0" * 40, args.series)
            counts = Counter(plan.match(n)["race"] for n in range(1, TOTAL + 1))
            print(
                json.dumps(
                    {"dry_run": True, "by_race": dict(counts), **plan.definition()}
                )
            )
            return 0
        args.bot_root = args.bot_root.resolve()
        args.output_dir = args.output_dir.resolve()
        return _run(args)
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        subprocess.SubprocessError,
    ) as exc:
        print(f"Campaign on hold: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
