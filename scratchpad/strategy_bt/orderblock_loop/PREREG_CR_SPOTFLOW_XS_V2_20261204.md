# PREREG 고정 — CR-SPOTFLOW-XS-V2: 현물−선물 테이커 흐름 괴리 횡단면 롱숏 (4h, 30종목) — 2026-12-04

> **상태: PREREG 고정 (2026-12-04T11:49:37Z / 2026-12-04 20:49:37 KST, 결과 열람 전, 분모 +12 산입).** (G 승격용 `FROZEN_*` 아님 — 아래 `TRAIN_ONLY_NOT_G` 명시 참조.)
> - **독립 사전검토 통과(`PASS`):** 독립 `codex exec` (`01a240e2-99ee-7bb3-abc9-85ed2f5aad95`, 개정 5 SHA `a70cf1405fee38d37158bdbb75af5aee9fb771e7cc39e1246493fa3bd0b2056e`, 읽기 전용). **공식 `codex3 미승인`**(`PLAN_PARALLEL_CODEX_AGY_20261204.md` §0.6).
> - 작성: 레인 B(AGY) 2라운드 초안·개정 1 → 3라운드 대사·개정 2~5 → PREREG 고정 (`PLAN_PARALLEL_CODEX_AGY_20261204.md` §0·§3·§6 및 사용자 3라운드 지시).
> - **개정 1–4 이력(2026-12-04, 고정 전, 분모 +0):** `01a240a0`·`01a240da`·`01a240dd` 독립 사전검토 `REVISE` 지적과 `STATUS.md` 374행(`N_eff = 6,248`), `INDEX.md` 256건(코인 127건·REJECT 109건·신규 63건) 대사를 반영했다.
> - **개정 5 이력(2026-12-04, 고정 전, 분모 +0):** 독립 `codex exec` 사전검토(`01a240e0-a88a-7eb1-bda2-4dbfe0ef2348`, `REVISE`)의 단일 지적을 반영해 §2-2 입력 지문 설명을 `cr_common_v1.py:84-105`와 완전히 일치시켰다(열린 파일 0건 `(0, None, "empty")`, 동일 경로 실패 뒤 성공 시 최종 유효 항목의 해시 포함과 `has_incomplete` 래치에 의한 `"incomplete_read_error"` 유지 구분; V1 경제 가설·12설정·판정 기준 100% 무변경).
> - **V2 신설 근거(결과 무열람·가설 불변):** 1라운드 `CR-SPOTFLOW-XS-V1`은 승인 코드(`d8cd222`)로 TRAIN 1회 실행을 시작했으나 4시간 격자 시작(`2020-01-01`)보다 2년 앞선 `2017-12` 현물 1분봉 파일(`BNBUSDT/2017-12.parquet`)의 비분정렬 밀리초(`1512367221820`)로 인해 **신호·수익 계산 이전 데이터 로드 QA 단계에서 `X5 (RUN_INVALID)`로 중단·영구 종결**되었다(재실행 금지 준수, `TRAIN_TRIALS.csv` 12행 및 분모 +12 영구 보존). 본 `CR-SPOTFLOW-XS-V2`는 1라운드 보고서(`REPORT_B_20261204.md` §6.2) 제안 및 사용자 명시 지시에 따라 **V1의 경제 가설·신호 수식·파라미터 격자·체결·비용·펀딩·귀무·판정 기준을 일절 변경하지 않고**, 1라운드에서 이미 `CR-BASIS-XS-V1` 독립 코드검토 `PASS`를 통과한 공용 로더(`cr_common_v1.py`, 커밋 `94794cb`과 바이트 동일, 무수정)의 `spot_klines_1m` 하한(`TRAIN_MIN_MONTH = "2020-01"`) 위에서 **새 ID(`CR-SPOTFLOW-XS-V2`)와 새 분모(+12)**로 1회 검증하기 위한 사전등록이다.
> - **1라운드 `CR-BASIS-XS-V1` 종결 상태:** `CR-BASIS-XS-V1`은 1라운드에서 `X2 (X2_CORE_EDGE_FAIL)`로 영구 폐기되었으며 본 라운드에서 재실행·수정하지 않는다.
> - **공식 G 판정 불가(`TRAIN_ONLY_NOT_G`) 및 `codex3 미승인` 명시:** 본 실행은 ① 현재 상장 30종목 생존편향 유니버스, ② 바이낸스 UM 무기한선물 2020-01 시작(2018 약세장 자료 없음 → `판정 불가`), ③ 공식 `codex3`가 아닌 독립 `codex exec` 검토이므로 **G 통과를 주장하지 않으며, G 승격용 동결(`FROZEN_*`) 불가·TEST·2026-06-01 이후·BTC 단독 TEST 경로를 열지 않는다**(실행 전 §7의 사전등록 문서 고정 `PREREG 고정`과는 별개).
> - **확정 스냅샷 분모(`§7`, 2026-12-04T11:49:37Z 고정 반영):** 최신 `STATUS.md`(374행까지 대사; 371–373행 레인 A 4라운드 `US-FOREIGNLEAD-V1` 구현 수정·실행 재가산 +0, 374행 레인 C 과거 판정 레지스트리 기록 재가산 +0) 기준 `N_base = 6,176` + `N_laneB_R1 = 24` (`CR-SPOTFLOW-XS-V1-01..12` 12건 + `CR-BASIS-XS-V1-01..12` 12건) + `N_other_lanes = 36` (`US-HEDGECONVEX-V1` 9건 + `US-GOLDVOLUME-V1` 9건 + `US-JOINTDECLINE-V1` 9건 + `US-FOREIGNLEAD-V1` 9건; 고유 설정 ID 기준 단일 산입, 중복 미산입) + `N_laneB_R3 = 12` (`CR-SPOTFLOW-XS-V2-01..12`) = **`N_eff = 6,248`** (`0.05 / 6,248 = 8.002561e-6`, 본 고정 시 `+12` 단일 산입 완료).
> - 설정 ID: `CR-SPOTFLOW-XS-V2-01` ~ `CR-SPOTFLOW-XS-V2-12` (12설정).

---

## 0. 중복 점검 및 `docs/research/INDEX.md`·`registry.py list` 코인 127건 REJECT 요약 (초안 최상단 필수)

### 0-1. `docs/research/INDEX.md` 및 `python3 scripts/research/registry.py list` 코인 127건 현황 및 REJECT 109건 사유 요약
`python3 scripts/research/registry.py list` 및 `docs/research/INDEX.md`(2026-12-04 20:42 KST 커밋 `6cab498` 기준 전체 **256건**) 중 코인 항목 총 **127건**의 판정 분포는 **REJECT 109건**, VALIDATION_REQUIRED 6건, PASS 1건, NOT_EVALUABLE 5건, BLOCKED 6건이다(기존 52건 중 REJECT 45건 + 1라운드 레인 B ID 106 `CR-BASIS-XS-V1` REJECT·ID 107 `CR-SPOTFLOW-XS-V1` NOT_EVALUABLE + 레인 C 과거 판정 145행 중 신규 코인 REJECT 63건). REJECT 109건의 사유는 다음과 같다:
1. **LLM·ML 예측(ID 1–3, 5 — 4건):** ID 1–2는 3분류·방향 적중률이 무작위(33%)·always_up(52~56%) 기준선과 구분되지 않거나 하회해 기각; ID 3·5(P4/P4c)는 AUC 미미·폴드 불안정·Holm 보정 비유의·전략화 손실로 기각.
2. **차트 셋업·SMC/OB·지표 합류(ID 6–21, 98 — 17건):** P5–P9·ID 98은 목표 적중률/M2(75%/80%) 미달, 손익분기 미달, 과도한 MDD 또는 짧은 시험 기간으로 기각.
3. **가격행동·단기 평균회귀·선물 단일 테이커(ID 23–24, 27–34, 51–52, 54–56, 58, 61–62 — 18건):** 목표선 도달률·net-positive 비율·커버리지 미달, 비용 후 평균 순수익 음수 또는 95% CI 0 포함·베이스라인 열위로 기각.
4. **과거 포트폴리오 CAGR/Sharpe 탐색(ID 64 — 1건):** 다중검정 보정 후 기각.
5. **펀딩비 차익거래(ID 67 — 1건):** 동일 종목 현물+선물 캐리 전략, 사이클 승률 0.8%로 기각(`AGENTS.md` §2.11 금지).
6. **선물 횡단면 수익률 스크린(ID 78 — 1건):** IS 고 Calmar 대안 전부 OOS 붕괴(−0.5~0.3).
7. **펀딩 역방향 오버레이(ID 81 — 1건):** 보류구간·워크포워드 OOS 모두 라이브 기준선 열위.
8. **단일종목 1h 펀딩 극단 역배팅(ID 104–105 — 2건):** M2 24.65~25.04%, 순평균 −0.0041%~+0.0058%, 스트레스 −0.19~−0.20%로 기각.
9. **현물−선물 로그 베이시스 역배팅 4h 횡단면(ID 106 `CR-BASIS-XS-V1` — 1건):** 레인 B 1라운드에서 내부 2칸 PF 1.17~1.29(<1.30), p=0.06~0.20, 2021 집중 81~95%, 상위 3종목 제외 음수로 `X2` 영구 기각(재실행 금지).
10. **오더블록 루프 `OB-R3~R44` (ID 118–121, 125–133, 136, 139–154, 223–227, 229–230 — 37건):** BOS/오더블록/스윕/브레이커/재방문 단일종목 가격구조 셋업 전부 기각. 그중 ID 146(`OB-R29` BOS 테이커 흐름)·ID 147(`OB-R30` 첫 재방문 테이커 흐름)은 UM 선물 단독 테이커 흐름을 오더블록 진입 필터로 쓴 단일종목 전략.
11. **`RB500-COIN` F1–F9 (ID 190–198 — 9건):** 돌파·모멘텀·압축·RS·거래량·EMA·RSI·청산프록시·세션 기각.
12. **`RB1000-COINA` D1, D3–D7 (ID 155, 157–161 — 6건):** 펀딩·OI·선물 프리미엄·테이커 주문 불균형(ID 159 `D5`, 선물 단독 시계열 z-score + 단일종목 ATR) 기각.
13. **`RB1000-COINB` C1–C8 (ID 162–169 — 8건):** 단기 반전·모멘텀·저변동 횡단면 L/S, BTC–ETH 스프레드, BTC 충격 지연, 거래량·변동성 국면 추세, 펀딩 정산 전 진입 기각.
14. **`WONYOTTI` 공개 체결 순량·볼린저 대리 (ID 220, 228, 238 — 3건):** Binance 교차거래소(ID 220)·BitMEX 동일거래소(ID 228) 공개 체결 순량 단일종목 신호 및 볼린저 대리(ID 238) 기각.
(참고: ID 107 `CR-SPOTFLOW-XS-V1`은 `NOT_EVALUABLE` — 로드 단계 2017-12 현물 ms QA 오류로 성과 미계산 `X5` 중단; 본 `CR-SPOTFLOW-XS-V2`는 계획서 §6.4 허용 범위인 데이터·코드 결함 수정에 한정한 V2 재등록.)

