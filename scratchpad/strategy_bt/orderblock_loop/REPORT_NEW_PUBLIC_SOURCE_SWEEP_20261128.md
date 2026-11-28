# 추가 무료 공개 데이터 원천 sweep — 2026-11-28

## 결론

이번 추가 공개 문서 조사에서 코인·한국·미국 어느 시장에서도 기존 기준을 충족해 즉시 전략 백테스트를 시작할 신규 데이터 원천은 찾지 못했다. 이 결과는 수익률 평가가 아니라 데이터 권리·기간·PIT·상폐 종결가치의 source gate 판단이다. 계정·키·API·다운로드·가격행·장부행은 사용하지 않았다.

## 코인 — 추가 거래소 현물 경로

| 공급처 | 문서로 확인한 범위 | 남은 결정적 결함 | 판정 |
|---|---|---|---|
| KuCoin Spot | 공식 API 문서는 공개 klines endpoint와 이력 제한 없음, 요청당 최대 1,500개를 안내한다. 문서는 체결이 없는 구간에는 봉이 발행되지 않아 데이터가 불완전할 수 있다고 경고한다. | 실제 2018·2022 고정 30 코호트 범위·연속성이 문서화되지 않았다. 약관은 플랫폼 콘텐츠를 체계적으로 수집해 DB를 만드는 데 서면 허가를 요구하며, 개인 로컬 백테스트 허가는 확인되지 않았다. | source/rights gate 미통과 |
| OKX Spot | 공식 다운로드 안내의 캔들 범위 시작은 2023-07이다. | 2018·2022 약세장 구간을 포함하지 않는다. | 기간 gate 실패 |
| Gemini | 공식 Market Data Agreement는 개인 내부 사용 및 데이터 다운로드·저장·분석을 허용하는 문구를 둔다. | 데이터 수수료 적용 여부와 무료성, 심볼별 2018·2022 범위, 고정 코호트 연속성은 미확인이다. | 권리 단서만 확인, source gate 미통과 |
| Coinbase | 약관 일부는 개인/연구 목적을 허용하지만, 별도 조항은 알고리즘·자동화 시스템 개발/검증/benchmark 이용을 제한한다. | 전략 백테스트 자체가 제한 대상에 해당할 수 있으며 고정 코호트 범위도 입증되지 않았다. | 사용권 gate 실패 |
| Bitfinex / Bitstamp | 공식 문서는 public candles/trade-data API를 설명한다. | 개인 비상업 백테스트 이용권과 2018·2022 30자산 파일 범위가 함께 확인되지 않았다. | 미확인 |

