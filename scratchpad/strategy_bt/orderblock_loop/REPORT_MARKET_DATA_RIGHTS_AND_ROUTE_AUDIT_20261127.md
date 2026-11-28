# 코인·국장·미장 데이터 이용권 및 공급 경로 감사 — 2026-11-27

## 판정

무료로 접근 가능한 코인 자료에는 개인 비상업 백테스트를 명시적으로 허용하는 공식 경로가 확인됐다. 한국에는 무료 정부 API 두 개를 결합할 가능성이 새로 확인됐지만, 상폐 가격의 포함 여부와 과거 PIT 완전성, 가격 데이터의 변경·보관 권한은 미확인이다. 미국은 현재 조사 범위에서 전체 조건을 충족하는 무상 경로를 확인하지 못했다. 데이터 공급 경로 조사는 이어가지만, 세 시장의 전략 G 기준 통과 후보는 아직 0/6이다.

## 코인 — Binance Vision

- Binance Public Data 문서는 Spot 및 USD-M/COIN-M Futures의 월별·일별 Kline, 거래, 집계 거래 자료와 체크섬을 설명한다. 1시간 Kline 간격을 포함한다. 아카이브 파일은 사후 오류 수정으로 업데이트될 수 있다고 명시되어 있다. 출처: https://github.com/binance/binance-public-data/blob/master/README.md
- 2026-08-26 개정 Binance Vision Dataset Terms는 자료 접근을 무료로 하고, 별도 표기가 없는 자료에 CC BY-NC-SA 4.0을 적용한다. 허용 목적에 “algorithmic historical backtesting for purely personal non-production research”를 명시한다. 상업 이용, 라이브 주문 실행, 보상 목적 제3자 시그널 배포는 허용하지 않는다. 파생 결과를 재배포하면 Binance Vision 출처 표시와 동일 라이선스가 요구된다. 약관 원문: https://github.com/binance/binance-public-data/blob/master/TERMS_AND_CONDITIONS.md
- 따라서 개인 로컬 연구 목적 자체는 약관에 명시된 허용 범위에 들어간다. 이 권리 판단은 필요한 고정 코호트의 파일 존재, 2018·2022 커버리지, 연속성, 원본 해시, 선물 펀딩 및 비용자료의 품질을 증명하지 않는다.
- BASEBTC 고정 코호트 목록의 첫 허용 metadata probe는 웹 도구에서 열리지 않았고, 직접 요청은 DNS 단계에서 실패했다. 자세한 명령·관측은 `REPORT_BASEBTC_ARCHIVE_LIST_DNS_PREFLIGHT_20261127.md`에 기록했다. key별 존재 여부는 계속 `unverified`; 데이터 다운로드와 성과 시험은 없었다.
- 동일한 BASEBTC prereg의 고정 29 pair에 해당하는 로컬 Binance Spot 1m manifest 행도 0개다. 이는 로컬 사본 부재이며 원격 archive에 객체가 없다는 판정이 아니다.
- 기존 USD-M 1분봉 입력은 내부 manifest와 대조해 2,295/2,295개 local SHA-256·크기·Parquet row count가 일치했다. 그러나 파일명 기준 2018년은 0/35 심볼, 2022년은 23/35 심볼만 12개월 파일이 있으며 official upstream `.CHECKSUM`은 확인하지 못했다. 세부 대사는 `REPORT_UM_LOCAL_FILE_COVERAGE_METADATA_20261127.md`에 기록했다. 이 검증은 2018 gate나 G 통과를 입증하지 않는다.

## 한국 주식 — KRX

