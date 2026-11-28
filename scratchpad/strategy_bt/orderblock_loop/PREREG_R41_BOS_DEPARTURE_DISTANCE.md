# R41-coin — BOS 종가의 오더블록 이탈거리 단일 TRAIN 진단

## 상태와 연구 한계

**사전등록 완료; 구현 완료·합성 검증 통과; 실데이터 실행 전.** R41은 기존 R14 4h `bos_origin` 오더블록의 형성 시점에서 방향 구역 경계로부터 BOS 종가가 충분히 멀리 이탈한 zone만 남기는 단일 필터 진단이다. 독립 전략 또는 독립 증거가 아니며, 최종 G 후보로 세지 않는다. 목표 선도달률 기준은 유지한다.

R4의 displacement는 반대색 origin을 고른 뒤 BOS 봉의 `abs(close-open)/ATR14`를 본다. R41은 `bos_origin`만 쓰며 BOS 봉 종가와 origin zone의 방향측 경계 사이 거리 `(close-zone_edge)/ATR14`를 본다. 입력·수식·구역 선택은 다르지만 같은 4h OB 형성 메커니즘 및 기존 TRAIN 결과와 연관된 가설이다. 1.5 ATR 문턱은 R4에서 사용한 값의 사전 고정 전이이며 R41 결과에 맞춰 선택한 값이 아니다. 성공해도 R14 파생 하위집단·다중검정 부담을 그대로 가진다.

## 고정 가설과 기계 규칙 — 한 설정

- **가설:** BOS 종가가 해당 `bos_origin` zone의 방향측 경계에서 1.5×BOS봉 ATR14 이상 떨어져 형성된 경우, 뒤이은 첫 1h 재방문·중앙값 회복 신호의 목표 선도달률과 비용 후 기대값이 R14 모집단보다 높을 수 있다. 이 거리는 불균형·빠른 수용의 단순 가격 프록시일 뿐 실제 주문 잔량이나 체결흐름이 아니다.
- **zone:** 고정 `crypto.r4_zones(segment_4h, "bos_origin")` 결과만 사용한다. 기존 BOS·pivot·origin·single-active-zone·구간 분할 정의는 수정하지 않는다. Zone 생성 시각의 완성 4h봉 `b=segment_4h[zone.signal_index]`, ATR=`zone.atr_at_signal`이다.
- **롱 거리:** `D=(b.close-zone.high)/ATR`. `D>=1.5`인 zone만 R14의 기존 1h 매퍼에 전달한다.
- **숏 거리:** `D=(zone.low-b.close)/ATR`. `D>=1.5`인 zone만 전달한다.
- `zone.high`는 롱 진행 방향측 경계, `zone.low`는 숏 진행 방향측 경계다. Distal 경계·BOS 봉 고가/저가·BOS 몸통 길이로 바꾸지 않는다. `ATR`은 BOS까지 완료된 4h봉만 사용한 기존 `atr_at_signal`이다. 비유한 값, ATR≤0, 잘못된 방향·경계는 fail-closed로 거부하고 이유별 수를 남긴다. 경계 `D==1.5`는 허용한다.
- **진입·청산:** 통과 zone만 R14에 넘긴다. R14의 1h 첫 접촉, 접촉봉 종가의 엄격 중앙값 방향 회복, 다음 1h 시가 진입, distal 경계 바깥 `0.10×4h ATR14` 손절, `0.50R` 목표, 최대 24개 완료 1h봉, 만기 다음 완료봉 시가 청산, 같은 봉 손절·목표 동시 접촉 손절 우선, gap·비연속·불완전봉 및 funding 미판정 처리를 그대로 사용한다. 왕복 비용 12bp와 `adverse_only` funding을 유지한다. 필터 거부 zone은 다시 활성화하거나 다른 zone으로 대체하지 않는다.
- 신호는 완료봉만으로 계산하며 미래 4h·1h 데이터가 바뀌어도 과거 신호·진입이 바뀌지 않는 prefix/future-mutation 테스트를 통과해야 한다.

