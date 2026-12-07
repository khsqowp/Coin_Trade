# DATA1 시장별 데이터 인벤토리 · 2026-12-07

코인은 2020년 3월 실제 무기한 선물 급락을 더 넓은 종목군에서 비교할 수 있다. 미국은 닷컴 붕괴를 겪은 실거래 ETF와 상폐 사례가, 한국은 외환위기·2008년을 포함하는 가격과 기업행위 이력이 우선이다. 미국·한국 자료는 기존 문서 집계와 공급자 설명만 검토했다.

| 우선순위 | 시장과 현재 TRAIN 범위 | 품질과 결함 | 확보 옵션과 추가 체제 |
| --- | --- | --- | --- |
| 1 | 코인 BA2 기준 2020-11-01~2023-10-31 완성 일봉, 11-01 청산 시가. 54종(기존 35종과 상폐 보강 19종). 사용자가 정한 최종 경계는 2023-11-06. | 2021년 상승과 2022년 하락에 편중. 조기 계약의 상장·종료, 실제 펀딩 정산, ADL까지 갖춘 완전한 당시 명부는 확인 안 됨. T1r에는 앞선 구간의 로컬 UM 21종 및 상폐 보강 5종이 이미 있다. | DATA1 공개 ZIP으로 2020년 급락·반등 교차검증 표본을 넓혔다. 수량·결손·비용 데이터 상태는 [실행 보고서](REPORT_DATA1_20261207.md). |
| 2 | 미국 승인 ETF 11종, 51,226행, 2018-10-26까지. SPY 이력은 1993년 시작. N1의 결합 평가 공통 구간은 2006-09-12~2018-10-26(3,053거래일). | 승인 패널은 생존 종목군. U1r의 1990~2004 확장은 지수·채권 모형·금 선물 대용이 포함되고, 대용 시가로 체결을 확인하기 어렵다. 기존 Yahoo 243종 중 229종에 TRAIN 날짜가 있으나 추가 활용은 RIGHTS_HOLD. | 1998~2001년 업종·스타일 ETF로 닷컴 붕괴, 금융·원자재·신용 ETF로 2008년의 다른 노출을 보강. 2018-10-26 이전 종료 ETF는 당시 매매 가능 명부와 청산 증빙부터 확보. |
| 3 | 한국 마감은 **2018-10-26 포함**. KR1 현재 상장 파일은 2007-06-05부터 1,969종, 상폐 가격 파일은 1996-01-30부터 1,009종. KS11은 2010-01-04 시작, 2,176행. | KR1 대상 상폐 명부 2,853종 중 유효 시가·거래량 자료가 있는 종목은 692종(24.26%). 1,119종목일에 절대 변동률 40% 이상. 069500은 2014-08-28부터 1,020거래일이며 분배금 미확인. | 1997~1998 외환위기와 2008년을 복원할 시점별 전체 명부·벤치마크·기업행위 및 상폐 회수액이 우선. 현재 확인한 경로는 서로 다른 결함을 보완한다. |

근거는 [BA2 패널 명세](ba2_loaders.py), [T1r 초기 검증](REPORT_T1_20261206.md), [U1r 미국 대용 검증](REPORT_U1_20261206.md), [N1 미국 공통 구간](REPORT_N1_20261206.md), [미국 입력 인벤토리](../orderblock_loop/REPORT_US_DAILY_DATA_INVENTORY_20261202.md), [KR1 데이터 감사](REPORT_KR1_20261206.md), [한국 컷오프](../orderblock_loop/PREREG_KR_BATCH3_20261202.md)다.

## 미국 ETF 확보 경로

