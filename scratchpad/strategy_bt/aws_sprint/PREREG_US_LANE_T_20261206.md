# PREREG — PLAN_I 레인 T 미국 ETF 3가족 (`NEWI-36` · `NEWI-09` · `NEWI-12`) — 2026-12-06

> **동결 2026-12-06.** 독립 사전검토 PASS(검토본 SHA-256 `3fe5fb62732b15bdfff9513b6c9d7f336390bd1e08848d51a045975649c083ac`, 서브에이전트 `ef5729dc`, BLOCKER 0 · MINOR 5 전부 반영 후 동결). 분모 `+44` 단일 예약(`NEWI-36` +12, `NEWI-09` +16, `NEWI-12` +16). 실제 TRAIN 실행 0회, TEST(`> 2018-10-26`)·홀드아웃(`>= 2026-06-01`) 미열람, `TRAIN_TRIALS.csv` 미수정, AWS 호출·지출 $0. 지위는 `TRAIN_ONLY_NOT_G`이며 공식 `codex3` 미승인 상태다.

## 1. 가설, 승인 유니버스 제약 및 비중복 확인

- **승인 11종 ETF 전용 제약 (Yahoo `RIGHTS_HOLD` 0종):**
  - 본 레인 T는 물리 분리된 승인 11종 ETF TRAIN 패널 `cache/orderblock/train_split/2018-10-26/us_design_etf.parquet`(`DIA, EEM, EFA, GLD, IEF, IWM, LQD, MDY, QQQ, SPY, TLT`) **단 1개 파일만** 사용한다.
  - `PLAN_I_RESULT_DRIVEN_20261205.md`의 `NEWI-36` 초안에 언급된 `DBC, TIP, SHY`는 승인 11종 외 ETF(`EQUITY_SOURCES.md` `RIGHTS_HOLD`)이므로 **전면 제외**하고, 승인 11종 내부의 4개 거시 버킷으로 매핑한다. `US-XTREND-V5` 보존 33종 ETF, 미국 개별주, 한국 ETF, 외부 거시·Cboe 파일은 0건 사용한다.
- **가족 1 · `NEWI-36` (`ANTI-CONC-ALLWEATHER-TREND-US`, 전천후 4사분면 리스크패리티 + 버킷 캡, 12셀):**
  - 가설: 승인 11종 내 4개 거시 버킷 — ① 성장(`SPY, QQQ`), ② 장기 디플레(`TLT`), ③ 인플레·실물(`GLD`), ④ 중기 금리·신용 안정(`IEF, LQD`) — 에 버킷 내부 63세션 실현 공분산을 반영한 버킷별 변동성 기반 역변동성 리스크패리티(버킷 간 역변동성 가중)를 적용하되, 중기 추세 틸트(상승 버킷 `1.5`, 하락·보합 버킷 `0.5`)와 단일 버킷 비중 상한(`bucket_cap ∈ [0.35, 0.50]`)을 워터필링(water-filling)으로 강제하면, 저변동 채권 쏠림과 주식 단일 연도 집중을 동시에 억제하고 2008·2018 약세장에서 SPY 대비 하방 방어를 달성한다.
  - 비중복: `registry.jsonl`(275건)에 `NEWI-36`·`ALLWEATHER` 일치 0건. 레인 L `NEWI-35`(SPY 60% 코어+모멘텀 데드밴드), 레인 N `NEWI-42`(추세 확산폭+VIX/금리곡선 이진 전환), 레인 Q `NEWI-43`(SPY 60% 코어+VIX/10Y 로지스틱)과 달리 **4사분면 버킷 리스크패리티 + 상한 워터필링 + 추세 틸트** 구조다.
