# PREREG — 레인 R `NEWI-37R` 바깥 격자 확장 + 귀무 검정 (`ANTI-CONC-CR-BALANCED-TREND`) — 2026-12-06

> **고정 2026-12-06T01:05:00+09:00.** 독립 사전검토 PASS(검토본 SHA-256 `d4a72ffdeef0b0c78e83ee0c66e5f8f671f52f6aec847d6c5edb2d64047a3d79`, 서브에이전트 `fc4b56e5`, BLOCKER 0 · MINOR 4 전부 반영). 선행 실행 `NEWI-37`(레인 P R2, 동결 `PREREG_I_CRYPTO_LANE_P_R2_20261206.md` SHA-256 `0ddba730e2e703508388cf93e1c97a45958595a840c82a6f2676d8daa0bd7c1d`, 레지스트리 `#274`, 판정 `VALIDATION_REQUIRED`)에서 3×3 격자 승자(`I37-02`, `(15, 10)`)가 격자 가장자리에 위치해 비승격 처리되었고 귀무 검정이 미실시 상태였다. 이에 `AGENTS.md §2.5`("격자 가장자리 승자는 격자를 넓혀 다시 본다")와 `§2.4`(무작위·순환 귀무 검정)에 따라 **바깥 격자 7×5 = 35설정(`NEWI-37R`)과 3종 1,000회 귀무 검정**을 새 사전등록·새 분모 예약(`+35`)으로 고정한다. 전략 코어 사양·입력 기간·컷오프·체결·비용·펀딩·회계는 `i_crypto_lane_p_r2.py`의 `NEWI-37` 부분과 100% 동일하다. **`TRAIN_ONLY_NOT_G`**, 공식 `codex3` 미승인.

## 1. 가설, 후속 배경 및 비중복 출처

- **경제 가설 (`NEWI-37`과 완전 동일):** 14개 알트코인 USDⓈ-M 무기한 선물의 일봉 돈치안 채널 돌파(롱/숏)에 ① 종목당 알트 목표 비중 상한 `1 / (2 * K_MAX)`(`K_MAX = 6` → `1/12`), ② 동일 신호일 신규 진입 상한 `MAX_DAILY_ENTRIES = 2`, ③ 동시 보유 상한 `K_MAX = 6`쌍, ④ 진입 시점의 인과적 60일 롤링 `BTCUSDT` 베타를 정확히 상쇄하는 짝 헤지 레그(`β_BTC = 0`)를 결합해, 코인 추세 돌파의 알트 집중·베타 편향·동시 진입 군집 위험을 억제한 순수 알파 여부를 검증한다.
- **후속 사유 (선행 `#274 NEWI-37` 결과 기반):**
  - 선행 `NEWI-37` 3×3 격자(`breakout_days ∈ {15, 25, 40}` × `exit_days ∈ {5, 10, 14}`)에서 전 셀 PF `1.8~2.5`·거래 `140~307`건·2022 BTC 대비 상대 `+0.59~0.79`를 기록했으나, 승자 `I37-02`(`(15, 10)`)가 `breakout_days = 15` 격자 가장자리에 위치했고 무작위·순환 귀무 검정이 부재해 `VALIDATION_REQUIRED`로 보류되었다.
  - 본 사전등록 `NEWI-37R`은 `breakout_days`를 `[8, 10, 15, 20, 25, 40, 60]`으로, `exit_days`를 `[3, 5, 10, 14, 21]`로 양방향 확장한 **7×5 = 35셀 바깥 격자**를 고정해 ① 기존 3×3 전 셀(특히 `(15, 10)`)이 내부(8이웃 완비)로 감싸지는지 확인하고 ② 3종 1,000회 귀무 검정을 일괄 수행한다.
