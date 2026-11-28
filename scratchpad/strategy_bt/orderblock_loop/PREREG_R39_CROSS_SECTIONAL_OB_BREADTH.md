# R39 사전등록 — 오더블록 동시 방향 breadth 단일 TRAIN 진단

등록일: 2026-11-26 (Asia/Seoul)  
상태: **실행 전 고정**  
실험 ID: `R39-CRYPTO-OB-CROSS-SECTIONAL-BREADTH`

## 질문과 해석 경계

고정 R14 4h `bos_origin` → 1h 첫 재방문·중앙값 회복 설정에서, target 코인과 다른 코인들의 같은 방향 R14 confirmation breadth가 target 거래의 결과와 연관되는가? 이는 R14를 그대로 쓰는 사후 적응형 TRAIN 진단이며 독립 전략, OOS 증거, 인과효과 또는 G 승인으로 해석하지 않는다. R1–R38 결과를 이미 열었으므로 새로움은 설정의 차이일 뿐 독립 검정이 아니다.

## 입력·유니버스·cutoff

- 기존 `universe/CRYPTO_35.csv`의 고정 35심볼, Binance UM 파생 1h/4h TRAIN 데이터만 쓴다. target 심볼은 peer 집계에서 제외한다. 새 다운로드·네트워크·TEST/OOS 및 2026-06-01 이후 자료는 금지한다.
- 1h·4h 봉은 `data_access.iter_train_bars`의 고정 split을 사용하고 완료봉 close가 `2023-11-06T16:00:00Z` 이하인 행만 허용한다. 실행 전 split-manifest SHA-256은 `3737921f18e3d8e0cbdb9b874fb96f2cde60aa28977568d22c48a9ace4ff3d45`이어야 한다. 지문이 다르면 가격행 접근 전에 종료한다.
- 데이터 root는 모든 실행에서 `TRADING_DATA_DIR=/Users/user/CODE/Coin_Trade/trading_data`로 고정한다. 저장소 밖 경로, 폐기된 `/Users/user/CODE/trading_data/`는 조회를 포함해 일절 접근하지 않는다.

## 기준 신호와 breadth 산식

- 기준 신호는 `search_crypto_r14.py`의 단일 활성 zone, age 0 제외, 무효화 우선, R14 deadline, 첫 접촉, midpoint 회복, next-1h-open 진입, distal 0.10×4h ATR 손절, 0.50R 목표, 24개 1h봉 최대 보유, 같은 봉 stop/target 동시 터치 시 stop 우선, 왕복비용 12bp, adverse-only funding 규칙을 그대로 적용한다. R14 코어 파일은 수정하지 않는다.
- R14 confirmation 이벤트 시각 `t`는 confirmation bar가 끝나는 경계(그 다음 1h bar의 UTC `timestamp`)로 정의한다. 이 시각은 해당 이벤트의 next-open 진입시각과 같다. 종가가 완료되지 않은 봉은 입력하지 않는다.
- 각 target 이벤트의 peer 창은 정확히 `t−3h`, `t−2h`, `t−1h`, `t`에 끝나는 네 개의 완료된 1h bar close다. 시간축은 UTC이며 네 close가 모두 존재하고 연속이어야 한다. 각 고정 peer는 네 시점 모두 유효·완료 봉이 있을 때만 그 target 시각의 eligible peer다. target 자신은 항상 제외한다.
- peer의 confirmation은 R14와 같은 방향에서 confirmation close가 창 `[t−3h,t]`에 발생한 경우다. peer별로 창 안 confirmation 수가 여러 개여도 분자에 한 번만 센다. 분자와 분모는 각각 “조건을 만족한 고유 peer 심볼 수”와 “해당 시각의 eligible peer 심볼 수”다.
- eligible peer가 20개 미만이면 해당 target을 매매 허용/거부로 분류하지 않고 `peer_unscorable`로 기록한다. 그 외 target은 breadth 비율 `peer_count / eligible_count >= 1/3`일 때만 허용한다. 비교는 부동소수점 근사 없이 `3 * peer_count >= eligible_count` 정수식으로 한다. 임계값은 이 한 설정뿐이다.
- 필터는 target confirmation close 시점에 이용 가능한 데이터만 사용한다. target/peer의 이후 가격, 이후 신호, 거래 결과, 펀딩 결과는 breadth 계산에 금지한다. 실행은 기존 R14처럼 다음 1h open이다. 시점 누출·미래변경 불변 테스트가 모두 통과해야 가격행을 연다.

## 결과 분류·평가

