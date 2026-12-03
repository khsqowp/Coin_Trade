# PREREG 고정 — CR-SPOTFLOW-XS-V1: 현물−선물 테이커 흐름 괴리 횡단면 롱숏 (4h, 30종목) — 2026-12-04

> **상태: 고정(FROZEN, 2026-12-03T23:55:21Z / 2026-12-04 08:55:21 KST, 결과 열람 전, 분모 +12 산입).**
> - 독립 사전검토 통과(`PASS`): 독립 `codex exec` (`01a23e54-b159-7040-894b-fce05fa73255`, Rev 4, 읽기 전용). **공식 `codex3 미승인`**(`PLAN_PARALLEL_CODEX_AGY_20261204.md` §0.6).
> - **공통 고정 스냅샷 분모(`§7`):** `N_base = 6,176`(STATUS.md `2026-12-02T17:39:41+09:00` codex3 잠정값) + `N_other_lanes = 0`(공통 고정 직전 STATUS.md 대사 확인) + `N_laneB = 24`(본 가족 +12, `CR-BASIS-XS-V1` +12) = **`N_eff = 6,200`** (`0.05 / 6,200 = 8.064516e-6`).
> - 작성: 레인 B(AGY, `PLAN_PARALLEL_CODEX_AGY_20261204.md` §3).
> - **개정 4 이력(2026-12-04, 고정 전, 분모 +0):** 직전 보완 요청 2점(자정 `END_FAIL`의 가격 MtM 종료 vs `t_f == eval_ts` 펀딩 정산일 기표 분리, 순환이동 유한 인덱스 범위 `0..N_bars-1` 및 재배치 공식 `shifted[idx[j]] = original[idx[(j - k_s) % L_s]]`)을 반영했다.
> - **개정 3 이력(2026-12-04, 고정 전, 분모 +0):** 독립 `codex exec` 3차 사전검토(`REVISE`, `STATUS.md` 335–342행 `US-VOLSTATE-V1` 선례와 동일한 초안 보완 단계, 분모 +0)의 5개 세부 차단점을 전부 닫았다.
> - **공식 G 판정 불가(`TRAIN_ONLY_NOT_G`) 및 `codex3 미승인` 명시:** 본 실행은 ① 현재 상장 30종목 생존편향 유니버스, ② 바이낸스 UM 무기한선물 2020-01 시작(2018 약세장 자료 없음 → `판정 불가`), ③ 공식 `codex3`가 아닌 독립 `codex exec` 검토이므로 **G 통과를 주장하지 않으며, 동결(`FROZEN_*`)·TEST·2026-06-01 이후·BTC 단독 TEST 경로를 열지 않는다.**
> - 설정 ID: `CR-SPOTFLOW-XS-V1-01` ~ `CR-SPOTFLOW-XS-V1-12` (12설정).

---

## 0. 중복 점검 및 `docs/research/INDEX.md` 코인 52건 REJECT 요약 (초안 최상단 필수)