### 0-2. 기존 전 라운드·레인 B 1라운드 및 금지 규칙 대비 중복 점검 결과

| 비교 대상 | 가장 가까운 기존 가설 | 구성요소 공유 여부 및 본 가설(`CR-SPOTFLOW-XS-V2`)과의 차이 | 중복 판정 |
|---|---|---|---|
| 레인 B 1라운드 `CR-SPOTFLOW-XS-V1` | 동일 경제 가설(현물−선물 테이커 흐름 괴리 횡단면 L/S) | V1은 `2017-12` 현물 파일 ms QA 오류로 신호·수익 산출 전 `X5 (RUN_INVALID)` 중단(성과 미평가). V2는 경제 가설·격자·판정 무변경, `spot_klines_1m` 하한 `"2020-01"` 공용 로더(`94794cb`)만 반영한 **새 ID + 새 분모(+12)** 재등록(사용자 명시 지시, V1 12행은 장부·분모에 영구 유지) | **미평가 `X5` 가설의 합법적 V2 재등록(분모 별도 합산 +12)** |
| 레인 B 1라운드 `CR-BASIS-XS-V1` | 현물−선물 로그 베이시스 역배팅 횡단면 L/S (`X2` 영구 폐기) | 같은 30종목·4h 리밸런스 기간 공유, 신호 메커니즘 별개(가격 괴리 vs 테이커 체결 흐름 괴리). `CR-BASIS-XS-V1`은 이미 `X2` 폐기(후보 0건)이므로 본 라운드에서 재실행 금지, §6-5 참고 상관만 보고 | **종결 가족과 신호 비중복(§6-5 참고 상관 보고)** |
| `INDEX.md` 코인 REJECT 109건 (기존 45건 + ID 106 + 레인 C 추가 63건) | ID 31/32(선물 단일 테이커), ID 78(선물 횡단면), ID 106(`CR-BASIS-XS-V1`), ID 146/147(`OB-R29/R30` 선물 테이커 OB 필터), ID 159(`D5` 선물 단독 테이커), ID 220/228(`WONYOTTI-FLOW` 공개 체결 순량 단일종목) | 테이커/체결 흐름 또는 횡단면 순위 요소를 부분 공유하나, 바이낸스 30종목 현물−UM선물 테이커 매수비중 괴리 4h 횡단면 L/S는 0건 | **정확 신호 중복 없음(부분 요소 공유 명시)** |
| `AGENTS.md` §2.11 / `INDEX.md` ID 67 | 펀딩비 차익거래(`funding-rate-arb`) | 동일 종목 현물+선물 캐리가 아닌 다종목 UM 선물 횡단면 주문흐름 전략 | **금지 전략 아님** |
| `RB500-COIN` (F1–F9) | F5(거래량 급증 + 봉 방향 추종), F4(알트 RS 롱) | 현물−선물 테이커 매수 비중 괴리 아님 | **중복 없음** |
| `RB1000-COINA` (D1–D7) | D5(`D5_TAKER_FLOW_IMBALANCE`) | D5와 선물 테이커 입력 절반 공유. 단 D5는 선물 단독 시계열 z-score + 단일종목 ATR 손절/목표였고, 본 가설은 현물−선물 괴리 횡단면 L/S | **신호·구조 비중복(선물 입력 절반 공유 명시)** |
| `RB1000-COINB` (C1–C8) | C1–C3(수익률 반전·모멘텀·저변동 횡단면 L/S) | 횡단면 L/S 구조만 공유, 신호는 가격 패턴이 아닌 현물−선물 테이커 흐름 괴리 | **신호 비중복(구조 공유 명시)** |
| `EXPLORE500` / `EXPLORE1000` | 현물 미연결(`data-blocked`) | 로컬 `spot_klines_1m` 미연결로 미실행 | **중복 없음** |
| `PREREG_COINA131_CLUSTER_AWARE` | 탑트레이더 롱숏비율 역배팅(`um_metrics`) | 데이터·신호 완전 별개(claude2 초안 미접촉) | **중복 없음** |
| 폐기된 미국·한국 가족 | `US-PAIRMR/ONID/CAL/XSRANK/VOLSTATE/XTREND V4`, `US-HEDGECONVEX-V1`, `US-GOLDVOLUME-V1`, `US-JOINTDECLINE-V1`, `US-FOREIGNLEAD-V1`, 한국 전체 | 자산군·메커니즘 완전 분리 | **중복 없음** |

---

## 1. 경제적 메커니즘 가설 (V1과 100% 동일)

- 암호화폐 시장에서 **현물(`spot_klines_1m`)**의 테이커 매수 비중은 비레버리지 실수요·실매도 흐름을, **무기한선물(`um_klines_1m`)**의 테이커 매수 비중은 레버리지 투기 흐름을 반영한다.
- 현물 테이커 매수 우위가 선물보다 큰 종목($D > 0$)은 현물 실수요가 선물 매도를 흡수해 선물 가격으로 상승 압력이 전이되고, 선물 테이커 매수만 과열되고 현물이 뒤따르지 않는 종목($D < 0$)은 레버리지 포지션 되돌림 압력이 커진다는 가설을 검정한다.
- 매 리밸런스마다 30종목 횡단면 상위 3종목 롱 + 하위 3종목 숏(초기자본 기준 명목 롱 50% / 숏 50%)으로 구성해 시장 방향성 노출을 줄인다(종목별 베타 차이·진입 결측 등으로 순수 BTC 베타가 정확히 0임을 보장하지는 않는다).

---

## 2. 데이터, 경로 가드, TRAIN 경계, 펀딩 결손 탐지 및 런타임 QA

### 2-1. 경로 가드, 1라운드 동결 보존 대상 및 V2 실행 의존성 구분
- **데이터 경로 가드:** `TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data` 필수. 모든 시장데이터 읽기(`spot_klines_1m`, `um_klines_1m`, `um_fundingRate`, `um_markPriceKlines_1m`의 각 월 파일)와 모든 데이터 산출물 쓰기(`trading_data/cache/orderblock/runs/CR-SPOTFLOW-XS-V2-*.json`, 실행 마커 `.CR-SPOTFLOW-XS-V2.attempted`) 및 §6-5 참고 상관용 1라운드 결과 JSON 읽기 직전에 러너 자체가 `research_paths.require_trading_data_dir` 및 `research_paths.require_within_trading_data`를 직접 호출한다.
- **저장소 경로 가드:** 사전등록 문서(`PREREG_CR_SPOTFLOW_XS_V2_20261204.md`), 장부(`TRAIN_TRIALS.csv`, `ledger_writer_lock` 경유), 레지스트리(`docs/research/registry.jsonl`, `docs/research/INDEX.md`, `scripts/research/registry.py::log_experiment` 경유), 보고서(`REPORT_B_R2_20261204.md`, `REPORT_B_20261204.md`)는 `research_paths.require_within_repository`로 검증한다. 저장소 외부 연구 파일·임시파일·캐시 생성 금지.
- **1라운드 동결 보존 대상 vs V2 실제 실행 의존성:**
  - **1라운드 무변경 보존 대상(재현성 보호):** `cr_common_v1.py`, `cr_engine_v1.py`, `cr_spotflow_xs_v1.py`, `cr_basis_xs_v1.py` 4개 파일은 1라운드 `CR-BASIS-XS-V1` 장부 `code_sha256`(`f4779ebb...`, 커밋 `94794cb`)의 재현성을 유지하기 위해 **일절 수정하지 않는다**.
  - **V2 실제 실행 전이 의존성(로컬 저장소 모듈 7개, `cr_basis_xs_v1.py` 미임포트):** `cr_spotflow_xs_v2.py`는 `cr_common_v1.py`, `cr_engine_v1.py`, `cr_spotflow_xs_v1.py`(신호 빌더 `build_spotflow_signals`), `research_paths.py`, `ledger_writer_lock.py`, `metrics.py`만 직접·전이 임포트한다(`cr_basis_xs_v1.py`는 V2 실행 경로에서 임포트하지 않음). V2 전용 진입점·고정 PREREG 해시 검증·`N_eff = 6,248`·승인 코드 묶음 해시 검증·단독 실행 래퍼는 새 파일 `cr_spotflow_xs_v2.py`에만 작성한다.

