# 워뇨띠 공개 체결자료 스키마 재점검 — 2026-11-28

## 결론

원본 자료가 정규 Coin_Trade 데이터 폴더에 이미 있다. 체결흐름 연구에 쓸 수 있는 방향·수량·시각·maker/taker 구분은 있지만, 개별 체결이 포지션을 열었는지·늘렸는지·줄였는지를 판별할 포지션 스냅샷이나 명시적 `ReduceOnly` 필드는 확인되지 않았다. 따라서 이 데이터만으로 실제 포지션 복제 전략을 만들었다고 주장하면 안 된다.

## 출처와 이용 조건

- 워뇨띠 본인이 2026-09-22 디시인사이드 차트 갤러리에 올린 [원본 게시물](https://gall.dcinside.com/mgallery/board/view/?id=chartanalysis&no=5051684)은 계정 체결 식별자·정확한 시각·가격·수량과 지갑 기록이 포함되고, 직접 분석과 프로그램 제작은 허용하되 이를 이용한 2차 제작물·거래봇의 유료 판매는 피해 달라고 명시한다.
- 원본 ZIP은 게시물에 연결된 Google Drive의 `aoa_public_2021-12-31_with_letter.zip`이다. 이번 작업은 재다운로드하지 않았다.
- 자료는 개인 연구용으로만 다루며, 유료 배포물·거래봇 판매에 사용하지 않는다.

## 정규 경로의 파일 구성

`TRADING_DATA_DIR=/Users/user/CODE/Coin_Trade/trading_data` 아래의 `external/crypto/wonyotti_bitmex/raw/`에서 파일명·크기와 CSV 집계를 확인했다. 외부 경로나 폐기 경로를 조회하지 않았다.

| 구분 | 파일 수 | 집계 |
|---|---:|---:|
| 실행 CSV | 4 | 합계 1,444,583행, 약 574 MiB |
| 지갑 CSV | 1 | 약 311 KiB; 이번 스키마 집계에서 행은 열지 않음 |
| 서한 | 1 | 약 8.6 KiB; 이번 작업에서 본문을 읽지 않음 |

실행 CSV 1,444,583행의 `exectype` 집계는 `Trade` 1,439,207건, `Funding` 5,368건, `Settlement` 8건이었다. `lastqty`와 `lastpx` 공란은 0건이었다.

## 실제 확인한 스키마 특징

- 시각·체결: `transacttime`, `timestamp`, `execid`, `trdmatchid`
- 주문·방향·수량·가격: `orderid`, `clordid`, `side`, `lastqty`, `lastpx`, `orderqty`, `leavesqty`, `cumqty`, `avgpx`, `ordstatus`
- 체결 유동성: `lastliquidityind`는 `AddedLiquidity` 966,607건, `RemovedLiquidity` 472,608건이며, 나머지 5,368건은 공란이었다.
- `execinst`의 확인된 전체 값 분포에는 `ReduceOnly`가 없었다. 이는 실행원장이 포지션 증가·감소 상태를 직접 제공한다는 증거가 아니다.

즉, 원장은 계정이 실제 체결한 주문의 행위는 풍부하게 기록하지만, 초기 보유 포지션과 체결 직후 계정의 순포지션을 제공하지 않는다. 같은 `Buy` 체결은 기존 숏 축소일 수도, 롱 증가일 수도 있다. 지갑 잔액은 포지션 크기·평단·미실현손익의 연속 스냅샷을 대체하지 못한다.

## 기존 연구와 중복 방지

기존 [`REPORT_WONYOTTI_SOURCE_AND_RESEARCH_STATUS_20261128.md`](REPORT_WONYOTTI_SOURCE_AND_RESEARCH_STATUS_20261128.md)에 기록된 체결흐름 대리시험은 두 개이며 둘 다 탈락이다.

- Binance 1시간 대리시장 OOS: 654건, 적중률 50.76%, 순기대값 −9.20bp, PF 0.787.
- BitMEX 2018–2019 동일시장 OOS: 932건, 적중률 50.32%, 순기대값 −23.93bp, PF 0.312.

두 실험은 순체결흐름 방향을 사용했다. 동일 방향·집계 규칙의 임계값이나 보유시간만 바꾸는 재시험은 하지 않는다. 두 결과 모두 워뇨띠 실제 매매 규칙의 복원도, 오더블록 G 통과도 아니다.

## 다음에 가능한 연구와 중단 게이트

체결 `AddedLiquidity`/`RemovedLiquidity`를 방향별로 분리한 계정 체결압력은 기존 단순 순량 신호와 다른 연구 가설이 될 수 있다. 하지만 2018–2021 공개 자료는 이미 기존 OOS 보고서에 사용된 기간이므로 새로 미사용 OOS라고 부를 수 없다. 이 분해는 최대한 TRAIN 탐색으로만 쓸 수 있으며, 새로운 미사용 기간 검증 없이는 승인 후보가 될 수 없다.

실제 포지션 재구성은 별개 문제다. 초기 포지션과 연속 포지션 스냅샷이 없으므로 `signed cumulative fills`를 실제 보유량으로 간주하지 않는다. 포지션 복제 검증은 필요한 계정 상태가 추가로 확인되지 않는 한 닫힌다.

새 전략 실험은 사전등록·분모 확인·append-only 장부 기록·실행기 경로 검증을 모두 통과한 뒤에만 가능하다. 현재 이 보고서 작업에서는 `TRAIN_TRIALS.csv`를 열거나 수정하지 않았고, 장부 writer 상태도 확인하지 않았다. 따라서 새 백테스트를 시작하지 않았다.

## 재현 범위

이번 집계는 실행 CSV 4개를 순차 읽어 행 수, `exectype`, `execinst`, `lastliquidityind`, `ordstatus`, `symbol`의 빈도와 `lastqty`/`lastpx` 공란 수만 계산했다. CSV 원시 행, 계정 식별값, 주문 식별값은 출력하지 않았다. 결과 파일·임시 파일·캐시를 새로 만들지 않았다. 이 스키마 집계는 전략 백테스트가 아니다.
