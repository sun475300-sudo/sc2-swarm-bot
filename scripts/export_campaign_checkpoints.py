"""검증을 마친 CheatInsane 구간만 공유용 JSON으로 내보낸다."""

import argparse
import json
import os
import re
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "wicked_zerg_challenger"))

import run_campaign as runner
from local_training.campaign_evidence import MAP, WINDOW, summary

PUBLIC_FIELDS = (
    "number race difficulty random_seed map opening game_time_limit result "
    "time_seconds started_at finished_at packages game_version replay_sha256 "
    "replay_result map_file game_seconds attempts source_commit source_dirty "
    "evidence map_sha256 engine_sha256 game_step train_mode realtime "
    "show_debug_overlay errors interrupted"
).split()


def _public_runtime(runtime):
    files = ("engine_sha256", "map_sha256")
    packages = runtime["packages"]
    if (
        not all(re.fullmatch("[a-f0-9]{64}", runtime[k]) for k in files)
        or not re.fullmatch(r"Base\d+", runtime["build"])
        or not re.fullmatch(
            rf"(?:[\w -]+/)*{re.escape(MAP)}\.SC2Map", runtime["map_file"]
        )
        or set(packages) != {"burnysc2", "s2clientprotocol", "numpy"}
        or not all(re.fullmatch(r"[\w.+-]+", value) for value in packages.values())
    ):
        raise ValueError("Unexpected runtime metadata")
    return {key: runtime[key] for key in (*files, "build", "map_file", "packages")}


def _share(row):
    if not re.fullmatch(r"\d+(?:\.\d+)+", row["game_version"]):
        raise ValueError("Unexpected game version")
    return {key: row[key] for key in PUBLIC_FIELDS}


def _write_once(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if runner._read(path) != data:
            raise ValueError(f"Published checkpoint changed at {path}")
        return
    # 서로 다른 원본 폴더에서 동시에 내보내도 먼저 게시한 파일을 교체하지 않는다.
    stream = NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False)
    try:
        with stream:
            json.dump(data, stream, indent=2, ensure_ascii=False)
            stream.write("\n")
        os.link(stream.name, path)
    finally:
        Path(stream.name).unlink(missing_ok=True)


def export(root, output, series):
    config = root / "campaign.json"
    if not config.is_file():
        raise ValueError("No campaign to export")
    with runner.trial._exclusive(root):
        plan, manifest = runner._pin(root, None, series, audit=True)
        rows, failures = runner._load(root, plan, manifest, audit=True)
        report = runner._publish(root, plan, rows, failures, audit=True)
        count = report["complete_windows"]
        if not count:
            raise ValueError("No complete checkpoint")
        common = {
            **plan.definition(),
            "evidence": "real_game",
            "record": "independent_checkpoint",
            "runtime": _public_runtime(manifest["runtime"]),
            "created_at": manifest["created_at"],
            "campaign_sha256": runner._digest(config),
        }
        for number in range(1, count + 1):
            end = number * WINDOW
            name = f"{number:03}.json"
            data = {
                **common,
                "window_number": number,
                "checkpoint_sha256": runner._digest(root / "checkpoints" / name),
                **summary(rows[:end]),
                "games": [_share(r) for r in rows[end - WINDOW : end]],
            }
            _write_once(output / f"s{series}" / name, data)
        return count


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--campaign-dir", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--series", type=int, default=1)
    args = parser.parse_args(argv)
    try:
        count = export(
            args.campaign_dir.resolve(), args.output_dir.resolve(), args.series
        )
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"Export stopped: {exc}", file=sys.stderr)
        return 2
    print(f"Verified {count} checkpoint(s), {count * WINDOW} games")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
