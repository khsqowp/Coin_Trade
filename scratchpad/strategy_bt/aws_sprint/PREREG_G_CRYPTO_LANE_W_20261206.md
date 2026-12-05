# PREREG — PLAN_G 레인 W 코인 신규 2가족 (`NEWG-CR-03` · `NEWG-CR-09`) — 2026-12-06

> 고정 2026-12-06T01:07:00+09:00. 독립 사전검토 PASS(검토본 SHA-256 `d2b1a7554408db6831f493ec1b904733331f6497248465271def86e59ee53608`, 서브에이전트 `1bcfea99`, BLOCKER 0·MINOR 4 전부 반영). `PLAN_G_NEW_FAMILIES_20261205.md` 코인 신규 2가족(`NEWG-CR-03` 9설정 + `NEWG-CR-09` 9설정 = `18`설정, 분모 `+18` 단일 예약). `TRAIN_ONLY_NOT_G`. 공식 `codex3` 미승인. 홀드아웃(`>= 2026-06-01`) 및 TEST(`>= 2023-11-06T16:00:00Z`) 열람·실행 0건. 동결 이후 본 문서 및 신호·QA 규약 수정 금지.

## 1. 가설, 선정 근거 및 비중복 출처

- **선정 근거 (`PLAN_G_NEW_FAMILIES_20261205.md` 코인 12종 `NEWG-CR-01`~`12` 전수 평가):**
  - **홀드아웃 혼합 단일 파일 제외 (`NEWG-CR-01·02·06·07`):** `external/crypto/misc/`의 단일 JSON/CSV(`deribit_dvol_*`, `deribit_funding_*`, `defillama_*`, `coinmetrics_community_*`, 2026-11-20 수집본)는 TEST 및 봉인 홀드아웃(`>= 2026-06-01`) 행이 한 파일에 혼합되어 물리 분리 없이 직접 스테이징할 수 없다(선례 레인 P와 동일 기준).
  - **표본·이력 부족 제외 (`NEWG-CR-12`, `NEWG-CR-05`):** `NEWG-CR-12`(`um_bookDepth`)는 `2023-01` 시작(TRAIN 약 10개월, 2022 약세장 부재)으로 탐색 전용이며, `NEWG-CR-05`(`um_metrics`)는 알트 이력이 `2021-12` 시작(24개월)으로 37개월 월별 패널보다 짧고 직전 레인 P2(`NEWI-03`)가 동일 `um_metrics` OI 축을 검증 중이다.
  - **타 레인·기각 가족 인접성·신호 희소 제외 (`NEWG-CR-10·11·08·04`):** `NEWG-CR-10`은 기각된 `#106 CR-BASIS-XS-V1`과 사후 상관 우려가 명시돼 있고, `NEWG-CR-11`(현물 8종 변동성 타겟 모멘텀)은 레인 M `#271 NEWI-38`(현물 8종 추세) 및 레인 V `NEWI-39`(TSMOM)와 인접하며, `NEWG-CR-08`(패닉 공조 조건부 반전)은 희소 발동(거래수 < 60) 위험이 크다. `NEWG-CR-04`(잔차 모멘텀)보다 입력·메커니즘 직교성이 더 높은 미탐색 2축을 우선 채택한다.
  - **최종 선정 2가족 (월별 Parquet 물리 격리 · 37개월 `2020-11`~`2023-11` · 상호 완전 직교):**
    1. **`NEWG-CR-03` (`CR-PERPSPOT-VOLSHARE` — 선·현물 거래대금 비중 변화 횡단면 달러중립):** 동일 1분 타임스탬프 매칭 구간에서 무기한 선물 대 현물 거래대금 로그비율 `ln(um_quote_vol / spot_quote_vol)`의 단기(3일) 대 중기(`long_win`일) 변화로, 현물 거래대금 비중이 상승(실수요 유입)한 상위 3종목 롱 · 선물 거래대금 비중이 급등(투기 과열)한 하위 3종목 숏으로 달러중립 배분한다.
    2. **`NEWG-CR-09` (`CR-INTRADAY-SKEW-VOLOFVOL` — 1분봉 고빈도 실현 왜도 × 상하방 반분산 비대칭 횡단면 달러중립):** `um_klines_1m` 1분봉 일내 로그수익률(1,439개/일)에서 직접 산출한 일별 실현 왜도(`rskew`)와 부호 반분산 비대칭(`(RS+ - RS-) / RV`)의 롤링 평균을 결합해, 안정·저왜도 상위 3종목 롱 · 복권형 급등(고왜도·상방 점프 편중) 하위 3종목 숏으로 달러중립 배분한다.
