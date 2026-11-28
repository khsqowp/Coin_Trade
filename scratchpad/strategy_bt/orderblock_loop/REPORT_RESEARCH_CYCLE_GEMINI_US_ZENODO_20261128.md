# 연구 회차 — Gemini 개인 데이터 권리와 KR/US 공개자료 잔여 탐색 (2026-11-28)

## 가설 및 사전 고정 적격성 기준

**가설:** Gemini의 무료 공개 시장자료가 개인 연구용 저장·분석 권리를 제공하며, 2018·2022 고정 코호트와 역사 주문장/분봉을 지원해 크립토 주문블록의 새 검증 경로가 될 수 있다.

전략 데이터 적격성은 기존 프로젝트 기준을 유지했다: 고정 시장·코호트·분모, 2018과 2022의 필요한 기간, 실제 역사적 체결/호가 범위, 개인 연구·저장·가공 권리, PIT·상폐 포함성. 이 회차는 문서 기반 출처 탐색이며 전략 파라미터 사전등록이나 실험 실행을 승인하지 않는다. KR/US는 같은 적격성 기준으로 새로운 공식·공개 경로만 확인했다. 고정 코호트나 25/29 문턱을 변경하지 않는다.

## 탐색 결과와 판정

### 크립토 — Gemini

- Gemini의 2025 Market Data Agreement는 허용 사용을 개인/내부 목적과 가격·시장 분석으로 정의하고 자료 수신·다운로드·저장·복사를 허용한다. 동시에 허용 범위는 제한·철회 가능하고, 자료를 금융상품·금융계약 개발, 벤치마크 생성, 재배포 등에 쓰는 것을 금지한다. 시장자료 fee schedule을 받아들이도록 되어 있지만 이번 공개 페이지에서 요금표를 확인하지 못했다. 따라서 개인 전략 연구에 대한 권리는 유망한 문언이지만 이 프로젝트의 전체 용도·비용 조건은 확정하지 않았다. [Gemini Market Data Agreement](https://www.gemini.com/legal/market-data-agreement)
- 공식 REST 문서는 공개 candle endpoint의 심볼·시간 프레임만 설명하고 시작/종료 날짜나 페이지 이동 방법을 문서화하지 않는다. 공개 trade endpoint는 문서상 기본 7일 제한 및 timestamp 조회 90일 제한이 적혀 있다. 이는 2018·2022 전체기간 데이터를 제공한다는 증거가 아니다. [Gemini REST Market Data](https://developer.gemini.com/rest/market-data)
- 더 결정적으로 공식 문서에는 과거 order book archive 경로가 확인되지 않았다. 현재/실시간 호가 자료 문서와 OHLC candle endpoint는 역사 L2 스냅샷·증분 호가 이력을 입증하지 않는다. CMC 고정 29개 자산의 PIT pair coverage도 확인되지 않았다.
- **결과:** 권리 문언만으로 출처 게이트를 열 수 없다. 기간·고정 코호트·역사 L2·요금은 미입증이므로 Gemini 자료 요청, API 호출, 다운로드, 전략 테스트를 하지 않았다. 가설은 데이터 적격성에서 실패/미확정이다.

### 한국 주식 — 추가 공식/공개 경로

- Koscom OpenAPI는 과거 시세를 제공하지만 sandbox 자료도 가공·축적하려면 별도 시세 라이선스 계약이 필요하다고 명시한다. 무료 개인 로컬 반복 백테스트 경로가 아니다. [Koscom market data API terms](https://koscom.gitbook.io/open-api/api/marketv3)
- SeoulMarkets는 데이터 컴파일 상품을 판매하며 일부 무료 API 항목은 full daily single-stock OHLCV, PIT 회원 이력, 상폐 최종 대가 패널이 아니다. [SeoulMarkets data catalog](https://seoulmarkets.com/data), [API scope](https://seoulmarkets.com/api), [terms](https://seoulmarkets.com/terms)
- 기존 무료 KRX/FSC 및 한국 자료는 2018·2022 일별 OHLCV, PIT, 상폐 후 최종 회수값, 개인 로컬 가공권을 함께 증명하지 못한다. 신규 적격 경로는 0개다. [Korea equity source sweep](REPORT_NEW_PUBLIC_SOURCE_SWEEP_20261128.md)

### 미국 주식 — Zenodo 20종목 일봉

- Zenodo 공개 묶음은 20개 S&P 500 종목과 VIX의 일별 OHLCV를 1982년부터 2025년 3월까지 제공한다고 설명하고 curatorial contribution에 CC BY 4.0을 표시한다. 저자 설명상 가격은 Yahoo Finance/yfinance에서 모았다. CC BY 표기가 원천 Yahoo 가격자료의 재사용권까지 해결한다고 단정할 수 없다. [Zenodo record](https://zenodo.org/records/20192822)
- 20개 고정 종목은 전체 S&P 500 시점별 구성 명부가 아니며, 상폐 종목과 상폐 최종 회수값도 확인되지 않았다. 생존자 편향을 막는 PIT 전체시장 전략 입력이 아니므로 후보 전략 검증에는 부적격이다.
- Nasdaq Daily List는 상장·상폐·심볼 변경 이벤트 자료의 별도 상품이고, 무료 일별 OHLCV와 상폐 정산가격 패널을 제공한다는 증거는 없다. [Nasdaq Daily List product description](https://www.govinfo.gov/content/pkg/FR-2024-07-01/pdf/2024-14377.pdf)
- **결과:** 20종목 묶음은 특정 연구 재현용 후보일 뿐 전체 미국 주식 게이트를 열지 못한다. 파일을 내려받거나 사용하지 않았다.

## 실제 테스트·수치·실패 원인

- 전략 백테스트, 데이터행 검사, 가격 다운로드, API 요청, 계정/키 사용, 구매, 대외 연락, 공유 장부 열람/기록은 모두 **0회**다. 2026-06-01 이후 가격은 열지 않았다.
- Binance·Gate 선행 현물 메타데이터 대사는 22/29 source-key coverage로 25/29 기준보다 3개 부족했다. Binance 개인 비상업 백테스트 권한 근거는 확인됐지만 이는 22/29 범위 문제를 해결하지 않는다. Gate 로컬 보관·반복 가공 권리는 미해결이다. [22/29 source union](REPORT_SPOT_BINANCE_ALTQUOTE_GATE_UNION_METADATA_20261128.md)
- Binance·Gate 22개 자산에 기존 Kraken 2018/2022 monthly-timestamp 완전 자산 9개를 집합으로 더해도 이론상 상한은 23/29다(추가되는 것은 USDT 1개). 다만 Gate는 권리 미승인이고, 자산별 venue/quote 및 같은 해 연속성도 별도 증명이 필요하다. 이 상한은 새 시험 결과가 아니라 기존 보고서의 고정 집합을 이용한 산술이다. Kraken에서 남은 6개가 모두 채워진다고 가정해도 25/29에 못 미친다.
- 세 시장의 후보 판정은 변동 없음: 코인 오더블록 0/2, 한국주식 0/2, 미국주식 0/2. 이는 전략 성과 실패가 아니라 이 회차에서 사용할 데이터가 적격성 기준을 통과하지 못했다는 뜻이다.

## 다음 신규 가설

다음 탐색은 **기존 로컬 Kraken 원자료와 공식 이용조건만으로 개인 비상업 로컬 연구·보관이 허용되는지**를 먼저 판정하고, Binance·Kraken만으로 고정 29개 자산 source 상한을 계산한다. 기존 자료·분모·연도만 사용하고 API나 외부 요청은 하지 않는다. 예상 상한이 25 미만이거나 권리가 불명확하면 즉시 그 조합을 종료하고, 다음 미조사 공식 공개 원천만 찾아 별도 출처·권리·코호트 screen으로 기록한다. 코인 출처 적격성이 열리기 전에는 전략 사전등록/실험을 시작하지 않는다.
