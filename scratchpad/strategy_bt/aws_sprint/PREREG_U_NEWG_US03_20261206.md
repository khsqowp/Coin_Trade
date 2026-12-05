# NEWG-US-03 · US-IMPLIED-CORR-DISPERSION (레인 U · NEWI-26 대체)

동결 2026-12-06. 독립 사전검토 PASS(검토본 SHA-256 964861b36cf60837a9c120a326ae2cddf9bf2568badcb5a6958cd8b5cf4717e4, 공통 계약 SHA-256 810ddff19ae0655a597f4134dc91461191678cade5cab0cb601c94a8ce02656a, 리뷰 68581fbf). 분모 +12 단일 예약(환불 불가). 실제 TRAIN 0회.

- **대체 사유:** 레인 U 지정 후보 `NEWI-26`(구리/금·에너지)은 `yahoo_daily_futures.parquet`(Yahoo `RIGHTS_HOLD`, TRAIN 미분리·컷오프 초과 68,988행 혼합) 및 미승인 ETF(`DBC, XLI, XLE, TIP`)가 필요해 `DATA_BLOCKED`다. 동일 미국 거시 레짐 영역에서 기적재 승인 TRAIN 분할 파일(`cboe_index_history_train.parquet`, `us_design_etf.parquet`)만으로 100% 완결되는 `PLAN_G` 신규 가족 `NEWG-US-03`으로 대체한다.
- **경제 가설:** Cboe S&P 500 내재상관계수(`COR1M`, `COR3M`)는 시장이 가격에 반영한 체계적 동조화(분산투자 붕괴)를, `SKEW`와 `VVIX`는 좌측 꼬리위험 및 변동성의 변동성(불안정성)을 측정한다. 이들 4개 거시 옵션 지수의 롤링 Z-점수 복합 스트레스 지수가 급등하면 고베타 주식(`QQQ`, `IWM`)의 체계적 낙폭 위험이 커지므로, `SPY 40%` 코어는 유지하면서 `60%` 고베타 위성(`QQQ/IWM`) 비중을 `IEF/TLT/GLD`로 연속 재배분하고, 스트레스 정상화 시 주식 100%로 복귀하면 현금 대기 손실 없이 2008·2018 체계적 약세장을 방어할 수 있다는 것이다.
- **승인 데이터 범위:** 승인 11종(`us_design_etf.parquet`) 중 `GLD, IEF, IWM, QQQ, SPY, TLT` 6종과 `cboe_index_history_train.parquet`의 `COR1M, COR3M, SKEW, VVIX` 4종만 사용한다(`PLAN_G` 원안과 100% 일치, Yahoo `RIGHTS_HOLD` 미승인 ETF 0종).
- **비중복 점검:** `registry.py list`(275건) 및 병행 레인(`R/S/T/V/W`)에서 `NEWG-US-03` 및 `COR1M, COR3M, SKEW, VVIX` 사용 가족 일치 0건. 기실행 `NEWI-23`(#272, `VIX9D/VIX × VIX3M/VIX1Y`)·`NEWI-24`(#269, `VXN/VXD/VXEEM/VIX`)·`NEWI-43`(#273, `log(VIX)+10_yr`)와 입력 Cboe 지수 집합 및 경제 메커니즘(내재상관·꼬리왜도·변동성의 변동성)이 완전히 분리된다. 미국 주식 노출 공유에 따른 실측 상관 `|ρ| < 0.5`는 미확인이다.
- **데이터 품질 전처리 및 인과적 신호 규칙:**
  1. TRAIN 실측 QA에서 `VVIX` 초기 도입기(`2006-03-06 ~ 2006-08-15`)에 최대 14연속 세션 결측이 확인됐으므로, 표본 시작 기준일을 초기 결측 구간 종료 이후 첫 월초 XNYS 세션인 **`2006-09-01`**로 사전 고정한다. `opens`와 `closes`를 먼저 `2006-09-01 ~ 2018-10-26`(3,060 XNYS 세션)으로 절단한 뒤, `cboe_index_history_train.parquet`에서 `COR1M, COR3M, SKEW, VVIX`를 추출해 해당 절단 세션 축으로 재색인한다.
  2. 중복 `(date, index)`는 즉시 거부한다. 4개 지수의 `null/NaN`은 결측으로 간주하며, **비결측(`notna()`)** 종가가 `<= 0`이거나 비유한(`~isfinite`)이면 즉시 거부한다. 절단 세션 축에서 4개 지수 모두 비결측인 일자만 공동 유효로 남긴 뒤 `ffill(limit=3)` 및 `shift(1)`을 적용한다(`2006-09-01` 당일 4지수 전량 비결측, `shift(1)` 후 절단 기준 인덱스 `1..3059` 잔존 결측 0일).
  3. 각 지수의 자연로그 `x_j(t) = ln(index_j_avail(t))`에 대해 롤링 창 `L ∈ {63, 126, 252}` XNYS 세션(`t` 포함 표본평균·표본표준편차 `ddof=1`)으로 표준화 `z_j(t) = (x_j(t) - mean_L(x_j)) / std_L(x_j)`를 계산한다.
  4. 복합 체계적 스트레스 점수:
     `z_corr(t) = 0.5 * (z_COR1M(t) + z_COR3M(t))`,
     `z_tail(t) = 0.5 * (z_SKEW(t) + z_VVIX(t))`,
     `stress(t) = 0.5 * (z_corr(t) + z_tail(t))`.
  5. 임계치 `θ ∈ {0.25, 0.50, 0.75, 1.00}`에 대해 연속 방어 계수 `d(t) = clip(stress(t) - θ + 0.5, 0.0, 1.0)`(구간 `[θ - 0.5, θ + 0.5]`에서 `0 -> 1` 선형 램프, `stress == θ`일 때 `d = 0.5`)를 산출하고, 목표 비중(비사용 5종 ETF는 0)을 고정한다:
     - `SPY = 0.40`
     - `QQQ = 0.30 * (1 - d(t))`, `IWM = 0.30 * (1 - d(t))`
     - `IEF = 0.20 * d(t)`, `TLT = 0.20 * d(t)`, `GLD = 0.20 * d(t)`
- **공통 준비 기간 및 신호 일정:** 절단된 기준일 축(`2006-09-01`, 절단 인덱스 `0`)으로부터 공통 준비 기간 `252` XNYS 세션(`shift(1)` 1 + 최대 `L=252` 창 251 = 절단 인덱스 `252`, 전체 패널 인덱스 `702`, 정확히 **`2007-09-05`**)으로 모든 12셀에 동일 고정한다. 이후 매 5번째 XNYS 세션(`np.arange(252, len(anchor_dates) - 2, 5)`)마다 목표 비중을 계산한다. 예정 신호일에 결측·비유한 값 또는 `std <= 0`이 발생하면 즉시 중단한다.
- **격자 12셀:** `lookbacks = [63, 126, 252]`(외곽) × `stress_thresholds = [0.25, 0.5, 0.75, 1.0]`(내부). ID `01..12` 부여. 내부점은 2칸(`06: (126, 0.5)`, `07: (126, 0.75)`).
- **공통 계약 및 한계:** 입력 검증·체결·비용(편도 10bp/20bp)·1봉 지연·회계·진단 게이트는 [레인 U 계약](LANE_U_PROTOCOL_20261206.md)을 따른다. 2008년과 2018년(부분연도) 모두 SPY 상대성과 게이트에 사용한다. Cboe 역사적 공개본 정정 여부, 2022년 성과, 미사용 코호트는 미검증이며 **`TRAIN_ONLY_NOT_G`**다.

```prereg-json
{"profile":"plan_g_u_us03","cutoff":"2018-10-26","start_anchor":"2006-09-01","symbols":["GLD","IEF","IWM","QQQ","SPY","TLT"],"cboe_indices":["COR1M","COR3M","SKEW","VVIX"],"lookbacks":[63,126,252],"stress_thresholds":[0.25,0.5,0.75,1.0],"settings":12,"entry_bp":10,"exit_bp":10,"cost_multiplier":2,"delay_bars":1,"scope":"TRAIN_ONLY_NOT_G"}
```