- **비중복 확인 (`docs/research/registry.jsonl` 275건 · 레인 F/M/N/P/Q/R/S/T/U/V):**
  - 레지스트리 275건 중 `NEWG-CR-*`, 선·현물 거래대금 비중 변화(`#106`은 가격 베이시스, `#264`는 테이커 매수−매도 불균형), 코인 1분봉 실현 왜도·반분산 비대칭(`#44/#46`은 미국 개별주 일봉 63일 왜도) 모두 **0건**이다.
  - 병행 레인 R(`NEWI-37R` 돌파 격자 확장), S(`NEWI-05` 스윙 스윕, `NEWI-06` Amihud 비유동성 추세), V(`NEWI-39` 다중시장 TSMOM, `NEWI-40` 변동성 수축 돌파), T/U(미국 ETF·거시)와 입력·메커니즘이 0건 겹친다. 오더블록·SMC·펀딩비 차익거래를 0건 사용한다.
  - 두 가족 자체도 입력이 상호 직교한다(`NEWG-CR-03`은 `quote_volume` 비중만 사용, `NEWG-CR-09`는 1분봉 종가 3차 적률·반분산만 사용).
- **사전 실측 데이터 품질 QA (TRAIN 경계 `< 2023-11-06T00:01:00Z` 구조 점검 전용, 가격·수익률·TEST·홀드아웃 미열람):**
  - `trading_data/external/crypto/binance/`에서 `2020-11`~`2023-11`(37개월) 전 파일이 존재하는 21종을 점검한 결과, `FILUSDT·LTCUSDT·NEARUSDT·SOLUSDT·TRXUSDT·XRPUSDT` 6종은 `um_klines_1m` 1분 연속성 실패(`bad_cont=2`, 최소 월 커버리지 `0.8929`)가 확인되었고 `SOLUSDT`는 `um_fundingRate` 8시간 주기 위반(`101`행)도 확인되어 제외한다.
  - 나머지 표준 15종(`UM_SYMBOLS`, 레인 M/P 동일 코호트)은 37개월 전 파일(`555 × 3 = 1,665`파일)에서 다음이 확인되었다:
    - `um_klines_1m`: 1분 연속성 위반 `0`, OHLC 위반 `0`, `quote_volume` `NaN`/`< 0` `0`행, 분 단위 `quote_volume == 0` `9,048`행(`< LAST_OPEN`), 일별 매칭 `um_qv <= 0` `0`일, 일내 1분 종가 로그수익률 `RV <= 0` `0`일.
    - `spot_klines_1m`: 분 경계 정렬·단조·OHLC 위반 `0`, 월 커버리지 최소치 정식월 `0.989954`(기준 `>= 0.90`) · 절단 최종월 `1.000000`(기준 `>= 0.75`), `quote_volume` `NaN`/`< 0` `0`행, 분 단위 `quote_volume == 0` `429,627`행, 일별 `um ∩ spot` 매칭 분봉 최소 `1,156/1,440`(기준 `>= 720`), 일별 매칭 `spot_qv <= 0` `0`일.
    - `um_fundingRate`: 15종 전수 `3,301`행(`START` 00:00Z + `(START, LAST_OPEN]` 8시간 격자 `3,300`건 정확 일치), `funding_interval_hours != 8` `0`건, 오차 `0~1000ms` 위반 `0`건, 비유한·`|rate| >= 1` `0`건.