### 2-2. TRAIN 컷오프, 월 파일 열거 하한(`2020-01`)·상한(`2023-11`), 혼합 월 경계 및 입력 지문
- 코인 공통 60/40 분할 마감 경계: `TRAIN_CLOSE_MS = 1699286400000` (`2023-11-06T16:00:00Z`, `data_access.CRYPTO_COMMON_SPLIT_MS + 14_400_000`).
- **파일 수준 경계 (공용 로더 `cr_common_v1.py` 커밋 `94794cb`와 정확 일치):**
  - **월 파일 `glob` 열거 대상(`spot_klines_1m`, `um_klines_1m`, `um_fundingRate`):** 세 데이터셋은 `glob("????-??.parquet")` 열거 단계에서 파일명 `YYYY-MM > "2023-11"` (`TRAIN_MAX_MONTH`) 파일을 **열지 않는다**.
  - **하한(`spot_klines_1m` 전용 `TRAIN_MIN_MONTH = "2020-01"`):** `spot_klines_1m`은 4시간 UTC 격자 시작(`2020-01-01T00:00:00Z`)과 일치하는 `"2020-01" <= YYYY-MM <= "2023-11"` 범위의 월 파일만 연다. `2019-12` 이전 현물 월 파일은 4시간 격자 밖의 미사용 데이터이므로 열지 않는다(V1 `X5` 원인이었던 `2017-12`·`2018-02` 현물 파일의 비분정렬 밀리초 차단).
  - **`um_klines_1m`·`um_fundingRate`·`um_markPriceKlines_1m`의 `2019-12` 경계 보존:** `um_klines_1m`과 `um_fundingRate`는 하한 없이 `YYYY-MM <= "2023-11"`을 `glob`으로 열어 `first_um_ms` 선행 결손 검사와 `2020-01-01T00:00Z` 펀딩 정산 직전 마크(`2019-12-31T23:59Z`) 경계를 V1·`CR-BASIS-XS-V1`과 동일하게 보존한다. `um_markPriceKlines_1m`은 `glob`을 쓰지 않고, 관측 펀딩 시각 `t_f`에서 `mark_ts = t_f - 60_000`과 해당 UTC 월(`_month_from_ms(mark_ts)`)을 계산해 구축한 `required_by_month`(`mark_ts < TRAIN_CLOSE_MS`, `month <= "2023-11"` 방어 검사 포함) 중 실제 존재하는 `mark_dir / f"{month}.parquet"` 파일만 직접 연다(`2020-01-01T00:00Z` 정산이 있으면 `2019-12.parquet` 포함, `2023-12.parquet` 등 상한 초과 월 파일 미접근).
- **2023-11 혼합 월 파일의 원본 바이트 읽기·해시 vs 성과 입력 행 경계 정직 명시:** 로컬 아카이브의 네 데이터셋(`spot_klines_1m`, `um_klines_1m`, `um_fundingRate`, `um_markPriceKlines_1m`) `2023-11.parquet`는 월 단위 파일이므로 파일 안에 `2023-11-06T16:00:00Z` 이후 행이 물리적으로 함께 존재한다. 공용 로더(`cr_common_v1.py::_read_bytes_and_sha256`)는 입력 지문 해시 계산을 위해 허용된 월 파일의 **원본 바이트 전체를 `stream.read()`로 읽어 SHA-256을 계산한 뒤**, 메모리 버퍼에서 PyArrow 스키마 검증 및 행 필터(1분봉 `open_time < 1699286400000`, 펀딩 `calc_time <= 1699286400000 + 1000` 후 정규화 `t_f <= 1699286400000`, 마크 `open_time in required_mark_ts AND open_time < 1699286400000`)와 로드 직후 QA assertion을 적용한다. 따라서 기존 코인 전 라운드(`data_access.py`, R2–R51·RB500·RB1000·레인 B 1라운드)와 동일하게 **물리적 파일 바이트 미접근을 주장하지 않으며, 집계·신호·체결·성과 계산 입력에 컷오프 이후 행이 0건만 유입되는 반환 행 수준의 논리적 차단**을 강제한다.
- **입력 지문 직렬화 형식 (`cr_common_v1.py:84-105, 213-226, 669-679`와 정확 일치):** `os.open(O_RDONLY | O_NOFOLLOW)`에 **성공한 파일부터** `fp_entries`에 기록한다(`os.open` 자체가 실패한 파일은 `fp_entries`·`opened_file_count`에 들어가지 않음). 열린 파일이 0건(`not by_path`)이면 `(0, None, "empty")`를 반환한다. 집계 시 항목을 순서대로 순회하며 `TRADING_DATA_DIR` 기준 상대경로 `rel_path`로 중복 제거해 **동일 경로가 중복되면 마지막 항목을 채택**(`by_path[rel] = ...`)하고, 순회 중 `size < 0` 또는 유효한 64자리 hex SHA-256이 아닌 항목이 1건이라도 나타나면 `has_incomplete = True`를 래치(latch)한다. 이후 `by_path`의 **최종 항목**이 유효한 64자리 hex SHA-256을 가진 항목(`valid_entries`)만 `rel_path` 오름차순으로 `[rel_path, size_bytes, file_sha256_hex]` 리스트를 만들고 `json.dumps(valid_entries, separators=(",", ":"), ensure_ascii=True).encode("utf-8")`의 SHA-256 hex digest를 `input_fingerprint_sha256`로 기록한다. 따라서 최종 항목이 실패인 경로는 해시 대상에서 제외되지만, 같은 경로에서 읽기 실패 뒤 성공이 뒤따른 경우에는 최종 성공 항목이 해시에 포함되면서도 래치된 `has_incomplete`에 의해 `input_fingerprint_status = "incomplete_read_error"`가 유지된다(`valid_entries`가 비면 `(len(by_path), None, "incomplete_read_error")`, `has_incomplete`가 `False`면 `"complete"`). 이후 QA 실패(`RunInvalid`)로 중단될 때 `"partial_qa_failed"` 전이는 지문 상태가 `"complete"`일 때만 적용한다(`"incomplete_read_error"`·`"empty"`는 그대로 보존).
- **BTC 2022 약세장 벤치마크 원천:** 별도 BTC 경로를 열지 않고 위 가드를 통과해 이미 로드한 동일 TRAIN `BTCUSDT` `um_klines_1m` (보조: `spot_klines_1m`)만 사용한다. TEST(`> 2023-11-06T16:00:00Z`), 2026-06-01 이후, BTC 단독 TEST 경로(`wonyotti_bitmex`, `kraken`, `gate`, `data_long` 등) 코드 경로 없음.
- **필수 합성 격리 테스트(`tests/test_cr_spotflow_xs_v2.py`에 포함, 실데이터·실장부·실마커·공용 잠금 미접근):**
  1. **월 경계 및 마크 방어 분기(타임스탬프·월 상한 2종 별도) 검증:** (a) 엔드투엔드 합성 Parquet 픽스처에서 `spot_klines_1m`의 `2017-12.parquet`(비분정렬 ms `1512367221820` 포함)는 열리지 않고, `2019-12.parquet` UM/펀딩/마크 경계(`2020-01-01T00:00Z` 정산용 `2019-12-31T23:59Z` 마크 포함)는 정상 로드되며, `um_markPriceKlines_1m`은 `required_by_month`에 속하는 월만 직접 열고 `2023-12.parquet` 등 상한 초과 월 파일은 열지 않음을 검증. (b) 정상 펀딩 필터(`t_f <= TRAIN_CLOSE_MS`)를 통과하면 마크 방어 분기에 도달할 수 없으므로 격리 단위 테스트에서 두 방어 분기를 **각각 별도로** 주입 검증한다: ① **타임스탬프 분기(`mark_ts >= TRAIN_CLOSE_MS`, `cr_common_v1.py:502-503`):** `calc_time = TRAIN_CLOSE_MS` 경계 정산 행에 `cr_common_v1.MINUTE_MS = -60_000`을 임시 패치(`TRAIN_CLOSE_MS % (-60_000) == 0`이므로 정규화 `t_f == TRAIN_CLOSE_MS` 유지, `mts = t_f - (-60_000) > TRAIN_CLOSE_MS` 도달)해 `RunInvalid("mark timestamp >= cutoff ...")` 발생을 검증; ② **월 상한 분기(`month > "2023-11"`, `cr_common_v1.py:505-506`):** `cr_common_v1._month_from_ms`가 `"2023-12"`를 반환하도록 임시 패치해 `RunInvalid("mark month > TRAIN_MAX_MONTH ...")` 발생을 검증.
  2. **혼합 월(`2023-11.parquet`) 컷오프 행 격리 및 경계 정산 검증:**
     - `calc_time = TRAIN_CLOSE_MS + 500`은 `t_f = TRAIN_CLOSE_MS`로 정규화되어 TRAIN 경계 정산으로 **포함**됨을 검증.
     - `calc_time = TRAIN_CLOSE_MS + 1001`은 원시 PyArrow 필터(`calc_time <= TRAIN_CLOSE_MS + 1000`)에서 **제외**됨을 검증.
     - `open_time >= TRAIN_CLOSE_MS`인 1분봉 및 `t_f > TRAIN_CLOSE_MS`인 펀딩 행을 변조해도(원본 파일 바이트 해시 `input_fingerprint_sha256`은 변하는 것이 정상) 집계 4h 봉·신호·체결 레그·모든 성과 지표가 비트 동일함을 검증.
  3. **봉 내부 체결 시가 격리 검증:** 체결 슬롯의 첫 1분(`m=0`)은 유지하고 `m=1..239`를 변조·삭제해도 `exec_open`과 체결가·체결 여부가 불변이고 해당 4h 봉의 `complete`가 `False`·4h OHLC가 `NaN`이 됨을 검증.
  4. **승인·잠금 격리·무부작용·분모·원자적 장부·참고 상관 격리 검증:**
     - 모든 합성 테스트는 `trading_data/cache/orderblock/test-tmp/<case>/` 격리 임시 디렉터리만 사용하며 실시장 데이터, 실 `TRAIN_TRIALS.csv`, 실 `.CR-SPOTFLOW-XS-V2.attempted`, 그리고 공용 프로세스 잠금 파일(`trading_data/cache/orderblock/.train_trials.writer.lock`)에 접근하지 않음을 보장한다.
     - **잠금 격리 방식:** `cr_spotflow_xs_v2.py`의 실행 함수는 기본값으로 실 장부(`ledger_writer_lock.open_locked_append_fd`)를 사용하되, 합성 테스트에서는 `ledger_writer_lock.acquire_process_writer_lock`·`open_locked_append_fd`를 호출하지 않도록 테스트 전용 격리 잠금·장부 열기 콜백(임시 디렉터리 내부 `test-tmp/<case>/.test.lock` + `test-tmp/<case>/ledger.csv`에 `fcntl.flock` 적용)을 주입/패치해 검증한다.
     - **거부 사례 무부작용(공용 잠금 포함):** V2 코드 묶음 SHA-256 불일치, `--static-approved`/`--code-approved` 미승인, PREREG V2 SHA 불일치, 기존 `.CR-SPOTFLOW-XS-V2.attempted` 마커 존재(잠금 취득 전 사전 존재 검사 + 잠금 내부 `O_CREAT|O_EXCL|O_NOFOLLOW` 2중 방어) 시 즉시 fail-closed `RunInvalid`로 거부되고 **부작용 0건**(공용 잠금 `.train_trials.writer.lock` 생성·획득 호출 0건, 새 마커·JSON·장부 기록·데이터 로드 0건)임을 스파이/목 검증으로 확인한다.
     - 격리 픽스처 실행 시 `n_eff = 6,248`, `bonferroni_alpha = 0.05 / 6,248`, 12행 × 11열 장부 원자적 기록·롤백(ENOSPC 시 `ftruncate` 복원), 실행 중 코드 변경(drift) 감지 거부, §6-5 참고 상관(`CR-BASIS-XS-V1` 바이트 SHA-256 불일치 거부, `daily_pnl` 내 `null`/`bool`/`NaN`/`Inf`/초대형 정수(`OverflowError`)·길이 불일치·분산 0의 `undetermined` 무예외 처리, 참고 진단 실패가 TRAIN 결과·장부에 미영향)을 확인한다.

