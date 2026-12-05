# PREREG — PLAN_I 레인 V 다중 시장 동일 규칙 (`NEWI-39` · `NEWI-40`) — 2026-12-06

> 고정 2026-12-06T01:10:00+09:00. 독립 사전검토 PASS(검토본 SHA-256 `3c003742e211729e7ca78e654e925ad25bccd0edf979c09f6625512ff6046756`, 서브에이전트 `bc673215`, BLOCKER 0·MINOR 8 전부 반영 후 동결). 분모 `+21` 단일 예약(`NEWI-39` 9 + `NEWI-40` 12). `TRAIN_ONLY_NOT_G`. 공식 `codex3` 미승인. 실제 TRAIN·TEST·홀드아웃(`>= 2026-06-01`) 실행 0회.

## 1. 가설, 다중 시장 설계 및 비중복 출처

- **핵심 원칙 (시장별 튜닝 금지, 동일 규칙 동시 검증):**
  - 레인 V는 과최적화(T1)와 표본·레짐 집중(T2/T3)을 직접 겨냥해, **단 하나의 파라미터 조합과 동일한 신호·청산 규칙**을 서로 다른 3개 시장(**① 코인 현물 8종 `crypto_spot`**, **② 미국 비국채 승인 ETF 9종 `us_etf`**, **③ 미국 국채 ETF 2종 `us_treasury`**)에 동시에 적용해 교차시장 일관성을 검증한다.
  - 시장별로 파라미터·임계치·신호식을 별도로 튜닝하거나 시장마다 다른 승자 셀을 고르는 행위를 금지한다. 승자 판정은 3개 시장의 변동성 정규화 성과(`cross_market_mean_sharpe`)를 기준으로 **가족당 단일 범용 셀 1개**만 선택한다.
  - **승인 외 ETF·`RIGHTS_HOLD` 전면 배제:** `PLAN_I` 원안에서 언급된 `yahoo_daily_futures.parquet`는 Yahoo `RIGHTS_HOLD` 및 홀드아웃 혼합 원본이므로 사용하지 않는다. 대신 이미 물리 분리·승인된 `us_design_etf.parquet`(11종)을 **비국채 미국 ETF 9종(`DIA, EEM, EFA, GLD, IWM, LQD, MDY, QQQ, SPY`)**과 **순수 미국 국채 ETF 2종(`IEF, TLT`)**으로 비중복 분할하고, 코인은 `PLAN_I` 원안과 동일하게 **Binance 2018+ 현물 8종(`spot_klines_1m`)**을 사용한다. 3개 시장 모두 실제 거래 가능한 OHLC 시계열을 보유하므로 합성 채권가격 근사 없이 다음 시가 체결 및 동일 규칙을 그대로 적용할 수 있다.
- **`NEWI-39` (`CROSS-MKT-UNIVERSAL-TSMOM` — 2파라미터 범용 시계열 모멘텀):**
  - Moskowitz–Ooi–Pedersen(2012) 시계열 모멘텀의 무레버리지 롱온리(상승 추세 시 변동성 목표 비중, 하락 추세 시 무이자 현금 대기) 형태를 단 2개 파라미터(`lookback_days ∈ {20, 60, 120}`, `vol_target ∈ {0.10, 0.15, 0.20}`, 총 9셀)로 코인·미국 ETF·미국 국채에 동일 적용한다.
  - 각 자산의 원시 목표 비중은 `(vol_target / rv_L) / M`이며(`M`은 해당 시장 자산 수), 시장 전체 합이 `1.0`을 넘으면 비례 축소해 레버리지를 금지한다(`sum(w) <= 1.0`, 잔여는 현금). 자산별 개별 `1/M` 클램프를 두지 않아 저변동 국채 시장에서의 완전 축퇴를 완화하되, 두 국채가 동시에 양추세이고 합이 `1.0`을 초과하는 구간에서는 상한 결합으로 비중이 동일해질 수 있으므로 시장별 상한 결합 빈도(`cap_bind_ratio`)를 투명하게 보고한다.
