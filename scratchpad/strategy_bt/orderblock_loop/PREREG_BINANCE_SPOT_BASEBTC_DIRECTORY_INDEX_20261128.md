# 사전등록 — Binance Spot BASEBTC 공식 디렉터리 페이지 metadata-only matrix

등록: 2026-11-28 (Asia/Seoul)
상태: XML `ListObjectsV2` 조사와 분리된 새 방법. 가격·checksum 객체 내용·전략 성과를 보지 않고, 한 폴더 페이지가 key-name 목록을 노출하는지부터 확인한다.

## 근거와 목적

Binance 공식 `binance-public-data` 문서는 `data.binance.vision` 웹사이트가 공개 일·월 파일에 접근하는 페이지라고 설명하고, 월별 Spot 1h 경로 및 `.CHECKSUM` sidecar 형식을 예시한다. 이 사전등록은 공식 호스트의 고정 디렉터리 페이지에서 보이는 파일 이름만 이용할 수 있는지 확인한다. XML 목록 API의 이전 실패를 성공으로 간주하거나 같은 API를 다른 호스트·인자로 우회하지 않는다.

## 고정 코호트 및 통과 기준

- 자산·pair는 `PREREG_BINANCE_SPOT_CMC201801_TOP30_BASEBTC_1H_OBJECT_MATRIX_20261127.md`의 고정 CMC 2018 snapshot 30개다. BTC benchmark는 별도이며 분모는 기존과 같은 후보 29개, `BCC` 미해결 identity는 계속 실패 처리한다.
- 기간은 2018-01~2018-12 및 2022-01~2022-12, 1h 월 archive뿐이다. pair·기간·alias·quote·분모는 바꾸지 않는다.
- pass line은 29개 고정 후보 중 최소 25개가 두 해 각각 12개월의 ZIP과 `.zip.CHECKSUM` 파일명을 모두 확인하는 것이다. 파일명 확인은 행 존재·완전성·PIT·권리·성과를 증명하지 않는다.

## 요청 순서와 금지

1. 먼저 `https://data.binance.vision/data/spot/monthly/klines/XRPBTC/1h/` 디렉터리 페이지 한 개만 조회한다. 웹 응답에서 파일 이름만 분류한다. 정상 목록이 아닌 응답, redirect/접근 오류, 파싱 불확실성은 `unverified`로 남기고 이 사전등록의 추가 조회를 중단한다.
2. 첫 prefix가 정상적으로 filename 목록을 제공할 때만 고정 후보 29개 × 2018/2022의 58개 pair-year 디렉터리를 순차 조회한다. 파일명·월·확장자만 센다. 응답 원문, HTML 전체, 가격/체크섬 값은 저장하거나 보고하지 않는다.
3. ZIP 또는 `.CHECKSUM` 파일 URL을 열지 않는다. GET/HEAD/Range, XML API, Binance 거래 API, 인증·계정·키, 다운로드, 파일 본문·가격행·checksum 값 읽기, mirror/제3자 endpoint 및 대체 pair는 금지한다.
4. 등록 범위는 metadata-only 공식 웹 페이지 열람이다. 다운로드나 외부 파일 저장은 없다. 기록은 `/Users/user/CODE/Coin_Trade/scratchpad/strategy_bt/orderblock_loop/` 안에만 둔다. 명령 실행 시 환경변수는 `TRADING_DATA_DIR=/Users/user/CODE/Coin_Trade/trading_data`로 고정한다. `TRAIN_TRIALS.csv`는 읽거나 쓰지 않는다.

## 해석 및 다음 게이트

- 페이지를 열 수 없거나 파일 목록을 안정적으로 분류하지 못하면 해당 자산은 `unverified`; object가 없다고 결론 내리지 않는다.
- matrix가 pass하더라도 ZIP/checksum 본문, 실제 OHLC 연속성, 취득 시점의 데이터 권리, 상장 전후 PIT 및 상폐 처리는 여전히 확인 대상이다. 현물 전략은 USDⓈ-M 선물 연구와 별도 상품·통화단위로 유지한다.
- 가격자료를 열기 전에 별도 Spot 전략 preregistration, 실행기·테스트 독립검토, 누적 다중검정 분모, cutoff, 비용·체결 규칙을 고정한다. 이 metadata 실험은 전략 시도 횟수나 수익 후보로 세지 않는다.