### 2-3. 펀딩 정규화, 격자 정합성, 결손(`coverage_gap`) 생성 및 마크 QA (V1과 100% 동일)
- 원시 `um_fundingRate` 행을 읽은 뒤 정규화 시각 `t_f = calc_time - (calc_time % 60_000)`를 계산한다.
- **펀딩 QA 불변식(위반 시 즉시 `RUN_INVALID` / `X5`):**
  1. 모든 반환 행은 `abs(calc_time - t_f) <= 1000`, `t_f <= 1699286400000`, `funding_interval_hours` 양의 정수(`in {1, 2, 4, 8}`), `last_funding_rate` 유한 실수 `(-1, 1)`.
  2. **UTC 정산 격자 정합성:** 모든 관측 정산은 `t_f % (funding_interval_hours * 3_600_000) == 0`을 만족해야 한다(격자 밖 시각 예: 4h 주기의 `05:00` 발견 시 즉시 `RUN_INVALID`).
  3. 원시 `calc_time` 엄격 단조 증가(중복 0) **AND** 정규화 키 `t_f` 엄격 단조 증가(중복 0).
- **결손(`coverage_gap=True`) 생성 알고리즘(종목 `s`의 첫 UM 1분봉 시각 `first_um_ms` ~ `TRAIN_CLOSE_MS`):**
  - 정렬된 관측 정산 `(t_0, r_0, h_0), ..., (t_{n-1}, r_{n-1}, h_{n-1})`에 대해 (`n == 0`이면 `RUN_INVALID`):
    1. **선행 결손:** `g = t_0 - h_0 * 3_600_000`부터 `h_0 * 3_600_000`씩 역행하며 `g >= first_um_ms`인 모든 격자점에 `coverage_gap=True` 생성.
    2. **내부 결손(연속 누락 및 주기 변경 가정 명시):** 인접한 `(t_{k-1}, h_{k-1})`과 `(t_k, h_k)`의 간격 `delta = t_k - t_{k-1}`에 대해:
       - `delta == h_{k-1} * 3_600_000` OR `delta == h_k * 3_600_000`이면 정상으로 처리한다. **(가정 명시: `h_{k-1} != h_k`이고 `delta == max(h_{k-1}, h_k) * 3_600_000`인 경우 관측 행만으로는 즉시 주기 전환과 1회 누락을 구별할 수 없으므로 정상 전환으로 간주한다. `funding_cadence_transitions`는 짧은 전환·긴 전환·결손 동반 전환을 포함해 `h_{k-1} != h_k`인 모든 인접 관측 쌍의 총 건수를 기록한다.)**
       - `delta < min(h_{k-1}, h_k) * 3_600_000`이면 `RUN_INVALID`.
       - 그 외(누락 발생)에는 `step_ms = min(h_{k-1}, h_k) * 3_600_000`으로 `g = t_{k-1} + step_ms, t_{k-1} + 2*step_ms, ...` (`g < t_k`인 모든 격자점)을 전부 `coverage_gap=True`로 생성.
    3. **후행 결손:** `g = t_{n-1} + h_{n-1} * 3_600_000`부터 `h_{n-1} * 3_600_000`씩 전진하며 `g <= TRAIN_CLOSE_MS`인 모든 격자점에 `coverage_gap=True` 생성.
- **마크·대용 가격 QA (검사 범위 확정):** 각 관측 정산 `t_f`의 직전 1분 `mark_ts = t_f - 60_000` (`< 1699286400000`) 집합 `required_mark_ts`에 대해 `um_markPriceKlines_1m`에서 `open_time in required_mark_ts AND open_time < 1699286400000`으로 반환된 **모든 행 전체**에 대해 `open_time` 중복 0·엄격 단조 증가·`close` 유한 양수를 검사한다(1건 위반 시 즉시 `RUN_INVALID`). 마크 행이 부재할 때만 동일 `mark_ts`의 `um_klines_1m` `close`를 대용한다(대용 건수 보고; 둘 다 부재 시 `mark_price=None`).

### 2-4. 고정 유니버스 (30종목) 및 1분봉 런타임 QA 불변식 (V1과 100% 동일)
로컬 `spot_klines_1m` ∩ `um_klines_1m` ∩ `um_fundingRate` (`<= 2023-11`) 30종목(알파벳 순):
`AAVEUSDT, ADAUSDT, APTUSDT, ARBUSDT, ATOMUSDT, AVAXUSDT, BCHUSDT, BNBUSDT, BTCUSDT, CRVUSDT, DOGEUSDT, DOTUSDT, ETCUSDT, ETHUSDT, FILUSDT, HBARUSDT, INJUSDT, LINKUSDT, LTCUSDT, NEARUSDT, OPUSDT, RUNEUSDT, SEIUSDT, SOLUSDT, SUIUSDT, TIAUSDT, TRXUSDT, UNIUSDT, WLDUSDT, XRPUSDT`.
- **1분봉 런타임 QA 불변식(1건 위반 시 즉시 `RUN_INVALID` / `X5`):**
  1. `open_time` 정수 ms(`10^12 <= open_time < 10^14`), `open_time % 60_000 == 0`, `open_time < 1699286400000`, 종목 내 엄격 단조 증가(중복 0).
  2. `open, high, low, close` 유한 실수 `> 0`, `low <= min(open, close) <= max(open, close) <= high`.
  3. `quote_volume` 유한 실수 `>= 0`; `taker_buy_quote_volume` 유한 실수 `>= 0` 및 `<= quote_volume * (1 + 1e-6)`.

