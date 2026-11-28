# 로컬 Binance BASEBTC 고정 코호트 파일명 인벤토리 게이트

확인일: 2026-11-28 (Asia/Seoul)
범위: 정규 데이터 루트 아래 Binance spot 1-minute parquet 파일의 폴더·파일명·바이트 메타데이터와 고정 BASEBTC 코호트 대조. parquet 행·TRAIN_TRIALS 장부 행·외부 객체 응답은 읽지 않았다.

## 결론

현재 로컬 `spot_klines_1m` 파일 집합으로는 고정 29개 BASEBTC 쌍의 2018년·2022년 자료를 입증할 수 없다. 두 해 모두 심볼 폴더 기준 0/29 쌍이 발견돼 R47/R48 데이터 게이트는 닫힌 상태다.

## 확인된 로컬 인벤토리

- 연구 실행에 정규 데이터 환경변수 `TRADING_DATA_DIR=/Users/user/CODE/Coin_Trade/trading_data`를 설정했다.
- `external/crypto/binance/spot_klines_1m/`에는 2,442개 파일, 총 4,531,575,069 bytes, 33개 심볼 디렉터리가 있다.
- 파일명에 `2018`이 있는 월별 산출물은 79개, `2022`는 286개다. 이 숫자는 전체 심볼의 기간별 파일명 합이며, 고정 BASEBTC 코호트의 보유를 뜻하지 않는다.
- 고정 코호트 사전등록의 BTC benchmark 제외 29개 pair(예: `XRPBTC`, `ETHBTC`, `BCHBTC`, `ADABTC` 등)를 파일 경로로 각각 대조했다. `spot_klines_1m/<PAIR>/2018-*.parquet` 및 `.../2022-*.parquet` 경로는 29개 모두에서 발견되지 않았다: 2018 0/29, 2022 0/29.
- 이는 로컬 1-minute parquet 파일에 대한 메타데이터 결과다. 고정 사전등록이 요구하는 Binance 공식 월별 1-hour ZIP 객체의 존재/부재를 판정하지 않으며, 두 주기를 서로 대체하지 않는다.

## 사전등록과의 연결

- 비교 목록은 [R47/R48 계획 초안](PLAN_R47_R48_DISTINCT_OB_LIFECYCLES_20261128.md)과 [Binance BASEBTC 객체-matrix 사전등록](PREREG_BINANCE_SPOT_CMC201801_TOP30_BASEBTC_1H_OBJECT_MATRIX_20261127.md)에 고정된 CMC 2018 상위 30자산 중 BTC benchmark를 제외한 29쌍이다.
- 기존 prereg는 2018·2022 월별 공식 1-hour ZIP 및 checksum key 확인, Binance Vision 사용권·지역 자격을 별도 게이트로 둔다. 이 인벤토리는 그 요구를 통과시키지 않는다.
- quote, venue, candle interval, 자산 cohort를 바꿔 로컬 1m 데이터의 빈 곳을 채우지 않는다. 그 변경은 독립된 새 prereg 없이 실행할 수 없다.

## 이번 단계에서 하지 않은 것

- parquet 가격행 읽기, ZIP/API/HTTP 요청, 데이터 다운로드, 변환·리샘플링, 백테스트, 테스트, 장부 읽기·쓰기, R47/R48 prereg 수정은 하지 않았다.
- 새 파일은 이 저장소 안에만 만들었다. 가격자료 전용 경로 밖에 연구 산출물을 만들지 않았다.

## 다음 단계

기존 공식 객체 조사 기록에서 Binance Vision의 사용권·지역 자격과 1-hour key-name 증거를 확인한다. 사용자 승인·공식 근거·고정 코호트 게이트가 모두 충족되지 않으면 외부 객체를 요청하거나 전략 실행을 시작하지 않는다. 동시에 KR/US 데이터 경로에서 무상·비로그인·명시적 개인 연구 허용과 PIT/상폐 가격 완전성을 함께 충족하는 경로 탐색을 이어간다.
