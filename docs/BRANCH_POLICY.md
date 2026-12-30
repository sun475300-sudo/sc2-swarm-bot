# 브랜치와 보관 기록

개발과 배포의 기준은 `main`입니다. 원격에 남은 작업 브랜치와 보관 태그는 별도로 관리합니다.

## 원격 브랜치 점검

2026년 12월 30일 [`9fd04cd`](https://github.com/sun475300-sudo/sc2-swarm-bot/commit/9fd04cd55582b70f80aa6a82d662125f814e92d4) 기준으로 원격 작업 브랜치 9개의 마지막 커밋이 모두 `main` 이력에 포함됐습니다. 이전 점검에서 고유 커밋이 남아 있던 3개를 병합했습니다. 원격 브랜치와 보관 태그 540개는 유지했습니다.

| 작업 브랜치 | 원본 커밋 | 병합 커밋 | 반영한 내용 |
| --- | --- | --- | --- |
| `fix/arena-guards-20261227` | [`f0eb516`](https://github.com/sun475300-sudo/sc2-swarm-bot/commit/f0eb516f53e75bc9bcf2aa395605cbdddcb0a581) | [`8a716f5`](https://github.com/sun475300-sudo/sc2-swarm-bot/commit/8a716f56fba0a87fc77546c1258f38cdd8d68676) | 미등록 중립 유닛을 건너뛰고, 기지가 없으면 후퇴 명령을 보류합니다. 방어 건물은 산란못 완성을 기다리고 건설 실패 시 다시 시도합니다. |
| `fix/defense-timeout-20261227` | [`cec648d`](https://github.com/sun475300-sudo/sc2-swarm-bot/commit/cec648d8bee325e3a4998c591cb9ed01ccf2505c) | [`ae24195`](https://github.com/sun475300-sudo/sc2-swarm-bot/commit/ae24195ddf4e6d1695ee6b65b7bed8200a2c3e6e) | 방어 시작, 마지막 공격, 직전 자동 해제 중 가장 최근 시각부터 120초를 셉니다. 새 경기에서 세 시각을 초기화합니다. |
| `fix/queen-inject-single-20261227` | [`1c631ff`](https://github.com/sun475300-sudo/sc2-swarm-bot/commit/1c631fff29cfb85f0b2a1cbcb6dbee1bca21eab8) | [`9fd04cd`](https://github.com/sun475300-sudo/sc2-swarm-bot/commit/9fd04cd55582b70f80aa6a82d662125f814e92d4) | 두 관리자가 애벌레 생성 명령을 공유하는 기존 방식을 유지했습니다. 중복 배정, 여분의 여왕 선택, 다음 호출에서의 재사용 등 5개 검사를 통합했습니다. |

<details>
<summary>병합 전부터 이력에 포함된 작업 브랜치 6개</summary>

- `claude/amazing-ride-axoais`
- `claude/project-thread-fhdhgl`
- `claude/project-thread-kzphuj`
- `docs/windows-quick-start`
- `fix/training-network-and-scout-lings`
- `fix/unit-roles-scouting`

</details>

브랜치가 바뀌었을 수 있으므로 정리 전에 다시 비교하세요. 다음 명령은 특정 브랜치에만 있는 커밋과 변경 파일을 보여 줍니다.

```bash
git fetch --no-tags origin main
git fetch --no-tags origin refs/heads/fix/defense-timeout-20261227
git log --oneline origin/main..FETCH_HEAD
git diff --stat origin/main...FETCH_HEAD
```

## 정리 전 파일 되살리기

2026-12-25에 봇이 쓰지 않는 파일 2,458개를 지웠습니다. 지우기 직전 상태는 커밋 [`c28015bb`](https://github.com/sun475300-sudo/sc2-swarm-bot/tree/c28015bba1dc650eb10dc48bb02cb3461ed8901f)입니다.

아래 예시는 예전 로드맵을 화면에 표시하고 저장소 밖에 ZIP으로 복사합니다. 필요한 파일이나 폴더에 맞춰 마지막 경로를 바꾸세요.

```bash
git show c28015bba1dc650eb10dc48bb02cb3461ed8901f:ROADMAP.md
git archive --format=zip -o ../sc2-former-roadmap.zip c28015bba1dc650eb10dc48bb02cb3461ed8901f ROADMAP.md
```

| 지운 것 | 지금 쓰는 곳 |
| --- | --- |
| JARVIS 봇, MCP 서버, 거래 모듈 | [project-jarvis](https://github.com/sun475300-sudo/project-jarvis) |
| `sc2-ai-dashboard/`, `jarvis-diary/` | 같은 이름의 별도 저장소 |
| `sc2-mobile-app/`, `android_app/`, `monitoring/mobile_app_android/` | 이 커밋에만 있음 |
| `agent_inspector.py`, `integration_hub.py`, `voice_trading.py`, `notion_integration.py`, `mobile_api.py`, `sc2_coach.py`, `sc2_mcp_server.py`, `llm_trade_advisor.py`, `location_mcp_server.py`, `web_dashboard.py` 등 루트의 JARVIS 보조 파일 | 이 커밋에만 있음 |
| 언어·도구 예제 폴더, 실행 기록, 예전 보고서 | 이 커밋에만 있음 |
| 이어서 지운 미사용 모듈과 전용 시험 58개 (`combat/`의 15개, `monitoring/` 전체, `scripts/consolidate_branches.py` 등) | 이 커밋에만 있음 |

## 옛 브랜치 찾기

2026-10-30에 브랜치 540개를 `archive/2026-10-30/<이전 브랜치 이름>` 태그로 옮겼습니다. `main`에 합쳐지지 않은 커밋도 이 태그에 있으므로 지우지 마세요.

```bash
git fetch origin refs/tags/archive/2026-10-30/claude/cool-edison-RCIW1
git log --oneline origin/main..FETCH_HEAD
```
