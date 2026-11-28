# R44 — 완료된 반대방향 1h BOS 이후 다음 시가 조기청산

등록일: 2026-11-27 (Asia/Seoul)
상태: 규칙 고정; 합성검증·독립검토·단일 TRAIN 진단 전

## 가설과 실패 원인

R14의 첫 재방문 진입은 목표 선도달 M2 약 60.89%, 비용 후 기대값 −20.88bp/거래, PF 0.826이었다. R43은 목표방향에 놓인 미완화 반대 4h 구역 필터를 적용했지만 실제 차단 setup은 0건, M2와 비용 후 성과도 기준선과 거의 같거나 소폭 악화했다. 이 결과는 진입 전 목표경로 필터가 R14의 약점을 해결하지 못했음을 보여준다. R44는 진입을 바꾸지 않고 보유 중 반대 구조가 완료되는 시점에만 다음 시가로 나간다. 이는 검증 전 가설이며 수익성 주장이 아니다.

## 단일 고정 규칙

1. 진입 setup, stop, target, 수수료·슬리피지, funding은 R14와 완전히 동일하게 유지한다: 4h `bos_origin`, 1h 첫 재방문과 midpoint 회복, 다음 1h 시가 진입, distal 경계 바깥 0.10×4h ATR stop, 0.50R target, 최대 24개 1h봉, 왕복 12bp, adverse-only funding.
2. 각 연속 1h segment에서 `crypto.r4_zones(segment, "bos_origin")`으로 만든 반대방향 BOS 신호만 사용한다. `signal_index`의 1h 봉 종가가 완료된 뒤에만 신호가 알려진다. 그 신호봉까지 기존 stop/target이 먼저 닿으면 기존 R14 우선순위를 그대로 따른다(갭 stop → stop → target).
3. stop/target이 신호봉까지 발생하지 않았고 신호가 진입봉 이후 24봉 제한 전이면 다음 1h봉 시가에 시장가 청산으로 모델링한다. 이 청산은 고정 목표가 성공으로 채점하지 않는다. 다음 시가 자료가 없거나 미완료면 결과를 임의로 만들지 않고 해당 setup을 우측 검열한다. 단, 진입 신호가 이미 발행된 우측 검열 setup은 M2 분모에 포함하고 목표 미도달(실패)로 처리하며, 별도 검열 수를 보고한다. 진입 확인 전 재방문에서 다음 확인봉이 없는 경우는 신호가 발행되지 않았으므로 M2에서 제외한다. 24번째 보유봉의 반대 BOS는 R14의 다음 시가 시간청산과 같으므로 별도 조기청산으로 세지 않는다.
4. 다음 시가 체결은 해당 봉의 고저가를 보지 않는다. funding은 종료시각 이전 이벤트를 적용하고 종료시각과 같은 settlement 이벤트는 R14 adverse-only 규칙을 따른다. 기본 stop/target이 BOS 신호보다 먼저 발생하면 조기청산하지 않는다. 차단 setup 대체나 재진입은 추가하지 않는다.
5. 비교군은 같은 입력·R14 매퍼·체결·비용·funding으로 계산한 R14 기준선이다. 하나의 사전고정된 규칙만 실행하며 결과를 본 뒤 BOS 정의·시간봉·stop/target/비용을 수정하지 않는다.

## 데이터·분모·선별선

- 고정 CRYPTO_35 Binance UM 1h·4h TRAIN, cutoff `2023-11-06T16:00:00Z`, split manifest SHA-256 `3737921f18e3d8e0cbdb9b874fb96f2cde60aa28977568d22c48a9ace4ff3d45`. OOS/TEST, cutoff 이후 자료, 다운로드와 네트워크는 금지한다.
- 모든 시장 데이터·캐시·로그·임시파일은 `TRADING_DATA_DIR=/Users/user/CODE/Coin_Trade/trading_data` 안에서만 읽고 쓴다. 기존 `TRAIN_TRIALS.csv`는 저장소의 사전 지정 연구 장부이며, 이 한 번의 등록된 실행에서만 append한다. ledger·split·metadata·parquet에 접근하기 전 canonical path와 모든 데이터 입력경로 symlink containment를 확인하며, 입력경로 검사는 ledger 경로 확인이나 lock 생성보다 먼저 완료한다. 코드/사전등록 hash, 단독 writer·lock, cutoff-safe cohort, 행수, 그리고 해당 `trading_data` 볼륨의 disk-space 게이트를 통과해야 한다. 루트(`/`) 등 데이터 볼륨 밖의 파일시스템 메타데이터를 확인하지 않는다. 두 공용 lock은 `O_EXCL|O_NOFOLLOW`로 획득하고 같은 inode를 열어 둔 채 유지한다. 실행 중 stale-lock reaper, lock 경로 교체, 또는 lock을 무시하는 비협력 writer가 없음을 확인할 수 없으면 실행하지 않는다. 기존 lock은 삭제하거나 stale이라고 추측하지 않는다. 해당 위협조건을 보장할 수 없는 실행환경이면 연구를 중단한다.
- 등록 직전 기준 ledger 4,271행, R44 중복 0, planned 다중검정 분모 `N=4,272`, Bonferroni 참고값 `0.05/4,272=0.0000117041`. 실행 직전 행수와 중복을 재확인하고 달라지면 가격 데이터를 읽지 않는다. 단일 실행, append 결과 불확실 시 재시도 금지.
- 단일 TRAIN 선별선은 scoreable trades N≥200, 전체 신호 목표선도달 M2≥75%, 비용·funding 후 EV≥+15bp/거래, PF≥1.30을 모두 만족하는 것이다. 조기청산을 target success로 재분류하지 않는다. 기준 미달이면 반려하며 OOS와 G 통과를 주장하지 않는다.

## 보고·검증

기준선과 R44의 거래 수, 목표-first hits/M2/Wilson 95% 하한, 별도 실제 손익승률·손익비, EV, PF, Sharpe, 누적수익, MDD, 실제 체결된 조기 BOS 청산 수와 미실행/검열 BOS 신호 수를 분리하고, funding 미판정, 연도/방향별 성과와 매매표본을 함께 기록한다. future mutation·stop/target 우선순위·next-open-only 체결·동일 시점 funding·우측 검열·R14 실제 매퍼 종단 테스트와 독립 코드 hash 검토를 통과하기 전에는 TRAIN 자료를 읽지 않는다. 모든 입력 트리의 symlink containment 검사에서 순회 오류가 발생하면 fail-closed로 중단한다. TRAIN 성과가 어떻든 OOS, 강건성, 누출/생존편향 검증 전에는 G 합격 후보가 아니다.
