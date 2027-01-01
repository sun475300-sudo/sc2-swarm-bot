# Swarm Control 문서 안내

처음 실행한다면 [설치와 자동 테스트](../README.md#시작하기)부터 진행하세요.
아래 명령은 가상 환경을 활성화한 뒤 저장소 최상위 폴더에서 실행합니다.

| 할 일 | 문서와 파일 |
| --- | --- |
| 내장 AI와 대전하기 | [엔진과 맵 준비](#엔진과-맵-준비) · [한 경기 실행](#한-경기-실행) · [여러 경기 실행](#여러-경기-실행과-승률-판정) |
| 중간 난이도부터 100경기씩 검증하기 | [8단계 시험 계획과 승급 기준](SC2_DIFFICULTY_PLAN.md) · [시작과 재개](#난이도별-100경기-검증) · [실제 결과](reports/sc2-difficulty.md) |
| CheatInsane 80승 검증 절차 | [종족별 개선 순서, 같은 시드 비교와 정식 승급 절차](CHEATINSANE_IMPROVEMENT_PLAN.md) · [우선순위와 후속 과제](../ROADMAP.md#남은-일) |
| CheatInsane 승급 버전 재검증 | [새 시드 100경기](reports/2027-01-01-insane-confirmation.md) · [경기별 자료](../data/reports/2027-01-01-insane-confirmation.json) |
| CheatInsane 승급 후 개선 | [패배 34건 분석과 새 200경기 사전 배정](CHEATINSANE_AFTER_PROMOTION.md) |
| CheatInsane 1만 경기 장기 검증 | [누적 기록과 시간 예측](reports/cheatinsane-campaign.md) · [첫 구간의 패인](reports/2027-01-01-cheatinsane.md) · [실행과 재개](SC2_LONG_CAMPAIGN.md) · [경기별 결과와 리플레이 해시](../data/reports/long-campaign/s1/) |
| 관문 정찰과 저그전 광물 지대 방어 | [80쌍의 재대전](reports/2027-01-01-insane-scout.md) · [160경기 비교 자료](../data/reports/2027-01-01-insane-scout.json) |
| 바퀴 소굴의 건설 실패와 재시도 | [건설 지연 원인과 첫 바퀴 생산](reports/2027-01-01-insane-recovery.md) · [8쌍의 재대전 자료](../data/reports/2027-01-01-insane-recovery.json) |
| 수정탑 파괴 후 증원과 저그전 호위 | [56개 시드에서 재대전](reports/2027-01-01-insane-followup.md) · [112경기 비교 자료](../data/reports/2027-01-01-insane-followup.json) |
| 첫 저글링 증원과 수정탑 파괴 뒤 교전 | [52개 시드에서 재대전](reports/2027-01-01-insane-reinforcements.md) · [104경기 비교 자료](../data/reports/2027-01-01-insane-reinforcements.json) |
| 첫 교전에서 수정탑과 해병에 대응하기 | [프로토스·테란전 재대전](reports/2027-01-01-insane-opening.md) · [실제 60경기 근거](../data/reports/2027-01-01-insane-opening.json) |
| 패인을 고친 뒤 같은 조건으로 재대전 | [바퀴 증원, 공중 전환, 테란전 방어](reports/2027-01-01-insane-rematches.md) · [경기별 비교 수치](../data/reports/2027-01-01-insane-rematches.json) |
| CheatMoney 평가와 재검증 | [승급 100경기](../data/reports/difficulty/s1/07-CheatMoney-00.json) · [후반 생산 수정과 새 시드 검증](reports/2026-12-30-cheatmoney.md#저그전-후반-생산과-재검증) · [버전별 경기 기록](../data/reports/2026-12-30-cheatmoney-comparison.json) · [저그전 한 경기](../README.md#cheatmoney-저그전-한-경기) |
| 테란전 첫 확장과 새 시드 검증 | [전략 수정 전후와 추가 100경기](reports/2027-01-01-terran.md) · [일꾼·교전 수치와 결과](../data/reports/2027-01-01-terran.json) |
| 승패와 승률 확인하기 | [결과 JSON 읽기](#결과-json-읽기) · [초기 테란전 2경기](../data/reports/medium-terran.json) |
| 테란전 비교하기 | [첫 테란전](reports/2026-12-29-terran.md) · [정찰 판단 수정 전후](reports/2026-12-29-scout.md) · [일꾼 대피와 전차 피해](reports/2026-12-29-workers.md) · [궤멸충 생산과 여왕 명령](reports/2026-12-29-tanks.md) |
| 자동 테스트 결과 확인하기 | [검사 대상과 결과](../data/reports/readiness.json) · [README 상태표](../README.md#자동-검사와-초기-테란전-기록) |
| 초반 운영 살펴보기 | [산란못 압박과 전환](../README.md#내장-ai-평가용-오프닝) · [Atlas 관찰 기준](ATLAS.md) · [경기별 측정값](atlas-observations.csv) · [오프닝 코드](../wicked_zerg_challenger/strategy/atlas_opening.py) |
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

**결과 JSON과 리플레이를 함께 저장할 때**는 [README의 테란전 한 경기 명령](../README.md#테란전-한-경기)을 사용하세요.
[여러 경기 실행기](../wicked_zerg_challenger/run_mass_test.py)로 보통(Medium) 난이도 테란전 한 경기를 치릅니다.

### CheatMoney 저그전 70131 재대전

[후반 생산 문제를 확인한 경기](reports/2026-12-30-cheatmoney.md#10분-이후-바퀴를-생산하지-않은-이유)와 같은 상대, 시드, 맵과 시간 제한으로 현재 코드를 실행합니다. 이전 기록을 보존하려면 출력 폴더 두 곳에 새 경로를 지정하세요.

```bash
python wicked_zerg_challenger/run_mass_test.py --opponent Zerg --difficulty CheatMoney --opening pool-pressure --maps AbyssalReefLE --games 1 --seed 70131 --max-game-time 1800 --output test_results/cheatmoney-70131/result.json --replay-dir test_results/cheatmoney-70131
```

시드가 같아도 전투와 생산 순서가 달라질 수 있습니다. 10분 시점에 완성된 건물과 11분 이후 바퀴 생산량을 함께 확인하세요. 단독 재대전 성적은 승급 평가에 합산하지 않습니다.

## 여러 경기 실행과 승률 판정

아래 두 예시는 단독 진단용입니다. 난이도 승급은 [100경기 검증 실행기](#난이도별-100경기-검증)에서만 판정합니다.

**테란전 10경기에서 승률 80% 이상인지 확인하기**

먼저 `--dry-run`으로 대전 순서와 맵 이름을 확인합니다.
이 단계에서는 게임을 실행하거나 결과를 저장하지 않습니다.

```bash
python wicked_zerg_challenger/run_mass_test.py --opponent Terran --difficulty Medium --games 10 --min-win-rate 80 --output test_results/medium-terran.json --dry-run
```

실제 측정 시 `--dry-run`을 뺍니다.
10경기를 모두 오류 없이 마치고 8승 이상을 거두면 통과합니다.

**종족별로 30경기씩 기록하기**

종족별로 30경기를 한 번에 실행하려면 `--opponent`를 생략합니다.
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

## 난이도별 100경기 검증

[상세 계획서(PDF)](SC2_DIFFICULTY_PLAN.pdf) · [MediumHard 1차 중간 분석](reports/2026-12-29-mediumhard.md) · [프로토스전 증원 수정 전후 비교](reports/2026-12-30-reinforcements.md) · [CheatVision 바퀴 대응과 100경기 검증](reports/2026-12-30-cheatvision.md) · [CheatMoney 100경기와 수정 전후 비교](reports/2026-12-30-cheatmoney.md) · [확정 결과](reports/sc2-difficulty.md) · [오프라인 결과표(HTML)](../data/reports/sc2-difficulty.html)

[검증 실행기](../wicked_zerg_challenger/run_training_loop.py)는 Medium에서 시작합니다. `AbyssalReefLE`에서 `pool-pressure` 오프닝으로 각 종족과 33경기씩 치릅니다. 남은 한 경기의 상대는 난이도에 따라 테란, 저그, 프로토스 순으로 바뀝니다. CheatVision에서는 프로토스, CheatMoney에서는 테란을 34번 상대합니다. 나머지 두 종족과는 각 33경기를 치릅니다. 100경기 전체에서 80승 이상이면 다음 단계로 넘어갑니다. 패배와 무승부는 각각 한 경기로 셉니다. 마지막 CheatInsane도 같은 기준으로 판정합니다.

`requirements-dev.txt`를 설치한 가상 환경에서 `SC2PATH`와 맵을 확인하세요. 검증할 봇의 Git 작업 트리는 깨끗하게 유지합니다. 다음 명령은 순서대로 편성 확인, Medium까지 실행, 결과 재검증, 마지막 난이도까지 이어서 실행하는 예입니다.

```bash
python wicked_zerg_challenger/run_training_loop.py --dry-run
python wicked_zerg_challenger/run_training_loop.py --workers 4 --through Medium
python wicked_zerg_challenger/run_training_loop.py --audit-only --through Medium
python wicked_zerg_challenger/run_training_loop.py --workers 4
```

- `--through`는 이번 실행의 마지막 난이도입니다. 시작 단계를 건너뛸 수 없습니다. 동시 경기 수의 기본값은 1이며 병렬 실행은 같은 단계 안에서만 합니다.
- `--output-dir`의 기본값은 `test_results/trials`입니다. 단계와 시도별 `plan.json`, 개별 경기의 `result.json`·`match.log`·리플레이, 집계한 `summary.json`을 함께 보존하세요. 원본 파일은 Git에 올리지 않습니다.
- 중단 뒤 같은 명령을 실행하면 원본에서 승패를 다시 계산하고 미완료 경기만 같은 번호와 시드로 재시도합니다. 실행기와 다른 커밋의 봇을 검증할 때는 `--bot-root`로 해당 커밋을 체크아웃한 저장소의 루트를 지정합니다.
- 경기 실행 후 120초와 240초에 같은 초기화 상태로 멈춰 있으면 실행기가 해당 SC2 엔진을 확인합니다. 경기 시작·결과·리플레이가 없고 실행기의 자식 프로세스가 SC2 엔진 하나일 때만 이를 종료합니다. 해당 실행 기록을 보존하고 같은 번호와 시드로 한 번만 자동 재시도합니다. 이미 시작한 경기는 기존 게임 시간 제한 1,800초를 적용합니다.
- 경기 생성 전에 로컬 SC2 API가 연결 요청에 HTTP 404를 반환한 경우에도 같은 경기를 한 번만 다시 실행합니다. 실행 로그와 결과 파일의 오류가 일치하고 시작 기록과 리플레이가 없어야 합니다. 실패한 시도는 보존하고 완료된 경기만 승률에 반영합니다.
- 결과와 리플레이가 맞지 않으면 중지합니다. 두 플레이어 모두 `Undecided`인 리플레이는 엔진 로그에서 패배나 무승부를 확인할 수 있어야 합니다. 승리로 인정하지 않습니다.
- 100경기에서 80승에 못 미치면 그 단계에서 멈춥니다. 패인을 고친 뒤 새 커밋에서 `--retry-failed`를 추가해 같은 난이도의 새 100경기를 시작합니다. 이전 표본과 섞지 않습니다.
- `--audit-only`는 경기를 실행하지 않습니다. 종료 코드 0은 지정 단계까지 통과, 1은 미완료 또는 기준 미달, 2는 실행 오류 또는 근거 불일치입니다. `--dry-run`은 편성만 확인하고 0을 반환합니다.

### 새 시드로 최종 버전 확인하기

기본 시험 번호는 1입니다. 같은 시드를 다시 쓰면 수정 중 이미 확인한 상대와 재대결할 수 있습니다. 버전을 고정한 뒤 별도 폴더에서 `--series 2`를 지정하면 전체 8단계를 다시 Medium부터 시험합니다. 2번 시험은 기본 시드에 100,000을 더합니다. Medium의 첫 표본은 110000~110099, CheatInsane은 180000~180099입니다. 같은 번호와 폴더를 사용해 재개하고 검증하세요.

```bash
python wicked_zerg_challenger/run_training_loop.py --series 2 --dry-run
python wicked_zerg_challenger/run_training_loop.py --series 2 --output-dir test_results/series2 --workers 4
python wicked_zerg_challenger/run_training_loop.py --series 2 --output-dir test_results/series2 --audit-only
```

시험 번호는 매번 새로 시작하는 전체 8단계 검증을 구분합니다. 미달한 단계를 고친 뒤에는 원래 시험 번호와 폴더를 유지하고 `--retry-failed`를 사용하세요. 서로 다른 시험의 승수를 합해 통과로 판정하지 않습니다.

## 대회용 패키지

[README의 빌드 명령](../README.md#대회용-파일-만들기)은 `dist/WickedZergBotPro_Arena.zip`을 만듭니다.
패키지에는 [진입점](../run.py), [봇 설정](../ladderbots.json), [의존성 목록](../requirements.txt)과 [허용 목록](../arena_sources.txt)에 명시된 파일이 들어갑니다.
실행 모듈을 추가할 때는 `wicked_zerg_challenger/` 기준 상대 경로를 허용 목록에 적습니다.

[전체 검증 명령](handover-claude-code.md#변경-전후-검증)은 임시 ZIP의 파일 목록과 각 파일의 내용을 원본과 대조합니다.
[GitHub Actions](https://github.com/sun475300-sudo/sc2-swarm-bot/actions/workflows/core-readiness.yml)의 `arena-bot-package`에서도 대회용 ZIP을 받을 수 있습니다. AI Arena 제출은 자동으로 진행하지 않습니다.