- **비중복 확인 (`docs/research/registry.jsonl` 275건 대조):**
  - 기존 등록 `#274 NEWI-37`의 **사전등록 바깥 격자 후속(`NEWI-37R`)**으로 명시 분리하며, 오더블록/SMC(HOLD)·펀딩비 차익(영구 제외)·`NEWI-03`(#275 `REJECT`)·미국 ETF(`RIGHTS_HOLD` 포함)를 0건 사용한다.
  - 기존 `NEWI-37` 9개 파라미터 쌍(`{15, 25, 40} × {5, 10, 14}`)은 7×5 격자 내부의 연속성·재현 대조를 위해 포함되며, 나머지 26개 쌍은 미실행 바깥 격자다. 보수적 분모 산입 원칙에 따라 35셀 전체를 신규 분모 **`+35`**로 예약한다.
- **지위 한계 (`TRAIN_ONLY_NOT_G` 고정):**
  - §5의 상장폐지/생존편향 점검 결과, 현재 서버 `trading_data/external/crypto/binance/um_klines_1m` 및 `um_fundingRate`에는 상장폐지 UM 계약이 **0건**이며 2018년 UM 이력도 부재하다.
  - 또한 1,000회 귀무 검정의 최소 경험 p값(`1 / 1,001 ≈ 9.99e-4`)은 전역 다중검정 Bonferroni 문턱(`0.05 / N ≈ 7.8e-6`)보다 해상도가 낮고 공식 `codex3` 독립 재현이 미포함되어 있다.
  - 따라서 본 실행은 G 통과·TEST·최종 홀드아웃(`>= 2026-06-01`) 개봉을 판정하지 않으며 지위는 **`TRAIN_ONLY_NOT_G`**로 고정한다.

## 2. 입력, 하드 컷오프 경계 및 사전 데이터 품질 규약

- **공통 TRAIN 마감 (`PREREG_I_CRYPTO_LANE_P_R2_20261206.md`와 완전 불변):**
  - `TRAIN_CUTOFF = 2023-11-06T16:00:00Z` (`1699286400000` ms).
  - 신호·NAV 평가용 완성 일봉은 `2020-11-01`~`2023-11-05` (`1,100`일, `open_time < 2023-11-06T00:00:00Z`).
  - `LAST_OPEN = 2023-11-06T00:00:00Z` (`1699228800000` ms)는 잔여 포지션 강제 청산의 마지막 시가이며, 이후 신규 진입·평가·펀딩은 금지한다.
- **스테이징 입력 전용 (총 `1,110`파일 + `MANIFEST.csv`, 심볼릭 링크 금지):**
  - `NEWI-37R`은 `um_klines_1m`과 `um_fundingRate`만 사용하며 `um_markPriceKlines_1m` 및 `um_metrics`는 일절 열지 않는다.
  - 로컬 `--data-root`는 `$TRADING_DATA_DIR/aws_sprint/r/raw` 레이아웃과 `MANIFEST.csv`(`key,size_bytes,sha256`, 키 접두사 `raw/`)를 보유해야 한다.
  - 실행 전 대상 `1,110`개 전 파일(`15종목 × 37개월[2020-11..2023-11] × 2종`)의 정규 파일 여부(`S_ISREG`, 심볼릭 링크 차단)·바이트 수·SHA-256을 `MANIFEST.csv`와 전수 대조하며, 누락·중복·불일치 시 즉시 fail-closed 중단한다.
  - `2023-12` 이후 파일과 홀드아웃(`>= 2026-06-01`) 파일은 열거·참조·개방하지 않는다.
- **공통 15종 UM 유니버스 (`UM_SYMBOLS`, 불변):**
  - `AAVEUSDT, ADAUSDT, ATOMUSDT, AVAXUSDT, BCHUSDT, BNBUSDT, BTCUSDT, CRVUSDT, DOGEUSDT, DOTUSDT, ETCUSDT, ETHUSDT, LINKUSDT, RUNEUSDT, UNIUSDT`.
  - `BTCUSDT`는 짝 헤지 전용이며 나머지 14종이 `ALT_SYMBOLS`다.
- **사전 데이터 품질·결측·0값 처리 규약 (전 항목 fail-closed, 보간·전방채움 금지):**
  - `um_klines_1m` (555파일): Parquet 읽기 조건 `open_time >= start`, `open_time < stop` (`stop = min(end, LAST_OPEN + 60_000, TRAIN_CUTOFF)`)으로 행을 봉쇄한다. `open_time`은 비결측 정수 ms, `[start, stop)` 1분 연속 격자(`np.arange(start, stop, 60_000)`)와 정확 일치(결측·중복·역전 0), 숫자형 OHLC 전 값 유한 및 양수(`low > 0`, 0값·음수·`NaN`·`inf` 즉시 중단), `low <= min(open, close)` 및 `high >= max(open, close)`를 강제한다. 일봉은 1,440분봉의 `(첫 open, 최고 high, 최저 low, 마지막 close)`로 집계하고 최종 시가는 `open_time == LAST_OPEN` 단일 분봉 `open`으로 취한다.
  - `um_fundingRate` (555파일): Parquet 읽기 조건 `calc_time >= start`, `calc_time < min(end, LAST_OPEN + 1001, TRAIN_CUTOFF)`로 봉쇄한다. `calc_time`은 비결측 정수 ms, 분 내림 오차 `0~1000ms`, 분 내림 시각 엄격 단조 증가, `funding_interval_hours == 8`, `last_funding_rate` 유한 및 `|rate| < 1` (`NaN`·`inf`·이상치 즉시 중단), `(START_37, LAST_OPEN]` 8시간 UTC 격자(00/08/16시) 전수 일치, 직전 1분 거래 종가(`um_klines_1m`) 존재를 강제한다. `START_37`의 `00:00Z`는 보유 0이므로 정산에서 제외한다.
  - 사전 확인 근거: 동일 1,110개 원본 파일은 선행 `i_crypto_lane_p_r2.py` 서버 실행(`#274`)에서 위 fail-closed QA를 오류 0건으로 통과했으며, 본 레인에서도 `trading_data/external/crypto/binance/` 내 1,110개 정규 파일(`1,070,155,438` 바이트, 결측 0) 존재를 메타데이터로 재확인했다.

## 3. 신호, 바깥 격자(7×5 = 35셀), 체결 및 성과 집계

- **코어 신호·회계 (선행 `i_crypto_lane_p_r2.py` `NEWI-37` 직접 재사용, 변경 없음):**
  - 일간 단순 종가수익률 `ret[d, i] = close[d, i] / close[d - 1, i] - 1` (`d >= 1`), `TR[0] = high[0] - low[0]`, `TR[d] = max(high[d] - low[d], |high[d] - close[d - 1]|, |low[d] - close[d - 1]|)`, `ATR20[t, i] = mean(TR[t - 19 .. t, i])`. 워밍업 `t < 60`은 신호 없음.
  - 완성 일봉 `t >= 60` 종가 기준 순수 상태기계(`in_sig[a] ∈ {-1, 0, +1}`, 초기 0):
    1. **청산 점검:** 보유(`in_sig[a] != 0`) 알트 중 롱(`+1`)은 `close[t, a] < min(low[t - exit_days .. t - 1, a])`, 숏(`-1`)은 `close[t, a] > max(high[t - exit_days .. t - 1, a])`이면 `EXIT` 발행(`in_sig[a] = 0`, `exited_today[a] = True`로 당일 재진입 금지).
    2. **롤링 BTC 베타:** 창 `[t - 59 .. t]`(60일)에서 `x = ret[t - 59 .. t, BTCUSDT]`. `var(x, ddof=1) > 0`·유한이면 각 알트 `a`에 `raw_beta = cov(y_a, x, ddof=1) / var(x, ddof=1)`, `beta[t, a] = clip(raw_beta, -2.0, 2.0)`. 조건 미충족 시 청산만 유지하고 신규 진입은 전부 `SIG_SKIP`.
    3. **돌파 진입 및 군집 제한:** 잔여 슬롯 `slots = min(2, 6 - sum(in_sig != 0))`. `slots > 0`이면 미보유·당일 미청산·`ATR20[t, a] > 0`·유한·`beta[t, a]` 유한 알트 중 `close[t, a] > max(high[t - breakout_days .. t - 1, a])`는 롱(`+1`, 강도 `(close - ch_high) / ATR20`), `close[t, a] < min(low[t - breakout_days .. t - 1, a])`는 숏(`-1`, 강도 `(ch_low - close) / ATR20`) 후보로 수집한다. `(-강도, symbol_name)` 순 정렬 후 상위 `slots`개만 `ENTER(direction, beta[t, a])` 발행.
  - **바깥 격자 경계 정합성:** 최대 돌파일 `breakout_days = 60`도 워밍업 `t = 60`에서 `highs[0..59]`(60일)로 정확히 인과 계산된다. 일부 바깥 셀(`exit_days >= breakout_days`, 예: `(8, 10)`, `(8, 14)`, `(8, 21)`, `(10, 10)`, `(10, 14)`, `(10, 21)`, `(15, 21)`, `(20, 21)`)은 진입 채널보다 청산 트레일링 채널이 넓거나 같은 정상적인 비대칭 돈치안 규칙이며, 당일 청산 후 재진입 금지(`exited_today`)로 상태기계 퇴화·교차가 발생하지 않는다.
- **바깥 격자 정의 (7×5 = 35설정, ID `I37R-01`..`I37R-35`):**
  - 축 A `breakout_days ∈ (8, 10, 15, 20, 25, 40, 60)` (`nx = 7`, 인덱스 `x = 0..6`).
  - 축 B `exit_days ∈ (3, 5, 10, 14, 21)` (`ny = 5`, 인덱스 `y = 0..4`).
  - 행 우선 ID: `I37R-{5 * x + y + 1:02}` (`I37R-01` = `(8, 3)` ~ `I37R-35` = `(60, 21)`).
  - **가장자리/내부 판정:** `edge = (x in {0, 6}) or (y in {0, 4})` (가장자리 20셀, **내부 15셀**: `breakout_days ∈ {10, 15, 20, 25, 40}` × `exit_days ∈ {5, 10, 14}`). 선행 `NEWI-37`의 9개 셀 전체가 본 격자의 내부에 포함된다.
  - 고정 파라미터: `beta_window = 60`, `atr_window = 20`, `beta_clip = 2.0`, `k_max = 6`, `max_daily_entries = 2`.
- **체결, 비용, 펀딩 및 포트폴리오 회계 (`i_crypto_lane_p_r2.simulate_newi37` 직접 재사용):**
  - 초기 자본 `1.0`, 다음 봉 시가 체결(`t + lag`), 3시나리오: `base`(`6bp/편도`, `lag = 1`), `cost_2x`(`12bp/편도`, `lag = 1`), `delay_1bar`(`6bp/편도`, `lag = 2`).
  - 비용은 차감식(`entry_fee = m_tot * fee`, `exit_fee = (|qty_alt| * open[alt] + |qty_btc| * open[BTC]) * fee`), 실측 8시간 부호 펀딩(`signed`, 2배 비용에서도 실측 펀딩 유지) 적용.
  - 목표 증거금 `m_alt_t = nav / 12`, `m_btc_t = |beta| * m_alt_t`, `m_tot_t = m_alt_t + m_btc_t`, 가용 현금 비례 축소 `scale = min(1.0, max(0.0, cash / (1 + fee)) / total_target)`, `m_tot <= 1e-12` 생략, 일별 정산 순서(`00:00Z` 펀딩 → `LAST_OPEN` 강제청산 또는 예약 `EXIT` → 시가 NAV 검사 → 예약 `ENTER` → `08/16:00Z` 펀딩 → 종가 NAV 검사)는 `PREREG_I_CRYPTO_LANE_P_R2_20261206.md` §4와 100% 동일하다.
- **성과 지표, 평탄도 및 일별 NAV:**
  - 셀×시나리오별 `status`, `trades`, `pf`, `ev_bp`, `mdd`, `net_return`, `annual_returns`, `positive_pnl_share`, `top3_excl_ev_bp`, `top3_excl_pf`, `2018_relative = null`, `2022_btc_relative`, `max_bar_entries_observed`, `max_concurrent_observed` 산출.
  - 평탄도: 격자상 최대 축 거리 1(Moore 이웃; 내부 8개, 비모서리 가장자리 5개, 모서리 3개) 중 `base.net_return >= 0.5 * 셀의 base.net_return` 비율(`셀의 base.net_return <= 0` 또는 `NAV_FAIL`이면 `null`, 실패 이웃 분모 포함, 기준 `>= 0.7`).
  - 전체 승자(`winner`: 35셀 중 `base.net_return` 내림차순·ID 오름차순 1위)와 내부 최선 셀(`best_interior`: 내부 15셀 중 `base.net_return` 내림차순·ID 오름차순 1위)을 모두 보고하고, `i_crypto_lane_p_r2.summaries`와 동일하게 가족 단위 시나리오×5대 지표(`trades, pf, ev_bp, mdd, net_return`)의 `{n, median, q25}` 요약을 `families["NEWI-37R"]["stats"]`에 유지한다. 또한 추후 교차 가족 상관(`|ρ| < 0.5`) 계산을 위해 `winner_base_daily_nav`(및 상이 시 `best_interior_base_daily_nav`)를 `"YYYY-MM-DD" -> nav` 사전(`2020-11-01`..`2023-11-06` `LAST_OPEN` 강제청산일 포함 `1,101`키, `path.nav`와 1:1 일치; `NAV_FAIL` 또는 승자 부재 시 `null`)으로 기록한다.

## 4. 귀무 검정 설계 (3종 × 1,000회, `base` 시나리오, 분모 `+0`)

- **대상 셀 및 시나리오:** 전체 승자(`winner`)와 내부 최선 셀(`best_interior`, `winner`와 상이할 때 추가 실행; 동일하면 1회만 실행)에 대해 `base` 시나리오(`fee = 0.0006`, `lag = 1`, `signed` 8h 펀딩)에서 **동일한 `simulate_newi37` 시뮬레이터**로 아래 3종 귀무 검정을 각 **`B = 1,000`회** 수행한다. (귀무 검정은 기존 설정의 통계 검증이므로 전략 분모를 증가시키지 않는다.)
- **인과적 BTC 베타 재결합 원칙 (공통):** 모든 귀무 추첨에서 신규 진입 `(t_enter, a_new)`의 헤지 베타는 기존 종목/날짜의 베타를 복사하지 않고, **실제 가격 시계열에서 인과적으로 계산한 해당 날짜·해당 종목의 60일 롤링 BTC 베타 `beta_matrix[t_enter, a_new]`**를 사용한다(`signals_newi37`과 동일 공식, `clip(-2.0, 2.0)`). 이를 통해 귀무 포트폴리오 역시 진입 시점 `β_BTC = 0` 중립 조건을 동일하게 유지하므로, 순수하게 돌파 시점·종목 선택·방향 부호의 엣지만 분리 검정한다.
- **3종 귀무 생성 규칙 (Python 표준 `random.Random` 고정 시드; `best_interior != winner`일 때 각 `(대상 셀, 귀무 종류)`마다 해당 시드로 새 `random.Random(seed)`를 초기화해 순서 무관 재현성 보장):**
  1. **`random_symbol_sign` (무작위 종목·부호 진입 귀무, `B = 1,000`, `seed = 202612061`):**
     - 원 전략의 신호 상태기계 `(exits, entries)`에서 모든 신호 에피소드 `(t_enter, t_exit_or_None, orig_alt, orig_dir)`를 추출해 `(t_enter, orig_alt)` 시간순으로 정렬한다.
     - 각 추첨은 i.i.d. 독립 표본으로 수행하며(중복/항등 거부 미적용), `busy_until`을 전 알트 `-1`로 초기화한 뒤 시간순으로 각 에피소드에 대해 진입일 `t_enter` 시점 미보유·당일 미청산(`t_enter > busy_until[a]`) 가용 알트(`beta_matrix[t_enter, a]` 유한) 중 1종을 균등 무작위 선택하고 방향 부호 `dir_new ∈ {-1, +1}`를 독립 50/50 무작위 배정한다(에피소드 종료일 `t_exit`까지 `busy_until[a_new] = t_exit`, 미청산 에피소드는 `n_days`로 잠금).
     - `K_MAX = 6`, `MAX_DAILY_ENTRIES = 2`, `n_alts = 14`이므로 최악의 경우(당일 6종 동시 청산·잠금)에도 1번째 진입 시 최소 `8`종(`14 - 6`), 2번째 동시 진입 시 최소 `7`종(`14 - 6 - 1`)의 가용 알트가 구조적으로 보장된다. 원 전략의 **신호 상태기계 수준** 일별 진입 횟수·보유 기간 분포·동시 보유 궤적·총 에피소드 수를 100% 보존한 채 종목 선택과 롱/숏 방향만 완전 무작위화한다(실제 체결 수·보유는 `simulate_newi37`의 현금 축소·`NAV_FAIL`에 따라 달라질 수 있다).
  2. **`circular_shift` (신호 타이밍 순환이동 귀무, `B = 1,000`, `seed = 202612062`):**
     - 워밍업 이후 활성 구간 `t ∈ [60 .. n_days - 1]`(길이 `T_active = n_days - 60 = 1,040`일)의 일별 신호 포지션 상태 행렬 `S[r, a] ∈ {-1, 0, +1}` (`r = 0 .. T_active - 1`)을 구성한다.
     - 항등 이동(`k = 0`)을 제외하고 `{1 .. T_active - 1}`에서 **중복 없이 1,000개**의 비영 순환이동 오프셋 `k`를 균등 비복원 추첨해 `S_rot = np.roll(S, shift=k, axis=0)`를 생성한다.
     - `S_rot`를 `t = 60 .. n_days - 1` 순으로 순회해 상태 전이(`cur -> S_rot[r]`)에서 `EXIT`·`ENTER`를 복원한다. `r = 0`(`t = 60`)에 `S_rot[0]`에서 이미 활성 상태인 포지션은 `t = 60`에 동시 진입(최대 `K_MAX = 6`쌍, 따라서 `t = 60` 단일일에 한해 동시 진입이 2를 초과할 수 있으며 래핑된 에피소드는 끝·시작 2구간으로 분할됨)한다. 유일한 래핑 경계 `r = k`에서 `+1 ↔ -1` 직접 반전이 발생하면 당일은 `EXIT`만 발행하고 `exited_today = True`로 당일 재진입을 금지해 `lag ∈ {1, 2}` 체결 교차를 원천 차단하며, 반전 억제 또는 `beta_matrix[t, a]` 비유한으로 진입이 보류된 경우 `cur[a]`는 `0`을 유지해 이후 `S_rot`가 비영이고 베타가 유한한 다음 날 진입한다.
  3. **`joint_circular_symbol_sign` (복합 무작위 종목·부호·순환이동 귀무, `B = 1,000`, `seed = 202612063`):**
     - 매 추첨마다 ① 비영 순환이동 오프셋 `k ∈ {1 .. T_active - 1}` (`T_active - 1 >= B`이면 비복원, 아니면 복원하되 `(k, perm, signs)` 튜플 중복 및 항등 `(0, id, +1)` 거부), ② 14개 알트코인의 균등 무작위 순열 `perm ∈ S_14`, ③ 알트별 독립 균등 무작위 부호 벡터 `signs ∈ {-1, +1}^14`를 결합해 `S_null[r, a] = signs[a] * S_rot[r, perm[a]]`를 구성하고, `circular_shift`와 동일한 상태 전이 복원 및 인과적 `beta_matrix[t, a]`를 적용한다.
- **귀무 판정 통계량 및 파산(`NAV_FAIL`) 처리:**
  - 주 검정 통계량: `base.net_return` (`NAV_FAIL`은 귀무 생존편향을 방지하기 위해 자본 전액 손실인 **`-1.0`**으로 산입하며, `n_nav_fail`과 참고용 `p95_ex_nav_fail`[전 추첨이 `NAV_FAIL`이면 `null`]을 병기한다). 동결된 `i_crypto_lane_p_r2.simulate_newi37`을 수정하지 않고 비유한 수치 오류를 fail-closed로 차단하기 위해, 시뮬레이션 전 비영 `entries`의 모든 `entry_betas` 유한성을 사전 검증하고 시뮬레이션 후 `path.nav`·`path.trades`의 모든 수치가 유한함을 사후 검증해 비유한 값 발견 시 즉시 중단한다. 관측 셀 자체가 `NAV_FAIL`이면 귀무 검정은 `unscorable`(`pass_p95 = false`)로 기록한다.
  - 통과 기준: `linear` 보간 95퍼센타일 `p95 = quantile(null_returns, 0.95, method="linear")`에 대해 엄격 부등식 **`obs_net_return > p95`** (`linear_p95_strict`) 충족.
  - 경험 p값: `empirical_p = (count(v >= obs_net_return) + 1) / (B + 1)` (Phipson–Smyth 보정; 최소값 `1 / 1,001 ≈ 0.000999`).
  - 추가 진단: `obs_pf`, 유한 비결측 `pf` 추첨만으로 계산한 `null_pf_median`·`null_pf_p95`(해당 추첨이 0건이면 `null`) 및 `n_finite_pf`, 귀무 평균 거래 수(`mean_null_trades`), 그리고 `PathResult.fills`에서 복원한 `1,100` 완성 일봉(`day = 0..1099`, `NAV_FAIL` 이후 잔여일은 0포지션 처리) 기준 귀무 평균 일별 보유 쌍 수(`mean_null_avg_positions`)를 함께 기록한다.
  - **가족 승격 진단 (`winner_promotable`, TRAIN 한정):** `winner`가 내부 셀(`not edge`)이고 `base.net_return > 0`, `flatness_pass == True` (`>= 0.7`), 그리고 3종 귀무(`random_symbol_sign`, `circular_shift`, `joint_circular_symbol_sign`) 모두 `pass_p95 == True`일 때만 `True`로 표기한다. (단, 이는 TRAIN 진단일 뿐 G 통과가 아니다.)

## 5. 상장폐지 / 생존편향 보정 가능성 사전 점검 (`trading_data/external/crypto/`)

실행 전 서버 저장소 `trading_data/external/crypto/`의 디렉터리·파일명·메타데이터만 점검한 결과(홀드아웃 `>= 2026-06-01` 가격 행 미열람):

1. **Binance USDⓈ-M 무기한 선물 (`binance/um_klines_1m/`, `binance/um_fundingRate/`):**
   - 총 **35종**만 존재하며(`scripts/dl.py` 하드코딩 목록), **35종 전부가 `2026-11`까지 존속한 현재 상장 생존자**다.
   - `2020~2023` 구간 상장폐지·붕괴 무기한 계약(`LUNAUSDT`, `FTTUSDT`, `SRMUSDT`, `WAVESUSDT`, `OMGUSDT`, `CVCUSDT`, `BTSUSDT`, `OCEANUSDT`, `FTMUSDT`, `EOSUSDT`, `XMRUSDT`, `BTTUSDT`, `MATICUSDT` 등)은 **0종**이다.
   - **결론:** 현 서버 보유 Binance UM 파일만으로는 상장폐지/생존편향 보정이 **불가능**하다.
2. **Binance 현물 (`binance/spot_klines_1m/`):** 33종 전부 현재 생존자(`TONUSDT` `2024-08~2026-06`, 나머지 32종 `~2026-11`). 상장폐지 심볼 **0종**.
3. **Kraken OHLCVT 아카이브 (`kraken/ohlcvt_full_2026-09-30/Kraken_OHLCVT_Full.zip`, 9.55 GB):**
   - `MANIFEST.json`: 1,760페어, 12,350파일, `2013-09-11`~`2026-09-30`.
   - ZIP 엔트리 목록 확인 결과 일봉(`*_1440.csv`) 1,758건 중 `LUNAUSD`, `USTUSD`, `SRMUSD`, `WAVESUSD`, `OMGUSD`, `EOSUSD`, `XMRUSD`, `FTMUSD`, `MATICUSD`, `REPUSD`, `NANOUSD`, `BTTUSD`, `DASHUSD`, `ZECUSD` 등 **주요 상장폐지·붕괴·이관 토큰이 다수 존재**한다(단 `FTTUSD`는 미포함).
   - **한계(즉시 투입 불가):** ① 현물 전용(무기한 선물 공매도 및 8시간 펀딩비 부재), ② 단일 ZIP 내부에 봉인 홀드아웃(`>= 2026-06-01`)이 혼합되어 있어 Stage 0 TRAIN 절단·QA 파이프라인이 선행돼야 함, ③ 시점별(PIT) 상장/상폐·유동성 메타데이터와 상폐 최종 청산가 규약 부재.
4. **Gate.io (`gate/`) · BitMEX (`wonyotti_bitmex/`) · `misc/`:**
   - Gate는 `ADA_BTC` 단일 페어 4h(2018/2022)만 보유, BitMEX는 `XBTUSD` 1h(2018~2019) 단일, `misc/`는 CoinMetrics 15종·Deribit BTC/ETH·Hyperliquid 6종 등 생존자 전용. 다종목 상장폐지 패널 없음.
5. **보정 경로 권고 (무료 공개 데이터 기준, 별도 데이터 레인 및 승인 필요):**
   - **(1차 권고 — 근본 해결):** Binance 공식 공개 아카이브(`data.binance.vision/data/futures/um/monthly/{klines,fundingRate}/`)의 상장폐지 UM 계약 이력을 별도 데이터 엔지니어링 레인에서 수집·QA·TRAIN 분리해 PIT 유니버스를 구성해야 `NEWI-37R`의 생존편향 보정이 가능하다.
   - **(2차 권고 — 부분 상·하한 점검):** 기보유 `Kraken_OHLCVT_Full.zip`을 Stage 0 TRAIN 분리 후 `LUNA/UST/SRM/WAVES/OMG/EOS/XMR` 포함 현물 패널로 별도 사전등록해 생존편향 크기를 진단할 수 있다(단 `NEWI-37`은 롱/숏 양방향 돌파라 하락 돌파 숏이 붕괴 코인에서 이익을 낼 수도, 거래정지·상폐 갭으로 손실을 볼 수도 있어 실제 상폐 계약 데이터 없이는 편향 부호를 선험 추정하지 않는다).

## 6. 검증 계획 및 분모 예약 (`+35`)

- **합성 테스트 (`test_lane_r_newi37r.py`):**
  1. 경로 가드(`TRADING_DATA_DIR` 불일치·상위경로·심볼릭 링크 차단), `1,110`개 `input_specs` 검증(`2023-12`/`2026-` 미포함), `MANIFEST.csv` 크기·SHA·중복·누락·심볼릭 링크 fail-closed.
  2. 가격·펀딩 QA fail-closed(0값·음수·`NaN`·`inf`·결측 분봉·비단조·8h 펀딩 간격 이탈·`|rate| >= 1`·컷오프 이후 행 봉쇄).
  3. 선행 `i_crypto_lane_p_r2.py` `NEWI-37` 9셀과의 비트 단위 일치(동일 합성 입력에서 겹치는 9개 `(breakout_days, exit_days)` 셀 결과 100% 동일) 및 `exit_days >= breakout_days`·`breakout_days = 60` 정상 동작.
  4. 엄격 인과성(룩어헤드 차단): 미래 구간 가격·펀딩 변조 시 접두 구간의 신호·롤링 베타·체결·NAV·귀무 베타 불변.
  5. 귀무 검정 3종 검증: `random_symbol_sign`의 에피소드 수·일별 진입 수·동시 보유 상한·당일 재진입 금지 불변, `circular_shift` 및 `joint_circular_symbol_sign`의 비영 고유 오프셋·인과 베타 일치·래핑 경계 교차 차단, 파산(`NAV <= 0`) 귀무 `-1.0` 처리 및 `n_nav_fail` 집계, 고정 시드 완전 재현성.
  6. 7×5 격자 내부(15셀, 8이웃)/가장자리(20셀, 3~5이웃) 평탄도 계산, `winner`·`best_interior` 분리, `winner_base_daily_nav` 출력, 출력 파일 덮어쓰기 차단 및 동결 PREREG SHA-256 검증.
- **분모 예약 (`+35` 신규 단일 예약):**
  - 본 사전등록이 독립 사전검토 PASS 후 동결되면 `NEWI-37R` **35설정(`I37R-01`..`I37R-35`) 전부를 전역 분모에 `+35` 단일 예약**한다(실행 실패·`NAV_FAIL`·중단 여부와 무관하게 차감 금지; 3개 시나리오·15종목·3종×1,000회 귀무 검정은 분모 추가 `+0`).
  - 레인 P R2(`+18` 승계 완료, 공유 잠정 `6,370` 기준) 이후 본 레인 R 예약 반영 시 잠정 분모 기준은 `+35` 증가한다(동시 진행 타 레인 예약과 역사 분모 대사는 총괄·`codex3`가 통합 집계).
  - 본 레인(R)은 실제 TRAIN을 실행하지 않으며, 총괄이 스테이징 입력(`$TRADING_DATA_DIR/aws_sprint/r/raw`)으로 `lane_r_newi37r.py`를 1회 실행해 `$TRADING_DATA_DIR/newi37r_lane_r_train_server_20261206.json`을 생성한 뒤 예약 `+35`와 11열 잠금 장부를 대사한다.

```prereg-json
{"profile":"plan_i_crypto_lane_r_newi37r","followup_of_prereg_sha256":"0ddba730e2e703508388cf93e1c97a45958595a840c82a6f2676d8daa0bd7c1d","followup_of_registry_id":274,"cutoff_ms":1699286400000,"last_open_ms":1699228800000,"um_symbols":["AAVEUSDT","ADAUSDT","ATOMUSDT","AVAXUSDT","BCHUSDT","BNBUSDT","BTCUSDT","CRVUSDT","DOGEUSDT","DOTUSDT","ETCUSDT","ETHUSDT","LINKUSDT","RUNEUSDT","UNIUSDT"],"newi37r_start_month":"2020-11","newi37r_breakout_days":[8,10,15,20,25,40,60],"newi37r_exit_days":[3,5,10,14,21],"newi37r_beta_window":60,"newi37r_atr_window":20,"newi37r_beta_clip":2.0,"newi37r_k_max":6,"newi37r_max_daily_entries":2,"settings":35,"additional_denominator":35,"entry_bp":6,"exit_bp":6,"cost_multiplier":2,"delay_bars":1,"funding":"signed","null_tests":["random_symbol_sign","circular_shift","joint_circular_symbol_sign"],"null_draws":1000,"null_seeds":{"random_symbol_sign":202612061,"circular_shift":202612062,"joint_circular_symbol_sign":202612063},"null_statistic":"base_net_return","null_nav_fail_value":-1.0,"null_threshold":"linear_p95_strict","survivorship_delisted_um_count":0,"scope":"TRAIN_ONLY_NOT_G"}
```
