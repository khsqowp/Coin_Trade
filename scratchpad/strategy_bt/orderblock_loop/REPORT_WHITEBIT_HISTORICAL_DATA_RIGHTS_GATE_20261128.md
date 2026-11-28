# WhiteBIT 공식 역사자료 권리 게이트 — 2026-11-28

## 판정

**데이터 게이트 미통과, fixed-29 coverage 미측정.** WhiteBIT의 공식 도움말은 월별 캔들 히스토리 ZIP 아카이브를 안내하지만, 다운로드 화면은 로그인 상태를 요구한다. 개인의 비상업 백테스트를 위한 장기 로컬 저장·가공 권한이 약관상 명확히 확인되지 않았고, 캔들 데이터(K-lines)를 포함한 일부 시장자료 종류는 사전 서면 동의를 요구한다고 안내한다. 권리와 접근 조건이 확인되지 않아 2018/2022 고정 29자산 object listing은 시도하지 않았다.

## 근거와 범위

- WhiteBIT 공식 Historical Market Data 안내는 캔들 자료를 수집 시작 시점부터 전일까지 제공하며, 1분·1시간·1일 간격과 일별·월별 묶음을 선택해 ZIP으로 받는 흐름을 설명한다. 페이지는 이용자가 로그인되어 있어야 한다고 명시한다.
- 같은 안내는 데이터의 상업적 사용을 금지하고, deals, book ticker, K-lines, order book updates를 포함한 지정 자료는 사전 서면 동의가 있어야 제공된다고 적는다. 해당 페이지가 WhiteBIT User Agreement를 준수한다고 밝히지만, 개인의 반복적 로컬 저장·가공·백테스트 권한을 명시적으로 보장하는 예외는 확인하지 못했다.
- 공식 API 문서는 공개 시장 데이터 API를 설명하지만, 이 검토에서는 API를 호출하거나 가격·체결 행을 조회하지 않았다. API 설명은 월별 아카이브 권리나 전체 기간의 고정 코호트 커버리지를 증명하지 않는다.
- 2018년 및 2022년 월별 파일 키, checksum, 심볼 매핑, 연속성은 전부 미측정이다. 따라서 기존 단일 venue 기준인 29개 중 최소 25개, 각 연도 12/12개월 조건은 통과로 셀 수 없다.

## 실행·결과

- 공식 문서만 읽기 전용으로 검토했다.
- 계정 생성·로그인, API 호출, 파일/가격 데이터 다운로드, checksum/object listing, 공유 장부 조회, 백테스트를 하지 않았다.
- fixed-29 적격 자산 수: **미측정**. 2018 월별 coverage: **미측정**. 2022 월별 coverage: **미측정**.
- 판정: **중단**. 권리와 접근 조건이 먼저 명확해지기 전에는 공개 목록 조회도 진행하지 않는다.

## 공식 출처

- [WhiteBIT Historical Market Data](https://help.whitebit.com/hc/en-gb/articles/21922302527773-Historical-Market-Data)
- [WhiteBIT User Agreement](https://whitebit.com/terms)
- [WhiteBIT API documentation](https://docs.whitebit.com)
