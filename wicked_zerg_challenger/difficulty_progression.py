# -*- coding: utf-8 -*-
"""내장 AI의 난이도별 최근 100경기와 누적 기록을 분리한다."""

import json
import logging
from pathlib import Path
from typing import Dict, Optional

from sc2.data import Difficulty, Race

logger = logging.getLogger("DifficultyProgression")


WINDOW_SIZE = 100
REQUIRED_WINS = 80
STAGES = (
    Difficulty.Medium,
    Difficulty.MediumHard,
    Difficulty.Hard,
    Difficulty.Harder,
    Difficulty.VeryHard,
    Difficulty.CheatVision,
    Difficulty.CheatMoney,
    Difficulty.CheatInsane,
)


def passes_stage(wins: int, completed: int) -> bool:
    return completed == WINDOW_SIZE and REQUIRED_WINS <= wins <= completed


def _qualified(stats: Dict) -> bool:
    # 과거 누적 승패에는 경기 순서가 없어 최근 100전의 근거로 쓸 수 없다.
    recent = stats.get("recent", "")
    return (
        isinstance(recent, str)
        and set(recent) <= {"W", "L", "T"}
        and passes_stage(recent.count("W"), len(recent))
    )


class DifficultyProgression:
    """맵과 상대 종족별로 다음 내장 AI 난이도를 추천한다."""

    # 난이도 순서
    DIFFICULTY_LADDER = [Difficulty.VeryEasy, Difficulty.Easy, *STAGES]

    def __init__(
        self, data_file: str = "local_training/data/difficulty_progression.json"
    ):
        self.data_file = Path(data_file)
        self.stats: Dict = {}  # {map_name: {race: {difficulty: {wins, losses}}}}
        self.win_rate_threshold = REQUIRED_WINS / WINDOW_SIZE
        self.min_games_for_progression = WINDOW_SIZE

        self._load_stats()

    def _load_stats(self) -> None:
        """통계 데이터 로드"""
        if self.data_file.exists():
            try:
                with open(self.data_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    # Convert string keys back to enums
                    self.stats = self._deserialize_stats(data)
                    logger.info(f"Loaded progression data: {len(self.stats)} maps")
            except Exception as e:
                logger.info(f"Error loading stats: {e}")
                self.stats = {}
        else:
            self.stats = {}
            logger.info(f"No existing progression data, starting fresh")

    def _save_stats(self) -> None:
        """통계 데이터 저장"""
        try:
            self.data_file.parent.mkdir(parents=True, exist_ok=True)
            # Convert enums to strings for JSON
            serialized = self._serialize_stats(self.stats)
            with open(self.data_file, "w", encoding="utf-8") as f:
                json.dump(serialized, f, indent=2, ensure_ascii=False)
            logger.info(f"Saved progression data")
        except Exception as e:
            logger.info(f"Error saving stats: {e}")

    def _serialize_stats(self, stats: Dict) -> Dict:
        """Enum을 문자열로 변환"""
        serialized = {}
        for map_name, map_data in stats.items():
            serialized[map_name] = {}
            for race, race_data in map_data.items():
                race_str = race.name if isinstance(race, Race) else str(race)
                serialized[map_name][race_str] = {}
                for diff, diff_data in race_data.items():
                    diff_str = diff.name if isinstance(diff, Difficulty) else str(diff)
                    serialized[map_name][race_str][diff_str] = diff_data
        return serialized

    def _deserialize_stats(self, serialized: Dict) -> Dict:
        """문자열을 Enum으로 변환"""
        stats = {}
        for map_name, map_data in serialized.items():
            stats[map_name] = {}
            for race_str, race_data in map_data.items():
                try:
                    race = Race[race_str]
                except (KeyError, AttributeError):
                    continue
                stats[map_name][race] = {}
                for diff_str, diff_data in race_data.items():
                    try:
                        diff = Difficulty[diff_str]
                    except (KeyError, AttributeError):
                        continue
                    stats[map_name][race][diff] = diff_data
        return stats

    def record_game(
        self,
        map_name: str,
        opponent_race: Race,
        difficulty: Difficulty,
        won: bool,
        *,
        tied: bool = False,
    ) -> None:
        """완료된 경기만 기록하고 무승부도 승률 분모에 반영한다."""
        if not isinstance(won, bool) or not isinstance(tied, bool) or (won and tied):
            raise ValueError("Expected one completed game outcome")
        by_race = self.stats.setdefault(map_name, {}).setdefault(opponent_race, {})
        stats = by_race.setdefault(difficulty, {"wins": 0, "losses": 0})
        key, outcome = ("wins", "W") if won else ("losses", "L")
        if tied:
            key, outcome = "ties", "T"
        stats[key] = stats.get(key, 0) + 1
        was_qualified = _qualified(stats)
        stats["recent"] = (stats.get("recent", "") + outcome)[-WINDOW_SIZE:]
        self._save_stats()
        if not was_qualified and _qualified(stats) and difficulty in STAGES:
            logger.info(
                "Stage passed on %s vs %s at %s with %s/%s wins",
                map_name,
                opponent_race.name,
                difficulty.name,
                stats["recent"].count("W"),
                WINDOW_SIZE,
            )

    def _get_next_difficulty(self, current: Difficulty) -> Optional[Difficulty]:
        """다음 난이도 반환"""
        try:
            current_index = self.DIFFICULTY_LADDER.index(current)
            if current_index < len(self.DIFFICULTY_LADDER) - 1:
                return self.DIFFICULTY_LADDER[current_index + 1]
        except ValueError:
            pass
        return None

    def _first_pending(self, map_name: str, opponent_race: Race) -> Optional[Difficulty]:
        records = self.stats.get(map_name, {}).get(opponent_race, {})
        return next(
            (level for level in STAGES if not _qualified(records.get(level, {}))),
            None,
        )

    def get_recommended_difficulty(
        self, map_name: str, opponent_race: Race
    ) -> Difficulty:
        """항상 중간 난이도부터 검사하고 통과하지 않은 첫 단계를 선택한다."""
        return self._first_pending(map_name, opponent_race) or STAGES[-1]

    def is_complete(self, map_name: str, opponent_race: Race) -> bool:
        return self._first_pending(map_name, opponent_race) is None

    def _get_previous_difficulty(self, current: Difficulty) -> Optional[Difficulty]:
        """이전 난이도 반환"""
        try:
            current_index = self.DIFFICULTY_LADDER.index(current)
            if current_index > 0:
                return self.DIFFICULTY_LADDER[current_index - 1]
        except ValueError:
            pass
        return None

    def get_stats_summary(self, map_name: str, opponent_race: Race) -> str:
        """통계 요약"""
        if map_name not in self.stats:
            return f"No stats for {map_name}"

        if opponent_race not in self.stats[map_name]:
            return f"No stats for {opponent_race.name} on {map_name}"

        race_stats = self.stats[map_name][opponent_race]

        lines = []
        lines.append(f"\n{'='*70}")
        lines.append(f"Progression Stats: {map_name} vs {opponent_race.name}")
        lines.append(f"{'='*70}")

        for diff in self.DIFFICULTY_LADDER:
            if diff in race_stats:
                stats = race_stats[diff]
                wins = stats["wins"]
                losses = stats["losses"]
                ties = stats.get("ties", 0)
                total = wins + losses + ties
                win_rate = (wins / total * 100) if total > 0 else 0
                recent = stats.get("recent", "")
                status = "[OK]" if _qualified(stats) else "[~]"
                lines.append(
                    f"  {status} {diff.name:15s}: {wins:3d}W / {losses:3d}L / {ties:3d}T "
                    f"= {win_rate:5.1f}% ({total} games), "
                    f"recent {recent.count('W')}/{len(recent)} wins"
                )

        lines.append(f"{'='*70}\n")
        return "\n".join(lines)
