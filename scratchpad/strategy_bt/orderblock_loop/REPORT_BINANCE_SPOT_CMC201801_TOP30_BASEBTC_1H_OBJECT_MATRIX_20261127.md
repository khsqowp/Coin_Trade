# Binance Spot 고정 CMC 2018 상위 30자산 BASEBTC 1h 객체 조사 — 2026-11-27

## 판정

BASEBTC 자료 경로가 25/29 자산 기준을 충족하는지는 아직 **확인 불가**다. 사전등록은 조회 전에 고정했으나, 이 실행의 웹 조회 도구가 Binance S3 목록 및 data host directory를 열지 못해 key별 객체를 확인하지 못했다. 따라서 0개가 없다고 판정한 것이 아니며, 0/29를 관측했다고 기록하지 않는다. 결과 상태는 전부 `unverified`; source gate는 열리지 않았다.

## 사전등록 및 고정 조건

- 사전등록: `PREREG_BINANCE_SPOT_CMC201801_TOP30_BASEBTC_1H_OBJECT_MATRIX_20261127.md`.
- 조사 전 사전등록 SHA-256: `8da5512c550c816f0b4930a6e0ac3f9669b0ddfdcbb2c78e4f87b0d14442c04e`.
- 조회 전 추가한 사전등록 보충 v1.1 SHA-256: `56e14306b39ee22eda3314eee2a9f38a18ec0b3d0ab9e3475744f9d16bcbb053`. 보충은 같은 공식 archive host의 ListObjectsV2 prefix 목록 조회 1회 및 실패 시 중단을 허용했으며, 코호트·기준은 바꾸지 않았다.
- 같은 CMC 2018-01-01 상위 30 자산의 정체성과 순위를 고정했다. BTC는 benchmark이고 후보 분모에서 제외해 29개 자산을 사용한다. BCC(BitConnect)는 identity 미확정 상태로 실패 처리하며, 유일한 사전 지정 ticker alias는 MIOTA→IOTA다.
- 각 자산의 Binance Spot `1h` monthly klines ZIP 및 `.CHECKSUM` object key를 2018년 12개월, 2022년 12개월에서 확인하는 설계다. 두 해 각각 12/12 ZIP+checksum key가 확인된 identity-confirmed 자산이 25개 이상이어야 통과다.
- 이 screen은 객체 이름만 대상으로 한다. 가격행·ZIP·checksum 본문, 거래 API, ledger, 인증/계정/키 접근은 하지 않는다.

## 실행 및 관측

1. 공식 Binance Public Data GitHub README를 확인했다. 공식 저장소는 `data.binance.vision` 공개 archive와 `spot/monthly/klines/<symbol>/<interval>/<symbol>-<interval>-<year>-<month>.zip` 형식 및 동일 폴더의 `.CHECKSUM` sidecar를 설명한다: https://github.com/binance/binance-public-data
2. 공식 공개 S3 ListObjectsV2 prefix 요청으로 `XRPBTC`의 exact prefix를 열었다. 글로벌 S3 endpoint는 `PermanentRedirect`와 함께 bucket endpoint `data.binance.vision.s3.amazonaws.com`을 반환했다. XML key 목록은 포함하지 않았다.
3. 서버가 지정한 bucket endpoint를 같은 prefix로 다시 열려고 했으나, 브라우저가 TLS 인증서 이름 불일치를 보고 차단했다. 인증서 경고는 우회하지 않았다. 따라서 bucket listing XML이나 key 목록을 얻지 못했다.
4. 공식 archive directory `https://data.binance.vision/data/spot/monthly/klines/XRPBTC/1h/`를 열려고 했으나 웹 조회 도구가 접근 불가를 반환했다. 개별 ZIP key에 대한 HEAD 요청은 시도하지 않았다.
5. 후속 브라우저 확인에서 동일한 공식 archive directory가 XML `NoSuchKey` 오류를 반환했다. bucket의 key-prefix URL 자체가 object가 아니라는 것만 관측했다. S3 prefix query 권한/형식과 월별 ZIP key의 존재·부재는 판정되지 않았다.
6. 실제 관측된 개별 ZIP/checksum key 판정 수: 0. 각 대상 월은 모두 `unverified`다. prefix 오류는 조사 도구의 객체 목록 접근 실패이며 개별 archive object의 응답 코드나 부재 증거가 아니다.
7. 사전등록 v1.1에 따라 공식 host `https://data.binance.vision/`에서 고정된 `XRPBTC`, 2018년, `1h` prefix (`data/spot/monthly/klines/XRPBTC/1h/XRPBTC-1h-2018-`)의 ListObjectsV2 query를 한 차례 열었다. 응답은 Binance Data Collection HTML 화면이었고, `Item`, `Size`, `Last Modified` 표 머리글만 표시되며 XML `ListBucketResult`나 key row는 없었다. 이를 객체 부재로 해석하지 않고 `unverified`로 남겼으며, 보충의 중단 조건에 따라 같은 경로에서 추가 요청을 하지 않았다. 개별 ZIP/checksum key 관측 수는 계속 0이다.

## 결과·제한

- 2018/2022 coverage 및 25/29 기준: `unverified`, pass/fail 판정 불가.
- 본문·가격 데이터·checksum 값 검증: 실행하지 않음.
- 연속성, 해당 시점 거래 가능 여부, 상장·상폐 이력, 보관·재사용 권리, 비용·체결 현실성: 확인하지 않음.
- 이 결과는 기존 `BASEUSDT` 결과를 수정하거나 대체하지 않는다. 현물 source metadata 미확인 상태이므로 현물 전략 시험, 무기한계약 오더블록 결과의 보강, G 통과로 간주하지 않는다.
- 다음에 이 screen을 재개할 때는 동일한 prereg와 29개 고정 pair만 사용한다. 조회 도구가 공식 XML metadata를 제공하면 key 목록만 대사한다. 도구가 계속 접근할 수 없으면 공식 archive에 허용된 key별 익명 HEAD metadata 절차가 실행 환경에서 가능하고 출력·캐시·임시 경로가 저장소 내부임을 사전 증명한 경우에만 그 대안을 검토한다. quote·코호트·threshold는 바꾸지 않는다.

## 저장 경로 및 검사

- 이번 작업에서 새로 만든 연구 파일은 이 보고서와 위 사전등록이다. 둘 다 `/Users/user/CODE/Coin_Trade/scratchpad/strategy_bt/orderblock_loop/` 아래에 있다.
- 이 작업에서 shell 데이터 명령은 실행하지 않았다. 실행한 SHA 확인 명령에는 정확한 `TRADING_DATA_DIR=/Users/user/CODE/Coin_Trade/trading_data`를 전달했다.
- `TRAIN_TRIALS.csv` 및 기타 ledger 내용은 열거나 수정하지 않았다. 저장소 밖 산출물을 만들지 않았다.
- 별도 테스트는 실행하지 않았다. 두 파일 각각에 `git diff --no-index --check /dev/null <file>`을 실행했다. 둘 다 종료 코드 1(신규 파일 diff 존재), 출력 없음(공백 오류 없음)이었다.
