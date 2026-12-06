# [미동결 초안 / UNFROZEN DRAFT] 미국 ETF 고정 로스터 v2 (5군집 통합) 정식 사전등록 (PREREG_US_ROSTER_V2_20261206)

> **문서 상태: `DRAFT_UNFROZEN` (미동결 초안 · 홀드아웃 미열람 · 신규 파라미터 격자 탐색 0건)**
> - 이 문서는 기존 미국 로스터 v1(H8: 신용 `LOWDUR_315` · 변동성비율 `B01X_18` · 상관 `B25X_15`)에 M1 비개정 거시(TIPS 실질금리+기대인플레이션 `M123_06`)와 M2 CFTC 포지셔닝(달러+국채 COT `M231_13`, 사전 확정 1종)을 통합한 **5개 독립 군집(`full TRAIN pairwise corr <= 0.6844 < 0.70`, 병합 0쌍)** 과 **사전 고정 등가중 조합 2종(`COMBO_4CL_EW`, `COMBO_5CL_EW`, 총 7셀)** 을 **파라미터 추가 튜닝 없이** 미접촉 홀드아웃(`2018-10-27` 이후)에서 단 1회 검증하기 위한 **사전등록 초안**이다.
> - **현시점 확정된 진짜 수익 전략(G)은 `0건`이다.** 미국 누적 탐색 분모 **`N = 3,572`** (`H4 2,475 + H6 8 + H7 79 + M1 402 + M2 596 + N1 조합 12`) 기준 다중검정 보정(`DSR >= 0.95` 또는 누적 Holm `<= 0.05`)을 통과한 후보는 여전히 `0건`이며, TRAIN 조합 수치는 사후 승자 결합 편향을 포함한다.
> - **전략의 정직한 성격 규정:** 본 로스터 v2는 "강세장 수익 추월기"가 아니라 **"다중 정보원(가격+거시+포지셔닝) 기반 위기 방어 및 낙폭 압축기"** 로 정의하며, H8의 약점이었던 평시 강세장(`2012~2018`) 60/40 대비 열위와 단일 `TLT` 편중을 완화하되, 홀드아웃 판정은 엄격한 8개 반증 관문(`Holm M = 7`)으로 사전 고정한다.

---

## 1. 고정 대상 로스터 v2 (총 7셀, 신규 격자 탐색 금지)

모든 개별 슬리브 파라미터는 H1·H3·M1·M2 결과에서 그대로 고정한다. **이번 라운드와 홀드아웃 검증에서 어떤 파라미터도 새로 탐색하거나 변경하지 않는다.**

- **M2 달러 COT 사전 확정 근거 (`M231-13` 채택 · `M218-06` 미실행 대안 기록):** N1 조합 평가 이전에 M2 보고서(`REPORT_M2_20261206.md`) 단독 자격만으로 `M231-13`(`DIAG=True` 외곽 내부고원, M2 최강 순환이동 `p=0.0010, z=+3.87`, `0/13` 음수연도, 최저 회전 `2.75x`, `+7일` 지연 `Sharpe 1.11`, `QQQ=0%, TLT=0%`)을 단 1개 사전 확정했다. 대안 `M218-06`은 격자 가장자리(`DIAG=False`)·고회전(`3.7x`)·`2012 -4.8%` 사유로 미채택·미실행(조합 선택에 미사용)했다.
- **5군집 상관 병합 감사 (`> 0.70` 규칙):** 공통 TRAIN 구간(`2006-09-12 ~ 2018-10-26`, 3,053거래일)에서 5군집 10쌍의 피어슨 상관은 `0.3810 ~ 0.6844`로 **`> 0.70` 쌍이 `0건`** 이므로 5개 군집 전부 독립 베팅으로 유지한다(단, 2012~2018 저변동 강세장에서는 주식 롱 베타 공유로 `M123_06↔M231_13 = 0.771`, `B25X_15↔M231_13 = 0.744`로 상관 상승함이 확인되어 위험으로 명시한다).