- **지위 한계:** 두 가족 모두 현재 상장 15종 생존자 코호트 기반이며 2018년 UM 이력이 부재하고, 본 실행은 무작위·순환 귀무, 전역 다중검정 보정, `codex3` 독립 재현을 포함하지 않는다. 지위는 **`TRAIN_ONLY_NOT_G`**로 고정하며 G 승격·TEST·홀드아웃 개봉을 판정하지 않는다.

## 2. 입력, 하드 컷오프 및 사전 데이터 처리 규약

- **공통 TRAIN 마감:** `TRAIN_CUTOFF = 2023-11-06T16:00:00Z` (`1699286400000` ms). 신호·일별 NAV 평가용 완성 UTC 일봉은 `2020-11-01`~`2023-11-05` (`1,100`일, `START = 1604188800000` ms ~ `< LAST_OPEN`). `LAST_OPEN = 2023-11-06T00:00:00Z` (`1699228800000` ms)는 잔여 포지션 강제 청산의 마지막 시가이며, 이후 신규 진입·평가·펀딩은 금지한다.
- **스테이징 입력 전용 (총 1,665개 월별 Parquet + `MANIFEST.csv`, 심볼릭 링크 금지):**
  - `--data-root`는 `$TRADING_DATA_DIR/aws_sprint/w/raw` 형식의 정규 디렉터리이며 내부에 `MANIFEST.csv`(`key,size_bytes,sha256`, 키 접두사 `raw/`)를 포함해야 한다. 실행 전 대상 1,665개 전 파일의 정규 파일 여부·바이트 수·SHA-256을 대조하고 불일치·중복·누락 시 즉시 중단한다. `2023-12` 이후 및 `>= 2026-06-01` 홀드아웃 파일은 스테이징하지 않으며 열거·열람하지 않는다.
