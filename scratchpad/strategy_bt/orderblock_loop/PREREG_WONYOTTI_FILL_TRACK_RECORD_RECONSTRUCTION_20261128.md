# 워뇨띠 공개 체결의 사후 기록 재구성 사전등록 — 2026-11-28

## 평가 대상과 경계

이 작업은 공개된 실제 체결행의 사후 기록 재구성이다. 신호 전략 백테스트, 포지션 규칙 복원, 공개 시점에 실행 가능한 copy-trading 성과로 해석하지 않는다. 자료 공개 시각과 당시 관측 가능성은 확인되지 않았으므로 지연 복제 성과는 평가하지 않는다.

입력은 `TRADING_DATA_DIR=/Users/user/CODE/Coin_Trade/trading_data` 아래 `external/crypto/wonyotti_bitmex/raw/`의 네 execution CSV와 같은 워뇨띠 공개 ZIP의 `aoa-wallet-2018-03-01-2021-12-31.csv` 하나로 고정한다. 지갑 파일은 앞선 지시에서 제외했으나, 이번 사용자 요청이 같은 공개 자료 안의 잔고 스냅샷 유무를 확인하고 가능하면 활용하라고 범위를 넓혔다. 따라서 공개 게시자의 지갑 파일만 최소 필드로 읽는다. 사용자 개인 지갑, 다른 가격/체결 데이터, 공유 장부, 외부 파일은 읽지 않는다. 기존 보고서에 기록된 공개 원문과 직접 분석/프로그램 제작 허용 조건을 출처 근거로 삼는다. 현재 SHA-256은 로컬 지문일 뿐 원본과 동일함을 입증하지 않는다.

## 사전 고정 입력 지문

| 파일 | SHA-256 |
|---|---|
| `aoa-execution-2018-03-01-2018-12-31.csv` | `8f2aa1af3caaeaeffff0375ce4d10b21e88ab22c624976d9031ddd0e715653b1` |
| `aoa-execution-2019-01-01-2020-12-31.csv` | `ebbd90935d8e609e6371fec69babbfea13c0458a94748b05f3f795cecd814b5a` |
| `aoa-execution-2021-01-01-2021-06-30.csv` | `a51f070c9e00aed72720b9029567d4adf32656d06594b87dff3b56360564ca37` |
| `aoa-execution-2021-07-01-2021-12-31.csv` | `3bd436edb68c60bd17eb3b0c307c68baf56ad79c1da9a21a0433031f4ea7a071` |
| `aoa-wallet-2018-03-01-2021-12-31.csv` | `db0a8e6180faa093a7843ec09b1f673417252b2a7b6cac50ac96db426f2f3452` |

## 감사 절차

1. `exectype`별 행 수와 `Trade` 외 funding/settlement 건수를 분리한다.
2. 거래행에서 시각 두 필드의 파싱 가능성·역순·동일 시각, 종목·방향·수량·가격의 공란/비정상값을 센다. 출력에는 계정·주문·체결 식별자를 내보내지 않는다.
3. 주문별 체결 누적과 `cumqty`, `leavesqty`, 주문상태의 일관성을 진단하되, 일부 필드만으로 취소·부분체결 의미를 확정하지 않는다.
4. `side`별 체결은 관측 사실로만 집계한다. 최초 포지션은 알 수 없으므로 이를 실제 진입·청산으로 단정하거나 거래쌍을 임의로 구성하지 않는다.
5. execution CSV에서는 `timestamp`, `transacttime`, `execid`, `exectype`, `tradeMatchID`, `strategy`/position fields, commission/exec fee fields의 존재·누락·ID 중복·파일 내 시간 역전을 최소 집계한다. `execid`는 고유 식별자이지 거래소 sequence 번호라고 가정하지 않는다.
6. 공개 게시자의 wallet CSV에서 `timestamp`, `transacttime`, `transactid`, `currency`, `amount`, `walletbalance`, `transacttype`, `transactstatus`만 읽어 행 완전성, 중복 ID, 유형/통화별 수, 잔고·현금흐름 열의 결손을 집계한다. 거래행/개별 잔고를 출력하지 않는다.
7. wallet `RealisedPNL`의 유효 `Completed` 금액을 XBt 원 단위로 합산하고, 양수/음수/0 건수, 총 양수/총 음수, 거래기록 이벤트 승률(포지션 종결 현금흐름 비율, 주문 승률 아님), PF, 일별 누적 실현손익의 금액 기준 고점 대비 최대 낙폭을 계산한다. 순서는 UTC 날짜까지만 사용하고 동일 날짜 내 거래 순서는 주장하지 않는다.
8. 전체 wallet 원장 검산은 `Deposit + RealisedPNL + Completed Withdrawal` 금액 합계와 마지막 유효 `walletbalance`를 비교한다. `Canceled` withdrawal은 현금흐름에서 제외한다. 정확히 일치하지 않으면 wallet 실현손익 총계도 검증 불충분으로 강등한다. `walletbalance`는 거래시각별 잔고로 쓰지 않는다.
9. execution fill replay는 계약별 `side` 방향·`lastqty`만으로 provisional inventory를 구성해 Funding 행의 보유수량과 Settlement 종료수량을 체크한다. Funding `lastqty`를 position snapshot으로 인정하기 전 원본 필드 간 일치와 funding events 의미를 확인한다. 최초 상태가 닫힌 상태였음이 검증되지 않은 첫 구간은 position-PnL 계산에서 제외한다. 타임스탬프가 같은 행에서 `execid` UUID로 재현 가능한 정렬은 만들 수 있지만 UUID가 matching-engine sequence라고 간주하지 않는다.