| 로스터 ID | 슬러그 | 원천 셀 (군집) | 고정 파라미터 및 인과 신호 규칙 (`t` 종가 확정 → `t+1` 조정 시가 체결) | 목표 비중 (승인 11종 ETF 중 사용 종목) | TRAIN 단일검정 근거 (참고) |
|---|---|---|---|---|---|
| **`ROSTER2-01`** | `LOWDUR_315` | `H3J-14` (신용) | `LQD/IEF` 로그비율 `315일` 변화 / `63일` 일간차분 표준편차(`ddof=1`). 격주(`step=10`). `thr = 0.30`. | `C>=+0.30`: `SPY 60/QQQ 40`<br>`C<=-0.30`: `IEF 80/GLD 20` (`TLT=0%`)<br>그 외: `SPY 60/IEF 30/GLD 10` | 순환이동 `p=0.049`, 연회전 `1.56x`, 12~18 Sh `1.39` |
| **`ROSTER2-02`** | `B01X_18` | `B01X-18` (변동비) | `SPY` 실현변동성 비율 `std_15 / std_126` (`ddof=1`). 주간(`step=5`). `hi_thr = 1.15`, `lo_thr = 1/1.15`. | `R>=1.15`: `IEF 40/TLT 40/GLD 20`<br>`R<=1/1.15`: `SPY 60/QQQ 40`<br>그 외: `SPY 50/IEF 30/GLD 20` | 순환이동 `p=0.018`, 이웃 8/8 FLAG (단 12~18 Sh `0.83`, `TLT 40%` 주의) |
| **`ROSTER2-03`** | `B25X_15` | `B25X-15` (상관) | `SPY–TLT` 20일 상관 `ρ_20` + `SPY` 63일 수익률 `m_63`. 주간(`step=5`). `corr_thr = -0.50`. | `ρ<=-0.50`: `SPY 45/QQQ 25/TLT 30`<br>`ρ>-0.50 & m63>0`: `SPY 35/QQQ 25/GLD 25/IEF 15`<br>그 외: `IEF 50/GLD 50` | 순환이동 `p=0.009`, ex08 Sh `1.28` (단 12~18 Sh `0.99`, `TLT 30%` 주의) |
| **`ROSTER2-04`** | `M123_06` | `M123-06` (TIPS 거시) | FRED H.15 `T10YIE`·`DFII10` **PIT 2세션 지연(`shift(2)`)** 후 42일 변화량. 격주(`step=10`). `thr = 0.25`. | `ΔBE<=-0.25`: `IEF 80/GLD 20`<br>`ΔRY<=-0.25`: `SPY 50/GLD 50`<br>그 외: `SPY 100` (`QQQ=0%, TLT=0%`) | 순환이동 `p=0.017`, 내부 `DIAG=True`, 평탄 `1.00` (단 12~18 MDD `15.7%`, Sh `0.94`) |
| **`ROSTER2-05`** | `M231_13` | `M231-13` (달러·국채 COT) | CFTC Legacy Futures `DX, ZN, ZB` `spec_net` 78주 z-score (`0.5*(-z_DX) + 0.25*(z_ZN+z_ZB)`). **화요일→금요일 공표→다음 월요일 시가(셧다운 반영)**. 주간 마지막 거래일(`holdout` 첫날 개시 포함). `thr = 1.00`. | `S>=+1.0`: `SPY 100`<br>`S<=-1.0`: `IEF 80/GLD 20`<br>그 외: `SPY 60/IEF 30/GLD 10` (`QQQ=0%, TLT=0%`) | 순환이동 `p=0.001 (z=+3.87)`, `DIAG=True`, `0/13` 음수연도, MDD `8.2%`, 12~18 Sh `1.19` |
| **`ROSTER2-06`** | `COMBO_4CL_EW` | `N1C-05` (4군집 EW) | `LOWDUR_315 + B01X_18 + B25X_15 + M231_13` **등가중(`1/4`)** ETF 레벨 상계 결합(구성 슬리브 리밸런싱일 합집합, 인과 forward-fill). | 매 리밸런싱일 `w = (w_LOWDUR + w_B01X + w_B25X + w_M231) / 4` (비음수·합 `1.0`, 무레버리지) | H8 대비 전 구간 개선: 전체 MDD `10.5%`, Sh `1.42`, **12~18 기본·1봉지연 60/40 3지표 완승(Sh `1.34`, MDD `6.6%`)**, `0/12` 음수연도, 귀무 `p=0.012 (z=+4.50)` |
| **`ROSTER2-07`** | `COMBO_5CL_EW` | `N1C-11` (5군집 EW) | 5개 군집 전원(`LOWDUR_315 + B01X_18 + B25X_15 + M123_06 + M231_13`) **등가중(`1/5`)** ETF 레벨 상계 결합. | 매 리밸런싱일 `w = sum(5 sleeves) / 5` (비음수·합 `1.0`, 평균 `TLT 4.7%`, `QQQ 13.0%`) | 5개 정보원 통합: 전체 MDD `10.5%`, Sh `1.35`, `0/12` 음수연도, 12~18 순수익·Sh 60/40 우위(단 MDD `7.3% vs 6.9%`), 귀무 `p=0.011 (z=+4.50)` |

