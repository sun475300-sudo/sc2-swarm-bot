"""공식 100경기 편성표와 결과·리플레이 검증."""

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import mpyq
import s2protocol
from sc2.data import Difficulty
from difficulty_progression import REQUIRED_WINS, STAGES, WINDOW_SIZE, passes_stage
from run_mass_test import _counts

RACES = {"Terran": "Terr", "Zerg": "Zerg", "Protoss": "Prot"}
LOBBY_RACES = {"Terran": 0, "Zerg": 1, "Protoss": 2}
MAP = "AbyssalReefLE"
OPENING = "pool-pressure"
TIME_LIMIT = 1800
SEED_STRIDE = 10000
SERIES_STRIDE = 100000
MAX_SERIES = (2**31 - 1) // SERIES_STRIDE
REPLAY = "game_0001.SC2Replay"


@dataclass(frozen=True)
class Plan:
    stage: int
    attempt: int
    source_commit: str
    series: int = 1

    def __post_init__(self):
        if type(self.series) is not int or not 1 <= self.series <= MAX_SERIES:
            raise ValueError("Series outside the supported seed range")
        if not 1 <= self.stage <= len(STAGES):
            raise ValueError("Unknown stage")
        if not 0 <= self.attempt < SEED_STRIDE // WINDOW_SIZE:
            raise ValueError("Attempt outside its stage's seed range")
        if not re.fullmatch("[0-9a-f]{40}", self.source_commit):
            raise ValueError("Expected a full Git revision")

    @property
    def difficulty(self):
        return STAGES[self.stage - 1].name

    def folder(self, root):
        return root / f"{self.stage:02}-{self.difficulty}" / f"{self.attempt:02}"

    def as_dict(self):
        config = dict(
            stage=self.stage,
            difficulty=self.difficulty,
            attempt=self.attempt,
            source_commit=self.source_commit,
            map=MAP,
            opening=OPENING,
            game_step=12,
            max_game_time=TIME_LIMIT,
        )

        # 최초 시험의 plan.json과 중단 전 증거 형식을 보존한다.
        if self.series != 1:
            config["series"] = self.series
        return config

    def match(self, number):
        if type(number) is not int or not 1 <= number <= WINDOW_SIZE:
            raise ValueError("Invalid game number")
        return dict(
            map=MAP,
            race=tuple(RACES)[(self.stage + number - 2) % len(RACES)],
            difficulty=self.difficulty,
            opening=OPENING,
            game_time_limit=TIME_LIMIT,
            random_seed=(self.series - 1) * SERIES_STRIDE
            + self.stage * SEED_STRIDE
            + self.attempt * WINDOW_SIZE
            + number
            - 1,
        )

    def settings(self, number):
        return match_settings(self.match(number))


def match_settings(game):
    return dict(
        opponent=game["race"],
        opening=game["opening"],
        difficulty=game["difficulty"],
        maps=[game["map"]],
        games_per_matchup=1,
        initial_random_seed=game["random_seed"],
        max_game_time_seconds=game["game_time_limit"],
        train_mode=False,
    )


@lru_cache(maxsize=4)
def _protocol(build):
    # s2protocol.versions는 Python 3.12에서 제거된 imp를 사용한다.
    # 설치된 패키지의 숫자 빌드에 해당하는 디코더만 직접 불러온다.
    match = re.fullmatch(r"Base([0-9]{5,8})", build)
    if not match:
        raise ValueError("Invalid SC2 base build")
    name = "protocol" + match[1]
    path = Path(s2protocol.__file__).parent / "versions" / (name + ".py")
    if not path.is_file():
        raise ValueError(f"Unsupported SC2 base build {build}")
    spec = spec_from_file_location(name, path)
    decoder = module_from_spec(spec)
    spec.loader.exec_module(decoder)
    return decoder


def _decoder(build):
    return _protocol(build).decode_replay_initdata


