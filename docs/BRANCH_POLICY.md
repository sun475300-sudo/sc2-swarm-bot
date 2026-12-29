# 브랜치와 보관 기록

개발과 배포의 기준은 `main`입니다. 원격에 남은 작업 브랜치와 보관 태그는 별도로 관리합니다.

## 원격 브랜치 점검

2026년 12월 29일 [`df87785`](https://github.com/sun475300-sudo/sc2-swarm-bot/commit/df87785ac34e7c53142fc4f9f60f4b235df0169b) 기준으로 원격 작업 브랜치 9개를 대조했습니다. 6개는 마지막 커밋까지 `main` 이력에 포함됐습니다. 아래 3개에는 각각 고유 커밋 1개가 있습니다.

| 작업 브랜치 | 고유 커밋 | 검토할 변경 |
| --- | --- | --- |
| `fix/arena-guards-20261227` | [`f0eb516`](https://github.com/sun475300-sudo/sc2-swarm-bot/commit/f0eb516f53e75bc9bcf2aa395605cbdddcb0a581) | 중립 유닛 인식, 기지가 없을 때의 후퇴, 방어 건물 건설 조건 |
| `fix/defense-timeout-20261227` | [`cec648d`](https://github.com/sun475300-sudo/sc2-swarm-bot/commit/cec648d8bee325e3a4998c591cb9ed01ccf2505c) | 방어 모드 해제가 연속으로 발생하는 상황 |
| `fix/queen-inject-single-20261227` | [`1c631ff`](https://github.com/sun475300-sudo/sc2-swarm-bot/commit/1c631fff29cfb85f0b2a1cbcb6dbee1bca21eab8) | 한 번의 처리에서 같은 여왕에게 내리는 중복 애벌레 생성 명령 |

<details>
<summary>기준 커밋의 이력에 포함된 브랜치 6개</summary>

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
