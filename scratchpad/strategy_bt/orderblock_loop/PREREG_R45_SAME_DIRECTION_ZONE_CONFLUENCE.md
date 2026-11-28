# R45 — 첫 재시험 시 동일방향 미완화 오더블록 중첩

등록일: 2026-11-27 (Asia/Seoul)  
상태: **pre-data 차단 초안; 실행 금지.** 필터링된 구역을 R14 mapper에서 제거하면 single-active/drop lifecycle을 바꾸는 문제가 검토에서 발견됐다. 또한 support를 “unmitigated”로 정의하면 여전히 활성인 이전 구역이 R14에서 새 primary를 버릴 수 있다. 이 문서는 R45 후보의 반려 근거 보존용이며 실행·수익 집계·다중검정 횟수에 포함하지 않는다.

## 가설과 연구 경계

R14는 4h `bos_origin` 구역을 1h에서 처음 재방문하고 midpoint를 회복할 때 진입한다. R45는 해당 primary 구역이 활성되는 순간, 같은 방향의 더 오래된 별도 BOS-origin 구역이 아직 한 번도 재시험되지 않은 채 primary와 엄격히 겹쳐 있으면, 그 가격대의 중첩 구조가 이후 첫 재방문에서 목표 우선 도달률을 구분하는지 묻는다. 이는 같은 OHLC 기반 구조 메커니즘을 더 구체화하는 종속 진단이다. 독립 전략·독립 표본·최종 G 통과 근거로 세지 않는다.

다른 시장·다른 거래소·새 데이터·새 지표·추가 threshold는 포함하지 않는다. R14/R39–R44에서 반복된 비용 후 손실과 약한 필터 선별력 때문에, 본 검정의 목적은 “중첩 수요/공급이 실제로 분리력을 보이는가”를 한 번 확인하는 것이다. 성과가 나빠도 규칙을 사후 수정하지 않는다.

## 고정 대상·정의

1. **Primary zone:** 기존 R14와 동일한 고정 `CRYPTO_35` 유니버스의 Binance UM 완료 4h `bos_origin` zone. 같은 4h 연속 segment 안에서 `signal_index`가 같은 여러 zone은 R14의 기존 매퍼 규칙을 따른다.
2. **Activation 시각:** `activation = 4h_signal_bar.open_time + 4h`. 이는 BOS 신호봉이 완전히 닫혀 알려지는 시각이다. 1h activation bar는 timestamp가 activation과 정확히 일치해야 한다. 정렬되지 않으면 해당 primary는 `unscorable`이며 후보를 대신 사용하지 않는다.
3. **Supporting zone:** 같은 symbol, 같은 연속 4h segment, 같은 방향의 별개 `bos_origin`이며, supporting activation이 primary activation보다 이르다. `signal_index`가 primary와 달라야 하며 동일 zone 자기 자신은 허용하지 않는다.
4. **연령:** supporting activation은 `primary_activation−24h <= support_activation < primary_activation` 범위다. 정확히 24시간 전은 포함하고 primary와 같은 시각은 제외한다. 별도 기간·봉수 탐색은 금지한다.
5. **엄격한 가격 중첩:** `max(primary.low, support.low) < min(primary.high, support.high)`. 경계만 닿는 경우는 중첩 아님이다.
6. **미완화 조건:** supporting activation 직후부터 primary activation 직전까지 이미 완전히 닫힌 1h봉만 시간순으로 검사한다. R14 lifecycle과 일치하도록 supporting zone의 activation 1h봉은 제외한다. 그 다음 봉들 중 최초 range overlap (`bar.low <= support.high && bar.high >= support.low`) 또는 distal 무효화가 발생하면 supporting zone은 미완화 상태가 아니므로 자격이 없다. 무효화는 롱 `bar.low <= support.low`, 숏 `bar.high >= support.high`. 한 봉에서 overlap과 무효화가 동시에 발생해도 해당 supporting zone은 제외한다.
7. **시점 경계:** 마지막 검사 봉은 `close_time == primary_activation`인 완료 1h봉까지다. `bar.open_time >= primary_activation`인 봉, primary activation 이후 4h/1h 값, 미래 pivot/후보는 절대 사용하지 않는다. 1h bar gap·불완전봉·activation 누락으로 생존 상태를 입증할 수 없으면 primary는 fail-closed `unscorable` 처리한다.
8. **Primary eligibility:** 하나 이상의 유효한 supporting zone이 위 조건을 만족할 때만 primary를 R45 통과로 표시한다. supporting zone은 여러 primary에 재사용될 수 있으므로 고유 source zone 수와 재사용 횟수를 따로 기록한다. 신호·거래 표본은 독립 사건이라고 가정하지 않는다.

## R14 체결·수명주기 보존

