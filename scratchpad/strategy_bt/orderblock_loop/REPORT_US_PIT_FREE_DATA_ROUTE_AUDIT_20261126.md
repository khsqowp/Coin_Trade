# 미국주식 무상 PIT·상폐수익 데이터 경로 감사

기준일: 2026-11-26
목표: 무료이며 개인 연구에 사용할 권리가 확인되고, 시점별 종목 구성(PIT)과 상장폐지 종결수익까지 완전한 미국 일봉 원천이 지금 허용된 범위 안에 있는지 판정한다.

## 결론

**현재 확인한 공식 경로 중 목표를 모두 만족하면서 즉시 사용할 수 있는 무상 데이터셋은 없다. 미국주식 후보는 0/2로 유지한다.** 이는 세상의 모든 원천이 없다는 증명이 아니라, 검토한 공식·명시적 경로에서 가격·PIT 구성·상폐 종결값·사용권을 동시에 확인하지 못했다는 뜻이다.

## 추가 보완 경로 — FINRA OTC Daily List

FINRA의 공식 OTC Daily List는 OTC 증권의 신규·삭제, 티커/이름 변경, 파산, 배당·분배·액면분할 이벤트를 담고, FINRA 사용자 안내서는 2014-11-17부터의 과거 날짜 자료를 조회할 수 있다고 설명한다. 별도 API Equity Data 약관은 `otcMarket` 데이터에 대해 비상업 개인·전문가 내부 사용과 파생자료 생성을 허용하고 데이터 보존 제한을 “Not applicable”로 둔다. 단, 이 권리는 FINRA API의 특정 OTC 데이터에 한정되고 유효한 API 자격증명이 필요하다. 계정·자격증명을 만들지 않았고 자료를 호출·다운로드하지 않았다.

이 자료는 상폐·법인행동 이벤트와 OTC PIT 마스터를 보강할 수 있는 **보조 경로**다. NYSE/Nasdaq 상장종목 전반의 OHLCV 가격이나 상폐 이후 최종 주주 회수액을 제공하지 않으므로 미국 주식 가격 패널을 해결하지 않는다. 기존 무료 경로 결론은 0/2 그대로다.

