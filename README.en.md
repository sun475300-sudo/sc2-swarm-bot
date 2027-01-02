# Swarm Control · StarCraft II Zerg AI

[한국어](README.md) · **English**　[![Automated tests](https://github.com/sun475300-sudo/sc2-swarm-bot/actions/workflows/core-readiness.yml/badge.svg?branch=main)](https://github.com/sun475300-sudo/sc2-swarm-bot/actions/workflows/core-readiness.yml)

`WickedZergBotPro` is a Python bot that **scouts, manages bases and directs Zerg armies** in StarCraft II.
It uses Overlords and Zerglings to spot threats, adjusts resource gathering and production, and defends its bases against early rushes.

[Results](#current-status) · [Quick start](#getting-started) · [Run a match](#measuring-the-win-rate) · [Strategy](#how-does-it-work) · [Build the ZIP](#building-the-competition-file) · [Documentation in Korean](docs/README.md)

## Current status

**The bot has passed all eight stages against the built-in AI.** CheatInsane trial 3 ended with 82 wins, 18 losses and 0 draws. That clears the 80-win requirement.

| Stage | W–L–D | Win rate | Terran | Zerg | Protoss | Tested revision |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| [CheatInsane](docs/reports/sc2-difficulty.md) | [82–18–0](data/reports/difficulty/s1/08-CheatInsane-02.json) | **82%** | 26/33 | 32/34 | 24/33 | [`7f574b4`](https://github.com/sun475300-sudo/sc2-swarm-bot/commit/7f574b4bded302362b37994955a63c1e41abb524) |
| [CheatMoney](docs/reports/2026-12-30-cheatmoney.md) | [89–11–0](data/reports/difficulty/s1/07-CheatMoney-00.json) | **89%** | 28/34 | 29/33 | 32/33 | [`a8112a4`](https://github.com/sun475300-sudo/sc2-swarm-bot/commit/a8112a42a38fe074ba708038e7a8d5113838a3c0) |
| [CheatVision](docs/reports/2026-12-30-cheatvision.md) | [83–17–0](data/reports/difficulty/s1/06-CheatVision-01.json) | **83%** | 26/33 | 25/33 | 32/34 | [`fb5b39a`](https://github.com/sun475300-sudo/sc2-swarm-bot/commit/fb5b39afa01846d352f47e34c853021cfe847890) |

Each race column shows wins out of games played. Each evaluation used one fixed revision, the `pool-pressure` opening and the map `AbyssalReefLE`. A stage requires at least 80 wins in 100 completed games. Draws count toward the 100.

[All stages and previous attempts](docs/reports/sc2-difficulty.md) · [Offline match results](data/reports/sc2-difficulty.html) · [Evaluation plan](docs/SC2_DIFFICULTY_PLAN.md)

**Independent check**　Revision `7f574b4` recorded [**83 wins, 16 losses and 1 draws**](docs/reports/2027-01-01-insane-confirmation.md) on 100 new seeds. This sample is separate from the promotion trial and the 10,000-game campaign.

### CheatInsane long-term evaluation

**500 / 10,000 real games** · 278 wins, 222 losses, 0 draws · 55.60% wins · 0 errors · 0 interruptions

[Fixed revision `6b4e271`](https://github.com/sun475300-sudo/sc2-swarm-bot/commit/6b4e2710bd0b110093c822f47ca39c359e7a0140) recorded **51 wins and 49 losses** in the [first checkpoint](docs/reports/2027-01-01-cheatinsane.md). We track 100 checkpoints of 100 games, separately from promotion trials. [Progress and time estimates](docs/reports/cheatinsane-campaign.md) · [Run and resume](docs/SC2_LONG_CAMPAIGN.md) · [Latest checkpoint](data/reports/long-campaign/s1/005.json)

### CheatMoney retests

After the Terran expansion change, [`6b4e271`](https://github.com/sun475300-sudo/sc2-swarm-bot/commit/6b4e2710bd0b110093c822f47ca39c359e7a0140) recorded **89 wins, 10 losses and 1 draw** on seeds 70300–70399. [Matched Terran games and separate 100-game results](docs/reports/2027-01-01-terran.md)

We also tested late-game Zerg production in three sets of 100 games on [`a2aef6b`](https://github.com/sun475300-sudo/sc2-swarm-bot/commit/a2aef6b77903b1392849d968b115894d0378d94a). The development seeds exposed a late-game production issue against Zerg. We used the new seeds for the first time after the fix. Each set is separate from the promotion result.

| Seeds | W–L–D | Win rate | Terran | Zerg | Protoss |
| --- | ---: | ---: | ---: | ---: | ---: |
| Terran fix 70300–70399 | 89–10–1 | **89%** | 31/34 | 26/33 | 32/33 |
| New 70200–70299 | 90–10–0 | **90%** | 31/34 | 26/33 | 33/33 |
| Development 70100–70199 | 85–14–1 | **85%** | 32/34 | 22/33 | 31/33 |
| Promotion 70000–70099 | 92–8–0 | **92%** | 28/34 | 32/33 | 32/33 |

[Match analysis in Korean](docs/reports/2026-12-30-cheatmoney.md#저그전-후반-생산과-재검증) · [Results by revision](data/reports/2026-12-30-cheatmoney-comparison.json)

### Recent changes

[Gateway scouting and mineral line defense](docs/reports/2027-01-01-insane-scout.md) were tested on matched seeds. Wins rose from 32 to 43 in 48 Protoss games. In 32 Zerg games, the number of main bases destroyed before 340 seconds fell from six to three. Both versions won 18 games. [Roach Warren retries](docs/reports/2027-01-01-insane-recovery.md) were tested separately.

We tested [reinforcements after a Pylon kill and Drone escorts](docs/reports/2027-01-01-insane-followup.md) on matched seeds. Wins rose from 21 to 25 in 32 Protoss games and from 17 to 18 in 24 Zerg games. [Earlier Zergling production](docs/reports/2027-01-01-insane-reinforcements.md) raised the win count from 11 to 16 in 20 Terran games.

[Pylon targeting and Marine pursuit](docs/reports/2027-01-01-insane-opening.md) improved results from 3 to 10 wins on 16 matched Protoss seeds and from 2 to 3 wins on four matched Terran seeds. These development games are separate from the promotion samples. [Improvement plan](docs/CHEATINSANE_IMPROVEMENT_PLAN.md)

[Sixteen rematches](docs/reports/2027-01-01-insane-rematches.md) reproduced specific situations from earlier games. In 14 selected CheatInsane games, the baseline won three, the first revision won six, and the follow-up revision won seven after changes to Marine pursuit and air harassment. These games are separate from promotion trials and the long-term campaign.

- **Against Protoss**, the bot groups reinforcements after losing the first wave of Roaches without making progress. Reinforcements lost on the enemy side fell from 36 to 26 across three games. The bot lost all three.
- **Against Terran**, melee units focus nearby defenders. Roaches fall back from Marauders and Siege Tanks and wait for Zergling support. In nine games on the first revision, those two unit types killed 11 Roaches between 270 and 540 seconds, down from 62.
- **Against Zerg**, another Drone retries construction when the first one cannot reach the Spire site. On the first revision, the bot produced a Mutalisk in each of two CheatInsane and two CheatMoney games. Hydralisks killed all four Mutalisks.

We [integrated nine topic branches](docs/BRANCH_POLICY.md) into `main` on December 30, 2026. [Revision `a2aef6b` passed 1,814 automated tests and the package checks](https://github.com/sun475300-sudo/sc2-swarm-bot/actions/runs/52746936485). See [automated checks and earlier matches](#automated-checks-and-earlier-matches) for the individual revisions.

[Campaign revision `6b4e271` passed 1,902 automated tests and the package checks](https://github.com/sun475300-sudo/sc2-swarm-bot/actions/runs/53074786514).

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

Install StarCraft II and Abyssal Reef LE from [Blizzard's downloads](https://github.com/Blizzard/s2client-proto#downloads). Run the following commands from the repository root. Append `--dry-run` to preview a matchup without starting StarCraft II.

### One game against CheatMoney Zerg

Run the current code with the map, opening, opponent and seed used in [match 70013](docs/reports/2026-12-30-cheatmoney.md). Late-game battles and outcomes can vary even with the same seed.

```bash
python wicked_zerg_challenger/run_mass_test.py --opponent Zerg --difficulty CheatMoney --opening pool-pressure --maps AbyssalReefLE --games 1 --seed 70013 --max-game-time 1800 --output test_results/cheatmoney-70013/result.json --replay-dir test_results/cheatmoney-70013
```

The report and replay go in `test_results/cheatmoney-70013/`. Use a new output directory for each run to preserve previous files. A standalone game does not count toward stage promotion.

### Evaluate 100 games per difficulty

Use the [CheatInsane campaign guide](docs/SC2_LONG_CAMPAIGN.md) for long-term evaluation. The command below runs promotion trials.

This command runs through Medium and writes results to `test_results/trials/` by default.

```bash
python wicked_zerg_challenger/run_training_loop.py --workers 4 --through Medium
```

Select the last stage with `--through`. Omit `--through Medium` to resume the series and advance as far as CheatInsane. Finish an incomplete stage with the same revision. Use `--audit-only` with the desired final stage to verify saved results without starting a game.

### One game against Medium Terran

Run the standard opening against the built-in Medium Terran AI.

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

### Automated checks and earlier matches

<details>
<summary>Show test evidence and the two early Terran games</summary>

| Evidence | What it shows |
| --- | --- |
| [Automated checks](README.md#자동-검사와-초기-테란전-기록) · [JSON](data/reports/readiness.json) | GitHub Actions checks the code and builds the competition package. Each result identifies the revision tested. |
| [First match](docs/reports/2026-12-29-terran.md) · [Scouting](docs/reports/2026-12-29-scout.md) · [Worker defense](docs/reports/2026-12-29-workers.md) | The worker evacuation revision had more active workers at 10 minutes in both seeds. It lost both games. The previous revision won one of two. |
| [Siege tanks and scouting](docs/reports/2026-12-29-tanks.md) · [Early two-game sample](data/reports/medium-terran.json) | Revision `bd53ff3` produced Ravagers in both games against Medium Terran on Abyssal Reef LE. It lost both games. In seed 0, sieged tanks killed 29 Drones in about 31 seconds. |

</details>

The [roadmap](ROADMAP.md) tracks built-in AI testing and preparation for [AI Arena](https://aiarena.net) separately. Earlier diagnostic matches do not count toward stage promotion.

## How does it work?

![From observation and scouting to strategy and unit commands](docs/images/how-it-works-en.svg)

### Built-in AI evaluation

The [12-Pool opening](wicked_zerg_challenger/strategy/pool_pressure.py) starts with 12 Drones and prioritizes the Spawning Pool. The bot tracks Zergling losses and damage to the enemy economy to decide when to [start gas mining and train Roaches](wicked_zerg_challenger/strategy/pressure_recovery.py). After this switch against Zerg, reinforcements leave when 12 Roaches are ready or after 224 seconds of waiting. They defend a base under attack first. Standard macro takes over at 540 game seconds.

### Regular and competitive play

The default opening in regular and competitive matches draws on [48 public Atlas wins](docs/ATLAS.md).

- The bot starts a second Hatchery, then builds an Extractor and a Spawning Pool.
- It trains more Zerglings against Zerg and prepares a Roach Warren against Terran.
- It [switches to the standard strategy](wicked_zerg_challenger/strategy/atlas_opening.py) under heavy pressure or if it has yet to start a second base by 90 seconds.

Set `GameConfig.USE_ATLAS_OPENING` to `False` in [game_config.py](wicked_zerg_challenger/game_config.py) to start with the standard strategy. Training (`train_mode=True`) keeps its own strategy.

### Games that start with eight workers

Some StarCraft II versions start with 8 Drones and a supply cap of 12. There the default opening is an [early attack with 8 Zerglings and 10 Drones](wicked_zerg_challenger/strategy/eight_worker_rush.py) instead of the Atlas opening. More Zerglings follow the first attack, and Roaches come after them. It is not used on maps with several possible enemy starts, with `--opening pool-pressure` or in training (`train_mode=True`). Set `GameConfig.USE_EIGHT_WORKER_RUSH` to `False` to turn it off.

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
