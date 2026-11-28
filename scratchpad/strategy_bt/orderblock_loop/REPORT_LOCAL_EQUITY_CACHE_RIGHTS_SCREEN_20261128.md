# 저장 국내주식 자료의 범위·권리 메타데이터 점검 — 2026-11-28

## 결론

저장소 안에 미국·한국 주식 자료는 존재하지만, 현재 확인한 출처·권리·PIT 증거만으로는 목표 전략의 가격 백테스트에 사용할 수 있다고 판정하지 않았다. 파일 존재와 기간 표시는 이용권, 정확성, 유니버스 완전성 또는 상폐 최종가치를 증명하지 않는다. 이번 점검에서는 매니페스트와 파일시스템 메타데이터만 읽고 가격 행을 열지 않았다.

## 저장 자료의 메타데이터

`trading_data/external/equities/MANIFEST.csv`의 393개 항목에서 아래 기록을 확인했다. SHA는 매니페스트 문자열의 앞 12자만 출력해 식별했고, 실제 parquet 내용이나 SHA를 다시 계산하지 않았다.

| 내부 상대경로 | 매니페스트 행 수 | 기간 | 기록된 원천 | 즉시 판정 |
|---|---:|---|---|---|
| `us/yahoo_daily_us_stocks.parquet` | 10,885,803 | 1962-01-02–2026-11-19 | Yahoo Finance via yfinance | 자동수집·저장·반복 백테스트 권리 미확인, PIT·상폐 편향 미해결 |
| `us/yahoo_daily_us_etf.parquet` | 1,175,278 | 1993-01-29–2026-11-19 | Yahoo Finance via yfinance | 위와 같은 권리 미확인; ETF 분배·기업행위/완전성도 별도 검증 필요 |
| `us/sp500_historical_components_fja05680.parquet` | 2,595 | 1996-01-02–2019-01-11 | 커뮤니티 유지 GitHub 자료 | 원천 권리·정확성 확인 필요; 이후 구성원과 가격 종결정보 불충분 |
| `kr/daily_stocks_delisted.parquet` | 2,345,921 | 1996-01-30–2026-11-19 | FinanceDataReader / Naver fchart, 조정가격 | Naver 자동수집·장기보관 권리 미확인; 4,229 상폐코드 중 1,190개만 가격자료가 돌아왔다는 저장소 카탈로그 기록 |
| `kr/daily_etf.parquet` | 1,420,453 | 2014-08-28–2026-11-20 | FinanceDataReader / Naver fchart, 조정가격 | 2018년 시작 전 이력 없음; Naver 권리와 조정·분배 처리 범위 미확인 |
| `kr/listing_krx_delisted.parquet` | 4,229 | 기간 메타데이터 없음 | FinanceDataReader / KRX KIND | 상폐 목록 정보이며 가격 또는 최종 회수값을 대체하지 않음 |

별도 기존 KIS 캐시는 `trading_data/market_data/kis-cache/` 안의 CSV 184개, 총 41,028,498바이트로 파일시스템 메타데이터에 나타났다. 파일별 날짜 범위·수정 여부·종목군·권리는 확인하지 않았다.

## 공식 문서 교차 확인

