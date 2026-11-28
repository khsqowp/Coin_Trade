# 국장·미장 주식/ETF 일봉 자료 접근 관문 — 2026-11-28

## 결론

국장·미장 각각 통과 전략 2개를 검증할 수 있는 적격 자료 경로는 이번 조사에서도 열리지 않았다. 현재 승인 후보는 국장 0/2, 미장 0/2다. 수익 백테스트를 새로 실행하지 않았다.

## 국장

- KRX 공식 Data Marketplace 화면에는 상장폐지 종목의 시세 추이 메뉴가 있고, OHLC·거래량 등 과거 시세 필드와 상장폐지 관련 표본 화면을 제공한다. 이는 과거자료가 화면에 노출된다는 증거일 뿐, 전체 종목·전체 기간의 완전성이나 자동 저장·반복 백테스트 권리를 증명하지 않는다. [KRX 상장폐지종목 시세 추이](https://data.krx.co.kr/contents/MDC/STAT/issue/MDCSTAT239.jsp)
- KRX/Koscom 공식 시장정보 이용정책은 상품별 계약을 요구한다. 정책서의 소매사업 옵션은 승인된 개인가입자 자격과 제공 제약이 있으며, 데이터피드의 가입자 전달은 사전 승인 없는 제공을 금지한다. 내부 이용도 외부 정보제공서비스의 개발·운영·테스트·품질관리 목적에 한정된다고 적혀 있어 개인 투자전략을 위한 독립적 장기 백테스트 권한으로 해석할 수 없다. 과거 전체 종목·상폐 후 최종 회수액·장기 보관 권리·견적은 이번 공개자료로 확인되지 않았다. [KRX 시장정보 이용정책](https://data.krx.co.kr/inc/datasale/Market%20Data%20Usage%20Polices_ko.pdf)
- 그러므로 KRX 공개 화면을 자동 수집하거나 로컬 백테스트 캐시를 만드는 단계로 넘어가지 않는다. 가격행·계정·계약·견적 문의는 없었다.
- 금융위원회 주식시세 Open API 페이지는 현재 공공누리 제4유형(상업 이용 금지·변경 금지)으로 표시되고 serviceKey를 필수 요청변수로 요구한다. 별도 공식 공지는 2026-12-17부터 대상 API의 이용허락 유형을 제1유형(출처표시)으로 바꿀 예정이라고 안내하지만, 현재 날짜는 2026-11-28이므로 아직 시행 전이다. 설령 권리 유형이 바뀌어도 상폐 OHLC·최종 대가·PIT 유니버스·기업행위·전 기간 범위가 보장된다는 뜻은 아니다. 무계정·무인증 조건의 지금 사용 경로는 아니다. [주식시세 API 설명](https://www.data.go.kr/data/15094808/openapi.do), [유형 변경 공식 공지](https://www.data.go.kr/bbs/ntc/selectNotice.do?originId=NOTICE_0000000005172), [KRX Open API 이용약관](https://openapi.krx.co.kr/contents/OPP/INFO/OPPINFO002.jsp)

## 미장

- CRSP 공식 제품은 현·과거 36,000개 이상 증권의 일·월 데이터, 기업행위 및 고유 영구 식별자를 제공한다고 설명한다. 종목 선택·상폐 편향을 다루는 연구에 가장 적합한 후보지만, 정식 데이터베이스는 라이선스 대상이고 공개 페이지는 구독정보 요청만 제공하며 개인 구독 가격을 게시하지 않는다. 구매·문의는 진행하지 않았다. [CRSP US Stock Databases](https://indexes.morningstar.com/research-data-products/crsp-us-stock-databases)
- Morningstar가 2026-05-22 공개한 CRSP 사업 설명은 역사 연구자료를 주로 학계에 라이선스한다고 밝히지만, 개인 연구자 가격이나 이용권을 알려주지 않는다. [CRSP 사업모델 설명](https://shareholders.morningstar.com/investor-resources/investor-qa/qa-details/2026/Could-you-please-provide-information-on-the-Center-for-Research-in-Security-Prices-CRSP-business-model-Im-curious-how-it-currently-charges-for-its-data-who-its-key-customers-are-presumably-Vanguard-is-the-largest-though-that-is-unclear-etc-/default.aspx)
- 기존 공개 WRDS 예시는 2006년 1년·월별·4종목·48행 수준으로, 일봉 전략 규칙 재생과 OOS 200건 요구에 충분하지 않다. 고정 단일 ETF로 좁히면 구성종목 생존편향은 줄일 수 있지만, 그 사실만으로 가격·배당·분할 이력의 취득권과 충분한 OOS 성과가 확보되는 것은 아니다. [WRDS CRSP 공개 예시](https://wrds-www.wharton.upenn.edu/demo/crsp/result/)
- Nasdaq의 종목별 historical data 안내는 일별 가격·거래량을 최대 10년 제공한다고 설명한다. 따라서 SPY 등 고정 ETF 가격 이력의 후보 탐색 경로는 남지만, 조회/내보낸 가격의 개인 장기 저장·반복 백테스트 권리, ETF 상장폐지 이력, 분배·분할 조정 및 재현 가능한 전량 취득은 공개 안내로 확정되지 않았다. SPDR의 공식 분배 이력은 보조 자료이지 완전한 OHLC 이력은 아니다. [Nasdaq historical data](https://www.nasdaq.com/market-activity/quotes/historical), [SPY 공식 상품 페이지](https://www.ssga.com/us/en/intermediary/etfs/state-street-spdr-sp-500-etf-trust-spy)
- 변동 종목 유니버스의 보조 자료인 SEC EDGAR API는 공시/XBRL·회사 메타데이터, FINRA Daily List는 OTC 종목 사건, Nasdaq ZHDM은 기업행동 이력을 제공하지만, 공개 설명상 어느 것도 PIT 전체 주식 가격·상폐 최종 회수액·전체 기업행위를 한 권리로 결합하지 않는다. ZHDM은 Premium 상품이다. 따라서 이 조합은 현재 무구매 전체시장 백테스트 경로가 아니다. [SEC EDGAR APIs](https://www.sec.gov/search-filings/edgar-application-programming-interfaces), [FINRA Daily List guide](https://www.finra.org/sites/default/files/OTCE_Daily_List_User_Guide.pdf), [Nasdaq ZHDM](https://data.nasdaq.com/databases/ZHDM)

## 판정 및 다음 관문

1. KRX는 이용 정책상 개인 전략 백테스트의 저장·자동화 권한과 전체 상폐 종결자료 범위를 공식 문서로 확인하기 전까지 `DATA_BLOCKED`다.
2. 미장 변동 종목 유니버스는 공식 PIT·OHLC·상폐/기업행위가 결합된 무구매 경로가 확인될 때까지 `DATA_BLOCKED`다. 고정 ETF는 Nasdaq의 종목별 10년 가격 안내라는 자료 후보가 있으나 로컬 연구 이용권·완전한 기업행위·재현 가능한 취득 조건이 미확인이라 `DATA_RIGHTS_BLOCKED`다. CRSP는 가장 적합해 보이는 정식 자료 경로지만 개인 가격·이용조건은 공개 확인되지 않았고 유료 라이선스다.
3. Stooq 등 제3자 무료자료는 공식적인 장기 보관·자동화 백테스트 권리와 기업행위·종목 생존범위를 입증하는 원문 자료가 확보되지 않아 이번 게이트에 승인하지 않았다.
4. 국장은 2026-12-17 이후 공공데이터포털의 유형 변경이 실제 반영됐는지 공식 페이지를 다시 확인할 수 있다. 단, 유형 변경과 과거 범위·상폐/PIT·장기 백테스트 적격성은 별개로 검증한다. 미장은 고정 ETF 데이터 보관·반복 연구 권리가 공개 문서에 추가로 명시되는지 확인할 수 있다. 개인 정보 제출·비공개 문의·구매·계정 생성은 하지 않는다.

## 수행·검증 경계

- 공식 문서와 페이지 설명만 확인했다. KRX/CRSP 가격행, WRDS 데이터, 로컬 시장자료 행, 실험 장부는 이번 단계에서 열지 않았다.
- API 호출·다운로드·계정·키·구매·문의·백테스트·장부 기록은 수행하지 않았다.
- 산출물은 Coin_Trade 저장소 안에만 기록했다. 거래·연구 데이터 경로는 저장소 내부 `trading_data/`만 허용한다.
