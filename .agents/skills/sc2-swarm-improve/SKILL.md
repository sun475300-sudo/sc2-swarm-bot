---
name: sc2-swarm-improve
description: sun475300-sudo/sc2-swarm-bot의 새 보완점 찾기, 버그 재현과 수정, 검증 후 GitHub main 업로드에 사용한다. SC2 봇을 계속 개선하거나 이전 점검을 이어 달라는 요청도 포함한다. 다른 저장소, 순위 조회, AI Arena 제출에는 사용하지 않는다.
---

# SC2 저그 봇 개선

한 번에 하나의 원인을 재현하고 고친 뒤 검증 결과를 남긴다. 사용자가 여러 차례 요청하면 매번 원격 상태부터 다시 확인한다. 예약 실행에서는 한 회를 완료하고 다음 실행은 기존 일정에 맡긴다.

## 시작

1. `git status --short --branch`와 `git remote get-url --push origin`으로 작업 상태와 대상을 확인한다. 대상은 [sc2-swarm-bot](https://github.com/sun475300-sudo/sc2-swarm-bot)의 `main`이다. 예전 이름 `Swarm-control-in-sc2bot`은 같은 저장소로 연결되는지 확인한다.
2. `git fetch --no-tags origin main` 후 최신 `origin/main`에서 시작한다. 기존 변경이나 로컬 전용 커밋이 있으면 `git worktree add --detach <새-작업-경로> origin/main`으로 분리한다. 사용자 변경은 그대로 둔다.
3. 적용되는 `AGENTS.md`, `docs/BRANCH_POLICY.md`, 최근 커밋, GitHub Actions 실패 내역과 `data/reports/readiness.json`을 확인한다. 보고서의 `source_commit`과 검사할 코드를 구분한다.
4. Python 가상환경을 활성화한다. 새 환경은 저장소 밖에서 `python -m venv <경로>`로 만들고 활성화 후 `python -m pip install -r requirements-dev.txt`로 준비한다. Node 명령은 pnpm만 사용하고 TypeScript는 strict를 유지한다.

## 재현과 수정

- 최근에 다룬 항목과 다음 후보를 대조한다. 실제 오류, 경기 기록과 실패 테스트에서 영향과 재현성이 높은 문제를 고른다. 구체적인 증거가 없으면 원인을 더 조사하고 임의의 수치 조정이나 빈 커밋은 생략한다.
- 생산과 Atlas 오프닝은 같은 프레임의 자원·보급·명령 실패를, 정찰과 전투는 역할 변경·후퇴·목표 소실을, 기록과 패키지는 학습 데이터와 실전 데이터의 분리를 살핀다.
- 분석만 요청받았으면 발견 내용, 근거와 수정 제안을 보고하고 끝낸다.
- `tests/` 또는 `wicked_zerg_challenger/tests/`에서 가장 가까운 테스트를 찾아 실패를 재현한다. `pnpm test <테스트 경로>`로 실패 원인을 확인한 후 작은 함수 단위로 수정한다. 기존 테스트의 검증 강도와 프로젝트 스타일을 유지한다.

## 전체 검증

저장소 루트에서 실행한다.

```bash
python .agents/skills/sc2-swarm-improve/scripts/verify.py
```

이 명령은 `pnpm test` 전체, 의존성, 문법·이름 오류, 빈 로거 호출, Git 공백 오류, 임시 대회 ZIP의 무결성과 파일 구성을 확인한다. 실패 원인을 수정하고 다시 전체 검증한다. 환경 문제로 검증이 불가능하면 미검증 부분을 기록하고 업로드를 보류한다. 새 실행 모듈은 `arena_sources.txt` 포함 여부도 확인한다.

## GitHub 반영

1. 사용자 또는 예약 작업이 업로드를 요청한 경우에 진행한다. `git status --short`, `git diff`로 변경을 검토하고 이번 파일만 `git add -- <파일들>`로 지정한다. 비밀값, 리플레이, 학습 데이터, 로그, 생성한 ZIP은 제외한다. `git diff --cached --stat`과 `git diff --cached --check`를 확인한다.
2. `git fetch --no-tags origin main`으로 원격을 다시 확인한다. 새 커밋이 있으면 최신 기준에 이번 수정만 통합하고 전체 검증을 반복한다. 충돌한 사용자 작업을 덮어쓰거나 강제로 푸시하지 않는다.
3. 원인을 설명하는 커밋을 만들고 `git push origin HEAD:refs/heads/main`으로 반영한다. 푸시가 거절되면 원격 변경부터 다시 확인한다. AI Arena에는 제출하지 않는다.
4. `git fetch --no-tags origin main`과 `git merge-base --is-ancestor HEAD origin/main`으로 원격 반영을 확인한다. 푸시한 SHA에 해당하는 GitHub Actions 결과와 `arena-bot-package`를 확인한다. 자동으로 추가되는 문서 커밋은 별도로 구분한다.

수정 파일과 이유를 먼저 제시하고 재현 결과, 테스트 수, 커밋과 CI 링크, 남은 문제 또는 다음 후보를 한국어로 간결히 보고한다. 모의 시험과 실제 SC2 경기 결과를 구분한다.
