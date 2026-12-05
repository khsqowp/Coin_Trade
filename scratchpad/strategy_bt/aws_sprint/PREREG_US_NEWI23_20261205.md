# NEWI-23 · US-CBOE-FRONTBACK-KINK

동결 2026-12-05. 독립 사전검토 PASS(검토본 SHA-256 92c0f4c1041abb987405bd93fbd0ad9d96f7fb6ae109eca98b004a8b2fc05f35, 리뷰 9473a418). 분모 +16 단일 예약. 실제 TRAIN 0회.

- 가설은 Cboe VIX 기간구조의 초단기 비율(`front = VIX9D / VIX`)과 장기 비율(`back = VIX3M / VIX1Y`)을 2차원 곡면으로 분해하면, 장기 곡선이 정상 콘탱고(`back < θ_2`)인 가운데 발생하는 단기 이벤트 패닉(`front >= θ_1`)에서는 주식 비중을 역매수로 높이고, 장기 곡선이 역전(`back >= θ_2`)되는 구조적 침체 국면에서는 채권·금 방어로 전환해 SPY 대비 위험조정 성과와 약세장 방어를 동시에 개선한다는 것이다.
- 비중복 점검: `registry.py list`(271건)에서 `NEWI-23`·`FRONTBACK`·`VIX9D`·`VIX1Y` 일치 0건. 레인 L `NEWI-35`(ETF 모멘텀·데드밴드), 레인 N `NEWI-42`(ETF 추세 확산 폭 + VIX/10Y-2Y 수준), 레인 N `NEWI-24`(자산별 `VXD/VXEEM/VXN` 상대 내재변동성 스프레드) 및 `NEWG-US-02`(단일 기울기)와 입력 지수 및 2차원 비선형 국면 구조가 다르다. 다만 미국 주식 노출을 공유하므로 기존 가족과의 실측 상관 `|ρ| < 0.5`는 확인되지 않았다.
- 사용 ETF는 승인 11종(`us_design_etf.parquet`) 중 `GLD, IEF, QQQ, SPY, TLT` 5종이다(전체 11종 패널 QA는 공통 계약대로 적용). 사용 Cboe 지수는 `cboe_index_history_train.parquet`의 `VIX9D, VIX, VIX3M, VIX1Y` 4종이다. Yahoo `RIGHTS_HOLD` 승인 외 ETF는 0종이다.
- 네 Cboe 지수는 공동 유효 일자만 유지해 XNYS 세션에 맞추고 최대 3 XNYS 세션 전방 전달 뒤 1 XNYS 세션 지연한다. 구간 시작은 `VIX9D` 최초 관측일인 `2011-01-04`로 고정하고, 모든 셀의 최초 신호일은 그 뒤 5번째 XNYS 세션(인덱스 5, `2011-01-11`) 종가다. 이후 5번째 XNYS 세션마다(`np.arange(5, len(dates) - 2, 5)`) 목표 비중을 계산한다. 예정 신호일에 `front` 또는 `back`이 결측·비유한이면 가족 실행을 즉시 중단한다.
- 종가 `t`의 2차원 국면별 목표 비중(비사용 6종 ETF는 0):
  1. 평온 콘탱고(`front < θ_1` 및 `back < θ_2`): `SPY 0.60, QQQ 0.20, IEF 0.10, GLD 0.10` (주식 80% / 방어 20%).
  2. 단기 이벤트 패닉(`front >= θ_1` 및 `back < θ_2`): `SPY 0.50, QQQ 0.50` (주식 100% 역매수).
  3. 장기 곡선 스트레스(`front < θ_1` 및 `back >= θ_2`): `SPY 0.20, IEF 0.30, TLT 0.25, GLD 0.25` (주식 20% / 방어 80%).
  4. 전구간 동시 역전(`front >= θ_1` 및 `back >= θ_2`): `IEF 1/3, TLT 1/3, GLD 1/3` (주식 0% / 방어 100%).
- 격자 16셀: `front_thresholds = [0.95, 1.00, 1.05, 1.10]` × `back_thresholds = [0.92, 0.96, 1.00, 1.04]`. `front_threshold` 우선(외곽), `back_threshold` 후순위(내부)로 ID `01..16` 부여. 내부점은 4칸(`06, 07, 10, 11`).
- 공통 입력 검증·실행·비용·회계·게이트 계약은 [레인 Q 계약](LANE_Q_PROTOCOL_20261205.md)을 따른다. `VIX9D` 도입 시점(`2011-01-04`) 제약으로 2008년은 범위 밖(`null`), 2018년(부분연도)만 SPY 상대성과 게이트에 사용한다. Cboe 역사적 공개본의 사후 정정 여부, 2008·2022년 성과, 미사용 코호트는 미검증이며 `TRAIN_ONLY_NOT_G`다.

```prereg-json
{"profile":"plan_i_newi23","cutoff":"2018-10-26","symbols":["GLD","IEF","QQQ","SPY","TLT"],"front_thresholds":[0.95,1.0,1.05,1.1],"back_thresholds":[0.92,0.96,1.0,1.04],"settings":16,"entry_bp":10,"exit_bp":10,"cost_multiplier":2,"delay_bars":1,"scope":"TRAIN_ONLY_NOT_G"}
```
