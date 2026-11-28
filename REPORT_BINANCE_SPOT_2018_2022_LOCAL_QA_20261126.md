# Binance 현물 2018·2022 데이터 품질 점검

기준일: 2026-11-26
범위: 로컬 Binance Spot 1분봉 4개 심볼의 2018·2022 원본 보유분 및 2018년 2월 공식 ZIP 대조. 성과 백테스트와 공유 장부 접근은 하지 않았다.

## 저장 경로 강제 규칙

`AGENTS.md`, `CLAUDE.md`, `CODEX.md`, `docs/STORAGE_RULES.md`에 데이터·캐시·로그·임시파일을 `/Users/user/CODE/Coin_Trade/trading_data/`에만 저장하고 매 실행에 `TRADING_DATA_DIR=/Users/user/CODE/Coin_Trade/trading_data`를 설정하도록 명시되어 있다. 폐기된 `/Users/user/CODE/trading_data/`는 읽기·쓰기뿐 아니라 존재 확인도 금지한다고 적었다. 이번 점검에서 해당 폐기 경로를 조회하지 않았다.

## 파일 무결성 및 봉 검사

- BTCUSDT, ETHUSDT, BNBUSDT, LTCUSDT의 2018·2022 월별 Parquet 48개를 검사했다.
- 48/48 파일의 SHA-256이 `MANIFEST.csv`와 일치했고, 실제 Parquet 행 수와 매니페스트 행 수도 일치했다.
- OHLC 형식 오류, 음수 거래량·체결 수, 중복 시각, 정렬 오류는 0건이었다.
- 2022년 네 심볼은 각 525,600행이며 분봉 간격·종가 시각 오류가 없었다. LTCUSDT에는 거래가 없는 봉 20개가 있었다.
- 2018년 행 수는 BTC 521,624, ETH 521,624, BNB 521,624, LTC 521,623이다. 각 심볼에서 9개 시간 공백 구간과 약 3,975~3,976분의 누락이 발견됐다. 가장 긴 공백은 2,010분이다. 공백 시점은 네 심볼에서 일치한다.
- 2018년 네 심볼마다 종가 시각 규칙 위반 5행이 있다. 2월에는 심볼별로 1,201행의 시작 시각이 정각 분에 맞지 않고 일정한 오프셋을 보였다. 거래 수 0인 행은 BTC 20, ETH 101, BNB 5,342, LTC 6,732행이다.

## 공식 ZIP 원본 대조

공식 Binance Vision의 2018년 2월 월별 ZIP과 `.CHECKSUM`을 저장소 내부 `trading_data/cache/spot_archive_recovery_audit/`에서 대조했다. 네 ZIP 모두 공식 체크섬과 파일 크기가 일치했고, ZIP 안 CSV의 행 수 및 시작·종료 시각 열은 로컬 Parquet에 그대로 반영되어 있었다. 따라서 2월의 시각 이상은 Parquet 변환에서 생긴 것이 아니라 배포된 원본에도 존재한다. 임의로 시각을 보정하지 않았다.

ZIP SHA-256:

| 심볼 | SHA-256 |
|---|---|
| BTCUSDT | `131667f0d4ff73685852d84a406e07f8a3fdf7037798b1bdb0519e7e987e19ad` |
| ETHUSDT | `efc4785f374ecfe70b5dd85f81e04e7c06f32acc9770f50602e6e57e41c8ee69` |
| BNBUSDT | `d102076d2c3f5bf4a8712c64f9a990be7c21e042cbfffc19a999f7b9296bab06` |
| LTCUSDT | `21d02c19a177240e0b39dae823f2992c996dd7bf7877817e36c2f8ca8630022c` |

## 고정 CRYPTO_35 공개 목록 커버리지

공식 공개 S3의 `data/spot/monthly/klines/{symbol}/1m/` 목록을 CRYPTO_35의 35개 심볼 각각에 대해 조회했다. 각 응답은 `IsTruncated=false`였으며 ZIP 객체 키만 메모리에서 확인했다. CSV/ZIP 시세 데이터는 이 단계에서 추가로 받지 않았다.

