# 사전등록 — Binance Spot aggTrades fixed-29 객체 목록 대사

등록일: 2026-11-28 (Asia/Seoul)
상태: 공개 정적 object listing metadata 전용

## 목적

기존 Binance Spot 1h kline 객체 게이트는 2026-11-28 공식 목록 보고서에서 고정 BASEBTC 29개 중 19개가 2018년과 2022년 각각 12/12 월 ZIP 및 checksum key를 가져 25/29 기준에 미달했다. 동일 key 목록을 재조회하지 않는다. 다음으로 다른 Binance Spot 자료 형태인 월별 `aggTrades`의 객체 key 범위만 판정한다. 이 screen은 kline의 캔들 품질, spot trade 내용, OB 체결흐름 흡수, 전략 수익 또는 기존 UM 결과를 입증하지 않는다.

## 고정 입력

- 유니버스: `PREREG_BINANCE_SPOT_CMC201801_TOP30_BASEBTC_1H_OBJECT_MATRIX_20261127.md`의 CMC 2018-01-01 상위 30 중 BTC benchmark 제외 29자산. rank 순서, 자산 정체성, `BCC` unresolved 실패, `MIOTA→IOTA` 단일 고정 alias를 변경하지 않는다.
- 기간: 2018-01~12 및 2022-01~12만.
- quote 순서: 자산별 `BTC → USDT → ETH → BNB`. 각 quote에서 2018·2022 양쪽 모두 12개월 ZIP+checksum key가 확인된 경우에만 첫 완전 quote로 고정한다. 이후 quote로 대체하지 않는다. `unverified`는 부재가 아니며 해당 자산은 통과 계산에 넣지 않는다.
- 고정 파일형식: `data/spot/monthly/aggTrades/<PAIR>/<PAIR>-aggTrades-<YYYY>-<MM>.zip` 및 같은 디렉터리의 `.zip.CHECKSUM`. Spot `aggTrades` 유형과 checksum convention은 [Binance Public Data README](https://github.com/binance/binance-public-data/blob/master/README.md), 샘플 월별 Spot aggTrades 주소는 [공식 저장소 이슈 #193](https://github.com/binance/binance-public-data/issues/193)에 문서화돼 있다.

## 허용 조회와 수치 기준

- 공개 공식 Binance Public Data bucket의 `ListObjectsV2` prefix listing만 허용한다. endpoint는 기존 공식 Binance Data Collection HTML에서 확인된 `https://s3-ap-northeast-1.amazonaws.com/data.binance.vision`으로 고정한다. 요청은 고정 pair·고정 연도 prefix로 한정하며 인증·서명·계정·API key를 사용하지 않는다.
- 응답에서 기록 가능한 것은 `Key`에 포함된 pair·연월·`.zip.CHECKSUM` 여부와 prefix별 pagination 완료 상태뿐이다. 객체 `GET`/`HEAD`, ZIP/CSV/checksum 본문, checksum 값, ETag, 가격·거래 행은 요청·저장·출력하지 않는다. 목록 응답은 디스크에 저장하지 않는다.
- 한 자산은 같은 고정 quote에서 두 연도 각각 12개 ZIP과 12개 대응 checksum key가 모두 확인될 때 완전하다. 고정 분모 29자산 중 완전 자산이 25개 이상일 때 `SOURCE_SCREEN_PASS`, 그 미만이면 `SOURCE_SCREEN_FAIL`이다.
- 요청 실패·파싱 오류·pagination 미완료는 `unverified`; 데이터 부재라고 바꾸지 않고 통과 자산으로 세지 않는다. 이미 성공/실패가 기록된 Kline object matrix는 조회하지 않는다.

## 실행 전·후 경계

- 실행 전에 모든 명령의 입력/출력, 캐시, 임시경로를 저장소 내부로 고정하고 정확한 `TRADING_DATA_DIR=/Users/user/CODE/Coin_Trade/trading_data`를 설정한다. 공개 S3 요청 외 네트워크, 데이터 API, 가격 endpoint는 사용하지 않는다.
- `TRAIN_TRIALS.csv` 및 모든 shared ledger 접근 금지. 파일 다운로드·계정·키·결제·백테스트·가격 행·테스트는 금지한다.
- `SOURCE_SCREEN_PASS`라도 별도 고정 전략 사전등록, local provenance/권리, checksum 본문 검증, 연속성, PIT, 비용·체결·OOS 및 G 검증 없이는 실험을 실행하지 않는다. 25개 기준 미달이면 quote, 자산, 날짜, 심볼 유니버스를 결과 뒤에 바꾸지 않는다.

## 사전등록 보충 v1.1 — 공식 endpoint 및 무효 probe 제외 (2026-11-28)

- 공식 Binance Data Collection 페이지가 노출한 `BUCKET_URL`은 `https://s3-ap-northeast-1.amazonaws.com/data.binance.vision`이다. 이 등록의 유효 요청은 이 endpoint만 사용한다. 기존 endpoint 기록: `PREREG_BINANCE_SPOT_BASEBTC_OFFICIAL_LISTING_ENDPOINT_V2_20261128.md`.
- 보충 전 동일 구조로 시도한 `s3.amazonaws.com` host의 ETHBTC 2018 prefix 요청은 `HTTPError`로 끝났다. 공식 고정 endpoint가 아니었으므로 관측·분모·부재 판정에서 제외한다. 유효 prefix 결과를 확인한 것으로 간주하지 않는다.
- 코호트, quote 순서, 기간, 25/29 기준, 허용 출력 필드는 바꾸지 않았다.