- **가족 2 · `NEWI-09` (`US-VOLSTATE-SOFTMAX-100`, 순수 변동성 백분위 소프트맥스 상시 100%, 16셀):**
  - 가설: 기각된 `#254 US-VOLSTATE-V1`(1/9 슬롯 현금 대기, 평균 노출 42%로 SPY 열위·순환이동 실패)의 저노출 실패 원인을 해소하기 위해, 추세 신호를 전혀 쓰지 않고 승인 11종 ETF 각각의 최근 252세션 실현변동성 경험적 백분위 `P_i(t) ∈ (0, 1)`에 `softmax(-τ · P_i(t))`를 적용해 **상시 100% 연속 배분**(격주 리밸런싱)하면, 상대적으로 변동성이 안정된 자산으로 비중을 부드럽게 이동시키면서도 상시 투자 노출을 유지한다.
  - 비중복: `registry.jsonl`(275건)에 `NEWI-09`·`SOFTMAX` 일치 0건. `#254 US-VOLSTATE-V1`(이진 현금 대기 42% 노출) 및 `NEWG-US-07`(`1/RV^2 × TrendScore`)과 달리 추세 없는 순수 변동성 백분위 소프트맥스 상시 100% 배분이다.
- **가족 3 · `NEWI-12` (`US-ONID-MIDTERM-TILT`, 중기 누적 오버나이트−장중 괴리 상시 100% 틸트, 16셀):**
  - 가설: 기각된 `#252 US-ONID-V3`(3종 ETF 일간·단기 이진 현금 대기, 비가장자리 EV 16.9bp 비용 잠식)의 고회전 실패 원인을 해소하기 위해, 승인 11종 ETF의 중기(20~60세션) 누적 오버나이트−장중 로그수익률 괴리 `Σ(r_ON − r_ID)` 횡단면 상위 3종에 격주~6주 주기로 **상시 100% 균등 배분**하면, 회전율을 대폭 낮추면서 중기 수급 괴리 횡단면 프리미엄을 포착한다.
  - 비중복: `registry.jsonl`(275건)에 `NEWI-12` 일치 0건. `#252 US-ONID-V3`(3종 ETF 이진 현금 대기) 및 `#244 KR-ONID`(한국 ETF)와 대상 유니버스(승인 11종 횡단면), 보유 주기(10~30세션), 상시 100% 포트폴리오 구조가 실질적으로 다르다.
- **지위 및 상관 한계:** 세 가족 모두 미국 승인 11종 ETF 노출을 공유하므로 기존 가족(`NEWI-35/42/43`, `#252`, `#254`) 및 세 가족 상호 간 실측 일별 수익률 상관 `|ρ| < 0.5`는 **확인 안 됨**이다(총괄 실행 후 JSON의 `winner_base_daily_nav`로 사후 대조). 본 실행은 포트폴리오 비중 TRAIN 진단이며 거래별 PF·EV·Wilson, 무작위·순환이동 귀무검정, 전역 다중검정 보정(RC/SPA/DSR/Bonferroni), 2022년 약세장, 미사용 ETF 코호트, 공식 `codex3` 재현을 포함하지 않으므로 전량 `TRAIN_ONLY_NOT_G`로 한정한다.

## 2. 입력, 스테이징, 하드 컷오프 및 사전 데이터 품질 규약

- **단일 물리 분리 TRAIN 파일 및 스테이징 레이아웃:**
  - 원천 경로: `$TRADING_DATA_DIR/cache/orderblock/train_split/2018-10-26/us_design_etf.parquet`
  - 스테이징 경로(`--data-root`): `$TRADING_DATA_DIR/aws_sprint/t/raw/` 아래에 심볼릭 링크 없이 정규 파일로 복사한 `cache/orderblock/train_split/2018-10-26/us_design_etf.parquet`와 `MANIFEST.csv`(`key,size_bytes,sha256`, 키 접두사 `raw/`)를 배치한다.
  - 고정 파일 명세: 키 `raw/cache/orderblock/train_split/2018-10-26/us_design_etf.parquet`, 크기 `1,191,630` 바이트, 물리 행 수 `51,226`, SHA-256 `3c5a244f6d7d2870b1de529b5f6f3ef9aa0502ac77396b90152f0602ed1acbe2`.