- 한국투자증권 KIS Developers 문서 목록에는 `국내주식기간별시세(일/주/월/년)` API가 표시된다. 이 공개 페이지만으로는 과거 최대 조회 기간, 상폐종목 포함, 과거 시점별 회원 여부, 지속적인 로컬 보관·백테스트 허용을 확인할 수 없다. API 존재가 과거 완전성이나 이용권을 뜻하지 않는다. [KIS Developers API 목록](https://apiportal.koreainvestment.com/apiservice-category)
- 검색 가능한 공식 PDF는 `오픈 API 서비스 이용 약관(제휴 이용기관_사용자)`로 2025-06-04 개정본이다. 이 문서는 제휴 이용기관의 연계 금융서비스 사용자에게 적용된다고 범위를 정의한다. 따라서 직접 신청한 API 사용자의 과거 데이터 저장·분석 권한을 이 문서만으로 확정하지 않았다. [한국투자증권 제휴 이용기관 사용자 약관](https://file.koreainvestment.com/updata/namo/09101613%EC%98%A4%ED%94%88API%EC%84%9C%EB%B9%84%EC%8A%A4%EC%9D%B4%EC%9A%A9%EC%95%BD%EA%B4%80_%EC%A0%84%EB%AC%B8.pdf)
- 저장소의 최신 데이터 권리 카탈로그도 Yahoo 자동수집 및 Naver fchart 장기 보관·반복 연구 권리를 미확인으로 분류한다. 상폐 가격 누락과 PIT 결손은 권리 문제와 별개로 남는다. [주식 데이터 카탈로그](../../../data_sources/EQUITY_SOURCES.md)

## 연구 판정과 다음 구체 단계

1. 이 저장 자료를 사용한 새 백테스트·전략 스코어·사전등록 결과는 만들지 않았다. 권리 보류 상태의 자료를 사후에 전략 후보 근거로 승격하지 않는다.
2. KR은 직접 API 사용자 약관의 적용 범위 및 데이터 보관·개인 연구 사용 허용을 확인하고, 이미 저장된 184개 파일의 종목별 범위·출처 기록을 안전한 권리 근거가 마련된 뒤 확인해야 한다. KRX/Naver 자료의 PIT·상폐 가격 누락은 별도로 채워야 한다.
3. US는 Yahoo 자료의 명시적 이용 허가와 상폐 포함 PIT 유니버스/최종 기업행위 가치가 함께 확보되기 전까지 멈춘다. 구성원 파일 1개가 있다는 사실만으로 전 기간 전체 시장을 대표한다고 간주하지 않는다.
4. 사용자의 기존 승인 경계상 계정·API 키 발급, API 호출, 벤더 문의, 유료 구독은 실행하지 않았다. 어떠한 네트워크 요청, 다운로드, 가격 행 접근, 백테스트, 공유 장부 접근·기록도 하지 않았다.
5. 현재 후보 판정은 변하지 않는다: 코인 오더블록 0/2, 한국주식 0/2, 미국주식 0/2. 이번 문서는 데이터 준비상태 조사이며 수익 전략 실험 결과가 아니다.

## 2026-11-28 추가 공식 무료 원천 screen — KRX Research Data Library

- KRX Research Data Library는 연구·공익 목적 시장정보를 무상 제공한다고 설명하지만, 이용자는 특정 대학 교수·석/박사 연구자·대학생·연구기관 소속 연구원 등으로 제한되고 신청 증빙과 사전 절차가 필요하다. 신청 절차에는 데이터 외부 반출 금지 및 KRX 구내 이용 조건이 제시된다. 이는 Coin_Trade 저장소에 데이터를 저장해 반복 로컬 백테스트를 수행하려는 본 연구 방식에 사용할 수 있는 경로가 아니다. [KRX 연구 데이터 라이브러리 소개](https://krxrnd.krx.co.kr/rnd/06/06010000/RND06010000.jsp), [이용 절차](https://krxrnd.krx.co.kr/rnd/06/06020000/RND06020000.jsp), [신청 화면](https://krxrnd.krx.co.kr/rnd/06/06030100/RND06030100S1.jsp)
- KRX 상장폐지 시세 화면의 OHLCV·폐지일·사유 표기와 KIND 상장폐지현황 Excel은 각각 가격 UI와 상폐 메타데이터다. 두 공개 페이지 모두 이번 검토에서 2018/2022 전체 가격 범위, PIT 전체 회원 이력, 최종 회수값, 로컬 대량 보관권을 입증하지 못했다. [KRX 상장폐지 종목 시세](https://data.krx.co.kr/contents/MDC/STAT/issue/MDCSTAT239.jsp), [KIND 상장폐지현황](https://kind.krx.co.kr/investwarn/delcompany.do?method=searchDelCompanyMain)
- FSC 지수시세 API(15094807)는 개별 주식 OHLCV나 상폐 기업 종결값을 제공하는 대체 경로로 확인되지 않았다. 기존 API 권리 변경 공지의 효력일은 2026-12-17이므로, 그 전에는 Type 1 이용권으로 간주하지 않는다. [FSC 지수시세 API](https://www.data.go.kr/data/15094807/openapi.do), [FSC 이용허락 변경 공지](https://www.data.go.kr/bbs/ntc/selectNotice.do?originId=NOTICE_0000000005172)
- 위 경로에는 신청·계정·API key·API 요청·외부 연락·다운로드를 하지 않았다. 한국 주식 후보는 0/2로 유지한다. 다음 무료 공식 확인 시점은 2026-12-17 이후 실제 API 라이선스 변경과 과거 가격 범위를 다시 확인하는 것이다.