### 0-1. `docs/research/INDEX.md` 코인 52건 현황 및 REJECT 45건 사유 요약
`docs/research/INDEX.md` 코인 항목 총 **52건** 중 판정 분포는 **REJECT 45건**, VALIDATION_REQUIRED 5건, PASS 1건, NOT_EVALUABLE 1건이다. REJECT 45건의 사유는 다음과 같다:
1. **LLM·ML 예측(ID 1–3, 5 — 4건):** ID 1–2는 3분류·방향 적중률이 무작위(33%)·always_up(52~56%) 기준선과 구분되지 않거나 하회해 기각; ID 3·5(P4/P4c)는 AUC 미미·폴드 불안정·Holm 보정 비유의·전략화 손실로 기각.
2. **차트 셋업·SMC/OB·지표 합류(ID 6–21, 98 — 17건):** P5–P9·ID 98은 목표 적중률/M2(75%/80%) 미달, 손익분기 미달, 과도한 MDD 또는 짧은 시험 기간으로 기각.
3. **가격행동·단기 평균회귀·선물 단일 테이커(ID 23–24, 27–34, 51–52, 54–56, 58, 61–62 — 18건):** 목표선 도달률·net-positive 비율·커버리지 미달, 비용 후 평균 순수익 음수 또는 95% CI 0 포함·베이스라인 열위로 기각.
4. **과거 포트폴리오 CAGR/Sharpe 탐색(ID 64 — 1건):** 다중검정 보정 후 기각.
5. **펀딩비 차익거래(ID 67 — 1건):** 동일 종목 현물+선물 캐리 전략, 사이클 승률 0.8%로 기각(`AGENTS.md` §2.11 금지).
6. **선물 횡단면 수익률 스크린(ID 78 — 1건):** IS 고 Calmar 대안 전부 OOS 붕괴(−0.5~0.3).
7. **펀딩 역방향 오버레이(ID 81 — 1건):** 보류구간·워크포워드 OOS 모두 라이브 기준선 열위.
8. **단일종목 1h 펀딩 극단 역배팅(ID 104–105 — 2건):** M2 24.65~25.04%, 순평균 −0.0041%~+0.0058%, 스트레스 −0.19~−0.20%로 기각.

### 0-2. 기존 전 라운드 및 금지 규칙 대비 중복 점검 결과

| 비교 대상 | 가장 가까운 기존 가설 | 구성요소 공유 여부 및 본 가설(`CR-SPOTFLOW-XS-V1`)과의 차이 | 중복 판정 |
|---|---|---|---|
| `INDEX.md` 코인 REJECT 45건 | ID 31/32(선물 단일 테이커 돌파), ID 78(선물 횡단면 스크린) | ID 31/32와 테이커 불균형 개념, ID 78과 횡단면 순위 구조를 일부 공유하나 현물−선물 테이커 흐름 괴리 횡단면 L/S는 0건 | **정확 신호 중복 없음(일부 요소 공유 명시)** |
| `AGENTS.md` §2.11 / `INDEX.md` ID 67 | 펀딩비 차익거래(`funding-rate-arb`) | 동일 종목 현물+선물 캐리가 아닌 다종목 UM 선물 횡단면 주문흐름 전략 | **금지 전략 아님** |
| `RB500-COIN` (F1–F9) | F5(거래량 급증 + 봉 방향 추종), F4(알트 RS 롱) | 현물−선물 테이커 매수 비중 괴리 아님 | **중복 없음** |
| `RB1000-COINA` (D1–D7) | D5(`D5_TAKER_FLOW_IMBALANCE`) | D5와 선물 테이커 입력 절반 공유. 단 D5는 선물 단독 시계열 z-score + 단일종목 ATR 손절/목표였고, 본 가설은 현물−선물 괴리 횡단면 L/S | **신호·구조 비중복(선물 입력 절반 공유 명시)** |
| `RB1000-COINB` (C1–C8) | C1–C3(수익률 반전·모멘텀·저변동 횡단면 L/S) | 횡단면 L/S 구조만 공유, 신호는 가격 패턴이 아닌 현물−선물 테이커 흐름 괴리 | **신호 비중복(구조 공유 명시)** |
| `EXPLORE500` / `EXPLORE1000` | 현물 미연결(`data-blocked`) | 로컬 `spot_klines_1m` 미연결로 미실행 | **중복 없음** |
| `PREREG_COINA131_CLUSTER_AWARE` | 탑트레이더 롱숏비율 역배팅(`um_metrics`) | 데이터·신호 완전 별개(claude2 초안 미접촉) | **중복 없음** |
| 폐기된 미국·한국 가족 | `US-PAIRMR/ONID/CAL/XSRANK/VOLSTATE/XTREND V4`, 한국 전체 | 자산군·메커니즘 완전 분리 | **중복 없음** |
| 레인 B 가족 2 (`CR-BASIS-XS-V1`) | 현물−선물 로그 베이시스 횡단면 L/S | 같은 30종목·4h 리밸런스 기간 공유 → 독립 증거 여부는 §6-5 일간 상관 `< 0.5`로 판정 | **§6-5 사후 검증 필수** |