---

## 3. 4시간봉 집계 및 신호 정의 (엄격 인과, V1과 100% 동일)

### 3-1. 4시간 UTC 격자, 완전봉(`complete`), 체결 시가(`exec_open`)
- 4시간 UTC 격자: `T_0 = 1577836800000` (`2020-01-01T00:00:00Z`) ~ `T_last = 1699272000000` (`2023-11-06T12:00:00Z`, 마감 `16:00:00Z`), `BAR_MS = 14_400_000`, 총 `N_bars = 8,434`슬롯(`index = 0..8433`).
- **완전봉(`complete=True`, 현물·UM 각자 독립 정의):** 슬롯 `idx`(`t = grid[idx]`) 안에 정확히 `240`개 1분봉(`t + 60_000 * m`, `m=0..239`)이 존재하고 §2-4 QA를 통과할 때. `open = first_1m.open`, `high = max`, `low = min`, `close = last_1m.close`, `quote_volume = sum`, `taker_buy_quote_volume = sum`. 1분이라도 빠지면 `complete=False`.
- **체결 시가(`exec_open[s, idx]`):** UM 선물 슬롯 `idx`에서 `open_time == grid[idx]`인 첫 1분봉이 존재하고 `open > 0`(유한)이면 그 `open` 값, 없으면 `None`.

### 3-2. 신호 수식 및 단일 전순위 서로소 선정 ($K=3$)
- 봉 `i` 종가 시점 적격 집합 $E_i$ 조건(종목 `s`, 모두 필수):
  1. **워밍업:** 봉 `0..i`에서 종목 `s`의 **UM `complete=True` 4시간봉 누적 개수** $\ge$ `WARMUP_BARS (= 180)`.
  2. **창 완전성:** `[i - W + 1, i]`의 $W$개 연속 4시간봉이 **현물 `complete=True` AND UM `complete=True`**.
  3. **양수 거래대금:** `[i - W + 1, i]`의 현물 합계 거래대금 $Q^{\text{spot}}_{s,i}(W) > 0$ AND 선물 합계 거래대금 $Q^{\text{perp}}_{s,i}(W) > 0$.
- **괴리 점수:**
  $$I^{\text{spot}}_{s,i}(W) = \operatorname{clip}\!\left(\frac{2 \sum_{\tau=i-W+1}^{i} q^{\text{spot,tb}}_{s,\tau}}{Q^{\text{spot}}_{s,i}(W)} - 1,\; -1,\; 1\right),\quad I^{\text{perp}}_{s,i}(W) = \operatorname{clip}\!\left(\frac{2 \sum_{\tau=i-W+1}^{i} q^{\text{perp,tb}}_{s,\tau}}{Q^{\text{perp}}_{s,i}(W)} - 1,\; -1,\; 1\right)$$
  $$D_{s,i}(W) = I^{\text{spot}}_{s,i}(W) - I^{\text{perp}}_{s,i}(W) \in [-2, +2]$$
- **단일 전순위 서로소 선정:**
  - `|E_i| < MIN_UNIVERSE (= 10)`이면 신호 없음(`skipped_thin_universe`).
  - `M = |E_i| >= 10`이면 `E_i`를 단일 전순위 키 `(-D[s, i], s)` 오름차순으로 정렬해 `ordered[0 .. M-1]`를 생성한다.
  - **롱 후보(우선순위 순):** `[ordered[0], ordered[1], ordered[2]]` (최고 점수 3종목).
  - **숏 후보(우선순위 순):** `[ordered[M-1], ordered[M-2], ordered[M-3]]` (최저 점수 3종목).
  - `M >= 10 > 6`이므로 전 종목 동률이어도 롱·숏 후보는 항상 서로소다.

---

## 4. 체결, 진입 명목 한도, 이연, 펀딩 소유권 및 일간 회계 규약 (V1과 100% 동일)

### 4-1. 리밸런스 스케줄, 슬롯 할당 및 `END_FAIL`
- 예정 신호 봉: `i_m = 179 + m * H` (`m = 0, 1, 2, ...`). 예정 진입 봉 `e_m = i_m + 1 + delay`, 예정 청산 봉 `x_m = e_m + H` (`delay=0` 기본, `delay=1` 스트레스 S2). `x_m >= N_bars (= 8434)`인 마지막 미완결 사이클은 `right_censored`로 진입하지 않는다(`scheduled_legs` 미포함, 건수 보고).
- **초기자본 명목 한도:** 초기 고정 자본 `1.0`, 최대 동시 활성 슬롯 `6`개(롱 최대 3 + 숏 최대 3), 슬롯당 고정 진입 명목액 `w = 1/6`, 재투자 없음(산술 누적). 이는 초기자본 기준 진입 명목 총액 `<= 1.0` 한도이며, 보유 중 시가·NAV 변동에 따른 실제 시가/NAV 총·순노출과 슬롯 점유율을 함께 보고한다.
- **매 4시간 봉 `t` 시가의 처리 우선순위:**
  1. **청산 먼저:** 보유 중이며 `scheduled_exit <= t`인 모든 레그는 `exec_open[s, t]`가 있으면 `actual_exit_idx = t`, `exit_price = exec_open[s, t]`로 청산하고 슬롯 반환. 없으면 이연(`exit_deferred`)하며 슬롯 유지.
  2. **신규 진입(`t == e_m`이고 `|E_{i_m}| >= 10`일 때):**
     - 각 방향(롱 3후보, 숏 3후보)을 우선순위 순(`r = 0, 1, 2`)으로 순회.
     - (a) 현재 미청산(이연) 종목은 **`skipped_deferred_overlap`**.
     - (b) 남은 해당 방향 슬롯 수 `free_dir = max(0, 3 - open_dir_count)`에 대해 (a) 통과 후보 중 선두 `free_dir`개만 진입 배정 대상, 나머지는 **`skipped_slot_cap`**.
     - (c) 배정 대상에 `exec_open[s, t]`가 있으면 진입 체결, 없으면 **`entry_missing`**(해당 1/6 슬롯 현금 유지, 다음 순위 후보로 대체 금지).
  3. **최종 봉 강제 평가(`END_FAIL`):** 마지막 봉 `L = N_bars - 1` 시가 청산 후에도 남은 레그는 `[entry_idx .. L]` 내 마지막 `complete=True` UM 4시간봉 종가(`eval_ts = grid[u] + BAR_MS`)로 평가; 해당 구간에 UM 완전 4시간봉이 없으면 `[grid[entry_idx], TRAIN_CLOSE_MS)` 내 마지막 관측 UM 1분봉 종가(`eval_ts = last_1m_open_time + 60_000`)로 평가. 청산 편도 비용 차감, `eval_ts`까지 펀딩 정산.

### 4-2. 레그 손익식, 펀딩 소유권, 표본 일치 및 일간 회계·자정 귀속·MDD/지급능력 (V1 원문 그대로)
- **레그 손익식:**
  - `leg.gross = sign * (exit_price / entry_price - 1)` (`sign = +1` 롱, `-1` 숏).
  - 거래 비용(차감식): 기본 편도 `6bp`(4+2) = 왕복 `12bp`(`0.0012`); 스트레스 S1(2배) = 왕복 `24bp`(`0.0024`). 연속 사이클 동일 종목도 매 사이클 왕복 비용 전액 차감.
  - `leg.funding` (`entry_ts = grid[entry_idx]`, `actual_exit_ts = grid[actual_exit_idx]` 또는 `END_FAIL`의 `eval_ts`):
    - **`signed_strict`:** `entry_ts < t_f <= actual_exit_ts` 범위의 모든 정산 이벤트를 검사. `coverage_gap=True` 또는 `mark_price is None`이 1건이라도 있으면 `funding_unscorable`. 모두 정상이면 `leg.funding = sum(-sign * rate * mark_price / entry_price)`.
    - **`adverse_only`:** `entry_ts <= t_f <= actual_exit_ts` 범위(양 경계 포함)의 모든 정산 이벤트에 대해 `coverage_gap=True` 또는 `mark_price is None`을 **먼저 검사**해 1건이라도 있으면 즉시 `funding_unscorable`. 모두 정상이면 내부(`entry_ts < t_f < actual_exit_ts`)는 실제 부호, 경계(`t_f == entry_ts` 또는 `t_f == actual_exit_ts`)는 불리한 경우(`sign * rate > 0`)만 차감, 유리할 때 0.
    - **`price_only`:** 동일 채점 표본 위에서 `leg.funding = 0.0`.
  - `leg.net(p) = leg.gross + leg.funding(p) - 2 * side_cost`.