- KRX Open API 서비스 목록은 2010년 이후 KOSPI/KOSDAQ 지수 일별 시세, 유가증권·코스닥 일별매매정보 및 종목기본정보를 안내한다. 주식 일별매매정보 설명은 “시장에 상장되어 있는 주권”이라고 되어 있어, 상장폐지 종목의 과거 시세 포함을 입증하지 않는다. 과거 날짜별 구성 종목 API도 이 목록에서 확인되지 않았다. 출처: https://openapi.krx.co.kr/contents/OPP/INFO/service/OPPINFO004.cmd
- KRX Open API 약관은 비상업 이용을 허용하지만, 약관 동의와 인증키 신청을 요구한다. 계약이 만료되거나 종료되면 KRX 제공 정보를 더 이상 이용할 수 없고, 제3자 제공도 금지한다. 연구용 장기 로컬 저장·계약 종료 후 재사용 권한은 문구만으로 확정되지 않는다. 출처: https://openapi.krx.co.kr/contents/OPP/INFO/OPPINFO002.jsp
- 상장폐지 종목 시세 화면에는 일자, 종가·시가·고가·저가, 거래량, 상장폐지일·사유 필드가 표시된다. 전체 이력의 커버리지와 PIT 구성 완전성은 화면 필드만으로 확인되지 않는다. 출처: https://data.krx.co.kr/contents/MDC/STAT/issue/MDCSTAT239.jsp
- 일반 Data Marketplace 약관은 자동화된 무단 수집·복제·배포를 금지하고, 사전 허락 없는 정보 복사·복제·전송도 금지한다. 따라서 화면에 필드가 있다는 이유만으로 자동 수집이나 영구 로컬 저장을 진행할 수 없다. 출처: https://data.krx.co.kr/contents/MDC/INFO/informationController/MDCINFO003.cmd
- 이번 조사에서 API 이용 신청, 인증키 발급, 데이터 요청, 문의, 데이터 구매는 하지 않았다.

### 한국 — 추가로 발견한 정부 API 조합 후보

- 공공데이터포털의 금융위원회 주식시세정보 API는 무료 REST API이며 시가·고가·저가·종가·거래량 등과 기준일자 검색 필드를 제공한다. 제공 문서는 “KRX에 상장된 주식” 시세라고 설명하지만, 2010년 이전/이후의 완전한 이력이나 상장폐지 종목 가격 포함을 명시하지 않는다. 이용허락은 공공누리 4유형(출처표시·비영리·변경금지)이며 serviceKey가 필수다. 출처: https://www.data.go.kr/data/15094808/openapi.do
- 금융위원회 주식발행정보 API는 무료 REST API이며 기본정보에서 상장일·상장폐지일을 제공한다. 공공누리 2유형은 출처표시·비영리 조건으로 2차적 저작물 변경을 허용한다. 다만 기준일, ISIN 또는 법인등록번호가 필요하고 과거 날짜별 전체 상장 종목군의 완전성이 입증되지 않았다. serviceKey도 필수다. 출처: https://www.data.go.kr/data/15043423/openapi.do ; 공공누리 2유형: https://www.kogl.or.kr/info/licenseType2.do
- 두 API를 결합하면 상장 생애주기와 가격을 조립하는 후보 경로가 된다. 아직 상폐 OHLCV 제공, 가격 이력의 기간·누락 여부, PIT membership, 공공누리 4유형 자료를 변경 없이 계산 분석에 이용할 수 있는 범위가 확인되지 않아 합법·완전한 백테스트 입력으로 승인하지 않았다. 인증키 신청·호출도 하지 않았다.
- 2026-11-27에 `DATA_GO_KR_SERVICE_KEY`, `DATA_GO_KR_API_KEY`, `KRX_API_KEY`, `KRX_SERVICE_KEY` 네 환경변수의 존재만 점검했으며 모두 미설정이었다. 값·`.env` 파일·다른 비밀 저장소는 열지 않았다.

## 미국 주식 — 공개 경로

- CRSP 공식 자료는 36,000개가 넘는 현·비활성 증권의 일·월간 자료와 기업행위, 영구 식별자를 설명하지만 연구용 데이터베이스를 기관·정부기관·투자 실무자용 라이선스 상품으로 제공한다. 현재 무상 경로가 아니다. 출처: https://indexes.morningstar.com/research-data-products/crsp-us-stock-databases
- Nasdaq Data Link의 Sharadar SEP는 조사 결과 Premium 상품으로 표시되며, 무료 30종목 샘플만으로는 전체 PIT 종목군·상폐 가격을 충족하지 않는다. 문서가 JavaScript 앱으로 열려 세부 사항은 제공자 화면에서 재확인해야 한다. 출처: https://data.nasdaq.com/databases/SEP/documentation?anchor=sample-data
- SEC EDGAR API는 무료·무인증이지만 제출 이력, XBRL 재무자료와 현재 회사 식별 정보를 제공한다. 일별 OHLCV나 과거 전체 상장 종목군을 제공하지 않는다. 출처: https://www.sec.gov/search-filings/edgar-application-programming-interfaces
- FINRA Daily List 보관자료는 OTC 종목 변경 이력 일부이며 NYSE/Nasdaq 전체 PIT 종목군 및 상장주식 일별 OHLCV의 대체가 아니다. 출처: https://otce.finra.org/otce/DailyList/archives
- 현재 조사한 무료 공식 자료만으로 필수 항목 전체를 충족하는 미국 주식 데이터셋은 확인되지 않았다. 이는 조사 범위 내 미확인이지, 세상에 어떤 데이터셋도 없다는 증명은 아니다.

