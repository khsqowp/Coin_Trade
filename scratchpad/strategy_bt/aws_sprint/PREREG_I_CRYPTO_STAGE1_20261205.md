# PREREG — PLAN_I 1단계 코인 Tier 1 (`NEWI-04` · `NEWI-38`) — 2026-12-05

> 고정 2026-12-05T05:04:00+00:00. 독립 사전검토 PASS(검토본 SHA-256 `b32fdf602ed80c28ea7d9e04ead769f27185bc26c13a3f72a68b2df1a92e157f`, 서브에이전트 `eb31f3e4`). 분모 +18 예약(`NEWI-04` 9 + `NEWI-38` 9). `TRAIN_ONLY_NOT_G`. 공식 `codex3` 미승인.

## 1. 가설과 비중복 출처

- **`NEWI-04` (변동성조정 횡단면 모멘텀 × 저하방베타 + 히스테리시스 버퍼):** `COINB-C2/C3`(#163/#164)가 단일 팩터 회전 비용으로 PF 1.21~1.23에 머문 실패를 해결하기 위해, 변동성조정 모멘텀 순위와 저하방 BTC 베타 순위를 직교 합산하고 진입 `K_in` / 유지 `K_out` 히스테리시스 밴드로 주간 회전율을 낮춰 USDⓈ-M 15종목 달러중립 롱숏을 검증한다.
- **`NEWI-38` (3·5·7일봉 초저회전 장기 현물 채널 돌파 + ATR 추적손절):** 고빈도(1m~4h) 규칙의 왕복 비용 잠식(T1)을 제거하기 위해 2018-07 이후 8종 현물을 3·5·7일봉으로 리샘플링하고, 10봉 고가 돌파 진입과 14봉 ATR 기반 종가 추적손절(롱온리·무펀딩)을 검증한다.
- **비중복 확인(`docs/research/registry.jsonl` 266건 · 레인 F · 레인 G · 레인 L):**
  - 레인 L(미국 ETF)과 시장·입력이 0건 겹친다. 오더블록·SMC·BOS(HOLD)와 펀딩비 차익거래(영구 제외)를 0건 사용한다.
  - `NEWI-04`는 `#163 COINB-C2`(단일 모멘텀, 무버퍼), `#164 COINB-C3`(단일 저변동, 무버퍼), `NEWG-CR-04`(OLS 잔차)와 달리 하방 BTC 베타 직교 축과 히스테리시스 유지 밴드를 결합한다(사후 `#163/#164`와 일별 수익률 상관 `|ρ| >= 0.5` 시 동일 군집 1건으로 제한).
  - `NEWI-38`은 `#76/#265 F-76`(2종 UM 일봉 Donchian 63/70/77 + BTC SMA200 + 25일 고정 보유) 및 `NEWG-CR-11`(일봉 상관보정 연속배분)과 달리 8종 현물 3·5·7일봉 돌파와 ATR 종가 추적손절을 사용한다.
- **지위 한계:** 두 가족 모두 현재 생존자 코호트 기반이며(`NEWI-04`는 2018 UM 부재, `NEWI-38`은 2018 상반기 미포함 및 워밍업 현금 구간 중첩), 본 실행은 무작위·순환 귀무, 전역 다중검정 보정, `codex3` 독립 재현을 포함하지 않는다. 따라서 이 실행의 지위는 `TRAIN_ONLY_NOT_G`로 고정하며 G 승격·TEST·최종 홀드아웃 개봉을 판정하지 않는다.

## 2. 입력과 하드 컷오프 경계

- **공통 TRAIN 마감:** `2023-11-06T16:00:00Z` (`1699286400000` ms, 기존 CR·F 사전등록 경계). 완성 UTC 일봉 신호·NAV는 `2023-11-05`까지 사용한다. `LAST_OPEN = 2023-11-06T00:00:00Z` (`1699228800000` ms)는 잔여 포지션 강제 청산의 마지막 시가이며, 이후 신규 진입·평가·펀딩은 금지한다.
- **S3 `raw/` 기적재 파일 전용:** 로컬 `--data-root`는 S3 `raw/` 레이아웃과 `MANIFEST.csv`(`key,size_bytes,sha256`)를 보유해야 하며, 실행 전 대상 전체 파일의 정규 파일 여부·바이트 수·SHA-256을 `MANIFEST.csv`와 대조하고 불일치·중복·누락 시 즉시 중단한다. `2023-12` 이후 파일은 열거하거나 열지 않으며, 홀드아웃(`>= 2026-06-01`) 파일은 단 1건도 참조하지 않는다.
- **`NEWI-04` 입력 (1,110파일):** 고정 15종 UM(`AAVEUSDT, ADAUSDT, ATOMUSDT, AVAXUSDT, BCHUSDT, BNBUSDT, BTCUSDT, CRVUSDT, DOGEUSDT, DOTUSDT, ETCUSDT, ETHUSDT, LINKUSDT, RUNEUSDT, UNIUSDT`), `2020-11`~`2023-11`(37개월) 월별 `crypto/binance/um_klines_1m/<SYM>/<YYYY-MM>.parquet` 및 `crypto/binance/um_fundingRate/<SYM>/<YYYY-MM>.parquet`. 공통 시작 `START_04 = 2020-11-01T00:00:00Z` (`1604188800000` ms), 완성 일봉 1,100일(`2020-11-01`~`2023-11-05`) + 최종 시가 `LAST_OPEN`.
  - 1분봉은 Parquet 읽기 조건 `open_time >= start` 및 `open_time < stop` (`stop = min(end, LAST_OPEN + 60_000, TRAIN_CUTOFF)`)으로 행을 봉쇄한다. `open_time`은 정수 ms이며 구간 `[start, stop)`의 1분 연속성(`np.arange(start, stop, 60_000)` 정확 일치, 누락·중복·역전 0), 유한 양수 OHLC(`low > 0`, `low <= min(open, close)`, `high >= max(open, close)`)를 강제한다. 완성 일봉은 1,440분봉의 `(첫 open, 최고 high, 최저 low, 마지막 close)`로 집계하고 최종 시가는 `open_time == LAST_OPEN` 단일 분봉의 `open`으로 취한다.
  - 펀딩은 Parquet 읽기 조건 `calc_time >= start` 및 `calc_time < min(end, LAST_OPEN + 1001, TRAIN_CUTOFF)`으로 봉쇄한다. `calc_time`은 정수 ms, 분 내림(`calc_time // 60_000 * 60_000`) 오차 `0~1000ms`, 분 내림 시각 엄격 단조 증가, `funding_interval_hours == 8`, `last_funding_rate` 유한 및 `|rate| < 1`, `(START_04, LAST_OPEN]` 8시간 UTC 격자(00/08/16시) 전수 일치, 직전 1분 종가(마크 대용치) 존재를 요구한다. 시작 `START_04`의 `00:00Z`는 보유 0이므로 정산에서 제외한다. QA 실패 시 즉시 중단(fail-closed)한다. (선례 `PREREG_F_STAGE1`과 동일하게 부호 펀딩 `signed`를 적용하며, `PLAN_I §2-0`의 `adverse_only`와의 차이를 명시한다.)
- **`NEWI-38` 입력 (520파일):** 고정 8종 현물(`ADAUSDT, BNBUSDT, BTCUSDT, ETCUSDT, ETHUSDT, LTCUSDT, TRXUSDT, XRPUSDT`), `2018-07`~`2023-11`(65개월) 월별 `crypto/binance/spot_klines_1m/<SYM>/<YYYY-MM>.parquet`. 공통 시작 `START_38 = 2018-07-01T00:00:00Z` (`1530403200000` ms), 완성 일봉 1,954일(`2018-07-01`~`2023-11-05`) + 최종 시가 `LAST_OPEN`.
  - 1분봉은 동일 Parquet 읽기 조건(`open_time >= start`, `open_time < stop`, `stop = min(end, LAST_OPEN + 60_000, TRAIN_CUTOFF)`)으로 봉쇄하며, 정수 ms·`open_time % 60_000 == 0`·엄격 단조 증가·유한 양수 OHLC(`low > 0`, `low <= min(open, close)`, `high >= max(open, close)`)를 강제한다. 바이낸스 현물 정기점검 공백을 반영해 각 월별 유효 분봉 수 ≥ 절단 구간 기대 분봉 `(stop - start) // 60_000`의 95%, 완성 UTC 일봉 집합이 `2018-07-01`~`2023-11-05` 전 1,954 달력일과 정확히 일치하고 매 일봉 유효 분봉 수 ≥ 60개, 최종 `open_time == LAST_OPEN` 정각 분봉 존재를 요구하며 하나라도 미달 시 즉시 중단(fail-closed)한다. 일봉 OHLC는 해당 UTC 일 유효 분봉의 `(첫 open, 최고 high, 최저 low, 마지막 close)`로 집계한다.

## 3. 신호, 상태기계 및 격자

- **`NEWI-04` (3×3 = 9설정, ID `I04-01`~`I04-09`):**
  - 일간 단순 종가수익률 `ret[d, i] = close[d, i] / close[d - 1, i] - 1` (`d >= 1`). 워밍업은 `t < 60`일(초기 현금 100%).
  - 리밸런싱 신호일 `t`: `t >= 60`이고 `(t - 60) % 7 == 0`인 UTC 일봉 종가(단, 체결일 `t + lag < final`일 때만 주문 예약).
  - 변동성조정 모멘텀: `r_L = close[t, i] / close[t - L, i] - 1`, `rv_L = std(ret[t - L + 1 .. t, i], ddof=1)`. `rv_L > 0`이고 유한이면 `mom_vol[t, i] = r_L / rv_L`.
  - 하방 BTC 베타(고정 창 `W_beta = 60`일): `D = {d in [t - 59, t] : ret[d, BTCUSDT] < 0}`. `|D| >= 5`이고 `var(ret[D, BTCUSDT], ddof=1) > 0`이면 `beta_down[t, i] = cov(ret[D, i], ret[D, BTCUSDT], ddof=1) / var(ret[D, BTCUSDT], ddof=1)`. `|D| < 5`, `var <= 0`, 어느 한 종목이라도 `rv_L <= 0` 또는 비유한 값 존재 시 해당 리밸런싱일은 `SIG_SKIP` 처리한다(`prev_target` 유지, `t + lag` 체결 예약 없음, 기존 보유 포지션 무변경).
  - 횡단면 점수: 15종목에 대해 `mom_vol` 오름차순 평균순위 + `(-beta_down)` 오름차순 평균순위를 합산하고 `(-score, symbol_name)` 순으로 `rank_desc ∈ {1..15}`를 부여한다(1=최강 롱, 15=최강 숏).
  - 히스테리시스 목표 갱신(순수 신호 상태 `prev_target` 초기 0, 현금 부족 미체결과 분리): ① 롱 유지: `prev_target == +1`이고 `rank_desc <= K_out`인 종목 유지 후 부족분(`K_in - 유지수`)을 `prev_target != +1`인 종목 중 `rank_desc` 오름차순으로 충원. ② 숏 유지: `prev_target == -1`이고 `rank_desc >= 16 - K_out`인 종목 유지 후 부족분을 `prev_target != -1`인 종목 중 `rank_desc` 내림차순으로 충원. `2 * K_out <= 12 < 15`이므로 롱·숏 밴드는 구조적으로 비중첩이다.
  - 격자: 축 A `lookback_days ∈ (14, 28, 56)` × 축 B `(K_in, K_out) ∈ ((2, 4), (3, 5), (4, 6))`. 행 우선 ID `I04-01`..`I04-09`, 내부 중심 `(1, 1)` = `(28, (3, 5))`.
- **`NEWI-38` (3×3 = 9설정, ID `I38-01`~`I38-09`):**
  - `START_38`(`day = 0`)부터 비중첩 `B`일 블록 `k` (`[k*B, (k+1)*B - 1]`, `(k+1)*B <= 1954`)로 다일봉 `(open=첫 시가, high=구간 최고, low=구간 최저, close=마지막 종가)`을 구성한다. 끝단 미만 잔여일은 신호를 내지 않는다.
  - 각 종목 독립: `TR[0] = high[0] - low[0]`, `TR[k] = max(high[k] - low[k], |high[k] - close[k - 1]|, |low[k] - close[k - 1]|)` (`k >= 1`), `ATR[k] = mean(TR[k - 13 .. k])`, `chan_high[k] = max(high[k - 10 .. k - 1])`. 워밍업 `k < 14`는 신호 없음.
  - 다일봉 `k >= 14` 종가(`sig_day = (k + 1) * B - 1`) 순수 신호 상태기계(현금 부족 미체결과 분리): 미보유 상태에서 `close[k] > chan_high[k]` 및 `ATR[k] > 0`·유한이면 `ENTER` 발행(`in_signal = True`, `peak_close = close[k]`). 보유 상태에서 `peak_close = max(peak_close, close[k])` 갱신 후 `close[k] < peak_close - atr_mult * ATR[k]`이면 `EXIT` 발행(`in_signal = False`). `ENTER`는 `sig_day + lag < final`일 때만 체결 예약하며, `day == final`에 예정된 `EXIT`는 `LAST_OPEN` 강제 청산 단계에 흡수된다. `B >= 3 > lag`이므로 연속 신호 체결이 교차하지 않는다.
  - 격자: 축 A `bar_days ∈ (3, 5, 7)` × 축 B `atr_mult ∈ (2.0, 3.0, 4.0)`. 고정 `channel_bars = 10`, `atr_bars = 14`. 행 우선 ID `I38-01`..`I38-09`, 내부 중심 `(1, 1)` = `(5, 3.0)`.

## 4. 체결, 비용 및 성과 집계

- **체결·시나리오:** 단일 정규화 자본 `1.0`. 신호 종가 `t`를 다음 UTC 일봉 시가 `t + lag`에 체결한다(`base`: 편도 `6bp`·`lag = 1`, `cost_2x`: 편도 `12bp`·`lag = 1`, `delay_1bar`: 편도 `6bp`·`lag = 2`). 비용은 차감식(`entry_fee = margin * fee`, `exit_fee = abs(qty) * exit_price * fee`)으로 계상한다.
- **공통 포지션·자본·예외 규약:** `1x` 교차 증거금 구조(`notional = margin`, `qty = direction * margin / entry_price`, 시가평가 `position_value(p) = margin + qty * (p - entry_price)`). 완료 레그 순손익은 `pnl = qty * (exit_price - entry_price) - cumulative_funding - entry_fee - exit_fee` (`NEWI-38`은 `cumulative_funding = 0`). 동시 신규 진입 배분은 가용 증거금 `available = max(0.0, cash / (1 + fee))`, 축소 배율 `scale = min(1.0, available / total_target)`(상향 확대 금지)로 계산하고, 레그당 `margin <= 1e-12`이면 진입을 건너뛴다. 현금 부족으로 미체결된 종목에 후속 `EXIT`가 도착하면 무동작(거래 미기록)으로 처리한다.
- **`NEWI-04` 포트폴리오 회계:** 매 일봉 시가(`day = 0..final`)에서 ① 기존 포지션 `00:00Z` 펀딩 정산(`payment = qty * pre_close * rate`, `pos.funding += payment`, `cash -= payment`; 양의 펀딩률에서 롱 지불·숏 수취, 음의 펀딩률에서 반대; 2배 비용에서도 실측 펀딩 유지; 교차 증거금 펀딩 정산으로 `NAV > 0`인 동안 일시적 `cash < 0` 허용) → ② `day == final`이면 잔여 전량 강제 청산(`cash += position_value(open) - exit_fee`, 거래 기록) 후 최종 시가 `NAV = cash` 평가 및 `NAV <= 0`·비유한이면 `NAV_FAIL`, 이후 진입·장중 펀딩 금지 → ③ 리밸런싱 체결일(`day < final`)이면 목표 방향과 불일치하는 포지션(`sign(qty) != target[i]`)을 모두 청산(`cash += position_value(open) - exit_fee`, 거래 기록; `+1 ↔ -1` 반전 종목은 기존 레그 청산 후 같은 시가에 반대 방향 신규 레그 진입으로 양쪽 수수료 계상; 방향 일치 보유분은 무거래·무수수료 유지) → ④ 청산 직후 시가 `NAV = cash + sum(position_value(open))` 산출 및 `NAV <= 0`·비유한이면 `NAV_FAIL` → ⑤ 미보유 신규 목표 종목(`target[i] != 0`, `i not in positions`)에 레그당 목표 `NAV / (2 * K_in)`을 공통 비례 축소 규칙으로 배분·진입(`cash -= margin * (1 + fee)`) → ⑥ 장중 `08:00Z`·`16:00Z` 펀딩 정산(`cash -= payment`) → ⑦ 일봉 종가 `NAV` 평가 및 `NAV <= 0`·비유한이면 `NAV_FAIL`.
- **`NEWI-38` 포트폴리오 회계:** 현물 롱온리(펀딩 0), 8종 동일 슬롯(`NAV / 8`). 매 일봉 시가(`day = 0..final`)에서 ① `day == final`이면 잔여 전량 강제 청산(`cash += position_value(open) - exit_fee`, 거래 기록) 후 최종 시가 `NAV = cash` 평가 및 `NAV <= 0`·비유한이면 `NAV_FAIL` → ② 예약 `EXIT` 중 실제 보유 종목만 청산(`cash += position_value(open) - exit_fee`, 거래 기록) → ③ 청산 직후 시가 `NAV = cash + sum(position_value(open))` 산출 및 `NAV <= 0`·비유한이면 `NAV_FAIL` → ④ 예약 `ENTER` 중 미보유 종목에 레그당 목표 `NAV / 8`을 공통 비례 축소 규칙으로 배분·진입(`cash -= margin * (1 + fee)`) → ⑤ 일봉 종가 `NAV` 평가 및 `NAV <= 0`·비유한이면 `NAV_FAIL`.
- **지표·평탄도·벤치마크:**
  - 완료 레그 기준 `trades`, `pf = sum(pnl > 0) / (-sum(pnl < 0))` (자본 단위 순손익 기준, 손실합 0이면 `null`), `ev_bp = mean(pnl / margin) * 10_000` (`trades == 0`이면 `null`), `mdd` (초기 `1.0`과 모든 일봉 종가 NAV 및 최종 시가 NAV 시계열의 고점 대비 최대 하락률), `net_return = final_nav - 1.0`.
  - `annual_returns[y] = NAV_end[y] / NAV_end[y - 1] - 1.0` (첫 해 직전 기준 `1.0`, 최종연도는 `LAST_OPEN` 청산 후 시가 NAV 포함). `positive_pnl_share[y] = max(0, NAV_end[y] - NAV_end[y - 1]) / sum_y max(0, NAV_end[y] - NAV_end[y - 1])` (분모 0이면 `null`).
  - `top3_excl_ev_bp`·`top3_excl_pf`: 완료 레그가 1건 이상인 종목 집합에서 종목별 누적 순손익 합 내림차순·종목명 오름차순으로 상위 3종목(유효 종목이 3개 이하이면 전부 제외)을 제거한 잔여 레그의 `ev_bp`·`pf` (잔여 레그 0건이면 `null`, 잔여 손실합 0이면 `pf = null`).
  - `2022_btc_relative`: 2022년 `annual_returns["2022"]` − 해당 시장 BTC(`NEWI-04`: `BTCUSDT` UM, `NEWI-38`: `BTCUSDT` 현물)의 2022년 `01-01` 시가 대비 `12-31` 종가 수익률.
  - `2018_relative`: `NEWI-04`는 `null`(UM 2018 부재). `NEWI-38`은 `2018-07-01`~`2018-12-31`(184일) 전략 수익률(`annual_returns["2018"]`) − 동기간 `BTCUSDT` 현물(`07-01` 시가 대비 `12-31` 종가) 수익률로 산출하고(`2018_partial_btc_relative`), 2018 상반기 부재 및 `B = 3 / 5 / 7`의 초기 워밍업 현금 구간(45 / 75 / 105일) 중첩 한계를 명시해 약세장 G 통과 판정으로 쓰지 않는다.
  - 승자는 가족별 `base.net_return` 내림차순·ID 오름차순으로 보고하며, 가장자리 셀(`(x, y) != (1, 1)`) 또는 `base.net_return <= 0`은 승격 불가다. 셀별 평탄도는 격자상 최대 축 거리 1인 다른 셀(이웃) 중 `base.net_return >= 0.5 * 해당 셀의 base.net_return` 비율로 계산하며(해당 셀 `base.net_return <= 0` 또는 `NAV_FAIL`이면 `null`, 실패 이웃도 분모 포함), 기준은 `>= 0.7`이다. 가족별 시나리오(`base`, `cost_2x`, `delay_1bar`) × 5대 지표(`trades`, `pf`, `ev_bp`, `mdd`, `net_return`)의 유효값 기준 개수 `n`·중앙값·선형 하위 25%(`q25`)를 함께 출력한다.

## 5. 검증 및 분모 예약

- **합성 검증:** 미래 가격·펀딩 변조 시 접두 구간 신호·체결·NAV 불변성(인과성), `2023-12` 및 `2026-06` 파일 미개방과 `2023-11` 혼합 행 차단, UM 연속성/8시간 펀딩 및 현물 절단 구간 95%·전 1,954일 60분·OHLC 정합 QA fail-closed, `MANIFEST.csv` 크기·SHA 불일치 차단, 경로 가드(`TRADING_DATA_DIR`·심볼릭 링크·상위 탐색 차단), 음수 현금 보호·더스트 스킵·히스테리시스 무회전 유지·차감 수수료·서명 펀딩·ATR 손절 수기 검산 일치를 합성 테스트로 확인한다. 이어 별도 독립 코드 리뷰를 거친다.
- **분모:** 본 초안은 `+0`. 독립 사전검토 PASS 및 고정 시 18설정(`NEWI-04` 9 + `NEWI-38` 9)을 1회 예약 계상하고 문서 SHA-256을 `STATUS.md`에 기록한다. 실행 실패·`NAV_FAIL`·중단 여부와 무관하게 예약된 `+18`은 분모에서 차감하지 않으며, 3개 시나리오와 다중 종목은 셀의 공통 구성이므로 중복 산입하지 않는다. 본 레인은 실제 TRAIN을 실행하지 않으며, 총괄이 AWS 인스턴스에서 1회 실행 후 예약과 11열 잠금 장부를 대사한다.

```prereg-json
{"profile":"plan_i_crypto_stage1","cutoff_ms":1699286400000,"last_open_ms":1699228800000,"newi04_symbols":["AAVEUSDT","ADAUSDT","ATOMUSDT","AVAXUSDT","BCHUSDT","BNBUSDT","BTCUSDT","CRVUSDT","DOGEUSDT","DOTUSDT","ETCUSDT","ETHUSDT","LINKUSDT","RUNEUSDT","UNIUSDT"],"newi04_start_month":"2020-11","newi04_lookbacks":[14,28,56],"newi04_bands":[[2,4],[3,5],[4,6]],"newi04_beta_window":60,"newi04_rebal_days":7,"newi38_symbols":["ADAUSDT","BNBUSDT","BTCUSDT","ETCUSDT","ETHUSDT","LTCUSDT","TRXUSDT","XRPUSDT"],"newi38_start_month":"2018-07","newi38_bar_days":[3,5,7],"newi38_atr_mults":[2.0,3.0,4.0],"newi38_channel_bars":10,"newi38_atr_bars":14,"settings":18,"entry_bp":6,"exit_bp":6,"cost_multiplier":2,"delay_bars":1,"funding_newi04":"signed","funding_newi38":"none","scope":"TRAIN_ONLY_NOT_G"}
```