- **무결성 및 경로 봉쇄(fail-closed):**
  - `TRADING_DATA_DIR`는 `/home/noroot/CODE/Coin_Trade/trading_data`와 정확히 일치해야 하며, `--data-root`와 `--out`은 `research_paths` 경로 가드로 저장소 데이터 루트 내부임을 검증한다(`--out`은 `--data-root` 외부의 신규 `.json` 경로여야 하며 기존 파일 덮어쓰기 거부).
  - `MANIFEST.csv`와 대상 Parquet 파일은 `O_NOFOLLOW`로 심볼릭 링크를 차단하고 크기 상한을 걸어 정규 파일 바이트 스냅샷으로 1회 읽는다. `MANIFEST.csv` 헤더(`key,size_bytes,sha256`), 빈 키·중복 키 부재, 고정 키의 크기·SHA-256 일치, 실제 파일 바이트 크기·SHA-256 일치를 모두 검증한 뒤 **검증된 동일 바이트 버퍼에서만** Parquet을 디코딩한다.
- **하드 컷오프 및 사전 데이터 품질(QA) 규약 (동결 후 수정 금지):**
  - Parquet 스키마의 `date` 열은 타임존 없는 `timestamp[ns]`여야 하며, 물리 행 수가 정확히 `51,226`이어야 한다.
  - 읽기 열은 `["date", "ticker", "open", "close", "adj_close"]`로 고정하고 Parquet 필터 `date <= 2018-10-26`을 강제한다. 필터 후 행 수가 `51,226`과 다르거나 `date`에 결측(`NaT`), 비자정 시각, `2018-10-26` 초과 날짜가 1건이라도 있으면 즉시 중단한다.
  - **0값·결측·비유한 처리 규약 (사전 실측 확인 + 실행 시 재강제):**
    - 2026-12-06 사전 QA 점검(TRAIN 물리 분리 파일 내부 전용, 수익률·전략 성과 미산출)에서 `us_design_etf.parquet`의 전 `51,226`행 중 `open/close/adj_close`의 결측(`NaN`) `0`건, 비양수(`<= 0`) `0`건, 비유한(`±inf`) `0`건, 중복 `(date, ticker)` `0`건, 공통 구간(`2004-11-18 ~ 2018-10-26`, `exchange_calendars == 4.13.4` XNYS `3,510`세션 × 11종) 누락 `0`건, 전체 사용 변동성 창(`10, 20, 40, 60, 63`세션) 및 `NEWI-36` 4버킷 `sigma_B` 중 비양수·비유한(`<= 0`) `0`건임을 확인했다.
    - 이에 따라 보간·전방채움·0대입을 일절 허용하지 않는다. 실행 시 ① 티커 집합 불일치(`set(ticker) != set(SYMBOLS)`), ② 중복 `(date, ticker)`, ③ `open/close/adj_close` 또는 조정 시가 `open * (adj_close / close)` 중 결측·비유한·`<= 0` 값 존재, ④ 공통 구간(`2004-11-18 ~ 2018-10-26`) XNYS 4.13.4 전 세션(3,510일)과 인덱스 불일치 또는 피벗 결측, ⑤ 신호 계산 중 표준편차 `<= 0`·비유한·결측 또는 목표 비중 음수/합 `!= 1`이 1건이라도 발생하면 **전 가족 즉시 fail-closed 중단(종료 코드 2)**한다.
    - 출력 JSON의 `data_quality`에 `physical_rows`, `filtered_rows`, `common_sessions`, `symbols_count`, `null_or_nonpositive_prices`, `nonfinite_prices`, `duplicate_rows`, `zero_vol_windows`(키 `"10", "20", "40", "60", "63", "newi36_buckets"`별 비양수·비유한 창 수 딕셔너리)를 집계 기록한다.

## 3. 가족별 인과적 신호, 비중 공식 및 격자

공통 구간은 `START = 2004-11-18`(인덱스 `0`) ~ `CUTOFF = 2018-10-26`(인덱스 `final = 3509`, 총 `3,510` XNYS 세션)이며, 모든 신호는 세션 `t` 종가까지 확정된 `open, close, adj_close`만 사용한다(`t` 이후 데이터 참조 금지).
일간 단순 총수익률 `r[s, i] = adj_close[s, i] / adj_close[s - 1, i] - 1` (`s >= 1`). 모든 가족에서 마지막 예정 신호는 `day <= final - 2`로 제한하여 기본 체결(`day + 1`)이 강제 청산일(`final`)과 겹치지 않게 하며, 한 봉 지연 경로에서 `day + 2 >= final`인 주문은 생성하지 않는다.