---

## 1. 경제적 메커니즘 가설

- 암호화폐 시장에서 **현물(`spot_klines_1m`)**의 테이커 매수 비중은 비레버리지 실수요·실매도 흐름을, **무기한선물(`um_klines_1m`)**의 테이커 매수 비중은 레버리지 투기 흐름을 반영한다.
- 현물 테이커 매수 우위가 선물보다 큰 종목($D > 0$)은 현물 실수요가 선물 매도를 흡수해 선물 가격으로 상승 압력이 전이되고, 선물 테이커 매수만 과열되고 현물이 뒤따르지 않는 종목($D < 0$)은 레버리지 포지션 되돌림 압력이 커진다는 가설을 검정한다.
- 매 리밸런스마다 30종목 횡단면 상위 3종목 롱 + 하위 3종목 숏(초기자본 기준 명목 롱 50% / 숏 50%)으로 구성해 시장 방향성 노출을 줄인다(종목별 베타 차이·진입 결측 등으로 순수 BTC 베타가 정확히 0임을 보장하지는 않는다).

---

## 2. 데이터, 경로 가드, TRAIN 경계, 펀딩 결손 탐지 및 런타임 QA

### 2-1. 경로 가드 (fail-closed, 데이터 루트 vs 저장소 루트 구분)
- **데이터 경로 가드:** `TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data` 필수. 모든 시장데이터 읽기(`spot_klines_1m`, `um_klines_1m`, `um_fundingRate`, `um_markPriceKlines_1m`의 각 월 파일)와 모든 데이터 산출물 쓰기(`trading_data/cache/orderblock/runs/CR-SPOTFLOW-XS-V1-*.json`, 실행 마커 `.CR-SPOTFLOW-XS-V1.attempted`) 직전에 러너 자체가 `research_paths.require_trading_data_dir` 및 `research_paths.require_within_trading_data`를 직접 호출한다.
- **저장소 경로 가드:** 사전등록 문서(`PREREG_CR_SPOTFLOW_XS_V1_20261204.md`), 장부(`TRAIN_TRIALS.csv`, `ledger_writer_lock` 경유), 보고서(`REPORT_B_20261204.md`)는 `research_paths.require_within_repository`로 검증한다. 저장소 외부 파일·임시파일·캐시 생성 금지.