- 기준 모집단은 R14에서 생성된 모든 유효 target 진입 신호다. 각 신호에 고정 ID `SHA256(symbol|entry_timestamp|direction)`를 붙인다. R39 허용·거부·peer-unscorable 및 기존 R14 신호/거래 합계를 같은 모집단에서 대사한다. 유효 setup signal과 완결된 거래를 각각 별도 집계하며, 우측 검열 신호는 시그널 그룹·검열 audit에 포함하고 거래 성과 분모에서는 제외한다.
- breadth 허용 신호는 동일 R14 trade simulator, 수수료, funding을 사용하며 R14와 동일한 진입·청산·손익을 가져야 한다. 신호 ID별 기준/허용 결과의 체결·손익 불일치는 오류다. 전체 R14 baseline, breadth 허용 집합, breadth 거부 집합, unscorable 집합을 각각 표기하고 커버리지를 숨기지 않는다.
- 의존 신호가 같은 UTC 시각 및 인접 시각에 군집될 수 있다. 거래별 독립성을 가정한 p-value·승인 추론은 하지 않는다. 기준·허용·거부·unscorable 각 그룹의 고유 시각·UTC 날짜·종목·최대 동시 신호 수, breadth 분포, M2와 Wilson 95% 구간을 보고한다. Wilson 구간은 군집성을 무시하는 미조정 이항 기술 참고치일 뿐 추론 근거나 합격 기준이 아니다. 비용 후 EV·PF·Sharpe·누적수익·MDD 및 funding 미판정 수를 기술통계로 보고한다. 일별 자본곡선 지표는 고정 심볼 동일가중 평균 진단이며 포지션 자본·동시 노출을 반영한 실행가능 포트폴리오 성과라고 주장하지 않는다. 동일 신호 ID 대사는 구현 동일성 검사이지 독립 증거가 아니다.
- 단일 TRAIN 선별선은 scoreable N≥200, 전체 발행 신호 M2≥75%, 비용·funding 후 EV≥+15bp/거래, PF≥1.30이다. 모두 만족해도 다음 연구 제안일 뿐 승인되지 않는다. 기존 최종 G의 코인 M2≥80%, OOS 비중복 N≥200, 나머지 비용·위험·강건성·다중검정·데이터권리 기준은 낮추지 않으며 R39는 이를 평가하지 않는다.
- 표본 부족, funding 미판정, 미완료경로, peer eligibility 부족은 별도 수치로 기록한다. 결과를 본 뒤 컷오프·유니버스·산식·임계값·비용·exit를 고치거나 재실행하지 않는다.

## 시도 분모·실행 게이트

- 2026-11-26 사전등록 기준선은 `TRAIN_TRIALS.csv` 4,215개 데이터 행, 기존 R39 행 0개였다. 단일 R39 시도를 포함한 예정 Bonferroni 분모는 4,216이다. 실행 직전 writer 부재, 실제 행수, R39 중복, 현재 split/prereg/source hash를 다시 확인한다. 행수가 달라지면 실행하지 않고 분모와 문서를 새 사전등록 버전으로 고정한다. R39가 단독 장부 writer가 되도록 실행 중 다른 runner·agent를 시작하지 않는다. 실행 전체에서 표준 `.cointrade_train_trials.lock` 및 `.ob_attrition_train_trials.lock`을 보유하고, append 직전에 writer 부재와 기준 행수·중복을 다시 대사한다. 기존의 비협조 writer가 발견되면 append하지 않고 중단한다.
- 장부 행수는 저장소에 기록된 시도 수일 뿐 장부 밖 가설·탐색을 완전히 세지 않는다. 적응형 R39에 Bonferroni 수치 하나만 적용해 유의성이나 독립성을 주장하지 않는다.
- 별도 합성 테스트 및 red-team 사전검토가 통과하기 전에 OHLCV 가격행 또는 ledger metric을 읽지 않는다. 동시에 writer가 나타나거나 파일 해시가 바뀌거나 실행·append가 불확실하면 즉시 중단하며 재시도하지 않는다.
- 오직 1회 TRAIN 실행만 한다. 실패 결과도 보존하고 기준선을 낮추지 않는다. 결과는 prereg 파일을 수정하지 않고 별도 보고서에 기록한다.

## 예상 실패와 다음 가설 제한

공통 시장 충격에 동시 신호가 몰려 breadth가 독립 정보를 추가하지 못하거나, 엄격한 eligibility가 표본을 줄이거나, 기존 R14의 음수 기대값이 유지될 수 있다. 실패하면 원인은 coverage, 방향조건부 성과, 동시 UTC 시각 군집, 비용 전후 손익 차이로 나눠 기록한다. R39 변형·threshold sweep은 금지한다. 다음 가설은 구조적으로 별도 사전등록하고, 같은 데이터에서 본 R39 결과를 독립 검증으로 표현하지 않는다.