- 2018년 12개월 ZIP이 모두 게시된 심볼: BTCUSDT, ETHUSDT, BNBUSDT, LTCUSDT (4/35)
- 2018년 일부 월만 게시된 심볼: ADAUSDT 9개월, XRPUSDT 8개월, ETCUSDT 7개월, TRXUSDT 7개월
- 2018년 월별 ZIP이 없는 CRYPTO_35 심볼: 27개
- 2022년 12개월 ZIP이 모두 게시된 심볼: AAVEUSDT, ADAUSDT, ATOMUSDT, AVAXUSDT, BCHUSDT, BNBUSDT, BTCUSDT, CRVUSDT, DOGEUSDT, DOTUSDT, ETCUSDT, ETHUSDT, FILUSDT, HBARUSDT, INJUSDT, LINKUSDT, LTCUSDT, NEARUSDT, RUNEUSDT, SOLUSDT, TRXUSDT, UNIUSDT, XRPUSDT (23/35)
- 2022년 일부 월만 게시된 심볼: APTUSDT 3개월, OPUSDT 7개월. 나머지 10개는 2022 월별 ZIP이 없었다.
- 두 해 모두 12개월 ZIP이 있는 고정 심볼은 4/35다.

이 목록은 거래소가 해당 월별 ZIP 키를 게시했다는 사실만 입증한다. 시계열 연속성, 해당 코호트가 당시 거래 가능했던 전체 종목을 대표하는지, 상장폐지 종목의 완전성은 입증하지 않는다. 따라서 고정 35심볼 전체를 2018/2022 약세장 검증에 쓸 수 있다는 주장은 성립하지 않는다.

## 데이터 게이트 판정

2018년 네 심볼은 월 파일 보유만으로 연속 시계열이 입증되지 않았고, 공식 원본 자체에 비정상 시각이 있어 현재 형태로는 2018 약세장 검증에 사용할 수 없다. 2022년 네 심볼의 파일 내부 연속성은 통과했지만, 이 사실만으로 상장 이력 전체의 생존편향 없는 코호트나 전략 검증이 입증되지는 않는다. 2018/2022 둘 다 완전한 고정 심볼군을 확보했다는 근거도 없다. 따라서 이 점검은 전략 후보나 G 게이트를 통과시키지 않는다.

Binance Vision 공식 약관의 개인 비상업적·비생산 목적 과거 백테스트 허용 조항은 데이터 사용 경로의 참고 근거다: <https://github.com/binance/binance-public-data/blob/master/TERMS_AND_CONDITIONS.md>. 약관이 데이터의 완전성·정확성을 보증하지 않으며, 이를 데이터 품질 승인으로 해석하지 않는다. 공개 객체 목록 기준점: <https://s3-ap-northeast-1.amazonaws.com/data.binance.vision/>.

## 체결 재집계 파일럿

공식 공개 목록에 2018년 12개월 개별 체결 및 집계 체결 ZIP과 체크섬 키가 BTCUSDT, ETHUSDT, BNBUSDT, LTCUSDT 각각에 존재했다(각 유형 48 ZIP, 48 체크섬). 객체 존재는 파일 내용의 완전성을 증명하지 않으므로, 사전등록 후 BNBUSDT 2018-02 개별 체결 ZIP 한 개만 내려받아 확인했다. ZIP SHA-256은 공식 sidecar와 일치했다.

CSV 2,286,896행에서 체결 ID 범위 2,524,500–4,811,395는 내부적으로 연속이었고 ID 중복·역순, ID 공백, 체결시각 역행은 0이었다. UTC 분별로 38,209개 거래 분을 다시 집계했으나 기존 Kline과 체결 수 1,144분, 수량 및 거래대금 각각 1,195분이 달랐다. OHLC도 일부 분에서 일치하지 않았고, 거래 파일에 없는 비제로 Kline 1행이 있었다. Kline을 임의로 이동·수정하지 않았다. 이 파일럿은 체결 아카이브가 해당 Kline의 대체 정답임을 입증하지 못했으므로 2018 자료 게이트는 계속 닫혀 있다. 상세 사전등록과 결과는 [파일럿 기록](PREREG_SPOT_TRADE_REBUILD_BNB_2018_02.md)에 있다.

