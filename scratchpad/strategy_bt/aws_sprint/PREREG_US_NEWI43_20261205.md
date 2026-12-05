# NEWI-43 · ANTI-NULL-CONTINUOUS-TILT-US

동결 2026-12-05. 독립 사전검토 PASS(검토본 SHA-256 1722e9d1cf2829d8115894b588ba8aa8876b55d664efc6a091cf96e01129ecc2, 리뷰 9473a418). 분모 +12 단일 예약. 실제 TRAIN 0회.

- 가설은 이진 레짐 전환(`US-FOREIGNLEAD`, `NEWI-42`) 대신 `SPY 60%` 고정 코어 위에 `40%` 위성 비중을 `QQQ`(성장)와 `TLT/GLD`(방어) 사이에서 연속 로지스틱 함수로 매주 미세 조정하면, 상시 높은 주식 노출(`60% ~ 100%`)을 유지하면서도 변동성 급등(`log(VIX)`)과 금리 급등 속도(`10_yr` 20세션 변화량) 충격 구간에서 방어 비중을 부드럽게 높여 격자 내부 안정성과 2008·2018 약세장 방어를 동시에 달성한다는 것이다.
- 비중복 점검: `registry.py list`(271건)에서 `NEWI-43`·`CONTINUOUS-TILT` 일치 0건. 레인 L `NEWI-35`(ETF 모멘텀·데드밴드), 레인 N `NEWI-42`(ETF 추세 확산 폭 + 고정 VIX/10Y-2Y 수준 이진 전환), 레인 N `NEWI-24`(상대 내재변동성 스프레드), 동 레인 `NEWI-23`(VIX9D/VIX3M/VIX1Y 2차원 곡면)과 신호(롤링 표준화 `log(VIX)` + `10_yr` 금리 속도) 및 연속 로지스틱 비중 배분 구조가 모두 다르다. 미국 주식 노출을 공유하므로 기존 가족과의 실측 상관 `|ρ| < 0.5`는 확인되지 않았다.
- 사용 ETF는 승인 11종(`us_design_etf.parquet`) 중 `GLD, QQQ, SPY, TLT` 4종이다(전체 11종 패널 QA는 공통 계약대로 적용). 보조 입력은 `cboe_index_history_train.parquet`의 `VIX`와 `treasury_par_yield_curve_train.parquet`의 `10_yr` 만기 수익률이다. Yahoo `RIGHTS_HOLD` 승인 외 ETF는 0종이다.
- 보조 자료는 ETF 공통 구간(`2004-11-18 ~ 2018-10-26`)의 XNYS 세션으로 재색인한 뒤 각각 최대 3 XNYS 세션 전방 전달 및 1 XNYS 세션 지연하여 `vix_avail(t)`, `y10_avail(t)`를 만든다. 각 셀의 롤링 창 `L`과 로지스틱 기울기 `k`에 대해:
  1. `log_vix(t) = ln(vix_avail(t))`, `z_vix(t) = (log_vix(t) - mean_L(log_vix)) / std_L(log_vix)` (`t` 포함 직전 `L`세션 표본평균·표본표준편차 `ddof=1`).
  2. `dy20(t) = y10_avail(t) - y10_avail(t - 20)`, `z_rate(t) = (dy20(t) - mean_L(dy20)) / std_L(dy20)` (`t` 포함 직전 `L`세션 표본평균·표본표준편차 `ddof=1`).
  3. 복합 위험선호 점수 `S(t) = -0.5 * (z_vix(t) + z_rate(t))`, 연속 성장 위성 계수 `α(t) = 1 / (1 + exp(-k * S(t)))` (수치 안정 로지스틱, `(0, 1)` 범위).
  4. 목표 비중(비사용 7종 ETF는 0): `SPY = 0.60`, `QQQ = 0.40 * α(t)`, `TLT = 0.20 * (1 - α(t))`, `GLD = 0.20 * (1 - α(t))`.
- 공통 준비 기간은 `2004-11-18`(인덱스 0) 이후 `272` XNYS 세션(`shift(1)` 1 + `dy20` 차분 20 + 최대 `L=252` 창 251 = 인덱스 272)으로 모든 셀에 동일 고정한다. 최초 신호는 인덱스 272 종가이며 이후 5번째 XNYS 세션마다(`np.arange(272, len(dates) - 2, 5)`) 목표 비중을 계산한다. 예정 신호일에 `z_vix` 또는 `z_rate`가 결측·비유한이거나 표본표준편차가 0이면 가족 실행을 즉시 중단한다.
- 격자 12셀: `lookbacks = [63, 126, 252]` × `steepness = [0.5, 1.0, 1.5, 2.0]`. `lookback` 우선(외곽), `steepness` 후순위(내부)로 ID `01..12` 부여. 내부점은 2칸(`06, 07`).
- 공통 입력 검증·실행·비용·회계·게이트 계약은 [레인 Q 계약](LANE_Q_PROTOCOL_20261205.md)을 따른다. 2008년과 2018년(부분연도) 모두 SPY 상대성과 게이트에 사용한다. Cboe·미 재무부 역사적 공개본의 사후 정정 여부, 2022년 성과, 미사용 코호트는 미검증이며 `TRAIN_ONLY_NOT_G`다.

```prereg-json
{"profile":"plan_i_newi43","cutoff":"2018-10-26","symbols":["GLD","QQQ","SPY","TLT"],"lookbacks":[63,126,252],"steepness":[0.5,1.0,1.5,2.0],"settings":12,"entry_bp":10,"exit_bp":10,"cost_multiplier":2,"delay_bars":1,"scope":"TRAIN_ONLY_NOT_G"}
```