- **`NEWI-40` (`CROSS-MKT-VOL-COMPRESS-BREAK` — 변동성 수축→확장 돌파):**
  - 단기/중기 실현변동성 비율(`RV_10 / RV_60`)이 직전 120봉 인과적 롤링 백분위 하위 `compress_q`로 수축한 직후(`t - 1`), 당일(`t`) 종가가 직전 20봉 고가를 상향 돌파할 때 다음 봉 시가 롱 진입하고 14봉 ATR 종가 추적손절(`atr_mult * ATR14`)로 청산하는 동일 규칙(3×4 = 12셀)을 3개 시장에 동시 적용한다.
  - 3개 시장 간 절대 변동성 수준 차이(코인 ~80% vs 주식 ETF ~15% vs 국채 ~8%)를 무튜닝으로 흡수하기 위해 무차원 비율 `RV_10 / RV_60`의 자산 자체 인과적 롤링 백분위(`compress_q ∈ {0.25, 0.35, 0.45}`)를 사용한다.
- **비중복 확인 (`docs/research/registry.jsonl` 275건 · 레인 F/G/L/M/N/P/Q):**
  - `scripts/research/registry.py list` 전 275건에서 `NEWI-39`, `NEWI-40`, `TSMOM`, `VOL-COMPRESS`, `UNIVERSAL`, `CROSS-MKT` 일치 0건이다.
  - 레인 M `#271 NEWI-38`(3·5·7일 다일봉 현물 채널 돌파, 변동성 수축 조건 없음·단일 시장) 및 레인 L `#267 NEWI-35`(ETF 모멘텀 데드밴드 상시 100% 투자)와 달리, `NEWI-39`는 3시장 동시 무튜닝 시계열 변동성 타겟 모멘텀(현금 허용), `NEWI-40`은 일봉 변동성 수축 백분위 필터(`t - 1`) + 20일 돌파 + ATR 추적손절의 3시장 동시 검증이다. 오더블록·SMC·BOS(HOLD)와 펀딩비 차익거래(영구 제외)를 0건 사용한다.
- **지위 한계 (`TRAIN_ONLY_NOT_G`):**
  - 코인 8종은 현재 상장 생존자 코호트이며 2018년 상반기가 부재하고 `NEWI-39`(120일)·`NEWI-40`(180일) 워밍업이 2018년 하반기와 겹치므로 코인 2018년은 참고 지표(`2018_partial_btc_relative`)로만 보고한다. 미국 ETF·국채의 `us_design_etf.parquet`는 `adj_close / close` 비율 기반 총수익 환산이며 독립 배당·분할 현금장부 대사는 미확인이고, 2022년 약세장은 미국 TRAIN 컷오프(`2018-10-26`) 바깥이다. `us_treasury`는 2종목(`IEF, TLT`)으로 구성되어 `NEWI-40`의 시장별 거래 수 `>= 60` 게이트가 보수적으로 엄격하게 작동한다(사후 완화 금지). 본 실행은 무작위·순환 귀무, 전역 다중검정(RC/SPA/DSR/Holm), `codex3` 독립 재현을 포함하지 않으므로 `TRAIN_ONLY_NOT_G`로 고정한다.

## 2. 입력, 하드 컷오프 및 사전 데이터 품질(0값·결측) 처리 규약

- **스테이징 입력 및 매니페스트 검증 (총 521개 정규 파일 + `MANIFEST.csv`):**
  - 로컬 `--data-root`는 `$TRADING_DATA_DIR/aws_sprint/v/raw` 형식의 디렉터리이며, `MANIFEST.csv`(`key,size_bytes,sha256`, `raw/` 접두사)를 포함해야 한다.
  - 대상 521개 파일(코인 현물 520 + 미국 ETF 1)에 대해 심볼릭 링크 차단(`O_NOFOLLOW` / `follow_symlinks=False`), 정규 파일 여부, 바이트 크기, SHA-256 일치 및 `MANIFEST.csv` 중복·누락 0건을 검증한 뒤에만 읽는다. 미국 ETF 파일은 해시 검증을 마친 동일 메모리 바이트 버퍼에서만 디코딩한다.
  - `2023-12` 이후 코인 파일, `> 2018-10-26` 미국 데이터, 홀드아웃(`>= 2026-06-01`) 파일은 열거하거나 열지 않는다.