- 모든 raw primary zone을 R14의 원래 순서와 매퍼에 그대로 넣는다. R45 미통과 zone을 activation 단계에서 삭제하지 않는다. 이를 삭제하면 R14의 단일 활성 zone, 후속 zone drop, expiry 순서가 바뀌고 탈락 zone 대신 나중 zone이 거래되는 편향이 발생한다.
- R45는 R14가 이미 활성화한 primary의 **첫 가격 확인 setup이 성공한 뒤, 실제 진입을 허용할지**만 결정한다. supporting zone 상태는 primary activation 시점에 확정된 boolean이며, 가격 확인 때 다시 미래값으로 계산하지 않는다. 미통과 primary도 R14처럼 첫 touch에서 한 번 소진하고, 재방문·대체진입을 허용하지 않는다. 가격 확인 전 무효화·만료·superseding zone drop은 R14 그대로 유지한다.
- R14의 1h 첫 overlap, midpoint 확인, 다음 1h open 진입, stop `0.10×BOS 4h ATR14`, target `0.50R`, 최대 24개 1h bar, 같은 봉 stop-first, round-trip 12bp, `adverse_only` funding, position sizing 및 복리 규칙을 바꾸지 않는다.
- 동일한 OHLC 입력에서 기준 R14 전체와 R45를 나란히 실행한다. 기준선은 필터 결과와 같은 cutoff·유니버스·R14 체결 엔진을 사용한다. R45에서 미통과된 first-touch 신호가 기준선의 거래로 다시 대체되지 않는지 검사한다.

## Funnel·성과 정의

- 다음 수를 별도로 보고하고 항등 관계를 검증한다: raw primary zones, activation 정렬, supporting zone 후보, strict overlap, support age, 이전 1h-bar coverage, unmitigated 통과/실패/상태불명, primary first-touch, R14 price confirmation, R45 통과·거부·불확실, 발행 entry signals, completed/scoreable trades, funding-unscorable trades, right-censored issued signals.
- `M2 = target-first hits / (발행된 모든 entry signals + 진입 후 right-censored issued signals)`. 진입 후 검열은 실패로 센다. 진입 확인 전 검열은 미발행 신호라 분모에서 제외하되 수를 별도 보고한다. M2 분모와 비용지표 scoreable N을 혼합하지 않는다.
- M2와 Wilson 95% 구간, 비중복 M2 및 N, 실제 손익승률/Wilson, 평균 이익·손실과 손익비, 손익분기 승률, 비용·funding 후 EV(bp), PF, 누적순익, annualized Sharpe, MDD, funding 누락, 연도·방향별 성과를 기준선 및 필터 통과 집합 양쪽에 보고한다. 미완화 support가 공통으로 쓰인 trade cluster를 표시한다.
- 고정 단일 TRAIN 선별선: scoreable trade N≥200, 발행 신호 M2≥75%, 비용·funding 후 EV≥+15bp/trade, PF≥1.30을 전부 만족해야 조건부 후속 후보로 남긴다. 하나라도 미달이면 반려. 기준 변경·재시도·사후 하위집단은 금지한다.

## 데이터 cutoff·경로·기록

- Binance UM 고정 1h·4h TRAIN과 `2023-11-06T16:00:00Z` cutoff만 사용한다. candle split manifest SHA-256은 `3737921f18e3d8e0cbdb9b874fb96f2cde60aa28977568d22c48a9ace4ff3d45`. TEST/OOS, 2026-06-01 이후, 네트워크, 다운로드는 금지한다.
- 모든 연구 문서·코드·테스트는 `/Users/user/CODE/Coin_Trade/` 내부에만 저장한다. 모든 데이터·캐시·실행 로그·임시파일은 정확히 `TRADING_DATA_DIR=/Users/user/CODE/Coin_Trade/trading_data` 아래에서만 읽고 쓴다. 폐기 경로는 어떤 검사·열람·검색으로도 확인하지 않는다. 자식 프로세스에 같은 변수를 상속하고 외부 임시경로·캐시 기본값을 사용하지 않는다.
- 기준 ledger 4,272 data rows, R45 중복 0, 계획 Bonferroni 분모 `N=4,273`, 참조 임계값 `0.05/4,273`. 실행 직전 writer 없음·CSV schema·실제 행수·중복·code/prereg/split hash·cutoff-safe 심볼 30개 이상·전체 입력 경로 symlink containment·데이터 볼륨 여유 40GiB 이상을 확인한다. 하나라도 다르면 가격 row를 읽기 전에 중단한다. ledger는 한 번 append하고 결과 불확실 후 자동 재시도하지 않는다.
- 데이터 볼륨 이외의 파일시스템 metadata를 조회하지 않는다. lock은 고정 경로에 exclusive/no-follow로만 만들고, 기존 lock을 stale로 추측하거나 지우지 않는다. 비협력 writer 또는 lock reaper/교체를 배제할 수 없으면 실행을 금지한다.

## 선행 검증·명시적 한계

- 합성 테스트: 24h age 경계(포함/초과), 양의 교집합 및 touching-only 제외, same-direction/opposite-direction, 다른 signal event/self exclusion, activation 1h bar 제외, `close_time == primary_activation` 포함, 이후 open bar 제외, first overlap 소비, distal invalidation, 동봉 touch+invalidation, 1h gap/불완전·비정렬 fail-closed, future-bar mutation 불변성, raw zone을 제거하지 않는 R14 single-active/drop/expiry, 미통과 setup 소진/재사용 금지, baseline 동일성, right-censored M2 분모, 결과·장부 단일성.
- 구현 및 전체 synthetic suite가 통과하고, 정확한 code SHA를 두 명의 독립 red-team reviewer가 `APPROVE`하기 전에는 실데이터를 열지 않는다. 승인 후 source/pre-reg/hash가 조금이라도 바뀌면 재검토한다.
- 2018년 futures·완전 상폐/PIT·시장 전반 재현성 자료 gate는 닫혀 있다. 현재 TRAIN에서 통과하더라도 OOS/G 승인이 아니고, R14 파생 필터라 독립 전략 두 개 확보로 계산하지 않는다. 완성된 2018·2022 data source가 확보되기 전까지 최종 목표의 검증은 미완료다.
