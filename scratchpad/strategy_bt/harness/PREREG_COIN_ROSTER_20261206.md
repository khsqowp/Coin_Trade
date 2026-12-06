# [미동결 초안 / UNFROZEN DRAFT] 코인 4슬리브 역변동성(IV) 로스터 정식 사전등록 (2026-12-06)

> **상태: 미동결 초안 (`DRAFT_UNFROZEN` · 신규 탐색 0건 · 홀드아웃 열람 0바이트 · 확정 G 0건)**
> 본 문서는 1라운드 코인 탐색·검증([REPORT_H2_20261206.md](file:///home/noroot/CODE/Coin_Trade/scratchpad/strategy_bt/harness/REPORT_H2_20261206.md), [REPORT_H5_20261206.md](file:///home/noroot/CODE/Coin_Trade/scratchpad/strategy_bt/harness/REPORT_H5_20261206.md), [REPORT_A9_HANDOFF_20261206.md](file:///home/noroot/CODE/Coin_Trade/scratchpad/strategy_bt/aws_sprint/REPORT_A9_HANDOFF_20261206.md))에서 생존한 고정 슬리브 4개와 역변동성(`IV`) 단일 조합을 **미열람 홀드아웃(`> 2023-11-06`, `< 2026-06-01`) 1회 동결 검증**에 올리기 위한 정식 사전등록 초안이다.
>
> **탐색 오염 투명 고지:** 4개 슬리브의 파라미터와 조합 방식(`IV`)은 모두 TRAIN(`<= 2023-11-06`) 누적 탐색(H2 399셀, AWS 스프린트 코인 148셀, H5 조합 12셀 등) 결과를 본 뒤 선택되었다. **TRAIN 구간에서는 다중검정 보정(Bonferroni / Reality Check / DSR) 통과 전략이 0건**이므로, TRAIN 수치는 일체 엣지 증거로 인정하지 않는다. 오직 본 문서 동결 + 독립 사전검토 통과 + 총괄의 `trading_data/approvals/COIN_HOLDOUT_OK` 토큰 발급 후 수행하는 **1회 홀드아웃 실행**, **상장폐지 포함 패널 재평가**, 그리고 **실시간 포워드 가상매매**만이 최종 판정 근거가 된다.

---

## 1. 고정 로스터 명세 (신규 격자 탐색 0 · 파라미터 영구 고정)

본 로스터는 **4개 고정 슬리브**를 **역변동성(`IV`) 단일 방식**으로 결합한다. 동결 이후 파라미터, 종목군, 스톱 규칙, 리밸런싱 주기, 조합 방식 변경은 전면 금지한다.

| 순서 | 슬리브 ID | 가족 / 원천 모듈 (import 전용) | 시장·유니버스 | 고정 파라미터 | 리밸런싱 / 워밍업 | 구조적 역할 |
|---|---|---|---|---|---|---|
| 1 | **`I37-05`** | `NEWI-37` ([i_crypto_lane_p_r2.py](file:///home/noroot/CODE/Coin_Trade/scratchpad/strategy_bt/aws_sprint/i_crypto_lane_p_r2.py)) | Binance UM 15종 | `breakout_days=25`, `exit_days=10` (종목캡 `k<=6`, 일 최대 2진입, 60일 BTC 베타 중립 헤지) | 일간 / 60일 | 알트 돌파 + BTC 베타 중립 추세 |
| 2 | **`I06-05-A9ATR`** | `NEWI-06` + `A9-ATR` ([i_crypto_lane_s.py](file:///home/noroot/CODE/Coin_Trade/scratchpad/strategy_bt/aws_sprint/i_crypto_lane_s.py), [a9_crypto_drawdown.py](file:///home/noroot/CODE/Coin_Trade/scratchpad/strategy_bt/aws_sprint/a9_crypto_drawdown.py)) | Binance UM 15종 | `vol_accel_min=1.25`, `ami_ratio_max=0.85` + **A9 `ATR20 × 3` 종가 추적 스톱 포함 확정** | 일간 / 30일 | 거래대금 가속·유동성 개선 중기 추세 (낙폭 제어판) |
| 3 | **`C12-08`** | `CR-DISP-SHARPE-LS` ([plugins_coin.py](file:///home/noroot/CODE/Coin_Trade/scratchpad/strategy_bt/harness/plugins_coin.py)) | Binance UM 15종 | `lookback=30`, `disp_pct=0.4` (상위 3 롱 / 하위 3 숏 달러중립, 저분산 시 현금 대기) | 5일 / 105일 | 완전 시장중립(BTC 상관 `0.03`) 횡단면 모멘텀 |
| 4 | **`C28-06`** | `CR-SPOT-SHARPE-DUALMOM` ([plugins_coin_r3.py](file:///home/noroot/CODE/Coin_Trade/scratchpad/strategy_bt/harness/plugins_coin_r3.py)) | Binance Spot 8종 | `lookback=21`, `target_vol=0.22` (상위 3종 롱온리, 20일 실현변동성 목표·현금 스케일링) | 5일 / 50일 | 무펀딩 현물 저낙폭 듀얼모멘텀 (2018+2022 통과) |

### 1-1. 사전 확정 결정 사항 (결과 본 뒤 번복 금지)
1. **`I06-05`에 A9 ATR 스톱 변형(`A9-ATR`) 포함으로 사전 확정:**
   - 근거(기존 레지스트리 #277 · #288 `a9_train_20261206.json` 기확정 수치 기준, 본 라운드 추가 탐색 0):
     - 원형 `I06-05`는 `MDD 65.0%`로 낙폭이 치명적이고 `I37-05`와의 일별 수익률 상관이 `0.579`로 독립 기준(`< 0.50`)을 넘었다.
     - 동결 A9 ATR20×3 종가 추적 스톱(`A9-ATR`)은 추가 격자 탐색 없이 `MDD`를 **`65.0% → 44.1% (-20.9%p)`**로 압축하고, `PF 1.84 → 2.00`, `2022 BTC 상대 +32.9%p → +37.5%p`, `top3 제외 PF 1.15 → 1.26`, `2021 양의 수익 집중도 73.1% → 70.2%`로 전 항목을 개선하면서 순수익의 98.4%(`+3.09 → +3.04`)를 보존했다.
     - 특히 **`I37-05`와의 상관이 `0.579 → 0.429 (< 0.50)`**로 내려가 4개 슬리브 전체 6쌍의 상관이 **전부 `< 0.50`**(`0.117 ~ 0.496`)을 충족한다.
   - 따라서 본 로스터는 `I06-05-A9ATR`만 포함하며, 홀드아웃 결과를 본 뒤 원형 `I06-05`나 `A9-BTC`로 교체하는 것을 영구 금지한다.
2. **현물 슬리브 `C28-06` 단일 채택 (`C15-13`은 대안 기록만):**
   - `C28-06`과 `C15-13`(`CR-SPOT-DUALMOM-EXT`, `lb=21, tv=0.25`)은 일별 수익률 상관이 **`0.96`**으로 **동일 상관 군집(규칙 9: 1개 베팅)**이다.
   - H5 단일검정에서 `C28-06`이 더 높은 Sharpe(`1.53` vs `1.37`), 더 낮은 순환이동 p값(`0.0040` vs `0.0160`), 더 균등한 종목 분산(상위 3종 합 `53.9%` vs `61.5%`, HHI `0.155` vs `0.172`)을 보여 대표로 고정했다.
   - **`C15-13`은 참고 대안으로만 기록하며, 본 러너 실행·홀드아웃 판정 대상에서 완전히 제외한다.** `C28-06` 실패 시 `C15-13`으로 갈아타 홀드아웃을 재실행하는 행위(데이터 스누핑)를 금지한다.
3. **조합 규칙 단일 확정 — 인과 역변동성(`IV`) 전용:**
   - [h5_coin_core.py](file:///home/noroot/CODE/Coin_Trade/scratchpad/strategy_bt/harness/h5_coin_core.py)의 `combine_sleeves_causal(..., mode="iv", vol_win=60, rebal_step=21, vol_floor=0.005)`와 100% 동일한 규칙만 사용한다:
     - 매 21일(`t % 21 == 0`)마다 직전 60일(`t-60 .. t-1`, 엄격 과거) 각 슬리브 일별 수익률 표본표준편차 `sd_k`를 계산.
     - `eff_sd_k = max(sd_k, 0.005)` (일 0.5% 하한), 목표 비중 `w_k = (1 / eff_sd_k) / sum_j(1 / eff_sd_j)`, 무레버리지 `sum(w_k) = 1.0`.
     - 리밸런싱 시점에 60일 미만 워밍업이거나 어떤 슬리브든 `sd_k <= 1e-6`이면 등가중(`1/4`)으로 폴백. 리밸런싱 사이 일자는 수익률에 따라 자연 드리프트.
   - 등가중(`EW`), 부분 3슬리브 조합 등은 이번 홀드아웃 판정 대상에 포함하지 않는다.

---

## 2. 분모 예약 및 다중검정 회계 (AGENTS.md §2 규칙 2)

| 구분 | 시행 수 (`N`) | 근거 | 비고 |
|---|---:|---|---|
| H2 코인 탐색 | 399 | `hx_coin_c01_14/c15_24/c25_28` (레지스트리 #296) | 탐색 완료 |
| AWS 스프린트 코인 + H2 | 547 | 기존 코인 스프린트 148 + H2 399 (H5 기준) | 탐색·사전등록 완료 |
| H5 조합 + H7 교차시장 코인축 | +12 / +151 | 레지스트리 #299(+12), #301(+151, 코인축 72 포함) | 진단 완료 |
| 프로젝트 코인 누적 잠정 (참고) | ~7,026 | H5 잠정 `6,863` + H5 `12` + H7 `151` | 총괄 장부 최종 대사 대상 |
| **본 라운드 H9 TRAIN 검증·추가 진단** | **+0** | 신규 파라미터·격자 탐색 없음 (기존 4슬리브 재현 + 연도/30일 진단) | `cells_counted_in_denominator = 0` |
| **본 프리레그 동결 시 홀드아웃 단일 예약** | **+1** *(보수 표기 5: 슬리브 4 + 조합 1)* | **판정 단위 = 고정 `ROSTER-IV` 1건** | 동결 확정 시 총괄 예약, 실패·중단 시 회수 불가 |

> 본 문서가 `DRAFT_UNFROZEN` 상태인 동안에는 분모 예약 `0`이다. 독립 사전검토 PASS 및 총괄 동결(SHA-256 기록) 시점에 **`+1` 단일 예약**이 확정된다.

---

## 3. 데이터 · 경로 · 경계 · 체결 계약 (Fail-Closed)

- **실행 환경:** 서버 `/home/noroot/CODE/Coin_Trade` 전용, `TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data`, `.venv/bin/python`, `research_paths.require_trading_data_dir` 및 `require_within_trading_data` 강제.
- **고정 러너:** [coin_roster_runner.py](file:///home/noroot/CODE/Coin_Trade/scratchpad/strategy_bt/harness/coin_roster_runner.py) — 아래 7개 동결 모듈의 SHA-256을 매 실행 시 검증 후 import 전용으로만 사용한다:
  - `i_crypto_lane_s.py` (`2280d0307cd5...`), `i_crypto_lane_p_r2.py` (`0ca85ec6dd0c...`), `a9_crypto_drawdown.py` (`1b378ed5560c...`), `hx_coin.py` (`efe6b547823c...`), `plugins_coin.py` (`ae7d87bf970d...`), `plugins_coin_r3.py` (`d9e8109adcf6...`), `h5_coin_core.py` (`1c756fea16a6...`).
- **유니버스 (현재 승인 생존자 패널):**
  - UM 15종: `AAVEUSDT, ADAUSDT, ATOMUSDT, AVAXUSDT, BCHUSDT, BNBUSDT, BTCUSDT, CRVUSDT, DOGEUSDT, DOTUSDT, ETCUSDT, ETHUSDT, LINKUSDT, RUNEUSDT, UNIUSDT`
  - Spot 8종: `ADAUSDT, BNBUSDT, BTCUSDT, ETCUSDT, ETHUSDT, LTCUSDT, TRXUSDT, XRPUSDT`
- **체결 · 비용 · 펀딩 (규칙 7·8):**
  - 다음 봉 시가 체결(`base`: `lag=1`, 1봉 지연 스트레스 `delay_1bar`: `lag=2`).
  - 차감식 비용: 기본 편도 `6bp`(수수료 4bp + 슬리피지 2bp, 왕복 12bp), 비용 2배 스트레스 편도 `12bp`(왕복 24bp).
  - UM 15종은 00:00 / 08:00 / 16:00 UTC 8시간 실측 펀딩 정산(`last_funding_rate × 직전 1분 종가`)을 전 시나리오에 반영. 현물 8종은 펀딩 0.
- **TRAIN 경계 (`--mode train`):**
  - 입력: `trading_data/aws_sprint/s/raw/MANIFEST.csv` (SHA-256 `8094b7b3061f51c919a7c171078b3f163258cdc0748a8f098c95a8c2852b8a8f`, 1,630개 파일 전수 크기·SHA 검증).
  - 종료: `2023-11-06 00:00 UTC` 시가 강제 청산(`LAST_OPEN`), `> 2023-11-06` 행은 1바이트도 읽지 않음.
- **홀드아웃 경계 및 승인 게이트 (`--mode holdout`):**
  1. **승인 토큰 필수:** `trading_data/approvals/COIN_HOLDOUT_OK`가 비어 있지 않은 일반 파일(심볼릭 링크 거부)로 존재해야만 실행된다. 토큰이 없거나 무효이면 **어떤 홀드아웃 경로도 조회·열람하기 전에 즉시 오류 종료(exit 2)**.
  2. **매니페스트 SHA 핀 고정:** 총괄이 스테이징한 홀드아웃 `MANIFEST.csv`의 64자리 `--manifest-sha256`과 전 파일 크기·SHA-256을 검증한다.
  3. **2026-06-01 데이터 봉인 준수:** `holdout_end_date`는 반드시 `> 2023-11-06` AND `< 2026-06-01`(최종 유효 컷오프 `2026-05-31` 이하)이어야 한다. `>= 2026-06-01` 입력은 무조건 차단.
  4. **순수 미오염 시작 (Clean Holdout Start):** 지표 계산용 과거 워밍업(`warmup_start_date <= 2023-07-19`, 예: `2023-06-01`)은 인과적 롤링 창 계산에만 사용하고, **모든 매매 진입·스톱 상태는 `signal_day >= 2023-11-06`(첫 체결 `2023-11-07 00:00 UTC` 시가)부터 현금 1.0000에서 시작**한다. TRAIN 보유 포지션 이월 0, TRAIN 수익률 이월 0.

---

## 4. 홀드아웃 통과 기준 (`> 2023-11-06`, 사전 고정 · 사후 변경 금지)

홀드아웃 1회 동결 실행에서 **아래 G1~G8을 전부(AND) 통과**해야 수치 관문을 통과한다. **단, G9(상장폐지 포함 패널 재평가)를 통과하기 전까지 공식 `G` 승격 및 실거래 투입은 절대 불가하다.**

| 게이트 | 항목 | 통과 기준 (고정 `ROSTER-IV` 중심) | 미달 시 판정 |
|---|---|---|---|
| **G1** | 기본 성과 (`base`, 6bp + 펀딩) | 홀드아웃 누적 순수익 `> 0%` **AND** 연율 일별 Sharpe `>= 0.70` | `HOLDOUT_FAIL_RETIRE` |
| **G2** | 비용 2배 스트레스 (`cost_2x`, 12bp + 펀딩) | 홀드아웃 누적 순수익 `> 0%` | `HOLDOUT_FAIL_RETIRE` |
| **G3** | 1봉 지연 스트레스 (`delay_1bar`, lag=2) | 홀드아웃 누적 순수익 `> 0%` | `HOLDOUT_FAIL_RETIRE` |
| **G4** | 최대낙폭 (MDD) | 기본 `MDD <= 30.0%` **AND** 비용 2배 `MDD <= 35.0%` **AND** `MDD <= 0.75 × BTC 홀드아웃 MDD` | `HOLDOUT_FAIL_RETIRE` |
| **G5** | BTC 대비 상대성과 (약세 연도 포함) | 로스터 `Sharpe >= BTC 홀드아웃 Sharpe` **AND** 홀드아웃 내 **BTC 음수 연도(연수익 < 0%)마다 `로스터 연수익 - BTC 연수익 >= 0%p`** | `HOLDOUT_FAIL_RETIRE` |
| **G6** | **2024 이후 펀딩 레짐 생존** | 8h 실측 펀딩 반영 후 UM 3슬리브(`I37-05`, `I06-05-A9ATR`, `C12-08`) 중 **2개 이상 순수익 `> 0%`** **AND** 2024-01-01 이후 고펀딩 구간(BTC 30일 이동평균 연율 펀딩 `> +10%/yr`)에서 로스터 누적수익 `> -15.0%` *(슬리브별 펀딩 유/무 손익 분해 및 연도별 평균 펀딩률 필수 보고)* | `HOLDOUT_FAIL_RETIRE` |
| **G7** | 슬리브 기여 분산 | 4개 고정 슬리브 중 **최소 3개 이상**이 비용 2배(`cost_2x`)에서 홀드아웃 순수익 `> 0%` | `HOLDOUT_FAIL_RETIRE` |
| **G8** | 개별 슬리브 파국 방지 | 4개 고정 슬리브 모두 기본 `MDD <= 55.0%` (NAV 파산/비유한 0건) | `HOLDOUT_FAIL_RETIRE` |
| **G9** | **상장폐지 패널 포함 재평가 (필수 선행 관문)** | ① 현재 생존자 패널(UM 15 · Spot 8)에서 G1~G8 전부 통과해도 판정 상한은 **`HOLDOUT_PASS_SURVIVOR_ONLY_NOT_G`** (G 아님). ② 2020-11 이후(현물은 2018-07 이후) Binance 상장폐지·99% 붕괴 종목을 포함한 PIT 패널과 상폐 강제정산 규칙이 매니페스트 SHA로 검증된 뒤, **동일 동결 규칙으로 재실행해 G1~G8을 다시 모두 통과**해야 **`HOLDOUT_PASS_ELIGIBLE_FOR_FORWARD`** 판정을 받는다. | G 승격 차단 (`NOT_G` 유지) |

### 보조 필수 보고 항목 (합불 판정과 무관하게 투명 공개)
- 홀드아웃 연도별(2023 말 / 2024 / 2025 / 2026-05-31까지) 슬리브별·로스터별 수익률 및 단일 연도 집중도.
- 홀드아웃 슬리브별·로스터별 최악 30일 구간(및 동시 타 슬리브 수익률).
- 홀드아웃 4슬리브 일별 수익률 상관행렬 (`|ρ| < 0.50` 구조 유지 여부 점검).
- UM 3슬리브의 펀딩 제외 순수익 vs 펀딩 포함 순수익(특히 `I06-05-A9ATR`의 고펀딩 드래그 크기).

---

## 5. 실패 처분 (사후 합리화 및 재열람 영구 금지)

1. **로스터 탈락 (`HOLDOUT_FAIL_RETIRE` — G1~G8 중 1개라도 실패):**
   - 이 코인 로스터와 동일 파라미터 조합은 **영구 폐기**한다.
   - 홀드아웃 결과를 본 뒤 슬리브 일부를 교체(`C28-06 → C15-13`, `I06-05-A9ATR → I06-05 원형`, `I06` 제외 3슬리브 등)하거나 조합 방식을 `IV → EW`로 바꿔 **홀드아웃을 다시 돌리는 행위를 영구 금지**한다.
   - `ERRATA.md`에 실패 가설·실측 수치·원인·교훈을 1줄 추가하고, `docs/research/registry.jsonl`에 `REJECT`로 기록한다(총괄 몫).
   - 포워드 가상매매 및 실거래 투입을 금지한다.
2. **생존자 패널 조건부 통과 (`HOLDOUT_PASS_SURVIVOR_ONLY_NOT_G` — G1~G8 통과, G9 미충족):**
   - 실거래 투입 금지. 즉시 **상장폐지 포함 코인 패널 구축(데이터 엔지니어 담당)** 후 G9 재평가를 수행한다. G9 재평가에서 G1~G8 중 하나라도 탈락하면 즉시 `HOLDOUT_FAIL_RETIRE`로 처분한다.
3. **G9까지 통과 시 (`HOLDOUT_PASS_ELIGIBLE_FOR_FORWARD`):**
   - 곧바로 실거래에 올리지 않고, 별도 포워드 가상매매 사전등록 후 실시간 가상매매(페이퍼)로 체결·슬리피지·펀딩 괴리를 검증한 뒤 사용자 명시 승인을 거쳐 최종 판단한다.

---

## 6. 동결 전 필수 체크리스트

1. 독립 사전검토(`BLOCKER 0`) 통과 및 잔여 수정 반영.
2. `coin_roster_runner.py` 및 `test_h9_coin_roster.py` 독립 코드리뷰(`BLOCKER 0`) + TRAIN 일치 테스트(`< 1e-10`) + 토큰 거부 테스트 통과 확인.
3. 본 문서 상단 상태를 `FROZEN`으로 확정하고 문서 SHA-256 · 러너 SHA-256 · 홀드아웃 `MANIFEST.csv` SHA-256을 기록, 분모 `+1` 단일 예약.
4. 사용자가 명시적으로 홀드아웃 1회 실행을 승인한 뒤에만 총괄이 `trading_data/approvals/COIN_HOLDOUT_OK`를 생성하고 `--mode holdout`을 **단 1회** 실행한다(실행 직후 토큰 폐기 권장).

```prereg-json
{"status":"DRAFT_UNFROZEN","profile":"coin_roster_4sleeve_iv_v1","train_cutoff":"2023-11-06","holdout_boundary":"2023-11-06","holdout_seal":"2026-06-01","approval_token":"trading_data/approvals/COIN_HOLDOUT_OK","sleeves":[{"id":"I37-05","family":"NEWI-37","universe":"um15","params":{"breakout_days":25,"exit_days":10}},{"id":"I06-05-A9ATR","family":"NEWI-06+A9-ATR","universe":"um15","params":{"vol_accel_min":1.25,"ami_ratio_max":0.85,"atr_window":20,"atr_mult":3.0}},{"id":"C12-08","family":"CR-DISP-SHARPE-LS","universe":"um15","params":{"lookback":30,"disp_pct":0.4,"warmup":105,"step":5}},{"id":"C28-06","family":"CR-SPOT-SHARPE-DUALMOM","universe":"spot8","params":{"lookback":21,"target_vol":0.22,"warmup":50,"step":5}}],"excluded_alternatives":["C15-13 (corr 0.96 with C28-06)","I06-05 raw (superseded by A9-ATR)"],"combo":{"mode":"iv","vol_win":60,"rebal_step":21,"vol_floor":0.005},"cost_bp_per_side":{"base":6,"cost_2x":12},"delay_bars":1,"funding_included":true,"reserved_trials_on_freeze":1,"train_diag_cells_added":0,"holdout_gates":{"base_net_gt":0.0,"base_sharpe_ge":0.70,"cost_2x_net_gt":0.0,"delay_1bar_net_gt":0.0,"base_mdd_le":0.30,"cost_2x_mdd_le":0.35,"mdd_vs_btc_ratio_le":0.75,"sharpe_ge_btc":true,"bear_year_btc_rel_ge":0.0,"um_sleeves_pos_after_funding_ge":2,"high_funding_2024plus_cum_gt":-0.15,"sleeves_pos_cost_2x_ge":3,"max_sleeve_mdd_le":0.55,"delisted_panel_required_for_G":true},"scope":"DRAFT_UNFROZEN_NOT_G"}
```