- **시장 1 · `crypto_spot` (520파일, Binance 현물 8종):**
  - 고정 심볼(오름차순 8종): `ADAUSDT, BNBUSDT, BTCUSDT, ETCUSDT, ETHUSDT, LTCUSDT, TRXUSDT, XRPUSDT`.
  - 기간·파일: `2018-07`~`2023-11`(65개월) `crypto/binance/spot_klines_1m/<SYM>/<YYYY-MM>.parquet`.
  - 하드 컷오프: `START_CRYPTO_MS = 1530403200000` (`2018-07-01T00:00:00Z`), `LAST_OPEN_MS = 1699228800000` (`2023-11-06T00:00:00Z`), `TRAIN_CUTOFF_MS = 1699286400000` (`2023-11-06T16:00:00Z`).
  - Parquet 행 필터: `open_time >= start`, `open_time < stop` (`stop = min(end, LAST_OPEN_MS + 60_000, TRAIN_CUTOFF_MS)`).
  - 사전 실측 QA (TRAIN 경계 `< 2023-11-06T00:01:00Z` 내부 전용, 수익률 미열람): 520파일 누락 0, 최소 월별 커버리지 `98.66%` (`ADAUSDT 2019-05`), 최소 일별 분봉 수 `840` (`ADAUSDT 2019-05-15`), 비정각·비단조·`NaN`·`<= 0`·OHLC 위반 각 0건, 완성 UTC 일봉 1,954일(`2018-07-01`~`2023-11-05`) 및 `LAST_OPEN_MS` 시가 전 종목 완비.
  - 런타임 QA (fail-closed): `open_time` 정수 ms·`% 60_000 == 0`·엄격 단조 증가·`[start, stop)` 범위, 월별 유효 분봉 비율(`행수 / ((stop - start) // 60_000)`, 절단 최종월 `2023-11`도 동일 분모 적용) `>= 0.95`, 완성 일봉 전 1,954일 정확 일치 및 일별 분봉 수 `>= 60`, `LAST_OPEN_MS` 분봉 존재, 전 OHLC 숫자형·유한·`low > 0`·`low <= min(open, close)`·`high >= max(open, close)`. 일봉은 `(첫 open, 최고 high, 최저 low, 마지막 close)`로 집계하고 최종 강제청산 시가는 `open_time == LAST_OPEN_MS` 단일 분봉의 `open`으로 취한다.
- **시장 2 · `us_etf` (9종) 및 시장 3 · `us_treasury` (2종) (1파일, 물리 분리 승인 ETF 패널):**
  - 파일: `cache/orderblock/train_split/2018-10-26/us_design_etf.parquet` (고정 바이트 `1,191,630`, 고정 SHA-256 `3c5a244f6d7d2870b1de529b5f6f3ef9aa0502ac77396b90152f0602ed1acbe2`, 물리 행 수 `51,226`).
  - 하드 컷오프: `2018-10-26`. Parquet 행 필터 `date <= 2018-10-26`, 물리 행 수와 필터 후 행 수 일치(`51,226`), `date` 타임존 없는 `timestamp[ns]`·null 0·자정 정규화·컷오프 초과 0.
  - 공통 XNYS 세션: `2004-11-18`~`2018-10-26` 전 3,510세션(`exchange_calendars==4.13.4`)에 승인 11종(`DIA, EEM, EFA, GLD, IEF, IWM, LQD, MDY, QQQ, SPY, TLT`)이 정확히 1행씩 존재하고, 전 `open, high, low, close, adj_close`가 유한 양수이며 원시 OHLC 정합(`low <= min(open, close)`, `high >= max(open, close)`)을 충족해야 한다(사전 실측: NaN 0, `<= 0` 0, OHLC 위반 0).
  - 총수익 조정 OHLC: 각 `(date, ticker)`에서 양의 배율 `factor = adj_close / close`를 적용해 `open_adj = open * factor`, `high_adj = high * factor`, `low_adj = low * factor`, `close_adj = adj_close`를 산출한다. `open_adj`는 체결 회계 전용이며 신호·지표 계산에 사용하지 않는다.
  - 비중복 시장 분할:
    - `us_etf` (9종): `DIA, EEM, EFA, GLD, IWM, LQD, MDY, QQQ, SPY`
    - `us_treasury` (2종): `IEF, TLT`