### 조합 방식 사전 확정 근거: 등가중(EW) 고정 · 역변동성(InvVol) 배제

1. **사전 확정:** 조합 방식은 **`등가중(Equal-Weight)`** 으로 고정한다 (`COMBO_4CL_EW`, `COMBO_5CL_EW`).
2. **선정 이유:**
   - 추가 초모수(63일 변동성 창 등)가 **`0개`** 이다.
   - N1 분석(`n1_us_roster_v2_analysis_20261206.json`) 전 7개 아키텍처에서 `EW`는 `63일 InvVol` 대비 전체 순수익이 `+31%p ~ +41%p` 높고, 2009년 급반등(홀드아웃 2020년 코로나 반등과 유사) 손실이 없었으며(`+24.1~27.1%` vs `+18.5~21.0%`), 2008 의존도도 더 낮았다(`104~105%` vs `126%`), 순환이동 `z`도 더 높았다(`+4.50` vs `+4.12~+4.30`).
   - 홀드아웃 결과 열람 후 `EW → InvVol` 전환이나 특정 슬리브 사후 제거(예: `TLT=0%` 3군집 `N1C-01`로 사후 갈아타기)는 **영구 금지**한다.
3. **보수적 비용 검산(진단 병기):** 주 시뮬레이션은 단일 계좌 ETF 상계(`lane_t_us_etf.simulate`)를 쓰되, 각 슬리브가 개별 수수료 + 월간 재균형 비용을 전부 지불하는 **비상계(`non_netted_check`)** 결과도 함께 기록한다.

---

## 2. 분모 예약 및 기존 탐색 분모 인정 (다중검정 투명성)

| 구분 | 셀 수 | 비고 |
|---|---:|---|
| 이미 소진된 미국 누적 탐색 분모 (`H4` ~ `H7`) | `2,562` | H4(`2,475`) + H6(`8`) + H7(`79`) |
| 레인 M1 미국 거시·VIX 탐색 추가분 | `+402` | R1(`260`) + R2(`142`) |
| 레인 M2 미국 CFTC COT 탐색 추가분 | `+596` | R1(`252`) + R2(`259`) + R3(`85`) |
| 레인 N1 3~5군집 조합 분석 추가분 (`n1_us_roster_v2_analysis`) | `+12` | 신규 6개 조합 구조 × `{EW, InvVol}` (`H8` 재현 2셀은 `+0`) |
| **현재까지 소진된 미국 누적 탐색 분모 합계** | **`3,572`** | 프로젝트 전체 누적 분모는 총괄 레지스트리 최종 대사 기준 |
| 레인 N1 v2 러너 TRAIN 재현 진단 (`--mode train`) | **`+0`** | 기집계 7셀 재현 및 진단 전용 (`cells_counted_in_denominator = 0`) |
| **본 사전등록 정식 홀드아웃 1회 실행 예약 분모** | **`+7`** | `ROSTER2-01` ~ `ROSTER2-07` (동결 후 1회 실행 시 `cells_counted_in_denominator = 7`) |

- **사후 선택 편향 명시:** 본 로스터의 7개 항목은 과거 `N = 3,572`개 탐색에서 살아남은 후보와 그 조합이다. 따라서 **TRAIN 구간 수치는 어떤 경우에도 검증 증거(G)로 사용하지 않으며**, 홀드아웃에서는 7개 동시 검정에 대해 **Holm-Bonferroni(`M = 7`)** 보정을 의무 적용한다.