- **공통 15종 유니버스 (`UM_SYMBOLS`, 알파벳 오름차순):** `AAVEUSDT, ADAUSDT, ATOMUSDT, AVAXUSDT, BCHUSDT, BNBUSDT, BTCUSDT, CRVUSDT, DOGEUSDT, DOTUSDT, ETCUSDT, ETHUSDT, LINKUSDT, RUNEUSDT, UNIUSDT`.
- **입력별 적재·QA·0값/결측 처리 규칙 (사전 고정, 동결 후 수정 금지):**
  1. `crypto/binance/um_klines_1m/<SYM>/<YYYY-MM>.parquet` (`555`파일, `2020-11`~`2023-11`):
     - 열 `open_time, open, high, low, close, quote_volume`만 읽고 Parquet 필터 `open_time >= start`, `open_time < stop` (`stop = min(end, LAST_OPEN + 60_000, TRAIN_CUTOFF)`)으로 행을 봉쇄한다.
     - 정수 ms `open_time`, `[start, stop)` 1분 정확 연속(`np.arange(start, stop, 60_000)` 일치), 유한 양수 OHLC(`low > 0`, `low <= min(open, close)`, `high >= max(open, close)`), 숫자형·유한·비음수 `quote_volume >= 0`을 강제한다(`NaN`/`inf`/`< 0` 즉시 fail-closed 중단). 분 단위 `quote_volume == 0`은 정상 무체결 분봉으로 `0.0` 그대로 유지하고 `< LAST_OPEN` 구간 총 건수를 `data_quality.um_zero_qv_minutes`에 기록한다.
     - 완성 일봉(`open_time < LAST_OPEN`)은 각 UTC 일의 1,440분봉 `(첫 open, 최고 high, 최저 low, 마지막 close)`으로 집계하고 최종 시가는 `open_time == LAST_OPEN` 단일 분봉의 `open`으로 취한다.
  2. `crypto/binance/spot_klines_1m/<SYM>/<YYYY-MM>.parquet` (`555`파일, `2020-11`~`2023-11`, `NEWG-CR-03` 신호 전용):
     - 열 `open_time, quote_volume`만 읽고 Parquet 필터 `open_time >= start`, `open_time < stop` (`stop = min(end, LAST_OPEN, TRAIN_CUTOFF)`)으로 행을 봉쇄한다(완성 일봉 신호 전용이므로 `LAST_OPEN` 분봉 미요구).
     - 정수 ms `open_time`, `[start, stop)` 범위, `open_time % 60_000 == 0`, 엄격 단조 증가(`np.diff(idx) > 0`), 월별 행 비율(`행수 / ((stop - start) // 60_000)`) 정식월 `>= 0.90` · 절단 최종월(`stop < end`) `>= 0.75`, 숫자형·유한·비음수 `quote_volume >= 0`을 강제하며 위반 시 즉시 fail-closed 중단한다. 분 단위 `quote_volume == 0`은 `0.0` 그대로 유지하고 총 건수를 `data_quality.spot_zero_qv_minutes`에 기록한다.
  3. **`NEWG-CR-03` 일별 선·현물 거래대금 비중 (`log_volshare[d, i]`) 결측·0값 규약:**
     - 각 종목 `i`·완성 UTC 일 `d`에서 `um_klines_1m`과 `spot_klines_1m`의 **정확한 1분 `open_time` 교집합(`um ∩ spot`)** 분봉만 결합한다(현물 점검 중단 시 선물만 집계되는 왜곡 차단; 전방채움·보간 금지).
     - 매칭 분봉 수 `n_match[d, i] >= 720`(하루 1,440분의 50%)이고 매칭 합산 `um_qv[d, i] > 0` 및 `spot_qv[d, i] > 0`일 때만 `log_volshare[d, i] = ln(um_qv[d, i] / spot_qv[d, i])`를 산출한다.
     - 위 조건 중 하나라도 미달(`n_match < 720` 또는 `um_qv <= 0` 또는 `spot_qv <= 0`)이면 `log_volshare[d, i] = NaN` 처리(전방채움·0 대입 금지)하고 해당 `(day, symbol)` 셀 수를 `data_quality.volshare_invalid_days`에 기록한다.
  4. **`NEWG-CR-09` 일별 1분봉 실현 왜도·반분산 비대칭 (`rskew[d, i]`, `rs_asym[d, i]`) 0값 규약:**
     - 각 종목 `i`·완성 UTC 일 `d`의 연속 1,440분 `um_klines_1m` 종가 `c_0..c_1439`에서 일내 1분 로그수익률 `M = 1439`개 `r[m] = ln(c[m] / c[m - 1])` (`m = 1..1439`)을 계산한다(전일 경계 비의존).
     - `RV = sum(r^2)`, `RS_pos = sum(r^2 * 1[r > 0])`, `RS_neg = sum(r^2 * 1[r < 0])`.
     - `RV > 0`이고 유한하며 산출된 `rskew = sqrt(M) * sum(r^3) / (RV ** 1.5)`, `rs_asym = (RS_pos - RS_neg) / RV`가 모두 유한할 때만 값을 사용한다.
     - `RV <= 0`이거나 `RV`·`rskew`·`rs_asym` 중 하나라도 비유한(하루 종일 가격 불변 또는 `RV ** 1.5` 언더플로 포함)이면 `rskew = NaN`, `rs_asym = NaN` 처리(전방채움·0 대입 금지)하고 해당 `(day, symbol)` 셀 수를 `data_quality.rskew_zero_rv_days`에 기록한다.
  5. `crypto/binance/um_fundingRate/<SYM>/<YYYY-MM>.parquet` (`555`파일, `2020-11`~`2023-11`):
     - 열 `calc_time, funding_interval_hours, last_funding_rate`만 읽고 Parquet 필터 `calc_time >= start`, `calc_time < min(end, LAST_OPEN + 1001, TRAIN_CUTOFF)`로 봉쇄한다. 정수 ms, 분 내림 오차 `0~1000ms`, 분 내림 시각 엄격 단조 증가, `funding_interval_hours == 8`, 유한 `|rate| < 1`, `(START, LAST_OPEN]` 8시간 UTC 격자(00/08/16시) 전수 일치, 직전 1분 `um_klines_1m` 거래 종가(마크 대용치) 존재를 강제한다. 시작 `START`의 `00:00Z`는 보유 0이므로 정산에서 제외한다. QA 실패 시 즉시 fail-closed 중단한다. 부호 펀딩 `signed`를 적용한다.

