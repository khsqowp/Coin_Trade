# 코인·한국·미국 전략 목표 데이터 게이트 — 2026-11-28 재점검

확인일: 2026-11-28 (Asia/Seoul)
현재 목표: 코인 오더블록·한국주식·미국주식 각각 기준을 통과한 후보 2개씩, 총 6개.

## 전체 판정

현재 승인 가능한 검증 전략은 **코인 0/2, 한국주식 0/2, 미국주식 0/2 — 총 0/6**이다. 이번 작업은 데이터 경로와 사용권을 다시 조사했으며, 전략 성과를 만들거나 게이트를 완화하지 않았다.

## 코인 오더블록

### 고정 Binance BASEBTC 경로

- 기존 사전등록의 CMC 2018 상위 30자산, BTC benchmark 제외 29 pair, 2018·2022 각 12개월, ZIP 및 checksum key, 최소 25/29 기준을 고정했다.
- Binance Vision 약관 v1.0은 개인 비생산 연구 목적 알고리즘 과거 백테스트를 명시적으로 허용하고 무료 데이터 접근을 말한다. 이 사용권 범위에서 데이터 수집 전제는 충족한다. 약관은 실거래 독점 주문 실행·상업 주문·제3자 신호 사용을 금지한다.
- 공식 archive URL에 대한 단일 probe에서 `XRPBTC` 2018-01 `1h` ZIP HEAD는 200이었다. 고정 전체 matrix는 1초 간격·재시도 0·본문 없는 HEAD로 진행했다.
- 결과: 11개 pair가 양 연도 ZIP/checksum 월 key 24개 모두 200, 4개 pair는 정해진 월의 ZIP에서 404, BCC는 identity 미확정 실패, 13개 pair는 요청 전 fail-fast로 미조회다. 최대 통과 가능 수는 24/29라 25/29를 달성할 수 없어 source gate fail이다. 가격 ZIP·checksum 본문은 내려받거나 열지 않았다.
- 세부결과: [개인 연구 사용권](REPORT_BINANCE_VISION_PERSONAL_RESEARCH_TERMS_20261128.md), [단일 URL probe](REPORT_BINANCE_VISION_SINGLE_OBJECT_HEAD_PROBE_20261128.md), [전체 25/29 matrix](REPORT_BINANCE_VISION_BASEBTC_HEAD_COVERAGE_20261128.md).

### 기존 Kraken 아카이브와 대체 pair 검토

- 정규 데이터 루트에 이미 있는 Kraken OHLCVT ZIP은 9,546,553,626 bytes다. manifest는 1,760개 거래쌍·598,910,464행을 보고하지만 이번 확인은 manifest와 ZIP 내부 파일명만 읽었다.
- 같은 CMC 고정 코호트에서 Kraken 파일명 exact-match는 XBT quote 18/29, 직접 USD quote 20/29였다. 둘 다 25/29 lead 기준 미달이며, 개별 pair의 2018·2022 날짜 범위·연속성도 입증하지 않는다.
- 상세결과: [Kraken 전체 게이트](REPORT_KRAKEN_TIMES_AND_SALES_ROUTE_20261128.md), [직접 USD screen](REPORT_KRAKEN_CMC201801_BASEUSD_PAIR_NAME_SCREEN_20261128.md).

### Coinbase 추가 lead

- Coinbase 공식 Exchange candles 문서는 요청당 최대 300 candle, 역사 데이터 불완전 가능성, 거래 없는 interval 누락을 명시한다.
- Market Data Terms는 개인/연구 사용을 허용하지만 package별 scope 확인을 요구하고, AI·ML 및 agent 관련 사용과 일부 benchmark 사용을 금지한다. 공개 REST 캔들의 무료 패키지·로컬 장기보관 권한 및 본 연구의 AI 활용 적합성은 문서상 확인되지 않았다.
- API 호출이나 데이터 접근은 하지 않았다. 현재 gate는 닫힘: [Coinbase gate 기록](REPORT_COINBASE_EXCHANGE_PUBLIC_CANDLES_GATE_20261128.md).

## 한국주식

- KIND 상장폐지 현황 화면은 시장·회사·기간 필터와 Excel 내보내기 기능을 보이지만 가격 데이터·최종 회수액·전체 이력을 입증하지 않는다.
- KRX 문서는 단순 참고 외 시세정보 이용에 별도 계약을 요구한다. KRX/FSC API 경로는 키 또는 라이선스 조건이 남고, 공개된 주식시세 항목은 상폐·최종 회수액·PIT 전체 universe를 보장하지 않는다.
- 상세 공식 경로·약관 대조: [한국·미국 공식 데이터 게이트 screen](REPORT_KR_US_OFFICIAL_DATA_GATE_SCREEN_20261128.md). 한국 gate는 닫힘, 후보 0/2.
- 2026-11-28 약관 재확인: KRX Data Marketplace의 현행 홈페이지 이용약관(2026-08-29 시행 표기) 제10조는 자동화 수단을 통한 무단 수집·복제를 금지하고, 제12조는 사전 허락 없는 사이트 정보의 복사·복제를 금지한다. 「상장폐지종목 시세 추이」 화면에 다운로드 기능이 있다는 사실만으로 개인 백테스트용 로컬 보관·가공 권한은 확인되지 않는다. 이번 단계에서 다운로드·API·계정 생성·가격 행 접근은 하지 않았다. [상장폐지 시세 경로 및 약관 보충](REPORT_KRX_DELISTED_PRICE_ROUTE_20261124.md)

## 미국주식

- Nasdaq Historical Data는 종목별 최대 10년 일봉을 설명하지만 PIT membership·delisted prices·최종 회수액을 입증하지 않는다.
- Nasdaq Legal은 §2의 자동·수동 data capture 제한과 §11의 후속 사용을 위한 저장 금지를 두며, 이를 허용하는 사전 서면 동의는 확보하지 않았다.
- Sharadar SEP는 더 넓은 활성·상폐 이력을 설명하지만 유료다. WIKI/PRICES는 2022까지의 고정검증을 제공하지 않는다. 미국 gate는 닫힘, 후보 0/2.
- 세부 출처·판정: [한국·미국 공식 데이터 게이트 screen](REPORT_KR_US_OFFICIAL_DATA_GATE_SCREEN_20261128.md).

### 추가 공식 경로 점검 — HistoricalData.net 무료 표본 및 KRX Open API

