# Swarm Control · 스타크래프트 II 저그 AI 봇

**한국어** · [English](README.en.md)　[![자동 테스트](https://github.com/sun475300-sudo/sc2-swarm-bot/actions/workflows/core-readiness.yml/badge.svg?branch=main)](https://github.com/sun475300-sudo/sc2-swarm-bot/actions/workflows/core-readiness.yml)

`WickedZergBotPro`는 **정찰부터 기지 운영과 전투까지** 맡는 Python 저그 봇입니다.
대군주와 저글링으로 상대를 살피고 자원 채취와 병력 생산을 조절합니다.
적이 초반에 몰려오면 기지 방어에 나섭니다.

[빠른 시작](#시작하기) · [테란전 실행](#실제-경기-검증) · [검증 기록](#현재-상태) · [작동 원리](#어떻게-동작하나요) · [대회용 ZIP](#대회용-파일-만들기) · [문서 안내](docs/README.md) · [로드맵](ROADMAP.md)

## 시작하기

[Git](https://git-scm.com/downloads), [Python 3.11](https://www.python.org/downloads/), pnpm을 준비하세요.
**자동 테스트는 게임 설치 없이 실행할 수 있습니다.**

**1. 저장소 내려받기**

```bash
git clone https://github.com/sun475300-sudo/sc2-swarm-bot.git
cd sc2-swarm-bot
```

**2. 가상 환경 만들기**

Windows PowerShell

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
```

macOS 및 Linux

```bash
python3.11 -m venv .venv
source .venv/bin/activate
```

**3. 개발 패키지 설치 및 테스트**

```bash
python -m pip install -r requirements-dev.txt
pnpm test
```

## 실제 경기 검증

### 난이도별 100경기

[8단계 시험 계획](docs/SC2_DIFFICULTY_PLAN.md)에 따라 **Medium부터 CheatInsane까지** 한 단계씩 진행합니다. 각 난이도에서 완료한 100경기 중 80승 이상이면 통과합니다. 무승부는 승률 분모에 포함합니다.

```bash
python wicked_zerg_challenger/run_training_loop.py --workers 4 --through Medium
```

기본 설정은 `AbyssalReefLE`에서 `pool-pressure` 오프닝으로 테란·저그·프로토스를 상대합니다. `--through Medium`을 빼면 검증된 기록을 이어서 다음 단계까지 진행합니다. [시작과 재개](docs/README.md#난이도별-100경기-검증)에서 버전 고정과 오류 복구 방법을 확인하세요.

### 테란전 한 경기

[엔진과 맵 준비](docs/README.md#엔진과-맵-준비) 후 저장소 최상위 폴더에서 실행하세요.
보통(Medium) 난이도의 테란 AI와 한 경기를 치릅니다.
대전 조건만 미리 보려면 명령 끝에 `--dry-run`을 붙이세요.

```bash
python wicked_zerg_challenger/run_mass_test.py --opponent Terran --difficulty Medium --maps AbyssalReefLE --games 1 --seed 0 --output test_results/terran.json --replay-dir test_results/replays
```

경기 후 `test_results/terran.json`을 열어 **`games[0].result`에서 승패를 확인하세요.**
위 명령은 최소 승률을 지정하지 않아 패배해도 정상 종료하면 `status`가 `passed`입니다.
리플레이는 `test_results/replays/game_0001.SC2Replay`에 저장됩니다.

[결과 JSON 읽기](docs/README.md#결과-json-읽기) · [여러 경기 실행과 승률 판정](docs/README.md#여러-경기-실행과-승률-판정)

## 현재 상태

**[단계별 실제 성적](docs/reports/sc2-difficulty.md)**에서 난이도별 결과, 종족별 승수, 실패한 시도와 사용한 봇 버전을 확인하세요.

[7쪽 시험 계획서(PDF)](docs/SC2_DIFFICULTY_PLAN.pdf) · [MediumHard 1차 중간 분석](docs/reports/2026-12-29-mediumhard.md) · [CheatVision 바퀴 대응과 100경기 검증](docs/reports/2026-12-30-cheatvision.md) · [CheatMoney 100경기와 수정 전후 비교](docs/reports/2026-12-30-cheatmoney.md) · [경기별 결과표(HTML)](data/reports/sc2-difficulty.html)

경기별 결과표는 파일을 내려받아 브라우저에서 열면 인터넷 연결 없이 난이도, 종족, 승패, 시드별로 확인할 수 있습니다.

### 자동 검사와 초기 테란전 기록

<!-- VERIFIED-STATUS:START -->

| 검증 항목 | 결과 | 대상 커밋 · 한국 시간 |
|:---|:---|:---|
| 봇·도구 테스트 | 1,780 통과 · 0 실패 · 0 오류 · 0 건너뜀 (총 1,780건) | [`9fd04cd55582`](https://github.com/sun475300-sudo/sc2-swarm-bot/commit/9fd04cd55582b70f80aa6a82d662125f814e92d4) · 2026-12-30 19:28 |
| 실제 SC2 경기 (이전 커밋) | 2경기 완료 · 0승 2패 0무 · 오류 0건 | [`bd53ff3cc53f`](https://github.com/sun475300-sudo/sc2-swarm-bot/commit/bd53ff3cc53f7e2c2ce4cbb95f4cc0e1fa808a8b) · 2026-12-29 13:02 |

경기 실행 완료 · 승률 기준 미설정 · 이 표본의 승률 0.0%

<!-- VERIFIED-STATUS:END -->

[자동 테스트](data/reports/readiness.json)와 [초기 테란전 두 경기](data/reports/medium-terran.json)는 각각 표에 표시한 버전의 기록입니다.
[첫 테란전](docs/reports/2026-12-29-terran.md)에서 늦어졌던 첫 확장은 [정찰 오판을 수정](docs/reports/2026-12-29-scout.md)한 뒤 40.09초 빨라졌습니다.
[일꾼 대피 방법을 바꾼 뒤](docs/reports/2026-12-29-workers.md)에는 두 시드 모두 10분 시점에 일하는 일꾼이 늘었지만, 전적은 1승 1패에서 2패로 바뀌었습니다.
[전차 대응과 진형·정찰 수정 후](docs/reports/2026-12-29-tanks.md)에는 두 경기 모두 궤멸충을 생산했지만 패했습니다. 시드 0에서 공성 전차에 일꾼 29기를 약 31초 만에 잃었습니다. 이 두 경기는 단계별 100경기 표본에서 제외합니다.

내장 AI 검증과 [AI Arena](https://aiarena.net) 출전 준비는 [로드맵](ROADMAP.md#남은-일)에서 따로 관리합니다.

## 어떻게 동작하나요?

![게임 상태를 읽고 정찰한 뒤 생산과 전투를 결정해 유닛에 명령하는 과정](docs/images/how-it-works-ko.svg)

여러 유닛을 함께 움직이는 군집 제어를 연구합니다.
일반 경기와 대회에서는 [Atlas의 공개 승리 경기 48건](docs/ATLAS.md)을 참고한 초반 전략을 사용합니다.

- 앞마당에 부화장을 짓고 추출장과 산란못을 차례로 준비합니다.
- 저그전에서는 저글링 생산을 늘리고 테란전에서는 바퀴 소굴을 준비합니다.
- 위협이 크거나 게임 시간 90초까지 두 번째 기지 건설을 시작하지 못하면 [기존 운영으로 전환](wicked_zerg_challenger/strategy/atlas_opening.py)합니다.

[게임 설정](wicked_zerg_challenger/game_config.py)에서 `GameConfig.USE_ATLAS_OPENING`을 `False`로 바꾸면 기존 전략으로 시작합니다.
`train_mode=True`에서는 기존 학습 전략을 유지합니다.

## 대회용 파일 만들기

```bash
python create_arena_package.py --output-dir dist --name WickedZergBotPro_Arena.zip --no-open
```

`dist/WickedZergBotPro_Arena.zip`을 생성합니다.
[패키지 구성과 검증](docs/README.md#대회용-패키지) 후 AI Arena 서버 접속은 별도로 확인하세요.

## 폴더 안내

| 찾는 내용 | 위치 |
| --- | --- |
| 정찰·경제·전투와 학습 코드 | [봇 본체](wicked_zerg_challenger/) · [학습 모듈](wicked_zerg_challenger/local_training/) |
| 자동 테스트와 검증 도구 | [봇 테스트](wicked_zerg_challenger/tests/) · [저장소 테스트](tests/) · [도구](scripts/) |
| 개발과 유지보수 | [개발 인수인계](docs/handover-claude-code.md) · [브랜치와 보관 기록](docs/BRANCH_POLICY.md) · [개선 스킬](.agents/skills/sc2-swarm-improve/SKILL.md) |

## 라이선스

[Apache License 2.0](LICENSE)
