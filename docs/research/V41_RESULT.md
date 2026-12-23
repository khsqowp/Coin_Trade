# V41 결과: CR2 나머지 팩터 PIT 재검증 (TRAIN 전용)

- 사전등록: `docs/research/V41_PREREG_cr2_pit.md`. 러너: `scratchpad/strategy_bt/harness/V41_cr2_pit.py`. 결과 JSON: `trading_data/cache/v41_train/results.json`.
- 상태: `TRAIN_ONLY_NOT_G`. 레지스트리 미기록(id 321 유지). F9 미변경. 커밋 없음.
- 패널 최대 날짜 전부 2023-11-05 (v25 O/C/Q/F/FO, v26 member, v26 OHLCV). 2023-11-06 이후 행은 열지 않음.

## 범위
- 실행: 13개 팩터 (mom07, mom14, mom28, rev03, low_vol, low_beta, liquidity, high52w, volume_surge, idio_vol, skew, max_day, downside) x 2일/7일 x long/neutral = 52 셀.
- 제외: funding, drawdown (V33 완료). basis, premium, oi_change 는 지정 패널에 현물가·프리미엄·미결제약정 입력이 없어 보류. 18개 중 13개만 실행.
- Bonferroni 분모 52, 셀별 기준 p < 0.000962 (기본 시나리오 일간 수익 평균 > 0 단측, 정규 근사).
- PIT 유니버스: 일별 멤버 9~45 (평균 41.9).

## 결과
- SCREEN (4개 시나리오 전부에서 H1·H2 양수): **0 / 52**.
- PASS (SCREEN + 기본 시나리오에서 벤치마크 상회 + 스트레스 샤프 > 0): **0 / 52**.
- BONF: **0 / 52**.
- 4개 시나리오 중 가장 많이 통과한 셀은 1개 시나리오만 H1·H2 양수. 해당 셀: mom28 2d neutral (전체 +146%, H1 +163%, H2 -6.4%), mom14 7d neutral (전체 +86%, H1 +96%, H2 -5.1%). 둘 다 H2 에서 음수.
- long-only 셀은 BTC 보유(전체 +309.7%)를 거의 모두 하회. 예: volume_surge 7d long 전체 +75%, skew 7d long 전체 +91%, downside 7d long 전체 +193%(BTC 대비 낮음, 기본 시나리오 H2 음수 다수).

## 무look-ahead 검사
- 절단 시점 2022-06-30. 입력을 자른 뒤 재계산한 PIT 멤버, 가용 마스크, 베타, 13개 팩터 점수, long·neutral 가중치가 절단 이전 912 행에서 전부 일치. 불일치 0건. **PASS**.

## 해석
- 고정 목록 효과 비교는 이번 실행 범위가 아님. 이 PIT 실행에서 살아남은 셀은 없다.
- H2 (2022-01~2023-11) 에서 대부분 셀이 음수. 2020~2021 상승장 의존 가능성이 높다.
- 다중검정 보정 후에도 통과 셀이 없으므로 이 13개 팩터는 TRAIN PIT 에서 승격 근거가 없다.
- 한계: 3개 팩터(basis, premium, oi_change) 미실행. 패널 일봉 UM 기준, BTC 벤치마크는 UM BTCUSDT. 체결은 시가 기준, 펀딩 결측은 0.

## 결론
- 13개 팩터 52 셀 모두 사전 규칙에서 실패. 레지스트리 321 의 VALIDATION_REQUIRED 상태는 유지. 기록 승격은 사용자 승인 필요.
