# R50 후보 A 초안 — UM 오더블록 재방문 전 거래량 고갈

상태: **superseded draft. 등록·실행 금지.** 사용자가 이후 고른 origin-volume 후보로 교체된 가설이며 테스트·데이터 접근·성과 검토를 하지 않았다. 이 파일은 초안 이력 보존용이다.

## 1. 가설과 기존 시도와의 경계

가설: 4시간 BOS-origin 오더블록에 가격이 처음 닿기 전, 직전 3개의 완료 1시간봉 평균 거래량이 그보다 앞선 20개 완료 1시간봉 거래량 중앙값의 절반 이하라면, 반대 방향 참여가 약해진 상태에서 첫 재방문 반응이 나타나므로 첫 재방문 중앙값 회복 setup의 OOS 목표 선도달과 비용 후 기대값이 R14 기준선보다 높을 수 있다.

이것은 OHLCV `volume`만 쓰는 종속 진단 필터이며 독립 전략·독립 증거로 세지 않는다. R18은 BOS 원점봉의 상대 거래량을 matched-candle 공변량으로 다뤘고, R30은 재방문봉 taker-buy quote 비율, R38은 접근 가격감속을 다룬다. R50은 **첫 재방문 직전의 세 봉 동안 방향 구분 없이 측정한 base-volume 고갈**을 묻는다. 측정 시점과 질문이 다르지만, R18/R30 및 R38과 넓은 거래량·접근행동 연구군을 공유하므로 새 core edge라는 주장은 금지한다. 거래량 감소는 매도/매수 소진일 수도 있고 단순한 유동성 부족일 수도 있다.

## 2. 고정 자료·코호트·기간

- 입력은 저장소 내부 `TRADING_DATA_DIR/external/crypto/binance/um_klines_1m/<SYMBOL>/<YYYY-MM>.parquet`와 같은 코호트의 `um_fundingRate`, `um_markPriceKlines_1m`만 사용한다. 가격·호가 API, 다운로드, 계정 사용은 없다.
- 고정 심볼은 2022-01부터 2022-12까지 매월 UM 1분봉 manifest 경로가 존재한 23개다: `1000SHIBUSDT, AAVEUSDT, ADAUSDT, ATOMUSDT, AVAXUSDT, BCHUSDT, BNBUSDT, BTCUSDT, CRVUSDT, DOGEUSDT, DOTUSDT, ETCUSDT, ETHUSDT, FILUSDT, HBARUSDT, LINKUSDT, LTCUSDT, NEARUSDT, RUNEUSDT, SOLUSDT, TRXUSDT, UNIUSDT, XRPUSDT`.
- 같은 23개 각각에 대해 2022-01~2026-05 월별 manifest 파일명이 53/53 존재함을 metadata-only로 확인했다. 심볼 목록 SHA-256은 `be398e605a07328080186e5b8c643b1f8a63f6727ce097cd8a6f063d386eb8f3`, 1,219개 cutoff 범위 manifest 레코드 지문은 `7492761c3391921920548bfb08d3b4536b3c0c2f0d1703130c38ad576ca6e5bf`다. manifest 기대 행 합계는 53,339,040, 바이트 합계는 2,284,389,916이다. 이 값은 파일명·manifest 메타데이터만 요약하며 봉 연속성이나 공식 Binance 원본 동일성을 증명하지 않는다.
- 시계열 입력 시작은 2022-01-01 00:00:00 UTC, exclusive cutoff는 2026-06-01 00:00:00 UTC다. `open_time >= cutoff` 자료는 파일을 열지 않는다. 2026-06-01 이후 가격·펀딩·마크 행은 일절 사용하지 않는다.
- 60/40 chronological split은 고정 UTC 경계 `2024-09-01 00:00:00`다. TRAIN은 2022-01-01~2024-08-31, OOS는 2024-09-01~2026-05-31이다. TRAIN은 고정 규칙의 기초 점검/표본 설명에만 쓰며 어떤 수치도 보고 threshold를 조정하지 않는다. OOS는 한 번만 산출한다. OOS 진입 신호는 2024-09-01 이후에 새로 확정된 zone에서만 나오며, 경계 이전 zone/position은 OOS로 넘기지 않는다. 이전 봉은 지표 warmup용으로만 읽고 점수에 넣지 않는다.
- 공식 Vision 약관의 비상업 개인 과거백테스트 허용은 기존 보고서로 확인했다. 공식 `.CHECKSUM` sidecar 값과 일별/월별 원본-로컬 변환 계보는 확인하지 못했다. 실행은 탐색자료 범위에 한정하며, 이를 출처·무결성 G gate 통과로 해석하지 않는다.