- **표본 일치 원칙(`funding_unscorable` 사이클 단위 일괄 제외):** 정책 `p`에서 사이클 `m`의 체결 레그 중 `funding_unscorable`이 1건이라도 있으면 **해당 사이클 `m` 전체(정상 형제 레그 포함)**를 정책 `p`의 사이클 통계, 레그 통계, 누적 순수익, 일간 MtM 곡선에서 일괄 제외한다.
- **완료 표본 `C` vs 포함 표본 `C+E`:**
  - `C`: `|E_{i_m}| >= 10`, `funding_unscorable == 0`, `END_FAIL == 0`, 완료 레그 `>= 1`인 사이클 (`R_m = sum(w * leg.net)`). `n_completed_cycles`, `Wilson`은 `C`에서만 계산.
  - `C+E`: `|E_{i_m}| >= 10`, `funding_unscorable == 0`, `(완료 레그 + END_FAIL 레그) >= 1`인 사이클 (`R_m = sum(w * leg.net)`).
  - `cycle_PF(p) = min(PF(C, p), PF(C+E, p))`, `cycle_EV(p) = min(EV(C, p), EV(C+E, p))`, `cum_net(p) = sum(R_m for m in C+E)`.
- **일간 Mark-to-Market 회계, 자정(`00:00Z`) 귀속, MDD 및 지급능력(`solvent`):**
  - 전체 UTC 날짜 축: `D_start = 2020-01-01` (`day = 18262`) ~ `D_end = 2023-11-06` (`day = 19667`), 총 `1,406`일(비보유일 0).
  - `C+E` 표본의 각 레그에 대해:
    - 진입일 `entry_day = entry_ts // 86_400_000` (`00:00Z` 진입은 당일 `entry_day`에 귀속).
    - 정상 청산 종료일 `exit_day = actual_exit_ts // 86_400_000` (`00:00Z` 시가 청산은 당일 `exit_day` 시점에 청산되며, 전일 마감→당일 `00:00Z` 청산 시가 갭 손익과 청산 편도 비용이 `exit_day`에 귀속 — `crypto.py::trade_daily_pnl`과 일치).
    - **`END_FAIL` 종료일:** 가격 평가 및 청산 편도 비용 종료일은 `exit_day = (eval_ts - 1) // 86_400_000`이다(`eval_ts`가 익일 `00:00Z`로 닫히는 마지막 완전 4h봉이면 직전일 `23:59:59.999`의 UTC 날짜). **"`eval_ts` 이후 0"은 가격 평가손익에만 적용**하며, `t_f <= eval_ts`인 반영 대상 펀딩(예: `t_f == eval_ts == 00:00Z`)은 아래 펀딩 귀속 규칙에 따라 정산일 `t_f // 86_400_000`에 별도 기표한다(`eval_ts <= TRAIN_CLOSE_MS = 2023-11-06T16:00:00Z`이므로 `t_f // 86_400_000 <= D_end`가 항상 보장됨).
    - 일별 가격 평가손익: `previous_mark = entry_price`로 시작해 `d = entry_day .. exit_day`를 순회하며, `d < exit_day`이면 UTC 날짜 `d` 내 마지막 관측 UM 1분봉 종가(`open_time < (d+1)*86_400_000` AND `open_time < actual_exit_ts`)를 `mark`로 두고(해당 일 전체 결손 시 `mark = previous_mark` 이월), `d == exit_day`이면 `mark = exit_price`로 두어 `w * sign * (mark - previous_mark) / entry_price`를 `daily_pnl[d]`에 가산하고 `previous_mark = mark`로 갱신한다.
    - 비용 귀속: 진입 편도 비용(`-w * side_cost`) → `entry_day`, 청산 편도 비용(`-w * side_cost`) → `exit_day`.
    - 펀딩 귀속: 실제 반영된 각 정산 이벤트 `t_f`의 현금흐름을 **`t_f // 86_400_000`**에 귀속(`00:00Z` 정산은 해당 날짜 `d`에 귀속, `crypto.py::trade_daily_pnl`과 일치).
  - **대사 검증:** `abs(sum(daily_pnl) - cum_net) <= 1e-9` 매 실행 assertion.
  - **자본곡선·MDD·지급능력(`metrics.py::curve_metrics`와 동일 산식):** `equity = 1.0`, `peak = 1.0`, `max_dd = 0.0`, `solvent = True`에서 일간 `daily_pnl[d]`를 순서대로 산술 누적(`equity += daily_pnl[d]`). 어느 날이든 `equity <= 0.0`이면 즉시 `equity = 0.0`, `solvent = False`, `max_dd = 1.0`으로 종료; 아니면 `peak = max(peak, equity)`, `max_dd = max(max_dd, (peak - equity) / peak)`. `annualized_sharpe = mean(daily_pnl) / stdev(daily_pnl, ddof=1) * sqrt(365)` (`solvent`이고 `stdev > 0`일 때, 아니면 `None`).

---

## 5. 파라미터 격자 (12설정, 비가장자리 2칸 — V1과 100% 동일)

- `W ∈ {6, 12, 24, 48}` (4h 봉 = 1일, 2일, 4일, 8일 룩백)
- `H ∈ {12, 24, 48}` (4h 봉 = 2일, 4일, 8일 비중복 보유·리밸런스 주기)
- 고정: `K = 3`, `MIN_UNIVERSE = 10`, `WARMUP_BARS = 180`.
- 전개 순서: `W` 오름차순 → `H` 오름차순 (`CR-SPOTFLOW-XS-V2-01` ~ `12`).
- 가장자리(10칸): `W ∈ {6, 48}` 또는 `H ∈ {12, 48}`.
- **비가장자리 내부 칸(2칸):** `(W=12, H=24)`(ID 05), `(W=24, H=24)`(ID 08).
- 평탄도 이웃: 숫자 축(`W` 또는 `H`) 하나만 한 칸 바꾼 4개 이웃.
- 결과 전 거래 수 추정: `H=12` ~685사이클, `H=24` ~342사이클, `H=48` ~171사이클(모두 ≥ 100 예상, 확인 전).

---

## 6. 귀무검정, 폐기 기준(`X5`, `X1`–`X4`), 후보 판정 및 교차가족 참고 상관

### 6-1. 동일 칸 양 정책 엄격 불리언 (`adverse_only` AND `signed_strict`)
- 모든 관문은 **같은 내부 칸 `c ∈ {(12, 24), (24, 24)}`이 `adverse_only`와 `signed_strict` 두 정책 모두에서 동시에 통과**해야 한다.

### 6-2. 귀무검정 (시드 `20261122`, 결정론적 RNG 순서, 공유 추첨 — V1 원문 그대로)
- 판정 통계량은 `C+E` 표본의 포트폴리오 누적 순수익률 `cum_net(p)`이며, `cum_net(p) > p95_null(p)` (`p95 = sorted[ceil(0.95 * R) - 1]`)가 **두 정책 모두에서 성립**해야 한다.
1. **무작위 진입 귀무 (유효 200회 / 시도 상한 400회):**
   - 단일 `Random(20261122)`로 시도 1..400 순차 생성. **비검열(`x_m < N_bars`) AND 적격(`|E_{i_m}| >= 10`) 사이클만 시간순으로 RNG를 소비**한다(`right_censored` 및 `skipped_thin_universe` 사이클은 RNG를 소비하지 않음). 각 소비 사이클에서 `picked = rng.sample(sorted(E_{i_m}), 6)`을 뽑아 `picked[0:3]`을 롱 후보(우선순위 0,1,2), `picked[3:6]`을 숏 후보(우선순위 0,1,2)로 배정한다.
   - **동일 추첨을 두 정책 모두에 실행**, 두 정책 모두 `X5 <= 5%`이고 `n_eligible_cycles > 0`일 때만 유효 반복. 400회 안에 유효 200회 미달 시 미판정(실패).
2. **순환이동 귀무 (유효 1,000회 / 시도 상한 2,000회):**
   - 단일 `Random(20261122)`로 시도 1..2000 순차 생성. 매 시도마다 고정 30종목을 **알파벳 오름차순(`AAVEUSDT`..`XRPUSDT`)으로 순회**하며, 전체 TRAIN 격자 `0..N_bars-1`에서 해당 종목 `s`의 원시 점수 `D`가 유한 실수인 인덱스의 시간순 목록 `idx = [i for i in range(N_bars) if D[s][i] is not None]`(길이 `L_s = len(idx)`)에 대해 오프셋 `k_s`를 1회 추첨한다:
     - `L_s >= 41`: `k_s = rng.randint(20, L_s - 20)` (엄격 `k_s != 0`)
     - `4 <= L_s < 41`: `m_s = max(1, L_s // 4)`, `k_s = rng.randint(m_s, L_s - m_s)` (엄격 `1 <= k_s <= L_s - 1`)
     - `L_s < 4`: RNG 미소비, `k_s = 0` 유지(보고서에 해당 심볼 목록 명시).
   - **원형 재배치 공식:** 모든 `j = 0..L_s-1`에 대해 `D_shifted[s][idx[j]] = D[s][idx[(j - k_s) % L_s]]`로 재배치하고, `i not in idx`인 모든 결측/워밍업 위치는 `None`으로 그대로 보존한다. 이동된 점수 행렬로 단일 전순위 재선정 후 **동일 시도를 두 정책 모두에서** 실행. 두 정책 모두 `X5 <= 5%`일 때만 유효 반복. 2,000회 안에 유효 1,000회 미달 시 미판정(실패).