### 2-2. TRAIN 컷오프, 파일·행 접근 경계 및 입력 지문
- 코인 공통 60/40 분할 마감 경계: `TRAIN_CLOSE_MS = 1699286400000` (`2023-11-06T16:00:00Z`, `data_access.CRYPTO_COMMON_SPLIT_MS + 14_400_000`).
- **파일 수준 경계:** `spot_klines_1m`, `um_klines_1m`, `um_markPriceKlines_1m`, `um_fundingRate` 모두 파일명 `YYYY-MM > "2023-11"` 파일은 **열지 않는다**.
- **2023-11 혼합 월 파일의 접근 경계 정직 명시:** 로컬 아카이브 `2023-11.parquet`는 월 단위 파일이므로 파일 안에 `2023-11-06` 이후 행이 물리적으로 함께 존재한다. 기존 코인 전 라운드(`data_access.py`, R2–R51·RB500·RB1000)와 동일하게 별도 원본 복사를 만들지 않고, PyArrow 행 필터(`open_time < 1699286400000`, 펀딩 `calc_time <= 1699286400000 + 1000`)와 로드 직후 정규화 시각 assertion으로 **반환 행 수준의 논리적 차단(컷오프 이후 행 0건 유입)**을 강제한다(물리적 파일 바이트 미접근을 주장하지 않는다).
- **입력 지문 직렬화 형식:** 실행 시 실제 연 모든 입력 파일에 대해 `TRADING_DATA_DIR` 기준 상대경로 `rel_path` 오름차순으로 `[rel_path, size_bytes, file_sha256_hex]` 리스트를 만들고, `json.dumps(entries, separators=(",", ":"), ensure_ascii=True).encode("utf-8")`의 SHA-256 hex digest를 `input_fingerprint_sha256`로 결과 JSON과 장부 `metric`에 기록한다(연 파일 수 포함).
- **BTC 2022 약세장 벤치마크 원천:** 별도 BTC 경로를 열지 않고 위 가드를 통과해 이미 로드한 동일 TRAIN `BTCUSDT` `um_klines_1m` (보조: `spot_klines_1m`)만 사용한다. TEST(`> 2023-11-06T16:00:00Z`), 2026-06-01 이후, BTC 단독 TEST 경로(`wonyotti_bitmex`, `kraken`, `gate`, `data_long` 등) 코드 경로 없음.
- **필수 합성 격리 테스트(§7 테스트 파일에 포함):**
  1. 합성 `2023-11.parquet`에서 `open_time >= TRAIN_CLOSE_MS`인 1분봉과 **정규화 정산 시각 `t_f > TRAIN_CLOSE_MS`**인 펀딩 행을 변조해도(원본 파일 해시 `input_fingerprint_sha256`은 변하는 것이 정상) 집계 봉·신호·체결·모든 성과 지표가 비트 동일함을 검증(참고: `calc_time = TRAIN_CLOSE_MS + 500`은 `t_f = TRAIN_CLOSE_MS`로 정규화되어 TRAIN 경계 정산에 속하므로 변조 대상이 아님).
  2. 체결 슬롯의 첫 1분(`m=0`)은 유지하고 `m=1..239`를 변조·삭제해도 체결가와 체결 여부가 불변임을 검증.

### 2-3. 펀딩 정규화, 격자 정합성, 결손(`coverage_gap`) 생성 및 마크 QA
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

### 2-4. 고정 유니버스 (30종목) 및 1분봉 런타임 QA 불변식
로컬 `spot_klines_1m` ∩ `um_klines_1m` ∩ `um_fundingRate` (`<= 2023-11`) 30종목(알파벳 순):
`AAVEUSDT, ADAUSDT, APTUSDT, ARBUSDT, ATOMUSDT, AVAXUSDT, BCHUSDT, BNBUSDT, BTCUSDT, CRVUSDT, DOGEUSDT, DOTUSDT, ETCUSDT, ETHUSDT, FILUSDT, HBARUSDT, INJUSDT, LINKUSDT, LTCUSDT, NEARUSDT, OPUSDT, RUNEUSDT, SEIUSDT, SOLUSDT, SUIUSDT, TIAUSDT, TRXUSDT, UNIUSDT, WLDUSDT, XRPUSDT`.
- **1분봉 런타임 QA 불변식(1건 위반 시 즉시 `RUN_INVALID` / `X5`):**
  1. `open_time` 정수 ms(`10^12 <= open_time < 10^14`), `open_time % 60_000 == 0`, `open_time < 1699286400000`, 종목 내 엄격 단조 증가(중복 0).
  2. `open, high, low, close` 유한 실수 `> 0`, `low <= min(open, close) <= max(open, close) <= high`.
  3. `quote_volume` 유한 실수 `>= 0`; `taker_buy_quote_volume` 유한 실수 `>= 0` 및 `<= quote_volume * (1 + 1e-6)`.

---

## 3. 4시간봉 집계 및 신호 정의 (엄격 인과)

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

## 4. 체결, 진입 명목 한도, 이연, 펀딩 소유권 및 일간 회계 규약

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

### 4-2. 레그 손익식, 펀딩 소유권, 표본 일치 및 일간 회계·자정 귀속·MDD/지급능력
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

## 5. 파라미터 격자 (12설정, 비가장자리 2칸)