## 3. 봉 생성·무결성·사전검사

- 각 월별 1분 Parquet은 실행 직전 내부 `MANIFEST.csv`의 `path, rows, bytes, sha256, date_range`와 대조한다. 대상 1,219개 파일의 현재 byte count/SHA가 기존 metadata와 하나라도 다르면 봉 행 읽기 전에 전체를 중단한다. manifest subset 지문도 실행 입력 지문으로 기록한다.
- 필수 1분 열은 `open_time, open, high, low, close, volume`이다. `open_time`은 유한한 정수 UTC epoch milliseconds, 정렬·고유, 1분 경계여야 한다. OHLC 관계가 유효하고 가격이 양수이며 volume은 유한·비음수여야 한다. 결측·중복·비정렬은 조용히 제거하지 않고 손상으로 기록한다.
- 1시간 및 4시간 봉은 각각 60개/240개의 연속 1분 행으로 재집계한다. 구성분 수가 부족한 봉은 `incomplete`로 표시한다. 모든 계산은 시간 연속 완성 segment 안에서 수행하며 segment gap을 넘어 ATR, pivot, 23봉 feature, retest, 보유를 이어 붙이지 않는다. OOS 신호 진입·청산 데이터가 cutoff 또는 연속성 gap에 걸리면 우측 검열한다.
- manifest SHA는 내부 파일과 내부 목록의 일치 검사다. 공식 upstream object checksum을 대신하지 않는다. 새 가격행을 읽기 전에 위 사전등록과 synthetic tests가 고정되어야 한다.

## 4. zone·signal·volume rule — 하나의 고정 설정

- zone 생성은 기존 `crypto.r4_zones(completed_4h_segment, "bos_origin")`의 고정 구현/hash를 호출한다. 방향은 확정된 4h BOS, origin은 구현이 고정한 직전 반대색 봉, zone 범위는 origin 4h 봉의 high/low, ATR14는 BOS 신호 시점까지의 완성 4h봉만 쓴다. `crypto.py` hash를 prereg와 실행 fingerprint에 기록한다.
- 4h zone은 생성 4h봉 종료 후 같은 시각에 시작하는 1h봉에서 활성화한다. 정확한 시간 정렬이 없으면 zone을 `unaligned`로 센다. 심볼당 활성 zone 1개, 포지션 1개만 허용한다. 활성 zone/포지션 중 발생한 새 zone은 버린다. 발생 후 24개의 완료 1h봉 안에 닿지 않으면 만료한다. 재진입은 없다.
- 첫 retest는 가격 low/high가 zone `[low, high]`와 처음 겹치는 완료 1h봉 `i`다. 롱은 touch 봉에서 `low <= zone.low`면 무효화 우선, 아니면 `close > midpoint`여야 확인된다. 숏은 `high >= zone.high`면 무효화 우선, 아니면 `close < midpoint`여야 확인된다. 확인 실패, 무효화, 지연 진입 불가와 volume 거부 모두 해당 zone을 소진한다. 두 번째 touch나 다른 zone으로 대체하지 않는다.
- volume 신호는 touch 봉 `i`가 완료된 뒤 계산한다. 최근 3개는 인덱스 `i-3, i-2, i-1`, 기준 20개는 `i-23..i-4`이며 touch봉 `i`는 두 집합 어디에도 포함하지 않는다. `recent_mean = mean(volume[i-3:i])`; `reference_median = median(volume[i-23:i-3])`; `ratio = recent_mean/reference_median`. 오직 `ratio <= 0.50`이면 통과한다. 경계값 포함, 반올림 없음, alternate quote-volume 없음.
- 그 23개 봉 중 하나라도 없거나 불완전·비연속·비유한이거나, reference median≤0이면 해당 event는 `volume_window_unscorable`이다. 이를 filter fail로 처리하지 않고 분모와 원인 수를 따로 보고한다. 유효 ratio가 0.50을 넘으면 `filter_fail`이다. 필터 거부 zone은 소비된다.
- 비교군: 같은 zone lifecycle·같은 touch·같은 midpoint reclaim을 적용한 전체 R14 baseline, R50 filter pass, R50 filter fail에 대한 R14 counterfactual 성과를 모두 계산한다. 이로써 표본 제거만으로 개선이 만들어지는지 확인한다. threshold나 zone 정의를 결과에 맞춰 바꾸지 않는다.

