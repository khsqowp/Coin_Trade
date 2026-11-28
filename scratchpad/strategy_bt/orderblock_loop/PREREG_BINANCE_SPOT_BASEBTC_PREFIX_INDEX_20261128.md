# 사전등록 — Binance Spot BASEBTC 공식 prefix index metadata-only 확인

등록: 2026-11-28 (Asia/Seoul)
상태: 공개 공식 archive의 prefix query 표시 가능성만 1회 시험한다. 기존 폴더 경로 직접요청/`ListObjectsV2` 실패와 분리한다. 전략·가격·checksum 내용은 보지 않는다.

## 근거와 목적

Binance 공식 Public Data README는 `data.binance.vision`을 공개 market-data archive 사이트로 안내한다. Binance 공식 저장소의 Issue #238은 같은 archive host에서 `?prefix=data/spot/monthly/klines/.../` 형식의 디렉터리 index URL을 예시한다. 앞선 사전등록의 하위 폴더 직접요청은 HTTP 404였고, 이 새 조회는 문서화된 prefix-index 형태만 확인한다. 이전 `ListObjectsV2` 오류를 성공으로 재해석하거나 host·endpoint 변형으로 우회하지 않는다.

출처: [Binance Public Data README](https://github.com/binance/binance-public-data/blob/master/README.md), [Binance Public Data Issue #238](https://github.com/binance/binance-public-data/issues/238).

## 고정 코호트 및 범위

- 코호트, pair, alias, 분모, 기간 및 pass line은 `PREREG_BINANCE_SPOT_CMC201801_TOP30_BASEBTC_1H_OBJECT_MATRIX_20261127.md`와 동일하다: BTC benchmark 제외 29개, 2018/2022 각 12개월, 1h ZIP과 `.zip.CHECKSUM` filename 모두 확인, 최소 25/29개.
- 1차 요청 하나만 허용한다: `https://data.binance.vision/?prefix=data/spot/monthly/klines/XRPBTC/1h/`.
- 정상 prefix index 페이지에서 ZIP 및 `.CHECKSUM`의 **파일명만** 정확히 노출하면, 같은 host·동일 prefix 방식으로 고정된 58 pair-year directory를 순차 확인할 수 있다. 월별 파일명만 세며 원문 HTML, size/modified metadata, 파일 본문과 checksum 값은 보존하지 않는다.
- status 오류, redirect, 접근 거부, 정상적인 directory index와 구분되지 않는 응답 또는 parser ambiguity이면 `unverified`로 판정하고 즉시 중단한다. 오류 페이지에서 파일 부재를 추론하지 않는다.

## 금지사항과 저장 경계

- ZIP/checksum object 경로에 GET, HEAD, Range 또는 기타 요청을 하지 않는다. XML API, Binance 거래 API, 인증·계정·키, 다운로드, cache·임시파일, 외부 저장·복사, mirror 및 pair 대체를 금지한다.
- 페이지 파일명을 넘는 응답 데이터는 읽거나 저장하지 않는다. `TRAIN_TRIALS.csv`·가격행·로컬 market data는 열지 않으며 ledger 기록을 하지 않는다.
- 이 query 형식의 오직 1차 URL을 먼저 시험한다. 전체 matrix 요청은 첫 페이지가 통과 기준을 만족하는 listing으로 판명된 경우에만 사전 허용된다.
- 새 보고서는 `/Users/user/CODE/Coin_Trade/scratchpad/strategy_bt/orderblock_loop/` 내부에만 작성한다. shell이나 Python을 별도로 쓸 경우 정확한 `TRADING_DATA_DIR=/Users/user/CODE/Coin_Trade/trading_data`를 지정하고 출력·cache·temp를 생성하지 않는다는 점을 먼저 검증한다.

## 해석

prefix index가 작동해도 key-name coverage만 입증한다. ZIP/checksum 내용, 실제 candle completeness·continuity, PIT membership, 거래 가능 시점, long-term retention rights, 실행 품질 및 전략 성과는 입증하지 않는다. 전체 matrix pass 전후와 무관하게 데이터 권리 및 별도 전략 prereg를 통과하기 전에는 가격 데이터나 백테스트를 시작하지 않는다. 이 metadata 시도는 전략 trial count에 넣지 않는다.
