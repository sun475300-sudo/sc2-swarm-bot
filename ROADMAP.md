# 구현 상태와 남은 일

목표는 내장 AI의 보통(Medium) 난이도에서 승률 90% 이상을 기록하고 AI Arena에 출전하는 것입니다.

[실전 기록](#실전-검증-현황) · [다음 작업](#남은-일) · [구현 상태](#구현-상태) · [이전 기록](#이전-버전의-실제-경기-기록)

## 실전 검증 현황

2026년 12월 29일 [정찰 판단](docs/reports/2026-12-29-scout.md)과 [일꾼 대피](docs/reports/2026-12-29-workers.md)를 수정한 뒤 전차 대응, 여왕 명령, 경기 기록, 진형과 정찰 경로를 점검했습니다. 아래는 [`bd53ff3`](https://github.com/sun475300-sudo/sc2-swarm-bot/commit/bd53ff3cc53f7e2c2ce4cbb95f4cc0e1fa808a8b)의 결과입니다.

| 상대 | 조건 | 실행 결과 | 다음 확인 사항 |
| --- | --- | --- | --- |
| 테란 | Medium · Abyssal Reef LE · 시드 0, 1 | 2경기 완료, 0승 2패 · [단계별 비교](docs/reports/2026-12-29-tanks.md) | 시드 0의 일꾼 대피와 시드 1의 해병·불곰 교전 |
| 프로토스 | Medium | 이 버전의 경기 기록 없음 | 첫 경기 실행과 결과 저장 |
| 저그 | Medium | 이 버전의 경기 기록 없음 | 첫 경기 실행과 결과 저장 |

[Atlas 리플레이 48건](docs/ATLAS.md)은 초반 전략을 정할 때 참고한 다른 봇의 승리 기록입니다. 이 봇의 승률을 계산할 때는 제외합니다.

## 남은 일

| 순서 | 할 일 | 확인 방법 |
| --- | --- | --- |
| 1 | 공성 전차 앞 일꾼 대피와 보병전 손실 점검 | [최종 두 경기](docs/reports/2026-12-29-tanks.md#다음에-확인할-교전)에서 시드 0은 16분 18초부터 약 31초간 공성 전차에 일꾼 29기를 잃었습니다. 시드 1은 15분 이후 해병·불곰에 저글링 161기를 잃었습니다. 첫 피해 시점과 대피·집결 명령을 대조합니다. |
| 2 | 나머지 두 종족과 한 경기씩 실행 | 프로토스전과 저그전에서 경기 종료 값과 리플레이 저장을 확인합니다. |
| 3 | 긴급 방어와 병력 배치 점검 | 위협 단계, 저글링 생산, 가시 촉수 건설, 확장 기지 피해를 함께 기록합니다. [방어 설정](wicked_zerg_challenger/config/unit_configs.py)의 `DefenseConfig`를 검토합니다. |
| 4 | 종족별 30경기로 승률 측정 | [실행 안내](docs/README.md#여러-경기-실행과-승률-판정)에 따라 버전과 맵을 고정합니다. 종족별 승·패·무와 실행 오류를 나눠 집계합니다. |
| 5 | 주문 유닛 제어 방식 비교 | [호출부](wicked_zerg_challenger/bot_step_integration.py)의 `SpellcasterAutomation`과 [정의](wicked_zerg_challenger/spellcaster_automation.py)의 `SpellCasterAutomation`이 다릅니다. [현재 처리 경로](wicked_zerg_challenger/spell_unit_manager.py)와 같은 조건에서 비교합니다. |
| 6 | AI Arena 출전 준비 | 시즌 맵과 서버 접속을 확인합니다. 기존 문서의 프레임당 320ms 제한도 출전 시즌 규정과 대조합니다. [기존 통계 페이지](https://aiarena.net/competitions/stats/3116/overview/winsbytime)의 대상 봇도 확인합니다. |

장기 과제에는 Elite AI 상대 승률 50%, 셀프플레이 학습, Rust 가속 확대와 군집 제어의 드론 관제 연구 적용이 있습니다.

## 구현 상태

아래 항목은 코드와 테스트에서 확인한 기능입니다. 2026년 12월 25일에는 위협 단계와 긴급 생산의 연결을 복구했습니다. 경기에서의 효과는 개별 실험으로 확인합니다.

| 분야 | 확인한 기능 | 주요 파일 |
| --- | --- | --- |
| 초반 운영 | Atlas 관찰값을 활용한 종족별 생산 순서, 위협 시 전략 전환 | [오프닝](wicked_zerg_challenger/strategy/atlas_opening.py) · [테스트](wicked_zerg_challenger/tests/test_atlas_opening.py) |
| 방어 | 일꾼 견제·드롭·프록시·올인 대응, 위협별 긴급 생산과 확장 중단 | [기지 방어](wicked_zerg_challenger/combat/base_defense.py) · [방어 조정](wicked_zerg_challenger/defense_coordinator.py) · [공유 상태](wicked_zerg_challenger/blackboard.py) |
| 정찰 | 대군주·저글링 순찰, 상대 빌드 인식, 공중·은폐 경보 | [정찰](wicked_zerg_challenger/scouting_system.py) · [정보 분석](wicked_zerg_challenger/intel_manager.py) |
| 경제 | 일벌레 수, 가스 채취 시점, 애벌레와 자원 분배 | [경제 관리](wicked_zerg_challenger/economy_manager.py) |
| 전투 | 잠복과 집중 공격, 진형, 다방향 공격, 고급 제어 연속 실패 시 기본 제어 전환 | [전투 관리](wicked_zerg_challenger/combat_manager.py) · [기본 제어](wicked_zerg_challenger/micro_controller.py) · [전환 테스트](wicked_zerg_challenger/tests/test_micro_recovery.py) |
| 학습 | 난이도 조절, 셀프플레이, 계층 강화학습. 전투 강화학습은 기본 비활성화(`use_rl_micro = False`) | [학습 모듈](wicked_zerg_challenger/local_training/) · [난이도](wicked_zerg_challenger/difficulty_progression.py) |
| 구조 | 매니저 등록, 거리 캐시와 실행 주기 관리 | [핵심 모듈](wicked_zerg_challenger/core/) · [공통 도구](wicked_zerg_challenger/utils/) |
| 대회 | AI Arena 진입점과 배포용 ZIP 생성 | [진입점](run.py) · [패키지 생성](create_arena_package.py) |

## 이전 버전의 실제 경기 기록

2026년 3~5월에 PC에서 내장 AI와 치른 95경기입니다. 난이도 기록이 없어 Medium 승률 산정에서 제외합니다.

| 상대 | 승 | 패 | 무 | 승률 |
| --- | ---: | ---: | ---: | ---: |
| 테란 | 8 | 36 | 0 | 18% |
| 프로토스 | 3 | 36 | 2 | 7% |
| 저그 | 6 | 4 | 0 | 60% |
| 합계 | 17 | 76 | 2 | 18% |

원본은 정리 전 커밋의 [저장소 경기 폴더](https://github.com/sun475300-sudo/sc2-swarm-bot/tree/c28015bba1dc650eb10dc48bb02cb3461ed8901f/data/games)와 [봇 경기 폴더](https://github.com/sun475300-sudo/sc2-swarm-bot/tree/c28015bba1dc650eb10dc48bb02cb3461ed8901f/wicked_zerg_challenger/data/games)에 있습니다. 당시에는 기지 앞 적 병력에 따른 위협 단계가 갱신되지 않았습니다.

[난이도 기록](wicked_zerg_challenger/local_training/data/difficulty_progression.json)의 프로토스 Medium 0승 29패는 승리를 기록하지 못하던 시기의 값입니다. 이 수치도 승률 산정에서 제외합니다.

파일별 구현 지시는 [이전 로드맵](https://github.com/sun475300-sudo/sc2-swarm-bot/blob/c28015bba1dc650eb10dc48bb02cb3461ed8901f/ROADMAP.md)에서 확인할 수 있습니다.