- **0값·결측·영변동성 사전 처리 규칙 (동결 후 변경 금지):**
  1. 원시 가격(`open, high, low, close, adj_close`)의 `NaN`, `inf`, `<= 0`, OHLC 역전, 타임스탬프·세션 결측은 **즉시 fail-closed 중단**한다(전방채움·보간·0 대입 금지).
  2. 파생 변동성 분모의 0값·결측 방어:
     - `NEWI-39`: 신호봉 `t`에서 자산 `i`의 `rv_L <= 0` 또는 비유한이면 나눗셈을 수행하지 않고 해당 자산 목표 비중 `raw_w[i] = 0.0`(현금 대기)으로 처리하며, 시장별 고유 `(lookback_days, bar, symbol)` 평가 단위의 건수를 `data_quality.newi39_zero_vol_skips[market]`에 기록한다.
     - `NEWI-40`: 창 `[t - 120 .. t - 1]` 중 단 1봉이라도 `rv60 <= 0` 또는 비유한(또는 `rv10` 비유한)이면 `pct_rank_prev[t, i] = NaN`으로 처리해 신규 진입 신호를 발생시키지 않는다(전방채움·0 대입 금지). 또한 `ATR14[t, i] <= 0` 또는 비유한이면 신규 진입을 금지하고, 보유 중인 경우 `peak_close` 갱신 후 해당 봉의 손절 판정만 건너뛴다. 시장별 고유 `(bar, symbol)` 지표 평가 단위(`bar = 180 .. final - 1`)의 `pct_rank_prev` 결측 건수와 `ATR14 <= 0`/비유한 건수를 `data_quality.newi40_invalid_indicator_skips[market]`에 각각 기록한다.

## 3. 신호, 상태기계 및 격자 (3개 시장 완전 동일 규칙)

모든 시장에서 인덱스 `d = 0..final`을 사용한다(`crypto_spot`: 완성 일봉 `0..1953`, `final = 1954`는 `LAST_OPEN_MS` 강제청산 시가 전용; `us_etf`·`us_treasury`: XNYS 세션 `0..3509`, `final = 3509`는 `2018-10-26` 강제청산 시가 전용). `us_etf`와 `us_treasury`에서는 §2에서 정의한 `(open_adj, high_adj, low_adj, close_adj)`를 아래 식의 `(open, high, low, close)`로 사용한다. 일간 단순 종가수익률은 `ret[d, i] = close[d, i] / close[d - 1, i] - 1.0` (`d >= 1`). 연환산 일수 상수 `ANN`은 시장의 달력 거래일 기준(`crypto_spot`: `365`, `us_etf`·`us_treasury`: `252`)만 사용하며 전략 튜닝 파라미터가 아니다.

- **`NEWI-39` (`CROSS-MKT-UNIVERSAL-TSMOM`, 3×3 = 9설정, ID `V39-01`~`V39-09`):**
  - 격자: 축 A `lookback_days ∈ (20, 60, 120)` × 축 B `vol_target ∈ (0.10, 0.15, 0.20)` (행 우선 ID `V39-01`..`V39-09`, 내부 중심 `(1, 1) = (60, 0.15)` = `V39-05`).
  - 고정 구조 상수: `WARMUP = 120`, `REBAL_DAYS = 5` (전 3시장 동일).
  - 신호봉 집합: `t >= 120`, `(t - 120) % 5 == 0`, `t < final - 1` (단, 체결일 `t + lag < final`인 신호만 주문 예약; `delay_1bar`에서 `t + 2 >= final`이면 미예약).
  - 신호봉 `t` 종가 기준 자산 `i ∈ {0..M-1}` 목표 비중 계산:
    1. `r_L[i] = close[t, i] / close[t - L, i] - 1.0`.
    2. `rv_L[i] = std(ret[t - L + 1 .. t, i], ddof=1) * sqrt(ANN)`.
    3. `r_L[i] > 0`이고 `rv_L[i] > 0`·유한이면 `raw_w[i] = (vol_target / rv_L[i]) / M`, 아니면 `raw_w[i] = 0.0`.
    4. 총합 `S = sum_i raw_w[i]`. `S > 1.0`이면 `w[i] = raw_w[i] / S`로 비례 축소(레버리지 금지), `S <= 1.0`이면 `w[i] = raw_w[i]`. 잔여 `1.0 - sum(w)`는 수익률 0% 현금으로 보유한다.
