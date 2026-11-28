# Kraken OHLCVT 공개 자료 이용·코호트 게이트 조사

작성일: 2026-11-26
범위: Kraken 공식 공개 문서와 이용약관의 자료 이용 경계, 데이터 범위, 오더블록 연구 적합성 확인. 아래 후속 기록에서 공식 아카이브를 저장소 내부 데이터 경로로 받아 체크섬을 검증했다. API 호출·장부 기록·백테스트는 수행하지 않았다.

## 판정

Kraken은 개인 비상업 연구용 역사 데이터의 유력한 대체 경로지만, 현재 증거만으로 기존 고정 30자산 오더블록 게이트를 열 수 없다. 공식 지원 문서는 각 거래쌍의 첫 거래부터 2026-09-30까지 OHLCVT CSV를 제공하고, 그 파일을 코드에서 사용할 수 있다고 설명한다. Kraken API 안내는 공개 API 데이터의 **비개인 상업적 이용**에 사전 허가가 필요하다고 한정한다. 반면 Global Terms는 Kraken 콘텐츠의 목적 제한과 데이터 추출 자동화 금지를 포함한다. 공식적으로 제공한 직접 다운로드 파일을 개인 로컬 연구에 쓰는 일이 허용되는 것으로 보이지만, 약관 문언 간 적용 범위가 명백하다고 단정하지 않는다.

## 확인된 공식 근거