---

## 3. 데이터 · PIT 규약 · 체결 · 비용 · 승인 게이트 계약

- **실행 환경:** 서버 `/home/noroot/CODE/Coin_Trade` 전용, `TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data`, `.venv/bin/python`, `research_paths` fail-closed 경로 가드 강제.
- **러너 및 코드 해시 (현 초안 시점):**
  - 러너 v2: `scratchpad/strategy_bt/harness/us_roster_v2_runner.py` (SHA-256: `e044bc6128079d60bb4b9ceaac435b92f42ad573f82951cd41a1ff72401d52a2`)
  - 지표·게이트 모듈(import 전용): `scratchpad/strategy_bt/harness/h8_roster_metrics.py` (SHA-256: `74c16a314812de37f7c4a3d50f180694e2fd906355791336c9b983d1435fea1d`)
  - H8 러너(import 전용): `scratchpad/strategy_bt/harness/us_roster_runner.py` (SHA-256: `a60eaf1a92a9fff5beb2fdba449ee35929ff6134c23c6afc79c811ff5f485425`)
  - 동결 엔진(import 전용): `scratchpad/strategy_bt/aws_sprint/lane_t_us_etf.py` (SHA-256: `0cf6adff11f1c81ff8587073e41530ca8a318d156793470d7dbd2f4df4ff2f6b`)
  - M1 데이터 로더(import 전용): `scratchpad/strategy_bt/harness/m1_data.py` (SHA-256: `13f95e7c982ccefb1581c44cc868791b32e6d0dcc0c78205e3f68728f19a0c12`)
  - M2 COT 로더(import 전용): `scratchpad/strategy_bt/harness/m2_cot_data.py` (SHA-256: `aae37379cefef370978b5b92879347445e31b53b7ad90a7289133a746ff3d195`)
- **입력 매니페스트 SHA 검증 및 외부 자료 PIT 규약:**
  - `train` 모드: 핀 고정 `aws_sprint/t/raw` ETF(`<= 2018-10-26`), `external/equities/macro/fred_series.parquet`(`DFII10, T10YIE`, PyArrow `<= 2018-10-26`), `external/equities/cot/deacot2001..2018*.txt.zst`(`DX, ZN, ZB`, `<= 2018-10-26`).
  - `holdout` 모드: 단일 검증 번들 디렉터리(`--data-root`)의 `MANIFEST.csv`(`key,size_bytes,sha256`, 중복 금지)가 아래 **3개 파일 전부의 크기·SHA-256**을 동시에 검증한다:
    1. `raw/us_holdout_etf.parquet`: 승인 11종 ETF, `exchange_calendars == 4.13.4` XNYS 완전성, 양수·유한 가격, **봉인 `date <= 2026-05-31`**.
    2. `raw/fred_h15_tips.parquet`: `series,date,value` (`DFII10`, `T10YIE`), **봉인 `date <= 2026-05-31`**, **PIT 2세션 지연(`shift(2)`)** 강제. *(정식 G 승격 전 ALFRED 최초 공표 빈티지 대조 필요.)*
    3. `raw/cot_legacy_dx_zn_zb.parquet`: `contract,as_of_date,oi,spec_net` (`DX, ZN, ZB`, 선택 `release_date`), **봉인 `<= 2026-05-31`**, 화요일→금요일 공표 + **2013년 셧다운(CFTC PR 6745-13) 및 2018~2019년 셧다운 순차 보충 공표(CFTC PR 7866-19, `2019-02-01 ~ 2019-03-05`)** 반영, `release_date <= session_date` 엄격 인과 정렬.
