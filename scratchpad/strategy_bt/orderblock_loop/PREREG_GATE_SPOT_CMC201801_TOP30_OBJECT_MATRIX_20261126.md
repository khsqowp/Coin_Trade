# 사전등록 — 2018 기준 상위 30 코인 Gate Spot 월 객체 matrix

등록 시점: 2026-11-26
유형: 사후성과를 보지 않는 30자산 데이터 source availability 진단. 720개 HTTP HEAD, 응답본문 0 bytes. 전략 탐색·시도횟수 통계가 아니다.

## 목적

생존한 현재 코인을 골라 과거로 소급하지 않도록, CoinMarketCap의 2018-01-01 역사 스냅샷에서 처음 표시된 30자산을 고정한다. 이 30자산의 Gate spot 4h 월별 파일 객체가 2018년과 2022년에 어떻게 보존됐는지 확인한다. 2022는 2018 고정 코호트의 미래 지속성과 상폐·공백 문제를 보려는 coverage 검증일 뿐, 그 해에 존재하지 않는 심볼을 표본에서 빼지 않는다.

스냅샷 출처는 [CoinMarketCap Historical Snapshot 2018-01-01](https://coinmarketcap.com/historical/20180101/)이다. 페이지에 rank 1–20은 번호가 표시되고, 그 다음 순서의 이름 10개는 ICON부터 Waves까지 연속해서 표시되지만 text rendering에는 각 순위 숫자가 없다. 이 matrix는 화면상 순서대로 첫 30 항목을 고정한다. 30자산 membership만 사용하며 가격·수익·24h 변동률은 사용하지 않는다.

## 고정 코호트와 Gate pair 매핑

Gate pair 명명은 CMC 명칭을 결과에 따라 바꾸지 않도록 이 문서에서 미리 고정했다. 2018 CMC ticker `MIOTA`는 Gate market base `IOTA`로 매핑한다. CMC `BCC`는 snapshot의 이름 `BitConnect`를 따르며, Bitcoin Cash(`BCH`)와 다른 자산으로 취급한다. BTC benchmark pair는 `BTC_USDT`; 나머지 코인은 모두 `ASSET_BTC`이며 Tether는 `USDT_BTC`다.

| CMC 화면 순번 | CMC 자산 / ticker | 고정 Gate spot pair |
|---:|---|---|
| 1 | Bitcoin / BTC | BTC_USDT |
| 2 | XRP / XRP | XRP_BTC |
| 3 | Ethereum / ETH | ETH_BTC |
| 4 | Bitcoin Cash / BCH | BCH_BTC |
| 5 | Cardano / ADA | ADA_BTC |
| 6 | Litecoin / LTC | LTC_BTC |
| 7 | IOTA / MIOTA | IOTA_BTC |
| 8 | NEM / XEM | XEM_BTC |
| 9 | Stellar / XLM | XLM_BTC |
| 10 | Dash / DASH | DASH_BTC |
| 11 | Monero / XMR | XMR_BTC |
| 12 | Neo / NEO | NEO_BTC |
| 13 | EOS / EOS | EOS_BTC |
| 14 | Bitcoin Gold / BTG | BTG_BTC |
| 15 | Qtum / QTUM | QTUM_BTC |
| 16 | Nano / NANO | NANO_BTC |
| 17 | TRON / TRX | TRX_BTC |
| 18 | Ethereum Classic / ETC | ETC_BTC |
| 19 | Lisk / LSK | LSK_BTC |
| 20 | BitConnect / BCC | BCC_BTC |
| 21 | ICON / ICX | ICX_BTC |
| 22 | Verge / XVG | XVG_BTC |
| 23 | BitShares / BTS | BTS_BTC |
| 24 | OmiseGO / OMG | OMG_BTC |
| 25 | Zcash / ZEC | ZEC_BTC |
| 26 | Ardor / ARDR | ARDR_BTC |
| 27 | Stratis / STRAT | STRAT_BTC |
| 28 | Populous / PPT | PPT_BTC |
| 29 | Tether / USDT | USDT_BTC |
| 30 | Waves / WAVES | WAVES_BTC |

## 수행 범위와 판정

- 각 pair의 `spot/candlesticks_4h` archive path에 2018-01~2018-12, 2022-01~2022-12 월 객체 720개를 HEAD한다. 확인 필드는 HTTP 상태와 Content-Length뿐이다. 이미 등록·검증한 ADA_BTC 파일은 재다운로드하지 않는다.
- 모든 30개 pair는 cohort 안에 그대로 남긴다. object가 없는 월은 missing로 기록하며 이름 변경·대체 quote·대체 코인으로 사후 수정하지 않는다. 2018/2022의 asset count는 원래 고정 30을 분모로 센다.
- HTTP 200은 해당 주소 객체가 있다는 뜻이다. 데이터 행 존재·유효봉·4h 연속성·상장시점·상장폐지 대가·사용권·거래가능성은 입증하지 않는다.
- 이 probe가 확인할 것은 30 pair의 월별 객체 coverage뿐이다. 같은 30자산이 양년을 통과해도 별도 권리·PIT·price integrity·execution·fee/funding·OOS·multiple-testing gate 전에는 전략 실행이나 G 통과로 처리하지 않는다.
- 403/404/5xx/네트워크 오류를 구분하여 기록하고, 네트워크 오류를 부재로 계산하지 않는다. 출력값으로 결과를 고르고 코호트를 교체하지 않는다.

## 실행 경계

응답본문 다운로드, 계정/API key 생성, API endpoint 사용, 가격/수익 분석, cutoff 이후 데이터 열람, 연구 장부 접근, 실거래, 비용 지출, 저장소 밖 파일 생성을 하지 않는다. metadata probe는 고정 cohort에 대해서만 수행한다.