### 미국 — 추가 무료 대안 점검

- Nasdaq Data Link의 Wiki Prices/WIKI는 약 3,000개 미국 종목의 일별 가격·배당·분할 자료를 공개 영역으로 안내하지만, 업데이트가 2018-04-11에 중단됐다. 다른 문서에 기록된 시계열도 1962–2018-03-27이다. 2022년 구간과 PIT 구성원 이력을 충족하지 않는다. 출처: https://data.nasdaq.com/databases/WIKIP ; https://github.com/ml4t/data/blob/main/docs/providers/wiki_prices.md
- HF Data Library는 IEX 거래만 반영하고 2022-03-07 이후 1,253 종목/ETF라고 밝힌다. 자체 이용약관은 학술·교육 연구만 허용하고 거래 의사결정, 실자금 전략 구축·보정에 사용하지 말라고 명시한다. 범위·목적 모두 이 목표와 맞지 않아 사용 후보에서 제외했다. 출처: https://hfdatalibrary.com/ ; https://hfdatalibrary.com/pages/terms
- 공개 S&P 500 PIT dataset 저장소는 1970년 이후 일별 membership을 주장하지만, 가격 출처가 Yahoo, Tiingo, WIKI, CRSP, 기록 보관자료 등 혼합이며 1970–1995에는 OHLCV가 없다고 자체 README에 적혀 있다. 저장소에 명시 라이선스가 확인되지 않아 파일이 공개되어 있다는 이유만으로 재사용 권한을 인정하지 않는다. GitHub는 라이선스가 없으면 기본 저작권이 적용된다고 안내한다. 출처: https://github.com/Johnbrick123/sp500-data ; https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/licensing-a-repository
- HistPrice는 무료 구간에서 월 1백만 bars와 일·시간 봉을 홍보하지만, PIT membership과 상폐 항목은 페이지상 $49 Quant 요금제에만 열거되어 있고 데이터 라이선스/무료 tier의 해당 권한은 확인되지 않았다. 데이터 coverage를 홍보하는 문구만으로 무료 접근·사용권을 승인하지 않았다. 출처: https://histprice.com/
- 대안 점검 후에도 무상·명확한 권리·넓은 PIT 종목군·상폐 OHLCV를 모두 확인한 미국 자료원은 없다.

## 이어서 진행할 수 있는 단계

1. 공개 학술·정부·오픈 데이터 중 상폐 시계열과 PIT 이력이 포함되며 개인 보관이 허용되는 대체 조합을 계속 검색한다. 라이선스가 불명확한 GitHub 덤프나 약관 우회 자료는 사용하지 않는다.
2. Binance archive host가 네트워크에서 해석 가능해지면, 동일 사전등록의 고정 key prefix listing부터 재개한다. 확보 전 코호트·quote·월 범위를 바꾸지 않는다.
3. 한국은 KRX API key 신청 또는 Data Marketplace 자료 구매 없이 약관에 맞는 경로를 먼저 찾는다. 기존 보유 데이터도 이용권·PIT·상폐 회수 범위가 확인될 때까지 G 판정에 넣지 않는다.
4. 미국은 무료 공개 대체 경로가 없으면 CRSP/Sharadar 또는 사용자가 제공하는 라이선스 자료가 필요하다. 유료 계약, 계정 생성, 외부 문의는 현재 실행하지 않았다.

## 실행 범위

- 세 시장 가격행, `TRAIN_TRIALS.csv` 행, 키, 계정 정보를 읽거나 수정하지 않았다.
- 파일 다운로드, 외부 문의, API 키 생성, 계정 생성, 구매, 백테스트 및 전략 시험을 하지 않았다.
- 이번 보고서는 공개 약관·제품 문서와 실패한 단일 key-listing 연결 점검의 기록이다. 후보 선정이나 G 게이트 통과를 뜻하지 않는다.