- **홀드아웃 승인 토큰 게이트 (fail-closed, v1 토큰과 완전 분리):**
  - `holdout` 모드는 어떤 데이터·매니페스트 I/O보다 먼저 `/home/noroot/CODE/Coin_Trade/trading_data/approvals/US_HOLDOUT_V2_OK`를 검증한다.
  - 미존재, 심볼릭 링크, 빈 파일, `APPROVED_US_HOLDOUT_V2=1` 누락(v1 토큰 `APPROVED_US_HOLDOUT=1` 거부), `PREREG_SHA256` 불일치, 본 문서 내 `DRAFT_UNFROZEN` 잔존, `MANIFEST_SHA256` 불일치 중 하나라도 해당되면 **`HoldoutApprovalError`(종료코드 `2`)로 즉시 거부**한다.
  - **사전 거버넌스 차단 조건:** `2018-10-27` 이후 원시 Yahoo ETF 데이터는 권리/약관 보류(`research-use hold`) 상태이며 FRED H.15 ALFRED 빈티지 검증도 미완료이므로, 사용자 명시 승인 전에는 토큰을 발급하지 않는다.
- **홀드아웃 평가 구간·워밍업·체결·비용:**
  - 평가 대상: **`2018-10-27 ~ 가용 최종 XNYS 세션 (<= 2026-05-31)`** (2018년 말, **2020년 코로나**, **2022년 인플레이션·금리급등·강달러 동반 충격**, 2023~2026년 전부 포함, 구간 절단 금지).
  - 워밍업: `<= 2018-10-26` 이력은 지표 계산(`LOWDUR 315+63`, `B01X 126`, `B25X 63`, `M123 42+2`, `M231 78주`) 워밍업 전용. 자본은 `2018-10-27` 이후 첫 XNYS 세션(`h_idx`)에서 **`NAV = 1.0`으로 초기화**(TRAIN 손익 이월 `0`, 첫 진입비용 차감).
  - 체결·비용: `t` 종가 결정 → 기본 `t+1` 조정 시가(`10bp` 편도), 비용 2배(`20bp` 편도), 1봉 지연(`t+2` 시가, `10bp`), 벤치마크 2종(`SPY`, `BAL_60_40` 월간 리밸런싱).

---

## 4. 홀드아웃 정식 통과 기준 (8개 관문 전부 동시 충족 필수)

각 로스터 항목(`ROSTER2-01` ~ `ROSTER2-07`)은 H8과 동일한 **8개 관문을 예외 없이 모두 통과**해야 하며, 동시 검정 보정은 **`M = 7` Holm-Bonferroni** 로 강화한다. **하나라도 실패하면 즉시 `REJECT_FINAL_NO_RETUNE` 확정**이다.

| # | 관문 ID | 정식 통과 조건 (사전 고정, 결과 열람 후 완화 금지) | 검증 목적 |
|---:|---|---|---|
| 1 | `positive_base_and_stress` | 기본 순수익 `> 0` **AND** 비용 2배(`20bp`) 순수익 `> 0` **AND** 1봉 지연(`t+2` 시가) 순수익 `> 0` | 비용·지연 내성 |
| 2 | `mdd_vs_spy` | 기본 `MDD <= 0.75 × SPY MDD` **AND** 비용 2배 `<= 0.80 × SPY MDD` **AND** 1봉 지연 `<= 0.80 × SPY MDD` | SPY 대비 낙폭 압축 |
| 3 | `mdd_vs_60_40` | 기본 `MDD <= BAL_60_40 MDD` | 정적 60/40 대비 방어 우위 |
| 4 | `sharpe_vs_spy_and_60_40` | 기본 `Sharpe > SPY Sharpe` **AND** `Sharpe > BAL_60_40 Sharpe` | SPY·60/40 모두 대비 위험조정 우위 |
| 5 | `bear_2022_relative` | **2022년**: `전략(기본) - SPY >= 0` **AND** `전략(기본) - BAL_60_40 >= 0` **AND** `전략(2배비용) - SPY >= 0` | 2022 금리급등·강달러 충격 직접 반증 (규칙 6) |
| 6 | `covid_2020_defense` | **2020년**: `전략 2020 MDD <= 0.85 × SPY 2020 MDD` | 급성 유동성 충격 방어 |
| 7 | `no_single_event_dependency` | `max_annual_positive_gain_share <= 0.50` **AND** 최우수 상대연도 1개 제외 구간에서 `순수익 > 0`, `Sharpe >= BAL_60_40 Sharpe`, `MDD <= 0.80 × SPY MDD` | 단일 사건 의존 금지 |
| 8 | `circular_shift_null_holm` | 홀드아웃 구간 신호 스케줄 1,000회 순환이동(`seed = 202612069 + i`) Sharpe 경험 `p`에 **Holm-Bonferroni(`M = 7`)** 적용 후 **`p_holm_7 <= 0.05`** | 정적 비중 효과를 제거한 순수 타이밍 우위 |