### 6-3. 폐기 기준 (`X5`, `X1`–`X4`) — 엄격 우선순위 (V1과 100% 동일)
- **`X5`:** 예정 레그 1건은 상호배타 우선순위 `skipped_deferred_overlap` > `skipped_slot_cap` > `entry_missing` > `end_fail` > `funding_unscorable`로 최대 1회만 손상 레그(`impaired`) 계수. 분모 `scheduled_legs = 6 * n_eligible_cycles` (`right_censored`는 분자·분모 제외). 12설정 × {기본, `S1`, `S2`} × {`adverse_only`, `signed_strict`} 중 어느 하나라도 `RUN_INVALID`, `n_eligible_cycles == 0`, 또는 `impaired / scheduled_legs > 0.05`이면 가족 전체 **`X5`** 폐기.
- **`X1`:** `pass_X1(c)` := `n_completed_cycles(c, adv) >= 100 AND n_completed_cycles(c, sig) >= 100`. 내부 2칸 모두 `False`면 **`X1`** 폐기.
- **`X2`:** `pass_X2(c)` := `pass_X1(c) AND cycle_PF(c, adv) >= 1.30 AND cycle_EV(c, adv) >= 15.0 AND cycle_PF(c, sig) >= 1.30 AND cycle_EV(c, sig) >= 15.0`. 내부 2칸 모두 `False`면 **`X2`** 폐기.
- **`X3`:** `pass_X3(c)` := `pass_X2(c) AND cum_net(c, S1, adv) > 0 AND cum_net(c, S2, adv) > 0 AND cum_net(c, S1, sig) > 0 AND cum_net(c, S2, sig) > 0`. 내부 2칸 모두 `False`면 **`X3`** 폐기.
- **`X4`:** `pass_X4(c)` := `pass_X3(c) AND pass_random_null(c, adv) AND pass_random_null(c, sig) AND pass_circular_null(c, adv) AND pass_circular_null(c, sig) AND pass_plateau(c, adv) AND pass_plateau(c, sig)`.
  - `pass_plateau(c, p)`: 정책 `p`의 4개 축 인접 이웃 모두 유효(`X5` 통과), `cum_net(c, p) > 0`, `#{nb : cum_net(nb, p) >= 0.5 * cum_net(c, p)} / 4 >= 0.70` (3/4 이상). 내부 2칸 모두 `False`면 **`X4`** 폐기.

### 6-4. TRAIN 후보 자격 게이트 (`TRAIN_ONLY_NOT_G`) 및 블록 부트스트랩 산식 (V1과 동일, `N_eff = 6,248` 반영)
- **필수 통과 항목(동일 내부 칸 `c`가 양 정책 모두에서 1~7 전부 충족):**
  1. `pass_X4(c) == True`.
  2. **사이클 Wilson 95% 하한(`C` 표본):** `wilson_lower_95 > breakeven_win_rate = avg_loss / (avg_win + avg_loss)` (순수익 `<= 0` 사이클은 비승리; `avg_win` 또는 `avg_loss`가 `None`이면 실패).
  3. **일간 MtM 곡선:** `cum_net > 0`, `MDD < cum_net / 2`, `annualized_sharpe >= 1.0`, `solvent == True`.
  4. **다중검정 보정(`AGENTS.md` §2.2, `C+E` 표본 `R = [R_0..R_{T-1}]`):**
     - **단측 정규근사 p:** `T >= 2`이고 `sd(R, ddof=1) > 0`일 때 `z = mean(R) / (sd(R) / sqrt(T))`, `p_norm = 1 - Phi(z)` (퇴화 표본 `T < 2` 또는 `sd == 0`이면 `p_norm = 1.0`). 요구: `p_norm <= 0.05 / N_eff`.
     - **이동 블록 부트스트랩 p (`B = 250,000`, 시드 `20261122`):** 유효 사이클 시간순 벡터 `R`(길이 `T`)을 귀무 중심화 `Z_j = R_j - mean(R)`한다. 블록 길이 `b = 3` 원형 블록의 시작점 `ceil(T/3)`개를 `{0..T-1}`에서 균등 복원 추출해 연결한 뒤 길이 `T`로 절단해 `B = 250,000`회 재표본 `Z^{*(r)}`을 만들고 `p_boot = (1 + #{r : mean(Z^{*(r)}) >= mean(R)}) / (B + 1)`을 계산한다(퇴화 표본 `T < 2` 또는 `sd == 0`이면 `p_boot = 1.0`; `N_eff = 6,248`에서 Bonferroni 임계 `0.05 / 6,248 = 8.002561e-6`, `B = 250,000` 기준 초과 횟수 `k=0` → `3.999984e-6`, `k=1` → `7.999968e-6` 통과, `k>=2` → `>= 1.199995e-5` 탈락). 요구: `p_boot <= 0.05 / N_eff`.
  5. **2022 약세장 상대성과(`AGENTS.md` §2.6):** `2022-01-01..2022-12-31` 전략 일간 누적 순수익률 ≥ 동일 기간 TRAIN `BTCUSDT` UM 매수보유 수익률.
  6. **수익 집중도:** 단일 UTC 연도 일간 순손익 기여 `< 50%` (전체 순손익 `<= 0`이면 실패).
  7. **상위 3종목 제외(`C+E` 표본 레그):** 누적 순손익 상위 3종목 레그 제거 후 `leg_EV >= 15.0bp` AND `leg_PF >= 1.30`.
  - 내부 2칸 모두 통과 시 `min(cum_net_adv, cum_net_sig)` 큰 칸, 동률 시 `W` 작은 칸 1개 선정.
- **참고 보고 전용 지표:** 레그 단위 Wilson/PF/EV, 반기별 집중도, 2022 BTC 현물 수익률, 동일 표본 `price_only` 분해 수익, 평균·최대 슬롯 점유율 및 시가/NAV 총·순노출.
- **구조적 G 미충족 명시:** 1~7 통과해도 2018 자료 부재(`판정 불가`), 30종목 생존편향, `codex3 미승인`으로 **G 통과 아님 / G 승격용 동결(`FROZEN_*`) 불가 / TEST 미제출(`TRAIN_ONLY_NOT_G`)**.

### 6-5. 교차가족 상관 및 독립 증거 집계 (`AGENTS.md` §2.9)
- **독립 후보 집계:** 1라운드의 두 가족(`CR-SPOTFLOW-XS-V1` = `X5`, `CR-BASIS-XS-V1` = `X2`)은 모두 후보 0건으로 영구 종결되었으므로, 본 라운드에서 `CR-SPOTFLOW-XS-V2`가 1~7 관문을 통과하면 단독 후보 1건(`cluster_mode = "single_family"`, `TRAIN_ONLY_NOT_G`), 탈락하면 0건(`cluster_mode = "none"`)으로 집계한다.
- **참고 진단 상관(사전 고정 규칙, 후보 수 판정 미반영, 실행 시점 및 실패 범위 분리):**
  - **실행 시점 및 실패 범위:** §6-5 참고 상관은 `CR-SPOTFLOW-XS-V2`의 TRAIN 1회 실행이 종료되어 V2 결과 JSON과 `TRAIN_TRIALS.csv` 12행 원자적 기록이 **모두 완료된 뒤** 별도의 읽기 전용 후처리 진단 CLI(`cr_spotflow_xs_v2.py --correlate-basis ...`)로 실행한다. 따라서 §6-5 입력 JSON 무결성 거부(`RunInvalid`)는 **참고 진단 출력에만 적용**되며, 이미 완료된 `CR-SPOTFLOW-XS-V2`의 TRAIN 결과 JSON, 장부 12행 및 후보 판정에는 일절 영향을 주지 않는다.
  - **입력 결과 JSON 바이트·출처 무결성 검증(fail-closed):** 두 결과 JSON 모두 `require_within_trading_data` 경로를 확인한다. `CR-BASIS-XS-V1` 결과 JSON(`trading_data/cache/orderblock/runs/CR-BASIS-XS-V1-f4779ebb-result.json`)은 **원본 파일 바이트 SHA-256 == `2a74dfc83d8db7ba19e62f0a651b00a33ec3bc3e82997ab09182fd8ba93fc6a5`**(파싱 전 바이트 수준 변조 검출)과 출처 메타데이터 `family == "CR-BASIS-XS-V1"`, `prereg_sha256 == "10b186ec61cbd3c7442fbd9cb66e8d46041530fbb519e3d4690779368bddb626"`, `code_sha256 == "f4779ebba6d5069ce314aeb89d6bd261398e0a6a55558b8381f59fe195053318"`을 모두 검증한다. `CR-SPOTFLOW-XS-V2` 결과 JSON은 `family == "CR-SPOTFLOW-XS-V2"`, 고정 V2 `prereg_sha256`, 승인 V2 `code_sha256`(및 호출 시 V2 파일 바이트 SHA-256이 주어지면 일치)을 검증한다(1건이라도 불일치 시 참고 진단 단계에서 즉시 `RunInvalid` 거부).
  - **대표 내부 칸 사전 고정 규칙(`cr_engine_v1.py::cross_family_correlation`과 동일):** 각 가족에서 `selected_candidate`가 존재하면 그 칸을 쓰고, 없으면 `interior == True AND x5_fail == False`인 내부 칸(`(12, 24)`, `(24, 24)`) 중 `min(cum_net_adv, cum_net_sig)`가 큰 칸(동률 시 `W`가 작은 칸)을 선택한다(`CR-BASIS-XS-V1`의 경우 사전 확정된 내부 대표 칸은 `(24, 24)`).
  - **벡터 사전 검증, 정렬 및 `undetermined` 규칙:** 공통 TRAIN UTC 날짜 축(`2020-01-01..2023-11-06`, 정확히 `1,406`일) 위에서 정책별(`adverse_only`끼리 `corr_adv`, `signed_strict`끼리 `corr_sig`) Pearson 상관을 계산한다. 공용 `cr_engine_v1.cross_family_correlation`을 호출하기 전에 V2 래퍼가 두 `daily_pnl` 벡터의 타입(`list`)·길이(`== 1,406`)·모든 원소가 `isinstance(x, (int, float)) and not isinstance(x, bool)`이고 `try: fx = float(x)` 변환이 `OverflowError` 없이 성공하며 `isfinite(fx)`임을 **사전 검증**한다(`null`/`bool`/문자열/`NaN`/`Inf`로 인한 `TypeError`와 float 변환 불가 초대형 JSON 정수로 인한 `OverflowError`를 모두 차단). 어느 한 가족이라도 유효한 비-X5 대표 내부 칸이 없거나, `daily_pnl` 벡터 사전 검증에 실패하거나, 표본 분산이 `0`이면 예외를 내지 않고 해당 정책 상관을 `None` 및 `status = "undetermined"`로 기록한다.