별도 사전등록 진단에서 각 기존 Kline의 게시된 원시 `open_time`부터 60초 구간을 그대로 사용했을 때, 모든 2,286,896개 체결이 해당 Kline 구간에 배정됐다. 거래 발생 38,210행 중 38,209행은 체결 수·수량·거래대금이 맞았고 OHLC는 전부 맞았다. 이는 UTC 분 재집계 불일치가 게시된 구간의 시간 경계 차이로 거의 설명될 수 있음을 보여준다. 하지만 남은 한 행의 수량 차이와 시각 규격 문제가 있어 데이터 수정·G 통과 증거로 보지 않는다. 다음 단계는 네 심볼의 2018년 모든 월에서 사전등록한 ID 연속성 및 구간별 집계 관계를 확인하는 것이다. [구간 진단 기록](scratchpad/strategy_bt/orderblock_loop/PREREG_SPOT_TRADE_BUCKET_DIAGNOSTIC_BNB_2018_02.md).

## 네 심볼 연간 자료 확보 및 실패 기록

BTCUSDT·ETHUSDT·BNBUSDT·LTCUSDT의 2018 개별 체결 월별 ZIP 48개를 공식 체크섬으로 검증해 모두 저장했다. 압축 ZIP 합계는 2,830,307,921 bytes이며 Coin_Trade 볼륨 여유는 다운로드 전 62,400,438,272 bytes, 다운로드 후 59,366,006,784 bytes였다.

연간 UTC 재집계 첫 실행에서 BTCUSDT 파일은 만들어졌으나 ETHUSDT 2018-05 파일의 시간 역행이 발견되어 멈췄다. BTC 파일은 유지했고 ETH partial과 실행 실패 JSON도 보존했다. ETH May의 4,045,765행에는 49,000개의 동일 ID·동일 필드 반복이 있었으며 관측 ID 구간 22,941,104–26,937,868의 고유 ID는 빠짐없이 모두 존재했다. 그럼에도 파일 순서는 시간·ID 역행 46건을 포함한다. 정렬·중복 제거를 적용해 원 prereg를 통과시킨 것으로 보지 않는다. 전체 변환 판정은 실패/미확정이며, 다른 세 심볼의 연간 품질 및 전체 UTC 산출물은 확인되지 않았다. [연간 prereg 및 실패기록](scratchpad/strategy_bt/orderblock_loop/PREREG_SPOT_TRADE_2018_ALL4.md), [ETH May 중복 감사](scratchpad/strategy_bt/orderblock_loop/PREREG_ETH_2018_05_DUPLICATE_AUDIT.md).

실패 뒤 48 ZIP 전체를 순서 대사한 결과, 나머지 47개 월 파일은 ID·체결시각 역행, 입력 순서 forward jump, 월 경계 ID 누락, 월 바깥 체결이 0이었다. ETH May의 반복행 49,000개만 제거해 본 첫 ID 출현 순서는 ID 역행 0, ID 누락 0, 체결시각 역행 0이었다. 이 결과는 특정 중복 이슈의 재현 가능한 탐색 복구 가능성만 뒷받침한다. 엄격 prereg는 실패로 고정하며, exact duplicate 처리 분기는 별도 실행 ID와 `.dedup_exploratory.parquet` 이름을 사용한다. [dedup 탐색 사전등록](scratchpad/strategy_bt/orderblock_loop/PREREG_SPOT_TRADE_2018_EXACT_DEDUP_BRANCH.md).

## 다음 작업

1. 이 불일치의 구조가 UTC 경계 정의 문제인지 원본 Kline의 분류 오류인지 추가로 설명할 독립 근거를 찾는다. 수익에 유리한 쪽을 사후 선택하지 않는다.
2. 필요성이 확인되면 별도 사전등록 후 다른 심볼 또는 인접 월 하나씩 제한된 데이터 품질 표본을 평가한다. 전체 자료 일괄 수집은 하지 않는다.
3. 월 파일 존재와 시계열 품질을 별도 지표로 유지한다. 2018년 누락·비정상 시각은 수정 근거가 확인되기 전까지 원본 보존 및 부적격 처리한다.
4. 데이터·코드·권리·사전등록 게이트가 모두 확인되기 전에는 전략 백테스트나 후보 선정을 하지 않는다.

