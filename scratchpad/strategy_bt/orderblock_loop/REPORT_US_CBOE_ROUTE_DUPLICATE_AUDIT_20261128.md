# Cboe 미국 일별 주식 데이터 경로 중복 대사

확인일: 2026-11-28
판정 범위: 공식 제품 설명·라이선스·상장/기업행동 사양의 메타데이터만 검토. 데이터 구매·계정·API·다운로드·가격행 접근은 하지 않았다.

## 결론

이번 Cboe 경로는 새 후보가 아니다. `REPORT_CYCLE_ETF_PUBLIC_SOURCE_CRYPTO_PIVOT_20261128.md`가 이미 Cboe Equity & ETF Quotes를 2010년 이후 1분~EOD OHLCV의 구매형 자료로 심사해 무상 데이터 경로가 아니라고 판정했다. 따라서 동일 상품을 다시 조사해 신규 성과나 데이터 적격 경로로 세지 않는다.

이번 중복 대사에서 공식 문서를 추가 대조한 결과도 현재 데이터 게이트를 열지 않는다.

## 공식 문서에서 추가 확인한 범위

- Cboe Equity EOD Summary 제품 설명은 일별 Open, High, Low, Close, 거래량, VWAP 필드를 명시하고, 범위를 미국 전국 거래소의 주상장 주식·ETF로 적는다. OTC는 제외된다. 페이지는 과거 자료가 2010년 1월부터 현재까지라고 표시하며, 특정 날짜·심볼은 자료가 없을 수 있다고 알린다. 이는 명목 제품 기간과 필드 설명이지, 고정 PIT 코호트의 종목별 완전성 증명은 아니다. [Cboe Equity EOD Summary](https://datashop.cboe.com/equity-eod-summary)
- Cboe DataShop 기본 라이선스는 주문에 따른 수수료 납부와 계약 수락을 전제로 한다. 표준 계약은 별도 서면 허가 없이는 데이터로 지수·지표·벤치마크·투자전략을 만들지 못하게 한다. 그러므로 명시적 로컬 내부 사용 문구만으로 이 프로젝트의 전략 생성·백테스트 권리가 성립한다고 판정할 수 없다. [Cboe DataShop License Agreement](https://datashop.cboe.com/documents/Cboe_LiveVol_DataShop_License_Agreement.pdf), [Cboe DataShop historical-data policies](https://datashop.cboe.com/documents/DataShop_Policies_for_Historical_Data_Services.pdf)
- Cboe의 일별 상장·분배·기업행동 보고서는 BZX 거래소에 상장된 이슈에 한정된다. 상장/상폐와 일부 기업행동 기록을 보조할 수 있으나 전체 Nasdaq·NYSE·Cboe 등 미국 PIT 회원권은 아니다. 문서는 분배·배당·분할 등을 다루지만, 상폐 후 합병·파산 청구에 대한 최종 주주 회수대가를 보장한다고 적지 않는다. [Cboe BZX listings and corporate-actions specification](https://www.cboe.com/document/tech-spec/document/technical-specifications/cboe-bzx-exchange-u.s.-listing-corporate-actions-specification)
- Cboe는 공개 FTP에서 BZX 일별 보고서를 제공한다고 기술하지만, 2024년 공지는 공개본에서 제3자 라이선스 자료를 제거했다고 명시한다. 공개 배포 사실은 시장 전체의 PIT 완전성이나 투자전략 연구권을 부여하지 않는다. [Cboe BZX daily reports](https://www.cboe.com/us/equities/listings/list_on_cboe/document_library/), [Cboe 2024 release note](https://cdn.cboe.com/resources/release_notes/2024/Updates-to-Cboe-BZX-Equities-Daily-Corporate-Action-Daily-Distribution-and-Daily-Listed-Securities-Reports.pdf)

## 고정 게이트 판정

| 요구 항목 | 공식 문서 증거 | 결과 |
|---|---|---|
| 일별 OHLCV | EOD 제품 필드 및 2010년부터의 명목 기간 설명 | 형식은 확인. 개별 날짜·심볼의 실제 존재 여부는 확인 안 됨 |
| PIT 전체 시장 회원권 | BZX 목록·기업행동 자료는 BZX 상장 이슈에 한정; EOD 제품은 전체 역사별 PIT 파일 완전성을 보장한다고 설명하지 않음 | 미충족 |
| 상폐 후 최종 회수대가 | 상폐 이벤트/사유와 분배 자료 설명은 있으나 합병·청산·파산 후 실제 최종 지급액 완전성은 없음 | 미충족 |
| 개인 로컬 연구권 | 주문·계약 기반. 표준 계약은 별도 서면 허가 없이 투자전략 생성 금지 | 사용권 승인 불가 |
| 2018/2022 고정 코호트 coverage | 제품 시작일은 2010년으로 명시하지만 고정 코호트 파일 존재·연속성은 열거되지 않음 | 확인 안 됨 |

## 최종 처리

Cboe EOD는 필요한 가격 필드와 명목 기간을 갖춘 상업 제품이다. 그러나 PIT·최종 상폐대가 요건을 입증하지 않고, 표준 라이선스는 별도 허가 없는 전략 생성을 제한한다. 앞선 Cboe 경로의 무상 부적격 판정을 반복 확인했으며, 미국 데이터 게이트는 닫힌 상태다. 이 경로는 새 데이터 후보나 전략 성과로 세지 않는다. 가격행, FTP 파일, 제품 샘플, 계정, 주문, 결제, 장부에는 접근하지 않았다.
