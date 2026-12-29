# Swarm Control 문서 안내

처음 실행한다면 [설치와 자동 테스트](../README.md#시작하기)부터 진행하세요.
아래 명령은 가상 환경을 활성화한 뒤 저장소 최상위 폴더에서 실행합니다.

| 할 일 | 문서와 파일 |
| --- | --- |
| 내장 AI와 대전하기 | [엔진과 맵 준비](#엔진과-맵-준비) · [한 경기 실행](#한-경기-실행) · [여러 경기 실행](#여러-경기-실행과-승률-판정) |
| 중간 난이도부터 100경기씩 검증하기 | [8단계 시험 계획과 승급 기준](SC2_DIFFICULTY_PLAN.md) |
| 승패와 승률 확인하기 | [결과 JSON 읽기](#결과-json-읽기) · [최근 테란전 원자료](../data/reports/medium-terran.json) |
| 테란전 비교하기 | [첫 테란전](reports/2026-12-29-terran.md) · [정찰 판단 수정 전후](reports/2026-12-29-scout.md) · [일꾼 대피와 전차 피해](reports/2026-12-29-workers.md) · [궤멸충 생산과 여왕 명령](reports/2026-12-29-tanks.md) |
| 자동 테스트 결과 확인하기 | [검사 대상과 결과](../data/reports/readiness.json) · [README 상태표](../README.md#현재-상태) |
| 초반 운영 살펴보기 | [Atlas 관찰 기준](ATLAS.md) · [경기별 측정값](atlas-observations.csv) · [오프닝 코드](../wicked_zerg_challenger/strategy/atlas_opening.py) |
| 대회용 ZIP 만들기 | [패키지 구성과 검증](#대회용-패키지) · [포함 파일 목록](../arena_sources.txt) |
| 개발 이어가기 | [로드맵](../ROADMAP.md) · [개발 인수인계](handover-claude-code.md) · [브랜치와 보관 기록](BRANCH_POLICY.md) |

## 엔진과 맵 준비

게임 폴더에는 `Versions`와 `Maps`가 있어야 합니다. Windows에서는 실행기가 기본 설치 경로를 찾습니다.
다른 곳에 설치했다면 환경 변수 `SC2PATH`에 게임 폴더의 경로를 지정하세요.

Linux에서는 [블리자드 배포 페이지](https://github.com/Blizzard/s2client-proto#downloads)의 화면 출력 없는 서버 버전으로 대전할 수 있습니다.
설치 전에 배포 페이지의 이용 조건을 확인하세요.
기본 경기 맵은 `AbyssalReefLE`, `AscensiontoAiurLE`, `OdysseyLE`입니다.
세 맵이 이미 있다면 별도 맵 팩이 필요 없습니다.

### Linux에서 맵을 찾지 못할 때

봇이 맵을 찾았는데도 엔진이 `InvalidMapPath`를 반환한다면 오류 메시지의 대소문자를 확인하세요.
아래 명령은 `Maps` 폴더가 있고 소문자 `maps` 경로가 없을 때만 링크를 만듭니다.

```bash
export SC2PATH="${SC2PATH:-$HOME/StarCraftII}"
if [ -d "$SC2PATH/Maps" ] && [ ! -e "$SC2PATH/maps" ] && [ ! -L "$SC2PATH/maps" ]; then
  ln -s Maps "$SC2PATH/maps"
fi
```

다음 명령으로 봇이 찾은 실행 파일과 맵 경로를 확인합니다.

```bash
python -c "from sc2.paths import Paths; from sc2 import maps; print(Paths.EXECUTABLE); print(maps.get('AbyssalReefLE').path)"
```

## 한 경기 실행

**터미널에서 결과만 확인할 때**는 [단일 경기 실행기](../wicked_zerg_challenger/run_single_game.py)를 사용합니다.
기본 제한 시간은 게임 시간으로 420초입니다.
아래 예시는 쉬움(Easy) 난이도 테란전을 최대 1,800초까지 진행합니다.

```bash
python wicked_zerg_challenger/run_single_game.py --map AbyssalReefLE --enemy-race Terran --difficulty Easy --time-limit 1800
```

**결과 JSON과 리플레이를 함께 저장할 때**는 [README의 한 경기 명령](../README.md#실제-경기-검증)을 사용하세요.
[여러 경기 실행기](../wicked_zerg_challenger/run_mass_test.py)로 보통(Medium) 난이도 테란전 한 경기를 치릅니다.

## 여러 경기 실행과 승률 판정

**테란전 10경기에서 승률 90% 이상인지 확인하기**

먼저 `--dry-run`으로 대전 순서와 맵 이름을 확인합니다.
이 단계에서는 게임을 실행하거나 결과를 저장하지 않습니다.

```bash
python wicked_zerg_challenger/run_mass_test.py --opponent Terran --difficulty Medium --games 10 --min-win-rate 90 --output test_results/medium-terran.json --dry-run
```

실제 측정 시 `--dry-run`을 뺍니다.
10경기를 모두 오류 없이 마치고 9승 이상을 거두면 통과합니다.

**종족별로 30경기씩 기록하기**

[로드맵](../ROADMAP.md)의 종족별 30경기를 한 번에 실행하려면 `--opponent`를 생략합니다.
총 90경기를 실행하므로 먼저 한 경기로 환경을 확인하세요.
이 예시는 승률을 기록하되 합격 기준은 적용하지 않습니다.

```bash
python wicked_zerg_challenger/run_mass_test.py --difficulty Medium --games 30 --output test_results/medium-all.json --replay-dir test_results/medium-all
```

| 옵션 | 동작 |
| --- | --- |
| `--opponent` | `Terran`, `Protoss`, `Zerg` 중 하나를 선택합니다. 생략하면 세 종족을 모두 상대합니다. |
| `--difficulty` | 난이도를 하나 지정합니다. 생략하면 `VeryEasy`, `Easy`, `Medium`, `MediumHard` 네 난이도로 진행합니다. |
| `--games` | 종족과 난이도의 **각 조합**에 적용할 경기 수입니다. 생략하면 조합별로 맵마다 한 경기씩 치릅니다. |
| `--maps` | 쉼표로 나열한 맵을 순서대로 돌아가며 사용합니다. |
| `--seed` | 첫 경기의 난수 시드입니다. 기본값은 0이며 경기마다 1씩 늘어납니다. |
| `--max-game-time` | 한 경기의 제한 시간입니다. 기본값은 게임 시간으로 1,800초입니다. |
| `--min-win-rate` | 전체 완료 경기의 승률 하한입니다. 0~100 사이의 값을 지정합니다. |
| `--output` | 결과 JSON의 저장 경로입니다. 같은 이름의 파일이 있으면 덮어씁니다. |
| `--replay-dir` | `game_0001.SC2Replay`부터 저장합니다. 이전 기록을 보존하려면 실행마다 새 폴더를 지정하세요. |

### 결과 JSON 읽기

| 확인할 내용 | 필드 | 해석 |
| --- | --- | --- |
| 개별 경기 | `games[].result` | `WIN`은 승리, `LOSS`는 패배, `TIE`는 무승부, `error`는 실행 오류입니다. |
| 완료 경기와 오류 | `completed_games`, `errors` | 승·패·무를 합산해 완료 경기 수를 구합니다. 실행 오류는 따로 셉니다. |
| 승률 | `win_rate` | 승수를 완료 경기 수로 나눈 백분율입니다. 완료 경기가 없으면 `null`입니다. |
| 조건별 결과 | `by_race`, `by_difficulty` | 종족별 집계와 난이도별 집계를 각각 확인합니다. |
| 실행 판정 | `status` | 모든 경기를 오류 없이 마치고 지정한 승률 하한을 충족하면 `passed`입니다. |

최소 승률을 지정하지 않으면 전패해도 모든 경기를 정상적으로 마쳤을 때 `passed`가 됩니다.
[테란전 보고서](reports/2026-12-29-terran.md)에서 이 경우를 확인할 수 있습니다.
`--min-win-rate`는 전체 승률에 적용됩니다.
종족별로 판정하려면 `--opponent`로 종족을 하나씩 지정해 따로 실행하세요.

`test_results/`는 Git 추적에서 제외합니다.
공개할 요약은 [검증 결과 관리](handover-claude-code.md#검증-결과-관리) 절차로 검토합니다.

## 대회용 패키지

[README의 빌드 명령](../README.md#대회용-파일-만들기)은 `dist/WickedZergBotPro_Arena.zip`을 만듭니다.
패키지에는 [진입점](../run.py), [봇 설정](../ladderbots.json), [의존성 목록](../requirements.txt)과 [허용 목록](../arena_sources.txt)에 명시된 파일이 들어갑니다.
실행 모듈을 추가할 때는 `wicked_zerg_challenger/` 기준 상대 경로를 허용 목록에 적습니다.

[전체 검증 명령](handover-claude-code.md#변경-전후-검증)은 임시 ZIP의 파일 목록과 각 파일의 내용을 원본과 대조합니다.
[GitHub Actions](https://github.com/sun475300-sudo/sc2-swarm-bot/actions/workflows/core-readiness.yml)의 `arena-bot-package`에서도 대회용 ZIP을 받을 수 있습니다. AI Arena 제출은 자동으로 진행하지 않습니다.
