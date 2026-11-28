# 사전등록 — Binance Spot raw trades fixed-29 객체 목록 matrix

등록일: 2026-11-28 (Asia/Seoul)
상태: 공개 정적 object listing metadata만 대사

## 목적

Binance Spot 1h klines는 고정 29개 중 19/29, Spot `aggTrades`는 20/29에서만 2018년·2022년 각 12/12 ZIP/checksum key를 충족했다. 다음 고정 자료 가설은 Spot 개별 `trades` 월 아카이브다. 기존 연구의 2018년 BTCUSDT·ETHUSDT·BNBUSDT·LTCUSDT 48개 파일은 별도 전환 및 품질 감사에 이미 쓰였으므로, 그 네 쌍의 같은 2018 object listing은 재조회하지 않는다. 이 screen은 나머지 fixed-29/2022 coverage 및 고정 quote 순서상 eligible asset 수만 판정한다.

## 고정 cohort·기간·quote

- 분모는 `PREREG_BINANCE_SPOT_CMC201801_TOP30_BASEBTC_1H_OBJECT_MATRIX_20261127.md`에 등록된 CMC 2018 상위 30자산에서 BTC benchmark를 뺀 고정 29자산이다. 정체성·순번·alias를 바꾸지 않는다. `BCC`는 unresolved 실패로 유지하며 요청하지 않는다. `MIOTA→IOTA`는 기존 alias만 쓴다.
- 고정 기간은 2018-01~12 및 2022-01~12다. 2026-06-01 이후 데이터는 요청하거나 열지 않는다.
- quote 순서는 자산별 `BTC → USDT → ETH → BNB`다. 앞선 quote에서 양쪽 연도가 정상 목록화됐지만 둘 중 하나가 12개월보다 적을 때만 다음 quote를 확인한다. quote 목록 오류·parse failure가 있으면 quote priority를 평가할 수 없으므로 해당 자산은 `unverified`로 고정하며 다른 quote로 넘어가지 않는다.
- 고정 key 형식은 `data/spot/monthly/trades/<PAIR>/<PAIR>-trades-<YYYY>-<MM>.zip` 및 같은 경로의 `.zip.CHECKSUM`이다. 이 파일 형식은 기존 BNB 2018-02 고정 사전등록과 Binance Public Data의 월별 trades 설명을 따른다.

## 허용 조회와 판정

- endpoint는 공식 Data Collection 페이지에서 확인한 `https://s3-ap-northeast-1.amazonaws.com/data.binance.vision`으로 고정한다. 익명 `ListObjectsV2` key-prefix listing만 허용하며 인증·서명·계정·key를 쓰지 않는다.
- 응답에서 `Key` 이름과 pagination completion만 메모리에서 읽는다. ZIP/checksum `GET`/`HEAD`, 본문·hash 값, 가격·수량·시각·거래 ID 행, ETag 및 기타 response 필드는 요청·출력·저장하지 않는다.
- pair-year가 12개의 월별 ZIP과 각 `.zip.CHECKSUM` key를 모두 가질 때 12/12다. 단일 quote가 두 연도 각각 12/12인 identity-valid asset을 완전 자산으로 센다. 29개 고정 분모에서 ≥25면 `SOURCE_SCREEN_PASS`, 미만이면 `SOURCE_SCREEN_FAIL`이다.
- 목록 요청 오류·파싱 불확실성·불완전 pagination은 `unverified`; object 없음으로 간주하지 않는다. 기존 BTC/ETH/BNB/LTC 2018 raw trades 범위는 결과에 합산하지 않으며, 동일 prefix를 다시 요청하지 않는다.

## 실행 제한

- `TRADING_DATA_DIR=/Users/user/CODE/Coin_Trade/trading_data`를 설정한다. listing 결과를 로컬 파일로 저장하지 않는다. 임시·cache 파일을 만들지 않는다.
- 공유 `TRAIN_TRIALS.csv` 등 ledger, trade object 본문, 가격 행, checksum 본문, exchange market-data API는 금지한다. download, 계정·key, 비용, 백테스트·테스트 실행도 금지한다.
- 이 screen 통과는 전략 실행 승인이 아니다. 25/29 이상이어도 별도 source provenance·license·원본 무결성·continuity·PIT·체결/비용 및 전략 G gate가 통과하기 전에는 backtest하지 않는다.
