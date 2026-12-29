# 개발 인수인계

[실행 안내](README.md) · [다음 작업](../ROADMAP.md#남은-일) · [브랜치와 보관 기록](BRANCH_POLICY.md) · [자동 검증](../.github/workflows/core-readiness.yml)

> **이전 저장소에서 JARVIS를 실행하는 경우**
> 2026년 12월 25일 정리 이후 `main`에는 JARVIS 실행 파일이 없습니다.
> Windows 시작 프로그램에서 이전 경로를 사용한다면 [project-jarvis](https://github.com/sun475300-sudo/project-jarvis)로 먼저 변경하세요.
> 봇을 별도 폴더에 내려받아도 됩니다.

## 변경 전후 검증

1. [개발 환경](../README.md#시작하기)을 준비합니다. `git status -sb`와 `git fetch --no-tags origin main`으로 작업 상태와 원격 변경을 확인합니다.
2. 버그를 재현하는 테스트를 작성합니다. [봇 테스트](../wicked_zerg_challenger/tests/)와 [저장소 도구 테스트](../tests/) 중 관련 폴더를 선택합니다.
3. `pnpm test <테스트 경로>`로 재현과 수정 결과를 확인합니다.
4. 아래 명령으로 전체 테스트와 패키지 검증을 실행합니다.

```bash
python .agents/skills/sc2-swarm-improve/scripts/verify.py
```

[검증 스크립트](../.agents/skills/sc2-swarm-improve/scripts/verify.py)는 `pnpm test`, 의존성, 문법과 이름 오류, 빈 로거 호출, Git 공백 오류를 확인합니다. 임시 대회용 ZIP의 파일 목록과 내용도 대조합니다.

Codex에서는 [개선 스킬](../.agents/skills/sc2-swarm-improve/SKILL.md)을 사용할 수 있습니다. GitHub 반영까지 요청할 때는 다음과 같이 입력합니다.

```text
$sc2-swarm-improve 새 보완점을 찾아 고치고 검증 후 GitHub에 올려줘
```

## 검증 결과 관리

| 파일 | 관리 방법 |
| --- | --- |
| `test_results/` | 로컬 대전 결과와 리플레이를 보관합니다. Git 추적 대상에서 제외합니다. |
| [medium-terran.json](../data/reports/medium-terran.json) | 공개할 중간 난이도 테란전 결과입니다. 원본의 커밋, 경기 조건과 승패는 유지합니다. 로컬 리플레이 경로는 `null`로 바꿉니다. |
| [readiness.json](../data/reports/readiness.json) | 자동 테스트와 경기 기록의 버전을 분리해 표시합니다. [생성 스크립트](../scripts/update_readme_status.py)가 갱신합니다. |
| [README의 현재 상태](../README.md#현재-상태) | `VERIFIED-STATUS` 표시 사이를 자동으로 교체합니다. 설명과 문서 링크는 표시 밖에 적습니다. |

[GitHub Actions](https://github.com/sun475300-sudo/sc2-swarm-bot/actions/workflows/core-readiness.yml)는 매일 한국 시간 오전 3시에 실행하도록 예약돼 있습니다. `main`에 코드를 올리거나 수동으로 실행해도 검증합니다. 마크다운과 `data/reports/`만 바뀐 푸시는 자동 실행을 건너뜁니다.

- 자동 테스트는 저장된 경기 기록을 대조합니다. 실제 게임은 [별도 명령](README.md#여러-경기-실행과-승률-판정)으로 실행합니다.
- 경기 기록의 `source_commit`이 검사 대상과 다르면 이전 기록으로 표시합니다. `source_dirty`가 참이면 미커밋 변경을 포함한 기록으로 표시합니다.
- 검증이 끝나기 전에 `main`이 바뀌면 상태표 게시를 건너뜁니다. 푸시 직전에는 원격 변경을 확인하고, 게시 후에는 두 작업 `verify`와 `publish-status`의 결과를 확인합니다.
- [대회 패키지](README.md#대회용-패키지)와 테스트 근거는 각각 `arena-bot-package`, `core-test-evidence`에 보관합니다.

## 수정 시 확인할 경계

| 영역 | 확인할 사항 |
| --- | --- |
| 전략과 방어 | [전략 관리](../wicked_zerg_challenger/strategy_manager.py)가 러시 여부를 판단하고 [방어 조정](../wicked_zerg_challenger/defense_coordinator.py)이 위협 단계를 관리합니다. |
| 일꾼과 전투 | 공격받은 일꾼의 이동은 [전투 관리](../wicked_zerg_challenger/combat_manager.py)에서 처리합니다. 정찰에 배정한 유닛의 역할도 확인합니다. |
| 생산과 학습 | [local_training](../wicked_zerg_challenger/local_training/)에는 실제 경기에서 사용하는 생산·경제 모듈도 있습니다. 학습 데이터와 실행 모듈을 구분합니다. |
| 선택 기능 | [Rust 가속](../rust_accel/) 없이도 봇이 동작합니다. 선택 모듈과 누락된 의존성은 [가져오기 검사](../wicked_zerg_challenger/tests/test_imports_resolve.py)에서 확인합니다. |
| 보관 기록 | 이전 설정과 비밀 파일을 보호하는 [.gitignore](../.gitignore) 항목을 유지합니다. 브랜치별 고유 커밋과 보관 태그는 [브랜치 안내](BRANCH_POLICY.md)에서 확인합니다. |

2026년 12월 25일 당시의 수정 내역과 운영 메모는 [이전 인수인계 문서](https://github.com/sun475300-sudo/sc2-swarm-bot/blob/df87785ac34e7c53142fc4f9f60f4b235df0169b/docs/handover-claude-code.md)에 보관돼 있습니다.
