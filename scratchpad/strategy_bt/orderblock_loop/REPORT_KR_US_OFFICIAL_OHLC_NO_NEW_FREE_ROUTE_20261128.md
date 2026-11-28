# KR·US 공식 OHLC 경로 재심사: 새 무료 적격 경로 없음

기준일: 2026-11-28
범위: 기존 보고서·자료 목록과 겹치지 않는 공식 무료 주식/ETF OHLC 경로 1건 이상을 찾고, 권리·범위 게이트를 가격행 접근 전에 심사한다.

## 결론

이번 회차에서 새로 심사한 미국 NYSE Closing Prices / Daily TAQ 경로는 공개 무료 연구 데이터 경로가 아니다. 한국은 새 독립 공식 경로를 찾지 못했다. 따라서 KR·US 모두 적격 데이터 게이트는 닫혀 있다. 가격행 열람·다운로드, API/계정 신청, 장부 접근, 백테스트는 하지 않았다.

## 미국: NYSE Closing Prices 및 Daily TAQ

- NYSE Closing Prices 사양서는 일별 파일에 거래된 증권의 거래량과 Open/High/Low/Last 요약가격을 포함한다고 설명한다. 문서상 NYSE 이력은 2011-11-01부터, NYSE Arca와 NYSE American은 2008-12-01부터 현재까지다.
- 같은 사양서는 과거 파일을 NYSE FTP에서 로그인 후 “entitlements”에 따라 이용한다고 명시한다. 이는 공개 샘플이나 사양 문서가 존재한다는 사실과 과거 전체 가격자료를 무상으로 받을 권리가 있다는 주장을 구분하게 한다. 이 기록만으로는 개인 로컬 장기 보관·가공·반복 백테스트 권한을 확인할 수 없다.
- NYSE Daily TAQ 사양서는 계약·라이선스 절차를 명시한다. NYSE의 historical-data 안내도 TAQ 상품을 거래소 시장데이터 상품으로 소개한다. 따라서 Daily TAQ를 무료 공개 대안으로 세지 않는다.
- 두 상품의 거래소 범위는 NYSE Group 거래소 범위다. 전체 미국 상장 유니버스의 당시 구성(PIT), 상장폐지 종목의 최종 회수액, 기업행위 조정 완전성은 이 자료만으로 입증되지 않는다.
- 판정: 무료·무계정·내부 반복 연구권이 확인되지 않아 가격행이나 파일 목록으로 더 진행하지 않는다. 해당 ETF/주식 합격기준(CAGR ≥20%, MDD ≤30%, Sharpe ≥1, OOS 거래 ≥200 및 기존 비용·강건성 기준)은 변경하지 않는다.

## 한국: 기존 공식 경로 심사와 중복 방지

- 기존 `REPORT_EQUITY_DATA_ACCESS_GATE_20261128.md`와 `REPORT_KR_US_OFFICIAL_DATA_GATE_SCREEN_20261128.md`는 KRX Data Marketplace, KRX/Koscom 이용정책, KRX Open API 및 금융위원회 주식시세 Open API의 권리·접근 제약을 이미 심사했다. 이번 회차는 이 자료를 다시 수집하지 않았다.
- 기존 보고서에서 KRX 화면의 상폐 종목 시세는 일부 필드가 노출된다는 증거일 뿐, 전체 상폐 종목 가격·최종 대가·완전한 PIT 이력 또는 개인 로컬 반복 백테스트 권리를 증명하지 못한다고 판정했다. 데이터 라이브러리는 현장 열람·외부 반출 및 재가공 제한이 보고되어 로컬 입력원으로 쓸 수 없다.
- 이번 새 경로 탐색에서는 위 경로와 독립적이며, 공식 문서로 무상 장기 저장·파생 백테스트 권리와 필요한 PIT/상폐 범위를 함께 입증하는 한국 OHLC 제공처를 발견하지 못했다. 이 문장은 “존재하지 않음”의 증명이 아니라 “이번 검토에서 적격 경로를 찾지 못함”을 뜻한다.
- 판정: 권리·전체 범위가 확인되지 않았으므로 가격행·목록 확인으로 넘어가지 않는다. 기존 한국 전략 합격기준도 변경하지 않는다.

## 고정 게이트와 미확인 항목

- 미국: NYSE Group 가격 파일의 설명·이력 날짜는 확인했으나, 개인 무료 접근권, 로컬 저장·가공권, 전체 미국 PIT 구성, 상폐 최종가치, 완전한 기업행위 반영은 확인하지 않았다.
- 한국: 기존 공식 경로는 앞선 보고서의 판정을 재사용했다. 새로 적격성을 입증한 무료 공식 OHLC 원천은 없다. 전체 PIT 유니버스, 상폐 최종 대가와 개인 반복 연구권은 여전히 미확인이다.
- 양 시장 모두 원자료 기간·범위가 검증되지 않았으므로 전략 사전등록이나 백테스트를 시작하지 않았다. 성과 수치는 생성하지 않았다.

## 확인 기록

- NYSE 공식 `Closing Prices Client Specification v1.2`: https://www.nyse.com/publicdocs/nyse/data/TAQ_Closing_Prices_Client_Spec_v1.2.pdf
- NYSE 공식 `Daily TAQ Client Specifications v4.2`: https://www.nyse.com/publicdocs/nyse/data/Daily_TAQ_Client_Spec_v4.2.pdf
- NYSE 공식 historical-data 상품 안내: https://www.nyse.com/market-data/historical
- 한국의 기존 공식 경로 근거: `REPORT_EQUITY_DATA_ACCESS_GATE_20261128.md`, `REPORT_KR_US_OFFICIAL_DATA_GATE_SCREEN_20261128.md`.
- 조회한 것은 공식 문서/페이지 설명이다. 파일·가격행·API·계정·유료 접근·공유 장부·전략 실행에는 접근하지 않았다.