공식 근거: [KuCoin klines](https://www.kucoin.com/docs-new/rest/ua/get-klines), [KuCoin terms](https://www.kucoin.com/legal/terms-of-use), [OKX historical data](https://www.okx.com/en-us/historical-data), [Gemini market data agreement](https://www.gemini.com/legal/market-data-agreement), [Gemini candles](https://developer.gemini.com/rest/market-data), [Coinbase market-data terms](https://www.coinbase.com/legal/market_data), [Bitfinex candles](https://docs.bitfinex.com/reference/rest-public-candles), [Bitstamp API](https://www.bitstamp.net/api/).

앞서 확인한 고정 CMC 코호트의 Binance BASEBTC 최대 가능치 24/29, Binance BASEUSDT 완전 pair 4/30, Gate BTC-quote 완전 자산 18/29, Kraken direct-USD 이름 일치 20/29는 25/29 기준을 열지 못했다. [Binance BASEBTC 결과](REPORT_BINANCE_VISION_BASEBTC_HEAD_COVERAGE_20261128.md), [Binance USDT 결과](REPORT_BINANCE_SPOT_CMC201801_TOP30_1H_HEAD_MATRIX_20261126.md), [Kraken 이름 screen](REPORT_KRAKEN_CMC201801_BASEUSD_PAIR_NAME_SCREEN_20261128.md).

Gate 공식 2021 역사자료 안내는 2018년 1월 현물 체결 파일 URL 예시와, 호가 파일이 시간 단위 로그·초기 depth snapshot·100ms 단위 갱신을 담는다고 설명한다. 현재 역사자료 페이지도 현물 orderbook 유형을 나열한다. 그러나 URL 예시 하나와 파일 유형 안내는 고정 CMC30 전 종목의 2018·2022 호가 파일 존재·연속성 증거가 아니다. 현재 이용약관의 개인/비상업 서비스 라이선스만으로 원시 과거자료를 장기 로컬 보관·가공·반복 백테스트할 권리도 확인되지 않았다. 계정, API, 다운로드를 쓰지 않았으며 데이터 gate는 닫혀 있다. [Gate 2021 historical data 안내](https://www.gate.com/id/announcements/article/21688), [Gate historical quotes](https://www.gate.com/ja/developer/historical_quotes), [Gate user agreement](https://www.gate.com/legal/user-agreement)

## 한국 — 무료 공식 경로

KRX Research Data Library는 학술·공익 연구 목적 무상 제공이지만, 신청 대상이 특정 연구자/학생으로 제한되고 증빙과 사전절차가 요구되며, 이용자료의 외부 반출을 허용하지 않는다. 로컬 저장소에서 반복 백테스트를 해야 하는 연구에는 부적합하다. KRX 상폐 가격 UI와 KIND 상폐목록 Excel도 PIT 전체 membership, 2018·2022 전체 시계열, 최종 회수값, 대량 로컬 보관권을 입증하지 않는다. FSC 지수시세 API는 개별 종목 OHLCV 대체재가 아니며, 2026-12-17 라이선스 효력 전 Type 1로 간주할 수 없다.

공식 근거: [KRX Research Data Library](https://krxrnd.krx.co.kr/rnd/06/06010000/RND06010000.jsp), [이용 절차](https://krxrnd.krx.co.kr/rnd/06/06020000/RND06020000.jsp), [신청](https://krxrnd.krx.co.kr/rnd/06/06030100/RND06030100S1.jsp), [KRX 상폐 시세](https://data.krx.co.kr/contents/MDC/STAT/issue/MDCSTAT239.jsp), [KIND 상폐 목록](https://kind.krx.co.kr/investwarn/delcompany.do?method=searchDelCompanyMain), [FSC 지수 API](https://www.data.go.kr/data/15094807/openapi.do), [FSC 이용허락 변경 공지](https://www.data.go.kr/bbs/ntc/selectNotice.do?originId=NOTICE_0000000005172).

## 미국 — 추가 무료 경로

| 공급처 | 확인된 한정적 범위 | 남은 결함 | 판정 |
|---|---|---|---|
| OHLC.io | Free 플랜은 개인 사용을 언급하고 비활성 상장 종목 이력을 제공한다고 설명한다. | 무료는 최대 5개 명시 심볼과 최근 5년 EOD 수준, 계정/API key 필요; 2018·PIT historical membership/최종 회수금 미입증, raw bars 장기 로컬 보관권도 명시되지 않았다. | full-US G 불가 |
| Kenneth French Data Library | 장기 산업/요인 포트폴리오 수익과 CRSP 기반 delisting 반영 설명이 있다. | 개별 종목 OHLC, 일별 PIT 구성 membership, 최종 청산 대가, 거래비용 입력이 아니다. | 연구 benchmark/proxy 가능성만, 전략 실행 입력 아님 |
| MarketParquet | 무료 tier가 상폐 포함 주식을 주장한다. | 약 365일 수준, 2018/2022 부족; 계정/API key 필요 및 데이터 권리 불명확. | 기간 및 권리 gate 미통과 |
| Premium Data / Alpaca Basic | 무료 평가/기본 API가 존재한다. | Premium Data는 2년 trial·현재상장 중심; Alpaca Basic은 API auth 및 최신 15분 중심. PIT/2018/상폐종결값 미입증. | full-US G 불가 |

공식 근거: [OHLC.io terms](https://ohlc.io/terms), [pricing](https://ohlc.io/pricing), [historical stock docs](https://ohlc.io/data/historical-stock-prices), [French Data Library](https://mba.tuck.dartmouth.edu/pages/faculty/Ken.French/data_library.html), [French industry-portfolio methodology](https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/Data_Library/det_12_ind_port.html), [MarketParquet](https://marketparquet.com/guides/free-historical-stock-data), [Premium Data scope](https://www.premiumdata.net/products/premiumdata/ushistorical.php), [Alpaca market-data limits](https://docs.alpaca.markets/us/v1.1/docs/about-market-data-api).

새 공개 저장소 `Johnbrick123/sp500-data`는 날짜별 S&P 500 구성원·일별 가격을 1970년부터 제공한다고 주장하고, 1996년 이전 일부 자료는 CRSP로 만들었다고 명시한다. 1996년 이후도 Yahoo·Tiingo·WIKI 등 복수 출처와 CRSP 교차검증을 사용한다고 설명하며, GitHub 릴리즈에 parquet를 공개한다. 공개 README에는 데이터셋 재사용 라이선스가 표시되지 않았고, 해당 저장소 화면에서 `License`/`LICENSE` 표기도 찾지 못했다. CRSP 포함 이력은 무상 재배포권을 스스로 증명하지 않으며 S&P 500 한정 universe라 전체 미국 주식도 아니다. 공개 Release를 직접 조회·다운로드하지 않았다. 따라서 이 자료는 사용권·원천 provenance 및 범위 확인 없이는 백테스트용으로 가져오지 않는다. [공개 저장소 README](https://github.com/Johnbrick123/sp500-data)

## 후속 작업과 시장별 판정

- 현재 데이터 사용권·고정 기간·PIT·상폐 최종가치의 조합을 증명한 신규 source route는 0개다. 이번 sweep으로 전략 성공/실패를 측정한 시장은 없다.
- 미국 기존 VOLREG-R1은 SPY/QQQ/SHY 단일 ETF regime challenger이며 전체 미국주식 유니버스 전략 후보로 분류하지 않는다. TEST는 120세션, formal Reality Check/SPA/Deflated Sharpe, 미사용 유니버스, forward가 미완료다.
- 한국은 FSC 무료 API의 실제 Type 1 변경과 역사·상폐 범위를 2026-12-17 이후 다시 확인해야 한다. KRX Data Library는 외부 데이터 반출 제한으로 로컬 연구 대안이 아니다.
- 코인은 이미 등록한 mixed-spot 25/29 source-gate 실험이 `FAIL/UNVERIFIED`다. 결과는 [source gate 보고서](REPORT_SPOT_CROSSVENUE_CMC201801_SOURCE_GATE_20261128.md)에 기록했다.
- 세 시장 후보 판정은 코인 오더블록 0/2, 한국주식 0/2, 미국주식 0/2로 유지한다. 보고된 모든 신규 경로는 공개 문서 조사뿐이며, source gates가 열리기 전에는 전략 backtest 후보가 아니다.

## 추가 탐색 — 새 공식·공개 경로 (2026-11-28)

### 코인

| 공급처 | 새로 확인한 점 | 막힌 조건 | 판정 |
|---|---|---|---|
| Bitfinex public REST candles | 공식 문서는 캔들 REST가 계정 없이 공개 접근 가능하며, 1m부터 월봉까지와 `start`/`end`/`limit`(최대 10,000행)을 지원한다고 안내한다. | 현재 API 사용은 별도 API Terms 준수를 요구하고, 공개 웹의 Market Data Terms/API Terms 본문은 이번 조회에서 열리지 않았다. REST 데이터에 Terminal의 내부-use 라이선스를 적용할 수 있는지, 고정 CMC30의 2018·2022별 pair·연속성·상폐 보존 여부는 입증되지 않았다. | 기술 경로 존재; 이용권과 코호트 gate 미통과, API 미호출 |
| Bitget Spot historical archive | 공식 다운로드 문서는 현물 각 거래쌍의 OHLCV와 대부분 2018-01-01까지의 역사를 안내한다. 공개 랜딩 페이지도 spot/futures candle·trade·depth 다운로드 항목을 표시한다. | 랜딩 페이지는 공개 열람되지만 pair/date/file metadata는 보여주지 않는다. 별도 데이터 약관은 찾지 못했다. 일반 이용약관은 비상업 개인 사용을 서비스 기간으로 제한하면서 Bitget IP의 다운로드·저장을 금지한다. 원시 market-data에 대한 장기 보관 예외를 확인하지 못했다. 계정 없이 실제 파일 메타데이터를 확인할 수 있는지도 미입증이다. | raw retention gate 닫힘; no-login coverage probe도 미입증 |
| CryptoDataDownload | 현재 공개 안내는 2017년 이후 무료 CSV, 20+ 공급처·1,500+ 종목을 표방하고 CC BY-NC-SA 4.0을 표시한다. | Binance 세부 페이지는 시간봉·분봉 및 UM/CM 자료의 표·파일 목록 대신 무료 계정 등록을 요구한다. 약관은 비상업 이용만 동의하고, 원천이 거래소 또는 CryptoCompare이며 제3자 권리·제한 적용 여부를 확인하지 않았다고 명시한다. 일반 랜딩 페이지의 “무로그인” 문구와 세부 Binance 계정 요건이 다르다. 고정 CMC30의 2018·2022별 연속성도 공개 화면에서 확인되지 않았다. | 탐색 후보로만 기록; 계정/파일 접근, 원천 권리, 고정 코호트 게이트 미통과 |
| CryptoCompare / CCData API | API 라이선스는 선택한 데이터를 본인의 내부 사용에 한해 허용한다고 적는다. | 라이선스 기간 동안만 권한이 유효하고, 만료·종료 시 API 및 데이터 사용을 중지하고 법적·규제·감사 보존 필요분을 제외한 선택 데이터를 삭제해야 한다. 또한 API 자료는 거래 목적용이 아니라고 명시한다. 무료 플랜의 고정 CMC30 2018·2022 범위도 이번 공개 문서 검토로 입증되지 않았다. | 장기 반복 백테스트 자료 보관·이용 게이트 미통과; API/key·데이터 미사용 |
| Bybit public Kline API | 공식 V5 문서는 Spot·USDT/USDC·Inverse 상품의 역사 봉 endpoint, 시작/종료 시각, 페이지당 최대 1,000행을 명시한다. | 문서에서 종목별 최장 이력 시작일·상폐 종목 보존·고정 CMC30의 2018/2022 연속성이 확인되지 않는다. 문서화된 API endpoint만으로 장기 로컬 보관·개인 백테스트 권리도 입증되지 않았다. | 기술 경로는 존재; 기간·PIT·권리 gate 미통과, API 미호출 |
| MEXC Spot Historical Market Data | 공식 API 문서는 모든 Spot pair의 historical kline/trade 다운로드 제공 시작을 2023-01-01로 기재한다. | 2018 약세장 조건보다 늦고, 고정 코호트·상폐 심볼·개인 로컬 보관권을 별도로 입증하지 않는다. | 기간 gate 실패 |

공식 근거: [Bitfinex REST public candles](https://docs.bitfinex.com/reference/rest-public-candles), [Bitfinex API requirements](https://docs.bitfinex.com/docs/requirements-and-limitations), [Bitfinex API introduction](https://docs.bitfinex.com/docs/introduction), [Bitget 역사자료 download center](https://www.bitget.com/legacy-docs/uta/data-download-center), [Bitget 공개 다운로드 화면](https://www.bitget.com/data-download), [Bitget 이용약관](https://www.bitget.com/support/articles/360014944032/), [CryptoDataDownload catalog](https://www.cryptodatadownload.com/data/), [CryptoDataDownload Binance 자료 페이지](https://www.cryptodatadownload.com/data/binance/), [CryptoDataDownload 이용약관](https://www.cryptodatadownload.com/terms-of-use/), [CCData API License Agreement](https://www.cryptocompare.com/api-licence-agreement/), [Bybit historical Kline API](https://bybit-exchange.github.io/docs/v5/market/kline), [MEXC spot historical data/API docs](https://mexcdevelop.github.io/apidocs/spot_v3_en/).

### 한국 주식

| 공급처 | 새로 확인한 점 | 막힌 조건 | 판정 |
|---|---|---|---|
| KRX OPEN API | 공식 API 목록은 유가증권·코스닥 일별매매정보와 ETF 일별매매정보를 2010-01-04부터 제공한다고 안내한다. 2025-12-26 시행 약관은 API를 비상업 목적으로만 쓸 수 있다고 명시한다. | 서비스 이용에는 약관 동의, 회원·API별 신청, 인증키가 필요하고 키 유효기간은 1년이다. 계약 종료 후 제공정보를 이용할 수 없다고 정한다. 별도의 Koscom 정보이용정책은 최종 개인가입자의 이용을 자기 자산·투자 목적에 한정하고, 지수·매매용 금융상품 생성/가격 도출에 사전 동의를 요구한다. 이 정책이 OPEN API 약관의 구체적 연구·전략 개발에 어떻게 적용되는지는 별도 계약 확인 없이 단정할 수 없다. PIT·상폐 최종 회수값·종료 후 재사용권도 입증되지 않았다. | 비상업 개인 연구 허용 가능성은 있으나 범위·기간·PIT 미해결; 계정/key/API 미사용 |
| Zenodo / FnGuide 연구자료 | 공개 레코드 설명은 KOSPI·KOSDAQ 비금융 보통주 표본에 상폐 종목을 포함하고, 2000-02부터 2022-06까지 주식 초과수익률 자료라고 명시한다. | 레코드에서 두 SAS 파일(총 120.2 MB)을 표시하지만 라이선스 항목에 값이 노출되지 않는다. 공개 소개만으로 이용·가공·장기 보관권, 일별/월별 간격, OHLCV 존재, 상폐 최종 회수와 개별 PIT 상태를 확인할 수 없다. FnGuide 원천을 사용했다고만 밝혀 출처의 데이터 권리도 미확인이다. | 유망한 delisting-aware 연구자료 lead; 라이선스·필드 검증 전 다운로드/분석 금지 |
| KOCOInfo TS2000 | 공식 안내는 로그인 후 기업정보를 Excel로 출력할 수 있다고 한다. | 무료회원은 과거 3년 범위이고 TS2000 전체 자료는 유료회원·계약 대상이다. 2018/2022 범위, 상폐 종결값/PIT, 개인 로컬 반복 백테스트권도 공개 문서에서 확인되지 않았다. | 무료 완전 경로 아님; 계정·유료 계약 미사용 |

공식/원자료 근거: [KRX OPEN API 종목별 데이터 제공 범위](https://openapi.krx.co.kr/contents/OPP/INFO/service/OPPINFO004.cmd), [KRX OPEN API 이용약관](https://openapi.krx.co.kr/contents/OPP/INFO/OPPINFO002.jsp), [KRX 이용 방법](https://openapi.krx.co.kr/contents/OPP/INFO/OPPINFO003.jsp), [Koscom 정보이용정책 PDF](https://data.krx.co.kr/inc/datasale/Market%20Data%20Usage%20Polices_ko.pdf?v=20230121_1), [Zenodo FnGuide-based Korean returns record](https://zenodo.org/records/8395057), [KOCOInfo TS2000](https://www.kocoinfo.com/sub/service/ts2000.asp), [KOCOInfo 회원별 서비스](https://www.kocoinfo.com/sub/kocoinfo/members.asp), [KOCOInfo 이용약관·가입 안내](https://www.kocoinfo.com/sub/main/Koco_mainJoin.asp).

추가로 KRX의 상장폐지 시세 화면은 종가·OHLCV 등 열과 상장폐지일/사유를 표시하고, 상장폐지 현황 화면은 상장일·폐지일 이벤트를 제공한다. 화면 필드의 존재만으로 전체 종목·날짜 이력, 거래일 연속성, PIT 기준일별 회원 스냅샷, 상폐 후 현금/주식 회수액을 입증하지 않는다. KRX API 약관은 비상업 사용을 허용하면서 계약 종료 후 제공정보 사용 제한을 둔다. KRX 안내는 단순 참고 이외의 시세정보 사용에 별도 계약이 필요하다고 적어, 장기 로컬 백테스트 권한은 공개 문구만으로 확정할 수 없다. FSC 상장종목 기본정보 API는 기준일 구간 파라미터가 있으나 인증키가 필요하고 공공누리 제4유형의 변경금지 조건이 데이터 가공 연구와 충돌할 수 있으며, 상폐 가격·최종 대가 이력은 입증되지 않는다. [KRX 상장폐지 시세](https://data.krx.co.kr/contents/MDC/STAT/issue/MDCSTAT239.jsp), [KRX 상장폐지 현황](https://data.krx.co.kr/contents/MDC/STAT/issue/MDCSTAT238.jsp), [KRX 시세정보 이용 안내](https://openapi.krx.co.kr/contents/OPP/DATA/OPPDATA003.jsp), [KRX API 약관](https://openapi.krx.co.kr/contents/OPP/INFO/OPPINFO002.jsp), [FSC KRX 상장종목정보](https://www.data.go.kr/data/15094775/openapi.do)

### 미국 주식

| 공급처 | 새로 확인한 점 | 막힌 조건 | 판정 |
|---|---|---|---|
| HF Data Library / IEX HIST | CC BY 4.0 compilation과 무계정 기본 다운로드를 표방하고, 1,253 stocks/ETFs의 IEX 1-minute bars를 공개한다. | 자체 terms는 학술·교육 연구로만 제한하고 trading strategy의 개발·조정·운용 및 투자판단을 금지한다. 기초 IEX 데이터는 단일 거래소 기준이며 2022-03-07 이후, 현재 1,253개 심볼로 불완전하고 PIT·상폐 종결대가를 제공하지 않는다. | 목적·기간·시장범위 모두 미달 |
| GetMarketHistory `stocks/us` | 공식 문서는 2016-01 이후 US consolidated-tape 일봉 OHLCV, 상장폐지 심볼, 기업행위 자료를 설명한다. 약관은 적법하게 받은 자료를 내부 연구·백테스트에 저장·분석하도록 허용하고, 계정 종료 뒤에도 이용권이 남는다고 명시한다. 무상 계정은 월 250,000 bars(1h 이상)를 제공한다. | 계정 없는 역사 조회는 최근 2년으로 제한된다. 2018·2022 전체기간은 계정과 API key가 필요하다. 업체는 현재 상폐·누락 종목을 계속 backfill 중이라고 밝히므로 PIT 유니버스·종결가치 완전성은 아직 입증되지 않았다. 자료가 3자 시장데이터로 구성되며 정확성·완전성·비침해 보증도 없다. | 명시적 내부연구 라이선스는 긍정적; 실행은 계정/key 및 무료 한도 승인과 시점별 PIT·상폐 완전성 검증 전까지 보류 |

공식 근거: [HF Data Library 범위](https://hfdatalibrary.com/), [HF Data Library terms](https://hfdatalibrary.com/pages/terms), [CC BY 설명 및 IEX 권리 범위](https://hfdatalibrary.com/pages/license), [IEX historical terms](https://www.iex.io/legal/hist-data-terms), [GetMarketHistory US stock coverage](https://getmarkethistory.com/docs/guides/historical-stock-market-data), [GetMarketHistory coverage](https://getmarkethistory.com/docs/coverage/), [GetMarketHistory terms](https://getmarkethistory.com/docs/terms), [GetMarketHistory limits](https://getmarkethistory.com/docs/limits).

## 추가 탐색 실행 한계

- 위 신규 경로는 공식 약관·서비스 설명 페이지 검토로만 분류했다. Bitget 계정·키·다운로드, KRX API 계정·키·호출, KOCOInfo 계정, CryptoDataDownload 계정·파일/API, CryptoCompare/CCData API·계정·키·자료, HF Data Library 파일/API, GetMarketHistory 계정·키·데이터/API를 사용하지 않았다. CryptoDataDownload Binance 시간봉·분봉과 GetMarketHistory 2018·2022 전체범위의 계정 요구 때문에 계정 생성이나 직접 자료 접근을 진행하지 않았다.
- 가격 행, 공유 장부 행, 비밀값을 읽지 않았고 데이터 파일을 만들지 않았다. 거래소 원자료의 rights conflict, 2018/2022 고정 코호트, PIT, 상폐·합병 종결가치, 기업행위, 무결성은 검증되지 않았다.
- 이번 새 source sweep에서도 즉시 실행 가능한 full-G route는 0개다. 이는 전략 실패 증거가 아니라 데이터 게이트 미통과다. 전략 후보는 코인 0/2, 한국주식 0/2, 미국주식 0/2로 유지한다.

## 미장 로컬 cutoff 자료 메타데이터 대사 — 2026-11-28

정규 경로의 `trading_data/external/equities/MANIFEST.csv`에서 메타데이터 열만 조회했다. 해당 manifest는 Yahoo ETF 묶음 1,175,278행·1993-01-29~2026-11-19, CBOE 지수 묶음 117,313행·1986-06-20~2026-11-19, VX 선물 만기별 묶음 30,640행·2013-01-02~2026-11-19, CFTC 2018 금융선물 연간파일 2,539행이라고 기록한다. 이는 manifest의 주장값이며, 실제 파일별 해시·바이트 대조나 자료 행 확인은 하지 않았다.

메타데이터만으로는 Yahoo ETF 묶음 안에서 SPY의 전체 날짜가 빠짐없이 있는지, 2026-06-01 cutoff에 맞는 manifest/source snapshot인지, CBOE/CFTC 자료의 시점별 공개시각과 개인 반복 연구권이 충족되는지 알 수 없다. CFTC는 COT 보고서가 보통 화요일 포지션을 금요일 15:30 ET에 공개하고 연방공휴일에는 지연될 수 있다고 공지한다. 과거 시점 신호에는 보유자료의 실제 공개시각을 적용해야 하며, 보고 기준일을 공개일처럼 취급하면 미래정보 누출이다. [CFTC 공개일정](https://www.cftc.gov/MarketReports/CommitmentsofTraders/ReleaseSchedule/index.htm) 세션 달력, ETF 분배·분할 처리 및 미사용 종목군 검증도 확인되지 않았다. 따라서 이 메타데이터 대사만으로 US macro overlay나 US 주식 전략을 실행·승격하지 않는다.

## 미국·한국 추가 공개 명부/가격자료 경로 — 2026-11-28

### NASDAQ Data Link WIKI Prices

NASDAQ Data Link의 공식 WIKI 피드는 미국 약 3,000종목의 일별 가격·배당·분할 자료를 커뮤니티가 편집해 공개 도메인으로 배포했다고 설명한다. 하지만 같은 공식 페이지는 2018-04-11 이후 커뮤니티 갱신이 중단됐고, 향후 자료가 부정확·지연될 수 있어 투자·분석용으로 권하지 않는다고 경고한다. 공식 제품표에는 History가 1996-01로 적힌 반면 제3자 ML4T 설명은 1962–2018 및 상폐종목 포함을 주장한다. 시작연도와 완전성 설명이 서로 맞지 않으며, 2018-03-27 이후와 2022년은 제공 범위 밖이다. 공식 API/가격정보는 계정 로그인을 요구하는 것으로 표시되고 Kaggle mirror도 계정이 필요하다는 공개 안내가 있다. 정규 로컬 `MANIFEST.csv` 검색 결과 WIKI/Quandl 항목은 0건이다.

판정: 저작권 표시는 우호적이나 자료 품질 경고·기간 단절·계정 의존·PIT/최종 회수값 불완전성이 남아 US G 또는 최종 후보 증거가 아니다. 계정, API key, 요청, 다운로드는 사용하지 않았다. [NASDAQ Data Link WIKI 공식 설명](https://data.nasdaq.com/databases/WIKIP), [ML4T WIKI 기간 설명](https://ml4trading.io/docs/data/providers/wiki_prices/)

### 한국·미국 delisted ticker 명부

공개 GitHub `delisted-equity-data` 저장소는 US·KR 등을 포함한 13개 시장의 상폐 ticker/name/date/type 명부라고 소개한다. 자체 README는 US 약 515건 중 2008–2026 자료가 SEC Form 25/15 일부 분석이고, 완전한 US 명부가 아니라고 밝힌다. KR은 KOSPI 374개사의 1994–2018 명부이며 상폐 연도가 회계연도 기준으로 ±1년 오차일 수 있고, KOSDAQ 커버리지·가격·회수값은 포함하지 않는다. 저장소 파일 목록에 독립 라이선스 파일이 보이지 않아 장기 로컬 이용권도 확인되지 않았다.

판정: 이 자료는 재활용 ticker·상폐 membership을 대조할 보조 목록일 뿐, OHLCV·PIT 거래일별 universe·최종 회수액 가격패널이 아니다. 파일/API 다운로드 또는 로컬 대사는 하지 않았다. [delisted-equity-data 저장소와 자체 한계](https://github.com/YLiu95/delisted-equity-data)

금융위원회의 KRX 상장종목정보 API는 기준일·ISIN·종목분류 등 기본 종목 정보를 준다고 안내하며, Type 4(출처표시·비상업·변경금지) 라이선스다. 공개 설명의 시간 범위는 비어 있고, 갱신은 기준일 다음 영업일 오후 1시 이후다. 과거 상폐 포함 daily membership을 재구성할 이력 보존은 입증되지 않아 별도 가격이나 PIT 자료 대체재로 인정하지 않는다. API 계정·인증키·호출은 하지 않았다. [금융위원회 KRX 상장종목정보](https://www.data.go.kr/en/data/15094775/openapi.do)

### Cboe Equity EOD Summary

Cboe DataShop의 공식 제품 페이지는 미국 거래소 상장 주식·ETF(OTC 제외)의 일별 OHLCV/VWAP를 안내하고, 과거 범위를 2010년 1월부터라고 표시한다. 그러나 이는 과거자료 주문 또는 구독 상품이며 무상·무계정 경로가 아니다. 공개 제품 설명은 과거 시점별 구성종목 이력이나 상장폐지 뒤 현금/주식 대가를 입증하지 않고, 반복 개인 백테스트를 허용하는 명시적 데이터 이용권도 이번 공개 화면에서 확인하지 못했다. [Cboe Equity EOD Summary](https://datashop.cboe.com/equity-eod-summary)

판정: 달력 범위는 2018·2022와 겹칠 수 있지만 종목별 이력과 상폐 후 대가가 미확인이다. 유료 주문·계정 경로 없이 전체 전략 검증용 데이터로 인정하지 않는다. 계정 생성, 결제, 주문, 다운로드는 진행하지 않았다.

## 추가 공식 경로 대사 — 2026-11-28

### 한국주식: KRX Open API 일별매매정보

KRX 공식 API 서비스 목록은 KOSPI·KOSDAQ 일별매매정보가 2010-01-04부터 제공된다고 명시한다. 2018년·2022년 가격 후보를 공식 API로 확인할 수 있는 새 경로지만, 무키·무계정 공개 경로는 아니다. 약관 동의와 인증키 신청을 요구하며, 키 이용기간은 1년이고 만료 전 연장 신청 시 1년 단위 연장이 가능하다. 약관 제6조는 비상업 이용을 허용하고 제11조는 계약 종료 후 제공정보 이용을 금지한다. 동시에 KRX의 개인투자자 데이터 수신 안내는 단순 참고 이외의 시세 이용에 별도 계약이 필요하다고 적는다. 따라서 일반 API의 비상업 조항만으로 개인 장기 보관·반복 백테스트가 허용된다고 확정할 수 없다. 과거 날짜 응답이 그 시점의 실제 상장종목만 포함하는지, 상폐 정리매매·최종 현금/주식 대가와 가격 연속성이 있는지도 아직 확인되지 않았다. 금융위원회 주식발행정보는 상장·상폐일 보조 필드를 제공하지만 원천 KSD 별도 이용계약을 언급하므로 자동 결합해 권리를 단정하지 않는다.

판정: **유망한 공식 가격 조회 경로지만 현재 데이터 게이트는 닫힘.** 개인의 전략 연구가 별도 시세 이용계약 대상인지와 종료 후 로컬 사본·파생 결과를 재사용할 수 있는지 문서상 해결되지 않았다. 별도 계약 또는 명확한 권리 근거와 키 사용 승인이 있기 전까지 API 신청·호출·수집을 하지 않는다. 이후에도 기준일별 상장군, 상폐 정산, 누락 거래일, 데이터 cutoff를 확인해야 한다. [KRX Open API 서비스 목록](https://openapi.krx.co.kr/contents/OPP/INFO/service/OPPINFO004.cmd), [KRX 일별매매정보 상세](https://openapi.krx.co.kr/contents/OPP/USES/service/OPPUSES002_S2.cmd?BO_ID=JvJFzlAENzZlPBDNGAWC), [KRX 약관](https://openapi.krx.co.kr/contents/OPP/INFO/OPPINFO002.jsp), [KRX 개인투자자 데이터 수신 안내](https://openapi.krx.co.kr/contents/OPP/DATA/OPPDATA003.jsp), [금융위원회 주식발행정보](https://www.data.go.kr/data/15043423/openapi.do)

### 미국주식: Nasdaq Data Link WIKI 범위 재확인

WIKI Prices는 공개 도메인 일별 가격·배당·분할 자료라는 권리상 장점이 있으나, 공식 문서가 갱신 종료일을 2018-04-11로 명시하고 API 조회는 로그인에 의존한다. 2018년 3월 이후와 2022년을 포함하는 현재 full-gate 데이터 경로가 아니며 상폐 뒤 최종 대가·시점별 지수 구성도 입증되지 않았다. [Nasdaq Data Link WIKI Prices](https://data.nasdaq.com/databases/WIKIP)

### 코인 오더북: Bybit 공개 보관소 lead

Bybit 공식 안내는 공개 과거 데이터에 호가 스냅샷 다운로드가 있다고 설명하지만, 공식 공개 archive root의 디렉터리 목록에는 orderbook 경로가 보이지 않는다. 별도 `quote-saver.bycsi.com/orderbook/linear/BTCUSDT/` 명부는 BTCUSDT 일별 `ob500` 파일을 2023-01-18부터 보여주며 2022년 항목이 없다. 이 호스트가 Bybit 공식 소유·승인 경로인지, 이용권이 무엇인지, 고정 CMC 유니버스의 다른 종목 이력이 있는지 확인되지 않았다.

판정: **비공식 여부 미확인 lead; 2018·2022 기준 실패.** 출처와 이용권을 확인하지 않은 상태에서 추가 심볼 명부를 조회하지 않는다. 다운로드, API 호출, 계정·키 사용은 없었다. [Bybit 공개 과거데이터 안내](https://www.bybit.com/en/learn/bybit-guide/how-to-create-and-set-up-a-bybit-api-key), [Bybit 공개 archive root](https://public.bybit.com/), [BTCUSDT orderbook 파일 명부](https://quote-saver.bycsi.com/orderbook/linear/BTCUSDT/)

## 이번 후속 대사의 경계

세 시장 모두 기존 0/2 후보 수를 바꾸지 않는다. KRX API는 약관·인증이 미해결이고, WIKI는 요구 기간·완전성이 부족하며, Bybit orderbook은 2018·2022 이전 자료가 확인되지 않았다. 에이전트들은 공식 설명/공개 명부의 읽기 전용 조사만 수행했다. 로컬 데이터, 공유 장부, API, 키, 계정, 파일 다운로드, 외부 문의, 백테스트는 없었다.

## 잔여 무료 공개자료 경로 검색 — 2026-11-28

### 코인 주문장: Dryad 2018–2019, Zenodo 2022

Dryad 공개 연구자료는 2018-01-01–2019-10-31의 BTC/USD 주문장을 16개 거래소 기준으로 수록했다고 기술한다. 설명에는 분 단위와 25개 호가단계를 적지만 다운로드 파일 소개는 SQLite 27.41GB·20단계라고 표시해 메타데이터 내부 사양이 일치하지 않는다. Dryad의 CC0 정책은 재사용 가능성을 높이지만, 원 거래소 데이터까지 업로더가 제3자 권리를 보유했는지는 별도 확인되지 않았다. [Dryad dataset](https://datadryad.org/dataset/doi:10.5061/dryad.q2bvq83rn), [Dryad 재사용 정책](https://dev.datadryad.org/help/guides/reuse)

Zenodo의 Athena 자료는 논문 설명상 2022년 6개 거래소의 BTC/USD·ETH/USD·XRP/USD 시간별 상위 20단계 주문장이다. 레코드는 CC BY 4.0을 표시한다. 그러나 Dryad과 공통된 2018·2022 고정 멀티자산 연속 코호트가 아니며, 해상도와 거래소 구성도 다르다. [Zenodo 자료](https://zenodo.org/records/10600374), [Athena 논문](https://onlinelibrary.wiley.com/doi/10.1002/nem.2266)

판정: 소규모 주문장 연구·자료 형식 탐색에는 유용한 후보지만, Coin_Trade의 2018·2022 공통 fixed-universe G 게이트를 대체하지 않는다. Dryad 내부 사양과 원 거래소 재사용 권리도 추가 확인이 필요하다. 이번 검색에서 다운로드하지 않았다.

### 한국주식: 제한된 공개자료와 별도 라이선스 경로

`aikstockdata/korea-equity-daily`는 2025-05-28–2026-09-17의 321 거래일, 현재 수록 종목, 비조정 종가 중심이다. 2018·2022 기간, 상장폐지 기업, PIT 유니버스, 가공 허용 권리가 없어 사용할 수 없다. [자료 범위](https://aikstockdata.com/downloads/history), [Hugging Face dataset](https://huggingface.co/datasets/aikstockdata/korea-equity-daily)

Koscom OpenAPI는 과거 시세를 제공하지만 sandbox 자료까지 가공·축적하려면 정보시세 라이선스 계약이 필요하다고 적는다. 무료 무계약 대체재가 아니다. 공개 CC BY 한국 시장 저장소는 수급·업종지수 자료만 제공하며 OHLCV가 없다. [Koscom 이용조건](https://koscom.gitbook.io/open-api/api/marketv3), [CC BY 보조 저장소](https://github.com/james-brand/korea-market-data)

### 미국주식: 잔여 대안

FirstRate Data의 S&P 500 구성원 이력은 2000년 이후 survivorship-free membership lead이지만, 전체 OHLCV·상폐 종결대가 패널이 아니고 상품 데이터다. OHLC.io 무료 daily tier는 6개 지정 종목·5년 범위여서 2018 고정 universe를 충족하지 않는다. CRSPMI는 2012년 이후 historical index constituent 자료를 제공하지만 종목별 전체 일봉·상폐 종결대가의 무상 패널은 아니다. [FirstRate 구성원 자료](https://firstratedata.com/fundamental-data/sp500-index-components/), [OHLC.io 범위](https://ohlc.io/data/historical-stock-prices), [CRSPMI guide](https://www.crsp.org/research/crspmi-historical-database/)

## 잔여 경로 검색 판정

이번 잔여 검색에서도 전 시장 공통의 완전한 무료 데이터 경로는 확인되지 않았다. 코인 주문장에만 연도별 제한 샘플이 추가됐고, 한국·미국은 요구 기간·PIT·상폐 최종가치·이용권을 모두 만족하는 대체 자료가 없었다. 이 결과는 전략 실패가 아니라 데이터 게이트 미통과다. 후보 수는 코인 0/2, 한국 0/2, 미국 0/2로 유지한다. 모든 확인은 공개 설명/메타데이터 수준이었다. API 호출, 다운로드, 로그인·계정, 구매, vendor contact, 로컬 데이터·장부 열람, 백테스트, 파일 데이터 생성은 하지 않았다.
