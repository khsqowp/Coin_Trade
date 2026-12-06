# [미동결 초안 / UNFROZEN DRAFT] 미국 ETF 고정 로스터 정식 사전등록 (PREREG_US_ROSTER_20261206)

> **문서 상태: `DRAFT_UNFROZEN` (미동결 초안 · 홀드아웃 미열람 · 신규 분모 실행 0건)**
> - 이 문서는 1라운드 탐색·검증(H1~H7)에서 보정 전 순환이동 단일검정(`p <= 0.05`)을 통과하고 상호 상관이 낮은 3개 미국 ETF 메커니즘과 그 고정 조합 1개를 **파라미터 추가 튜닝 없이** 미접촉 홀드아웃(`2018-10-27` 이후)에서 단 1회 검증하기 위한 **사전등록 초안**이다.
> - **현시점 확정된 진짜 수익 전략(G)은 `0건`이다.** 미국 누적 탐색 분모 `N = 2,475` 기준 다중검정 보정(`DSR >= 0.95` 또는 타이밍 Holm `<= 0.05`)을 통과한 후보는 `0/13`이었고, TRAIN 초과수익의 `83% ~ 158%`가 2008년 단 한 해에 집중되었다.
> - **전략의 정직한 성격 규정:** 이 로스터는 "강세장 수익 추월기"가 아니라 **"대형 위기 방어 및 낙폭 압축기(위험조정 방어 코어)"** 로 정의하며, 홀드아웃 판정 역시 이 경제적 역할에 맞춰 엄격히 반증 가능하도록 사전 고정한다.

---

## 1. 고정 대상 로스터 (총 4셀, 신규 격자 탐색 금지)

모든 파라미터는 1라운드(H1·H3·H4·H6) 결과에서 그대로 고정한다. **이번 라운드와 홀드아웃 검증에서 어떤 파라미터도 새로 탐색하거나 변경하지 않는다.**

| 로스터 ID | 슬러그 | 원천 셀 (가족) | 고정 파라미터 및 신호 규칙 (전일 `t` 종가 확정 → `t+1` 조정 시가 체결) | 목표 비중 (승인 11종 ETF 중 사용 종목) | TRAIN 단일검정 근거 (참고) |
|---|---|---|---|---|---|
| **`ROSTER-01`** | `B01X_18` | `B01X-18` (`US-VOL-RATIO-REGIME-X`) | `SPY` 일간수익률 실현변동성 비율 `R(t) = std_15(r_SPY) / std_126(r_SPY)` (`ddof=1`). 주간 리밸런싱(`step=5`). `hi_thr = 1.15`, `lo_thr = 1/1.15 ≈ 0.869565`. | `R >= 1.15`: `IEF 40 / TLT 40 / GLD 20`<br>`R <= 1/1.15`: `SPY 60 / QQQ 40`<br>그 외: `SPY 50 / IEF 30 / GLD 20` | 순환이동 `p=0.018`, 이웃 8/8 FLAG, QQQ 제거 `B27` 통과 (`TLT 40%` 2022 취약성 주의) |
| **`ROSTER-02`** | `B25X_15` | `B25X-15` (`US-PURE-CORR-REGIME-X`) | `SPY`–`TLT` 20일 롤링 상관계수 `ρ_20(t)` 및 `SPY` 63일 수익률 `m_63(t) = SPY(t)/SPY(t-63) - 1`. 주간 리밸런싱(`step=5`). `corr_thr = -0.50`. | `ρ_20 <= -0.50`: `SPY 45 / QQQ 25 / TLT 30`<br>`ρ_20 > -0.50` & `m_63 > 0`: `SPY 35 / QQQ 25 / GLD 25 / IEF 15`<br>그 외: `IEF 50 / GLD 50` | 순환이동 `p=0.009` (미국 최고), ex-2008 Sharpe `1.28`, 타 슬리브 상관 `0.40~0.50` |
| **`ROSTER-03`** | `LOWDUR_315` | `H3J-14` (`H3-LOWDUR-CADENCE`) | `LQD/IEF` 수정종가 로그비율 `lr(t) = ln(LQD/IEF)`, 63일 일간차분 표준편차 `rv_63(t)` (`ddof=1`), 신용점수 `C(t) = (lr(t) - lr(t-315)) / (rv_63(t) * sqrt(315))`. 격주 리밸런싱(`step=10`). `thr = 0.30`. | `C >= +0.30`: `SPY 60 / QQQ 40`<br>`C <= -0.30`: **`IEF 80 / GLD 20` (TLT 0%)**<br>그 외: `SPY 60 / IEF 30 / GLD 10` | 순환이동 `p=0.049`, `H0:SR=0` Holm 통과, 연회전 `1.56x`, 10/10 위상 2018 통과 |
| **`ROSTER-04`** | `COMBO_EW` | `H6C-03` (`US-ROSTER-3SLV-EW`) | 위 3슬리브(`LOWDUR_315`, `B01X_18`, `B25X_15`)의 **등가중(`1/3, 1/3, 1/3`)** ETF 레벨 상계 결합. 3슬리브 리밸런싱일 합집합(`step=5`가 `step=10`의 약수이므로 매 5세션)마다 각 슬리브의 인과적 최신 목표비중을 `1/3`씩 합산. | 각 리밸런싱일 `w_combo = (w_LOWDUR + w_B01X + w_B25X) / 3` (항상 비음수·합 `1.0`, 무레버리지) | TRAIN 공통구간 MDD `12.2%` (ex-2008 `7.7%`), Sharpe `1.37` (ex-2008 `1.41`), 음수연도 `1/12` (`2015 -0.1%`) |

