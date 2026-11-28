# Binance UM·국장·미장 연구 게이트 회차 — 2026-11-28

## 판정

이번 회차에서 성과 실험에 적격한 새 데이터 경로는 확인되지 않았다. Binance USDⓈ-M 로컬 월별 봉 자료는 2022–2026 cutoff 탐색의 후보 입력이지만, 공식 원본과의 무결성·변환 계보가 미검증이라 실험을 시작하지 않았다. Binance USDⓈ-M 2018 파일은 0/35 심볼이며 2022 전기간 월별 파일명도 23/35뿐이므로 G 게이트는 닫혀 있다. 국장·미장도 각각 0/2 후보 상태다.

## Binance USDⓈ-M 입력 점검

기준 자료는 `REPORT_UM_LOCAL_FILE_COVERAGE_METADATA_20261127.md`, `REPORT_BINANCE_VISION_PERSONAL_RESEARCH_TERMS_20261128.md`, `REPORT_R49_OFFICIAL_PROVENANCE_RECHECK_20261128.md` 및 `trading_data/external/crypto/MANIFEST.csv` 메타데이터다.

- Binance Vision 공개 약관 검토는 개인 비생산 과거 백테스트를 허용 범위로 판정했다. 상업·실거래 주문 실행 목적은 포함되지 않는다.
- UM 1분 봉 로컬 파일은 35개 심볼, 2,295개 월 파일명이다. 기존 점검에서 파일 바이트 크기·SHA-256은 저장소 내부 manifest와 2,295/2,295 일치했고 Parquet footer 행 수도 2,295/2,295 일치했다. 이는 로컬 manifest와 현재 파일의 내부 일치만 입증한다.
- 2018 월 파일이 하나라도 있는 UM 심볼은 0/35다. 2022년 12개월 파일명이 모두 있는 심볼은 23/35다. 이 수치는 해당 파일명 범위의 메타데이터이며 내부 시각 연속성이나 실제 유효 거래 봉 수를 입증하지 않는다.
- 기존 UM 보고서가 기록한 source URL은 공식 `data.binance.vision` 호스트를 가리키지만, 공식 `.CHECKSUM` sidecar 값은 대사되지 않았다. 일별 자료에서 로컬 월별 Parquet으로 변환한 원본별 hash-to-output lineage도 확인되지 않았다. 따라서 현재 파일이 공식 archive에서 같은 내용으로 변환됐다는 외부 provenance는 미검증이다.
- Binance 공식 public-data README는 archive의 일별·월별 배포와 ZIP별 `.CHECKSUM` sidecar 검증 절차를 안내한다. 이는 검증 방법의 공식 문서화만 입증하며, cutoff 대상 UM object의 실제 존재나 checksum 값은 증명하지 않는다. [Binance 공식 public-data README](https://github.com/binance/binance-public-data)
- R49의 별도 bookDepth 자료도 로컬 82/82 해시는 내부 manifest와 일치했지만 공식 checksum과 결정적 변환 계보는 확인되지 않았다. 더구나 2개 심볼·2023년 이후의 aggregate depth 자료이므로 UM 다중 심볼 가격전략을 대신할 수 없다.
- 2026-06-01 이후 파일이 저장소에 존재한다. cutoff 안전성을 보장하는 입력 경계 테스트와 파일 내용 연속성은 이번 회차에서 읽거나 재검증하지 않았다. 공식 provenance gate가 닫힌 상태에서 데이터 행을 확인하거나 재실험하는 것은 진행하지 않았다.

### Binance 결정 및 해제 조건

현 단계에서는 기존 2022–2026 전략 러너를 이용한 새 one-shot 테스트도 보류한다. 사용권은 확인됐으나 원본 계보와 cutoff 적용의 독립 증명이 부족하다. 다음 단계는 공식 공개 archive의 기존 접근 허용 범위에서 고정 cutoff 전 파일별 공식 checksum/원본 manifest를 대조하고, 파생 Parquet의 변환 계보를 증명하는 것이다. 공식 자료를 이용한 검증을 시작하기 전에 기존 규칙에 따른 접근 경계와 내부 경로가 고정되어야 한다. 이를 통과한 뒤에만 데이터 심볼 수·기간 경계·봉 연속성·cutoff 가드를 메타데이터/합성 입력으로 검증하고, 별도 mechanism 가설을 preregister할 수 있다.

G 기준 완화는 없다. 2018 UM 시계열 부재와 고정 코호트 요건 미달 때문에 이 경로는 현재 G 후보가 될 수 없다. cutoff 후 데이터는 최종 동결 절차 전에는 분석 입력으로 사용하지 않는다.

## 국장 게이트

KR 검토는 기존 `REPORT_EQUITY_DATA_ACCESS_GATE_20261128.md`, `REPORT_KRX_OPENAPI_EQUITY_ETF_SCOPE_RECHECK_20261128.md`, `REPORT_KRX_DELISTED_PRICE_ROUTE_20261124.md`의 2026-11-28 갱신 내용을 재사용했다. KRX는 일별 주식·ETF API의 안내상 2010-01-04 시작일과 일부 상장폐지 시세 화면을 제공한다. 그러나 전체 PIT 종목 이력, 상폐 후 최종 회수대가, 연속성, 개인 연구용 장기 저장·가공 권리가 입증되지 않았다. API 계정·키 생성이나 사용권 계약은 하지 않았다. KR 후보 0/2, 백테스트 없음.

## 미장 게이트

US 검토는 기존 `REPORT_EQUITY_DATA_ACCESS_GATE_20261128.md`, `REPORT_US_OPEN_SAMPLE_AND_PAID_ARCHIVE_GATE_20261128.md`, `REPORT_US_PIT_ALTERNATE_REPOSITORIES_20261127.md`를 대조했다. Nasdaq 과거 시세 페이지는 종목별 최대 10년 일별 가격·거래량을 안내하지만 장기 보관·반복 연구권과 기업행위 완전성은 미확인이다. SEC Form 25-NSE는 상장폐지 공지이지 상폐 후 회수액이나 OHLCV가 아니다. CRSP는 비활성 종목과 상폐 정보를 포함하는 유료 경로이며 이번 승인 범위에 없다. 무료 가격, PIT 유니버스, 최종 회수액, 장기 연구권을 동시에 충족하는 경로는 확인되지 않았다. US 후보 0/2, 백테스트 없음.

## 이번 회차 실행 및 경계

- Binance UM: 기존 metadata-only 보고서에서 확인된 집계만 대조했다. 새로운 가격·펀딩 행 읽기, 다운로드, API 요청, 실험·장부 접근은 하지 않았다.
- KR/US: 기존 보고서와 위임 read-only 심사 결과만 통합했다. 계정·API·구매·외부 문의, 가격 데이터 접근은 없었다.
- 새 preregistration, 코드, synthetic test, 백테스트: 작성·실행하지 않았다. 입력 출처·cutoff gate가 열리지 않아 전략 결과를 만들 근거가 없다.
- 데이터·캐시·임시 파일 경로는 생성하지 않았다. 공유 `TRAIN_TRIALS.csv`는 열지 않았다. commit/push 없음.

## 다음 구체 작업

1. UM 2022–2026 cutoff 전 자료의 공식 checksum과 원본-파생 변환 계보를 적법한 기존 공개 접근 경로에서 확인한다. 네트워크나 공식 checksum을 사용할 수 없으면 미검증으로 남긴다.
2. provenance가 입증되면 가격행을 보기 전에 cutoff 경계와 연속성 검사를 별도로 설계한다. 2018 및 G 고정 코호트 부족은 별도 미통과로 유지한다.
3. KR/US는 기존 무료 경로의 중복 재조사를 피하고, PIT·상폐 최종대가·장기 내부 연구권을 한꺼번에 입증할 새로운 공식 자료가 확인될 때만 prereg와 평가를 진행한다.
