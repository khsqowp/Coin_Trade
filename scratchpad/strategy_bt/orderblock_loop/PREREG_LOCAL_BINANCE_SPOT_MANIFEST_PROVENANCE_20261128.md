# 사전등록 — 로컬 Binance 현물 파일 provenance 메타데이터 대조

등록일: 2026-11-28
작업 유형: 저장소 내부 manifest 메타데이터 감사. 가격 행, 외부 네트워크, 장부, 백테스트를 사용하지 않는다.

## 고정 범위

- 입력 파일은 `trading_data/external/crypto/MANIFEST.csv` 하나다.
- manifest `path` 값 기준 대상은 `binance/spot_klines_1m/` 아래 항목뿐이다. 실제 저장 루트는 `trading_data/external/crypto/`이며, manifest 경로는 이 루트에 상대적이다.
- 코호트 식별은 `PREREG_BINANCE_SPOT_CMC201801_TOP30_BASEBTC_1H_OBJECT_MATRIX_20261127.md`의 고정 BTC quote 후보 29개와 BTC benchmark를 그대로 따른다. 분모·심볼·주기·연도를 변경하지 않는다.
- 조회할 manifest 열은 `path`, `rows`, `bytes`, `sha256`, `source_url`, `date_range`, `src_zip_bytes`로 제한한다. parquet, ZIP, CSV 가격 파일은 열지 않는다.

## 판정 기준

- 파일별 manifest 출처 표기는 `source_url`이 공식 Binance Vision URL인지, `bytes > 0`인지, SHA-256 값이 64자리 hex인지로 기록한다. 이는 manifest의 주장만 확인하며 실제 파일 내용·공식 checksum 일치·다운로드 시각을 증명하지 않는다.
- 파일별 2018 또는 2022 커버리지는 경로/날짜 범위 메타데이터만으로 표시한다. 기존 사전등록의 월별 Binance Spot 1h ZIP + checksum 12/12 조건을 1m parquet로 대체하지 않는다.
- 로컬 취득 시각을 manifest에서 증명할 수 없다면 현재 공개 Vision 약관을 과거 취득 시점에 소급 적용하지 않는다.
- 결과가 출처 표기와 고정 cohort coverage를 모두 입증하지 못하면 소스 gate는 닫힌 상태로 유지한다. 열람 결과에 맞춰 분모·기준·입력 범위를 변경하지 않는다.

## 안전 경계

- 모든 실행에 정확히 `TRADING_DATA_DIR=/Users/user/CODE/Coin_Trade/trading_data`를 전달하고 입력은 위의 저장소 내부 manifest로 고정한다.
- `TRAIN_TRIALS.csv`, 가격 행, 비밀값, 사용자 홈의 다른 경로, 폐기 경로를 읽거나 조회하지 않는다.
- 출력 파일을 만들지 않고 콘솔에는 집계만 표시한다. 다운로드·API·계정·키·외부 문의·테스트·백테스트·장부 기록은 하지 않는다.

## 보고 항목

대상 manifest 행 수, 2018/2022 경로 수, 29개 fixed pair의 중복 제거 coverage, 공식 source URL 표기 수, SHA 형식 통과 수, 취득시각 열 존재 여부를 보고한다. 관측하지 않은 파일 내용과 권리는 `미확인`으로 둔다.

## 사전등록 보충 v1.1 — manifest 상대경로 표기 (조회 결과 집계 전)

manifest `path` 값의 상위 접두어 분포는 `binance/...` 형태이며 `external/crypto/`를 포함하지 않는 것으로 파일 목록 메타데이터 사전확인에서 드러났다. 따라서 대상 필터는 manifest의 상대경로 값인 `binance/spot_klines_1m/`로 고정한다. 저장 위치, 코호트, 열 선택, 커버리지 기준 및 결과 판정은 바꾸지 않는다.
