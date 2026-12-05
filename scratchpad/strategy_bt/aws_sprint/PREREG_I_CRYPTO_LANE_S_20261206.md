# PREREG — PLAN_I 레인 S 코인 Tier 2 (`NEWI-05` · `NEWI-06`) — 2026-12-06

> 고정 2026-12-06T01:05:00+09:00. 독립 사전검토 PASS(검토본 SHA-256 `a1c17933b1157baf16a5658085cb7dbb3ed6d65efad139b2e0cf75660d49a2f6`, 서브에이전트 `80d8bb20`, BLOCKER 0·MINOR 6 반영). 분모 `+18` 단일 예약(`NEWI-05` 9 + `NEWI-06` 9). `TRAIN_ONLY_NOT_G`. 공식 `codex3` 미승인.

## 1. 가설, 사전 실측 QA 및 비중복 출처

- **선정 가족 (`PLAN_I_RESULT_DRIVEN_20261205.md` Tier 2 코인 2가족, 홀드아웃 비혼합 월별 Parquet 전용):**
  - **`NEWI-05` (비-OB 순수 다일간 스윙 유동성 스윕 + 거래량 흡수 반전, Spot 8종 일봉 롱온리):** 과거 `OB-R21/R26`(#139/#143)에서 오더블록·BOS 엔진 전체 43건 기각 속에서도 유동성 스윕 조건만 양의 기대값을 보였던 교훈에서 **오더블록·BOS·FVG·SMC 엔진을 완전히 폐기**하고, 20일 스윙 저점을 `sweep_atr × ATR14_prev` 이상 장중 하향 이탈한 뒤 거래대금(`quote_volume`)이 직전 20일 평균의 `vol_mult`배 이상 동반되며 당일 UTC 종가가 20일 스윙 저점 위로 복귀(흡수 반전)하는 순수 가격·거래대금 스윕 사건만 2018+ Binance 현물 8종 일봉에서 검증한다. 동시 진입 군집 차단을 위해 일별 최대 2종목·동시 최대 4종목 상한을 내장한다.
  - **`NEWI-06` (Amihud 비유동성 변화율 × 거래대금 가속 조건부 중기 추세, UM 15종 일봉 롱온리):** 과거 `COINB-C6`(#167)의 단순 거래량 급증 노이즈를 해소하기 위해, 7일/30일 거래대금 가속(`qvol_7 / qvol_30 >= vol_accel_min`)과 함께 7일/30일 Amihud 비유동성 비율(`ami_7 / ami_30 <= ami_ratio_max`, `amihud_d = |r_d| / quote_volume_d`)이 하락(호가·유동성 두꺼워짐)하며 20일 고가를 상승 돌파하는 종목만 추세 진입해 얇은 호가 펌핑 돌파를 배제한다. 일별 최대 2종목·동시 최대 6종목 상한과 10일 저가 이탈 청산을 적용한다.
- **사전 실측 데이터 품질 QA (TRAIN 경계 `< 2023-11-06T00:01:00Z` / 펀딩 `< 2023-11-06T00:00:01.001Z` 내부 전용; 가격 수준·수익률·신호 빈도·TEST `>= 2023-11-06`·홀드아웃 `>= 2026-06-01` 미열람):**
  - `trading_data/external/crypto/binance/spot_klines_1m` (8종 × `2018-07`..`2023-11`, 520파일): 총 `22,468,675`행. 정렬·단조 위반 `0`파일, OHLC 위반 `0`파일, `volume`/`quote_volume` 비유한 `0`행·음수 `0`행, `volume == 0` 및 `quote_volume == 0` 1분봉 각 `244,735`행(`1.09%`, 거래소 무체결 1분봉). 월별 최소 커버리지 `98.66%` (`>= 95%`), 완성 UTC 일봉 1,954일 결측 `0`건, 일별 최소 유효 분봉 `840`개(`>= 60`), 일별 합산 `volume <= 0` 또는 `quote_volume <= 0` 봉 **`0`개**, `LAST_OPEN` 정각 분봉 누락 `0`종목. 참고로 현물 4시간봉은 바이낸스 정기점검으로 완전 결손 4시간봉이 `56`개 존재하므로, 현물 `NEWI-05`는 결손 `0`건이고 `PLAN_I` 저회전 원칙에 부합하는 UTC 일봉(`1d`)으로 사전 고정한다.
  - `trading_data/external/crypto/binance/um_klines_1m` (15종 × `2020-11`..`2023-11`, 555파일): 총 `23,760,015`행. 1분 연속성 위반 `0`파일, OHLC 위반 `0`파일, `volume`/`quote_volume` 비유한 `0`행·음수 `0`행, `volume == 0` 및 `quote_volume == 0` 1분봉 각 `9,048`행(`0.038%`, 무체결 1분봉). 일별 합산 `volume <= 0` 또는 `quote_volume <= 0` 봉 **`0`개**, `LAST_OPEN` 정각 분봉 누락 `0`종목.
  - `trading_data/external/crypto/binance/um_fundingRate` (15종 × `2020-11`..`2023-11`, 555파일): 전 종목 8시간 UTC 격자(`00/08/16Z`), `funding_interval_hours == 8`, 분 내림 오차 `0..1000ms`, 유한 `|rate| < 1` 전수 통과(`0`오류).
- **비중복 확인 (`docs/research/registry.jsonl` 275건 · 레인 F/G/L/M/N/P/Q):**
  - 레지스트리 #1~#275(최근 `F-76/77`, `NEWI-35/42/24/04/38/23/43/37/03`)에 `NEWI-05`·`NEWI-06`은 0건 존재한다.
  - 오더블록·SMC·BOS(HOLD)와 펀딩비 차익거래(영구 제외)를 0건 사용한다.
  - `NEWI-05`는 `NEWI-38`(3·5·7일봉 상향 돌파 + ATR 추적손절), `NEWI-03`(4시간 UM 마크괴리×OI 급락), `#61 round10_sweep_taker_flow`(1분봉 테이커흐름 2R 스윕, REJECT)와 달리 현물 일봉 20일 저점 하향 스윕 후 종가 복귀 + 거래대금 흡수 반전이다.
  - `NEWI-06`은 `NEWI-04`(횡단면 롱숏 모멘텀×하방베타), `NEWI-37`(알트 돌파 + BTC 베타 중립 짝헤지), `COINB-C6`(#167, 단순 거래량 레짐)과 달리 Amihud 비유동성 감소(`ami_7/ami_30`)와 거래대금 가속(`qvol_7/qvol_30`)의 2차원 조건부 중기 상향 돌파다.
- **지위 한계:** 두 가족 모두 현재 상장 종목 생존자 코호트(현물 8종·UM 15종) 기반이며 `NEWI-06`은 2018년 UM 이력이 부재하고 `NEWI-05`는 2018년 상반기가 미포함이다. 또한 본 실행은 무작위·순환 귀무, 전역 다중검정 보정, `codex3` 독립 재현을 포함하지 않는다. 따라서 지위는 `TRAIN_ONLY_NOT_G`로 고정하며 G 승격·TEST·최종 홀드아웃 개봉을 판정하지 않는다.

## 2. 입력, 하드 컷오프 경계 및 데이터 품질 사전처리 규약

- **공통 TRAIN 마감:** `2023-11-06T16:00:00Z` (`1699286400000` ms). 신호·NAV 평가용 완성 UTC 일봉은 `2023-11-05` 마감(`2023-11-06T00:00:00Z` 미만)까지 사용한다. `LAST_OPEN = 2023-11-06T00:00:00Z` (`1699228800000` ms)는 잔여 포지션 강제 청산의 마지막 시가이며, 이후 신규 진입·평가·펀딩은 금지한다.
- **스테이징 입력 전용 (총 1,630파일 + `MANIFEST.csv`):** 로컬 `--data-root`는 `$TRADING_DATA_DIR/aws_sprint/s/raw` 레이아웃과 `MANIFEST.csv`(`key,size_bytes,sha256`, 키 접두사 `raw/`)를 보유해야 하며, 실행 전 대상 1,630개 전 파일의 정규 파일 여부(심볼릭 링크 금지)·바이트 수·SHA-256을 `MANIFEST.csv`와 대조하고 불일치·중복·누락 시 즉시 중단(fail-closed)한다. `2023-12` 이후 파일은 열거하거나 열지 않으며, 홀드아웃(`>= 2026-06-01`) 파일은 단 1건도 참조하지 않는다.
- **`NEWI-05` 현물 입력 (520파일):**
  - 고정 8종 현물(`SPOT_SYMBOLS`): `ADAUSDT, BNBUSDT, BTCUSDT, ETCUSDT, ETHUSDT, LTCUSDT, TRXUSDT, XRPUSDT`.
  - 기간: `2018-07`~`2023-11`(65개월), `crypto/binance/spot_klines_1m/<SYM>/<YYYY-MM>.parquet`. 공통 시작 `START_05 = 2018-07-01T00:00:00Z` (`1530403200000` ms), 완성 UTC 일봉 1,954일(`2018-07-01`~`2023-11-05`) + 최종 시가 `LAST_OPEN`.
  - Parquet 읽기 조건: `open_time >= start`, `open_time < stop` (`stop = min(end, LAST_OPEN + 60_000, TRAIN_CUTOFF)`), 열 `["open_time", "open", "high", "low", "close", "volume", "quote_volume"]`.
  - QA(fail-closed): `open_time` 정수 ms·`% 60_000 == 0`·엄격 단조 증가·`[start, stop)` 범위, 월별 행 비율 `len(idx) >= 0.95 * ((stop - start) // 60_000)`, OHLC 숫자형·유한·`low > 0`·`low <= min(open, close)`·`high >= max(open, close)`, `volume`·`quote_volume` 숫자형·유한·`>= 0` (음수·`NaN`·`inf` 즉시 중단). 완성 UTC 일봉은 해당 일 유효 분봉의 `(첫 open, 최고 high, 최저 low, 마지막 close)` 및 합산 `(volume, quote_volume)`으로 집계하며, 전 1,954 달력일 정확 일치, 일별 유효 분봉 `count >= 60`, `LAST_OPEN` 정각 분봉 정확히 1행 존재(최종 강제 청산 시가는 `open_time == LAST_OPEN` 단일 분봉의 `open`)를 요구한다.
  - **0값·결측 사전처리 규약(동결 후 수정 금지):**
    1. 1분봉의 유한 `volume == 0` 또는 `quote_volume == 0` 행(무체결 분봉)은 유효한 거래소 0거래량 분봉으로 OHLC 집계에 유지하고 일별 `volume`·`quote_volume` 합산 시 `0.0`으로 더한다(전방채움·보간 금지).
    2. 일별 합산 `quote_volume <= 0` 또는 `volume <= 0`인 완성 일봉이 발생할 경우(실측 TRAIN 0봉), 해당 일봉의 `quote_volume_eff`를 `NaN`(결측)으로 표시하며 0 나눗셈·전방채움·보간을 금지한다. `quote_volume_eff`가 `NaN`인 날 또는 20일 이동평균 창 `[t - 20 .. t - 1]`에 `NaN`이 1일이라도 포함된 날은 `vol_ratio = NaN`이 되어 해당 종목·일의 신규 진입 신호를 비활성(`False`) 처리한다(기존 포지션 청산·손절은 가격 기준으로 정상 수행).
    3. 결과 JSON `data_quality.spot_klines_volume_zero`에 정확 키 `rule`, `total_rows_read`(`< stop` 읽힌 전 1분봉 행 수, `LAST_OPEN` 분봉 포함), `zero_volume_1m_rows`, `zero_quote_volume_1m_rows`, `zero_volume_daily_bars`(완성 1,954일×8종 기준), `zero_quote_volume_daily_bars`(완성 1,954일×8종 기준), `affected_files`, `total_files`, `min_month_coverage_ratio`, `min_daily_minute_bars`, `by_symbol`(`SPOT_SYMBOLS` 8종 전체 키 → 정수 `zero_quote_volume_1m_rows`)를 기록한다.
- **`NEWI-06` UM 가격·펀딩 입력 (1,110파일):**
  - 고정 15종 UM(`UM_SYMBOLS`): `AAVEUSDT, ADAUSDT, ATOMUSDT, AVAXUSDT, BCHUSDT, BNBUSDT, BTCUSDT, CRVUSDT, DOGEUSDT, DOTUSDT, ETCUSDT, ETHUSDT, LINKUSDT, RUNEUSDT, UNIUSDT`.
  - 기간: `2020-11`~`2023-11`(37개월), `crypto/binance/um_klines_1m/<SYM>/<YYYY-MM>.parquet` 및 `crypto/binance/um_fundingRate/<SYM>/<YYYY-MM>.parquet`. 공통 시작 `START_06 = 2020-11-01T00:00:00Z` (`1604188800000` ms), 완성 UTC 일봉 1,100일(`2020-11-01`~`2023-11-05`) + 최종 시가 `LAST_OPEN`.
  - 1분봉 Parquet 읽기 조건: `open_time >= start`, `open_time < stop` (`stop = min(end, LAST_OPEN + 60_000, TRAIN_CUTOFF)`), 열 `["open_time", "open", "high", "low", "close", "volume", "quote_volume"]`. `open_time` 정수 ms, `[start, stop)` 1분 연속성(`np.arange(start, stop, 60_000)` 정확 일치, 누락·중복·역전 0), OHLC 숫자형·유한·`low > 0`·`low <= min(open, close)`·`high >= max(open, close)`, 숫자형·유한·`>= 0`인 `volume`·`quote_volume`(음수·`NaN`·`inf` 즉시 중단)을 강제한다. 완성 UTC 일봉은 1,440분봉의 `(첫 open, 최고 high, 최저 low, 마지막 close)` 및 합산 `(volume, quote_volume)`으로 집계하며, 최종 강제 청산 시가는 `open_time == LAST_OPEN` 단일 분봉의 `open`으로 취한다.
  - **0값·결측 사전처리 규약(동결 후 수정 금지):**
    1. 1분봉의 유한 `volume == 0` 또는 `quote_volume == 0` 행은 무체결 분봉으로 OHLC 집계에 유지하고 일별 합산 시 `0.0`으로 더한다(전방채움·보간 금지).
    2. 일별 합산 `quote_volume <= 0` 또는 `volume <= 0`인 완성 일봉이 발생할 경우(실측 TRAIN 0봉), 해당 일봉의 `quote_volume_eff = NaN` 및 `amihud = NaN`으로 처리한다(엡실론 치환·0 나눗셈·전방채움·보간 금지). 7일·30일 롤링 평균(`qvol_7`, `qvol_30`, `ami_7`, `ami_30`) 창에 `NaN`이 1일이라도 포함되거나 분모(`qvol_30 <= 0` 또는 `ami_30 <= 0`)가 비양수이면 해당 일의 `vol_accel` 또는 `ami_ratio`를 `NaN`으로 두어 신규 진입 신호를 비활성(`False`) 처리한다(기존 포지션 청산은 가격 채널 기준으로 정상 수행).
    3. 결과 JSON `data_quality.um_klines_volume_zero`에 정확 키 `rule`, `total_rows_read`(`< stop` 읽힌 전 1분봉 행 수, `LAST_OPEN` 분봉 포함), `zero_volume_1m_rows`, `zero_quote_volume_1m_rows`, `zero_volume_daily_bars`(완성 1,100일×15종 기준), `zero_quote_volume_daily_bars`(완성 1,100일×15종 기준), `affected_files`, `total_files`, `by_symbol`(`UM_SYMBOLS` 15종 전체 키 → 정수 `zero_quote_volume_1m_rows`)를 기록한다.
  - 펀딩 Parquet 읽기 조건: `calc_time >= start`, `calc_time < min(end, LAST_OPEN + 1001, TRAIN_CUTOFF)`, 열 `["calc_time", "funding_interval_hours", "last_funding_rate"]`. `calc_time` 정수 ms, 분 내림 오차 `0~1000ms`, 분 내림 시각 엄격 단조 증가, `funding_interval_hours == 8`, `last_funding_rate` 유한 및 `|rate| < 1`, `(START_06, LAST_OPEN]` 8시간 UTC 격자(00/08/16Z) 전수 일치, 직전 1분 거래 종가(마크 대용치) 존재를 요구하며 미달 시 즉시 중단한다. 시작 `START_06`의 `00:00Z`는 보유 0이므로 정산에서 제외한다. 선례(`PREREG_F_STAGE1`·`PREREG_I_CRYPTO_STAGE1`·`PREREG_I_CRYPTO_LANE_P_R2`)와 동일하게 부호 펀딩 `signed`를 적용한다.

## 3. 신호, 상태기계 및 격자

- **`NEWI-05` (3×3 = 9설정, ID `I05-01`~`I05-09`, 현물 8종 일봉 롱온리):**
  - 완성 UTC 일봉 `d = 0..1953` 기준 지표:
    - `TR[0] = high[0] - low[0]`, `TR[d] = max(high[d] - low[d], |high[d] - close[d - 1]|, |low[d] - close[d - 1]|)` (`d >= 1`).
    - 사전 변동성 `ATR14_prev[t, i] = mean(TR[t - 14 .. t - 1, i])` (`t >= 14`, 당일 스윕 꼬리 자기포함 방지).
    - 사전 스윙 저점 `swing_low[t, i] = min(low[t - 20 .. t - 1, i])` (`t >= 20`).
    - 사전 거래대금 기준 `qvol_ma20_prev[t, i] = mean(quote_volume_eff[t - 20 .. t - 1, i])` (`t >= 20`, 창 내 `NaN` 존재 시 `NaN`).
  - 워밍업 `t < 20`일은 신호 없음. 완성 일봉 `t >= 20` 종가 기준 진입 후보 조건:
    1. `ATR14_prev[t, i] > 0`·유한, `qvol_ma20_prev[t, i] > 0`·유한, `quote_volume_eff[t, i] > 0`·유한.
    2. 스윕 깊이: `low[t, i] <= swing_low[t, i] - sweep_atr * ATR14_prev[t, i]`.
    3. 범위 내 종가 복귀(흡수 확인): `close[t, i] > swing_low[t, i]`.
    4. 거래대금 흡수: `quote_volume_eff[t, i] >= vol_mult * qvol_ma20_prev[t, i]`.
  - 동일 일봉 후보 우선순위는 `(-vol_ratio[t, i], -sweep_depth_atr[t, i], symbol_name)` 오름차순(`vol_ratio = quote_volume_eff[t, i] / qvol_ma20_prev[t, i]`, `sweep_depth_atr = (swing_low[t, i] - low[t, i]) / ATR14_prev[t, i]`)으로 고정하고, 체결 시점(`day = t + lag < final`)의 미보유·당일 미청산 종목 중 `min(MAX_DAILY_ENTRIES, MAX_CONCURRENT - 현재보유수)` (`MAX_DAILY_ENTRIES = 2`, `MAX_CONCURRENT = 4`)만 진입한다.
  - 청산 규칙(진입 체결일 `entry_day` 기준):
    - 고정 시간 만기 `expiry_day = entry_day + hold_days` (`hold_days = 10`).
    - 스윕 무효화 손절선 `stop_level = low[sig_day, i]` (신호일 `sig_day = entry_day - lag`의 스윕 저점, 인과적으로 고정). 보유 중 각 완성 일봉 `d >= entry_day` 종가 평가 후 `close[d, i] < stop_level`이면 미설정 시 `stop_exit_day = min(expiry_day, d + lag)`를 예약해 해당일 시가(단 `>= final`이면 `LAST_OPEN` 강제 청산에 흡수)에 청산한다(`stop_exit_day > entry_day` 구조적 보장).
  - 격자: 축 A `sweep_atr ∈ (0.25, 0.50, 1.00)` × 축 B `vol_mult ∈ (1.5, 2.0, 2.5)`. 고정 `swing_days = 20`, `atr_days = 14`, `vol_window = 20`, `hold_days = 10`, `max_concurrent = 4`, `max_daily_entries = 2`. 행 우선 ID `I05-01`..`I05-09`, 내부 중심 `(1, 1) = (0.50, 2.0)`.
- **`NEWI-06` (3×3 = 9설정, ID `I06-01`~`I06-09`, UM 15종 일봉 롱온리):**
  - 완성 UTC 일봉 `d = 0..1099` 기준 지표:
    - 일간 단순 종가수익률 `ret[0, i] = NaN`, `ret[d, i] = close[d, i] / close[d - 1, i] - 1.0` (`d >= 1`).
    - 일간 Amihud 비유동성: `d >= 1`에서 `quote_volume_eff[d, i] > 0`·유한이고 `ret[d, i]` 유한이면 `amihud[d, i] = |ret[d, i]| / quote_volume_eff[d, i]`, 아니면 `NaN`.
    - `TR[0] = high[0] - low[0]`, `TR[d] = max(high[d] - low[d], |high[d] - close[d - 1]|, |low[d] - close[d - 1]|)` (`d >= 1`), `ATR20[t, i] = mean(TR[t - 19 .. t, i])`.
    - `qvol_7[t, i] = mean(quote_volume_eff[t - 6 .. t, i])`, `qvol_30[t, i] = mean(quote_volume_eff[t - 29 .. t, i])`, `vol_accel[t, i] = qvol_7[t, i] / qvol_30[t, i]` (`qvol_30 > 0`·유한일 때만 유효, 아니면 `NaN`).
    - `ami_7[t, i] = mean(amihud[t - 6 .. t, i])`, `ami_30[t, i] = mean(amihud[t - 29 .. t, i])`, `ami_ratio[t, i] = ami_7[t, i] / ami_30[t, i]` (`ami_30 > 0`·유한일 때만 유효, 아니면 `NaN`).
  - 워밍업 `t < 30`일은 신호 없음(`t = 30`에서 `amihud[1..30]` 30일 전수 확보).
  - 완성 일봉 `t >= 30` 종가 기준 순수 신호 상태기계(현금 부족 미체결과 분리, `in_sig[i] ∈ {0, 1}` 초기 0):
    1. **청산 점검:** `in_sig[i] == 1`인 종목 중 `close[t, i] < min(low[t - exit_days .. t - 1, i])` (`exit_days = 10`)이면 `EXIT` 발행(`in_sig[i] = 0`, 당일 `exited_today[i] = True`로 동일일 재진입 금지).
    2. **조건부 돌파 진입 및 군집 제한:** 잔여 슬롯 `slots = min(MAX_DAILY_ENTRIES, K_MAX - sum(in_sig == 1))` (`MAX_DAILY_ENTRIES = 2`, `K_MAX = 6`). `slots > 0`이면 `in_sig[i] == 0`이고 `not exited_today[i]`이며 `ATR20[t, i] > 0`·유한, `vol_accel[t, i]` 유한 및 `>= vol_accel_min`, `ami_ratio[t, i]` 유한 및 `<= ami_ratio_max`, 그리고 `close[t, i] > max(high[t - breakout_days .. t - 1, i])` (`breakout_days = 20`)인 종목을 후보로 수집한다. 후보를 `(-((close[t, i] - chan_high[t, i]) / ATR20[t, i]), symbol_name)` 오름차순으로 정렬해 상위 `slots`개만 `ENTER` 발행(`in_sig[i] = 1`).
    3. 동일일 청산 후 재진입 금지로 `EXIT`와 `ENTER`가 최소 1일 이상 분리되어 `lag ∈ {1, 2}`에서 체결 순서가 교차하지 않는다. `ENTER`는 `t + lag < final`일 때만 예약하며, `t + lag >= final`인 `EXIT`는 `LAST_OPEN` 강제 청산에 흡수된다.
  - 격자: 축 A `vol_accel_min ∈ (1.10, 1.25, 1.50)` × 축 B `ami_ratio_max ∈ (0.70, 0.85, 1.00)`. 고정 `fast_window = 7`, `slow_window = 30`, `breakout_days = 20`, `exit_days = 10`, `atr_window = 20`, `k_max = 6`, `max_daily_entries = 2`. 행 우선 ID `I06-01`..`I06-09`, 내부 중심 `(1, 1) = (1.25, 0.85)`.

## 4. 체결, 비용 및 성과 집계

- **체결·시나리오:** 단일 정규화 자본 `1.0`. 신호 종가 `t`를 다음 UTC 일봉 시가 `t + lag`에 체결한다(`base`: 편도 `6bp`·`lag = 1`, `cost_2x`: 편도 `12bp`·`lag = 1`, `delay_1bar`: 편도 `6bp`·`lag = 2`). 실행 봉 시가는 가격 계산에만 사용하며 조건부 체결 판단에 쓰지 않는다. 비용은 차감식(`entry_fee = margin * fee`, `exit_fee = abs(qty) * exit_price * fee`)으로 계상하며, `NEWI-06`의 2배 비용에서도 실측 부호 펀딩(`signed`)은 유지한다.
- **공통 포지션·비례 축소·예외 규약:** `1x` 롱온리 증거금 구조(`notional = margin`, `qty = margin / entry_price`, 시가평가 `pos.value(p) = margin + qty * (p - entry_price)`). 동시 신규 진입의 목표 총증거금 합 `total_target`에 대해 가용 증거금 `available = max(0.0, cash / (1.0 + fee))`, 축소 배율 `scale = min(1.0, available / total_target)`(상향 확대 금지)를 적용하고, 레그 실투입 증거금 `margin <= 1e-12`이면 진입을 건너뛴다. 현금 부족으로 미체결된 종목에 후속 `EXIT`가 도착하면 무동작(거래 미기록)으로 처리한다. `NEWI-06`의 교차 증거금 펀딩 정산으로 `NAV > 0`인 동안 일시적 `cash < 0`을 허용한다.
- **`NEWI-05` 포트폴리오 회계 (현물 8종 일봉 롱온리, 펀딩 0):**
  - 공통 청산 회계(만기·손절·강제 청산 동일): `exit_fee = abs(qty) * open * fee`, `cash += pos.value(open) - exit_fee`, 완료 거래 `pnl = qty * (open - entry) - entry_fee - exit_fee`, 거래 수익률 `pnl / margin`.
  - 일봉 순서(`day = 0..final`, `final = 1954`): ① `day == final`이면 잔여 전량 강제 청산 후 최종 시가 `NAV = cash` 평가(`NAV <= 0`·비유한 시 `NAV_FAIL`) 후 종료 → ② `day == pos.expiry_day` 또는 `day == pos.stop_exit_day`인 포지션 청산(`exited_on_day` 기록) → ③ 청산 직후 시가 `NAV` 평가(`NAV <= 0`·비유한 시 `NAV_FAIL`) → ④ `sig_day = day - lag >= 0`이면 진입 후보 중 미보유·당일 미청산 종목을 우선순위 순으로 `min(2, 4 - len(positions))`개 선택해 레그당 목표 `nav / 4`를 공통 비례 축소 규칙으로 진입(`cash -= margin * (1 + fee)`) → ⑤ 일봉 종가 `NAV` 평가(`NAV <= 0`·비유한 시 `NAV_FAIL`) → ⑥ 보유 포지션 중 `stop_exit_day is None`이고 `close[day, idx] < pos.stop_level`이면 `pos.stop_exit_day = min(pos.expiry_day, day + lag)` 설정.
- **`NEWI-06` 포트폴리오 회계 (UM 15종 일봉 롱온리, 부호 8h 펀딩):**
  - 공통 청산 회계(채널 청산·강제 청산 동일): `exit_fee = abs(qty) * open * fee`, `cash += pos.value(open) - exit_fee`, 완료 거래 `pnl = qty * (open - entry) - pos.funding - entry_fee - exit_fee`, 거래 수익률 `pnl / margin`.
  - 일봉 순서(`day = 0..final`, `final = 1100`): ① 기존 포지션 `00:00Z` 펀딩 정산(`pay = qty * settle[day, 0, idx]`, `pos.funding += pay`, `cash -= pay`; `settle = 직전 1분 거래 종가 * last_funding_rate`) → ② `day == final`이면 잔여 전량 강제 청산 후 최종 시가 `NAV = cash` 평가(`NAV <= 0`·비유한 시 `NAV_FAIL`) 후 종료 → ③ `sig_day = day - lag >= 0`이면 예약 `EXIT` 중 실제 보유 종목만 청산 → ④ 청산 직후 시가 `NAV` 평가(`NAV <= 0`·비유한 시 `NAV_FAIL`) → ⑤ `sig_day >= 0`이면 예약 `ENTER` 중 미보유 종목에 레그당 목표 `nav / 6`을 공통 비례 축소 규칙으로 진입(`cash -= margin * (1 + fee)`) → ⑥ `08:00Z`·`16:00Z` 펀딩 정산(`pay = qty * sum(settle[day, 1:, idx])`, `pos.funding += pay`, `cash -= pay`) → ⑦ 일봉 종가 `NAV` 평가(`NAV <= 0`·비유한 시 `NAV_FAIL`).
- **지표·평탄도·벤치마크 (선례 `PREREG_I_CRYPTO_STAGE1`·`PREREG_I_CRYPTO_LANE_P_R2`와 동일 공식):**
  - 완료 거래 기준 `trades`, `pf = sum(pnl > 0) / (-sum(pnl < 0))` (손실합 0이면 `null`), `ev_bp = mean(pnl / margin) * 10_000` (`trades == 0`이면 `null`), `mdd` (`[1.0] + nav` 시계열 고점 대비 최대 하락률; `nav`는 완성 일봉 종가 NAV 및 최종 `LAST_OPEN` 시가 NAV만 포함), `net_return = final_nav - 1.0`.
  - `annual_returns[y] = NAV_end[y] / NAV_end[y - 1] - 1.0` (봉 `open_time` UTC 연도 기준, 첫 해 직전 기준 `1.0`; `NEWI-05`의 `2018`은 20일 워밍업 포함 `2018-07-01..2018-12-31` 부분연도, `NEWI-06`의 `2020`은 30일 워밍업 포함 `2020-11-01..2020-12-31` 부분연도, 최종연도 `2023`은 `LAST_OPEN` 청산 후 시가 NAV 포함). `positive_pnl_share[y] = max(0, NAV_end[y] - NAV_end[y - 1]) / sum_k max(0, NAV_end[k] - NAV_end[k - 1])` (분모 0이면 `null`). `top3_excl_ev_bp`·`top3_excl_pf`는 완료 거래가 1건 이상인 종목 중 `(-종목별 누적 순손익, symbol_name)` 순 상위 3종목을 제외한 잔여 거래의 `ev_bp`·`pf`(잔여 0건이면 `null`, 잔여 손실합 0이면 `pf = null`). 추가 집중도 진단으로 `max_bar_entries_observed`, `max_concurrent_observed`를 출력한다.
  - `2018_relative`: `NEWI-05`는 `annual_returns["2018"] - btc_spot_2018_partial` (`btc_spot_2018_partial` = `BTCUSDT` 현물 `2018-07-01T00:00Z` 시가 대비 `2018-12-31` 최종 종가 수익률; 2018 상반기 부재 및 20일 워밍업 현금 중첩 한계 명시, 약세장 G 판정 미사용), `NEWI-06`은 `null`(UM 2018 부재).
  - `2022_btc_relative`: `annual_returns["2022"]` − 해당 시장 BTC(`NEWI-05`: `BTCUSDT` 현물, `NEWI-06`: `BTCUSDT` UM)의 2022년 `01-01T00:00Z` 시가 대비 `12-31` 최종 종가 수익률.
  - 승자는 가족별 `base.net_return` 내림차순·ID 오름차순으로 보고하며, 가장자리 셀(`(x, y) != (1, 1)`) 또는 `base.net_return <= 0`은 승격 불가다. 평탄도는 격자상 최대 축 거리 1인 이웃 중 `base.net_return >= 0.5 * 셀의 base.net_return` 비율로 계산하며(셀 자체 `base.net_return <= 0` 또는 `NAV_FAIL`이면 `null`, 실패 이웃 분모 포함, 기준 `>= 0.7`), 가족별 시나리오×5대 지표(`trades, pf, ev_bp, mdd, net_return`)의 `n`, 중앙값, 선형 `q25`를 함께 출력한다.

## 5. 검증 및 분모 예약

- **합성 검증:** 미래 가격·거래량·펀딩 변조 시 접두 구간 신호·체결·NAV 불변성(인과성), `2023-12` 및 `2026-06` 파일 미개방과 `2023-11` 컷오프 이후 행 차단, 1분 `volume == 0` / `quote_volume == 0` 무체결 봉 허용·집계 및 음수/`NaN`/`inf` fail-closed, 일별 `quote_volume == 0` 발생 시 `NaN` 처리·0나눗셈 방지·신호 비활성화·기존 포지션 정상 청산, 현물 95% 커버리지/일 60분 및 UM 1분 연속성/8h 펀딩 QA fail-closed, `MANIFEST.csv` 크기·SHA·중복·누락·심볼릭 링크 차단, 경로 가드(`TRADING_DATA_DIR`·심볼릭 링크·상위 탐색 차단), `NEWI-05`(스윕 깊이·종가 복귀·거래대금 배수·스윕저점 손절·10일 만기·당일 재진입 차단·일 2/동시 4 캡) 및 `NEWI-06`(Amihud 비율·거래대금 가속·20일 돌파·10일 청산·일 2/동시 6 캡·서명 8h 펀딩·차감 수수료) 수기 회계 검산 및 E2E CLI `data_quality` 정확 집계를 합성 테스트로 검증한다. 이어 별도 독립 코드 리뷰를 거친다.
- **분모 예약 (`+18`):** 독립 사전검토 PASS 및 동결로 18설정(`NEWI-05` 9 + `NEWI-06` 9)을 분모에 `+18` 단일 예약하고 고정 문서 SHA-256을 `STATUS.md`(`scripts/board_note.sh`)에 기록한다. 실행 실패·`NAV_FAIL`·중단 여부와 무관하게 예약된 `+18`은 분모에서 차감하지 않으며, 3개 시나리오와 다중 종목은 셀의 공통 구성이므로 중복 산입하지 않는다. 본 레인(S)은 실제 TRAIN을 실행하지 않으며, 총괄이 스테이징 입력(`$TRADING_DATA_DIR/aws_sprint/s/raw`)으로 `i_crypto_lane_s.py`를 1회 실행해 `$TRADING_DATA_DIR/newi05_06_train_server_20261206.json`을 생성한 뒤 예약 `+18`과 11열 잠금 장부를 대사한다.

```prereg-json
{"profile":"plan_i_crypto_lane_s","cutoff_ms":1699286400000,"last_open_ms":1699228800000,"spot_symbols":["ADAUSDT","BNBUSDT","BTCUSDT","ETCUSDT","ETHUSDT","LTCUSDT","TRXUSDT","XRPUSDT"],"um_symbols":["AAVEUSDT","ADAUSDT","ATOMUSDT","AVAXUSDT","BCHUSDT","BNBUSDT","BTCUSDT","CRVUSDT","DOGEUSDT","DOTUSDT","ETCUSDT","ETHUSDT","LINKUSDT","RUNEUSDT","UNIUSDT"],"newi05_start_month":"2018-07","newi05_sweep_atr":[0.25,0.5,1.0],"newi05_vol_mult":[1.5,2.0,2.5],"newi05_swing_days":20,"newi05_atr_days":14,"newi05_vol_window":20,"newi05_hold_days":10,"newi05_max_concurrent":4,"newi05_max_daily_entries":2,"newi06_start_month":"2020-11","newi06_vol_accel_min":[1.1,1.25,1.5],"newi06_ami_ratio_max":[0.7,0.85,1.0],"newi06_fast_window":7,"newi06_slow_window":30,"newi06_breakout_days":20,"newi06_exit_days":10,"newi06_atr_window":20,"newi06_k_max":6,"newi06_max_daily_entries":2,"zero_volume_policy":"1m_zero_sum_daily_zero_nan_no_ffill","settings":18,"entry_bp":6,"exit_bp":6,"cost_multiplier":2,"delay_bars":1,"funding_newi05":"none","funding_newi06":"signed","scope":"TRAIN_ONLY_NOT_G"}
```