- `W ∈ {6, 12, 24, 48}` (4h 봉 = 1일, 2일, 4일, 8일 룩백)
- `H ∈ {12, 24, 48}` (4h 봉 = 2일, 4일, 8일 비중복 보유·리밸런스 주기)
- 고정: `K = 3`, `MIN_UNIVERSE = 10`, `WARMUP_BARS = 180`.
- 전개 순서: `W` 오름차순 → `H` 오름차순 (`CR-SPOTFLOW-XS-V1-01` ~ `12`).
- 가장자리(10칸): `W ∈ {6, 48}` 또는 `H ∈ {12, 48}`.
- **비가장자리 내부 칸(2칸):** `(W=12, H=24)`(ID 05), `(W=24, H=24)`(ID 08).
- 평탄도 이웃: 숫자 축(`W` 또는 `H`) 하나만 한 칸 바꾼 4개 이웃.
- 결과 전 거래 수 추정: `H=12` ~685사이클, `H=24` ~342사이클, `H=48` ~171사이클(모두 ≥ 100 예상, 확인 전).

---

## 6. 귀무검정, 폐기 기준(`X5`, `X1`–`X4`), 후보 판정 및 교차가족 상관

### 6-1. 동일 칸 양 정책 엄격 불리언 (`adverse_only` AND `signed_strict`)
- 모든 관문은 **같은 내부 칸 `c ∈ {(12, 24), (24, 24)}`이 `adverse_only`와 `signed_strict` 두 정책 모두에서 동시에 통과**해야 한다.

### 6-2. 귀무검정 (시드 `20261122`, 결정론적 RNG 순서, 공유 추첨)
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

### 6-3. 폐기 기준 (`X5`, `X1`–`X4`) — 엄격 우선순위
- **`X5`:** 예정 레그 1건은 상호배타 우선순위 `skipped_deferred_overlap` > `skipped_slot_cap` > `entry_missing` > `end_fail` > `funding_unscorable`로 최대 1회만 손상 레그(`impaired`) 계수. 분모 `scheduled_legs = 6 * n_eligible_cycles` (`right_censored`는 분자·분모 제외). 12설정 × {기본, `S1`, `S2`} × {`adverse_only`, `signed_strict`} 중 어느 하나라도 `RUN_INVALID`, `n_eligible_cycles == 0`, 또는 `impaired / scheduled_legs > 0.05`이면 가족 전체 **`X5`** 폐기.
- **`X1`:** `pass_X1(c)` := `n_completed_cycles(c, adv) >= 100 AND n_completed_cycles(c, sig) >= 100`. 내부 2칸 모두 `False`면 **`X1`** 폐기.
- **`X2`:** `pass_X2(c)` := `pass_X1(c) AND cycle_PF(c, adv) >= 1.30 AND cycle_EV(c, adv) >= 15.0 AND cycle_PF(c, sig) >= 1.30 AND cycle_EV(c, sig) >= 15.0`. 내부 2칸 모두 `False`면 **`X2`** 폐기.
- **`X3`:** `pass_X3(c)` := `pass_X2(c) AND cum_net(c, S1, adv) > 0 AND cum_net(c, S2, adv) > 0 AND cum_net(c, S1, sig) > 0 AND cum_net(c, S2, sig) > 0`. 내부 2칸 모두 `False`면 **`X3`** 폐기.
- **`X4`:** `pass_X4(c)` := `pass_X3(c) AND pass_random_null(c, adv) AND pass_random_null(c, sig) AND pass_circular_null(c, adv) AND pass_circular_null(c, sig) AND pass_plateau(c, adv) AND pass_plateau(c, sig)`.
  - `pass_plateau(c, p)`: 정책 `p`의 4개 축 인접 이웃 모두 유효(`X5` 통과), `cum_net(c, p) > 0`, `#{nb : cum_net(nb, p) >= 0.5 * cum_net(c, p)} / 4 >= 0.70` (3/4 이상). 내부 2칸 모두 `False`면 **`X4`** 폐기.