## 3. 신호, 리밸런싱 규칙 및 3×3 격자

- **공통 리밸런싱 일정 및 결측 처리:**
  - 공통 워밍업 `WARMUP = 60`: 완성 일봉 인덱스 `t ∈ {0..1099}` 중 `t >= 60` (`2020-12-31` UTC 마감부터; `lag = 1` 최초 체결 `2021-01-01T00:00Z`)이며 `(t - 60) % rebal_days == 0`인 날을 예정 리밸런싱 신호일로 고정한다. 전 셀 `rebal_days ∈ (3, 7, 14)`이므로 `rebal_days > max(lag) = 2`가 구조적으로 보장되어 연속 신호 간 체결 순서 역전이 불가능하다.
  - 고정 포트폴리오 폭 `k = 3` (롱 3종목 + 숏 3종목 = 최대 6슬롯, 달러중립).
  - 예정 신호일 `t`에 적격 종목 집합 `eligible = [i for i in 0..14 if score[t, i] 유한]`을 구한다.
    - `len(eligible) >= 2 * k` (`>= 6`)이면 `order = sorted(eligible, key=lambda i: (-score[t, i], UM_SYMBOLS[i]))`로 정렬해 상위 `k=3`개(`order[:3]`)에 목표 `+1`, 하위 `k=3`개(`order[-3:]`)에 목표 `-1`, 나머지 모든 종목(비적격 `NaN` 종목 포함)에 목표 `0`을 부여하고 `is_rebal[t] = True`로 표시한다.
    - `len(eligible) < 2 * k` (`< 6`)이면 `is_rebal[t] = False` (`SIG_SKIP`: 기존 보유 포지션을 변동 없이 유지).
  - 신호일 `t`의 목표는 `day = t + lag` 시가에 실행되며, `t + lag >= final` (`final = 1100`, `LAST_OPEN`)이면 신규 진입 없이 `LAST_OPEN` 강제 청산에 흡수된다.
- **`NEWG-CR-03` (`CR-PERPSPOT-VOLSHARE`, 3×3 = 9설정, ID `G03-01`~`G03-09`):**
  - 고정 단기창 `short_win = 3`, 축 A 장기 기준창 `long_win ∈ (14, 28, 56)`, 축 B 리밸런싱 주기 `rebal_days ∈ (3, 7, 14)`. 행 우선 ID `G03-01`..`G03-09`, 내부 중심 `(1, 1) = (28, 7)`.
  - 예정 신호일 `t`에 각 종목 `i`의 창 `w = log_volshare[t - long_win + 1 .. t, i]`(길이 `long_win`) 전 원소가 유한하면 `score[t, i] = mean(w) - mean(w[-3:])` (즉 `-(mean_3 - mean_long)`: 현물 거래대금 비중 증가 시 양수→롱, 선물 투기 비중 급등 시 음수→숏), 하나라도 `NaN`이면 `score[t, i] = NaN`으로 둔다.
- **`NEWG-CR-09` (`CR-INTRADAY-SKEW-VOLOFVOL`, 3×3 = 9설정, ID `G09-01`~`G09-09`):**
  - 축 A 롤링 창 `lookback_days ∈ (7, 14, 28)`, 축 B 리밸런싱 주기 `rebal_days ∈ (3, 7, 14)`. 행 우선 ID `G09-01`..`G09-09`, 내부 중심 `(1, 1) = (14, 7)`.
  - 예정 신호일 `t`에 각 종목 `i`의 창 `[t - lookback_days + 1 .. t]` 내 `rskew` 및 `rs_asym` 전 원소가 유한하면 `mean_rskew[i] = mean(rskew[t - lookback_days + 1 .. t, i])`, `mean_asym[i] = mean(rs_asym[t - lookback_days + 1 .. t, i])`를 산출하고 하나라도 `NaN`이면 비적격 처리한다.
  - 적격 종목 집합 `eligible` 내부에서만 오름차순 평균순위(`rank_avg`, `method="average"`, 값이 클수록 높은 순위)로 `score[t, i] = rank_avg(-mean_rskew)[i] + rank_avg(-mean_asym)[i]`를 계산한다(저왜도·저상방점프 종목이 높은 점수→롱, 복권형 고왜도·고상방점프 종목이 낮은 점수→숏).