## 계산 허용 조건

- 이 CSV 스키마에는 명시적 실현손익 필드가 없다. 가격 손익은 사전등록 단계에서 계산하지 않는다.
- 지갑 `RealisedPNL` 현금흐름은 포지션별 손익이 아니라 계정 통화별 현금흐름이다. wallet row의 `transactid`, 시각, 통화, 금액, 잔고가 유효하고 해당 기간 기록이 완전하다고 확인되면 해당 공개 원장의 합계만 별도 계정현금흐름 집계로 보고할 수 있다. 이것을 포지션별 손익 또는 투자수익률로 부르지 않는다. 누락행/기간 간극/시작·끝 잔고 대사 실패 시 합계도 불완전으로 표시한다.
- wallet `walletbalance`가 같은 날 반복되는 snapshot이면 일중 계정 equity나 실시간 성과곡선으로 쓰지 않는다. 미실현손익이 빠졌거나 날짜만 정확하면 계정 총수익률/CAGR/Sharpe를 산출하지 않는다.
- BitMEX XBTUSD 계약의 수량 단위, 역계약 손익식, 결제통화, 수수료 부호 및 funding 처리 규칙을 공식 사양으로 확인하고 체결 스키마와 정합성 검토하기 전까지 실현손익·수익률·PF·equity curve·낙폭·bootstrap은 `계산 불가`다.
- 최초 포지션, 자본/레버리지, 포지션 스냅샷이 없으므로 계정 수익률은 산출하지 않는다. 임의의 자본 규모나 sizing 가정을 실제 실적처럼 제시하지 않는다.
- Funding 행을 별도 세더라도 계정 현금흐름·포지션을 대사하지 않으면 완전한 funding 손익이라고 부르지 않는다. 수수료/체결 비용 필드의 단위와 부호가 검증되지 않으면 비용 차감 결과를 만들지 않는다.
- 포지션 중첩, 종목 집중, 실현 손익 분포는 신뢰할 수 있는 포지션 사이클이 확정된 경우에만 산출한다. 현재 자료에서 포지션 사이클을 식별하지 못하면 미산출로 기록한다.

## 사후 판정 규칙

체결 구조 감사가 통과해도 그것은 기록의 구조적 일관성일 뿐 전략 우위 증거가 아니다. 입력 지문 불일치, 불명확한 정렬, 누락 필수 필드, 포지션 상태 부재, 계약 단위/손익 규칙 미확인 중 하나라도 남으면 해당 손익 지표는 계산하지 않는다. 지갑 현금흐름 집계 조건이 충족되지 않으면 수치를 내지 않고 결손 사유를 기록한다. 불리하거나 불완전한 결과도 숨기지 않는다. 이 작업은 오더블록 후보 수와 분리한다.
