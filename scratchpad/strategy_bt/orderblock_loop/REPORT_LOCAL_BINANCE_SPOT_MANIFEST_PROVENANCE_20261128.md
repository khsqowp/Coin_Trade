# 로컬 Binance 현물 manifest provenance 대조 — 2026-11-28

## 결론

로컬 `spot_klines_1m` 매니페스트 2,442개 기록 모두 공식 `data.binance.vision` URL을 표기하고 64자리 SHA-256 형식 및 양수 바이트 크기를 기록한다. 다만 취득 시각 열이 없고 실제 파일 checksum을 다시 계산하지 않았으므로, 해당 파일이 현재 Vision 약관 발효 후 취득됐다고 입증할 수 없다. 고정 BASEBTC 29개 코호트에서 2018년 및 2022년 파일은 각각 0/29이며, 전략 데이터 게이트는 닫힌 상태다.

## 고정 검사 범위 및 실행

- 사전등록: [로컬 Binance 현물 manifest provenance 사전등록](PREREG_LOCAL_BINANCE_SPOT_MANIFEST_PROVENANCE_20261128.md)
- 입력: `trading_data/external/crypto/MANIFEST.csv`의 `binance/spot_klines_1m/` 경로 아래 항목만.
- 코호트: [BASEBTC 고정 코호트 사전등록](PREREG_BINANCE_SPOT_CMC201801_TOP30_BASEBTC_1H_OBJECT_MATRIX_20261127.md)의 BTC 제외 29개 pair.
- 열람: 매니페스트 경로·행수·바이트·SHA-256 문자열·source URL·날짜범위·원본 ZIP 크기만 집계했다. parquet·ZIP·가격·공유 장부는 열지 않았다.
- 경로 필터 사전 점검에서 manifest `path` 값이 `external/crypto/`를 생략하는 상대경로임을 확인하고, 판정기준 변경 없이 필터만 `binance/spot_klines_1m/`로 보충했다. 최초 오접두어 필터의 0건은 자료 부재 결과로 사용하지 않았다.

## 결과

| 항목 | 관측 |
|---|---:|
| 대상 manifest 기록 | 2,442 |
| 공식 `data.binance.vision` URL 표기 | 2,442/2,442 |
| 64자리 SHA-256 형식 | 2,442/2,442 |
| 양수 바이트 크기 | 2,442/2,442 |
| 서로 다른 심볼 경로 | 33 |
| 2018 경로 기록 / 심볼 | 79 / 8 |
| 2022 경로 기록 / 심볼 | 286 / 25 |
| 고정 BASEBTC 29개: 2018 자료 보유 | 0/29 |
| 고정 BASEBTC 29개: 2022 자료 보유 | 0/29 |
| manifest의 `downloaded_at` 열 | 없음 |

## 해석

1. 매니페스트 메타데이터는 기록된 URL의 호스트가 공식 Binance Vision임을 지지하지만, 데이터 취득 시각과 당시 적용 약관은 증명하지 않는다.
2. SHA-256 값은 문자열 형식만 검사했다. parquet 내용의 실제 SHA-256 또는 원본 ZIP checksum과의 일치 여부는 검증하지 않았다.
3. 2018/2022 파일명·날짜 범위는 전체 33개 심볼의 집계다. 고정 29 BASEBTC pair는 두 해 모두 파일 경로가 하나도 없으므로, 다른 quote·venue·봉 주기로 이를 메우지 않는다.
4. 기존 Binance Vision 이용 허용은 적격한 신규 공개 데이터 취득 경로가 될 수 있으나, 이 로컬 인벤토리는 사전등록된 공식 1h ZIP과 checksum 12/12 조건을 충족하지 않는다.

## 안전 경계와 판정

- 실행 전에 canonical `TRADING_DATA_DIR`를 확인했고 모든 입력은 저장소 내부 manifest로 한정했다. 출력은 저장소 내부 보고서뿐이다.
- 외부 요청·다운로드·가격 데이터·장부 행·키·계정·백테스트·테스트는 사용하지 않았다. 폐기 경로를 조회하지 않았다.
- source provenance는 부분 확인, 취득시점 증명은 실패, 고정 코호트 범위는 0/29다. 이 결과는 수익성 평가가 아니며 후보 수를 바꾸지 않는다: 코인 0/2, 한국 0/2, 미국 0/2.
