# Binance Spot BASEBTC 공식 prefix index 단일 요청 결과 — 2026-11-28

## 결과

사전등록된 고정 XRPBTC 1h prefix URL에 대한 web 조회 도구 요청은 내부 오류로 실패했고, 응답은 해당 query URL에 접근할 수 없다고 보고했다. 이 요청에서 ZIP/`.CHECKSUM` 파일명은 **수집 0개**다. HTTP object 응답 자체를 받은 것은 아니므로 결과는 `unverified`이며 객체 부재 증거가 아니다.

## 사전등록과 방법

- 사전등록: `PREREG_BINANCE_SPOT_BASEBTC_PREFIX_INDEX_20261128.md`.
- 조회 시작 직전 사전등록 파일 SHA-256 확인값: `741ce72a384e715515d81718f30c7f51d2c50262d9df60bcac1bb9d836db49cf`.
- 조회한 URL: `https://data.binance.vision/?prefix=data/spot/monthly/klines/XRPBTC/1h/`.
- 공개 문서 확인 뒤, query format을 바꾸지 않고 웹 도구의 직접 URL 열기만 한 번 실행했다.
- 웹 도구는 `https://data.binance.vision/?prefix=data%2Fspot%2Fmonthly%2Fklines%2FXRPBTC%2F1h%2F`를 접근할 수 없다고 반환했다. 정상 directory index page인지 확인할 HTML 응답은 없었다.

## 판정 및 제한

- XRPBTC 2018 prefix: `unverified`.
- 29개 후보 전체 2018/2022 object matrix와 25/29 threshold: 미실행·미판정.
- URL을 대체하거나 query encoding을 바꿔 재시도하지 않았다. ZIP/checksum object URL·본문·가격행·checksum 값, API, 계정·key, 다운로드, local market data 및 `TRAIN_TRIALS.csv`에 접근하지 않았다.
- 이 실패는 해당 웹 도구가 URL을 열지 못했다는 뜻이며 archive가 존재하지 않는다는 뜻이 아니다. 경로 기록 한 건만 남기며 다른 endpoint를 추정하거나 우회하지 않는다.
- 전략 백테스트·ledger 기록·후보 승격은 **0건**이다.

## 출처

- [Binance Public Data README](https://github.com/binance/binance-public-data/blob/master/README.md)
- [Binance Public Data Issue #238: archive prefix URL example](https://github.com/binance/binance-public-data/issues/238)
