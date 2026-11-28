# BASEBTC 공식 아카이브 목록 DNS 사전 점검 — 2026-11-27

## 목적 및 사전등록

이 확인은 `PREREG_BINANCE_SPOT_CMC201801_TOP30_BASEBTC_1H_OBJECT_MATRIX_20261127.md`의 첫 허용 점검만 수행했다. 고정 probe는 공식 Binance archive host의 `XRPBTC-1h-2018-` key prefix다. 허용 응답은 XML key, size, last-modified, pagination metadata다. ZIP/checksum 객체를 다운로드하거나 가격·거래 데이터에 접근하지 않는다.

## 실행 및 관측

- 명령은 저장소 작업 디렉터리에서 실행했고 `TRADING_DATA_DIR=/Users/user/CODE/Coin_Trade/trading_data`를 `curl`과 `python -B`에 각각 전달했다. 임시파일이나 캐시를 만들지 않았다.
- 익명 HTTPS `ListObjectsV2` 요청은 HTTP 응답을 받기 전에 `curl: (6) Could not resolve host: data.binance.vision`으로 실패했다.
- 이어진 XML 파서는 빈 입력 때문에 `ParseError: no element found`를 냈다. 이는 bucket의 XML 응답이 아니며 객체 부재·접근 거부·존재를 판정하지 않는다.
- 결과 상태는 `unverified`다. prereg의 실패 시 중단 기준에 따라 이번 조사에서 다른 prefix를 요청하지 않았고, archive 파일을 내려받지 않았다.

## 판정과 다음 단계

BASEBTC coverage gate는 닫힌 상태이며 25/29 coverage 충족 여부는 확인되지 않았다. 재개는 DNS/network가 허용된 공식 데이터 경로에서 동일한 고정 probe를 먼저 성공시키고 XML metadata만 반환하는 환경에서만 가능하다. 이 시도는 전략 성과·데이터 이용권·연속성·PIT·G 통과의 증거가 아니다.

## 2026-11-27 로컬 보유자료 대조

- 사전등록의 고정 BASEBTC 후보 pair 29개를 같은 저장소의 `trading_data/external/crypto/MANIFEST.csv`에 있는 Binance Spot `spot_klines_1m` 경로와 대조했다. 해당 29개 pair에 대응하는 로컬 월별 파일 manifest 행은 0개였다.
- 이는 로컬에 해당 BASEBTC 사본이 없다는 뜻뿐이다. 공식 원격 archive에 객체가 없다는 판정은 아니며, 전날 DNS 실패 결과는 계속 `unverified`다.
- 기존 로컬 USD-M 1분봉은 별도 보고서에서 2018년 0/35 심볼, 2022년 23/35 심볼의 12개월 월 파일을 확인했다. 따라서 현 로컬 저장자료만으로 BASEBTC 후보 25/29 기준이나 R44 2018 regime 조건을 대체할 수 없다.

`TRAIN_TRIALS.csv`와 가격 데이터는 읽거나 수정하지 않았다. 테스트 또는 백테스트는 실행하지 않았다.
