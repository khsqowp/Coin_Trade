# 워뇨띠 공개 체결 기록 재구성 감사 — 2026-11-28

## 판정

원시 체결 파일은 로컬 구조 감사를 통과했지만, 실제 계정 실현손익과 수익률은 이 입력만으로 계산할 수 없다. 공개 원장은 체결 사실을 담으며 포지션의 최초 상태·진입/청산 의도·연속 순포지션을 담지 않는다. 따라서 체결을 임의로 FIFO로 짝지어 실제 거래 성과로 제시하지 않았다. 별도 사전등록은 [`PREREG_WONYOTTI_FILL_TRACK_RECORD_RECONSTRUCTION_20261128.md`](PREREG_WONYOTTI_FILL_TRACK_RECORD_RECONSTRUCTION_20261128.md)에 고정했다.

## 입력 및 출처 확인

- 최초 단계 입력은 canonical 저장소의 `trading_data/external/crypto/wonyotti_bitmex/raw/` 아래 실행 CSV 네 개였다. 사용자의 후속 지시로 동일한 워뇨띠 공개 ZIP에 든 `aoa-wallet-2018-03-01-2021-12-31.csv`도 로컬에서 최소 컬럼 집계했다. 재다운로드는 없었고 사용자 개인 지갑 및 공유 장부는 열지 않았다.
- 기존 [`REPORT_WONYOTTI_SOURCE_AND_RESEARCH_STATUS_20261128.md`](REPORT_WONYOTTI_SOURCE_AND_RESEARCH_STATUS_20261128.md)는 워뇨띠의 공개 게시물, 원본 ZIP 명칭, 개인 분석 및 프로그램 제작 허용 조건을 기록한다. 유료 재배포/거래봇 판매는 하지 않는다.
- 실행 CSV 네 개와 공개 지갑 CSV의 로컬 SHA-256은 공개 AOA 연구 저장소가 게시한 개별 파일 manifest와 모두 일치했다. 이는 로컬 추출본이 그 저장소가 기록한 동일 파일과 일치함을 확인하지만, 그 저장소도 거래소 발행 또는 계정 소유자 신원을 증명하지 않는다고 명시한다. [공개 파일 manifest](https://github.com/twoimo/aoa-bitmex-analysis/blob/main/manifest.json), [원본/권리 설명](https://github.com/twoimo/aoa-bitmex-analysis/blob/main/docs/source.md)
- 계정·주문·체결 식별값은 결과에 출력하지 않았다. `TRAIN_TRIALS.csv`와 공유 장부는 읽거나 수정하지 않았다.

## 구조 감사 결과

재현 명령으로 네 실행 CSV를 스트리밍해 행만 집계했다.

| 항목 | 관측값 |
|---|---:|
| 전체 행 | 1,444,583 |
| Trade | 1,439,207 |
| Funding | 5,368 |
| Settlement | 8 |
| Trade 종목 수 | 46 |
| Buy / Sell | 709,607 / 729,600 |
| Trade의 수량 공란 / 가격 공란 | 0 / 0 |
| 0 이하 수량 / 가격 | 0 / 0 |
| 선택 시각 필드 기준 파일 내 역전 | 3,222 |
| 같은 선택 시각이 인접한 행 | 467,322 |
| 주문 연결 키 누락 | 0 |
| 종목-주문별 합산 체결량이 관측 최대 cumqty보다 큰 그룹 | 4 |
| 마지막 leavesqty가 0이 아닌 주문 그룹 | 9,566 |

상태값은 체결 행 기준 `PartiallyFilled` 1,420,626개, `Filled` 18,581개다. 이는 체결행마다 당시 주문 상태가 반복 기록된 분포다. 이를 부분체결 주문의 수나 취소 주문 수로 해석하지 않는다. 감사기는 `transacttime`이 있으면 이를, 없으면 `timestamp`를 선택해 파일 안에서 문자열 순서를 비교했다. 두 시각 열을 각각 독립 파싱·대조한 결과가 아니며, 동일 시각 행이 많아 체결 전체의 엄격한 순서를 보장하지 않는다.

주문별 수량 진단도 `symbol + orderid`를 묶은 구조 점검일 뿐 포지션 또는 거래쌍 복원이 아니다. `leavesqty`가 남은 주문이 있다는 사실은 그 체결행 시점 주문의 잔량을 뜻할 수 있으므로 오류로 단정하지 않았다. 원시 자료에 명시적 ReduceOnly/포지션 스냅샷이 없다는 기존 스키마 점검과 함께 보면, Buy/Sell 방향만으로 포지션이 열렸는지 닫혔는지 구분할 수 없다.

## 손익 지표 계산 가능성

| 지표 | 판정 | 이유 |
|---|---|---|
| 체결 수·방향·가격·수량 집계 | 가능 | 네 실행 CSV의 명시 필드만 집계했다. |
| 체결별 실현손익·포지션별 거래수익 | 불가 | execution CSV에 realized PnL·position ID·currentQty·direction 필드가 없다. |
| 공개 wallet의 실현손익 장부집계 | 가능 | `RealisedPNL` 2,172건의 유효 완료 이벤트를 별도 집계했다. 이는 계정 현금흐름의 기록값이지 fill-to-position 매핑이 아니다. |
| wallet PnL 이벤트 승률·PF | 가능, 정의 한정 | 2,172개 `RealisedPNL` 장부 이벤트 기준이며 주문 승률/독립 round-trip 승률이 아니다. |
| 자본 기준 수익률·equity curve·낙폭 | 불가 | 자본, 증거금, 레버리지, 포지션 sizing과 연속 계정 상태가 없다. |
| 거래 겹침·보유기간·손익 집중도 | 불가 | 신뢰 가능한 포지션 사이클을 정의할 수 없다. |
| 비용·funding 구성요소 | 부분 확인 | execution의 `execComm`에는 Trade 수수료와 Funding 금액이 기록돼 있다. wallet 금액과 체결 비용을 포지션별로 연결할 수 없어 wallet PnL에 비용·funding을 더하거나 빼지 않았다. wallet PnL이 이 항목들을 포함하는지는 확정하지 않았다. |
| bootstrap 불확실성 | 불가 | 표본 단위가 될 검증된 독립 거래 손익이 없다. |

## 후속 검증: 공개 wallet ledger 및 position 상태

사용자가 공개 원본 안의 position/balance 관련 자료를 확인하라고 추가 지시해, 공개 게시자의 wallet CSV에서 지정된 9개 필드만 집계했다. 이 파일은 position snapshot이 아니라 날짜별 거래 현금흐름과 반복 잔고값이다.

| 확인 항목 | 직접 재계산 |
|---|---:|
| wallet CSV 행 / 전부 빈 행 / 실제 거래행 | 4,388 / 2,135 / 2,253 |
| 유효 거래행 범위 | 2018-03-05–2021-12-31 |
| 거래 유형 | Deposit 18, RealisedPNL 2,172, Withdrawal 63 (56 Completed, 7 Canceled) |
| `transactid` 누락·중복 | 0 / 0 |
| 통화 | XBt 한 종류 |
| Deposit 합계 | 1,448,925,714 satoshi = 14.48925714 XBT |
| 완료 Withdrawal 합계 | −281,454,321,713 satoshi = −2,814.54321713 XBT |
| 취소 Withdrawal 합계 | −1,798,581,713 satoshi; 현금흐름에서 제외 |
| RealisedPNL 합계 | 353,732,369,404 satoshi = 3,537.32369404 XBT |
| 마지막 날짜 관측 walletbalance | 73,726,973,405 satoshi = 737.26973405 XBT (고유값 1개) |
| 완료 Deposit + RealisedPNL + 완료 Withdrawal 합계 | 73,726,973,405 satoshi |
| 완료 흐름 합계와 마지막 잔액의 차이 | 0 satoshi; opening balance가 0이라는 조건의 항등식이며, 최초 이벤트 전 실제 잔액을 직접 관측한 값은 아니다. |
| 완료 흐름으로 역산한 implied opening balance | 0 satoshi; 관측된 opening balance가 아니므로 수익률 분모로 쓰지 않았다. |
| 취소 출금까지 포함한 전체 amount 합계 | 71,928,391,692 satoshi; 마지막 잔액보다 1,798,581,713 satoshi 적음 (취소 출금액과 같음) |
| 첫 관측일 잔액값 / 당일 완료 현금흐름 | 15,334,629 및 17,244,633 satoshi / 15,334,629 satoshi; 실제 시각 순서 미확정 |
| 앞선 출력에 나온 대체 시작·종료 잔액 | 50,333,915,844 / 60,838,724,332 / 32,922,516,959 satoshi는 현재 동일 파일·XBt·날짜 최대값 기준으로 재현되지 않음; 이전 출력의 입력/필터 근거는 미확인 |
| RealisedPNL 이벤트 양수/음수/0 | 1,455 / 717 / 0 |
| RealisedPNL 이벤트 양수 비율 / gross PF | 66.99% / 1.7007 |
| 일별 누적 realized-PnL 금액 MDD | 590.97711858 XBT; 미실현손익 미포함 |
| 일별 PnL 양수/음수/0 날짜 및 PF | 912 / 467 / 0일, PF 1.7649 (1,379개 PnL 발생일) |

이 수치는 wallet CSV에 명시된 계정 실현손익 장부 이벤트를 합산한 사후 현금흐름 결과다. 승률 분모는 2,172개 wallet PnL 이벤트이며 주문 또는 전략 진입의 승률이 아니다. 일별 누적 MDD는 실현손익 이벤트의 금액 곡선에서 계산했으며 계정 equity MDD나 자본 대비 손실률이 아니다. 수익률·CAGR·Sharpe는 시작 투자자본과 미실현 손익 경로가 없어 산출하지 않았다. 완료 흐름 기준 0-satoshi 차이는 취소 withdrawal 7건을 제외한 결과이며, 모든 row amount를 합산하면 이 차이는 성립하지 않는다.

wallet `walletbalance`는 모든 행에서 이벤트별 잔액으로 일관되게 변하지 않는다. 1,380개 날짜 중 1,302일은 당일 행의 값이 모두 같았고 78일은 복수 값이었다. 파일에서 같은 날짜 연속행 872쌍 중 잔액 변화가 현재 행 `amount`와 같았던 경우는 74쌍뿐이다. 완료 Deposit/RealisedPNL/Withdrawal만 비교한 869쌍에서도 74쌍이었다. wallet `timestamp`와 `transacttime`은 2,253행 모두 `MM:SS.s` 형태로 시(hour)가 빠졌고, 파일 행 날짜도 5회 역전된다. 따라서 행 순서로 개별 이벤트 잔액 변화를 확정할 수 없다.

날짜별 잔액 값이 하나뿐인 연속일 1,227쌍을 따로 비교했다. 다음 날의 walletbalance 변화와 그날 완료 Deposit + RealisedPNL + Withdrawal 합계는 1,081쌍에서 정확히 일치했다. 나머지 146쌍의 절대 잔차 합은 143,941,691 satoshi(1.43941691 XBT), 최대 절대 잔차는 100,120,000 satoshi(1.0012 XBT), 부호 있는 잔차 합은 −100,244,253 satoshi(−1.00244253 XBT)였다. 일별 변화는 대체로 완료 현금흐름 합계와 맞지만, 수수료나 funding 포함 여부를 확정하기엔 잔차와 행 시각 결손이 남는다. 최초 관측일(2018-03-05)의 walletbalance는 15,334,629 satoshi와 17,244,633 satoshi 두 값이었다. 같은 날 완료 Deposit + RealisedPNL 합은 15,334,629 satoshi이나 hour가 빠진 시각 때문에 두 값의 실제 순서는 확인되지 않는다. 마지막 관측일 잔액은 737.26973405 XBT다. 최초 이벤트 전 잔액/투자자본은 직접 관측되지 않아 수익률을 계산하지 않았다. [독립 공개 방법론/검증표](https://github.com/twoimo/aoa-bitmex-analysis/blob/main/docs/methodology.md), [검증 결과](https://github.com/twoimo/aoa-bitmex-analysis/blob/main/docs/validation.md)

execution CSV 원본에는 모든 행에서 `timestamp`, `transacttime`, `execid`가 있고, `execid` 중복은 0건이다. Trade 1,439,207행에서 timestamp와 transacttime 각각 3,222건씩 파일 내 역전, 467,322건씩 인접 동일 시각이 있었다. `(transacttime, execid)`로 재현 가능한 정렬키는 만들 수 있지만, UUID `execid`는 고유 ID일 뿐 거래소 순번이라는 증거가 없으므로 같은 시각의 실제 매칭 순서는 증명되지 않는다. BitMEX 공식 실행 스키마는 Trade의 `execComm`을 실행 수수료 금액으로, Funding을 별도 실행 유형으로 제시한다. [BitMEX 실행 스키마](https://docs.bitmex.com/api-explorer/get-execution)

실행 CSV 헤더에 `strategy`, `currentQty`, `positionQty`, `direction`, `positionID`, `realisedPnl`, `fundingRate`, `fundingAmount`는 없다. 대신 `exectype=Funding` 5,368행과 `commission`, `execComm`, `execCost` 필드가 있다. Trade 행의 `lastLiquidityInd`는 AddedLiquidity 966,607행, RemovedLiquidity 472,600행이며 `feeType` 열은 없다. 원자료 제작자의 단위·부호 방법론은 Trade `execComm` 부호가 `execCost`를 따르므로 `lastLiquidityInd`별 절댓값을 써야 한다고 설명한다. 그 방식으로 재집계한 Trade 수수료 절댓값은 AddedLiquidity 30,378,595,231 satoshi, RemovedLiquidity 37,883,142,170 satoshi, 합계 68,261,737,401 satoshi(682.61737401 XBT)다. raw signed 합계는 +7,800,012,971 satoshi라 이를 수수료 총액으로 쓰면 안 된다. 이 체결 비용을 wallet PnL에서 또 차감하지 않았다. [BitMEX 실행 스키마](https://docs.bitmex.com/api-explorer/get-execution), [원자료 단위·부호 방법론](https://github.com/twoimo/aoa-bitmex-analysis/blob/main/docs/methodology.md)

Funding `execComm`의 raw signed 합계는 −14,957,544,093 satoshi(−149.57544093 XBT), Settlement 합계는 +7,551,032 satoshi다. 원자료 제작자의 방법론은 음수 Funding `execComm`를 수취로 해석한다. BitMEX 공식 계약 규칙은 funding rate와 포지션 방향에 따라 지급 또는 수취된다고 명시하지만, wallet ledger의 이 CSV 이벤트와 execution funding을 연결하지 않는다. 그러므로 보고서에는 raw signed 합계를 표시하되, 수취라는 방향 해석은 원자료 제작자의 규칙에 근거한 것으로 구분한다. [BitMEX Funding 규칙](https://www.bitmex.com/legal/exchange-rules), [원자료 단위·부호 방법론](https://github.com/twoimo/aoa-bitmex-analysis/blob/main/docs/methodology.md)

공식 Wallet History schema에는 amount와 walletBalance 필드가 있고, transaction type으로 RealisedPNL·Fee·Funding 등을 구분한다. 공개 CSV에는 Deposit 18, RealisedPNL 2,172, Withdrawal 63만 있고 Fee/Funding 유형은 없다. 일별 잔액 변화가 공개된 세 유형의 금액 합계와 대체로 맞는 점은 이 CSV의 PnL 금액이 wallet 변동을 설명한다는 근거다. 하지만 RealisedPNL 금액이 체결 수수료와 funding을 이미 반영했는지, 제3자 추출본이 별도 Fee/Funding 행을 제외했는지는 공식 문서와 이 CSV만으로 확정할 수 없다. 따라서 Trade fee 682.61737401 XBT와 Funding raw −149.57544093 XBT를 3,537.32369404 XBT wallet PnL에 더하거나 빼지 않았다. 이는 이중계산 위험을 막는 처리이며 수수료 포함 여부를 확정했다는 뜻은 아니다. [BitMEX Wallet History schema](https://docs.bitmex.com/api-explorer/get-wallet-history), [공개 데이터 방법론](https://github.com/twoimo/aoa-bitmex-analysis/blob/main/docs/methodology.md)

### Position replay 가능성 및 한계

같은 공개 파일에 계정의 연속 position snapshot은 없다. wallet `walletbalance`는 계정 잔고이고 position 방향/수량이 아니다. BitMEX 공식 Position History는 방향, 총수량, 진입·청산가격, 실현 PnL·fee·funding 필드를 제공하지만 계정별 인증이 필요하며 공개된 aoa 스냅샷 아카이브는 확인되지 않았다. API 요청·키 생성은 하지 않았다. [BitMEX Position History 문서](https://docs.bitmex.com/api-explorer/get-position-history)

같은 공개 입력으로 보유량 경로는 직접 재생했다. 각 심볼별 `Trade`와 `Settlement`를 `side × lastqty`로 누적하고 Funding 행의 `lastqty`를 당시 보유수량 절댓값 체크포인트로 대조했다. `(transacttime, execid)`로 정렬한 flat-start replay에서 Funding 5,368/5,368이 맞았고 Settlement 8/8이 모두 0으로 닫혔다. 같은 타임스탬프 안의 UUID 순서를 반대로 뒤집어도 Funding/Settlement 검증 수와 종료 보유량이 같았다. 첫 잠재적 사이클은 종목별로 제외한 뒤 3,138개의 추가 flat-to-flat 사이클이 관측됐다. 기간 끝에는 XBTUSD −29,080,100계약 1개 순포지션이 남았다. 공개 독립 분석의 결과와도 일치한다. [공개 분석의 검증 코드](https://github.com/twoimo/aoa-bitmex-analysis/blob/main/scripts/validate.mjs), [검증표](https://github.com/twoimo/aoa-bitmex-analysis/blob/main/docs/validation.md)

이 결과는 실제 position snapshot을 읽은 것이 아니라 첫 inventory가 0이라는 가정에서 signed fills를 재생한 모델이다. 모든 funding 수량 체크포인트와 정산 종료는 강한 내부 대조지만, 최초 데이터 시점 직전 보유량을 직접 보여주지 않는다. 3,138은 실제 독립 position ID 개수가 아니라 종목별 첫 사이클을 버린 뒤 이 모델에서 계산한 추가 flat-to-flat 횟수다. wallet `RealisedPNL` 2,172건과 1:1 매핑되지 않으며, wallet 기록에는 체결/포지션 식별자가 없다. 따라서 보유량 경로와 구간 개수는 재생 가능하지만 포지션별 손익 배정은 불가능하다.

현재 직접 확정 가능한 최선의 수치는 **wallet RealisedPNL 현금흐름 3,537.32369404 XBT와 이벤트 단위 분포**, 그리고 최초 flat 가정으로 Funding/Settlement에 대사한 보유수량 replay다. per-fill realized PnL, 포지션별 손익 배정, 수익률, unrealized 포함 equity curve는 미확정이다. 실제 공개 position snapshot을 대체할 수 있는 확인된 자료는 없으며, 공식 API 경로는 인증 계정자료라 사용하지 않았다.

## 테스트 및 한계

- 실행: `TRADING_DATA_DIR=/Users/user/CODE/Coin_Trade/trading_data PYTHONDONTWRITEBYTECODE=1 python3 -B scratchpad/strategy_bt/orderblock_loop/audit_wonyotti_fill_record.py` — 종료코드 0, 전체 네 execution CSV 집계.
- 후속 wallet/상태 실행: `TRADING_DATA_DIR=/Users/user/CODE/Coin_Trade/trading_data PYTHONDONTWRITEBYTECODE=1 python3 -B scratchpad/strategy_bt/orderblock_loop/audit_wonyotti_position_state.py` — 종료코드 0, execution 및 public wallet 필드·합계 집계.
- 단위 테스트: 저장소 내부 HOME/XDG/TMP 경로와 `PYTHONDONTWRITEBYTECODE=1`을 고정한 `python3 -B -m unittest tests.test_audit_wonyotti_fill_record -v` — 7/7 통과. 추가한 합성 사례는 flat-start 체결→Funding 수량 대사→Settlement 0 종료와 동일시각 체결 순서 역전 민감도를 확인한다. 테스트는 임시 파일을 만들지 않았다.
- 같은 경로 고정 환경에서 `audit_wonyotti_position_state.py`를 재실행했다. Funding 수량 대사 5,368/5,368, Settlement 종료 8/8, 동일시각 역순 검사에서도 대사 결과와 종료 보유량이 같았다. wallet의 완료 흐름 합계 73,726,973,405 satoshi는 2021-12-31 관측 잔액 73,726,973,405 satoshi와 일치했다. 취소 7건까지 포함한 전체 amount 합계는 71,928,391,692 satoshi로 잔액보다 1,798,581,713 satoshi 작다. 최초 날짜 잔액은 15,334,629 / 17,244,633 satoshi 두 값이며 opening balance 자체는 직접 관측되지 않았다. stdout은 저장소 내부 `trading_data/cache/orderblock/wonyotti_audit/position_state_output.txt`에만 생성했다.
- 후속 회계 감사 추가 집계: wallet 동일일 행 간 balance delta, 연속일 balance/flow 대사, 날짜 단위 PF, execution 유형별 raw `execComm`, 유동성 표시별 Trade `abs(execComm)`를 재계산했다. 이는 최초 사전등록 이후 요청된 사후 기술 감사이며 전략 가설 검정이 아니다.
- 테스트는 합성 replay 경계와 현재 입력의 집계 재현을 확인한다. 최초 실포지션이 0이었다는 외부 증명이나 모든 CSV 손상·누락 시나리오를 검증하는 통합 테스트는 아니다.
- 공개 자료의 공개 시점과 실시간 관측 가능성은 검증되지 않았다. 이 결과는 사후 체결 기록 감사이며, 워뇨띠의 실제 매매전략 재현이나 지연 copy-trading 성과가 아니다. 오더블록 G 후보 수에도 포함하지 않는다.