- [FINRA OTC Daily List](https://otce.finra.org/otce/dailyList)
- [FINRA Daily List 사용자 안내서](https://www.finra.org/sites/default/files/OTCE_Daily_List_User_Guide.pdf)
- [FINRA Equity Data 약관](https://developer.finra.org/specific-terms-equity-data)
- [FINRA API 문서](https://developer.finra.org/docs)
- [FINRA API 요금 및 credential 유형](https://developer.finra.org/fees)

## 출처별 판정

| 출처 | 공식 페이지에서 확인한 범위 | 미충족 게이트 |
|---|---|---|
| SEC EDGAR API | 인증·API 키 없이 제출 이력과 회사 XBRL 재무정보를 제공한다. 회사명·옛 이름·거래소·티커 메타데이터도 설명한다. [SEC API 문서](https://www.sec.gov/search-filings/edgar-application-programming-interfaces) | OHLCV 가격, 당시 전체 거래가능 종목 패널, 상장폐지 현금·주식 대가는 이 API가 제공한다고 명시하지 않는다. 공시 원문을 개별적으로 가공하는 방식은 전수·시점 정확한 가격/종결수익 자료를 대체하지 못한다. |
| Alpha Vantage 무료 API | 미국 종목 일봉 엔드포인트는 25년 이상 이력을 설명하지만 무료 키는 최근 100개만 반환하고 전체 이력은 프리미엄 키로 제한한다. `LISTING_STATUS`는 2010-01-01 이후 임의 날짜의 active/delisted 심볼 목록을 지원한다고 적혀 있고 API 키가 필요하다. [API 문서](https://www.alphavantage.co/documentation/), [무료 API 제한](https://www.alphavantage.co/support/) | 서비스 약관은 개인 용도를 넘는 투자분석·연구·테스트를 상업적 이용으로 분류한다. 무료 개인 이용권으로 이 전략 연구를 해도 된다고 판정할 수 없다. 상폐 종결 대가 필드도 확인되지 않았다. 계정·키 생성과 호출은 하지 않았다. [약관](https://www.alphavantage.co/terms_of_service/) |
| SimFin FREE | 약관은 데이터의 개인 연구 이용을 허용하고, 무료 요금제는 일별 가격과 데이터 API/벌크 다운로드를 표시한다. 무료 차트 이력은 5년이다. 무료 계정은 결제 카드 없이 제공된다고 안내한다. [라이선스](https://www.simfin.com/en/commercial-license/), [요금제·범위](https://www.simfin.com/en/prices/) | 현재 표시된 무료 가격 이력 5년은 2018/2022 약세장 및 2017+ 장기 검증에 부족하다. 공식 페이지는 과거 시점별 전체 종목 구성 또는 상폐 정산수익을 포함한다고 말하지 않는다. 이용 전에 무료 계정 가입도 필요하나 이번 작업에서는 생성하지 않았다. |
| CRSP US Stock Databases | CRSP의 최신 제품 페이지는 36,000개 이상 현·비활성 미국 증권의 일별·월별 시장자료와 기업행동, 생존편향 없는 이력, 영구 식별자를 설명한다. [CRSP 최신 제품 범위](https://www.crsp.org/research/crsp-us-stock-databases-2025-layout/). 상장폐지수익은 비거래소 가격·분배금 등을 반영하되 결측 사유 코드도 존재한다고 명시한다. [CRSP 수익/결측 정의](https://www.crsp.org/crsp_pdf/crsp-us-stock-indexes-databases-data-descriptions-guide-crspaccess/) | 구독 정보 요청 및 라이선스 기관을 대상으로 한 자료 접근 경로다. 무료·즉시 사용 조건을 충족하지 않는다. CRSP조차 일부 종결수익은 자료 부족으로 결측 처리한다. |
| NYSE Daily TAQ | 1993년 이후 CTA/UTP 참여시장의 전 종목 거래·호가, 심볼 마스터 및 관리 파일 제공을 설명한다. [제품 범위](https://www.nyse.com/data-products/catalog/daily-taq), [가격표](https://www.nyse.com/publicdocs/nyse/data/NYSE_Historical_Market_Data_Pricing.pdf) | 과거 자료는 유료 라이선스다. 체결·호가 원자료로 일봉을 다시 만들 수 있어도 기업 합병 대가·청산 분배 등 상장폐지 뒤 최종수익 자체를 보장하지 않는다. |

## 해석 및 다음 허용 단계

- SEC는 무상 공식 공시 원천이지만 시장가격 패널이 아니다.
- Alpha Vantage는 PIT 심볼 목록 기능이 가장 구체적이나, API 키 필요, 무료 일봉 전체 이력 제한, 연구 이용 약관 문제가 있어 현 규칙에서 사용 승인 원천이 아니다.
- SimFin은 개인 연구 권리와 무상 가격 범위를 명시하지만 무료 이력 길이 및 PIT·상폐수익 커버리지가 고정 G 요건을 충족한다는 근거가 없다.
- CRSP는 가장 유력한 기술적 후보지만 유료이며, 상폐수익에도 문서화된 결측치가 있다. 구매·문의·계정 생성 없이 여기서 중단한다.
- 현재 로컬 Yahoo Finance/yfinance 파일은 과거 파일 존재만으로 자동 수집·보관 권리와 상폐 정산수익의 완전성이 확인되지 않았으므로 이번 후보 검증 입력으로 승인하지 않는다.

### 공식 자료 재대사 — SEC 상폐 공지와 CRSP10 범위

SEC는 2006년 4월 24일 이후 거래소 상장폐지 신고가 EDGAR Form 25-NSE로 제출된다고 설명한다. 이는 상장폐지 이벤트를 찾는 공식 단서지만, 공지 목록은 가격 OHLCV 패널이나 상폐 뒤 최종 주주 회수액 자료가 아니다. [SEC Exchange Delistings 안내](https://www.sec.gov/rules-regulations/exchange-delistings)

CRSP10 사용자 안내서는 현·비활성 증권의 10년 월간 이력 제품이며, 이름 이력, 현금배당·분할·합병·청산 등 분배, 상장폐지 사유·수익, 월초·월말 가격을 포함한다고 기술한다. 하지만 일별 OHLCV가 아니라 월간 시계열이고, 제품은 CRSP 구독 계약을 전제로 한다. 따라서 개인의 무상 일별 전략 검증 입력이 되지 않는다. [CRSP10 User Guide](https://www.crsp.org/wp-content/uploads/2023/08/CRSP10-User-Guide.pdf)

NYSE Daily TAQ 공식 페이지는 1993년부터 CTA/UTP 참여 시장의 미국 주식 전체 체결·호가 이력을 제공한다고 설명하며 구매 페이지로 연결한다. 체결 이력에서 일봉을 만들 수 있어도 상폐 뒤 합병·청산 대가를 자동으로 채워 주는 것은 아니다. [NYSE Daily TAQ](https://www.nyse.com/data-products/catalog/daily-taq)

**재판정:** 상폐 공지 자료와 가격 자료는 별도이며, 공개 SEC 공지만으로 완전한 가격·종결수익 패널을 만들 수 없다. 가장 근접한 CRSP10도 월간·유료다. 미국 후보는 0/2이며, 가격 자료 확보와 별개로 현재의 무료·무계정·권리 확인 요건을 만족하는 입력은 확인되지 않았다.

따라서 데이터 권리를 확보하고 전체 종목 이력 및 상폐 대가 범위를 확인할 수 있는 자료가 생기기 전까지 미국 주식 전략 백테스트는 G 검증으로 진행하지 않는다. 유료 구매, 새 계정/API 키, 벤더 문의는 실행하지 않았다. 데이터 다운로드·가격 행 읽기·백테스트·공유 장부 접근도 하지 않았다.

## 신규 대체 경로 — HistoricalData.net 무상 샘플 + 유료 survivorship-free 일봉 (2026-11-26)

공식 제품 페이지는 미국 상장·상폐 주식과 ETF 29,533개(2026-11-24 기준; 14,026 active, 15,507 delisted), 2003-10-01부터의 일봉 OHLCV, 분배금·분할 이벤트를 CSV로 제공한다고 설명한다. 상장폐지 종목 이력은 해당 보유 기간의 마지막 거래일을 포함한다고 한다. Daily archive는 4GB, 일회성 가격은 USD 190이다. 이는 무료가 아니며 전수 PIT 종목구성과 상폐 후 합병/청산 회수대가까지 완전하다는 증거도 아직 아니다. [주식 제품/가격/범위](https://historicaldata.net/stocks.html?direct=1), [FAQ의 상폐·coverage 안내](https://historicaldata.net/faq.html)

현재 이용허락(2026-09-14 개정)은 구매한 파일을 단일 지정 사용자가 로컬 장치·내부 데이터베이스에 저장·가공하고, 연구·분석·백테스트에 사용하며, 구매 후에도 계속 보유·사용할 수 있다고 명시한다. 원자료 파일 재배포는 금지한다. 이 문언은 사적 로컬 연구의 권리 근거를 명확히 해주는 편이지만, 실제 구매 라이선스 버전이 적용되며 별도의 단일 사용자 라이선스가 구매에 포함되는지 결제 전에 확인해야 한다. [이용허락 전문](https://historicaldata.net/terms.html)

이 제공처는 무료 2022 샘플(종목 TSLA, KO, SPY, TWTR)을 공개하지만, 네 심볼·반년 샘플은 전체 PIT 코호트나 전략 연구 데이터가 아니다. Free sample만 내려받아도 데이터 파일을 구입한 전체 아카이브와 같은 권리·범위를 뜻하지 않는다. 현재 증거로는 이 경로가 **유료 구매 시 검토 가능한 후보**이며, 무료 경로의 공백을 해결하지 않는다. [제품 페이지의 무료 샘플 설명](https://historicaldata.net/stocks.html?direct=1)

OHLC.io의 무료 플랜은 여섯 고정 심볼(AAPL, NVDA, JNJ, PEP, MSFT, QQQ)에 5년 일봉을 안내한다. 2018 전체 코호트와 전체 상폐 유니버스가 아니며 API key가 필요하므로 현재의 2018/2017+ 무상 전수 요건을 충족하지 않는다. [OHLC 가격 데이터 및 요금 범위](https://ohlc.io/data/historical-stock-prices)

**재판정:** 확인된 새 경로는 “무상”이 아니라 “일회성 USD 190, 명시적 개인 연구 허용, 2003년 이후 active/delisted 일봉”이다. 여기서 지출 승인을 추론하지 않는다. 구매·결제·계정 생성·문의·샘플 다운로드는 하지 않았고, 사용자 지출 규칙이 바뀌기 전까지 미국 후보 0/2를 유지한다. 구매를 하더라도 PIT 상장 코호트 재구성, 심볼 재사용 분리, 상폐 종결대가·기업행동 처리, 파일별 completeness, sealed OOS, multiple testing, forward evidence를 먼저 검증해야 한다.

## 추가 무료 경로 재확인 — Nasdaq WIKI와 Stooq (2026-11-26)

- Nasdaq Data Link의 공식 WIKI/PRICES 설명은 과거 일봉 가격·배당·분할을 열거하지만 2018-04-11 이후 지원이 중단되었으며 투자/분석 목적에 권하지 않는다고 안내한다. 이 시점은 2022 bear market보다 앞서고, API 사용 예는 login/API key 경로다. 따라서 2018 전부 및 2022 전체를 한 코호트로 검증할 수 없다. [Nasdaq WIKI/PRICES](https://data.nasdaq.com/databases/WIKIP)
- Nasdaq 개별 종목 Historical Quotes는 과거 10년까지의 가격·거래량 조회를 홍보하지만, 상폐 종목 전체·상장 시점의 전체 유니버스·상폐 후 지급 대가나 일괄 PIT 파일을 보장한다는 공식 설명은 확인되지 않았다. [Nasdaq Historical Quotes](https://www.nasdaq.com/market-activity/quotes/historical)
- Stooq의 다운로드 경로와 상폐/PIT/재사용 약관을 공식 자료로 확인하지 못했다. 저장소의 기존 source catalog는 CSV 경로에서 JavaScript proof-of-work challenge를 보고한다. challenge를 우회하거나 다른 수집 경로로 회피하지 않는다. 미확인은 Stooq 자료가 없다는 뜻이 아니다. [데이터 출처 카탈로그](../../../data_sources/EQUITY_SOURCES.md)

**재판정:** 새로 재확인한 무상 Nasdaq/Stooq 경로도 미국의 full-history + PIT + delisting-terminal + use-rights 조건을 동시에 충족하지 못한다. 기존 후보 0/2와 G gate는 그대로다. 검색·문서 검토 외 API·CSV·가격 다운로드나 key/account 발급은 하지 않았다.

## 추가 공개·무료 후보 검토 — S&P 500 PIT 저장소와 MarketParquet (2026-11-26)

공개 저장소 `Johnbrick123/sp500-data`는 S&P 500 구성종목과 일별 가격 자료를 PIT 형태로 제공한다고 주장한다. 범위는 S&P 500에 한정되어 전체 미국 유니버스가 아니며, README는 Yahoo, Tiingo, WIKI, CRSP, archive 등 서로 다른 원천을 혼합했다고 설명한다. 저장소의 LICENSE 경로가 확인되지 않았고, 원천별 재배포·가공 권리도 입증되지 않았다. 공개 저장소에 파일이 있다는 사실만으로 전략 입력 권한이나 무상 이용권을 추론하지 않는다. [저장소 README](https://github.com/Johnbrick123/sp500-data)

MarketParquet의 공식 가격 안내는 무료 범위를 최근 1년으로 제한하고, 장기 active/delisted 자료는 유료 플랜 및 계정을 요구한다. 따라서 2018·2022 고정 기간, 전체 PIT 유니버스, 무계정·무지출 조건을 충족하지 않는다. [요금·범위 안내](https://marketparquet.com/pricing)

**재판정:** 두 경로 모두 현재 입력 승인 조건을 충족하지 않는다. 다운로드, 계정 생성, 지출, API 호출 및 전략 실행은 하지 않았다. 미국 후보는 0/2로 유지한다.

## 추가 공식 보조자료 대조 — SEC·FINRA·CRSP·French·Zenodo

- SEC EDGAR API와 Form 25-NSE는 제출 이력·상장폐지 이벤트의 공식 무상 보조자료다. 가격 OHLCV 및 상폐 뒤 현금/주식 회수가를 제공하지 않는다. [SEC API](https://www.sec.gov/search-filings/edgar-application-programming-interfaces), [SEC 상장폐지 안내](https://www.sec.gov/rules-regulations/exchange-delistings)
- Nasdaq Daily List는 상장·상폐·심볼·회사명 기업행동 정보를 제공하지만 Premium/login 또는 보안 FTP 접근으로 설명되어 무료·무계정 경로가 아니다. FINRA Daily List/TDDS는 OTC subset과 이벤트 정보에 국한되며 전체 상장시장 PIT OHLCV나 terminal recovery 값이 아니다. [Nasdaq Daily List 문서](https://data.nasdaq.com/databases/NDL/documentation), [FINRA Daily List](https://otce.finra.org/otce/dailyList), [FINRA API 약관](https://developer.finra.org/terms-and-conditions)
- CRSP US Stock Databases는 active/inactive 36,000개 이상, 일별 자료, 기업행동·delisting 정보를 제공하는 기술적 후보지만 라이선스/구독형이다. WRDS CRSP 화면은 일부 delisting return 결측/자료 미확보 사유를 문서화하므로 최종 회수액 완전성도 자동으로 보장되지 않는다. [CRSP 최신 범위](https://www.crsp.org/research/crsp-us-stock-databases-2025-layout/), [CRSP 데이터 가이드](https://www.crsp.org/crsp_pdf/crsp-us-stock-indexes-databases-data-descriptions-guide-crspaccess/), [WRDS CRSP 화면](https://wrds-www.wharton.upenn.edu/demo/crsp/form/)
- Kenneth French Data Library는 시장·규모·모멘텀 등 포트폴리오 집계 수익을 공개하지만 개별 기업별 가격/상폐 기록이 아니다. Zenodo 공개 데이터는 CC BY 4.0을 표시하지만 지정된 S&P 20종목과 VIX의 Yahoo 가격 스냅샷으로 PIT 종목집합·상폐 회수액을 제공하지 않는다. [French Data Library](https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.html), [Zenodo 데이터셋](https://zenodo.org/records/20192822)

**재판정:** SEC/FINRA는 이벤트 보조자료, French는 benchmark, Zenodo는 제한된 고정 심볼 시계열이다. CRSP는 유료이자 일부 delisting return 결측이 있으므로 무상·무계정 요건을 해결하지 못한다. 새 데이터 접근·가입·결제·API 호출은 하지 않았고 미국 후보는 0/2로 유지한다.
