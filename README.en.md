# Swarm Control · StarCraft II Zerg AI

[한국어](README.md) · **English**　[![Automated tests](https://github.com/sun475300-sudo/sc2-swarm-bot/actions/workflows/core-readiness.yml/badge.svg?branch=main)](https://github.com/sun475300-sudo/sc2-swarm-bot/actions/workflows/core-readiness.yml)

`WickedZergBotPro` is a Python bot that plays Zerg in StarCraft II. It scouts opponents, manages resources, expands, trains units and coordinates attacks.

[Quick start](#getting-started) · [Run a match](#measuring-the-win-rate) · [Build the ZIP](#building-the-competition-file) · [Documentation in Korean](docs/README.md)

## Current status

| Evidence | What it shows |
| --- | --- |
| [Automated checks](README.md#현재-상태) · [JSON](data/reports/readiness.json) | GitHub Actions checks the code and builds the competition package. Each result identifies the revision tested. |
| [Scouting](docs/reports/2026-12-29-scout.md) · [Worker defense](docs/reports/2026-12-29-workers.md) · [Latest match data](data/reports/medium-terran.json) | On Abyssal Reef LE against Medium Terran, the worker evacuation revision had more active workers at 10 minutes in both seeds. It lost both games. The previous revision won one of two. |

The [roadmap](ROADMAP.md) targets a win rate of at least 90% against the built-in Medium AI and participation in [AI Arena](https://aiarena.net). Two matches per revision are too small a sample to assess that target.

## Getting started

Install [Git](https://git-scm.com/downloads), [Python 3.11](https://www.python.org/downloads/) and pnpm. The automated tests run without StarCraft II.

```bash
git clone https://github.com/sun475300-sudo/sc2-swarm-bot.git
cd sc2-swarm-bot
```

**Windows PowerShell**

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
```

**macOS and Linux**

```bash
python3.11 -m venv .venv
source .venv/bin/activate
```

From the repository root, with the virtual environment active, run the following commands.

```bash
python -m pip install -r requirements-dev.txt
pnpm test
```

## Measuring the win rate

Install StarCraft II and a compatible map from [Blizzard's downloads](https://github.com/Blizzard/s2client-proto#downloads). Set `SC2PATH` to the game directory containing `Versions` and `Maps` if detection fails. On Linux, the engine may look for lowercase `maps`. See the [Linux setup](docs/README.md#linux에서-맵을-찾지-못할-때).

Run one game against Medium Terran. Append `--dry-run` to preview the match without launching the game or saving results.

```bash
python wicked_zerg_challenger/run_mass_test.py --opponent Terran --difficulty Medium --maps AbyssalReefLE --games 1 --seed 0 --output test_results/terran.json --replay-dir test_results/replays
```

Read `games[0].result` for the outcome. With no minimum win rate, `status: passed` means every scheduled game completed without an execution error. For a series, change `--games` and set `--min-win-rate 90` to enforce a 90% target. Ties count as completed games. Execution errors fail the run.

| Option | Meaning |
| --- | --- |
| `--opponent` | `Terran`, `Protoss` or `Zerg` |
| `--games` | Games per race and difficulty combination |
| `--maps` | Comma-separated maps, played in rotation |
| `--seed` | Seed for the first game, incremented for each subsequent game |
| `--max-game-time` | In-game time limit in seconds, default 1,800 |
| `--replay-dir` | Destination for replays. Use separate directories for successive runs. |

## How does it work?

![From observation and scouting to strategy and unit commands](docs/images/how-it-works-en.svg)

The bot studies swarm control by coordinating many units at once. The default opening uses timings observed in [48 public Atlas wins](docs/ATLAS.md). It falls back to the standard strategy under pressure or when expansion is delayed. Set `GameConfig.USE_ATLAS_OPENING` to `False` in [game_config.py](wicked_zerg_challenger/game_config.py) to disable it. Training keeps its own strategy.

## Building the competition file

```bash
python create_arena_package.py --output-dir dist --name WickedZergBotPro_Arena.zip --no-open
```

The package is written to `dist/WickedZergBotPro_Arena.zip`. The build checks the [file list](arena_sources.txt). Competition server connectivity remains unverified.

## Folders

| Area | Location |
| --- | --- |
| Bot and training | [Bot](wicked_zerg_challenger/) · [Training and shared runtime modules](wicked_zerg_challenger/local_training/) · [Optional Rust acceleration](rust_accel/) |
| Tests | [Bot tests](wicked_zerg_challenger/tests/) · [Repository tests](tests/) |
| Competition | [Entry point](run.py) · [Bot configuration](ladderbots.json) |
| Maintenance | [Scripts](scripts/) · [Reports](data/reports/) · [Branch history](docs/BRANCH_POLICY.md) |

## License

[Apache License 2.0](LICENSE)