### 3-1. `NEWI-36` (`ANTI-CONC-ALLWEATHER-TREND-US`, 12셀: `T36-01`..`T36-12`)
- **4개 거시 버킷 (승인 11종 중 6종 사용, 비사용 5종 비중 0):**
  - `B0` 성장: `["SPY", "QQQ"]`
  - `B1` 장기 디플레: `["TLT"]`
  - `B2` 인플레·실물: `["GLD"]`
  - `B3` 중기 금리·신용: `["IEF", "LQD"]`
- **신호 일정 및 준비 기간:** 공통 준비 기간 `252`세션(최대 `trend_lookback = 252`). 최초 신호는 인덱스 `252` 종가이며 이후 `10` XNYS 세션마다(`np.arange(252, len(dates) - 2, 10)`) 목표 비중을 계산한다.
- **종가 `t` 비중 산출 (`trend_lookback = L`, `bucket_cap = c`, 고정 `vol_window = 63`):**
  1. 각 활성 ETF `i`의 최근 63세션 단순 수익률 표본표준편차 `vol_i(t) = std(r[t - 62 .. t, i], ddof=1)` (`vol_i(t) > 0`·유한 필수).
  2. 버킷 `B` 내부 비중: `u_i(t) = (1 / vol_i(t)) / sum_{j ∈ B} (1 / vol_j(t))` (단일 ETF 버킷은 `1.0`).
  3. 버킷 `B`의 63세션 포트폴리오 변동성: 창 `s ∈ [t - 62 .. t]`의 버킷 일간 수익률 `r_B[s] = sum_{j ∈ B} u_j(t) * r[s, j]`의 표본표준편차 `sigma_B(t) = std(r_B[t - 62 .. t], ddof=1)` (`sigma_B(t) > 0`·유한 필수).
  4. 버킷 `B`의 `L`세션 추세 수익률: `M_B(t) = sum_{j ∈ B} u_j(t) * (adj_close[t, j] / adj_close[t - L, j] - 1)`. 추세 배수 `mult_B(t) = 1.5` (`M_B(t) > 0`), `0.5` (`M_B(t) <= 0`).
  5. 원시 버킷 점수 `raw_B = mult_B(t) / sigma_B(t)` (`> 0`).
  6. **단일 버킷 상한 `c` 워터필링 투영:** 미고정 집합 `F = {0, 1, 2, 3}`, 고정 비중 `w_B = 0`, 잔여 비중 `R = 1.0`으로 시작한다. 반복(최대 4회)마다 미고정 버킷에 `p_B = R * raw_B / sum_{k ∈ F} raw_k`를 배분하고, `p_B > c + 1e-15`인 버킷이 있으면 해당 버킷들을 `w_B = c`로 고정해 `F`에서 제거하고 `R = 1.0 - sum_{k ∉ F} w_k`로 갱신한 뒤 반복한다. 초과 버킷이 없으면 `F`의 모든 `B`에 `w_B = p_B`를 확정한다(`c >= 0.35 > 0.25`이므로 최대 3회 내 수렴하며, 부동소수점 허용오차 포함 `0 <= w_B <= c + 1e-15`, `|sum_B w_B - 1.0| <= 1e-12`를 강제한다).
  7. 최종 ETF 목표 비중: `target[i] = w_B * u_i(t)` (비사용 5종은 `0.0`).
- **격자 (3 × 4 = 12셀):** 축 0 `trend_lookback ∈ [63, 126, 252]` × 축 1 `bucket_cap ∈ [0.35, 0.40, 0.45, 0.50]`. 행 우선(`trend_lookback` 외곽, `bucket_cap` 내부) ID `T36-01`..`T36-12`. 내부점 2칸: `T36-06 (126, 0.40)`, `T36-07 (126, 0.45)`.