### 조합 방식 사전 확정 근거: 등가중(EW) 고정 · 역변동성(InvVol) 배제

1. **사전 확정:** 조합 방식은 **`등가중(Equal-Weight, 1/3 고정)` 단 하나**로 확정한다.
2. **선정 이유:**
   - 추가 초모수(변동성 추정 창·바닥값·리밸런싱 주기)가 **`0개`** 이다.
   - H6 진단(`REPORT_H6_20261206.md` §4-2)에서 4개 조합군 전부 `EW`가 63일 `InvVol`보다 순수익(`+35~52%p`)과 Sharpe(`+0.00~+0.03`)에서 우위였고, 특히 `InvVol`은 급락 직후 V자 반등(2009년 — 홀드아웃의 2020년 코로나 반등과 유사) 초기에 주식 복귀 슬리브의 변동성을 과대 추정해 반등 수익을 깎는 후행 편향이 확인되었다.
   - 홀드아웃 결과 열람 후 `EW`를 `InvVol` 또는 가변 가중치로 바꾸는 행위는 **엄격히 금지**한다.
3. **보수적 비용 검산(진단 병기):** 주 시뮬레이션은 단일 계좌에서 3슬리브 주문을 상계(ETF-level netting)하는 `lane_t_us_etf.simulate`를 쓰되, 슬리브별 개별 매매비용과 월간 재균형 비용을 전부 부담하는 **비상계(`non_netted_check`)** 결과도 함께 산출·보고한다.

---

## 2. 분모 예약 및 기존 탐색 분모 인정 (다중검정 투명성)