### 6-4. TRAIN 후보 자격 게이트 (`TRAIN_ONLY_NOT_G`) 및 블록 부트스트랩 산식
- **필수 통과 항목(동일 내부 칸 `c`가 양 정책 모두에서 1~7 전부 충족):**
  1. `pass_X4(c) == True`.
  2. **사이클 Wilson 95% 하한(`C` 표본):** `wilson_lower_95 > breakeven_win_rate = avg_loss / (avg_win + avg_loss)` (순수익 `<= 0` 사이클은 비승리; `avg_win` 또는 `avg_loss`가 `None`이면 실패).
  3. **일간 MtM 곡선:** `cum_net > 0`, `MDD < cum_net / 2`, `annualized_sharpe >= 1.0`, `solvent == True`.
  4. **다중검정 보정(`AGENTS.md` §2.2, `C+E` 표본 `R = [R_0..R_{T-1}]`):**
     - **단측 정규근사 p:** `T >= 2`이고 `sd(R, ddof=1) > 0`일 때 `z = mean(R) / (sd(R) / sqrt(T))`, `p_norm = 1 - Phi(z)` (퇴화 표본 `T < 2` 또는 `sd == 0`이면 `p_norm = 1.0`). 요구: `p_norm <= 0.05 / N_eff`.
     - **이동 블록 부트스트랩 p (`B = 250,000`, 시드 `20261122`):** 유효 사이클 시간순 벡터 `R`(길이 `T`)을 귀무 중심화 `Z_j = R_j - mean(R)`한다. 블록 길이 `b = 3` 원형 블록의 시작점 `ceil(T/3)`개를 `{0..T-1}`에서 균등 복원 추출해 연결한 뒤 길이 `T`로 절단해 `B = 250,000`회 재표본 `Z^{*(r)}`을 만들고 `p_boot = (1 + #{r : mean(Z^{*(r)}) >= mean(R)}) / (B + 1)`을 계산한다(퇴화 표본 `T < 2` 또는 `sd == 0`이면 `p_boot = 1.0`). 요구: `p_boot <= 0.05 / N_eff`.
  5. **2022 약세장 상대성과(`AGENTS.md` §2.6):** `2022-01-01..2022-12-31` 전략 일간 누적 순수익률 ≥ 동일 기간 TRAIN `BTCUSDT` UM 매수보유 수익률.
  6. **수익 집중도:** 단일 UTC 연도 일간 순손익 기여 `< 50%` (전체 순손익 `<= 0`이면 실패).
  7. **상위 3종목 제외(`C+E` 표본 레그):** 누적 순손익 상위 3종목 레그 제거 후 `leg_EV >= 15.0bp` AND `leg_PF >= 1.30`.
  - 내부 2칸 모두 통과 시 `min(cum_net_adv, cum_net_sig)` 큰 칸, 동률 시 `W` 작은 칸 1개 선정.
- **참고 보고 전용 지표:** 레그 단위 Wilson/PF/EV, 반기별 집중도, 2022 BTC 현물 수익률, 동일 표본 `price_only` 분해 수익, 평균·최대 슬롯 점유율 및 시가/NAV 총·순노출.
- **구조적 G 미충족 명시:** 1~7 통과해도 2018 자료 부재(`판정 불가`), 30종목 생존편향, `codex3 미승인`으로 **G 통과 아님 / 동결 불가 / TEST 미제출(`TRAIN_ONLY_NOT_G`)**.

### 6-5. 레인 B 두 가족 간 교차 상관 및 독립 증거 집계 규칙 (`AGENTS.md` §2.9)
- 공통 TRAIN UTC 날짜 격자(`2020-01-01..2023-11-06`, 1,406일)에서 두 가족 대표 내부 칸의 일간 MtM 순수익 Pearson 상관을 **`adverse_only`끼리(`corr_adv`)와 `signed_strict`끼리(`corr_sig`) 각각 계산**한다(표준편차 0 또는 비유한 시 `undetermined`).
- 두 가족 모두 후보를 배출했을 때 `corr_adv < 0.5 AND corr_sig < 0.5`이면 독립 후보 2건, 아니면 상관 군집 1건(`min(cum_net_adv, cum_net_sig)` 높은 1건 대표)으로 집계한다.