def replay_metadata(path):
    try:
        with path.open("rb") as stream:
            archive = mpyq.MPQArchive(stream)
            metadata = json.loads(archive.read_file("replay.gamemetadata.json"))
            decode = _decoder(metadata["BaseBuild"])
            metadata["InitData"] = decode(archive.read_file("replay.initData"))[
                "m_syncLobbyState"
            ]
            header = archive.header["user_data_header"]["content"]
            metadata["ElapsedGameLoops"] = _protocol(
                metadata["BaseBuild"]
            ).decode_replay_header(header)["m_elapsedGameLoops"]
            return metadata
    except Exception as exc:
        raise ValueError(f"Unreadable SC2 replay at {path}: {exc}") from exc


def _verify_lobby(path, game, data):
    try:
        seed = data["m_userInitialData"][0]["m_randomSeed"]
        bot, cpu = data["m_lobbyState"]["m_slots"][:2]
        valid = (
            bot["m_userId"] == 0
            and bot["m_control"] == 2
            and cpu["m_userId"] is None
            and cpu["m_control"] == 3
            and bot["m_teamId"] != cpu["m_teamId"]
            and bot["m_handicap"] == cpu["m_handicap"] == 100
            and bot["m_racePref"]["m_race"] == LOBBY_RACES["Zerg"]
            and cpu["m_racePref"]["m_race"] == LOBBY_RACES[game["race"]]
            and cpu["m_difficulty"] == Difficulty[game["difficulty"]].value
            and cpu["m_aiBuild"] == 1
        )
    except (KeyError, TypeError, IndexError, ValueError) as exc:
        raise ValueError(f"Missing lobby settings at {path}") from exc
    if seed != game["random_seed"]:
        raise ValueError(f"Wrong replay seed at {path}")
    if not valid:
        raise ValueError(f"Wrong lobby settings at {path}")


def logged_result(log, result):
    # 항복과 시간 제한은 결과 확정 직전에 리플레이가 저장될 수 있다.
    expected = {"WIN": "Victory", "LOSS": "Defeat", "TIE": "Tie"}.get(result)
    if not expected or not log.is_file():
        return False
    messages = re.findall(
        r"sc2\.main:_play_game:\d+ - Result for player 1 - [^\n]+: (\w+)",
        log.read_text(encoding="utf-8", errors="replace"),
    )
    return messages == [expected]


def _replay_info(path, game, metadata):
    _verify_lobby(path, game, metadata.get("InitData"))
    players = metadata.get("Players", [])
    if Path(metadata.get("MapName", "")).name != MAP + ".SC2Map" or [
        p.get("AssignedRace") for p in players
    ] != ["Zerg", RACES[game["race"]]]:
        raise ValueError(f"Wrong map or races in {path}")
    result = game["result"]
    actual = tuple(p["Result"] for p in players)
    expected = {"WIN": ("Win", "Loss"), "LOSS": ("Loss", "Win"), "TIE": ("Tie", "Tie")}[
        result
    ]
    if actual != expected and not (
        actual == ("Undecided", "Undecided")
        and result in {"LOSS", "TIE"}
        and logged_result(path.with_name("match.log"), result)
    ):
        raise ValueError(f"Outcome disagrees with replay at {path}")
    return dict(
        game_version=metadata["GameVersion"],
        replay_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        replay_result=actual[0],
    )


def _verify_game(plan, number, game, report):
    expected = plan.match(number)
    if (
        report["source_commit"] != plan.source_commit
        or report["source_dirty"] is not False
        or report["settings"] != plan.settings(number)
        or any(game.get(k) != v for k, v in expected.items())
    ):
        raise ValueError(f"Source or game settings changed in game {number}")
    if game["result"] not in ("WIN", "LOSS", "TIE", "error") or game["won"] is not (
        game["result"] == "WIN"
    ):
        raise ValueError(f"Inconsistent outcome in game {number}")
    counts = _counts([game])
    if report["total_games"] != 1 or any(
        report[k] != v for k, v in counts.items() if k != "win_rate"
    ):
        raise ValueError(f"Inconsistent totals in game {number}")


