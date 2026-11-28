# Binance 공식 사이트 인덱스 — BASEBTC 고정 코호트 접근 결과

## 결과

상태는 `unverified`다. Binance 공식 웹사이트 루트는 HTML 인덱스로 열렸지만 표에는 항목이 없었다. 사전등록된 첫 고정 probe인 XRPBTC 2018 `1h` monthly directory page는 검색 브라우저 도구가 해당 URL에 접근할 수 없다고 반환했다. 사전등록의 fail-closed 기준에 따라 다른 pair-year 페이지를 요청하지 않았다. ZIP/checksum 객체 본문 또는 가격 데이터에 접근하지 않았다.

## 사전등록 및 범위

사전등록: `PREREG_BINANCE_OFFICIAL_SITE_INDEX_BASEBTC_20261127.md`.

고정 코호트, pair, 2018/2022 월별 기간, 29개 분모 및 25/29 문턱은 이전 BASEBTC 등록과 동일하게 유지했다. 이 확인에서는 공식 사이트 루트와 단일 pair-year probe만 열었다. 자동 루프나 추가 재시도는 없었다.

## 관측 기록

| 순서 | 공식 URL | 관측 | 판정 |
|---:|---|---|---|
| 1 | `https://data.binance.vision/` | 브라우저 도구가 `Binance Data Collection` HTML 표를 반환. 표의 열 이름은 `Item`, `Size`, `Last Modified`였고 항목 행은 반환되지 않음. | 공식 사이트 루트 HTML 확인. 파일 key 증거 아님 |
| 2 | `https://data.binance.vision/data/spot/monthly/klines/XRPBTC/1h/` | 브라우저 도구 메시지: URL을 이 도구에서 접근할 수 없음. | `unverified`; 사전등록에 따라 중단 |

## 판정

- 이 결과는 XRPBTC 월별 파일 또는 다른 pair 파일이 없다는 증거가 아니다. 공식 사이트 디렉터리 인덱스를 이 브라우저 도구가 열 수 있는지 확인하지 못했다.
- 고정 29개 후보 중 2018/2022 월별 ZIP 및 CHECKSUM 이름을 확인한 pair 수는 0이 아니라 **미확인**이다. 이번에는 어느 pair의 객체명도 관측하지 못했다.
- BASEBTC archive coverage gate는 계속 닫혀 있다. 이전 BASEUSDT/S3 probe 결과와 합산하지 않는다.
- Binance 공식 관리자가 직접 지원하지 않는다고 답한 S3 direct listing route는 사용하지 않았다.
- 전략 시험, trial ledger 접근/기록, 데이터 다운로드, API 호출, 코드 실행은 수행하지 않았다.

## 다음 단계

웹 도구가 고정 official directory page에 접근할 수 없으므로 이 경로에서 추가 요청을 하지 않는다. 재개는 Binance 공식 문서/사이트가 지원하는 브라우저용 index 접근 방법이 명확해지거나 공식 브라우저에서 페이지가 직접 열리는 환경을 확보한 뒤, 새 사전등록과 저장 경로 프리플라이트를 거쳐야 한다. 임의 endpoint, S3 host, mirror 또는 인증 우회로 대체하지 않는다.
