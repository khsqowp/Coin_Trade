# 병렬 연구 계획 CODEX × AGY (2026-12-04, 모체 에이전트 coin-trade-64 작성)

사용자 지시(2026-12-04): CODEX와 AGY가 서로 겹치지 않게 대규모 연구를 병렬로 한다. 범위는 사전등록 초안 → 고정 → 러너 → TRAIN 1회까지. 기록은 서버 저장소에만 남긴다. 돈이 드는 일은 금지다(D10 구매·유료 API·AWS 금지). 이 계획은 G 통과를 주장하지 않는다.

## 0. 공통 규칙 (모든 레인, 위반 시 즉시 중단)
1. 시작 전 읽기: `docs/OPERATING_MANUAL.md`, `AGENTS.md`, `docs/STORAGE_RULES.md`, `scratchpad/strategy_bt/orderblock_loop/STATUS.md` 맨 위 가이드와 꼬리 40줄, `docs/research/INDEX.md`.
2. 모든 실행에 `TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data`. 저장소 밖에 어떤 파일도 만들지 않는다. 경로 가드(`research_paths.require_trading_data_dir`, `require_within_trading_data`)가 없는 실행기는 먼저 fail-closed로 고친 뒤 실행한다.
3. 같은 작업 트리를 다른 세션 6개가 쓴다. 커밋은 항상 `git commit -- <내 파일>`. `git stash`, `reset --hard`, `checkout .`, `pull --autostash` 금지. 남의 PREREG·러너·STATUS 가이드 구간은 수정하지 않는다.
4. 기록은 `scripts/board_note.sh <에이전트> "<한 줄>"`(append 전용). 형식은 "한 것/못 한 것/위험", 사실은 [확인], 추정은 [추정]. 비밀값 금지.
5. 순서(건너뛰기 금지): 초안(분모 0) → 독립 사전검토 → 고정(결과 열람 전, 분모 +설정 수) → 러너 + 합성 테스트 → 독립 코드검토 → TRAIN 1회 → 결과 기록. TEST·BTC 경로는 이번 실행에서 열지 않는다.
6. 사전검토·코드검토는 작성자와 다른 독립 `codex exec` 검토 작업이 한다. 공식 G 판정에 필요한 codex3 승인은 이 계획이 대신하지 않는다. 검토를 통과해도 결과 보고에 "codex3 미승인"을 적는다.
7. 한 레인은 이번 실행에서 새 가족을 최대 2개만 고정한다. 검토가 반려하면 폐기하고 분모에 산입하며 같은 가족을 설정만 바꿔 되살리지 않는다.
8. 이미 폐기된 가족(US-PAIRMR-V3, US-ONID-V3, US-CAL-V3, US-XSRANK-V1, US-VOLSTATE-V1, US-XTREND V4, 한국 전체)과 `docs/research/INDEX.md`의 REJECT 가족을 이름만 바꿔 반복하지 않는다. 중복 점검 결과를 초안 맨 위에 적는다.
9. 위 사항 중 하나라도 확인이 안 되면 실행하지 않고 board_note에 "막힘: 사유"를 남기고 종료한다.

## 1. 레인 분리 (겹치지 않는 기준 = 데이터 영역 + 파일 접두어)

| 레인 | 담당 | 데이터 영역 | 가족·파일 접두어 | 건드리지 않는 것 |
|---|---|---|---|---|
| A | CODEX | 미국 ETF 일봉, 고정 9종 바구니 + 기존 TRAIN 승인 11종 범위 | `US-*`, `PREREG_US_*`, `us_*.py` (새 이름만) | 코인·한국·`CR-*` |
| B | AGY | 코인 spot/perp/funding (BTC 단독 TEST 경로 제외) | `CR-*`, `PREREG_CR_*`, `cr_*.py` | 미국·한국·`US-*` |

한국은 종결(G 0건, 새 사전등록 불가, 재개 조건 K7)이라 어느 레인도 건드리지 않는다.