## 4. 체결, 비용, 포트폴리오 회계 및 성과 집계

- **체결·시나리오:** 단일 정규화 자본 `1.0`. 신호 종가 `t`를 다음 일봉 시가 `t + lag`에 UM 선물로 체결한다(`base`: 편도 `6bp`·`lag = 1`, `cost_2x`: 편도 `12bp`·`lag = 1`, `delay_1bar`: 편도 `6bp`·`lag = 2`). 비용은 차감식(`entry_fee = margin * fee`, `exit_fee = abs(qty) * exit_open * fee`)이며 전 시나리오에서 실측 부호 펀딩(`signed`)을 적용한다.
- **일봉 포트폴리오 회계 (`day = 0..final`, `final = 1100`, 선례 `i_crypto_stage1.py` `simulate_newi04` 동일 구조):**
  - 공통 정의: `settle[day, step, idx] = 직전 1분 um_klines_1m 거래 종가 * last_funding_rate`, `pos.value(p) = pos.margin + pos.qty * (p - pos.entry_open)` (펀딩은 정산 시점에 이미 `cash`에서 가감되므로 `pos.value`에서 중복 차감하지 않는다).
  1. `00:00Z` 펀딩 정산: 보유 포지션별 `pay = pos.qty * settle[day, 0, idx]`, `pos.funding += pay`, `cash -= pay` (양의 펀딩률에서 롱 지불·숏 수취).
  2. `day == final`이면 잔여 전량 `opening[idx]` 강제 청산(종목 인덱스 오름차순, `cash += pos.value(exit_open) - exit_fee`) 후 최종 시가 `NAV = cash` 기록(`NAV <= 0`·비유한 시 `NAV_FAIL`)하고 종료.
  3. `sig_day = day - lag >= 0`이고 `is_rebal[sig_day]`이면 보유 종목 중 `sign(pos.qty) != target[sig_day, idx]`인 레그를 `opening[idx]`에 청산(`cash += pos.value(exit_open) - exit_fee`; 방향 유지 레그는 불필요한 회전 없이 보유 지속, 방향 반전 레그는 청산 후 5단계에서 신규 진입). 완료 거래 순손익 `pnl = qty * (exit_open - entry_open) - pos.funding - entry_fee - exit_fee`, 거래 수익률 `pnl / pos.margin`.
  4. 청산 직후 시가 `NAV = cash + sum(pos.value(opening[idx]))` 점검(`NAV <= 0`·비유한 시 `NAV_FAIL` 즉시 종료).
  5. `rebal_now`이면 `target[sig_day, idx] != 0`이면서 미보유인 신규 진입 후보 목록에 레그당 목표 증거금 `target_margin = nav / (2 * k)` (`nav / 6`)를 배정한다. 공통 비례 축소 `available = max(0.0, cash / (1.0 + fee))`, `scale = min(1.0, available / (len(entries) * target_margin))`을 적용해 `margin = target_margin * scale`이 `> 1e-12`일 때만 `qty = direction * margin / opening[idx]`, `entry_fee = margin * fee`, `cash -= margin * (1.0 + fee)`로 진입한다. (교차 증거금 펀딩 정산으로 `NAV > 0`인 동안 일시적 `cash < 0`을 허용한다.)
  6. `08:00Z`·`16:00Z` 펀딩 정산: 보유 포지션별 `pay = pos.qty * (settle[day, 1, idx] + settle[day, 2, idx])`, `pos.funding += pay`, `cash -= pay`.
  7. 일봉 종가 `NAV` 평가 및 기록(`NAV <= 0`·비유한 시 `NAV_FAIL` 즉시 종료).
