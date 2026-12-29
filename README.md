# Swarm Control · 스타크래프트 II 저그 AI 봇

**한국어** · [English](README.en.md)　[![자동 테스트](https://github.com/sun475300-sudo/sc2-swarm-bot/actions/workflows/core-readiness.yml/badge.svg?branch=main)](https://github.com/sun475300-sudo/sc2-swarm-bot/actions/workflows/core-readiness.yml)

`WickedZergBotPro`는 스타크래프트 II에서 저그를 조종하는 Python 봇입니다.
정찰로 상대의 움직임을 파악하고 자원 채취, 기지 확장, 병력 생산과 전투를 지휘합니다.

[빠른 시작](#시작하기) · [경기 실행과 검증](#실제-경기-검증) · [대회용 ZIP](#대회용-파일-만들기) · [문서 안내](docs/README.md) · [로드맵](ROADMAP.md)

## 현재 상태

<!-- VERIFIED-STATUS:START -->

| 검증 항목 | 결과 | 대상 커밋 · 한국 시간 |
|:---|:---|:---|
| 봇·도구 테스트 | 1,342 통과 · 0 실패 · 0 오류 · 0 건너뜀 (총 1,342건) | [`dd195e106126`](https://github.com/sun475300-sudo/sc2-swarm-bot/commit/dd195e1061264b4cb3e0f08c7b0d714f4f6cd4a6) · 2026-12-29 12:18 |
| 실제 SC2 경기 (이전 커밋) | 2경기 완료 · 0승 2패 0무 · 오류 0건 | [`1a2ea42ffc2c`](https://github.com/sun475300-sudo/sc2-swarm-bot/commit/1a2ea42ffc2cb059337eed52d90b92cbe0091010) · 2026-12-29 11:51 |

경기 실행 완료 · 승률 기준 미설정 · 이 표본의 승률 0.0%

<!-- VERIFIED-STATUS:END -->

[자동 검증 결과](data/reports/readiness.json)와 [실제 경기 기록](data/reports/medium-terran.json)은 각각 표에 표시된 버전을 기준으로 합니다.
[정찰 오판 분석](docs/reports/2026-12-29-scout.md)에서 첫 확장이 늦어진 이유를, [일꾼 방어 비교](docs/reports/2026-12-29-workers.md)에서 시드별 일꾼 수와 후반 전차 피해를 확인할 수 있습니다.

**목표**는 내장 AI의 보통(Medium) 난이도에서 승률 90% 이상을 기록하고 [AI Arena](https://aiarena.net)에 출전하는 것입니다.
최근 테란전은 두 시드에서 한 경기씩 치렀습니다. 이 표본으로는 목표 달성 여부를 판단하기 어렵습니다.

## 시작하기

아래 예시는 [Git](https://git-scm.com/downloads), [Python 3.11](https://www.python.org/downloads/), pnpm을 사용합니다. 게임 설치는 실제 대전 단계에서만 필요합니다.

```bash
git clone https://github.com/sun475300-sudo/sc2-swarm-bot.git
cd sc2-swarm-bot
```

**Windows PowerShell**

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
```

**macOS 및 Linux**

```bash
python3.11 -m venv .venv
source .venv/bin/activate
```

가상 환경을 활성화한 뒤 저장소 최상위 폴더에서 실행합니다.

```bash
python -m pip install -r requirements-dev.txt
pnpm test
```

## 실제 경기 검증

[엔진과 맵 준비](docs/README.md#엔진과-맵-준비)를 마친 뒤 아래 명령으로 중간 난이도 테란 AI와 한 경기를 치릅니다.
게임을 시작하지 않고 설정만 확인하려면 끝에 `--dry-run`을 붙입니다.

```bash
python wicked_zerg_challenger/run_mass_test.py --opponent Terran --difficulty Medium --maps AbyssalReefLE --games 1 --seed 0 --output test_results/terran.json --replay-dir test_results/replays
```

결과는 `test_results/terran.json`의 `games[0].result`에서 확인합니다.
[여러 경기 실행과 승률 판정](docs/README.md#여러-경기-실행과-승률-판정)에는 종족별 실행 방법과 무승부 처리 기준이 있습니다.

## 어떻게 동작하나요?

![게임 상태를 읽고 정찰한 뒤 생산과 전투를 결정해 유닛에 명령하는 과정](docs/images/how-it-works-ko.svg)

여러 유닛을 함께 움직이는 군집 제어를 연구합니다.
초반에는 [Atlas 공개 경기 48건](docs/ATLAS.md)에서 관찰한 순서로 앞마당, 추출장, 산란못을 준비합니다.
저그전은 저글링 생산을 늘리고 테란전은 바퀴 소굴을 준비합니다.
위협이나 확장 지연을 감지하면 기존 운영으로 전환합니다.

일반 경기와 대회에서 이 전략을 기본으로 사용합니다.
[게임 설정](wicked_zerg_challenger/game_config.py)의 `GameConfig.USE_ATLAS_OPENING`을 `False`로 바꾸면 기존 전략을 사용합니다.
`train_mode=True`에서는 기존 학습 전략을 유지합니다.

## 대회용 파일 만들기

```bash
python create_arena_package.py --output-dir dist --name WickedZergBotPro_Arena.zip --no-open
```

`dist/WickedZergBotPro_Arena.zip`을 생성합니다. AI Arena 서버 접속은 별도 확인이 필요합니다.
[패키지 구성과 검증](docs/README.md#대회용-패키지)에서 포함 파일과 확인 절차를 볼 수 있습니다.

## 폴더 안내

| 찾는 내용 | 위치 |
| --- | --- |
| 정찰·경제·전투와 학습 코드 | [봇 본체](wicked_zerg_challenger/) · [학습 모듈](wicked_zerg_challenger/local_training/) |
| 자동 테스트와 검증 도구 | [봇 테스트](wicked_zerg_challenger/tests/) · [저장소 테스트](tests/) · [도구](scripts/) |
| 개발과 유지보수 | [개발 인수인계](docs/handover-claude-code.md) · [브랜치와 보관 기록](docs/BRANCH_POLICY.md) · [개선 스킬](.agents/skills/sc2-swarm-improve/SKILL.md) |

## 라이선스

[Apache License 2.0](LICENSE)