## 5. 체결·장벽·비용·펀딩

- base signal은 touch 1h봉 마감 확인 뒤 다음 1h봉 시가에서 진입한다. entry가 stop 반대편으로 gap되었거나 risk≤0이면 체결하지 않는다. 1h ATR이 아니라 BOS 시점 zone ATR14로 `stop = distal zone ±0.10×ATR14`; `target=0.50R`를 고정한다. 24개 보유 1h봉 안에 경계가 없으면 다음 1h봉 시가로 time exit한다. 이 exit open이 cutoff/gap 밖이면 우측 검열이다.
- OHLC 내 stop/target 순서는 알 수 없으므로 같은 봉 양쪽 터치는 stop 우선이다. stop gap은 open에서 보수적으로 체결한다. target/stop 가격을 임의 보간하지 않는다.
- 기본 왕복비용은 편도 수수료 4bp+슬리피지 2bp, 총 12bp다. 2배 비용 스트레스는 편도 8bp+4bp, 왕복 24bp다. 1봉 지연 스트레스는 신호 후 다음 시가가 아니라 그 다음 1h 시가 진입이며 stop은 zone distal ±0.10×같은 BOS ATR, target은 새 entry 기준 0.50R로 재계산한다. delayed entry가 stop을 넘었거나 risk≤0이면 그 진입을 건너뛴다.
- 펀딩은 해당 심볼의 기존 UM 실제 funding-rate settlement timestamp/rate로 계산하고 mark price가 있으면 settlement 직전 mark close를 사용한다. 기존 loader가 mark를 찾지 못해 같은 직전 분의 UM 거래 봉 close로 대체한 경우는 `mark fallback`으로 별도 센다. 이 fallback은 실제 mark가 아니므로 fallback 사용률을 공개하고 mark가 없다는 한계가 결과에 남는다. 둘 다 없거나 보유 중 필요한 settlement 누락/coverage gap/same-hour ordering 불명은 net return 미판정으로 둔다. `funding_order_policy="fail_closed"`로 고정하며 손실 방향으로 임의 대입하지 않는다. M2의 OHLC barrier 결과와 funding-scored net return 표본을 분리한다.

## 6. 판정·통계 출력 계획

