# Binance Spot BASEBTC 객체 matrix 사전 연결 점검 — 2026-11-28

## 결론

고정 XRPBTC·2018년 1시간봉 prefix의 첫 metadata-only 목록 요청은 확인 불가로 끝났다. 가격 객체, checksum 본문, 거래 API, 장부 행에는 접근하지 않았다. 사전등록의 parse uncertainty 처리에 따라 `unverified`로 기록하고 전체 29개 후보 코호트의 matrix 조사는 시작하지 않았다.

## 사전등록 기준

대상은 `PREREG_BINANCE_SPOT_CMC201801_TOP30_BASEBTC_1H_OBJECT_MATRIX_20261127.md`가 고정한 XRPBTC 등 29개 후보(비트코인 기준자산 제외), 2018·2022년의 월별 1h ZIP 및 `.CHECKSUM` 객체 key 이름이다. 가격 파일을 받거나 열지 않고 공식 `data.binance.vision` `ListObjectsV2` XML에서 key, size, last-modified만 확인한다. 허용된 pass line은 두 해 각각 12/12 월 ZIP과 sidecar를 모두 가진 고정 자산 25/29 이상이다. 목록 오류·파싱 불확실성은 객체 부재가 아니라 `unverified`이며, 이 경우 해당 조사 경로에서 멈춘다.

## 실행 및 관찰

- 고정 요청: `https://data.binance.vision/?list-type=2&prefix=data%2Fspot%2Fmonthly%2Fklines%2FXRPBTC%2F1h%2FXRPBTC-1h-2018-`
- 웹 조회 도구는 이 query URL을 열 수 없다고 반환했다.
- 로컬 셸에서 같은 고정 prefix를 공식 archive host에 요청하고 stdout의 XML만 파싱했다. 최초 파서 인용부호 오류는 응답을 처리하지 못했다. 올바른 XML 파서로 같은 prefix를 한 번 더 확인했으나 응답 본문은 `ElementTree.ParseError: mismatched tag: line 6, column 2`로 실패했다.
- 정상적인 `<Contents>` key 행은 0개 출력됐다. HTTP object 부재로 해석하지 않는다. 오류 응답의 본문을 저장하지 않았고 endpoint/host/query 변형을 시도하지 않았다.

## 판정과 경계

- XRPBTC 첫 prefix: `unverified`.
- 2018·2022 전체 matrix, 25/29 threshold: `미확인`; 평가 불가.
- 가격 ZIP·checksum 내용, OHLC 행, 캔들 연속성, PIT 유니버스, 이용권, 전략 성과: `확인 안 됨`.
- 객체 본문 GET/HEAD, Binance 거래 API, 계정/키, 파일 다운로드, 공유 장부 조회·쓰기, 백테스트는 수행하지 않았다.
- 추가 endpoint 추측은 사전등록의 오류 시 중단 조건과 충돌하므로 수행하지 않았다. 추후 허용된 다른 공식 경로를 쓰려면 사전에 새 경로·절차를 별도 등록하고, 코호트·기준은 유지해야 한다.
