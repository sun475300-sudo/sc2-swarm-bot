# Swarm Control · StarCraft II Zerg AI

[한국어](README.md) · **English**　[![Automated tests](https://github.com/sun475300-sudo/sc2-swarm-bot/actions/workflows/core-readiness.yml/badge.svg?branch=main)](https://github.com/sun475300-sudo/sc2-swarm-bot/actions/workflows/core-readiness.yml)

`WickedZergBotPro` is a Python bot that **scouts, manages bases and directs Zerg armies** in StarCraft II.
It uses Overlords and Zerglings to spot threats, adjusts resource gathering and production, and defends its bases against early rushes.

[Quick start](#getting-started) · [Run a match](#measuring-the-win-rate) · [Results](#current-status) · [Strategy](#how-does-it-work) · [Build the ZIP](#building-the-competition-file) · [Documentation in Korean](docs/README.md)

## Getting started

Install [Git](https://git-scm.com/downloads), [Python 3.11](https://www.python.org/downloads/) and pnpm. **The automated tests run without StarCraft II.**

**1. Clone the repository**

```bash
git clone https://github.com/sun475300-sudo/sc2-swarm-bot.git
cd sc2-swarm-bot
```

**2. Create and activate a virtual environment**

Windows PowerShell

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
```

macOS and Linux

```bash
python3.11 -m venv .venv
source .venv/bin/activate
```

**3. Install dependencies and run the tests from the repository root**

```bash
python -m pip install -r requirements-dev.txt
pnpm test
```

## Measuring the win rate

Install StarCraft II and Abyssal Reef LE from [Blizzard's downloads](https://github.com/Blizzard/s2client-proto#downloads).
Run one match against the built-in Medium Terran AI. Append `--dry-run` to preview the matchup and map without launching the game or saving results.

```bash
python wicked_zerg_challenger/run_mass_test.py --opponent Terran --difficulty Medium --maps AbyssalReefLE --games 1 --seed 0 --output test_results/terran.json --replay-dir test_results/replays
```

Open `test_results/terran.json` and **read `games[0].result` for the outcome**.
With no win-rate threshold, a loss can still produce `status: passed` if the game finishes without errors.
The replay is saved to `test_results/replays/game_0001.SC2Replay`.

<details>
<summary>Game detection and options for a series</summary>

If detection fails, set `SC2PATH` to the game directory containing `Versions` and `Maps`. On Linux, the engine may look for lowercase `maps`. See the [Linux setup](docs/README.md#linux에서-맵을-찾지-못할-때).

For a standalone diagnostic, change `--games` and set `--min-win-rate 80` to check an 80% target. Diagnostic matches are excluded from stage results. Ties count as completed games. Execution errors fail the run.

| Option | Meaning |
| --- | --- |
| `--opponent` | `Terran`, `Protoss` or `Zerg` |
| `--games` | Games per race and difficulty combination |
| `--maps` | Comma-separated maps, played in rotation |
| `--seed` | Seed for the first game, incremented for each subsequent game |
| `--max-game-time` | In-game time limit in seconds, default 1,800 |
| `--replay-dir` | Destination for replays. Use separate directories for successive runs. |

</details>

## Current status

See the [stage results](docs/reports/sc2-difficulty.md) and [evaluation plan](docs/SC2_DIFFICULTY_PLAN.md). Each stage requires 80 wins in 100 completed matches against the built-in AI. The evaluation starts at Medium, advances one level at a time, and ends after a passing CheatInsane sample. Draws count toward the 100 games. The race schedule rotates the extra match among Terran, Zerg and Protoss.

```bash
python wicked_zerg_challenger/run_training_loop.py --workers 4 --through Medium
```

Run again without `--through Medium` to resume. The evaluation uses the `pool-pressure` opening on AbyssalReefLE. Use `--audit-only` to verify saved results without starting a game. The table below lists automated checks and earlier two-game comparisons.

| Evidence | What it shows |
| --- | --- |
| [Automated checks](README.md#현재-상태) · [JSON](data/reports/readiness.json) | GitHub Actions checks the code and builds the competition package. Each result identifies the revision tested. |
| [First match](docs/reports/2026-12-29-terran.md) · [Scouting](docs/reports/2026-12-29-scout.md) · [Worker defense](docs/reports/2026-12-29-workers.md) | The worker evacuation revision had more active workers at 10 minutes in both seeds. It lost both games. The previous revision won one of two. |
| [Siege tanks and scouting](docs/reports/2026-12-29-tanks.md) · [Early two-game sample](data/reports/medium-terran.json) | Revision `bd53ff3` produced Ravagers in both games against Medium Terran on Abyssal Reef LE. It lost both games. In seed 0, sieged tanks killed 29 Drones in about 31 seconds. |

The [roadmap](ROADMAP.md) tracks built-in AI testing and preparation for [AI Arena](https://aiarena.net) separately. Earlier diagnostic matches do not count toward stage promotion.

## How does it work?

![From observation and scouting to strategy and unit commands](docs/images/how-it-works-en.svg)

This project explores swarm control by coordinating many units at once. The default opening in regular and competitive matches draws on [48 public Atlas wins](docs/ATLAS.md).

- The bot starts a second Hatchery, then builds an Extractor and a Spawning Pool.
- It trains more Zerglings against Zerg and prepares a Roach Warren against Terran.
- It [switches to the standard strategy](wicked_zerg_challenger/strategy/atlas_opening.py) under heavy pressure or if it has yet to start a second base by 90 seconds.

Set `GameConfig.USE_ATLAS_OPENING` to `False` in [game_config.py](wicked_zerg_challenger/game_config.py) to start with the standard strategy. Training (`train_mode=True`) keeps its own strategy.

## Building the competition file

```bash
python create_arena_package.py --output-dir dist --name WickedZergBotPro_Arena.zip --no-open
```

The build checks the [file list](arena_sources.txt) and writes `dist/WickedZergBotPro_Arena.zip`. See [package verification](docs/README.md#대회용-패키지). Competition server connectivity remains unverified.

## Folders

| Area | Location |
| --- | --- |
| Bot and training | [Bot](wicked_zerg_challenger/) · [Training and shared runtime modules](wicked_zerg_challenger/local_training/) · [Optional Rust acceleration](rust_accel/) |
| Tests | [Bot tests](wicked_zerg_challenger/tests/) · [Repository tests](tests/) |
| Competition | [Entry point](run.py) · [Bot configuration](ladderbots.json) |
| Maintenance | [Scripts](scripts/) · [Reports](data/reports/) · [Branch history](docs/BRANCH_POLICY.md) |

## License

[Apache License 2.0](LICENSE)
