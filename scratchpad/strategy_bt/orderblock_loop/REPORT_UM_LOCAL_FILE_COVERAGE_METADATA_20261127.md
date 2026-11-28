# Binance USD-M 로컬 월별 파일 커버리지 메타데이터 — 2026-11-27

## 확인 범위

R44 러너는 R29 데이터 로더를 통해 `TRADING_DATA_DIR/external/crypto/binance/um_klines_1m`를 입력으로 사용한다. 이번 점검은 해당 디렉터리의 심볼 폴더·월별 파일명만 열거했다. Parquet 내용, 가격행, funding 행, 장부를 읽지 않았다. symlink 디렉터리는 따라가지 않았다.

## 관측

- 월별 Kline 파일이 있는 심볼 디렉터리: 35개, 전체 월 파일명 2,295개. 심볼 폴더 아래 하위 디렉터리에 숨겨진 월 파일은 없었다.
- 상위 `trading_data/external/crypto/MANIFEST.csv`는 해당 2,295개 파일 각각에 대해 path, rows, bytes, SHA-256, `source_url`, `date_range`, 원본 ZIP 크기를 기록하고 source host는 모두 `data.binance.vision`이었다.
- 2,295개 파일을 저장소 내부 manifest의 size·SHA-256과 실제 파일 바이트로 대조했다: missing 0, unsafe/symlink path 0, size mismatch 0, SHA-256 mismatch 0. 총 4,331,856,024 bytes를 읽어 hash했다.
- Parquet footer metadata로 2,295개 파일의 row count를 manifest와 대조했다: mismatch 0, unreadable 0. 가격·거래 행을 출력하거나 열 단위로 읽지 않았다.
- 2018년 월 파일이 하나라도 있는 심볼: 0/35. 2018년 12개월 파일이 모두 있는 심볼: 0/35.
- 2022년에 월 파일이 하나라도 있는 심볼: 26/35. 2022년 1–12월 파일명이 모두 있는 심볼: 23/35.
- 가장 늦은 파일 월: 2026-11. 이는 원본 저장소에 동결 cutoff 이후 월 파일도 존재한다는 뜻이며, R44의 2026-06-01 cutoff 적용이 실제 입력 데이터에서 지켜지는지는 별도로 확인해야 한다.
- 이 집계는 월 파일명의 존재만 본 것이다. 각 파일이 비어 있지 않은지, 내부 candle 범위·연속성·거래소 체크섬·원본 출처를 검증하지 않았다.
- Binance UM data subtree에서 이름에 `manifest`, `CHECKSUM`, `catalog`, `provenance`, `README`가 포함된 파일을 대상으로 한 경로 전용 탐색에서는 일치 파일이 0개였다. 이 제한된 filename scan만으로 메타데이터가 다른 이름으로 없다고 단정하지 않는다.

## 연구상 의미

- 2018 bearish regime 입력이 없는 현재 Binance USD-M 로컬 월별 Kline 경로는 2018 상대벤치마크 조건을 만족한다고 볼 수 없다. 2022 또한 전체 35개 심볼 중 23개만 12개월 파일명이 있고, 이 역시 파일 내용 완전성을 증명하지 않는다.
- 2018 시계열이 필요하면 Binance Spot 등 다른 시장 자료를 USD-M 전략 가격에 섞지 말고, 별도 benchmark/전략 간 측정 방식의 사전등록과 자산 동일성 기준을 먼저 정해야 한다. spot proxy를 무기한계약 실제 체결 성과로 취급하지 않는다.
- Binance Vision의 공식 개인 비상업 연구 허용 약관은 [시장 데이터 권리·경로 감사 보고서](REPORT_MARKET_DATA_RIGHTS_AND_ROUTE_AUDIT_20261127.md)에 기록했다. 개별 원본 URL과 로컬 SHA는 내부 manifest에 있고 실제 로컬 파일과 일치한다. 다만 공식 upstream `.CHECKSUM`을 받아 대조하지 못했으므로 Binance가 배포한 원본과의 독립 일치 확인은 미완료다.
- 현행 연구 후보 0/6. 이 점검은 전략 수익이나 통계적 유의성 시험이 아니다.

## 다음 검증

1. 고정 코호트 대상 원본 URL·`.CHECKSUM`·로컬 파일 hash를 metadata manifest로 대사한다. 파일 내용 검증은 별도 허용 범위와 사전등록 하에서 진행한다.
2. cutoff 이전으로 입력이 실제 필터링되는지 synthetic future-mutation 및 source-boundary 검증을 통과시킨다.
3. 2018 benchmark 요구를 만족할 수 있는 일관된 거래·벤치마크 정의를 먼저 고정하고, 추가 사전등록 없이 spot/futures 또는 venue 간 시계열을 혼합하지 않는다.
4. 실험 runner는 shared ledger 행 수·중복·동시 writer 사전검사가 통과하기 전 실행하지 않는다.

테스트·백테스트·데이터 다운로드·ledger 쓰기는 실행하지 않았다.