- 단일 primary OOS 비교는 R50 pass cohort 대 전체 R14 baseline의 (a) target-first M2 차이, (b) funding-scored fee-adjusted 기대값 차이다. R50 pass 자체의 OOS 성과 및 R14 baseline 성과를 각각 함께 보고한다. filter-fail counterfactual은 진단으로 분리한다.
- 모든 군에서 first-touch 수, 23봉 window 유효/미판정, filter pass/fail, midpoint 통과/거부, 체결·gap skip·우측검열, completed trade 수, funding unscorable 수를 공개한다. M2는 전체 적격 신호 분모와 95% Wilson 구간, net EV, win rate, PF, cumulative return, MDD, annualized Sharpe를 산출한다. N<200이면 수익 후보로 해석하지 않는다.
- OOS 결과는 심볼별, 연도별, BTC 4h EMA200 위/아래 regime별로 보고한다. BTC regime은 신호 시점 이전 가장 최근 완료 4h봉으로 정하고, 전략 filter에는 쓰지 않는다. 2022 bear-state를 G 통과로 주장하지 않으며 2018 부재는 그대로다.
- block bootstrap: OOS UTC 30일 달력 블록을 모든 심볼 동시 단위로 재표집해 cross-symbol 동조를 보존한다. seed `50050`, 10,000 replicate, OOS pass-minus-baseline M2 및 net EV 차이의 percentile 95% CI를 기록한다. 비용·funding 미판정 거래는 net EV bootstrap에서 제외하지 말고 점수불가 비중을 별도 노출한다. bootstrap CI는 탐색 불확실성이지 승인 증거가 아니다.
- 우연 선택 진단: valid OOS baseline setup별 volume pass/fail label을 심볼×연도 층 안에서 pass 수를 보존해 200회 permutation하고, 심볼별 시간순 setup label을 임의의 비영(非零) offset으로 순환 이동하는 null을 1,000회 시행한다. 고정 seed는 각각 `50051`, `50052`; 관측 pass-minus-baseline M2 및 EV uplift가 null 분포에서 어디에 위치하는지 기술한다. 이는 전체 과거 연구의 다중검정 보정이 아니다.
- 공유 `TRAIN_TRIALS.csv`는 열거나 쓰지 않는다. 따라서 전체 누적 시도 수, Bonferroni/Reality Check/SPA/Deflated Sharpe 보정 p값은 확인 불가이며 주장하지 않는다. 이 한 번의 local trial만 본인 산출물에 기록한다.
- 프로젝트 후보 선별값 M2≥75%, N≥200, 비용·펀딩 후 EV≥+15bp, PF≥1.30은 참고해 전부 보고하되 기준을 바꾸거나 통과를 보장하지 않는다. 어떤 결과도 final G/core 승인, 실거래, 2018·25/29 gate 대체로 해석하지 않는다.

## 7. 단일 실행 전 필수 합성 검증

전략 실행 전에 repo-local synthetic tests에서 다음을 확인한다: 23개 cohort 정확성·중복/누락 거부, 2026-06-01 이상 row/file fail-closed, 월경계·1h/4h 재집계 연속성, feature 인덱스 `i-23..i-1` 경계와 touch 봉 제외, 0.50 inclusive threshold, median 0/NaN/negative/missing-window unscorable 분리, 미래 volume 변조 불변성, 모든 미래 OHLC 변조 시 과거 signal 불변, 4h zone이 확정 전 활성되지 않음, volume filter fail 후 zone 소비 및 재접촉 금지, midpoint 실패/zone invalidation 우선, next-open 및 delayed-open, gap rejection, same-hour stop/target stop-first, 24-bar expiry, funding missing/unordered fail-closed, cutoff censor, per-symbol/month block bootstrap deterministic seed.

합성 테스트 실패 시 실데이터를 열거나 전략 실행하지 않는다. 오류를 수정하더라도 prereg/code hash를 새로 고정하고 red-team 재검토 뒤 한 번만 시험한다. 본 등록 후 결과를 보고 같은 가설을 재실행하거나 임계값을 조정하지 않는다.

## 8. 독립 반박 결과 및 실행 상태

독립 red-team은 이 규칙이 한 차례의 종속 진단으로는 구별되지만 R18/R30/R38과 가까운 volume/approach 연구군이라고 판정했다. 따라서 R50을 신규 core나 독립 증거로 세지 않고, 거래량 저하가 유동성 부족일 수 있으며 baseline·통과·탈락 반사실 결과를 함께 제시하라는 권고를 반영했다. red-team은 데이터 행·공유 장부·테스트를 읽거나 실행하지 않았다.

이 문서는 결과를 보기 전 전략 명세로 고정한다. 실행 후에는 새 보고서에 실제 입력 해시, 연속성 audit, synthetic tests, 단일 OOS 성과, stress/null/bootstrap 수치 및 한계를 기록한다. 신규 실행 전 사전등록·코드 및 테스트 hash가 모두 fingerprint에 포함되어야 한다.

현재 상태: superseded draft; 실행 금지.