---

## 7. 다중검정 분모(`N_eff`), 공통 스냅샷 절차 및 중단 규칙 (`STATUS.md` 선례 준거)

- **공통 기준 스냅샷 및 분모 산식(`PLAN_PARALLEL_CODEX_AGY_20261204.md` §§0·4):**
  $$N_{\text{eff}} = N_{\text{base}} + N_{\text{other\_lanes}} + N_{\text{laneB}}$$
  - `N_base = 6,176`: `STATUS.md`(codex3 2026-12-02 17:39:41) 잠정 기준값(역사 장부 전체 대사는 `codex3` 소관, 실행 전 미확인).
  - **공통 고정 시각 및 `N_other_lanes` 대사 절차:** 레인 B의 두 가족은 독립 사전검토 통과 후 결과 열람 전 **단일 공통 UTC 시각**에 동시에 고정한다. 그 공통 고정 직전에 `STATUS.md`의 `2026-12-02T17:39:41+09:00` 이후 추가된 모든 로그 줄을 전수 대사해, 타 레인이 새로 고정·반려한 고유 설정 ID 수 합계를 `N_other_lanes`로 확정하고 두 고정 문서 헤더에 동일한 `N_eff`와 기준 시각을 기록한다(2026-12-04 08:50 KST 현재 타 레인 신규 고정·반려 0건 → `N_other_lanes = 0`).
  - `N_laneB`: 레인 B 두 가족 각각에 대해 고정(`FROZEN`) 또는 반려(`REJECT`)에 도달한 가족당 `+12` 합산(`DRAFT`/`REVISE`는 `+0`): 두 가족 모두 고정 또는 1고정+1반려 → `N_laneB = +24` (`N_eff = 6,200`, `0.05/N_eff = 8.0645e-6`); 1가족 단독 고정 → `N_laneB = +12` (`N_eff = 6,188`, `0.05/N_eff = 8.0802e-6`).
  - **설정 ID 기준 단일 산입:** `CR-SPOTFLOW-XS-V1-01..12` 12개 ID는 고정·반려·TRAIN 1회 장부 append·중단 중 어느 상태 전이를 거치더라도 **최대 1회(총 12건)**만 분모에 산입한다.
  - **`REVISE`(초안 보완 요청) vs `REJECT`(반려/폐기) 구분 근거:** 본 저장소 `STATUS.md` 335–342행(`US-VOLSTATE-V1`, codex3가 고정 전 초안에 대해 3회 `보완 필요(분모 +0)` 후 `사전검토 통과` 판정) 선례에 따라, 고정 전 초안 명세 보완(`REVISE`, 분모 +0)은 폐기·중단 사유인 반려(`REJECT`, 분모 +12, 계획 §0.7)와 구별한다. `REJECT`(반려) 판정 시 해당 가족을 즉시 폐기(분모 +12, 설정 변경 부활 금지)하며, 같은 가족에서 `REJECT`(반려)가 2회 발생하면 계획 §4에 따라 레인 B 전체를 중단한다.
- **산출물:**
  - 공용 모듈: `scratchpad/strategy_bt/orderblock_loop/cr_common_v1.py`
  - 러너: `scratchpad/strategy_bt/orderblock_loop/cr_spotflow_xs_v1.py`
  - 합성 테스트: `scratchpad/strategy_bt/orderblock_loop/tests/test_cr_spotflow_xs_v1.py`
  - 결과 JSON: `trading_data/cache/orderblock/runs/CR-SPOTFLOW-XS-V1-<sha8>-result.json`
  - 장부: `TRAIN_TRIALS.csv`에 `ledger_writer_lock` 경유 11열 12행 1회 append(`TRAIN_ONLY_NOT_G`).
  - 최종 보고서: `scratchpad/strategy_bt/orderblock_loop/REPORT_B_20261204.md` (`codex3 미승인` 명시).
