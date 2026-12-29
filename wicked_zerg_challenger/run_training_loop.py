#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
내장 AI 난이도별 100경기 승률 검증
"""

import logging
import os
import sys

os.environ.setdefault("PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION", "python")

from sc2 import maps
from sc2.data import Race, Result
from sc2.main import run_game
from sc2.player import Bot, Computer
from wicked_zerg_bot_pro_impl import WickedZergBotProImpl as WickedZergBotPro

logger = logging.getLogger("RunTrainingLoop")


def _ensure_sc2_path():
    """Set SC2PATH environment variable."""
    if sys.platform != "win32":
        return

    if "SC2PATH" in os.environ:
        sc2_path = os.environ["SC2PATH"]
        versions_dir = os.path.join(sc2_path, "Versions")
        if os.path.exists(versions_dir):
            return

    try:
        import winreg

        key = winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Blizzard Entertainment\StarCraft II"
        )
        install_path, _ = winreg.QueryValueEx(key, "InstallPath")
        winreg.CloseKey(key)

        if os.path.exists(install_path):
            os.environ["SC2PATH"] = install_path
            logger.info(f"Found via Registry: {install_path}")
            return
    except Exception:
        pass

    common_paths = [
        "C:\\Program Files (x86)\\StarCraft II",
        "C:\\Program Files\\StarCraft II",
        "D:\\StarCraft II",
    ]
    for path in common_paths:
        if os.path.exists(path):
            os.environ["SC2PATH"] = path
            logger.info(f"Using: {path}")
            return


def run_single_game(game_num, progression_system):
    """Run a single game."""
    _ensure_sc2_path()

    logger.info("\n" + "=" * 60)
    logger.info(f"  TRAINING GAME #{game_num}")
    logger.info("=" * 60)

    # Settings
    map_name = "AbyssalReefLE"
    opponent_race = Race.Protoss

    # *** SMART DIFFICULTY: Use progression system ***
    difficulty = progression_system.get_recommended_difficulty(map_name, opponent_race)
    logger.info(f"\n[ADAPTIVE DIFFICULTY] Recommended: {difficulty.name}")

    logger.info(f"  Map: {map_name}")
    logger.info(f"  Opponent: {opponent_race.name}")
    logger.info(f"  Difficulty: {difficulty.name}")
    logger.info("=" * 60)
    # Create bot
    bot = Bot(Race.Zerg, WickedZergBotPro(train_mode=False))

    # Run game
    try:
        map_instance = maps.get(map_name)
        if map_instance is None:
            logger.error(f"Map '{map_name}' not found!")
            return (False, None)

        result = run_game(
            map_instance, [bot, Computer(opponent_race, difficulty)], realtime=False
        )

        if result not in (Result.Victory, Result.Defeat, Result.Tie):
            logger.error("No completed outcome for game %s", game_num)
            return False, None
        won = result == Result.Victory
        progression_system.record_game(
            map_name, opponent_race, difficulty, won, tied=result == Result.Tie
        )

        # Show stats
        logger.info(progression_system.get_stats_summary(map_name, opponent_race))

        logger.info(f"\n[GAME #{game_num} FINISHED]")
        return (True, won)
    except Exception as e:
        logger.error(f"Game #{game_num} failed: {e}")
        return (False, None)


def main(argv=None):
    from local_training.difficulty_trial import main as run_trials

    return run_trials(argv)


if __name__ == "__main__":
    raise SystemExit(main())
