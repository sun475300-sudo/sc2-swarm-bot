# Swarm Control · 스타크래프트 II 저그 AI 봇

**한국어** · [English](README.en.md)　[![자동 테스트](https://github.com/sun475300-sudo/sc2-swarm-bot/actions/workflows/core-readiness.yml/badge.svg?branch=main)](https://github.com/sun475300-sudo/sc2-swarm-bot/actions/workflows/core-readiness.yml)

`WickedZergBotPro`는 **정찰부터 기지 운영과 전투까지** 맡는 Python 저그 봇입니다.
대군주와 저글링으로 상대를 살피고 자원 채취와 병력 생산을 조절합니다.
적이 초반에 몰려오면 기지 방어에 나섭니다.

[검증 기록](#현재-상태) · [빠른 시작](#시작하기) · [실제 경기 실행](#실제-경기-검증) · [작동 원리](#어떻게-동작하나요) · [대회용 ZIP](#대회용-파일-만들기) · [문서 안내](docs/README.md) · [로드맵](ROADMAP.md)

## 현재 상태

**내장 AI 8단계를 모두 통과했습니다.** CheatInsane 정식 3차 평가에서 82승 18패 0무를 기록해 승급 기준을 충족했습니다.

| 승급 평가 | 승·패·무 | 승률 | 테란 | 저그 | 프로토스 | 평가 버전 |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| [CheatInsane](docs/reports/sc2-difficulty.md) | [82·18·0](data/reports/difficulty/s1/08-CheatInsane-02.json) | **82%** | 26/33 | 32/34 | 24/33 | [`7f574b4`](https://github.com/sun475300-sudo/sc2-swarm-bot/commit/7f574b4bded302362b37994955a63c1e41abb524) |
| [CheatMoney](docs/reports/2026-12-30-cheatmoney.md) | [89·11·0](data/reports/difficulty/s1/07-CheatMoney-00.json) | **89%** | 28/34 | 29/33 | 32/33 | [`a8112a4`](https://github.com/sun475300-sudo/sc2-swarm-bot/commit/a8112a42a38fe074ba708038e7a8d5113838a3c0) |
| [CheatVision](docs/reports/2026-12-30-cheatvision.md) | [83·17·0](data/reports/difficulty/s1/06-CheatVision-01.json) | **83%** | 26/33 | 25/33 | 32/34 | [`fb5b39a`](https://github.com/sun475300-sudo/sc2-swarm-bot/commit/fb5b39afa01846d352f47e34c853021cfe847890) |

종족별 수치는 승수/경기 수입니다. 각 단계에서 봇 버전을 고정하고 `AbyssalReefLE` 맵에서 `pool-pressure` 오프닝으로 100경기를 치렀습니다. 무승부를 포함해 100경기에서 80승 이상이면 통과합니다.

[전체 단계와 재시험 기록](docs/reports/sc2-difficulty.md) · [경기별 결과표 HTML](data/reports/sc2-difficulty.html) · [시험 계획서 PDF](docs/SC2_DIFFICULTY_PLAN.pdf)

**승급 버전 재검증**　승급 커밋 `7f574b4`에서 [새로운 시드 100개](docs/reports/2027-01-01-insane-confirmation.md)로 확인한 결과는 **83승 16패 1무(83%)**입니다. 정식 승급과 1만 경기 검증에는 합산하지 않습니다.

### CheatInsane 장기 검증

**실제 500 / 10,000경기** · 278승 222패 0무 · 승률 55.60% · 실행 오류 0건 · 중단 0건

[고정 버전 `6b4e271`](https://github.com/sun475300-sudo/sc2-swarm-bot/commit/6b4e2710bd0b110093c822f47ca39c359e7a0140)의 [첫 구간](docs/reports/2027-01-01-cheatinsane.md)은 **51승 49패 0무**였습니다. 100경기씩 100개 구간으로 나눠 [누적 성적과 예상 시간](docs/reports/cheatinsane-campaign.md)을 추적합니다. 개선한 봇의 승급 성적은 별도로 집계합니다. [편성·실행·재개 방법](docs/SC2_LONG_CAMPAIGN.md) · [최신 구간 기록](data/reports/long-campaign/s1/005.json)

### CheatMoney 재검증

테란전 첫 확장을 고친 뒤 [`6b4e271`](https://github.com/sun475300-sudo/sc2-swarm-bot/commit/6b4e2710bd0b110093c822f47ca39c359e7a0140)에서 새 시드 70300~70399로 **89승 10패 1무**를 기록했습니다. [동일 조건 재대전과 새 시드 결과](docs/reports/2027-01-01-terran.md)

[`a2aef6b`](https://github.com/sun475300-sudo/sc2-swarm-bot/commit/a2aef6b77903b1392849d968b115894d0378d94a) 버전은 저그전 후반 생산을 수정한 뒤 세 구간에서 각각 100경기씩 검증했습니다. 문제를 발견한 개발 시드와 수정 후 처음 사용한 새 시드를 구분했습니다. 네 구간은 승급 기록과 별도로 집계합니다.

| 시드 | 승·패·무 | 승률 | 테란 | 저그 | 프로토스 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 테란전 수정 70300~70399 | 89·10·1 | **89%** | 31/34 | 26/33 | 32/33 |
| 새 시드 70200~70299 | 90·10·0 | **90%** | 31/34 | 26/33 | 33/33 |
| 개발 시드 70100~70199 | 85·14·1 | **85%** | 32/34 | 22/33 | 31/33 |
| 승급 시드 70000~70099 | 92·8·0 | **92%** | 28/34 | 32/33 | 32/33 |

[수정 전후 비교와 패인](docs/reports/2026-12-30-cheatmoney.md#저그전-후반-생산과-재검증) · [버전별 경기 기록](data/reports/2026-12-30-cheatmoney-comparison.json)

### 최근 변경

[관문 주변 정찰과 광물 지대 방어](docs/reports/2027-01-01-insane-scout.md)를 같은 시드로 비교했습니다. 프로토스전 48경기에서 32승이 43승으로 늘었습니다. 저그전 32경기에서는 340초 전 본진 파괴가 6건에서 3건으로 줄었고 승수는 18승으로 같았습니다. [바퀴 소굴 건설 재시도](docs/reports/2027-01-01-insane-recovery.md)도 별도로 검증했습니다.

[수정탑 파괴 후 증원과 호위 일벌레 보호](docs/reports/2027-01-01-insane-followup.md)를 같은 시드에서 비교했습니다. 프로토스전 32경기는 21승에서 25승, 저그전 24경기는 17승에서 18승으로 늘었습니다. [테란전의 보급 시점 변경](docs/reports/2027-01-01-insane-reinforcements.md)은 20경기에서 11승에서 16승으로 바뀌었습니다.

[프로토스전 수정탑과 테란전 해병 대응](docs/reports/2027-01-01-insane-opening.md)을 검증했습니다. 같은 프로토스전 16경기는 3승에서 10승, 테란전 4경기는 2승에서 3승으로 바뀌었습니다. [종족별 개선 계획](docs/CHEATINSANE_IMPROVEMENT_PLAN.md)에 따라 개발에 사용한 경기는 승급과 분리합니다.

[같은 시드로 16경기를 다시 치른 결과](docs/reports/2027-01-01-insane-rematches.md)를 공개했습니다. 선정한 CheatInsane 14경기에서 기준 버전은 3승 11패, 첫 수정본은 6승 8패, 해병 추격과 공중 견제를 보완한 버전은 7승 7패를 기록했습니다. 해당 표본은 승급과 장기 검증에서 제외했습니다.

- **프로토스전**　첫 바퀴 부대가 상대 진영에서 소득 없이 전멸하면 증원을 모아 보냅니다. 세 경기에서 상대 쪽 증원 손실은 36기에서 26기로 줄었지만 모두 패했습니다.
- **테란전**　초반에 가까운 해병을 먼저 공격합니다. 불곰·전차에 노출된 바퀴는 물리고 저글링이 합류한 뒤 재출격합니다. 첫 수정본의 9경기에서 270~540초 사이 불곰과 전차에게 잃은 바퀴는 62기에서 11기로 줄었습니다.
- **저그전**　일벌레가 둥지탑 건설 위치에 도달하지 못하면 다른 일벌레로 재시도합니다. 첫 수정본은 CheatInsane과 CheatMoney에서 각각 두 경기씩 첫 무탈리스크를 생산했지만 모두 히드라리스크에게 잃었습니다.

2026년 12월 30일 [작업 브랜치 9개](docs/BRANCH_POLICY.md)를 `main`에 반영했습니다. [`a2aef6b`의 자동 테스트 1,814개와 대회용 ZIP 검증](https://github.com/sun475300-sudo/sc2-swarm-bot/actions/runs/52746936485)을 통과했습니다. [자동 검사 기록](#자동-검사와-초기-테란전-기록)에서 검사별 버전을 확인할 수 있습니다.

장기 검증에 사용한 `6b4e271`은 [자동 테스트 1,902개와 대회용 ZIP 검사](https://github.com/sun475300-sudo/sc2-swarm-bot/actions/runs/53074786514)를 통과했습니다.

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

[엔진과 맵을 준비](docs/README.md#엔진과-맵-준비)한 뒤 저장소 최상위 폴더에서 실행하세요. 아래 명령에 `--dry-run`을 붙이면 경기를 시작하지 않고 편성을 확인할 수 있습니다.

### CheatMoney 저그전 한 경기

[70013 경기 분석](docs/reports/2026-12-30-cheatmoney.md)과 같은 맵, 상대, 오프닝과 시드로 **현재 코드**를 실행합니다. 같은 시드에서도 후반 전투와 승패는 달라질 수 있습니다.

```bash
python wicked_zerg_challenger/run_mass_test.py --opponent Zerg --difficulty CheatMoney --opening pool-pressure --maps AbyssalReefLE --games 1 --seed 70013 --max-game-time 1800 --output test_results/cheatmoney-70013/result.json --replay-dir test_results/cheatmoney-70013
```

결과와 리플레이는 `test_results/cheatmoney-70013/`에 저장됩니다. 기존 기록을 남기려면 실행마다 출력 폴더를 바꾸세요. 단일 대전은 승급 평가에 포함되지 않습니다.

### 난이도별 100경기

승급과 별도로 장기 검증을 시작하려면 [CheatInsane 실행 안내](docs/SC2_LONG_CAMPAIGN.md)를 따르세요. 아래 명령은 난이도별 승급 전용입니다.

아래 명령은 Medium까지 실행합니다. 결과는 기본적으로 `test_results/trials/`에 저장합니다.

```bash
python wicked_zerg_challenger/run_training_loop.py --workers 4 --through Medium
```

`--through`에 목표 난이도를 지정하면 Medium부터 그 단계까지 차례로 진행합니다. `--through Medium`을 빼면 기존 기록부터 확인하고 최대 CheatInsane까지 이어갑니다. 진행 중인 100경기는 같은 버전으로 마쳐야 합니다. [실행과 재개](docs/README.md#난이도별-100경기-검증) · [8단계 시험 계획](docs/SC2_DIFFICULTY_PLAN.md)

### 테란전 한 경기

보통(Medium) 난이도의 테란 AI를 상대로 기본 오프닝을 실행합니다.

```bash
python wicked_zerg_challenger/run_mass_test.py --opponent Terran --difficulty Medium --maps AbyssalReefLE --games 1 --seed 0 --output test_results/terran.json --replay-dir test_results/replays
```

경기 후 `test_results/terran.json`을 열어 **`games[0].result`에서 승패를 확인하세요.**
위 명령은 최소 승률을 지정하지 않아 패배해도 정상 종료하면 `status`가 `passed`입니다.
리플레이는 `test_results/replays/game_0001.SC2Replay`에 저장됩니다.

[결과 JSON 읽기](docs/README.md#결과-json-읽기) · [여러 경기 실행과 승률 판정](docs/README.md#여러-경기-실행과-승률-판정)

### 자동 검사와 초기 테란전 기록

<details>
<summary>GitHub Actions 검사 내역과 초기 테란전 2경기 보기</summary>

아래 테란전은 예전 버전으로 치른 두 경기입니다. 난이도별 100경기 평가에는 포함되지 않습니다.

<!-- VERIFIED-STATUS:START -->

| 검증 항목 | 결과 | 대상 커밋 · 한국 시간 |
|:---|:---|:---|
| 봇·도구 테스트 | 2,226 통과 · 0 실패 · 0 오류 · 0 건너뜀 (총 2,226건) | [`6e31ae3a1e76`](https://github.com/sun475300-sudo/sc2-swarm-bot/commit/6e31ae3a1e763b18c61285eae581ad1c463218f6) · 2027-01-02 11:28 |
| 실제 SC2 경기 (이전 커밋) | 2경기 완료 · 0승 2패 0무 · 오류 0건 | [`bd53ff3cc53f`](https://github.com/sun475300-sudo/sc2-swarm-bot/commit/bd53ff3cc53f7e2c2ce4cbb95f4cc0e1fa808a8b) · 2026-12-29 13:02 |

경기 실행 완료 · 승률 기준 미설정 · 이 표본의 승률 0.0%

<!-- VERIFIED-STATUS:END -->

[자동 테스트](data/reports/readiness.json)와 [초기 테란전 두 경기](data/reports/medium-terran.json)는 각각 표에 표시한 버전의 기록입니다.
[첫 테란전](docs/reports/2026-12-29-terran.md)에서 늦어졌던 첫 확장은 [정찰 오판을 수정](docs/reports/2026-12-29-scout.md)한 뒤 40.09초 빨라졌습니다.
[일꾼 대피 방법을 바꾼 뒤](docs/reports/2026-12-29-workers.md)에는 두 시드 모두 10분 시점에 일하는 일꾼이 늘었지만, 전적은 1승 1패에서 2패로 바뀌었습니다.
[전차 대응과 진형·정찰 수정 후](docs/reports/2026-12-29-tanks.md)에는 두 경기 모두 궤멸충을 생산했지만 패했습니다. 시드 0에서 공성 전차에 일꾼 29기를 약 31초 만에 잃었습니다.

</details>

[MediumHard 초기 분석](docs/reports/2026-12-29-mediumhard.md)과 [경기별 결과표](data/reports/sc2-difficulty.html)도 확인할 수 있습니다. HTML 파일을 내려받아 브라우저에서 열면 난이도, 종족, 승패, 시드별로 경기를 찾을 수 있습니다.

내장 AI 검증과 [AI Arena](https://aiarena.net) 출전 준비는 [로드맵](ROADMAP.md#남은-일)에서 따로 관리합니다.

## 어떻게 동작하나요?

![게임 상태를 읽고 정찰한 뒤 생산과 전투를 결정해 유닛에 명령하는 과정](docs/images/how-it-works-ko.svg)

### 내장 AI 평가용 오프닝

[산란못 압박](wicked_zerg_challenger/strategy/pool_pressure.py)은 일벌레 12기로 시작해 산란못을 먼저 짓습니다. 저글링의 교전 손실과 처치 기록을 보고 [가스 채취와 바퀴 생산으로 전환](wicked_zerg_challenger/strategy/pressure_recovery.py)합니다. 저그전에서는 전환 후 바퀴 12기가 모이거나 집결을 시작한 지 224초가 지나면 증원을 보냅니다. 대기 중 기지가 공격받으면 먼저 방어합니다. 게임 시간 540초부터는 일반 운영을 따릅니다.

### 일반 경기와 대회용 오프닝

일반 경기와 대회에서는 [Atlas의 공개 승리 경기 48건](docs/ATLAS.md)을 참고한 초반 전략을 사용합니다.

- 앞마당에 부화장을 짓고 추출장과 산란못을 차례로 준비합니다.
- 저그전에서는 저글링 생산을 늘리고 테란전에서는 바퀴 소굴을 준비합니다.
- 위협이 크거나 게임 시간 90초까지 두 번째 기지 건설을 시작하지 못하면 [기존 운영으로 전환](wicked_zerg_challenger/strategy/atlas_opening.py)합니다.

[게임 설정](wicked_zerg_challenger/game_config.py)에서 `GameConfig.USE_ATLAS_OPENING`을 `False`로 바꾸면 기존 전략으로 시작합니다.
`train_mode=True`에서는 기존 학습 전략을 유지합니다.

### 일벌레 8기로 시작하는 경기

일부 스타크래프트 II 버전은 일벌레 8기와 보급 한도 12로 시작합니다. 이때 기본 오프닝은 Atlas 전략 대신 [저글링 8기와 일벌레 10기의 초반 공격](wicked_zerg_challenger/strategy/eight_worker_rush.py)을 사용합니다. 첫 공격 뒤에는 저글링을 더 보내고, 이어서 바퀴를 모아 공격합니다. 적 시작 위치가 여러 곳인 맵, `--opening pool-pressure`를 지정한 경기와 `train_mode=True`에는 적용하지 않습니다. `GameConfig.USE_EIGHT_WORKER_RUSH`를 `False`로 바꾸면 끌 수 있습니다.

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