- **`NEWI-40` (`CROSS-MKT-VOL-COMPRESS-BREAK`, 3×4 = 12설정, ID `V40-01`~`V40-12`):**
  - 격자: 축 A `compress_q ∈ (0.25, 0.35, 0.45)` × 축 B `atr_mult ∈ (2.0, 2.5, 3.0, 3.5)` (행 우선 ID `V40-01`..`V40-12`, 내부점 `(1, 1) = (0.35, 2.5)` = `V40-06` 및 `(1, 2) = (0.35, 3.0)` = `V40-07`).
  - 고정 구조 상수: `RV_SHORT = 10`, `RV_LONG = 60`, `PCT_WINDOW = 120`, `CHANNEL_BARS = 20`, `ATR_BARS = 14`, `WARMUP = 180` (전 3시장 동일).
  - 인과적 지표 계산 (자산 `i` 독립):
    1. `rv10[u] = std(ret[u - 9 .. u], ddof=1)` (`u >= 10`), `rv60[u] = std(ret[u - 59 .. u], ddof=1)` (`u >= 60`).
    2. `vol_ratio[u] = rv10[u] / rv60[u]` (`rv60[u] > 0`·유한일 때, 아니면 `NaN`).
    3. 직전 봉 수축 백분위(`t >= 180`): `[t - 120 .. t - 1]` 120개 `vol_ratio` 값이 전부 유한일 때 `pct_rank_prev[t] = mean(vol_ratio[t - 120 .. t - 1] <= vol_ratio[t - 1])` (구간 `(0, 1]`), 하나라도 비유한이면 `NaN`.
    4. 돌파 채널(`t >= 20`): `chan_high[t] = max(high[t - 20 .. t - 1])`.
    5. 변동성 폭(`t >= 13`): `TR[0] = high[0] - low[0]`, `TR[d] = max(high[d] - low[d], |high[d] - close[d - 1]|, |low[d] - close[d - 1]|)` (`d >= 1`), `ATR14[t] = mean(TR[t - 13 .. t])`.
  - 순수 신호 상태기계 (`t = 180 .. final - 1`, 초기 `in_sig[i] = False`, 현금 부족 미체결과 분리):
    1. **청산 점검:** `in_sig[i] == True`이면 `peak_close[i] = max(peak_close[i], close[t, i])` 갱신 후, `ATR14[t, i] > 0`·유한이고 `close[t, i] < peak_close[i] - atr_mult * ATR14[t, i]`이면 `EXIT` 발행(`in_sig[i] = False`, `exited_today[i] = True`). 체결일 `t + lag < final`이면 `t + lag` 시가 청산 예약(`t + lag >= final`이면 `final` 강제 청산에 흡수).
    2. **돌파 진입 점검:** `in_sig[i] == False`이고 `not exited_today[i]`일 때, `pct_rank_prev[t, i]` 유한 및 `<= compress_q`, `close[t, i] > chan_high[t, i]`, `ATR14[t, i] > 0`·유한을 모두 충족하면 `ENTER` 발행(`in_sig[i] = True`, `peak_close[i] = close[t, i]`). 체결일 `t + lag < final`일 때만 `t + lag` 시가 진입을 예약한다.
    3. 동일일 청산 후 재진입 금지로 한 자산의 연속 이벤트는 최소 1봉 이상 분리되므로 `lag ∈ {1, 2}`에서 체결 순서가 교차하지 않는다.

## 4. 체결, 비용, 회계 및 다중 시장 통합 평가 규약

- **체결·시나리오 (차감식 비용, 롱온리 현물/ETF 무펀딩):**
  - 단일 정규화 초기 자본 `1.0`. 신호 종가 `t`를 다음 봉 시가 `t + lag`에 체결한다.
  - 시장별 편도 수수료·슬리피지 합계 `fee`:
    - `crypto_spot`: `base` = `6 bp` (`0.0006`, `lag = 1`), `cost_2x` = `12 bp` (`0.0012`, `lag = 1`), `delay_1bar` = `6 bp` (`0.0006`, `lag = 2`), 펀딩 `none` (현물 롱온리).
    - `us_etf` · `us_treasury`: `base` = `10 bp` (`0.0010`, `lag = 1`), `cost_2x` = `20 bp` (`0.0020`, `lag = 1`), `delay_1bar` = `10 bp` (`0.0010`, `lag = 2`), 펀딩 `none`.