### 3-2. `NEWI-09` (`US-VOLSTATE-SOFTMAX-100`, 16셀: `T09-01`..`T09-16`)
- **대상:** 승인 11종 ETF 전체(`SYMBOLS`).
- **신호 일정 및 준비 기간:** 공통 준비 기간 `311`세션(최대 `vol_window = 60` 수익률 창 완료 인덱스 `60` + `pct_window = 252` 백분위 창 `251` = 인덱스 `311`). 최초 신호는 인덱스 `311` 종가이며 이후 고정 `10` XNYS 세션마다(`np.arange(311, len(dates) - 2, 10)`) 목표 비중을 계산한다.
- **종가 `t` 비중 산출 (`vol_window = W`, `tau = τ`, 고정 `pct_window = 252`, `rebal_step = 10`):**
  1. 각 세션 `s >= W`·각 ETF `i`의 실현변동성 `RV[s, i] = std(r[s - W + 1 .. s, i], ddof=1)`.
  2. 창 `V = RV[t - 251 .. t, i]`(길이 252)의 모든 원소는 유한 양수여야 한다(위반 시 fail-closed 중단).
  3. 동률 대칭 중간순위 경험적 백분위: `P_i(t) = (count(V < RV[t, i]) + 0.5 * count(V == RV[t, i])) / 252.0`.
  4. 수치 안정 소프트맥스(추세 신호 미사용): `z_i = -τ * P_i(t)`, `target[i] = exp(z_i - max_j z_j) / sum_k exp(z_k - max_j z_j)`.
- **격자 (4 × 4 = 16셀):** 축 0 `vol_window ∈ [10, 20, 40, 60]` × 축 1 `tau ∈ [1.0, 2.0, 4.0, 8.0]`. 행 우선(`vol_window` 외곽, `tau` 내부) ID `T09-01`..`T09-16`. 내부점 4칸: `T09-06 (20, 2.0)`, `T09-07 (20, 4.0)`, `T09-10 (40, 2.0)`, `T09-11 (40, 4.0)`.

### 3-3. `NEWI-12` (`US-ONID-MIDTERM-TILT`, 16셀: `T12-01`..`T12-16`)
- **대상:** 승인 11종 ETF 전체(`SYMBOLS`).
- **신호 일정 및 준비 기간:** 공통 준비 기간 `60`세션(최대 `lookback = 60`, `s = 1..60` 합산 완료 인덱스 `60`). 각 셀은 자신의 `rebal_step`에 따라 `np.arange(60, len(dates) - 2, rebal_step)`로 신호일을 생성한다(전 셀 최초 신호일 인덱스 `60` 동일).
- **종가 `t` 비중 산출 (`lookback = L`, `rebal_step = step`, 고정 `top_k = 3`):**
  1. 각 세션 `s >= 1`·각 ETF `i`의 총수익률 로그분해:
     - 일간 총로그수익률: `r_tot[s, i] = ln(adj_close[s, i] / adj_close[s - 1, i])`
     - 장중 로그수익률: `r_id[s, i] = ln(close[s, i] / open[s, i])`
     - 배당·분할 조정 오버나이트 로그수익률: `r_on[s, i] = r_tot[s, i] - r_id[s, i]`
     - 일간 오버나이트−장중 괴리: `spread[s, i] = r_on[s, i] - r_id[s, i] = r_tot[s, i] - 2.0 * r_id[s, i]`
     *(이 분해는 `s <= t`의 실현 가격만 사용하며 `s` 이후 배당·분할 조정 인자가 분자·분모에서 항등 상쇄되므로 종가 `t` 시점에 엄격 인과적이다. 다만 11종 전체의 실제 배당·분할 현금장부 및 배당락 시점과의 완전 일치는 미확인이다.)*
  2. 중기 누적 괴리 점수: `score[t, i] = sum_{s = t - L + 1}^{t} spread[s, i]` (전 11종 유한 필수, 위반 시 fail-closed).
  3. 횡단면 상위 `top_k = 3` 균등 배분: 11종을 `(-score[t, i], symbol_name)` 순으로 결정론적 정렬(동률 시 티커 알파벳 오름차순)해 상위 3종에 각 `1/3`, 나머지 8종에 `0.0`을 배정한다.