def _check_retryable(folder):
    """결과 보고 전에 저장이 실패해도 종료된 경기를 다시 뽑지 않는다."""
    log = folder / "match.log"
    if (folder / REPLAY).exists() or (
        log.exists()
        and re.search(
            r"Result for player 1 - |Result: (WIN|LOSS|TIE)\b|\[GAME_RESULT\] Saved structured result:",
            log.read_text(encoding="utf-8", errors="replace"),
        )
    ):
        raise ValueError(f"Game ended without a verified outcome at {folder}")


def _read_run(plan, number, folder, *, details=False):
    report_file = folder / "result.json"
    replay = folder / REPLAY
    if not report_file.is_file():
        _check_retryable(folder)
        return None
    report = json.loads(report_file.read_text(encoding="utf-8"))
    (game,) = report["games"]
    _verify_game(plan, number, game, report)
    if game["result"] == "error" and report["status"] == "failed":
        _check_retryable(folder)
        return None
    if (
        report["evidence"] != "real_game"
        or report["status"] != "passed"
        or not replay.is_file()
        or Path(game["replay_path"]).name != REPLAY
    ):
        raise ValueError(f"Incomplete evidence at {folder}")
    metadata = replay_metadata(replay)
    info = _replay_info(replay, game, metadata)
    if details:
        info["map_file"] = metadata["MapName"].replace("\\", "/")
        info["game_seconds"] = round(metadata["ElapsedGameLoops"] / 22.4, 3)
    return {
        "number": number,
        **plan.match(number),
        "result": game["result"],
        "time_seconds": game["time_seconds"],
        "started_at": report.get("timestamp", report["finished_at"]),
        "finished_at": report["finished_at"],
        "packages": report["packages"],
        **info,
    }


def runs(folder):
    found = sorted(folder.glob("run-*"), key=lambda p: int(p.name[4:]))
    if any(d.name != f"run-{n:02}" or not d.is_dir() for n, d in enumerate(found, 1)):
        raise ValueError(f"Broken retry history at {folder}")
    return found


def next_run(folder):
    return folder / f"run-{len(runs(folder))+1:02}"


def read_match(plan, directory, number, *, details=False):
    history = runs(directory / f"{number:03}")
    for i, folder in enumerate(history, 1):
        row = _read_run(plan, number, folder, details=details)
        if row is not None:
            if i != len(history):
                raise ValueError(f"Completed game {number} was retried")
            return {**row, "attempts": i}
    return None


def _check_rows(plan, rows):
    numbers = set()
    hashes = set()
    for row in rows:
        n = row["number"]
        digest = row["replay_sha256"]
        if n in numbers or digest in hashes or not re.fullmatch("[0-9a-f]{64}", digest):
            raise ValueError(f"Duplicate or invalid evidence at game {n}")
        if any(row[k] != v for k, v in plan.match(n).items()) or row["result"] not in (
            "WIN",
            "LOSS",
            "TIE",
        ):
            raise ValueError(f"Unexpected game at slot {n}")
        if any(row[k] != rows[0][k] for k in ("game_version", "packages")):
            raise ValueError(f"Runtime changed during game {n}")
        start = datetime.fromisoformat(row.get("started_at", row["finished_at"]))
        end = datetime.fromisoformat(row["finished_at"])
        if start.tzinfo is None or end.tzinfo is None or start > end:
            raise ValueError(f"Invalid game time at {n}")
        numbers.add(n)
        hashes.add(digest)


def summarize(plan, rows):
    rows = sorted(rows, key=lambda row: row["number"])
    _check_rows(plan, rows)
    counts = _counts(rows)
    passed = passes_stage(counts["wins"], len(rows))
    status = (
        "pending" if len(rows) < WINDOW_SIZE else ("passed" if passed else "failed")
    )
    return {
        **plan.as_dict(),
        **counts,
        "status": status,
        "gate_passed": passed,
        "remaining_games": WINDOW_SIZE - len(rows),
        "needed_wins": max(0, REQUIRED_WINS - counts["wins"]),
        "retries": sum(r["attempts"] - 1 for r in rows),
        "by_race": {
            race: _counts([r for r in rows if r["race"] == race]) for race in RACES
        },
        "games": rows,
    }