## 데이터·장부·실행 고정

- 데이터: 기존 로컬 Binance UM 1h/4h TRAIN만. 유니버스 `universe/CRYPTO_35.csv`; cutoff `2023-11-06T16:00:00Z`; 고정 split manifest SHA-256 `3737921f18e3d8e0cbdb9b874fb96f2cde60aa28977568d22c48a9ace4ff3d45`. OOS/TEST, 2026-06-01 이후 자료, 다운로드, 네트워크는 금지한다.
- 입력·산출 루트는 `TRADING_DATA_DIR=/Users/user/CODE/Coin_Trade/trading_data` 하나다. 이 환경변수가 정확히 전달되지 않거나 스크립트·임시·로그 경로를 저장소 안에 고정하지 못하면 데이터 접근 전에 중단한다.
- 사전 장부는 헤더 제외 `N=4,217`, R41 중복 0, 이번 포함 고정 Bonferroni 분모 `N=4,218`이다. 실행 직전 writer 부재, 행수, 중복, schema, prereg/master/source/split hash, cutoff·30개 공통 cutoff-safe 심볼, disk free ≥40GiB를 재검증한다. 불일치하면 가격 OHLCV를 열거나 장부를 쓰지 않는다.
- **운영 단일 writer 임대:** R41 프로세스가 preflight부터 종료될 때까지 TRAIN_TRIALS.csv에 쓸 수 있는 유일한 작업이다. 이 시간에는 다른 에이전트·프로세스의 전략 실행, 장부 append 작업을 시작하거나 위임하지 않는다. R41은 두 공통 run lock을 계속 보유하고, 실행 시작과 append 직전에 `lsof` writable-handle 검사를 수행하며, append 동안 장부 FD의 nonblocking `flock`을 유지한다. legacy writer가 advisory lock을 따르지 않을 수 있으므로 이 잠금만으로 rogue writer와의 절대적 상호배제를 주장하지 않는다. writer 부재를 확인할 수 없거나 단일 writer 운영을 유지할 수 없으면 OHLCV 접근 전 중단한다.
- 독립 레드팀 승인 후, 승인된 전체 코드 파일 SHA-256을 실행 시 전달하고 변경되면 다시 검토한다. 합성 단위·R14 종단 통합·future-mutation·universe/split/hash/writer/lock/single-write append 경계 테스트를 먼저 모두 통과한다. 데이터 접근은 한 번만 허용한다. 실험 성공 결과는 한 행으로 기록한다. append가 불확실하면 재시도하지 않고 writer 종료 후 trial ID로 대사한다.

## 판정 기준과 실패 시 조치

- TRAIN 선별선: scoreable `N>=200`, 모든 발행 신호의 target-first M2 `>=75%`, 비용·funding 후 EV `>=+15bp/거래`, PF `>=1.30`을 전부 만족해야 조건부 후속 검토만 가능하다. 하나라도 미달하면 반려, 입력·표본 결함은 검증불가다. 결과를 본 뒤 거리·임계값·진입·청산·cutoff를 조정하거나 같은 시험을 재실행하지 않는다.
- G는 별도 미사용 OOS에서 M2≥80%, 비중복 N≥200, EV·PF·Sharpe·MDD, 다중검정 보정, 무작위·순환이동 귀무, plateau, 비용 2배·1봉 지연, 약세장·미사용 종목군·수익 집중도, 독립 구현, 2018/2022 커버리지, PIT·취득권 게이트를 모두 충족해야 한다. 현 Binance UM 데이터의 2018·PIT·취득권 한계가 해결되지 않아 R41 TRAIN 결과만으로 G를 선언할 수 없다.
- 예상 실패: 강한 BOS 이탈 뒤에도 zone 재방문은 실패할 수 있고, 필터가 거래 수만 줄이거나 특정 레짐·심볼에 집중될 수 있다. 표본 부족 또는 선별선 미달은 개선 가능성을 주장하지 않고 그대로 반려한다.