- **격자 (4 × 4 = 16셀):** 축 0 `lookback ∈ [20, 30, 45, 60]` × 축 1 `rebal_step ∈ [10, 15, 21, 30]`. 행 우선(`lookback` 외곽, `rebal_step` 내부) ID `T12-01`..`T12-16`. 내부점 4칸: `T12-06 (30, 15)`, `T12-07 (30, 21)`, `T12-10 (45, 15)`, `T12-11 (45, 21)`.

## 4. 체결, 비용 회계, 성과 지표 및 진단 통과 기준

- **회계 단위 및 체결 (`NEWI-35 R2` · `레인 Q`와 완전 동일):**
  - 총수익 회계 단위로서 종가는 `adj_close`, 체결 시가는 `open * (adj_close / close)`를 사용한다(11종 전체의 실제 배당·분할 현금장부와 사후 총수익 환산의 정확한 일치는 미확인).
  - 신호 종가 `t`에서 목표 비중을 고정하고, `base`·`cost_2x`는 `t + 1` 시가, `delay_1bar`는 `t + 2` 시가에 체결한다.
  - 최초 체결 전 NAV는 `1.0`이며, 최초 진입부터 최종 세션(`2018-10-26`, 인덱스 `final`) 시가 강제 청산까지 상시 100% 투자한다.
- **차감식 비용 모델 및 고정점 재조정:**
  - 편도 비용: `base` `10 bp` (`0.001`), `cost_2x` `20 bp` (`0.002`), `delay_1bar` `10 bp` (`0.001`).
  - 최초 진입: `desired = target / (1 + fee)`, `traded = sum(desired)`.
  - 리밸런싱: 체결 직전 평가액 `current = shares * open[i]`, `nav = sum(current)`, `w = current / nav`에 대해 초기값 `remaining_0 = 1.0`에서 `remaining_{k+1} = 1 - fee * sum(|remaining_k * target - w|)` 고정점 반복(최대 32회, 절대 오차 `<= 1e-13`, 미수렴 시 fail-closed)으로 비용 차감 후 순자산 `updated * nav`를 구하고 `desired = target * (updated * nav)`, `traded = sum(|desired - current|) / nav`를 계산한다.
  - 최종 강제 청산(`final` 시가): `nav[final] = (shares @ open[final]) * (1 - fee)`.
  - 연환산 단방향 회전율: `(sum(traded) + 1.0) / 2.0 * 252.0 / (len(dates) - first)` (최초 진입과 최종 청산 포함).
- **SPY 벤치마크 및 보고 지표:**
  - 각 셀·시나리오마다 전략의 최초 체결 시가(`first`)에 SPY를 매수하고 최종 강제 청산 시가(`final`)에 동일 편도 비용 `fee`로 매도하는 SPY 매수·보유 벤치마크를 산출한다.
  - 성과 요약은 전략·SPY 모두 최초 신호일 `days[0]`부터 최종 청산일 `final`까지(`nav[days[0]:]`, `bench[days[0]:]`) 구간을 기준으로 계산한다.
  - 모든 44셀 × 3경로에 대해 `net_return`, `max_drawdown`, `annual_return`(연도별 `연말 NAV / 직전 연말 NAV - 1`, 첫해 분모 `1.0`, 2018년은 `2018-10-26` 시가 청산 기준 부분연도), `annual_positive_gain_share`(양의 연간 NAV 증가액 합 대비 각 연도 몫, 양의 증가액 합이 `0`이면 `null`), `max_annual_positive_gain_share`(동일 기준 최댓값, 합이 `0`이면 `null`), `spy`, `bear_relative`(`2008`·`2018` 모두 `전략 연수익 - SPY 연수익`), `annualized_turnover`, `reallocations`, `first_fill`, `last_fill`을 보고한다.
  - 각 가족의 승자(기본 경로 `net_return` 내림차순, ID 오름차순)에 대해 `days[0]`부터 `2018-10-26`까지의 일별 NAV(`winner_base_daily_nav`)를 JSON에 포함한다.