- **지표·평탄도·벤치마크:**
  - 완료 거래 기준 `trades`, `pf = sum(pnl > 0) / (-sum(pnl < 0))` (손실합 0이면 `null`), `ev_bp = mean(pnl / margin) * 10_000` (`trades == 0`이면 `null`), `mdd`(`[1.0] + nav` 고점 대비 최대 하락률; `nav` 시계열은 7단계 완성 일봉 종가 `NAV`와 2단계 최종 `LAST_OPEN` 시가 `NAV`만 포함하며 4단계 장중 시가 점검값은 제외), `net_return = final_nav - 1.0`.
  - 보조 진단 필드: `total_funding_paid` (`status == "OK"` 시 완료 거래 기준 `sum(pos.funding)`, 거래 0건이면 `0.0`; `status == "NAV_FAIL"` 시 `null`), `max_concurrent_observed` (각 일봉 5단계 진입 직후 활성 포지션 수 `len(positions)`의 최대값, 초기 0, `NAV_FAIL` 시 실패 직전까지 관측된 최대값), `sig_skip_days` (신호 생성 단계에서 예정 신호일 `t ∈ {60..1099}`, `(t - 60) % rebal_days == 0` 중 `len(eligible) < 6`인 일수, 시나리오 공통 및 `NAV_FAIL` 시에도 보고).
  - 연도·집중도·벤치마크(선례 `i_crypto_stage1.py`·`i_crypto_lane_p_r2.py` `score()` 동일 공식): `annual_nav[y]`는 각 UTC 연도 `y`의 마지막 `nav` (`2020`은 60일 워밍업 `1.0`, `2023`은 `LAST_OPEN` 강제 청산 시가 `NAV` 포함), `prev_nav[y]`는 직전 연도 `annual_nav`(첫 연도 `1.0`), `annual_returns[y] = annual_nav[y] / prev_nav[y] - 1.0`; `gains[y] = max(0.0, annual_nav[y] - prev_nav[y])`, `positive_pnl_share[y] = gains[y] / sum(gains)`(`sum(gains) == 0`이면 `null`); `top3_excl_ev_bp`·`top3_excl_pf`는 완료 거래를 종목별 누적 `pnl` 내림차순(동률 시 종목명 오름차순)으로 정렬해 상위 3종목 거래를 제외한 잔여 거래의 `ev_bp`·`pf`(잔여 0건이면 `null`, 잔여 손실합 0이면 `top3_excl_pf = null`); `2018_relative = null`(UM 2018 부재), `2022_btc_relative = annual_returns["2022"] - btc_um_2022_return` (`BTCUSDT` UM `2022-01-01T00:00Z` 시가 대비 `2022-12-31` 최종 종가 수익률).
  - 가족별 승자는 `base.net_return` 내림차순·ID 오름차순으로 보고하며, 가장자리 셀(`(x, y) != (1, 1)`) 또는 `base.net_return <= 0`은 승격 불가다. 평탄도는 격자상 최대 축 거리 1인 이웃 중 `base.net_return >= 0.5 * 셀의 base.net_return` 비율로 계산하며(셀 자체 `base.net_return <= 0` 또는 `NAV_FAIL`이면 `null`, 실패 이웃 분모 포함, 기준 `>= 0.7`), 가족별 시나리오×5대 지표(`trades, pf, ev_bp, mdd, net_return`)의 `n`, 중앙값, 선형 `q25`를 함께 출력한다.
  - 출력 JSON의 `data_quality`에 `um_zero_qv_minutes`, `spot_zero_qv_minutes`, `volshare_invalid_days`, `volshare_min_matched_minutes`(전체 `15 × 1,100 = 16,500`개 `(day, symbol)` 셀 — 현물 0건 일 포함 — 에 대한 `min(n_match[d, i])`), `rskew_zero_rv_days`를 반드시 집계 기록한다.

## 5. 검증 및 분모 예약