## 후속 exact-dedup 탐색 결과 (2026-11-26)

별도 preregistration에 고정한 예외만 적용해 ETHUSDT 2018-05의 exact duplicate 49,000행을 제거하고, 네 심볼 48개 월별 trade ZIP에서 UTC 정렬 분봉을 만들었다. 48/48 공식 체크섬 재검증, ETH 고정 파일 SHA·행 수·ID 범위·중복 필드 검사가 통과했다. 전체 입력은 169,745,614행, ETH 예외 후 고유 체결은 169,696,614행이다. 원 엄격 변환 prereg의 실패는 그대로 유지되며 이 탐색 분기를 엄격 통과로 바꾸지 않는다.

실행 ID는 `20261126-exact-dedup-v1`이다. 네 출력 파일은 Coin_Trade 데이터 디렉터리 아래 `trading_data/cache/spot_trade_reconstruction_2018/canonical_utc/20261126-exact-dedup-v1/`에 저장됐고, 각각 `.dedup_exploratory.parquet`로 표시됐다. 각 파일의 별도 readback에서 요약 행 수·SHA 일치, UTC 분 정렬, 중복·역순 없음, 종가 시각 규칙, OHLC·수치 조건이 모두 통과했다. 무체결 분은 합성하지 않았다.

| 심볼 | 거래 발생 UTC 분 | 체결 없는 달력 분 | 공백 구간 수 | 최장 공백(분) | SHA-256 |
|---|---:|---:|---:|---:|---|
| BTCUSDT | 521,623 | 3,977 | 9 | 2,011 | `013dabd4992a46b2876d4cf56739e436625d501c26e8edc021641433e8a9bad9` |
| ETHUSDT | 521,543 | 4,057 | 87 | 2,011 | `6a0730837854e72ef5a20cfd059fa3645d3a0e6672d1c931895f8d2ee8b34b08` |
| BNBUSDT | 516,301 | 9,299 | 4,880 | 2,011 | `6e834abeba86841858243455db538b504721731cdbb8381f86f354a85a213cec` |
| LTCUSDT | 514,913 | 10,687 | 5,891 | 2,011 | `b176dcd2627fb66eb4441f853128b7ba794e7f684b1a77b0ac9dc7bee8f530eb` |

체결 이벤트는 모두 각 기존 Kline의 게시된 원시 `open_time`부터 60초인 비중첩 구간 안에 배정됐다. 그러나 네 심볼 모두 원본 Kline과의 집계 필드 일치 검증은 실패했다. 각 기존 Kline 파일에 UTC 분 경계에서 벗어난 시작 시각 1,201개가 있고, 심볼별 count 불일치 분은 40~49개, OHLC 필드별 불일치 분은 BTC 20/22/24/41, ETH 21/21/25/36, BNB 20/24/21/30, LTC 22/23/23/35다. 수량·거래대금 불일치 분도 심볼별 40~49개였다. 불일치의 원인은 확정되지 않았다.

판정은 **재집계 절차의 탐색 성공, 데이터 G 게이트는 계속 실패/미확정**이다. 새 UTC 파일은 기존 Kline의 대체 정답으로 입증되지 않았다. 데이터는 현물 네 심볼뿐이며, CRYPTO_35 중 2018·2022 모두 12개월 객체가 있는 것은 4/35다. PIT 전체 코호트, 상장폐지 완전성, 30자산 조건 및 USDⓈ-M 선물 동등성이 입증되지 않아 이 자료로 전략시험을 시작하지 않았다. 상세 입력·규칙·실패 범위는 [exact-dedup 탐색 기록](scratchpad/strategy_bt/orderblock_loop/PREREG_SPOT_TRADE_2018_EXACT_DEDUP_BRANCH.md)에 있다.