- HistoricalData.net 공식 무료 표본은 2022년 7–12월 4개 티커(TSLA, KO, SPY, TWTR)의 일봉·분봉 CSV다. TWTR 표본은 상장폐지 직전 2022-10-27까지 83거래일로 끝난다. 형식 확인과 일부 상폐 종목 경로를 볼 수 있는 자료지만, 2018 구간·PIT 전체 종목군·상폐 회수액·완전한 2022 약세장 표본을 제공하지 않아 미국 전략 데이터 게이트를 열지 못한다.
- 제공자 약관은 무료 표본을 구매 전 평가용으로 받을 수 있다고 명시한다. 전체 일봉 아카이브는 2003년 10월부터 활성·상폐 종목을 포함한다고 설명하지만 단일 사용자 가격은 USD 190이며, 현재 비용 지출 금지 규칙에 따라 구매하지 않는다. 약관은 데이터 파일 재배포를 금지한다.
- KRX 공식 Open API 서비스 목록은 유가증권·코스닥의 일별매매정보가 2010-01-04부터라고 기재한다. 이용약관은 사전 동의와 인증키 신청 후 이용, 비상업적 목적만 허용한다고 명시한다. 공개된 설명만으로 상장폐지 종목의 전체 가격 이력·최종 회수액·PIT membership·로컬 전략 연구 저장권은 입증되지 않는다. 키 신청이나 API 호출은 하지 않았다.
- 추가로 금융위의 무료 KSD 주식발행정보 API는 종목기본정보의 상장일·상장폐지일 필드를 설명하고 공공누리 제2유형(출처표시·비상업)을 표시한다. 이는 PIT 상장 상태를 보완할 수 있는 메타데이터 후보지만 가격·상폐 회수액은 제공하지 않으며 `serviceKey`가 필요하다. API 키는 신청하지 않았다. [금융위·KSD 주식발행정보](https://www.data.go.kr/data/15043423/openapi.do)
- KRX 주식 일별매매 API는 2010-01-04 이후 거래 정보를 안내하지만 인증키 신청 및 서비스 신청이 필요하다. KRX 약관은 계약 종료 후 제공정보를 더 이용할 수 없다고 정하고 있어, 장기 로컬 연구 재사용도 별도 확인 없이 허용으로 처리할 수 없다. [KRX 주식 API 상세](https://openapi.krx.co.kr/contents/OPP/USES/service/OPPUSES002_S2.cmd?BO_ID=JvJFzlAENzZlPBDNGAWC), [KRX 이용약관](https://openapi.krx.co.kr/contents/OPP/INFO/OPPINFO002.jsp)
- 근거: [HistoricalData.net 무료 표본 범위](https://historicaldata.net/samples.html), [HistoricalData.net FAQ](https://historicaldata.net/faq.html), [HistoricalData.net 사용 약관](https://historicaldata.net/terms.html), [KRX Open API 서비스 목록](https://openapi.krx.co.kr/contents/OPP/INFO/service/OPPINFO004.cmd), [KRX Open API 이용약관](https://openapi.krx.co.kr/contents/OPP/INFO/OPPINFO002.jsp).
- 무료 표본 ZIP은 `/Users/user/CODE/Coin_Trade/trading_data/external/equities/us/historicaldata_net/samples/stocks_sample_2022H2.zip`에 저장했다(8,307,171 bytes, SHA-256 `3640e34b8de32d86a3e1fd83e68e99013e5c130f72ed3a93287a2b651b24f843`). ZIP 무결성 검사는 오류 0건이었다. 내부 8개 CSV의 크기·SHA-256이 제공자 manifest와 모두 일치했고, 데이터 행은 319,291개(TSLA 127/107,731, KO 127/56,207, SPY 127/109,105, TWTR 83/45,784; 일봉/분봉 순)였다. 압축 파일명·라이선스·README·manifest와 manifest 대조만 확인했고, 가격 행은 출력하지 않았다.
- 무료 샘플의 약관상 사용 범위는 평가로 제한해 취급한다. 전략 성과 평가에는 사용하지 않는다. 4티커·2022년 하반기만으로는 2018·2022 PIT 전체 universe, 상폐 회수액, 장기 완전성을 충족하지 못하므로 미국 전략 데이터 gate는 닫힌 상태, 후보는 0/2다.

## 다음 실행 순서

### 경로 재발 방지 규칙과 현물 거래소 교차 상한 — 2026-11-28 추가

- 사용자의 단일 저장소 경로 지시를 최상단 재발 방지 항목으로 `AGENTS.md`, `CLAUDE.md`, `CODEX.md`, `docs/STORAGE_RULES.md`에 동기화했다. 모든 거래 연구 산출물은 `/Users/user/CODE/Coin_Trade/` 내부에만 생성하고, 원시 데이터는 `/Users/user/CODE/Coin_Trade/trading_data/`만 사용한다. 경로·하위 프로세스 출력을 실행 전에 강제할 수 없으면 실행하지 않는 fail-closed 규칙이다.
- 승인된 Gate 월별 객체 metadata CSV의 헤더와 720개 행을 읽어 pair별로 2018·2022의 24개 월 객체 상태가 전부 HTTP 200인지 계산했다. 이는 가격 데이터가 아니라 이미 수집된 archive-object metadata다. 완전한 두 해 object key가 확인된 pair 문자열은 19개였고, 사전등록 identity 표에서 Gate의 `BCC_BTC`가 CMC BitConnect가 아닌 BCH ticker였다는 공식 identity 감사가 있으므로 그 오매핑을 제외한 최대 자산 수는 18개다.
- Binance Vision 고정 BASEBTC 보고서의 11개 identity-confirmed pair와 이 Gate 집합을 이름 기준으로 합치면 19개 자산이다(교집합 10개). 이는 동일 자산의 거래소별 object-key 존재만 합친 **metadata upper bound**이며, 공통 거래소 실행, price continuity, 동일한 상품성, 현물 오더플로우 재구성, 상장폐지 대가, PIT, 권리, 전략 성과를 입증하지 않는다. 기존 25/29 source 기준에 6개 미달하므로 이 multi-venue 조합도 현재 fixed cohort의 데이터 게이트를 열지 못한다. Gate 대체 quote·대체 pair 144건은 DNS 오류만 기록되어 HTTP 결과가 없으므로 집합에 추가하지 않았다.
- 이 계산은 inline Python 표준 CSV reader로 수행했고 출력은 집계·ticker 목록뿐이다. 데이터 행이나 `TRAIN_TRIALS.csv`는 읽거나 쓰지 않았다. 이후 결과를 보고 고정 코호트·최소 수·상품 범위를 바꾸지 않는다. 코인 오더블록 전략은 0/2로 유지한다.
- 이 turn에서 저장소 전체 `git diff --check`를 실행해 기존 diff 출력에 `TRAIN_TRIALS.csv` 행이 포함됐다. 승인 전 장부 행을 읽지 말라는 경계를 어긴 것이며, 해당 출력은 재검색·재출력하지 않는다. 이후 whitespace 검사는 바뀐 문서 경로로만 범위를 한정했다. 이는 경로 바깥 접근이 아니며, 단일 저장 경로 규칙 위반도 확인하지 않았다.

### KRX 상장폐지 시세 화면의 공식 데이터 경로 — 2026-11-28 추가

- KRX Data Marketplace에 별도 `상장폐지종목 시세 추이` 화면이 존재하고, 필드로 일자·종목코드·종목명·시장·증권구분·종가·시가·고가·저가·거래량·거래대금·시가총액, 상장폐지일·폐지사유를 표시한다. 화면은 검색 기간 입력과 다운로드 메뉴를 제공한다. [KRX 상장폐지종목 시세 추이](https://data.krx.co.kr/contents/MDC/STAT/issue/MDCSTAT239.jsp)
- 이 공식 화면은 데이터 경로의 존재를 증명하지만, 전체 상폐종목·2018/2022 기간 completeness·마지막 회수액·날짜별 PIT 멤버십·로컬 반복 백테스트 라이선스를 증명하지 않는다. 이번에는 검색·다운로드/API 호출을 하지 않았다.
- 공공데이터포털의 금융위 주식시세 API는 상장주식의 OHLCV를 설명하지만 공개 이용허락이 공공누리 제4유형(출처표시·상업적 이용금지·변경금지)이며, 제3자 무단 제공·재배포 금지를 함께 적고 있다. 따라서 가공된 연구 파이프라인에서 재사용할 권리가 분명하다고 간주하지 않는다. 이 API는 실시간/일 갱신 설명이며 상폐 종목 전체 이력을 보장한다는 문구도 확인하지 못했다. 키 신청·호출은 하지 않았다. [금융위 주식시세정보 이용범위](https://www.data.go.kr/data/15094808/openapi.do)
- KRX OPEN API 목록은 주식 일별매매정보와 종목기본정보가 2010-01-04 이후라고 표시하지만, 이는 API별 제공기간 설명일 뿐 상폐시세 화면과 같은 필드 범위나 전체 PIT 상폐 코호트를 보증하지 않는다. [KRX OPEN API 서비스 목록](https://openapi.krx.co.kr/contents/OPP/INFO/service/OPPINFO004.cmd)
- 이 경로는 기존 KRX 라이선스 gate를 열지 못한다. 다만 다음 read-only 조사에서 공식 데이터 상품/계약으로 “개인 로컬 연구·가공·보관”이 허용되는 명확한 문구를 발견하면 별도 재평가한다. 현재 국장 후보는 0/2다.

### 추가 미국 무료 데이터 경로 조사 — 2026-11-28

- HistPrice는 자체 사이트에서 미국 전체 상장·상폐 및 S&P 500/Nasdaq-100 PIT 멤버십과 무료 월 100만 bar를 주장한다. 같은 페이지 가격표는 무료에 “full dataset”이라고 쓰면서 PIT 멤버십·상폐 기록은 월 USD 49 Quant 항목에 별도로 나열한다. 무료 PIT/상폐 범위가 내부 문구끼리 충돌한다. 이용약관, 원천 데이터, 커버리지 대사, 상폐 후 최종 회수액도 확인되지 않아 미검증 lead로만 남긴다. API·샘플·키 접근은 하지 않았다. [HistPrice 공식 설명·요금](https://histprice.com/)
- FINRA Equity Data 약관은 OTC 데이터의 개인/비상업 용도와 파생·결과 데이터 생성을 허용하지만, 적용 범위는 `otcMarket`이다. 미국 상장 거래소 전체의 PIT OHLCV와 상폐종결가를 제공하지 않으며 개발자 계정과 API 자격증명이 필요하다. 이번 상장주식 목표를 충족하지 않는다. [FINRA Equity Data Terms](https://developer.finra.org/specific-terms-equity-data)
- SimFin은 개인 연구·재가공을 허용하는 FREE/BASIC 라이선스를 공개하지만, 공개 가격표의 무료 chart history는 5년이다. 2018/2022 장기 표본, 날짜별 PIT universe, 상폐 종결수익 완전성은 입증되지 않았다. 계정/라이선스 생성은 하지 않았다. [SimFin license](https://www.simfin.com/en/commercial-license/), [SimFin plans](https://www.simfin.com/en/prices/)
- Alpha Vantage는 25년 이상 OHLCV를 주장하지만, 전체 역사 접근은 유료 premium이며 API key를 요구한다. 약관상 투자 분석·연구·테스트를 개인의 사적 활동을 넘어선 사용으로 분류하는 문구도 있어 무상 경로로 승인하지 않는다. [Alpha Vantage docs](https://www.alphavantage.co/documentation/), [terms](https://www.alphavantage.co/terms_of_service/)
- 이 미국 read-only 조사에서 승인된 공개 route는 새로 확인되지 않았다. HistoricalData.net 평가 샘플은 평가 범위에 고정되고 기존 기록대로 전략 성과에는 사용하지 않는다. 미장 후보는 0/2다.

### Kraken 로컬 OHLCVT manifest의 연도별 커버리지 한계 — 2026-11-28

- Kraken manifest는 aggregate `coverage.start=2013-09-11`, `coverage.end=2026-09-30`, 1,760 pairs, 12,350 files, 598,910,464 rows만 제공한다. 쌍별 날짜/파일 목록은 없다. ZIP central-directory 파일명은 pair와 interval만 담고 연·월·일은 담지 않는다.
- 그러므로 고정 CMC 코호트 XBT quote 18/29·direct USD 20/29 filename-screen 숫자는 거래쌍 이름만 확인한다. 2018/2022 연도별 실제 커버리지를 증명하지 않으며 Gate+Binance의 19/29 metadata upper bound에 추가할 수 없다. 쌍별 커버리지 파악은 CSV member 내용 열람이 필요하므로 수행하지 않았다. 가격 행·API·다운로드·장부·백테스트 접근은 없었다.

1. 기존 데이터 카탈로그와 공식 primary sources에서 무료·공개 자료를 더 찾아본다. 단, 2018·2022 PIT universe, 상폐 OHLCV·회수액, 로컬 연구권을 함께 검증한다.
2. 새 quote·venue·cohort는 결과를 본 뒤 기존 사전등록에 섞지 않는다. 필요하면 별도 가설·표본·검정횟수·기준을 사전에 고정한다.
3. 데이터·권리·고정코호트 gate를 통과한 뒤에만 strategy runner, quality tests, TRAIN/TEST, 비용·지연·귀무·다중검정·OOS·forward paper 절차를 진행한다.
4. 모든 실패·미확인 결과를 유지하고, 6개 기준 통과 전까지 후보 수는 0/6로 유지한다.

## 코드 수준 연구 경로 감사 — 2026-11-28

- Python 실행기 187개를 정적 검사해 기본 데이터 루트, 환경변수, 임시경로, 직접 파일 쓰기 패턴을 분류했다. 이 검사는 코드만 읽었고 데이터 파일이나 `TRAIN_TRIALS.csv`는 열지 않았다.
- 고정 경로 위반 가능성이 있는 직접 근거로 `verify_rb246_base.py`가 결과 JSON을 저장소 밖 임시 세션 경로에 쓰도록 하드코딩되어 있었고, `verify_rb246_independent.py`도 같은 결과 폴더를 고정 참조했다. 이 코드만으로 실제 실행 여부나 해당 위치의 파일 생성자를 단정할 수는 없다. 그 위치에는 접근하지 않았다.
- 새 `research_paths.py`는 정확한 `TRADING_DATA_DIR`만 허용하고, 심볼릭 링크 데이터 루트·루트 밖 경로·`..`·심볼릭 링크 경로 구성요소를 파일을 열기 전에 거부한다. RB246 verifier 두 파일은 봉/펀딩 입력 경로를 이 검사에 통과시킨 뒤에만 읽고, 결과 JSON을 고정 `trading_data/cache/orderblock/rb246_out/`에 기록하도록 수정했다. 실제 데이터 러너는 실행하지 않았다.
- `tests/test_research_paths.py`: 4/4 통과(정확한 경로 허용, 환경변수 누락 거부, 다른 루트 거부, 루트 밖/부모 경로 거부). 범위 지정 `git diff --check` 통과. 독립 code review는 네 파일에서 경로 탈출 blocker 0건으로 승인했다.
- 전체 정적 감사에서는 기존 미수정 위험도 남았다. 코인 R9·R10·R18–R37·RB500/RB1000 등 23개 실행기에 `Path.home()` 기반 fallback 또는 경로 override가 있고, 공용 `data_access.py`는 임의 `data_dir`·`split_file`을 받는다. KR R14 및 equities R3–R5, US RB500/RB1000 계열도 환경변수/유니버스/CLI 경로 검증이 부족하다는 독립 감사를 받았다. 이 경로들은 모두 고치고 별도 검증하기 전까지 실행 대상에서 제외한다. 이번 턴에는 이들 파일을 실행하지 않았고 수정도 하지 않았다.
- 따라서 문서 규칙은 이 검증되지 않은 오래된 실행기를 수정·검증 전까지 실행하지 말도록 강화했다. 이번 경로 수정은 연구 데이터 경로 위반을 예방하기 위한 것이며, 새로운 전략 성과나 데이터 게이트 통과를 의미하지 않는다. 후보 수는 여전히 코인 0/2, 국장 0/2, 미장 0/2다.

## 실행·보관 경계

- 모든 자료·보고서는 `/Users/user/CODE/Coin_Trade/` 아래에서만 기록했다. 데이터 위치 확인에는 정확한 `TRADING_DATA_DIR=/Users/user/CODE/Coin_Trade/trading_data`를 사용했다.
- TRAIN_TRIALS 행은 읽거나 쓰지 않았다. Binance/Kraken/Coinbase 가격 데이터 다운로드, 전략 백테스트, 전략 코드 테스트는 하지 않았다. 예외적으로 HistoricalData.net 무료 평가 표본 ZIP 1개(2022 H2)를 canonical 경로에 저장해 압축 및 manifest 파일 무결성을 확인했다. 표본의 8개 CSV는 해시·바이트·행 수만 스트리밍 대조했고, 가격값은 출력하거나 전략 성과 계산에 쓰지 않았다.
- 지침 및 신규 보고서의 `git diff --check`/no-index whitespace 검사는 통과했다. commit/push는 하지 않았다.

## 후속 로컬 readiness 감사 — 2026-11-28

세 시장의 독립 read-only 소스 감사에서 기존 판단을 뒤집을 적격한 성과 실험은 발견되지 않았다.

- 코인: 고정 2018·2022 코호트는 Binance BASEBTC 최대 24/29, Kraken 파일명 기준 XBT 18/29·USD 20/29로 기준 미달이다. 2022 전체연도 봉 기간을 덮는 공통 로컬 UM 심볼은 과거 manifest 메타데이터상 23/35, 2018 전체연도는 0/35였으므로 R47/R48을 실행할 수 없다. R46의 22/22 합성시험은 실데이터 결과가 아니며, 독립 리뷰 2건은 공유 ledger writer 안전성을 입증하지 못해 실행을 반려했다.
- 국장: 시세 파일은 로컬에 있지만 출처·장기 보관권·PIT·상폐 최종 회수값이 입증되지 않았다. 기존 RB500-KR은 500개 설정 중 통과 0개로 보고됐고 기업행위 조정 결함이 있다. TR ETF 사전등록은 데이터 권리·TR 성격 확인 전 실행 금지다.
- 미장: RB500-US의 221/500 TRAIN 화면 통과는 생존편향 입력에 한정되고 G 후보는 0개다. RB1000-US 및 SPY 매크로 등록도 실데이터 G 검증이 아니다. 방금 받은 HistoricalData.net 표본은 평가용으로만 취급하며 전략 성과 입력으로 쓰지 않는다.
- ledger writer 구조를 더 구체화하기 위해 앱 및 연구 스크립트의 Python AST를 데이터 행 없이 읽었다. `TRAIN_TRIALS` 문자열이 있는 Python 파일에서 append-mode `open` 구문 51개/50파일을 찾았다. 여기에는 실제 ledger 외 출력 경로가 섞일 수 있으므로 이는 writer 전체 확정 목록이 아니라 분류가 필요한 정적 후보 목록이다. 직접 append 후보군 안에서 중앙 `ledger_writer_lock.open_locked_append`를 호출하는 곳은 lock helper 파일뿐이었고, 별도로 R46 runner가 helper를 호출한다. 파일별 실제 대상 경로, 잠금의 공유성, 동적 호출을 전수 분류할 때까지 R46 실행은 차단한다.
- 이번 read-only 감사는 가격 행, `TRAIN_TRIALS.csv` 행, R46 runner를 열거나 실행하지 않았다. 다음 기술 작업은 AST 후보를 실제 ledger append sink·비ledger 출력·읽기전용으로 분류하고, 모든 실사용 append sink가 같은 강제 잠금 계약을 따르는지 증명하는 것이다. 잠금 완전성이 증명되지 않으면 기존 writer를 수정하거나 우회해 실험하지 않는다.

## 공통 코인 로더의 저장 경로 fail-closed 보강 — 2026-11-28

- 사용자 재강조를 `AGENTS.md`, `CLAUDE.md`, `CODEX.md`, `docs/STORAGE_RULES.md` 첫머리의 단일 저장 경로 규칙으로 기록했다. 폐기 경로를 조회해 작성자를 추적하지 않으며, 저장소 내부의 허용된 증거가 없으면 식별 불가로 처리한다.
- `data_access.iter_train_bars()`는 정확한 `TRADING_DATA_DIR` 없이는 중단하고, 인자로 전달된 `data_dir`가 정규 데이터 루트와 다르거나 split/bar 경로가 루트 밖·심볼릭 링크를 통과하면 거부한다.
- `data_access.load_bars()`도 데이터 파일을 열거나 split 메타데이터를 읽고 쓰기 전에 정확한 환경변수와 두 경로의 루트 하위성을 확인한다. 데이터 접근 테스트의 임시 fixture는 저장소 `trading_data/` 내부를 쓰도록 바꾸고 split 경로 탈출 거부 사례를 추가했다.
- 정적 코드 리뷰 승인. 잔여 한계는 경로 검사 후 open 사이의 TOCTOU 경쟁 가능성이다. Python AST 파싱 2개 파일 통과, 변경 파일 범위 `git diff --check` 통과. 단위 테스트는 시스템 Python에 `pandas`가 없어 import 단계에서 실행되지 않았다. 백테스트·가격 데이터·장부 행은 열지 않았고, 성과 후보 수는 기존 0/6에서 바뀌지 않았다.

## KR·US 실행기 fail-closed 경로 보강 — 2026-11-28

- `search_kr_r14_batch.py`는 정규 `TRADING_DATA_DIR`를 필수화하고, 메인 실행 전 cache·runs·membership·split·KR 가격·지수 경로를 검사한다.
- `search_rb500_us.py`는 정규 데이터 루트를 필수화하고, parquet 입력과 runs 결과 경로를 `load_frames()` 및 main 진입에서 확인한다.
- `search_us_macro_overlay_v1.py`는 기본 홈 경로 fallback을 없앴다. manifest·cutoff snapshot·transform 입력과 result artifact 경로를 열기 전에 루트 하위성/심볼릭 링크 여부를 검사한다. 출력 경로는 디렉터리 생성 뒤 재검사한다.
- 국장·미장 실행기 테스트에 탈출 경로 거부 케이스를 추가했고, 임시 픽스처는 저장소 `trading_data/` 안에서 만들게 했다. Python AST 파싱 6개 파일 통과, `test_research_paths.py` 4/4 통과, 변경 파일 대상 `git diff --check` 통과. 전체 KR/US 단위테스트는 현재 Python 환경의 `pandas` 의존성 부재로 실행 불가다.
- 이 변경은 경로 방어 코드만 검증한다. 가격 파일, 장부 행, 전략 러너·백테스트는 읽거나 실행하지 않았고 후보 수는 0/6이다. 미장·국장 과거 실행기와 여러 오래된 코인 실행기는 아직 동일한 정적 경로 감사/수정이 필요하다.
- 코드 리뷰에서 추가로 발견된 KR/US 장부·유니버스 심볼릭 링크 우회는 공통 `require_within_repository()`로 닫았다. 두 실행기의 사전 검사에 장부와 유니버스 경로를 포함했다. 추가 지적된 결과 파일 symlink/덮어쓰기 경로는 `O_EXCL|O_NOFOLLOW` 파일 생성 helper로 차단했고 KR CSV, US CSV/JSON 결과 기록에 적용했다. 공통 경로 단위 테스트는 7/7로 통과했다. 이 파일들에 대한 전체 KR/US 테스트는 의존성 제한 때문에 미실행이다.
- 코인 추가 보강: 홈 디렉터리 경로 fallback이 있던 R9, R18–R37, RB500, RB1000 등 22개 실행기 식을 정확한 `TRADING_DATA_DIR` 검증으로 교체했다. R10은 더 근본적으로 cache를 저장소 밖에 쓰고 내부 경로를 거부하던 동작을 고쳐 정규 `trading_data/` 또는 그 하위 cache 경로만 허용하고, 파일 생성 전에 containment를 검사한다. R10의 합성 cache fixture도 저장소 데이터 디렉터리 안으로 이동했다.
- 코인 실행기 Python AST 검사 46개 파일 통과, 공통 경로 테스트 7/7 통과, 해당 코드·테스트 경로 `git diff --check` 통과. 가격 데이터·장부 행·전략 러너는 계속 미접근/미실행이다. 이 경로 보강은 수익 후보 검증이 아니므로 기존 후보 상태 0/6은 변하지 않는다.
- 추가 레드팀 검토에서 데이터 루트 자체가 symlink일 수 있고 일부 R21–R40 lock path 및 R29/R30 1m·R34 funding schema 직접 입력이 아직 검증되지 않는 점을 잡아 보완했다. `require_trading_data_dir()`는 이제 실재하는 비-symlink 정규 디렉터리만 허용한다. R19/R21–R40 잠금 경로, R29 split/bar/1m 입력, R30 1m 입력, R34 funding schema 입력은 I/O 전에 하위성 검사한다. 루트 symlink 거부 테스트까지 포함해 경로 helper는 8/8 통과했고, 코인 관련 AST 파싱은 51개 파일 통과다. 정적 리뷰 승인. 남은 TOCTOU 제한은 경로 검사와 실제 open 사이의 경쟁 조건이다.
- 후속 R11/R12 어댑터 검사도 고쳤다. 두 `load_train()`은 사용자 지정 loader를 부르기 전에 정확한 환경변수와 선택적 `data_dir`를 검증한다. 코드 리뷰 승인. 최종 AST 파싱은 59개 파일, 경로 helper 테스트 8/8, R11 테스트 5/5, R12 테스트 8/8 통과다. `data_access` 테스트는 시스템 Python의 `pandas` 누락으로 import 단계에서 실행되지 않았다. 이 테스트 실패는 경로 수정 실패가 아니라 실행 환경 의존성 부족이며, 전체 데이터 접근 테스트는 미검증으로 남긴다.
- R10 수정 뒤 합성 전용 R10 테스트 23/23도 통과했다. 이 테스트는 내부 `trading_data/` 아래 격리 임시 디렉터리를 만들고 synthetic loader/ledger만 사용했으며, 실제 시장 데이터나 공유 장부를 읽지 않았다.

## OKX 공개 orderbook 경로 조사 — 2026-11-28

- OKX 공식 공개 데이터 페이지는 L2 시작일을 2023-03, tick trades를 2021-09, OHLC를 2023-07, perpetual funding을 2022-03으로 표시한다. OKX 공식 과거 데이터 약관은 사용자의 자체 전략 개발을 personal use에 포함시키지만, 정확성·완전성을 보증하지 않고 라이선스는 철회 가능하며 만료·철회 시 사본 삭제를 요구한다.
- 개인 연구 사용권에 대한 이전의 불확실성은 OKX 공식 약관에 한해 해소됐다. 하지만 2018 및 2022 L2 부재와 30자산 심볼별 완전성 미확인 때문에 기존 crypto G 데이터 게이트는 여전히 닫혀 있다. 출처 및 조항별 판정은 [OKX 공개 L2 경로 보고서](REPORT_OKX_PUBLIC_L2_ROUTE_20261128.md)에 기록했다.
- 로그인·계정 생성·API·다운로드·파일 데이터 접근·장부·백테스트는 수행하지 않았다. 결과물은 2023+ 별도 탐색 가설에는 유용할 수 있으나 2018/2022 요구를 대체하지 않으며, 외부 공유나 재배포 권리를 부여하지 않는다.

## 공유 TRAIN writer 잠금 이행 — 2026-11-28

- 이전 감사에서 확인된 8개 KR/US equity·ETF·VOLREG writer의 직접 append를 `ledger_writer_lock.locked_append()`로 전환했다. R2–R5 equity writer는 lock 획득 후 deterministic trial ID를 재확인해 중복 기록을 거부한다. ETF/VOLREG writer는 lock 보유 중 고정 ledger 행 수와 ID를 다시 검사하며, ETF 함수의 미전달 `planned_ids` 참조도 고쳤다.
- 공통 helper는 공유 ledger inode에 `flock`을 걸고, synthetic fixture는 exact `TRADING_DATA_DIR` 하위만 허용한다. R2/R3 split path의 홈경로 fallback은 제거했다. 관련 테스트 fixture도 모두 canonical `trading_data/cache/orderblock/` 아래로 이동했다.
- helper 및 equity writer 합성 회귀시험은 50/50 통과, 변경 Python 파일 15개 AST 파싱 통과, scoped `git diff --check` 통과했다. 이전 8개 무잠금 직접 writer는 현재 소스에서 모두 공용 helper 사용으로 바뀌었다. literal append mode를 쓰는 나머지 R14는 ledger FD 자체에 lock을 걸며, RB500의 append mode는 ledger가 아닌 lockfile이다.
- 이 변경은 전략 성과 증거가 아니다. 공유 장부 행·가격 데이터는 열거나 쓰지 않았고 R46도 실행하지 않았다. R46 관련 현재 composite code SHA-256은 `9ea7acf86495f102aa399475a9af03ae996629a39c49aab619632961fecef1c2`다. 두 개의 독립 review artifact는 아직 이 hash로 승인되지 않아 데이터 접근은 계속 막혀 있다.
- 현재 read-only `lsof`는 공유 장부 경로에 `pidinfo` 프로세스의 `txt` mapping만 표시했고 쓰기 FD는 표시하지 않았다. `ps`는 OS에서 `Operation not permitted`로 거부돼 프로세스 전체 목록은 확인되지 않았다. 따라서 writer FD는 관측하지 못했지만 실행자 부재를 완전히 증명했다고 보지 않는다.
- R46 사전등록 preflight는 4,272행 ledger 요약과 등록 ID를 읽어야 하며, 프로젝트 규칙상 사용자 승인 없이 `TRAIN_TRIALS.csv` 행을 읽을 수 없어 수행하지 않았다. 이 때문에 R46 백테스트는 여전히 실행되지 않았다. 현재 후보 수는 코인 0/2, 국장 0/2, 미장 0/2다. 상세 범위·테스트는 [장부 writer 감사](REPORT_LEDGER_WRITER_AUDIT_20261128.md), R46 제약은 [R46 실행 게이트 리뷰](REPORT_R46_EXECUTION_GATE_REVIEW_20261128.md)에 기록했다.
# 2026-11-28 진행 추가 기록 — 단일 저장 경로 및 R46 픽스처

- 사용자의 저장 경로 재지시를 반영한 최우선 규칙이 `AGENTS.md`, `CODEX.md`, `CLAUDE.md`에 이미 동기화돼 있음을 확인했다. 모든 연구 산출물은 Coin_Trade 저장소 안에 두고, 정확한 `TRADING_DATA_DIR`와 입력·출력·캐시·로그·임시 경로를 실행 전에 고정한다. 저장소 밖 위반 의심 위치는 조회하지 않으며, 내부 증거만으로 작성자를 확인할 수 없으면 식별 불가로 남긴다.
- R46 장부 요약의 `trial_id` 누락·중복 거부를 합성 테스트로 검증했다. R46 테스트는 현재 23/23 통과, 26개 코드 입력의 composite SHA-256은 `e59b33a5889d8f61ec7de955317c1b8d312ca2a24c846f3c71d30aa7336962d5`다.
- 독립 리뷰 1/2가 새 hash를 재계산해 일치 확인 후 승인했다. 대상 장부의 최신 `lsof`에는 PID 12991 `pidinfo`의 `txt` mapping만 있고 write FD는 보이지 않았지만, 프로세스 전체 부재 증거는 아니다.
- 해당 hash에 대한 독립 리뷰 2건 및 공유 장부 요약 읽기 허가는 확보되지 않았다. 공유 장부 행·가격 데이터는 읽지 않았고, R46 TRAIN 실행·append도 하지 않았다. 시장별 검증 후보는 코인 0/2, 국장 0/2, 미장 0/2로 유지한다.

## R46 import 검증 결함 보완

- 독립 리뷰에서 잠금 helper의 승인 전 일반 import와 미해시 경로 helper를 확인해 수정했다. helper import는 경로·코드 해시·리뷰 확인 뒤로 옮겼고, `ledger_writer_lock.py`와 `research_paths.py`를 hash-pinned 집합에 포함했다. 빠진 `trial_id` 검증 픽스처도 추가했다.
- 수정 뒤 합성 테스트 25/25, AST 2/2, scoped diff check 통과. 새 27-file hash는 `4a8a9de6d73239d812c5c0d641df08bb082a2435f95ce9c9f03e74461c590c00`; 새 리뷰 재요청 직후에는 0/2였다. 이어 두 독립 리뷰어가 정확한 hash를 재계산해 승인했고, 실험 데이터와 장부는 열지 않았다.
- 두 독립 리뷰가 새 hash를 재계산해 일치 확인 후 2/2 승인했다. 승인 기록 파일을 저장하고 실행기 검증기를 통과시켰다. 정규 경로 preflight와 hash-pinned runtime imports도 통과했으나 장부 행은 아직 열지 않았고, R46 백테스트는 미실행이다.

## 국장 공식 무상 데이터 경로 재확인

- KRX 상장폐지 시세 화면에는 상장폐지일·사유와 일별 OHLCV 항목이 표시되지만, 전체 과거 기간·최종 회수액·PIT 종목군 완전성을 한꺼번에 증명하지 않는다. KRX 약관은 무단 자동수집·복제와 사전 허락 없는 정보 복사를 제한하며 개인 로컬 백테스트 보관·가공의 허용 여부는 확인되지 않았다.
- 금융위 주식시세 API는 실시간 시세이고 공공누리 4유형 사용조건이 있어 과거가격 수집·변형 용도로 적합하다는 근거가 없다. 주식발행정보 API는 상장·상장폐지 일자만 제공하고 가격이력은 없으며, 원천기관 정보이용계약이 명시돼 있다.
- 공식 출처: [KRX 상장폐지 종목 시세](https://data.krx.co.kr/contents/MDC/STAT/issue/MDCSTAT239.jsp), [KRX 이용약관](https://data.krx.co.kr/contents/MMC/COMS/client/MMCCOMS002_S1.cmd?type=P), [금융위 주식시세 API](https://www.data.go.kr/data/15094808/openapi.do), [금융위 주식발행정보 API](https://www.data.go.kr/data/15043423/openapi.do).
- API 호출·다운로드·계정 생성·파일 접근은 하지 않았다. 기존 KR 게이트는 열리지 않았고 후보 수는 0/2다.

## 미장 공식 무상 데이터 경로 재확인

- Nasdaq 공개 가격 화면은 종목별 최대 10년을 안내하지만, 상장폐지 종목 포함·시장 전체 일괄 완전성·자동수집 및 장기 로컬보관 권리는 확인되지 않았다. NYSE TAQ Closing Prices는 2001년 이후 자료를 안내하지만 유료 상품이다.
- SEC EDGAR는 제출 이력과 공시에서 상장폐지·합병 대가를 조사할 수 있으나, 과거 OHLC와 완전한 PIT 종목군을 제공하지 않는다. S&P 지수 변경 공시 역시 전체 미국 상장 종목군을 대체하지 않는다.
- Sharadar 및 Nasdaq Data Link의 delisted coverage는 장기간 가격·기업행위·상장폐지 관련 정보를 다루지만 Premium 상품으로 표시된다. 무지출·계정/구매 금지 조건에서는 사용할 수 없다.
- 공식 출처: [Nasdaq Historical Data](https://www.nasdaq.com/market-activity/quotes/historical), [NYSE TAQ Closing Prices](https://www.nyse.com/data-products/catalog/taq-nyse-closing-prices), [SEC EDGAR API](https://www.sec.gov/search-filings/edgar-application-programming-interfaces), [SEC EDGAR 데이터 접근](https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data), [S&P DJI 변경 공지 정책](https://www.spglobal.com/spdji/en/documents/methodologies/methodology-sp-equity-indices-policies-practices.pdf), [Nasdaq Data Link Sharadar](https://data.nasdaq.com/databases/SEP/documentation), [Nasdaq Data Link Historical Daily Maintenance](https://data.nasdaq.com/databases/ZHDM).
- 저장소에 이미 있는 원자료·권리를 이 경로 조사만으로 대사하지 않았다. API 호출·다운로드·구매·계정 생성·가격 데이터 열람·백테스트는 없었다. 미국 전략 후보는 0/2로 유지한다.

## 코인 오더북 공식 무상 경로 재확인

- Gate.io 공식 역사 자료 안내의 market depth 시작 시점은 2021-08이고, OKX L2 자료 시작 시점은 2023-03으로 안내되어 고정된 2018/2022 요구를 충족하지 않는다. Binance 공개 현물 trades/aggTrades 파일은 L2 호가 잔량 자체를 대체하지 않으며, 해당 파일의 심볼 문서만으로 양 연도 30개 공통 심볼의 월별 완전성이 입증되지 않는다.
- 기존 별도 Binance Spot 사전등록의 USDT quote CMC 2018 고정 30자산 matrix도 이미 완료됐다: 1h ZIP/checksum key HEAD 1,392건 중 유효하게 2018·2022 양쪽 12/12를 채운 pair는 BTCUSDT, ETHUSDT, LTCUSDT, NEOUSDT 4개뿐이었다. 그 경로의 30/30 문턱은 실패했다. BASEBTC 11/29 fail과 별개로 기록하며 quote 교체로 어느 실패도 번복하지 않는다. 자세한 고정 결과는 [Binance Spot USDT matrix](REPORT_BINANCE_SPOT_CMC201801_TOP30_1H_HEAD_MATRIX_20261126.md)에 남아 있다.
- 공식 출처: [Gate.io Historical Quotes](https://www.gate.com/ja/developer/historical_quotes), [OKX Historical Data](https://www.okx.com/en-us/historical-data), [Binance Public Data README](https://github.com/binance/binance-public-data/blob/master/README.md), [Binance Public Data Terms](https://github.com/binance/binance-public-data/blob/master/TERMS_AND_CONDITIONS.md), [Binance Market Data API 안내](https://github.com/binance/binance-spot-api-docs/blob/master/faqs/market_data_only.md).
- 따라서 무료 공개 공식 자료에서 현 기준을 충족하는 L2 코호트는 확인되지 않았다. 체결흐름 proxy는 L2와 다른 가설이므로 별도 사전등록·데이터 게이트 없이 대체하지 않는다. crypto 후보 0/2 유지. API·다운로드·계정·가격 파일·장부·백테스트 접근 없음.

## 저장소 내 기존 KR·US 가격자료 메타데이터 대조

- `trading_data/external/equities/MANIFEST.csv`의 메타데이터에 KR 현재주식 6,516,623행(2007-06-05~2026-11-20), KR 상폐주식 2,345,921행(1996-01-30~2026-11-19), KRX 상폐 목록 4,229종목, US Yahoo 일봉 10,885,803행(1962-01-02~2026-11-19)이 기재되어 있다. 해당 parquet 가격행은 열지 않았다.
- 저장소 `data_sources/EQUITY_SOURCES.md`는 Naver 상폐코드 4,229개 중 1,190개에만 가격이 반환되어 생존편향이 일부만 해소됐다고 기록한다. 미국 Yahoo 표본은 생존 종목 위주이며 PIT 전체종목군·상폐 후 최종 가치가 없다. Naver 최신 일반 약관은 일부 자동화 접근을 제한하며, 해당 제한이 Finance 가격자료 수집에 정확히 적용되는지는 확인하지 못했다. Yahoo 최신 일반 약관은 명시적 사전 허락 없는 자동 데이터 수집을 금지한다. 두 소스 모두 개인 연구·장기 보관·반복 백테스트 권리가 확인되지 않아 가격패널은 연구-use hold다. 로컬 존재만으로 사용권을 추정하지 않는다.
- 경로 목록은 `trading_data/external/equities/`와 `trading_data/market_data/kis-cache/` 내부에서만 확인했다. 정규 저장소 외부 경로는 조회하지 않았다. 로컬 데이터 메타데이터를 확인한 것이며 원자료 라이선스의 별도 재검토는 아니다.

## 기존 KR·US 자료 권리 확인의 다음 구체 단계

- Naver FinanceDataReader, Yahoo Finance/yfinance, KRX Open API, KIS Open API 각각에 대해 자동 수집 허가, 과거 OHLCV의 개인 내부 연구·반복 백테스트, 로컬 보관 기간, 파생 통계·백테스트 결과의 저장, 원자료 비공개 상태에서 AI 보조 분석 허용, 계약 종료 후 보관·재사용 가능 여부를 공식 문서로 확인해야 한다.
- KRX/KIS는 상장폐지·거래종료 종목, 최종 회수값, 기업행위 조정과 시점별 종목군의 공식 범위를 함께 확인한다. 한 항목이라도 문서에서 확인되지 않으면 해당 경로의 데이터 게이트는 닫힌 상태다.
- 현 턴에서 업체·거래소에 연락하지 않았고 API·계정·키도 사용하지 않았다. 현재 공식 약관과 기존 보고서만으로 개인 내부 연구용 로컬 저장·반복 실행 허가를 입증할 수 없는 자료는 계속 보류한다.

## 2026-11-28 잔여 무료 자료 및 KRX 이용조건 재확인

- KRX Open API는 KOSPI·KOSDAQ 일별매매정보를 2010-01-04부터 제공하고, 인증키는 1년 단위로 연장 신청할 수 있다. 약관은 비상업 이용을 허용하지만 계약 종료 뒤 제공정보 사용을 금지한다. 별도 KRX 개인투자자 안내는 단순 참고 이외 시세정보 이용에 별도 계약이 필요하다고 하므로, 내부 전략 백테스트의 수집·장기 보관·계약 종료 후 재사용 권리는 여전히 미확정이다. 따라서 키 신청이나 호출을 하지 않았다. [KRX API 약관](https://openapi.krx.co.kr/contents/OPP/INFO/OPPINFO002.jsp), [서비스 목록](https://openapi.krx.co.kr/contents/OPP/INFO/service/OPPINFO004.cmd), [개인 시세정보 이용 안내](https://openapi.krx.co.kr/contents/OPP/DATA/OPPDATA003.jsp)
- 잔여 시장 자료 검색은 새 full-gate 경로를 찾지 못했다. 한국의 aikstockdata는 2025–2026 current-listing 321 sessions, Koscom은 sandbox에도 시세 라이선스 계약 조건이다. 미국의 OHLC.io 무료판은 6개 종목·5년이며 FirstRate/CRSPMI는 PIT membership·index 자료 범위 또는 유료 조건 때문에 전체 무료 OHLC·상폐대가 패널이 아니다.
- 공개 주문장 자료는 연도별 제한 lead를 추가했다. Dryad은 2018–2019 BTC/USD 단일자산, 분 단위 자료로 설명과 파일 명세의 depth 수가 불일치한다. Zenodo는 2022년 BTC·ETH·XRP/USD, 6개 거래소, 시간별 top-20 자료다. 연도·코호트·해상도가 맞지 않아 고정 연속 G 코호트를 만들 수 없다.
- 전 항목의 상세 출처·한계는 [공개 자료 잔여 검색 보고서](REPORT_NEW_PUBLIC_SOURCE_SWEEP_20261128.md)에 기록했다. API·다운로드·계정·결제·외부 문의·로컬 시장데이터·장부 행·백테스트는 없었다. 검증 전략은 코인 0/2, 한국 0/2, 미국 0/2로 유지한다.