| 후보와 출처 | 비용·권한 | 기간과 기대 효과 | DATA1 상태 |
| --- | --- | --- | --- |
| 업종·스타일 XLU·XLI·XLB, IBB·IGV·IYR·SMH. 운용사 제품 페이지·분배 자료와 기존 로컬 목록으로 선별. | 공개 열람 무료. 내부 장기 보관·자동 수집·재배포 권리는 제품별 확인. | 1998~2001년 시작 후보로 닷컴·2008년 비교 가능. 일부는 기존 연구 사용 이력이 있어 새 독립 종목 표본으로 자동 인정하지 않는다. | 가격 **RIGHTS_HOLD**. 운용사 NAV와 배당은 대조 자료다. [SPDR 업종 ETF](https://www.ssga.com/us/en/intermediary/etfs/fund-finder) · [기존 후보 선별](../orderblock_loop/REPORT_US_UNIVERSE_EXPANSION_20261202.md) |
| 채권 AGG·TIP·BIL·EMB, 원자재 DBA·DBC·BNO. iShares·State Street·Invesco·USCF 제품 공시 및 분배 이력. | 공개 화면 무료. 종가·시가 일괄 이력과 사용권은 별도 확인. | 2003~2010년 시작. 물가연동·현금 대용·신흥국 신용·인플레이션 노출 보강. DBC·DBA·BNO는 선물 롤과 상품별 구조를 별도 검증. | 가격 **RIGHTS_HOLD**. [iShares 제품 목록](https://www.ishares.com/us/literature/brochure/ishares-product-list-en-us.pdf) · [Invesco DBC](https://www.invesco.com/us/financial-products/etfs/product-detail?audienceType=Investor&ticker=DBC) · [USCF BNO](https://www.uscfinvestments.com/bno) |
| 상폐 사례. ALPS/Dorsey Wright Sector Momentum, Summit Water Infrastructure, iShares IBDB·IBMG. SEC EDGAR와 운용사 종료 공지. | EDGAR 공시 공개·무료, 공개 조회 API 키 불필요. 운용사 가격 파일의 연구권은 별도 확인. | 2018-10-26 이전 종료 사례로 업종 ETF 종료 및 만기형 채권 ETF를 구분. 최종 거래일·분배일·확정 주당 지급액과 원시 OHLC를 따로 연결해야 한다. | 사건 문서 공개, 가격·확정 지급액 자료 **RIGHTS_HOLD/미확보**. [SEC 열람 정책](https://www.sec.gov/about/webmaster-frequently-asked-questions) · [ALPS](https://www.sec.gov/Archives/edgar/data/1414040/000139834418013748/fp0035929_497.htm) · [Summit](https://www.sec.gov/Archives/edgar/data/1655319/000139834418004023/fp0031958_497.htm) · [IBDB](https://www.sec.gov/Archives/edgar/data/1100663/000119312518067232/d531461d497k.htm) · [IBMG](https://www.sec.gov/Archives/edgar/data/1100663/000119312518199640/d605674d497.htm) |
| Yahoo 기존 로컬 자료 및 Stooq 공개 화면 | 화면 열람 무료. Yahoo 자동 수집 권한 및 Stooq 장기 보관·재사용 권리 확인 안 됨. | 기존 Yahoo로 종목별 출발일을 문서에서 확인 가능. 종목 변경 이력, 상폐 목록, 배당·분할 및 체결 시가 검증 필요. | **RIGHTS_HOLD**, 기존 승인 11종 범위 안에서만 승인 유지. [Yahoo 약관](https://legal.yahoo.com/us/en/yahoo/terms/otos/index.html) · [Stooq 다운로드 안내](https://stooq.com/db/h/) |
| Norgate US Platinum / Diamond | 공식 USD 346.50 / 433.13(6개월), 630 / 787.50(12개월). 구독·로컬 사용 조건 확인. | 각각 1990 / 1950년부터. 상폐 증권과 역사적 지수 구성. 상폐 ETF 유형과 최종 회수액 계약상 범위는 별도 확인. | 유료 **RIGHTS_HOLD**. [가격표](https://norgatedata.com/stockmarketpackages.php) · [포함 범위](https://norgatedata.com/data-content-tables.php) |
| CRSP Survivor-Bias-Free US Mutual Fund Database | 구독 또는 기관 라이선스, 공개 정가 확인 안 됨. | ETF·ETN도 포함. 상품에 따라 일간 NAV·총수익·분배 이력 확인 가능. 거래소 다음날 시가와 상폐 후 회수액은 계약 견본에서 별도 확인. | 유료 **RIGHTS_HOLD**. [제품 사양](https://www.crsp.org/research__trashed/crsp-survivor-bias-free-us-mutual-funds/) |

무료 열람 경로에서 상폐 ETF 전체의 당시 명부, 매매 시가, 주당 최종 회수액을 함께 제공하고 재사용 권리까지 확인된 일괄 소스는 발견하지 못했다. 기존 사용 종목과 새 종목의 연구 독립성은 [기존 확장안의 제외 목록](../orderblock_loop/REPORT_US_UNIVERSE_EXPANSION_20261202.md)과 대조해야 한다.

## 한국 확보 경로

| 후보 | 비용·권한 | 기간 | 해결 범위와 남는 문제 |
| --- | --- | --- | --- |
| KRX 데이터 마켓플레이스 상장폐지종목 현황·시세 추이 | 조회 공개. 파일 저장·자동 수집·재사용 권한은 조회와 별도. 기존 감사에서 다운로드 로그인 및 자동화 제한을 기록했다. | 종목별 메뉴 제공. 1990년대부터 전수로 받을 수 있는지 확인 안 됨. | 제도권 상폐일·사유·상폐 전 거래가격 대조. 마지막 체결가와 최종 회수액은 별도 필드로 관리해야 한다. [KRX 화면](https://data.krx.co.kr/) · [기존 권리 검토](../orderblock_loop/REPORT_EQUITY_DATA_ACCESS_GATE_20261128.md) |
| KRX Open API 일별매매 | 계정·인증키·서비스 이용 신청. 약관상 비상업 범위와 종료 후 사용 제약. 공개 페이지에서 요금 확인 안 됨. | 유가증권·코스닥 주권과 ETF 일별매매는 2010-01-04부터. | 2010년 이후 거래소 시세 대조. 2008년 공백, 조정계수 제공, 최종 청산금 포괄 여부는 별개다. [서비스 목록](https://openapi.krx.co.kr/contents/OPP/INFO/service/OPPINFO004.cmd) · [약관](https://openapi.krx.co.kr/contents/OPP/INFO/OPPINFO002.jsp) |
| KRX/Koscom 데이터 분배 계약 | 계약·권한 및 견적 필요. 현재 금액 확인 안 됨. | 계약 대상 상품과 과거 파일 사양에 따름. | 이용·보관 권리를 문서화할 경로. 오래된 상폐 종목 시세, 공식 기업행위 계수, 확정 회수 증빙은 견적 사양으로 각각 확인. [이용정책](https://data.krx.co.kr/inc/datasale/Market%20Data%20Usage%20Polices_ko.pdf) |
| KIND 및 금융감독원 DART/OpenDART | 웹 공시 공개. OpenDART는 원칙 무료, 키·호출 제한 필요. | 전자공시 존재 시점부터 종목·서식별. 1990년대 전수 또는 2008년 완전성 확인 안 됨. | 상폐·합병·주식교환·감자·분할·배당 사건과 공개 시각 확인. 지급 증빙이 있는 사건만 회수액 확정. 파산·청산 장기 지급이나 비공시 회수액은 별도 확인. [KIND](https://kind.krx.co.kr/) · [OpenDART 약관](https://opendart.fss.or.kr/intro/terms.do) · [공시검색 가이드](https://opendart.fss.or.kr/guide/detail.do?apiGrpCd=DS001&apiId=2019001) |
| 공개 FinanceDataReader·Naver 및 기존 로컬 스냅샷 | 라이브러리 무료. 상위 출처 자동화·보관·재사용 권리 별도, 신규 수집 보류. | FDR 문서는 KRX 예시 1995년 이후, 종목별 편차. Naver 경로 문서는 2000년 이후로 안내. | KRX 상폐 명부·종료 전 가격의 조건부 교차검증. 수정주가가 어떤 사건을 반영하는지 원시 가격 및 공시와 대조해야 한다. 회수금·회수일 증빙은 별도 필요. [FDR 문서](https://github.com/FinanceData/FinanceDataReader/wiki/Release-Note-0.9.92) |

한국의 회수 데이터에는 마지막 정상 체결일, 정리매매 종료일, 현금 지급일·금액, 주식 교환비율, 출처 문서와 공시 시각이 필요하다. 무상감자·분할·권리락·분배금은 개별 사건별 조정 근거를 남긴다. 확인되지 않은 회수값은 결측으로 유지해야 0원 회수나 마지막 종가 청산을 실제로 있었던 일처럼 처리하지 않는다. 미국·한국 조회 API 실행, 신규 가격 다운로드, 가입·키 신청·계약·구매는 0건이다.