> **구조적 실패 위험 사전 고지 (정직한 한계):**
> 1. **2022년 강달러+금리급등+채권폭락 동시 발생 위험:** `COMBO_4CL_EW`와 `COMBO_5CL_EW`는 `TLT` 평균 비중을 H8(`7.9%`) 대비 `5.9% / 4.7%`로 낮췄지만, 5개 슬리브 모두 방어 국면의 핵심이 **`IEF`(7~10년 미 국채, 방어 시 40~80%)** 다. 2022년처럼 주식·채권 동반 하락과 강달러가 겹치면 `M231-13`/`M123-06`/`LOWDUR`까지 동시 피격되어 관문 5(`bear_2022_relative`)에서 탈락할 위험이 실재한다.
> 2. **강세장 상관 상승 및 비용 2배 여유 부족:** `2012~2018` 강세장에서 `M123↔M231` 상관이 `0.771`, `B25X↔M231` 상관이 `0.744`까지 높아지며, 비용 2배에서는 `COMBO_4CL_EW`(Sh `1.23`)·`COMBO_5CL_EW`(Sh `1.18`) 모두 정적 60/40(`1.26`)을 하회했다.
> 3. **탈락 시 사후 변경 금지:** 위 위험이 홀드아웃에서 현실화되어 탈락하더라도 방어 자산을 현금/단기채(`SHY`)로 교체하거나 `TLT=0%` 3군집 조합(`N1C-01`)으로 갈아타 재실행하는 행위를 영구 금지한다.

---

## 5. 판정 결과 및 실패 시 처분 (재튜닝 영구 금지)

1. **`REJECT_FINAL_NO_RETUNE` (관문 1개 이상 실패 시):** 해당 항목은 영구 기각 확정, 동일 홀드아웃 재실행·파라미터/방어자산/가중치 변경 영구 금지, `ERRATA.md`에 1줄 기록 후 종결.
2. **`HOLDOUT_PASS_FORWARD_CANDIDATE` (8개 관문 전부 통과 시):** 실거래 승인 아님. ① 독립 적대 재구현(`< 1e-10`) ② FRED H.15 ALFRED 빈티지 원문 대조 ③ 실시간 포워드 가상매매 사전등록·관찰 ④ 사용자 명시 승인 순서로만 진행.

---

## 6. SHA-256 동결 절차 (홀드아웃 실행 전 필수 순서)

1. 독립 적대 검토자가 본 문서와 `us_roster_v2_runner.py`·`test_n1_us_roster_v2_runner.py` 검토(`BLOCKER 0`).
2. `DRAFT_UNFROZEN` → `FROZEN` 교체 후 커밋, `sha256sum` 6파일 해시를 `STATUS.md`와 레지스트리에 기록.
3. 사용자 데이터 권리·홀드아웃 해제 승인 후 3개 파일(`us_holdout_etf.parquet`, `fred_h15_tips.parquet`, `cot_legacy_dx_zn_zb.parquet`)과 `MANIFEST.csv` 스테이징(`<= 2026-05-31`).
4. `/home/noroot/CODE/Coin_Trade/trading_data/approvals/US_HOLDOUT_V2_OK` 정규 파일 생성:
   ```text
   APPROVED_US_HOLDOUT_V2=1
   PREREG_SHA256=<동결된 PREREG_US_ROSTER_V2_20261206.md 64자 SHA-256>
   MANIFEST_SHA256=<홀드아웃 MANIFEST.csv 64자 SHA-256>
   APPROVED_BY=<승인자/사용자 지시 근거>
   APPROVED_AT=<ISO-8601 KST 시각>
   ```