| 구분 | 셀 수 | 비고 |
|---|---:|---|
| **이미 소진된 미국 누적 탐색 분모 (H4 감사 기준)** | **`2,475`** | X01~09(`137`) + H1(`891`) + H3(`298`) + AWS-US(`223`) + OB V3(`36`) + Lane A(`18`) + ETF50(`57`) + RB1000-US(`200`) + RB500-US(`500`) + US-R2(`68`) + 초기 미국 레지스트리(`47`) |
| H6 미국 슬리브 조합 탐색 추가분 (#300) | `+8` | 미국 ETF 누적 소계 **`2,483`** |
| H7 교차시장 BTC→미국 탐색 추가분 (#301, 참고) | `+79` | 교차시장 포함 미국 관련 누적 **`2,562`** (프로젝트 전체 잠정 `8,477`) |
| 레인 H8 TRAIN 일치 검증·시대 분할 진단 (`--mode train`) | **`+0`** | 이미 계상된 4셀 재현 및 진단 전용 (`cells_counted_in_denominator = 0`) |
| **본 사전등록 정식 홀드아웃 1회 실행 예약 분모** | **`+4`** | `ROSTER-01` ~ `ROSTER-04` (동결 후 1회 실행 시 `cells_counted_in_denominator = 4` 계상) |

- **사후 선택 편향 명시:** 본 로스터의 4개 항목은 과거 `N = 2,475`(H6 포함 `2,483`)개 탐색 결과에서 선별된 생존자다. 따라서 **TRAIN 구간 수치는 어떤 경우에도 검증 증거로 사용하지 않으며**, 홀드아웃에서도 4개 동시 검정에 대해 **Holm-Bonferroni(`M = 4`)** 보정을 의무 적용한다.

---

## 3. 데이터 · 체결 · 비용 · 승인 게이트 계약

- **실행 환경:** 서버 `/home/noroot/CODE/Coin_Trade` 전용, `TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data`, `.venv/bin/python`, `research_paths` fail-closed 경로 가드 강제.
- **러너 및 코드 해시 (현 초안 시점):**
  - 러너: `scratchpad/strategy_bt/harness/us_roster_runner.py` (SHA-256: `a60eaf1a92a9fff5beb2fdba449ee35929ff6134c23c6afc79c811ff5f485425`)
  - 지표·게이트 모듈: `scratchpad/strategy_bt/harness/h8_roster_metrics.py` (SHA-256: `74c16a314812de37f7c4a3d50f180694e2fd906355791336c9b983d1435fea1d`)
  - 동결 엔진(import 전용, 무수정): `scratchpad/strategy_bt/aws_sprint/lane_t_us_etf.py` (SHA-256: `0cf6adff11f1c81ff8587073e41530ca8a318d156793470d7dbd2f4df4ff2f6b`)
- **입력 매니페스트 SHA 검증:**
  - `train` 모드: 핀 고정 `MANIFEST.csv` 및 `us_design_etf.parquet`(`1,191,630 B`, SHA-256 `3c5a244f6d7d2870b1de529b5f6f3ef9aa0502ac77396b90152f0602ed1acbe2`, `date <= 2018-10-26`, 51,226행, XNYS 3,510세션) 검증 후에만 실행.
  - `holdout` 모드: 별도 검증된 홀드아웃 번들의 `MANIFEST.csv`(`key,size_bytes,sha256`, 중복 금지)와 parquet 바이트 크기·SHA-256 일치 검증 필수. `exchange_calendars == 4.13.4` XNYS 세션 완전성, 승인 11종(`DIA, EEM, EFA, GLD, IEF, IWM, LQD, MDY, QQQ, SPY, TLT`) 정확 일치, 양수·유한 가격, **봉인 경계 `date <= 2026-05-31` (`2026-06-01` 이후 행 1건이라도 존재 시 즉시 중단)** 강제.
- **홀드아웃 승인 토큰 게이트 (fail-closed):**
  - `holdout` 모드는 어떤 데이터 파일·매니페스트도 열기 전에 `/home/noroot/CODE/Coin_Trade/trading_data/approvals/US_HOLDOUT_OK`를 먼저 검증한다.
  - 파일 미존재, 심볼릭 링크, 빈 파일, `APPROVED_US_HOLDOUT=1` 누락, `PREREG_SHA256` 불일치, 본 문서 내 `DRAFT_UNFROZEN` 문자열 잔존, 또는 `MANIFEST_SHA256` 불일치 중 하나라도 해당되면 **`HoldoutApprovalError`(종료 코드 2)로 즉시 거부**한다.
  - **사전 거버넌스 차단 조건:** `2018-10-27` 이후 원시 Yahoo ETF 데이터는 권리/약관 보류(`research-use hold`) 상태이므로, 사용자의 명시적 데이터 권리 확인 및 홀드아웃 해제 승인 없이는 `US_HOLDOUT_OK` 토큰을 생성하지 않는다.
- **홀드아웃 구간 및 워밍업·체결·비용 규칙:**
  - 평가 대상 기간: **`2018-10-27` 이후 전체 가용 XNYS 세션 (`<= 2026-05-31`)** — 2018년 11~12월 급락, **2020년 코로나 급락·반등**, **2022년 인플레이션 금리급등 약세장**, 2023~2026년 구간을 전부 포함하며 부분 선택·구간 절단 금지.
  - 워밍업 및 자본 초기화: `2018-10-26` 이전 이력은 오직 신호 지표 계산(`LOWDUR 315+63`, `B01X 126`, `B25X 63`)의 인과적 워밍업으로만 사용하며, 포트폴리오 자본은 `2018-10-27` 이후 첫 거래일(`h_start_idx`, 2018-10-29)에서 **`NAV = 1.0`으로 새로 시작**한다(첫 체결 진입비용 전액 차감, TRAIN 손익 이월 `0`).
  - 체결: 신호일 `t` 종가 결정 → 기본 `t + 1` 조정 시가(`adj_open = raw_open * adj_close / raw_close`) 체결, 1봉 지연 스트레스 `t + 2` 조정 시가 체결, 최종 세션 시가 청산.
  - 비용: 기본 편도 `10bp`(왕복 20bp, 차감식 `rebalance`), 2배 비용 스트레스 편도 `20bp`(왕복 40bp).
  - 비교 벤치마크 2종 (동일 시작일·동일 체결/비용 적용):
    1. **`SPY`**: `SPY 100%` 매수후보유.
    2. **`BAL_60_40`**: `SPY 60% / IEF 40%` 월간(21세션) 리밸런싱.

---

## 4. 홀드아웃 정식 통과 기준 (8개 관문 전부 동시 충족 필수)

각 로스터 항목(`ROSTER-01` ~ `ROSTER-04`)은 아래 **8개 관문을 예외 없이 모두 통과**해야 한다. **하나라도 실패하면 즉시 `REJECT_FINAL_NO_RETUNE` 확정**이다.

| # | 관문 ID | 정식 통과 조건 (사전 고정, 결과 열람 후 완화 금지) | 검증 목적 |
|---:|---|---|---|
| 1 | `positive_base_and_stress` | 기본비용 순수익 `> 0` **AND** 비용 2배(편도 20bp) 순수익 `> 0` **AND** 1봉 지연(`t+2` 시가) 순수익 `> 0` | 비용·체결 지연 내성 |
| 2 | `mdd_vs_spy` | 기본 `MDD <= 0.75 × SPY MDD` **AND** 비용 2배 `MDD <= 0.80 × SPY MDD` **AND** 1봉 지연 `MDD <= 0.80 × SPY MDD` | SPY 대비 실질적 낙폭 압축 |
| 3 | `mdd_vs_60_40` | 기본 `MDD <= BAL_60_40 MDD` | 정적 60/40 대비 방어 우위 |
| 4 | `sharpe_vs_spy_and_60_40` | 기본 일간 연환산 `Sharpe > SPY Sharpe` **AND** `Sharpe > BAL_60_40 Sharpe` | SPY 및 60/40 모두 대비 위험조정 우위 |
| 5 | `bear_2022_relative` | **2022년** 연간 수익률: `전략(기본) - SPY >= 0` **AND** `전략(기본) - BAL_60_40 >= 0` **AND** `전략(비용2배) - SPY >= 0` | 금리급등 약세장(`TLT/IEF` 취약성) 직접 반증 (규칙 6) |
| 6 | `covid_2020_defense` | **2020년** 코로나 급락 연도: `전략 2020 MDD <= 0.85 × SPY 2020 MDD` | 급성 유동성 충격 방어 (2022 단일 사건 의존 방지) |
| 7 | `no_single_event_dependency` | **(a)** `max_annual_positive_gain_share <= 0.50` (단일 연도 이익 비중 50% 이하) **AND** **(b)** SPY 대비 상대초과수익이 가장 컸던 단일 정규연도 1개를 제거한 나머지 홀드아웃 구간에서: `순수익 > 0` **AND** `Sharpe >= BAL_60_40 Sharpe` **AND** `MDD <= 0.80 × SPY MDD` | **2008류 단일 사건 의존 금지 규칙** |
| 8 | `circular_shift_null_holm` | 홀드아웃 구간 신호 스케줄 1,000회 순환이동(`seed = 202612068 + i`, 노출·회전율 보존) Sharpe 경험 `p`에 4개 동시 검정 **Holm-Bonferroni(`M = 4`)** 적용 후 **`p_holm_4 <= 0.05`** | 정적 자산배분 효과를 제거한 순수 타이밍 우위 검증 |

> **구조적 실패 위험 사전 고지:** `ROSTER-01 (B01X-18)`은 방어 바구니에 `TLT 40%`를, `ROSTER-02 (B25X-15)`는 음상관 국면에 `TLT 30%`를, `ROSTER-03 (LOWDUR_315)`은 방어 국면에 `IEF 80%`를 보유한다. 2022년 주식·채권 동반 하락에서 관문 5(`bear_2022_relative`)에 걸려 탈락할 가능성이 충분히 있으며, 탈락 시 **방어 자산을 사후 교체하지 않고 그대로 폐기**한다.

---

## 5. 판정 결과 및 실패 시 처분 (재튜닝 영구 금지)

1. **`REJECT_FINAL_NO_RETUNE` (관문 1개 이상 실패 시):**
   - 해당 로스터 항목은 **영구 기각 확정**한다.
   - 파라미터(`15/1.15`, `20/-0.50`, `315/0.30/step=10`), 방어 바구니(`TLT/IEF/GLD` 비중), 조합 방식(`EW → InvVol` 또는 탈락 슬리브 제외), 시작일·종료일을 바꿔 **동일 홀드아웃(`2018-10-27+`)에서 재실행하는 행위를 영구 금지**한다.
   - `scratchpad/strategy_bt/orderblock_loop/ERRATA.md`에 "가설 / 실패 관문 및 수치 / 교훈" 1줄을 추가하고 종결한다.
2. **`HOLDOUT_PASS_FORWARD_CANDIDATE` (8개 관문 전부 통과 시):**
   - 홀드아웃 통과는 **실거래 승인이 아니다.**
   - 다음 단계는 ① 타 세션(독립 적대 검증자)의 독립 재구현·수치 대조(`< 1e-10` 또는 허용 오차 이내) ② `state/` 기반 실시간 가상매매(포워드 테스트) 사전등록 및 관찰 ③ 사용자의 명시적 실거래 승인 순서로만 진행한다.

---

## 6. SHA-256 동결 절차 (홀드아웃 실행 전 필수 순서)

본 문서는 현재 **`DRAFT_UNFROZEN`** 상태이므로 그대로는 홀드아웃 실행이 코드 레벨에서 차단된다. 총괄 및 사용자가 홀드아웃 1회 실행을 결정할 때 반드시 아래 절차를 순서대로 밟는다:

1. **독립 사전검토:** 다른 세션(적대적 검토자)이 본 문서와 `us_roster_runner.py`·`h8_roster_metrics.py`·`test_h8_us_roster_runner.py`를 검토하고 `BLOCKER 0` 판정을 `STATUS.md`에 기록한다.
2. **문서 동결 (SHA-256 확정):**
   - 본 문서의 제목·상태 배너·하단 `prereg-json`에서 `DRAFT_UNFROZEN` 표식을 `FROZEN`으로 바꾸고, 검토 커밋 해시와 동결 시각을 기재한 뒤 커밋한다.
   - `sha256sum scratchpad/strategy_bt/harness/PREREG_US_ROSTER_20261206.md scratchpad/strategy_bt/harness/us_roster_runner.py scratchpad/strategy_bt/harness/h8_roster_metrics.py` 결과를 `STATUS.md`와 레지스트리에 기록한다(동결 이후 세 파일 모두 수정 금지).
3. **홀드아웃 데이터 번들·약관 확인 및 매니페스트 확정:**
   - 사용자가 `2018-10-27 ~ 2026-05-31` 미국 ETF 데이터 권리·출처를 명시 승인한 뒤, `TRADING_DATA_DIR` 내부 전용 홀드아웃 디렉터리에 `MANIFEST.csv`(`key,size_bytes,sha256`)와 parquet을 준비하고 `sha256sum <holdout_dir>/MANIFEST.csv`를 기록한다.
4. **승인 토큰 발급 (사용자 명시 승인 후에만):**
   - `/home/noroot/CODE/Coin_Trade/trading_data/approvals/US_HOLDOUT_OK` 정규 파일(심볼릭 링크 금지)을 아래 형식으로 생성한다:
     ```text
     APPROVED_US_HOLDOUT=1
     PREREG_SHA256=<동결된 PREREG_US_ROSTER_20261206.md의 64자리 SHA-256>
     MANIFEST_SHA256=<홀드아웃 MANIFEST.csv의 64자리 SHA-256>
     APPROVED_BY=<승인자/사용자 지시 근거>
     APPROVED_AT=<ISO-8601 KST 시각>
     ```
5. **1회 동결 실행 및 토큰 즉시 회수:**
   ```bash
   cd /home/noroot/CODE/Coin_Trade
   TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data \
     .venv/bin/python -B scratchpad/strategy_bt/harness/us_roster_runner.py \
     --mode holdout \
     --data-root /home/noroot/CODE/Coin_Trade/trading_data/<verified_holdout_dir> \
     --out /home/noroot/CODE/Coin_Trade/trading_data/h8_us_roster_holdout_1shot_<YYYYMMDD>.json
   ```
   - 실행 완료 즉시 `trading_data/approvals/US_HOLDOUT_OK`를 삭제(또는 권한 회수)해 우발적 재실행을 막고, 결과 JSON SHA-256과 4셀 분모 계상(`+4`), 통과/기각 판정을 보고서·장부·`STATUS.md`에 기록한다.

---

```prereg-json
{
  "status": "DRAFT_UNFROZEN",
  "prereg_id": "PREREG_US_ROSTER_20261206",
  "lane": "H8",
  "market": "US_ETF_APPROVED_11",
  "symbols": ["DIA", "EEM", "EFA", "GLD", "IEF", "IWM", "LQD", "MDY", "QQQ", "SPY", "TLT"],
  "train_cutoff": "2018-10-26",
  "holdout_start": "2018-10-27",
  "seal_cutoff": "2026-05-31",
  "roster_cells_reserved_holdout": 4,
  "train_diagnostic_cells": 0,
  "exhausted_us_denominator_h4": 2475,
  "exhausted_us_denominator_with_h6": 2483,
  "combo_scheme_fixed": "equal_weight_1_over_3",
  "roster": [
    {"id": "ROSTER-01", "slug": "B01X_18", "origin": "B01X-18", "params": {"short_w": 15, "long_w": 126, "hi_thr": 1.15, "step": 5}},
    {"id": "ROSTER-02", "slug": "B25X_15", "origin": "B25X-15", "params": {"corr_win": 20, "corr_thr": -0.50, "mom_win": 63, "step": 5}},
    {"id": "ROSTER-03", "slug": "LOWDUR_315", "origin": "H3J-14", "params": {"lookback": 315, "thr": 0.30, "vol_win": 63, "step": 10}},
    {"id": "ROSTER-04", "slug": "COMBO_EW", "origin": "H6C-03", "params": {"sleeves": ["LOWDUR_315", "B01X_18", "B25X_15"], "scheme": "ew"}}
  ],
  "execution": {"signal": "close_t", "fill": "adj_open_t+1", "delay_fill": "adj_open_t+2", "base_fee_bp_oneway": 10, "stress_fee_bp_oneway": 20},
  "approval_token_relpath": "approvals/US_HOLDOUT_OK",
  "runner_files": {
    "us_roster_runner.py": "a60eaf1a92a9fff5beb2fdba449ee35929ff6134c23c6afc79c811ff5f485425",
    "h8_roster_metrics.py": "74c16a314812de37f7c4a3d50f180694e2fd906355791336c9b983d1435fea1d",
    "lane_t_us_etf.py": "0cf6adff11f1c81ff8587073e41530ca8a318d156793470d7dbd2f4df4ff2f6b"
  },
  "holdout_gates": {
    "positive_base_2x_delay": true,
    "mdd_max_ratio_vs_spy_base": 0.75,
    "mdd_max_ratio_vs_spy_stress": 0.80,
    "mdd_le_60_40": true,
    "sharpe_gt_spy_and_60_40": true,
    "bear_2022_rel_ge_0_vs_spy_and_60_40_and_2x_vs_spy": true,
    "covid_2020_mdd_max_ratio_vs_spy": 0.85,
    "max_annual_positive_gain_share_le": 0.50,
    "ex_best_rel_year_net_gt_0_and_sharpe_ge_60_40_and_mdd_le_0_80_spy": true,
    "circular_shift_null_runs": 1000,
    "circular_shift_seed": 202612068,
    "holm_alpha_m4": 0.05
  },
  "failure_disposition": "REJECT_FINAL_NO_RETUNE"
}
```
