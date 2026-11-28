# 사전등록 — Binance 공식 사이트 인덱스의 고정 BASEBTC 월 key 확인

등록 시각: 2026-11-27
유형: 공식 웹사이트 metadata-only 접근성/coverage 확인

## 공식 경계

Binance 공식 `binance-public-data` 저장소 이슈 #511에서 GitHub `Contributor` 배지가 표시된 계정은 S3 직접 listing은 지원하지 않으며 `data.binance.vision` 및 그 사이트에서 안내하는 endpoint만 사용하라고 답변했다. 해당 계정의 Binance 고용/위임 권한은 확인되지 않았다. 따라서 보수적으로 이 조사에서 S3 hostname, S3 SDK/CLI, AWS 인증/계정, undocumented API, 제3자 mirror 및 인증서 우회는 금지한다. 공식 사이트가 실제로 보여주는 브라우저용 directory index만 대상으로 삼는다.

## 고정 대상

기존 `PREREG_BINANCE_SPOT_CMC201801_TOP30_BASEBTC_1H_OBJECT_MATRIX_20261127.md`의 자산 정체성·pair·기간·pass line을 그대로 유지한다. BTC benchmark를 제외한 고정 29 pair, Spot `1h` monthly klines, 2018-01~2018-12 및 2022-01~2022-12만 포함한다. Pass line은 두 해 각각 12/12 ZIP 및 같은 폴더의 `.CHECKSUM` 파일명을 공식 사이트 인덱스에서 확인한 pair가 29개 중 25개 이상인 것이다. 코호트·alias·분모·기간·문턱을 결과에 따라 변경하지 않는다.

## 단일 단계 절차와 한도

1. 먼저 공식 사이트 루트 `https://data.binance.vision/`를 브라우저로 열어 사이트 자체가 보여주는 내비게이션과 인덱스 형식을 확인한다. S3 query parameter나 직접 버킷 hostname을 사용하지 않는다.
2. 공식 루트에서 directory browsing이 제공된다고 확인되는 경우에만 고정 probe `https://data.binance.vision/data/spot/monthly/klines/XRPBTC/1h/` 한 페이지를 연다. 응답에서 보이는 파일명/링크와 상태만 기록한다. HTML 페이지 자체의 navigation은 허용하지만 ZIP, CHECKSUM 본문은 열지 않는다.
3. 위 probe가 공식 HTML 파일 인덱스를 명확히 반환할 때만, 나머지 고정 코호트 29개 pair 각각에 대해 2018/2022 두 개의 `1h` monthly directory page를 조회한다. 총 최대 58개 pair-year directory page이며, 첫 XRPBTC 2018 probe는 이 총계에 포함한다. pair별 모든 고정 월 파일명, 해당 월 checksum filename 노출 여부, 응답 상태만 기록한다.
4. 요청은 동시 실행하지 않는다. 사이트가 표시한 rate limit/robots/protocol이 있으면 더 엄격한 기준을 따른다. 제한 문구, CAPTCHA, 403, 429, 반복 오류, 리다이렉트가 나오면 그 즉시 멈추고 재시도하지 않는다. 별도 숫자 제한이 사이트에 없으면 한 pair-year directory page 요청 사이에 최소 5초를 둔다.
5. HTML directory index가 없거나 브라우저 도구가 사이트 페이지 메타데이터를 명확히 볼 수 없으면 `unverified`로 기록하고 나머지 요청을 하지 않는다. 오류를 객체 부재로 분류하지 않는다.

## 금지 및 판정 경계

- ZIP/CHECKSUM 파일 본문, 개별 오브젝트 URL, 가격행, Spot API, S3 endpoint를 조회하거나 다운로드하지 않는다.
- 요청은 사전등록된 공식 페이지에 한정한다. 사이트에서 연결·안내하지 않은 endpoint를 추측하지 않는다.
- 확인된 filename은 archive key availability만 뜻한다. 월간 봉 완전성, checksum digest 일치, OHLCV, 상장 당시 이용 가능성, 상폐 심볼 포함 여부, PIT membership, 데이터 저장권 또는 전략 성과를 입증하지 않는다.
- 이 metadata screen은 전략 trial이 아니다. `TRAIN_TRIALS.csv`를 읽거나 쓰지 않고 trial count에도 넣지 않는다. 전략을 승인하지 않는다.
- 결과와 실패 이유는 별도 `REPORT_BINANCE_OFFICIAL_SITE_INDEX_BASEBTC_20261127.md`에 저장한다. 기존 BASEUSDT/BASEBTC 결과는 수정·합산하지 않는다.

## 저장 경로 통제

보고서와 사전등록은 `/Users/user/CODE/Coin_Trade/scratchpad/strategy_bt/orderblock_loop/` 아래에만 쓴다. 이 metadata-only 브라우저 단계는 파일 다운로드·캐시 저장을 요구하지 않는다. 브라우저 도구가 로컬 다운로드·캐시·로그 파일을 저장소 내부로 고정할 수 없으면 해당 도구를 쓰지 않고 `unverified`로 끝낸다. 명령 실행이 필요한 경우 정확한 `TRADING_DATA_DIR=/Users/user/CODE/Coin_Trade/trading_data`를 전달하고 모든 출력 경로를 실행 전에 검증한다.