- **`NEWI-39` 포트폴리오 회계 (현금 허용 연속 리밸런싱):**
  - 매 봉 `bar = 0..final`에서 초기 `cash = 1.0`, `shares = 0`.
  - `bar == final`: 잔여 보유 전량을 `open[final]`에 강제 청산(`gross = sum(shares * open[final])`, `exit_fee = fee * gross`, `nav[final] = cash + gross - exit_fee`). `nav[final] <= 0` 또는 비유한이면 `NAV_FAIL`. 최종 강제 청산은 `reallocations` 및 `turnover_sum`에 포함하지 않는다.
  - `bar < final`이고 `bar`에 예약된 목표 비중 `w`가 있으면: 체결 직전 `nav_pre = cash + sum(shares * open[bar])` (`<= 0`·비유한이면 `NAV_FAIL`), 현재 비중 `cur = (shares * open[bar]) / nav_pre`. 고정점 반복 `r_{k+1} = 1 - fee * sum_j |r_k * w[j] - cur[j]|` (`r_0 = 1.0`, 최대 32회, 허용 오차 `<= 1e-13`, 미수렴 시 오류)으로 체결 후 순자산 비율 `r`을 구하고, `desired = w * (r * nav_pre)`, `traded_ratio = sum_j |desired[j] - shares[j] * open[bar, j]| / nav_pre`, `shares = desired / open[bar]`, `cash = (1.0 - sum(w)) * (r * nav_pre)`로 갱신한다(`traded_ratio > 1e-12`이면 `reallocations += 1`, `turnover_sum += traded_ratio`).
  - `bar < final` 종가 평가: `nav[bar] = cash + sum(shares * close[bar])` (`<= 0`·비유한이면 `NAV_FAIL`), 종가 노출비율 `exp[bar] = sum(shares * close[bar]) / nav[bar]`.
- **`NEWI-40` 포트폴리오 회계 (동일 슬롯 `nav / M` 롱온리 이산 거래):**
  - 매 봉 `bar = 0..final`에서 초기 `cash = 1.0`, 보유 사전 `positions = {}`.
  - ① `bar == final`: 잔여 전량 `open[final]` 강제 청산(`exit_fee = qty * open[final] * fee`, `cash += qty * open[final] - exit_fee`, 완료 거래 기록 `pnl = qty * (open[final] - entry) - entry_fee - exit_fee`), `nav[final] = cash` 평가(`<= 0`·비유한이면 `NAV_FAIL`) 후 종료.
  - ② 예약 `EXIT` 중 실제 보유 종목만 `open[bar]`에 청산(미보유 시 무동작), 완료 거래 기록(`pnl / margin` 기준 수익률 및 종목 인덱스 귀속).
  - ③ 청산 직후 시가 `nav_open = cash + sum(qty * open[bar])` 평가(`<= 0`·비유한이면 `NAV_FAIL`).
  - ④ 예약 `ENTER` 중 미보유 종목에 종목당 목표 `nav_open / M` 부여, 가용 현금 `available = max(0.0, cash / (1.0 + fee))`, 축소 배율 `scale = min(1.0, available / total_target)`(상향 금지), `margin = target * scale` 적용. `margin <= 1e-12`이면 스킵, 아니면 `qty = margin / open[bar]`, `entry_fee = margin * fee`, `cash -= margin * (1.0 + fee)`로 진입.
  - ⑤ 종가 `nav[bar] = cash + sum(qty * close[bar])` 평가(`<= 0`·비유한이면 `NAV_FAIL`), 종가 노출비율 `exp[bar] = sum(qty * close[bar]) / nav[bar]`.
- **벤치마크 및 약세장 상대성과:**
  - 각 시장·경로별 벤치마크는 동일 `fee`로 최초 가능 체결 시가 `open[WARMUP + lag]`에 전액 매수해 최종 강제청산 시가 `open[final]`에 매도한 순자산 곡선(`nav_bench[WARMUP..final]`, `WARMUP..WARMUP+lag-1`은 `1.0`)으로 계산한다:
    - `crypto_spot`: `BTCUSDT` 현물 100%. 약세장 게이트는 **2022년** `annual_returns["2022"] - bench.annual_returns["2022"]`이며, `2018`년은 상반기 부재 및 워밍업 중첩으로 참고 필드 `2018_partial_btc_relative`만 병기한다.
    - `us_etf`: `SPY` 100%. 약세장 게이트는 **2008년·2018년(부분연도)** 모두 `base.bear_relative >= 0`.
    - `us_treasury`: `IEF` 50% + `TLT` 50% 초기 동일비중 매수후보유(중간 리밸런싱 없음). 약세장 게이트는 **2008년·2018년(부분연도)** 모두 국채 벤치마크 대비 `base.bear_relative >= 0`이며, 참고용 `spy_bear_relative`를 함께 출력한다.