5. 1회 실행 후 토큰 즉시 삭제:
   ```bash
   cd /home/noroot/CODE/Coin_Trade
   TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data \
     .venv/bin/python -B scratchpad/strategy_bt/harness/us_roster_v2_runner.py \
     --mode holdout \
     --data-root /home/noroot/CODE/Coin_Trade/trading_data/<verified_holdout_v2_dir> \
     --out /home/noroot/CODE/Coin_Trade/trading_data/n1_us_roster_v2_holdout_1shot_<YYYYMMDD>.json
   ```

---

```prereg-json
{
  "status": "DRAFT_UNFROZEN",
  "prereg_id": "PREREG_US_ROSTER_V2_20261206",
  "lane": "N1",
  "market": "US_ETF_APPROVED_11_PLUS_FRED_H15_AND_CFTC_LEGACY_COT",
  "symbols": ["DIA", "EEM", "EFA", "GLD", "IEF", "IWM", "LQD", "MDY", "QQQ", "SPY", "TLT"],
  "train_cutoff": "2018-10-26",
  "holdout_start": "2018-10-27",
  "seal_cutoff": "2026-05-31",
  "roster_cells_reserved_holdout": 7,
  "train_diagnostic_cells": 0,
  "exhausted_us_denominator_with_n1": 3572,
  "combo_scheme_fixed": "equal_weight",
  "precommitted_m2_choice": "M231-13",
  "unrun_m2_alternative": "M218-06",
  "roster": [
    {"id": "ROSTER2-01", "slug": "LOWDUR_315", "origin": "H3J-14", "params": {"lookback": 315, "thr": 0.30, "vol_win": 63, "step": 10}},
    {"id": "ROSTER2-02", "slug": "B01X_18", "origin": "B01X-18", "params": {"short_w": 15, "long_w": 126, "hi_thr": 1.15, "step": 5}},
    {"id": "ROSTER2-03", "slug": "B25X_15", "origin": "B25X-15", "params": {"corr_win": 20, "corr_thr": -0.50, "mom_win": 63, "step": 5}},
    {"id": "ROSTER2-04", "slug": "M123_06", "origin": "M123-06", "params": {"lb": 42, "thr_bp": 0.25, "step": 10, "pit_lag_sessions": 2}},
    {"id": "ROSTER2-05", "slug": "M231_13", "origin": "M231-13", "params": {"win_wk": 78, "thr": 1.00, "cadence": "weekly_eow", "pit": "tue_to_fri_to_mon"}},
    {"id": "ROSTER2-06", "slug": "COMBO_4CL_EW", "origin": "N1C-05", "params": {"sleeves": ["LOWDUR_315", "B01X_18", "B25X_15", "M231_13"], "scheme": "ew"}},
    {"id": "ROSTER2-07", "slug": "COMBO_5CL_EW", "origin": "N1C-11", "params": {"sleeves": ["LOWDUR_315", "B01X_18", "B25X_15", "M123_06", "M231_13"], "scheme": "ew"}}
  ],
  "execution": {"signal": "close_t", "fill": "adj_open_t+1", "delay_fill": "adj_open_t+2", "base_fee_bp_oneway": 10, "stress_fee_bp_oneway": 20},
  "approval_token_relpath": "approvals/US_HOLDOUT_V2_OK",
  "runner_files": {
    "us_roster_v2_runner.py": "e044bc6128079d60bb4b9ceaac435b92f42ad573f82951cd41a1ff72401d52a2",
    "h8_roster_metrics.py": "74c16a314812de37f7c4a3d50f180694e2fd906355791336c9b983d1435fea1d",
    "us_roster_runner.py": "a60eaf1a92a9fff5beb2fdba449ee35929ff6134c23c6afc79c811ff5f485425",
    "lane_t_us_etf.py": "0cf6adff11f1c81ff8587073e41530ca8a318d156793470d7dbd2f4df4ff2f6b",
    "m1_data.py": "13f95e7c982ccefb1581c44cc868791b32e6d0dcc0c78205e3f68728f19a0c12",
    "m2_cot_data.py": "aae37379cefef370978b5b92879347445e31b53b7ad90a7289133a746ff3d195"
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
    "circular_shift_seed": 202612069,
    "holm_alpha_m7": 0.05
  },
  "failure_disposition": "REJECT_FINAL_NO_RETUNE"
}
```