---

## 7. 다중검정 분모(`N_eff`), 고정 스냅샷 절차, 코드 무결성 및 산출물

- **분모 산식(`PLAN_PARALLEL_CODEX_AGY_20261204.md` §§0·4):**
  $$N_{\text{eff}} = N_{\text{base}} + N_{\text{laneB\_R1}} + N_{\text{other\_lanes}} + N_{\text{laneB\_R3}}$$
  - `N_base = 6,176`: `STATUS.md`(codex3 `2026-12-02T17:39:41+09:00`) 잠정 기준값(역사 장부 전체 대사는 `codex3` 소관, 실행 전 미확인).
  - `N_laneB_R1 = 24`: 1라운드 레인 B 영구 산입 고유 설정 ID 24건(`CR-SPOTFLOW-XS-V1-01..12` 12건 + `CR-BASIS-XS-V1-01..12` 12건; `TRAIN_TRIALS.csv` 각 12행 보존).
  - `N_other_lanes = 36` (2026-12-04 `STATUS.md` 374행 기준 대사; 고정 직전 재확인): `2026-12-02T17:39:41+09:00` 이후 타 레인이 고정·반려한 고유 설정 ID 수 합계 — 레인 A 2라운드 `US-HEDGECONVEX-V1` 9건(363·364행, `01a2409a` 반려, 단일 산입) + `US-GOLDVOLUME-V1` 9건(364행, `01a2409c` 반려, 단일 산입) + 레인 A 3–4라운드 `US-JOINTDECLINE-V1` 9건(366행, `01a240b9` 반려, 단일 산입) + `US-FOREIGNLEAD-V1` 9건(367행 `0f3fc14f` 고정·369~373행 코드검토 및 TRAIN 1회 실행, 단일 산입) = `36`건 (`US-XTREND V5` 초안 +0, 374행 레인 C 과거 판정 레지스트리 등록 +0).
  - `N_laneB_R3 = 12`: 본 가족 `CR-SPOTFLOW-XS-V2-01..12` 고정(`PREREG 고정`) 또는 반려(`REJECT`) 시 `+12` (`DRAFT`/`REVISE`는 `+0`).
  - **최종 고정 시 공통 적용 분모:** `N_eff = 6,176 + 24 + 36 + 12 = 6,248` (`0.05 / 6,248 = 8.002561e-6`). 고정 시각(UTC)과 대사한 고유 설정 ID 목록을 고정 문서 헤더에 확정 기록하고, 확정된 단일 `N_eff`를 PREREG 고정본·러너(`N_EFF_V2`)·합성 테스트·결과 JSON·`TRAIN_TRIALS.csv` 장부에 공통 적용한다.
  - **설정 ID 기준 단일 산입:** `CR-SPOTFLOW-XS-V2-01..12` 및 타 레인의 모든 고유 설정 ID는 고정·반려·후속 로그·TRAIN 1회 장부 append·중단 중 어느 상태 전이를 거치더라도 **최대 1회**만 분모에 산입한다.
  - **`REVISE`(초안 보완) vs `REJECT`(반려/폐기):** `STATUS.md` 335–342행(`US-VOLSTATE-V1`) 및 레인 B 1라운드 선례와 동일하게, 고정 전 초안 명세 보완(`REVISE`, 분모 +0)은 폐기·중단 사유인 반려(`REJECT`, 분모 +12)와 구별한다. `REJECT` 시 본 가족을 즉시 폐기(분모 +12, 부활 금지)하며 같은 가족 반려 2회 시 계획 §4에 따라 레인 B 전체를 중단한다.
- **V2 코드 묶음 SHA-256 직렬화 형식 및 검증 시점:**
  - 대상(V2 실행 전이 의존성 7개, 저장소 루트 상대경로 사전순 고정):
    1. `scratchpad/strategy_bt/orderblock_loop/cr_common_v1.py`
    2. `scratchpad/strategy_bt/orderblock_loop/cr_engine_v1.py`
    3. `scratchpad/strategy_bt/orderblock_loop/cr_spotflow_xs_v1.py`
    4. `scratchpad/strategy_bt/orderblock_loop/cr_spotflow_xs_v2.py`
    5. `scratchpad/strategy_bt/orderblock_loop/ledger_writer_lock.py`
    6. `scratchpad/strategy_bt/orderblock_loop/metrics.py`
    7. `scratchpad/strategy_bt/orderblock_loop/research_paths.py`
  - **직렬화 형식:** 각 파일을 `require_within_repository`로 검증한 뒤 `[rel_path, sha256(bytes).hexdigest()]` 7항목 리스트를 `rel_path` 오름차순으로 `json.dumps(entries, separators=(",", ":"), ensure_ascii=True).encode("utf-8")`로 직렬화하고 그 SHA-256 hex digest를 `CODE_BUNDLE_SHA256_V2`로 사용한다.
  - **검증 시점(2중 검사):** ① TRAIN 실행 개시 전(`.CR-SPOTFLOW-XS-V2.attempted` 마커 생성 및 데이터 로드 직전) 승인 `--code-sha`와 `CODE_BUNDLE_SHA256_V2` 일치 검사, ② TRAIN 평가 완료 직후 결과 JSON 쓰기·장부 append 직전 재검사(실행 중 소스 변경 감지 시 즉시 `RunInvalid` 중단).
- **산출물(전부 저장소 `/home/noroot/CODE/Coin_Trade/` 내부):**
  - 사전등록: `scratchpad/strategy_bt/orderblock_loop/PREREG_CR_SPOTFLOW_XS_V2_20261204.md`
  - 러너: `scratchpad/strategy_bt/orderblock_loop/cr_spotflow_xs_v2.py`
  - 합성 테스트: `scratchpad/strategy_bt/orderblock_loop/tests/test_cr_spotflow_xs_v2.py`
  - 결과 JSON 및 마커: `trading_data/cache/orderblock/runs/CR-SPOTFLOW-XS-V2-<sha8>-result.json`, `.CR-SPOTFLOW-XS-V2.attempted`
  - 장부: TRAIN 실행 시 `TRAIN_TRIALS.csv`에 `ledger_writer_lock` 경유 11열 12행 1회 append(`TRAIN_ONLY_NOT_G`, `n_eff=6248`); 사전검토 반려(`REJECT`)로 TRAIN 미실행 시 장부 행 추가 0건(분모 +12만 산입).
  - 레지스트리(계획서 §6.1, 종료 시 필수): `scripts/research/registry.py::log_experiment`로 `docs/research/registry.jsonl`에 `CR-SPOTFLOW-XS-V2` 1행 추가 및 `docs/research/INDEX.md` 자동 갱신(직접 편집 금지). TRAIN 완료 시 결과에 따라 `track="coin"`, `verdict="REJECT"`(폐기 시) / `"VALIDATION_REQUIRED"`(TRAIN 후보 통과 시, `TRAIN_ONLY_NOT_G` 한계 명시) / `"NOT_EVALUABLE"`(`X5` 중단 시)로 기록하며, **사전검토·코드검토 반려로 성과를 못 본 채 종료되는 경우에도 반드시 `track="coin"`, `verdict="NOT_EVALUABLE"`로 1행 기록**한다.
  - 보고서(계획서 §6.3): `scratchpad/strategy_bt/orderblock_loop/REPORT_B_R2_20261204.md` (및 `REPORT_B_20261204.md` 말미에 1라운드 원문 무변경 상태로 V2 결과 또는 반려 사유 요약과 레인 B 가족별 버림/보류/업그레이드 정리 표 추가, `codex3 미승인` 명시).