- **활성 구간 지표 및 범용 승자 판정 (시장별 튜닝 금지):**
  - 활성 순자산 곡선은 `nav_active = nav[WARMUP..final]` (`nav[WARMUP] == 1.0`, 일간 수익률 `r[k] = nav[k] / nav[k - 1] - 1.0` for `k = WARMUP + 1 .. final`, 길이 `N_ret = final - WARMUP`, `years = N_ret / ANN`)으로 정의한다.
  - 시장별 공통 지표: `net_return = nav[final] - 1.0`, `cagr = nav[final] ** (ANN / N_ret) - 1.0`, `sharpe` (`std(r, ddof=1) == 0`이면 `0.0`, 아니면 `mean(r) / std(r, ddof=1) * sqrt(ANN)`), `mdd = max(1 - nav_active / cummax(nav_active))`, `annual_returns[y] = NAV_end[y] / NAV_end[y - 1] - 1.0` (첫 활성 연도 직전 기준 `1.0`, `final`은 해당 UTC/XNYS 연도에 귀속), `positive_pnl_share[y] = max(0, NAV_end[y] - NAV_end[y - 1]) / sum_y max(0, NAV_end[y] - NAV_end[y - 1])` (분모 0이면 `null`), `bear_relative`, `avg_exposure = mean(exp[WARMUP .. final - 1])`.
  - 추가 지표: `NEWI-39`는 `reallocations`, 단방향 연환산 회전율 `annualized_turnover = 0.5 * turnover_sum / years`, 상한 결합 빈도 `cap_bind_ratio`; `NEWI-40`은 완료 거래 기준 `trades`, `pf = sum(pnl > 0) / (-sum(pnl < 0))` (손실합 0 또는 `trades == 0`이면 `null`), `ev_bp = mean(pnl / margin) * 10_000` (`trades == 0`이면 `null`), `top3_excl_ev_bp`·`top3_excl_pf` (완료 거래가 있는 종목을 `(-cum_pnl, symbol_name)` 순으로 상위 3개 제외한 잔여 거래 기준, 잔여 거래 0건이면 `null`, 잔여 손실합 0이면 `pf = null`; `us_treasury` 2종목은 항상 `null`).
  - **단일 범용 승자 선택:** 3개 시장 모두 `base.status == "OK"`인 셀에 대해 `cross_market_mean_sharpe = mean(sharpe_crypto, sharpe_us_etf, sharpe_us_treasury)`를 산출하고 내림차순·ID 오름차순으로 **단 1개의 범용 승자 셀**을 고른다. 적격 셀이 0개이면 `winner = null`, `universal_diagnostic_pass = false`로 기록한다.
  - **범용 평탄도:** 격자상 최대 축 거리 1인 모든 무어 이웃 중 `cross_market_mean_sharpe >= 0.5 * winner.cross_market_mean_sharpe`인 비율(`winner.cross_market_mean_sharpe <= 0` 또는 `None`이면 `null`, 실패 이웃 분모 포함, 기준 `>= 0.70`).
  - **진단 통과 (`universal_diagnostic_pass`) 동시 조건:** ① `interior` (내부점), ② `positive_all_markets` (3개 시장 전부 `base.status == "OK" and base.net_return > 0`), ③ `flatness` (`>= 0.70`), ④ `cost_2x_all_markets` (3개 시장 전부 `cost_2x.status == "OK" and cost_2x.net_return > 0`), ⑤ `delay_1bar_all_markets` (3개 시장 전부 `delay_1bar.status == "OK" and delay_1bar.net_return > 0`), ⑥ `bear_relative_all_markets` (`crypto_spot` `base` 2022, `us_etf` `base` 2008·2018, `us_treasury` `base` 2008·2018 전부 `>= 0`), 그리고 `NEWI-40`은 ⑦ `trades_ge_60_all_markets` (3개 시장 전부 `base.trades >= 60`).
  - 출력 JSON에는 범용 승자 셀의 3개 시장별 일별 NAV(`winner_base_daily_nav`), `us_etf`와 `us_treasury` 간 활성 구간 일간 수익률(`k = WARMUP + 1 .. final`) 피어슨 상관계수(`us_etf_treasury_daily_corr`, 어느 한쪽 `std == 0`이면 `null`), 시장별·시나리오별 격자 요약(`n, median, q25`) 및 `data_quality`를 함께 기록한다.

