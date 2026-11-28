# R43 — 목표 경로의 반대방향 미완화 오더블록 장벽

등록일: 2026-11-26 (Asia/Seoul)
상태: 코드·합성검증·독립 레드팀 확인 후 단 한 번의 TRAIN 진단 예정

## 질문과 분류

R14 첫 재방문 setup의 진입가와 고정 목표가 사이에 미완화 반대방향 4시간 `bos_origin` 구역이 남아 있으면, 해당 setup의 목표 선도달률과 비용 후 기대값이 낮아지는가? 그런 구역이 확인된 setup만 거래에서 제외하면 허용집합 성과가 개선될 수 있다는 가설이다.

R43은 R14 파생 필터이며 독립 전략·독립 증거가 아니다. 과거 R14 계열 TRAIN 결과와 R39·R42를 본 뒤 제안되었으므로 누적 다중검정에 포함한다. 수익을 보장하지 않으며 G 통과로 세지 않는다.

## 단일 고정 규칙

1. 기준 setup, 비교군, 종목 유니버스와 청산은 고정 R14다: 4h `bos_origin`, 1h 첫 구역 재방문과 중앙값 회복, 다음 1h 시가 진입, distal 경계 바깥 0.10×4h ATR 손절, 0.50R 목표, 최대 24개 1h 봉, 동시 도달 손절 우선, 왕복 12bp, adverse-only funding.
2. 장벽 후보는 같은 종목의 각 연속 4h segment에 `crypto.r4_zones(segment, "bos_origin")`를 적용해 얻은 모든 인과적·완료봉 zone이다. source ID는 `(symbol, BOS 4h close timestamp, origin 4h timestamp)`로 고정한다. 각 source event는 한 번만 생성하며, 별도 1h shadow inventory에서 독립적으로 추적한다. 같은 방향 zone은 장애물이 아니다. 서로 다른 BOS가 가격이 같은 zone을 만들면 개별 상태는 유지하되, 최종 차단은 교차 존재만 판정해 중복 count가 결과를 바꾸지 않게 한다. 4h 후보에는 추가 lifecycle deadline을 적용하지 않는다.
3. zone 활성 시각은 BOS 4h 봉 종료 뒤의 첫 1h 시각 `signal_bar.timestamp + 4h`다. setup의 진입 시각보다 엄격히 앞서야 한다 (`activation < entry_time`). entry 시각 `t`에는 `close_time <= t`인 1h 완료봉까지 먼저 상태에 반영한 뒤 barrier를 판정한다. 따라서 t에 완료되는 직전 1h 봉의 접촉·무효화를 반영하되, entry 봉의 고저가나 진입 이후 자료는 금지한다. activation과 entry timestamp가 같으면 그 zone은 장벽이 아니다.
4. 각 zone의 1h 상태를 진입시각 t에서 아래 순서로 갱신한다. 먼저 `close_time <= t`인 완료봉마다 무효화를 검사한다: 롱 zone `low <= zone.low`, 숏 zone `high >= zone.high`. 무효화가 참이면 같은 봉의 overlap보다 먼저 제거한다. 무효화되지 않은 zone에 first overlap을 적용해 완화·제거한다. 마지막으로 해당 entry time까지 완료된 1h 봉 수가 24개 이상이면 만료한다. 따라서 24번째 완료봉에서 접촉·무효화되면 이를 먼저 반영하고, 해당 봉 이후 entry에서는 만료된 zone을 보지 않는다. 첫 접촉 후 재활성화는 없다.
5. 진입가를 `E`, R14 고정 목표를 `T`, 미완화 반대방향 구역을 `[L,H]`라 한다. 롱은 `L < T` 및 `H > E`, 숏은 `L < E` 및 `H > T`가 모두 참인 양의 길이 교집합이 하나라도 있을 때 `blocked`다. 점 접촉만으로 막지 않는다. 장벽은 진입가와 목표 사이 또는 진입가를 포함하는 목표방향 구간을 실제로 겹쳐야 한다.
6. barrier 상태 판정을 위해 setup 진입 직전 24시간 구간에 해당 종목의 1h·4h 봉이 모두 완료·연속이어야 한다. activation이 1h 시작시각에 정렬되지 않거나, 24시간 검사창에 1h 또는 4h gap, incomplete/missing bar, 1h/4h 연속 segment 시작경계가 있으면 `barrier_state_unscorable`로 제외한다. 이를 통해 4h gap으로 누락됐을 수 있는 BOS zone도 “장벽 없음”으로 간주하지 않는다. 초기 데이터 경계에서 24시간 이력이 부족한 setup도 unscorable이다. 코드에서 이 검사를 확인할 수 없으면 실데이터 접근 전 중단한다.
7. R43이 차단한 setup은 소진하며 다음 setup으로 대체하지 않는다. 기준선은 같은 31+ cutoff-safe 심볼·동일 R14 setup과 시뮬레이터를 그대로 사용한다. 허용·차단·불확실 funnel을 별도로 기록한다.

