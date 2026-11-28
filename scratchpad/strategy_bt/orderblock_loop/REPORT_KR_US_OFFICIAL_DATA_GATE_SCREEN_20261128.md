# 한국·미국 주식 공식 무료 데이터 경로 게이트 재검토

확인일: 2026-11-28 (Asia/Seoul)
범위: 공식 KIND·KRX·금융위원회 Data.go.kr·Nasdaq 문서와 약관만 read-only 검토. API, 다운로드, 계정/키, 외부 문의, 가격행/장부 열람은 하지 않았다.

## 결론

한국과 미국 모두 2018·2022 PIT 전체종목 이력, 상장폐지 OHLCV·최종 회수액, 개인 로컬 백테스트 권리를 한꺼번에 입증하는 무상 공식 입력 경로가 확인되지 않았다. 현재 주식 전략 후보는 KR 0/2, US 0/2다.

## 한국주식

- KIND의 공식 상장폐지 현황 화면은 시장·회사·기간 필터와 Excel 내보내기 기능을 안내한다. 이번 확인은 필터·내보내기 UI만 읽었고 검색이나 다운로드를 하지 않았다. 화면만으로는 OHLCV 가격 이력, 상폐 이후 최종 회수액 또는 전체 기간의 항목·완전성을 입증하지 않는다.
- KRX Open API 수신방법은 개인이 단순 참고 외 목적으로 시세정보를 이용하려면 별도 계약이 필요하다고 안내한다. KRX 데이터 분배 서비스는 별도의 상품·계약 체계다. 기록된 API 자료 경로는 인증키도 요구하므로 계정·키/API 호출 없이 사용할 수 없다.
- 금융위원회 Data.go.kr 주식시세 API는 무료로 표시되지만 현재 공공누리 제4유형(출처표시·비영리·변경금지) 및 제3자 권리 포함으로 표시된다. 항목 설명은 상장 주식 시세이며, 상폐 가격·최종 청산/합병 회수액·PIT 전체 종목이력을 보장하지 않는다. API 호출은 인증키가 필요하다.
- 공공데이터 이용허락 변경 예정은 확인일 이후 2026-12-17 시행으로 기록돼 있다. 시행 뒤에도 원천 KRX 권리, 저장·가공·반복 백테스트, 상폐 이후 가격·회수액 및 PIT 완전성은 별도 확인이 필요하다.

**판정:** KIND는 폐지 사건 날짜를 구성하는 보조 lead지만 가격 input이 아니다. API/파일 저장·가공 권리 및 전 종목·상폐 가격을 충족하지 못하므로 데이터 gate를 닫는다.

## 미국주식

- Nasdaq.com Historical Data는 종목별 최대 10년 일별 가격·거래량을 설명한다. 이 화면은 PIT 지수 편입종목, 장기 상폐종목 유지, 최종 상장폐지 대가를 입증하지 않는다.
- Nasdaq Legal은 웹 페이지를 수동·자동으로 캡처하는 행위를 제한하고, §11에서 자료를 후속 사용을 위해 저장하거나 복사·가공하려면 사전 서면 동의가 필요하다고 적는다. 무료 열람은 로컬 백테스트용 보관 허가가 아니다.
- Nasdaq Data Link의 Sharadar SEP는 1998년 이후 활성·상폐 종목 이력과 사건 필드를 설명하지만 Premium 유료 데이터셋이다. 비용 금지에 따라 제외한다.
- WIKI/PRICES는 오래된 공개 자료이지만 2018년에 갱신이 종료되어 2022 검증을 포함하지 못한다. 전체 PIT membership·상폐 회수액도 입증하지 않는다.
- Nasdaq US Equity Tick History 등 넓은 공식 이력은 판매/라이선스 기반이다. SEC delisting 자료는 사건기록이지 가격·최종 회수액 파일이 아니다.

**판정:** 무료 Nasdaq.com 가격화면은 장기 로컬 저장·가공 권한이 없고 PIT·상폐 범위도 부족하다. 미국 데이터 gate를 닫는다.

## 다음에 허용되는 확인

기존 데이터 위치와 공식 자료 목록에서 무상·키 없는 경로를 추가로 찾되, 이용권의 로컬 저장·변경·반복 백테스트 권한, PIT 구성원, 상폐 가격·대가의 네 조건을 함께 확인한다. 유료 상품, API 키 신청/호출, 업체 문의, 서비스 접근 제한 우회는 하지 않는다. 불충족 자료로 전략 성과를 시험하지 않는다.

## 출처

- [KIND 상장폐지 현황](https://kind.krx.co.kr/investwarn/delcompany.do?method=searchDelCompanyMain)
- [KRX 데이터 수신방법](https://openapi.krx.co.kr/contents/OPP/DATA/OPPDATA003.jsp) 및 [데이터 분배상품](https://openapi.krx.co.kr/contents/OPP/DATA/OPPDATA002.jsp)
- [금융위원회 주식시세정보](https://www.data.go.kr/data/15094808/openapi.do)
- [Nasdaq Historical Data](https://www.nasdaq.com/market-activity/quotes/historical) 및 [Nasdaq Legal](https://www.nasdaq.com/legal)
- [Nasdaq Data Link Sharadar SEP](https://data.nasdaq.com/databases/SEP/documentation?anchor=sample-data) 및 [WIKI/PRICES](https://data.nasdaq.com/databases/WIKIP)

## 검증 기록

- 공식 페이지·약관을 브라우저로 열어 설명·허가문구를 확인했다.
- API 요청·키·계정·다운로드·외부 문의·가격 데이터·장부 행·백테스트: 수행하지 않았다.
- 결과 문서는 `/Users/user/CODE/Coin_Trade/` 안에만 저장한다.

## KRX 데이터 라이브러리 추가 경로 판정 — 2026-11-28

- KRX 증권·파생상품 연구센터 데이터 라이브러리는 신청자가 자료를 요청해 열람할 수 있는 별도 경로를 안내한다. 다만 이용 절차는 KRX 부산 본사 내 지정 데이터 라이브러리 PC에서 연구하도록 하고, 제공 자료의 외부반출을 금지한다. 연구센터 안내는 데이터 재가공도 불가하다고 명시한다. [이용 절차](https://krxrnd.krx.co.kr/rnd/06/06020000/RND06020000.jsp), [데이터 라이브러리 이용 신청](https://krxrnd.krx.co.kr/rnd/06/06030100/RND06030100S1.jsp)
- 따라서 이는 기관 현장 연구용 열람 가능성이지, 이 프로젝트의 로컬 재현 가능한 백테스트 입력원이 아니다. 계정·신청·방문은 진행하지 않았고 자료 범위·상폐 포함·PIT 완전성도 확인하지 않았다. 국장 데이터 게이트는 계속 닫힌 상태다.
- 이 추가 확인은 공식 안내 페이지의 이용 절차·반출·재가공 조건만 검토했다. 데이터 행, 장부, API·다운로드·전략 실행에는 접근하지 않았다.