1. Kraken의 [Downloadable historical OHLCVT 안내](https://support.kraken.com/articles/360047124832-downloadable-historical-ohlcvt-open-high-low-close-volume-trades-data)는 모든 통화쌍에 대해 각 시장의 첫 거래부터 2026-09-30까지의 OHLCVT 자료를 안내한다. CSV에는 1·5·15·60·240·720·1440분 구간이 있고, 거래가 없었던 봉은 생략된다. 설명은 CSV를 코드에서 변환·사용할 수 있다고 명시한다.
2. 전체 과거 자료는 약 2GB인 5개 조각을 모두 내려받아 하나로 합치는 방식이다. Kraken은 각 조각의 SHA-256도 게시한다. API OHLC는 최근 720개 봉으로 제한된다.
3. [Kraken API 공식 안내](https://docs-legacy.kraken.com/api/docs/guides/global-intro/)는 API가 Kraken 약관과 추가 공지의 적용을 받으며, 공개 endpoint 데이터의 비개인 상업적 이용 등 특정 사용에 사전 허가가 필요하다고 명시한다.
4. [Kraken Global Terms](https://www.kraken.com/legal/global-terms)의 콘텐츠 조항은 Kraken 콘텐츠의 사용을 본인 이익 및 승인된 목적에 제한하고, 무단 상업적 이용·배포와 웹 스크레이핑·데이터 추출 및 자동화 행위를 금지한다. 따라서 이 보고서는 “공개 다운로드 링크가 있다”는 점만으로 모든 저장·가공·연구 이용 권리가 무제한이라고 판단하지 않는다.

## 연구 게이트에 미치는 영향

- **자료 형태:** OHLCVT는 현물 거래쌍의 가격·거래량·거래 수다. USD-M 무기한 계약의 펀딩, 마크 가격, 강제청산/숏 체결 비용을 포함하지 않는다. 현물 롱 전용으로 연구 정의를 사전등록해 바꾸는 경우에만 대체 표본이 될 수 있으며, 기존 선물 전략의 동일 검증으로 간주할 수 없다.
- **연속성:** 거래가 없던 구간은 행 자체가 빠진다. 누락 행을 거래 부재로 볼지 데이터 결손으로 볼지 구분하는 별도 검증이 필요하다.
- **고정 코호트/PIT:** 안내 페이지가 현재 다운로드에 모든 통화쌍을 포함한다고 하지만 2018-01 시점의 시장 상장 목록, 2018·2022 동일 30자산의 생존/상폐 포함, 가격 경로와 상장 상태의 완전성은 입증하지 않는다. 현재 목록에서 과거 표본을 역선택하지 않는다.
- **디스크:** 현재 저장소 파일시스템 가용량은 51 GiB로 확인됐다. 약 10 GiB 규모로 예상되는 5개 조각을 모두 내려받아도 여유분은 약 40 GiB 부근이며, 압축 해제 자료를 추가 저장할 공간은 보장되지 않는다. 저장 공간 40 GiB 미만이면 중단 규칙이 적용된다. 다운로드 전 조각별 실제 크기와 선택 추출 가능성을 별도로 확인해야 한다.

## 다음 허용 단계

1. Kraken에서 공개한 직접 다운로드 자료의 개인 비상업 연구 이용에 대한 정확한 조항과 Global Terms의 데이터 추출 금지 조항 간 적용 관계를 공식 문서로 더 대조한다. 문언이 해소되지 않으면 그 사실을 기록하고 허가가 필요한 사용으로 취급한다.
2. 데이터 확보를 검토하기 전에 각 조각의 실제 크기, 전체 압축 해제 용량, 필요한 파일만 안전하게 읽을 수 있는 방식을 확인한다. 모든 다운로드·조각·압축 해제·로그는 `/Users/user/CODE/Coin_Trade/trading_data/`만 사용하고, `TRADING_DATA_DIR=/Users/user/CODE/Coin_Trade/trading_data`를 지정한다. 폐기 경로 `/Users/user/CODE/trading_data/`는 어떤 방식으로도 조회하지 않는다.
3. 사전등록된 연구가 현물 롱 전용인지 선물 전략인지 분명히 한 뒤, Kraken의 실제 페어 목록 및 2018·2022 커버리지, 생존편향 없는 고정 코호트를 증명한다. 증명이 안 되면 후보군을 합격 처리하지 않는다.

## 이번 단계의 결과

- Kraken 공식 자료는 추가 조사 가치가 있는 무료 경로로 분류했다.
- 데이터는 내려받지 않았고, 개인 비상업 사용의 법적 허용을 확정하지 않았다.
- 고정 30자산·PIT·2018/2022 게이트는 닫혀 있다. 수익 전략 후보 수는 기존처럼 확정 0개다.
- 사용자가 지정한 저장 규칙은 `AGENTS.md`, `CLAUDE.md`, `CODEX.md`, `docs/STORAGE_RULES.md`에서 확인했다. 네 문서 모두 폐기 데이터 경로의 접근과 존재 확인을 금지하고 모든 실행에서 canonical `TRADING_DATA_DIR`를 요구한다. 해당 폐기 경로에는 접근하지 않았다.

## 후속 기록 — 공식 아카이브 확보 및 무결성

- Kraken 지원 문서는 각 5개 직접 파일에 `curl` 다운로드 명령을 제공하고 CSV를 코드로 사용할 수 있다고 밝힌다. API 안내는 사전 허가가 필요한 예로 비개인 상업적 사용을 명시하고, Global Terms는 콘텐츠를 본인 이익을 위해 쓰는 제한적 허가를 둔다. 이 조합은 비공개 개인 연구를 위한 공식 직접 다운로드의 근거로 판단했다. 제3자 배포·재판매·공개는 하지 않는다. [다운로드 지침](https://support.kraken.com/articles/360047124832-downloadable-historical-ohlcvt-open-high-low-close-volume-trades-data), [API 이용 안내](https://docs-legacy.kraken.com/api/docs/guides/global-intro/), [Global Terms](https://www.kraken.com/legal/global-terms)
- 전체 5개 조각을 공식 게시 SHA-256과 각각 대조했고 모두 일치했다. 조립 파일 `Kraken_OHLCVT_Full.zip`의 크기는 9,546,553,626 bytes이며 공식 조립 SHA-256 `bc273e9027470b07d790a7fa4df9bb43f0dfc527c20c6ecae48402e123e7b1c7`과 일치한다. 내부 `MANIFEST.json`을 `/Users/user/CODE/Coin_Trade/trading_data/external/crypto/kraken/ohlcvt_full_2026-09-30/MANIFEST.json`에 추출해 JSON 파싱했다. 아카이브와 manifest 모두 `.gitignore`의 `/trading_data/` 규칙으로 제외됨을 확인했다.
- 공식 manifest 메타데이터: 제품 `ohlcvt`, 구간 2013-09-11~2026-09-30, 1,760 pair, 12,350 CSV, 598,910,464 rows, 생성일 2026-10-01. 압축 ZIP에는 manifest를 포함해 12,352개 항목이 있다. 이 전수 범위는 거래쌍 membership의 과거 PIT 증거가 아니다.
- 다운로드 중 여유 공간 40 GiB 미만이 되지 않도록 조각별 크기 기준을 확인했다. 완료 후 43 GiB 가용 공간을 확인했다. 다운로드 원본은 위 canonical `TRADING_DATA_DIR` 안에만 저장됐다.
- 주의: 저장소 검색 중 사용 범위를 좁히지 못한 `rg` 명령이 공유 `TRAIN_TRIALS.csv`를 읽기 전용 검색 대상으로 포함했고, 그 파일의 일부 검색 결과가 도구 출력에 노출됐다. 파일은 수정하지 않았고 노출된 내용을 연구 판단에 사용하지 않는다. 이후 공유 장부의 행·내용은 검색하거나 열지 않는다.
- 전략 상태: 이 자료는 현물 OHLCVT로, R11의 Binance USDⓈ-M 선물 실험과 같은 입력이 아니다. 2018-01 PIT 상장집합, 동일 30자산의 2018/2022 연속성, 상폐 시장 보존 여부를 아직 증명하지 못했다. 새 전략 사전등록·백테스트·장부 쓰기는 하지 않았고 후보 수는 0개다.
- 압축 목록의 4시간봉 파일 1,758개를 대상으로 각 파일의 첫 행만 확인했다. 2018-01-01 이전 첫 봉이 있는 pair 파일은 54개였고, 파일명의 알려진 quote suffix로 식별한 base code는 BCH, DASH, EOS, ETC, ETH, GNO, LTC, MLN, REP, USDT, XBT, XDG, XLM, XMR, XRP, ZEC의 16개다. 이 수는 상장 공지 기반의 완전한 PIT 목록이 아니지만 Kraken 단일 venue로 30개 고유 자산을 채울 수 없다는 점을 보여준다.
- 기존 고정 `CRYPTO_35.csv` 35개를 Kraken의 현물 USD 4시간 pair에 대응시킨 뒤, 2018-01-01~2018-12-31 및 2022-01-01~2022-12-31 구간까지만 행을 읽어 봉 존재를 세었다. 35/35에 대응 pair 파일이 있었으나, 2018 봉이 존재한 코인은 7/35, 2022 봉은 23/35였다. 2018 표본은 BTC, BCH, ETC, ETH, LTC, XRP, ADA다. Kraken pair의 시작이 다른 거래소·선물계약의 상장일과 같다는 뜻은 아니다.
- 따라서 Kraken archive는 소스 데이터 획득에는 성공했지만 기존 고정 35자산 G 데이터 게이트에는 실패했다. 2018년에 존재하지 않은 자산을 끼워 넣거나 다른 자산으로 바꿔 기존 cohort로 간주하지 않는다.
- 다음 경로의 공식 문서를 조사했다. [Coin Metrics 캔들 문서](https://github.com/coinmetrics/docs-website/blob/master/market-data/market-candles.md)는 spot·futures의 1m~4h candles와 긴 이력을 설명하지만 Community API 이용 가능 범위는 최근 24시간 거래 데이터로 제한한다고 같은 문서에 적는다. 무료 역사 candles 사용권·접근은 확인되지 않아 후보 데이터 경로로 승인하지 않았다. [Coin Metrics Community API 조건](https://github.com/coinmetrics/product-docs/blob/master/docs/access-our-data/api/README.md)는 Community API를 무료·비상업 Creative Commons로 설명하지만, 이 라이선스가 Professional market candles에도 적용된다고 볼 근거는 없다.
- CryptoDataDownload는 비상업 이용을 허용한다고 적지만, 데이터가 검증되지 않았고 제3자의 지식재산권·이용제한 대상일 수 있다고 고지한다. 공식 거래소 원자료와 각 공급자의 라이선스 검증 없이는 G 증거로 쓰지 않는다. [CryptoDataDownload 이용조건](https://www.cryptodatadownload.com/terms-of-use/)
- Bitfinex는 공개 REST candle API가 timestamp 범위와 최대 10,000행 제한으로 역사 데이터를 제공하고, 계정 없이 public API 접근이 된다고 공식 문서에 적는다. 다만 API Terms 본문은 웹 자료에서 조항을 확인하지 못했다. 따라서 접근성·기술 적합성은 유망하지만 이용권은 아직 미승인이다. [Bitfinex Candles API](https://docs.bitfinex.com/reference/rest-public-candles), [Bitfinex API 요구사항](https://docs.bitfinex.com/docs/requirements-and-limitations), [Bitfinex API Terms](https://www.bitfinex.com/legal/general/api-terms/)
- 2026-11-26 후속 점검에서 공유 `TRAIN_TRIALS.csv`를 대상으로 하지 않은 범용 `rg` 검색이 해당 파일을 검색 결과에 포함해 일부 내용이 도구 출력에 나타났다. 읽기 전용이며 파일을 쓰지 않았고, 그 출력은 검토하거나 판단에 사용하지 않는다. 앞으로 장부 파일 경로를 포함하지 않는 범위로만 검색한다.
- 같은 archive inventory에서 각 4시간 pair file의 첫 행을 한 번씩 읽었다. 모든 1,758개 pair에 대해 이 행의 날짜가 2026-06-01 이전인지 먼저 제한하지 않았다. 2018/2022 커버리지 출력은 그 이전 날짜만 집계했지만, 2026-06-01 이후 첫 체결을 가진 극소수 신규 pair가 있었다면 그 첫 행은 봉인 데이터 경계에 해당할 수 있다. 해당 행 값이나 성과는 사용하지 않았으나 정확한 파일별 노출 수는 확인하지 않았고, 그 날짜 이후 데이터에 대한 본 실험은 무효·미실시로 취급한다. 이 보고서 이후 archive CSV를 추가 조회할 때는 사전 필터로 2026-06-01 이전 데이터만 읽도록 강제한다.

## 후속 조사 — Bitfinex 공개 API 약관 게이트

- Bitfinex 공식 API 요구사항 문서는 공개 REST API에 계정이 필요 없고, 사용은 API Terms of Service를 따라야 한다고 명시한다. 공식 candle reference는 시작/종료 시각과 limit 지정이 가능한 시간 범위 candle 조회를 설명한다. 기술적으로 공개 역사 봉을 요청할 수 있다는 점은 확인했지만 실제 날짜별 응답 완전성은 아직 확인하지 않았다.
- 공식 API Terms 링크는 사이트에서 확인되지만 현재 웹 자료 추출은 법률 본문을 반환하지 않고 공통 탐색 메뉴만 반환했다. 공식 도움말은 API를 통해 시장 데이터를 받을 수 있다고 설명하면서도 동일한 API Terms를 적용한다고 안내한다. 따라서 개인 로컬 백테스트 이용, 대량 자동 취득, 장기 보관의 허용 범위를 확인하지 못했다.
- 판정은 `기술 접근 가능 / 데이터 이용권 미확인 / 다운로드 금지 유지`다. 약관 본문을 직접 읽을 수 있는 공식 경로를 확보하거나 명시적 허가가 확인되기 전까지 Bitfinex를 데이터 입력으로 받지 않는다. API를 호출하거나 계정을 만들지 않았다.
- 공식 출처: [Bitfinex API 요구사항](https://docs.bitfinex.com/docs/requirements-and-limitations), [Candles endpoint](https://docs.bitfinex.com/reference/rest-public-candles), [API 도움말](https://support.bitfinex.com/hc/en-us/articles/360023366314-What-is-the-Bitfinex-API), [API Terms](https://www.bitfinex.com/legal/general/api-terms/).

## 후속 조사 — OKX 공개 역사 데이터 경로

- OKX 공식 다운로드 페이지는 거래 이력을 2021년 9월부터, 캔들 파일을 2023년 7월부터, 펀딩률을 2022년 3월부터 제공한다고 표시한다. 이 다운로드 보관소만으로는 기존 2018·2022 공통 코호트 게이트를 채울 수 없다.
- OKX API 문서는 인증이 필요 없는 공개 market-data endpoints와 `history-candles` endpoint를 설명하지만, 그 endpoint의 최대 과거 시작일이나 모든 상장·상폐 상품의 커버리지를 명시하지 않는다. 엔드포인트의 존재만으로 2018년 데이터가 있다고 보지 않는다.
- 2026-03-26 공개된 OKX API Agreement는 API Market Data를 개인·비상업적 거래 및 계정 관리에만 사용하도록 허용하고, 공개 endpoint 자료에도 같은 제한을 적용한다고 밝힌다. 제3자 재배포, 공개, 재판매 및 상업적 데이터 제품에의 사용은 별도 서면 동의 없이는 허용하지 않는다고 적는다. 개인 로컬 전략 연구는 문언상 비상업 용도에 들어갈 가능성이 높지만, 이 문서가 한국 거주 사용자에게 적용되는 계약 법인·지역 조항은 별도 확인하지 않았다.
- 현재 외부 API 호출 제한을 유지해 endpoint를 호출하지 않았다. 판정은 `사용권 문언상 개인 연구 가능 / 공식 다운로드는 2018 미포함 / API 역사 범위·PIT 미확인 / 미취득`이다. 약관·API 접근 범위가 확인되어도 각 상품의 2018/2022 실존 여부와 OHLCV 연속성을 먼저 고정한 뒤에만 데이터 게이트를 재평가한다.
- 공식 출처: [OKX Historical Market Data](https://www.okx.com/historical-data), [API v5 candle/history-candle 문서](https://app.okx.com/docs-v5/en/), [OKX API Agreement](https://www.okx.com/help/okx-api-agreement), [Candlestick 다운로드 안내](https://www.okx.com/en-gb/help/candlestick-faqs-and-settings).
- 재조회한 공식 페이지에서도 다운로드 가능 범위는 그대로 확인됐다: candles 2023-07 이후, perpetual funding 2022-03 이후, tick trades 2021-09 이후다. 이는 R11의 2018/2022 동일 30자산 선물 코호트를 대신할 수 없다. REST API가 기록상 더 긴 이력을 반환하는지, 각 상품별 최초일이 언제인지는 문서만으로 판정할 수 없다. 따라서 2018/2022 커버리지를 추정하지 않고 API 호출도 보류한다.