- **합성 검증:** 독립 코드리뷰 전 다음 합성 단위·통합 테스트를 전부 통과해야 한다:
  1. **인과성(prefix invariance):** 컷오프 이후·미래 일자의 `um_klines_1m` 가격/`quote_volume`, `spot_klines_1m` `quote_volume`, `um_fundingRate`를 변조해도 접두 구간 신호·체결·NAV가 비트 단위로 불변.
  2. **0값/결측 처리:** 분 단위 `quote_volume == 0` 허용 및 집계, 일별 매칭 `< 720`분 또는 합산 `um_qv == 0`/`spot_qv == 0` 시 `log_volshare = NaN`(전방채움 금지) 및 해당 종목 제외, 일내 `RV == 0`(가격 불변일) 시 `rskew/rs_asym = NaN`(전방채움 금지) 및 해당 종목 제외, 적격 종목 `< 6`일 시 `SIG_SKIP`(기존 보유 유지).
  3. **fail-closed QA:** `quote_volume` `NaN`/`inf`/`< 0`, `um_klines_1m` 분봉 누락·OHLC 위반, `spot_klines_1m` 비정렬·역전·월 커버리지 미달(`< 0.90` 정식월 / `< 0.75` 절단월), `um_fundingRate` 격자/주기 오류, `MANIFEST.csv` 크기·SHA 불일치·중복·누락, `TRADING_DATA_DIR` 오염·외부 경로·심볼릭 링크·기존 출력 덮어쓰기 차단, `2023-12`/`2026-06` 파일 미개방.
  4. **수기 회계 검산:** `NEWG-CR-03` 및 `NEWG-CR-09`의 정확한 점수·순위·동점 타이브레이크·차감식 수수료(6bp/12bp)·부호 펀딩 정산·`lag=1`/`lag=2` 체결·방향 반전 청산/재진입·비례 축소·`LAST_OPEN` 강제 청산·`NAV_FAIL`·평탄도 수기 검산 일치.
- **분모 예약 (`+18` 단일 예약):** 독립 사전검토 PASS 후 본 문서를 동결하는 시점에 18설정(`NEWG-CR-03` 9 + `NEWG-CR-09` 9)을 전역 분모에 `+18` 단일 예약한다(기준선: `STATUS.md` 402행 기준 잠정 `6,370`, 병행 레인 R/S/T/U/V 예약 및 `codex3` 역사 중복 대사 미반영). 실행 실패·`NAV_FAIL`·중단 여부와 무관하게 `+18`은 분모에서 차감하지 않으며, 3개 시나리오와 15종목은 셀의 공통 구성이므로 중복 계상하지 않는다. 본 레인(W)은 실제 TRAIN을 실행하지 않으며, 총괄이 서버의 스테이징 입력(`$TRADING_DATA_DIR/aws_sprint/w/raw`)으로 `lane_w_crypto.py`를 1회 실행해 `$TRADING_DATA_DIR/lane_w_newg03_09_train_server_20261206.json`을 생성한 뒤 예약 `+18`과 11열 잠금 장부를 대사한다.

```prereg-json
{"profile":"plan_g_crypto_lane_w","cutoff_ms":1699286400000,"last_open_ms":1699228800000,"start_month":"2020-11","end_month":"2023-11","um_symbols":["AAVEUSDT","ADAUSDT","ATOMUSDT","AVAXUSDT","BCHUSDT","BNBUSDT","BTCUSDT","CRVUSDT","DOGEUSDT","DOTUSDT","ETCUSDT","ETHUSDT","LINKUSDT","RUNEUSDT","UNIUSDT"],"warmup_days":60,"k_per_side":3,"newg03_short_win":3,"newg03_long_wins":[14,28,56],"newg03_rebal_days":[3,7,14],"newg03_min_matched_mins":720,"newg09_lookbacks":[7,14,28],"newg09_rebal_days":[3,7,14],"spot_min_month_ratio_full":0.9,"spot_min_month_ratio_trunc":0.75,"zero_qv_policy":"keep_zero_min_nan_invalid_day_no_ffill","zero_rv_policy":"nan_day_no_ffill","settings":18,"entry_bp":6,"exit_bp":6,"cost_multiplier":2,"delay_bars":1,"funding":"signed","scope":"TRAIN_ONLY_NOT_G"}
```