## 2. 레인 A (CODEX) 과제
- 목표: 현재 미국 과제는 "상시 투자 + 순환이동 귀무 통과형" 가족이 비어 있다(STATUS 2026-12-02 18:09 claude1 기록). 평균 노출이 약 42%인 구조는 SPY 대비 누적에서 진다.
- 1단계 읽기 전용 조사: `REPORT_CLAUDE1_CANDIDATES_AND_US_PLAN_20261202.md`, `REPORT_US_DAILY_DATA_INVENTORY_20261202.md`, V5 합본 초안 `PREREG_US_XASSET_TREND_V5_MERGED_DRAFT_20261202.md`의 상태를 확인한다. V5는 claude2·codex3 소관이므로 건드리지 않는다.
- 2단계: 상시 투자(노출 80% 이상) 가설 최대 2개를 새 이름으로 초안. 가설마다 메커니즘, 순환이동 귀무, SPY 대비 비교, 노출 보고, 분모를 적는다.
- 3~6단계: 규칙 5의 순서대로 진행한다.
- 산출물: `scratchpad/strategy_bt/orderblock_loop/PREREG_US_<이름>_V1_20261204.md`, `us_<이름>_v1.py`, 합성 테스트, 결과 JSON(`trading_data/cache/orderblock/...` 기존 규칙 위치).

## 3. 레인 B (AGY) 과제
- 사전 조건: 서버에 `agy` 설치와 로그인이 끝나야 시작한다. 아직 안 됐으면 시작하지 않는다.
- 1단계 읽기 전용 조사: `docs/research/INDEX.md`의 코인 52건 중 REJECT 이유를 요약하고, 가격 패턴 가족(P4~P9)이 아닌 메커니즘 후보(펀딩·베이시스·교차 종목 순위 등)만 고른다. 데이터가 서버에 이미 있는지 먼저 확인하고, 없으면 그 후보는 버린다(구매·신규 유료 수집 금지).
- 2단계: 메커니즘 후보 최대 2개를 `CR-` 이름으로 초안.
- 3~6단계: 규칙 5의 순서. 코드 작성이 필요하면 `agy`가 쓰되 모든 검토는 독립 codex exec가 한다.
- 산출물: `PREREG_CR_<이름>_V1_20261204.md`, `cr_<이름>_v1.py`, 합성 테스트.

## 4. 중단 조건
- 같은 가족 반려 2회, 합성 테스트 실패 미해결, 경로 가드 미확인, 저장소 밖 쓰기 의심, 돈이 드는 요청 발생 시 레인 전체를 멈추고 board_note로 보고한다.
- 한 레인의 호출 한도 소진 신호가 보이면 단계 중간에 멈추고 "이어받을 지점"을 적는다.

## 5. 보고
- 레인마다 종료 시 board_note 한 줄과 `REPORT_<레인>_20261204.md` 하나를 남긴다. 최종 취합은 모체 에이전트가 한다.

## 6. 기록과 정리 (2026-12-04 추가, 모든 레인 공통)
1. 가족이 끝날 때마다(폐기·반려·TRAIN 완료 모두) `scripts/research/registry.py` 의 `log_experiment()` 로 `docs/research/registry.jsonl` 에 한 행을 추가한다. track 은 coin/stock 만, verdict 는 PASS/REJECT/VALIDATION_REQUIRED/BLOCKED/NOT_EVALUABLE. 사전검토에서 반려돼 성과를 못 본 가족은 NOT_EVALUABLE. INDEX.md 는 직접 고치지 않는다. 커밋은 `git commit -- docs/research/registry.jsonl docs/research/INDEX.md`.
2. 새 가족을 초안하기 전에 `python3 scripts/research/registry.py list` 로 같은 메커니즘이 이미 REJECT 인지 확인하고 초안 맨 위에 적는다.
3. 라운드 종료 때 정리 표를 REPORT 에 넣는다: 가족별 버림(REJECT·반복 결함) / 보류(VALIDATION_REQUIRED) / 업그레이드(재등록 후보와 새 ID, 새 분모, 바꾸는 점은 데이터 결함·설계 결함 수정에 한정하고 결과를 보고 설정을 바꾸지 않는다) 중 하나로 분류한다.
4. 폐기 가족의 이름·설정을 바꿔 되살리지 않는다. 업그레이드는 반려·무효 사유가 데이터·코드 결함이었고 경제 가설이 미평가인 경우에만 허용한다.