- **가족별 진단 통과(`diagnostic_pass`, 6개 조건 동시 충족):**
  1. `interior`: 승자가 격자 내부점(`0 < row < n_rows - 1` 및 `0 < col < n_cols - 1`).
  2. `positive`: 승자 기본 경로 `net_return > 0`.
  3. `flatness`: 승자 제외 무어 이웃(최대 축 거리 1) 중 `base.net_return >= 0.5 * 승자 base.net_return` 비율 `>= 0.70`.
  4. `cost`: 승자 `cost_2x.net_return > 0`.
  5. `delay`: 승자 `delay_1bar.net_return > 0`.
  6. `bear`: 승자 기본 경로에서 `2008` 및 `2018` 모두 `bear_relative >= 0` (SPY 대비 열위 없음).

## 5. 분모 예약, 합성 검증 및 실행 인계

- **분모 단일 예약 (`+44`):** 본 사전등록이 독립 사전검토 PASS 후 동결되는 즉시 분모 **`+44`**(`NEWI-36` +12, `NEWI-09` +16, `NEWI-12` +16)를 단일 예약한다. 3개 시나리오(`base`, `cost_2x`, `delay_1bar`)는 동일 셀의 강건성 검증이므로 분모 중복 산입은 0이다. 실행 실패·중단·기각 시에도 예약 분모 `+44`는 차감하지 않는다.
- **합성 검증 및 독립 코드리뷰:** 동결 후 구현한 러너(`lane_t_us_etf.py`)에 대해 ① 3가족 수기 공식·경계·워터필링 캡·소프트맥스·ON-ID 분해 정확성, ② 원시 가격 미래 변조 시 3가족 목표 비중·NAV 접두 불변성(인과성) 및 `NEWI-12` 미래 배당·분할 조정 인자 불변성, ③ `t + 2 >= final` 지연 주문 생략, ④ 컷오프 초과·비자정·결측·0값·음수·중복·세션 누락·`vol == 0` fail-closed 차단, ⑤ `MANIFEST.csv` 해시·중복·변조·심볼릭 링크 차단 및 경로 탈출·덮어쓰기 차단, ⑥ 동결 PREREG SHA-256 검증을 합성 테스트(`test_lane_t_us_etf.py`)로 전수 통과시키고 별도 독립 코드리뷰 PASS를 받는다.
- **실제 TRAIN 미실행:** 본 레인 T는 실제 TRAIN을 실행하지 않으며, 입력 스테이징(`$TRADING_DATA_DIR/aws_sprint/t/raw/`) 완료 후 `REPORT_T_HANDOFF_20261206.md`에 총괄 1회 실행 명령과 기대 출력·예약 분모 `+44`를 인계한다.

```prereg-json
{"profile":"plan_i_us_lane_t","cutoff":"2018-10-26","start":"2004-11-18","symbols":["DIA","EEM","EFA","GLD","IEF","IWM","LQD","MDY","QQQ","SPY","TLT"],"newi36_buckets":{"growth":["SPY","QQQ"],"deflation":["TLT"],"inflation":["GLD"],"stability":["IEF","LQD"]},"newi36_trend_lookbacks":[63,126,252],"newi36_bucket_caps":[0.35,0.4,0.45,0.5],"newi36_vol_window":63,"newi36_rebal_step":10,"newi09_vol_windows":[10,20,40,60],"newi09_taus":[1.0,2.0,4.0,8.0],"newi09_pct_window":252,"newi09_rebal_step":10,"newi12_lookbacks":[20,30,45,60],"newi12_rebal_steps":[10,15,21,30],"newi12_top_k":3,"settings":44,"entry_bp":10,"exit_bp":10,"cost_multiplier":2,"delay_bars":1,"bear_years":[2008,2018],"scope":"TRAIN_ONLY_NOT_G"}
```