## 5. 검증 및 분모 예약

- **합성 검증 계획:**
  1. **인과성(Prefix Invariance):** 3개 시장 모두 미래 가격 변조 시 접두 구간의 신호·체결·NAV·거래가 비트 단위로 불변임을 `NEWI-39` 및 `NEWI-40` 양쪽에서 확인.
  2. **컷오프·홀드아웃 봉쇄:** 코인 `2023-12`·`2026-06` 파일 미개방 및 `2023-11` 컷오프 이후 행 차단, 미국 `> 2018-10-26` 행·물리 행 수 불일치 차단, `us_design_etf.parquet` 해시 검증 후 동일 바이트 버퍼 디코딩 확인.
  3. **QA·경로·매니페스트 fail-closed:** `TRADING_DATA_DIR` 불일치·심볼릭 링크·상위 경로 탐색·출력 덮어쓰기·`MANIFEST.csv` 크기/SHA 불일치/중복/누락·OHLC 위반·0/음수/NaN 가격·월 커버리지 미달·일 60분 미달 전부 차단 확인.
  4. **파생 0값·결측 방어:** 상수 가격 구간(`rv_L == 0`, `rv60 == 0`, `ATR14 == 0`)에서 0나눗셈·NaN 전파 없이 현금 대기/진입 스킵 및 `data_quality` 카운트 정확 집계 확인.
  5. **수기 회계·교차시장 무튜닝 검산:** `NEWI-39` 고정점 차감 비용·현금 보존·레버리지 상한 `sum(w) <= 1.0` 및 `NEWI-40` 직전봉 수축 백분위·20봉 돌파·ATR 추적손절·`lag=1,2` 체결·강제 청산·3시장 동시 승자/평탄도 판정 수기 계산 일치 확인.
  - 이어 별도 독립 코드 리뷰 PASS를 거친다.
- **분모 예약 (`+21` 설정):**
  - 독립 사전검토 PASS 후 본 문서를 동결하는 시점에 **`+21` 설정**(`NEWI-39` 9 + `NEWI-40` 12)을 1회 예약 계상하고 동결 문서 SHA-256을 `STATUS.md`(`scripts/board_note.sh`)에 기록한다.
  - 3개 시장과 3개 스트레스 시나리오는 동일 범용 설정의 공통 평가 구성이므로 중복 산입하지 않으며(`PLAN_I` `NEWI-39 +9`, `NEWI-40 +12` 기준 일치), 실행 실패·`NAV_FAIL`·중단 시에도 예약 분모 `+21`은 차감하지 않는다.
  - 본 레인 V는 실제 TRAIN을 실행하지 않으며, 입력 스테이징(`$TRADING_DATA_DIR/aws_sprint/v/raw/` + `MANIFEST.csv`)과 인계 보고서(`REPORT_V_HANDOFF_20261206.md`)까지 완료한 뒤 총괄의 서버 1회 실행으로 넘긴다.

```prereg-json
{"profile":"plan_i_lane_v_cross_mkt","crypto_cutoff_ms":1699286400000,"crypto_last_open_ms":1699228800000,"crypto_start_month":"2018-07","crypto_symbols":["ADAUSDT","BNBUSDT","BTCUSDT","ETCUSDT","ETHUSDT","LTCUSDT","TRXUSDT","XRPUSDT"],"us_cutoff":"2018-10-26","us_start":"2004-11-18","us_etf_symbols":["DIA","EEM","EFA","GLD","IWM","LQD","MDY","QQQ","SPY"],"us_treasury_symbols":["IEF","TLT"],"newi39_lookbacks":[20,60,120],"newi39_vol_targets":[0.1,0.15,0.2],"newi39_rebal_days":5,"newi39_warmup":120,"newi40_compress_q":[0.25,0.35,0.45],"newi40_atr_mults":[2.0,2.5,3.0,3.5],"newi40_rv_short":10,"newi40_rv_long":60,"newi40_pct_window":120,"newi40_channel_bars":20,"newi40_atr_bars":14,"newi40_warmup":180,"settings":21,"crypto_entry_bp":6,"crypto_exit_bp":6,"us_entry_bp":10,"us_exit_bp":10,"cost_multiplier":2,"delay_bars":1,"funding":"none","scope":"TRAIN_ONLY_NOT_G"}
```