## 데이터와 분모

- Coin_Trade에 이미 있는 Binance UM 1h·4h TRAIN만 사용한다. 유니버스 `CRYPTO_35.csv`; cutoff `2023-11-06T16:00:00Z`; TEST/OOS와 2026-06-01 이후 자료, 네트워크·새 다운로드는 금지한다.
- 고정 split manifest SHA-256: `3737921f18e3d8e0cbdb9b874fb96f2cde60aa28977568d22c48a9ace4ff3d45`.
- 데이터 루트는 정확히 `TRADING_DATA_DIR=/Users/user/CODE/Coin_Trade/trading_data`다. 모든 로그·캐시·임시 파일도 Coin_Trade 안에서만 생성한다.
- 2026-11-27 최초 실행 시도는 ledger 행수 기준 4,219가 실제 4,270과 달라 preflight에서 중단됐다. R43 행은 0이었고, OHLCV·split manifest·metadata를 열거나 ledger에 쓰지 않았다. 이는 데이터/전략 trial이 아닌 infrastructure preflight abort로 별도 기록하며, 단일 전략 TRAIN 실행 횟수는 아직 0이다. 최신 기준 장부 4,270행, R43 중복 0, 계획 분모 `N=4,271`, Bonferroni 참고 임계값 `0.05/4,271=0.0000117069`로 갱신한다. 실행 직전 행수·중복·writer·두 공용 잠금·코드/사전등록/split hash·cutoff-safe 후보 30개 이상·디스크 40GiB 이상을 확인한다. 하나라도 다르면 OHLCV를 열지 않고 중단한다.
- R43 단일 writer만 허용한다. 두 공용 잠금은 `O_EXCL|O_NOFOLLOW`로 획득하고 실행 중 유지한다. 잠금이 이미 있으면 stale 여부를 임의 판단하거나 제거하지 않고 중단한다. 실행 중 잠금 reaper, 다른 writer 또는 잠금 경로 교체 프로세스가 없어야 한다. 이 실행 조건을 확인할 수 없으면 가격 행을 열지 않는다. 정리는 보유 FD의 장치·inode와 경로를 대조한 뒤 같은 잠금 파일만 대상으로 한다.
- 단 한 번만 실행한다. 데이터 접근 후 ledger append가 쓰기 전에 거부되면 전체 결과·input fingerprint·code hash·trial ID·거부 유형을 저장소 내부 `trading_data/cache/orderblock/runs/<trial_id>-reconcile.json`에 exclusive/no-follow로 기록하고, ledger 행이 미기록 상태임을 보고한다. append write 시도 뒤 오류, short write, `KeyboardInterrupt` 또는 `SystemExit`가 나면 `append_outcome_uncertain`으로 같은 위치에 보존하며 ledger append를 절대 재시도하지 않는다. recovery artifact는 같은 시도의 결과 기록이며 이를 해결하기 위해 backtest를 반복하지 않는다. 이후 사용자 승인된 수동 대사로 ledger 상태를 확인한 뒤에만 trial 기록을 확정한다.
- `SIGKILL`, 전원 손실 및 파일시스템 장애처럼 프로세스가 예외 처리를 실행하지 못하는 종료는 자동 recovery 기록을 보장하지 않는다. 그런 종료가 의심되면 data run/cache·lock 상태만 확인해 결과/append 유무를 안전하게 대사하기 전까지 R43를 재실행하지 않는다.
- ledger 직렬화는 같은 잠금 규약을 따르는 협력 writer에 대해서만 보장된다. 잠금을 무시하는 writer가 발견되면 결과를 무효로 기록하고 중복 실행으로 복구하지 않는다. recovery artifact 생성 자체가 실패하면 추가 ledger append나 backtest 재실행을 하지 않고 실패를 보고한다.

