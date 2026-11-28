# Binance Spot 월별 목록 조사 경로 보정 — 2026-11-26

## 결론

바로잡은 것은 파일명 형식뿐이다. 이번 조사로 객체 존재 여부, 30자산 커버리지, 데이터 사용 게이트는 아직 확인되지 않았다.

## 확인 근거

Binance 공식 `binance-public-data` README는 월별 Spot klines의 경로 예시와 이름 형식을 공개한다. 이름은 `{SYMBOL}-{INTERVAL}-{YYYY}-{MM}.zip`이며, ZIP 옆에 같은 파일의 `.CHECKSUM` sidecar를 둔다. 공식 문서 예시는 월간 데이터를 다운로드하는 shell/Python 도구도 안내한다. [Binance Public Data README](https://github.com/binance/binance-public-data/blob/master/README.md)

이에 따라 BTCUSDT 2018년 1월 검증용 주소는 `.../BTCUSDT/1h/BTCUSDT-1h-2018-01.zip`이다. 앞선 probe에서 쓴 `BTCUSDT-2018-01-01.zip`은 월간 kline 파일명 형식과 맞지 않으므로 그 실패는 부재 증거가 아니다. 이 주소 형식 수정은 사전등록 보충 v1.1에 명시했다: `PREREG_BINANCE_SPOT_CMC201801_TOP30_1H_OBJECT_MATRIX_20261126.md`.

## 현재 probe와 결과

- 먼저 고정된 BTCUSDT key prefix의 공식 `data.binance.vision` index를 열어 이름만 확인하려 했으나, 조회 도구가 URL을 접근 불가로 반환했다.
- ZIP 본문이나 가격행을 요청하지 않았다. checksum 본문도 요청하지 않았다.
- 앞선 로컬 DNS 실패는 호스트 이름을 해석하지 못한 결과였고, 이번 web index 실패는 도구가 URL에 접근할 수 없다는 결과다. 어느 쪽도 key의 HTTP 상태코드나 부재를 말해주지 않는다.
- 따라서 matrix의 전 항목은 아직 `unverified`이며, 30자산 denominator와 고정 pair 규칙을 유지한다. pair 대체, 다운로더 실행, checksum/가격 본문 열람, ledger 접근은 하지 않았다.

## 다음 단계

동일한 고정 key 목록에 익명 HTTP HEAD가 허용되는 실행 환경에서만 상태코드와 Content-Length를 확인한다. 실행 환경이 없으면 이를 `unverified`로 기록하고 게이트를 열지 않는다. HEAD를 GET으로 바꾸거나 대체 데이터 제공처의 파일을 같은 증거로 취급하지 않는다. Binance 공식 index 또는 HEAD 응답으로 객체 목록이 확인된 뒤에도 checksum 바이트·캔들 품질·PIT 거래 가능기간·상폐·이용권리와 별도 Spot 사전등록이 남는다.