## 사전 고정 선별선

허용·scoreable 완료 거래가 N≥200, 전체 신호 중 목표 선도달 M2≥75%, 비용·funding 후 EV≥+15bp/거래, PF≥1.30을 동시에 만족해야 다음 독립 검토의 후보로 남긴다. 하나라도 미달하면 반려하며 같은 정의·기간으로 재시험하거나 threshold를 조정하지 않는다. M2와 Wilson 95% 하한, 기한 종료 방향 정확도, 승률·손익비, Sharpe·누적수익·MDD·비중복 수치, 기준선 비교, 방향·연도별 결과, 필터율, zone 상태별 funnel을 모두 보고한다.

## 코드·테스트·독립검토 선행조건

- 신호·장벽 경계의 미래변경 불변성, zone 활성 경계(< entry timestamp), strict interval overlap, 1h touch/invalidation/expiry 우선순위, gap/unmapped 상태의 fail-closed, 차단 setup의 재대체 금지, R14 실제 매퍼·체결·비용·funding과의 종단 회귀를 합성 자료로 검증한다.
- 장부 대사는 `TRAIN_TRIALS.csv`를 경로·schema·inode 확인 뒤 한 행씩 읽고 행 수와 R43 중복 여부만 집계한다. 전체 행을 리스트로 보관하지 않고 가격/결과 필드를 출력하거나 별도 파일에 기록하지 않는다. 테스트는 저장소 내부의 합성 ledger 파일만 사용한다.
- R43 실행 해시는 전이 import `search_crypto_r15.py`, `search_crypto_r18_ob_matched_candle.py`, `trial_ledger_compaction.py`를 포함한 모든 로컬 의존성, 테스트, 사전등록을 덮고, 로컬 모듈 import와 데이터 접근보다 먼저 검증한다. 검토자는 `REVIEW_R43_CODE_REVIEW.md`에 `reviewer_type: independent`, 정확한 최종 code hash, `decision: APPROVE` 또는 `HOLD`, 승인/반려 이유를 기록한다. 실행기는 `reviewer_type: independent`, `decision: APPROVE`와 현재 source hash의 정확한 일치를 검증하며, 파일 누락·반려·불일치 시 import와 데이터 접근 전에 종료한다. 환경 변수의 hash 대조 자체는 독립 리뷰의 증거가 아니다.
- 해시 목록에는 직접·전이 import 모듈이 실행 중 참조하는 R14/R15/R18/R19/R27/R29/R41 개별 사전등록 문서도 포함한다. canonical data-root 검증 뒤, split manifest·metadata·parquet을 열기 전에 R41의 전체 데이터 경로 symlink containment 검사로 모든 입력 파일/디렉터리 조상이 Coin_Trade `trading_data` 내부에 있는지 확인한다. 검증 실패 시 데이터 읽기 없이 중단한다.
- 모든 실행 파일·테스트·사전등록의 SHA-256을 코드가 데이터 접근 전에 고정·재확인한다. 최종 source hash 검증 뒤 local dependencies를 import하기 전에 Python bytecode writes를 비활성화한다. 합성 테스트 모듈은 import 시 local dependency를 불러오므로 모든 테스트 실행은 `python -B`로 실행하고 생성 캐시가 없음을 확인한다. 독립 레드팀이 잠금·경로·시점·상태기계·통계 기준을 확인하기 전에는 가격 행을 읽지 않는다.
- 실패할 경우 기존 R14 결과와 실제 체결 이벤트를 비교해 원인을 기록한다. 결과를 본 뒤 규칙을 바꾼 재실행은 허용하지 않는다.
