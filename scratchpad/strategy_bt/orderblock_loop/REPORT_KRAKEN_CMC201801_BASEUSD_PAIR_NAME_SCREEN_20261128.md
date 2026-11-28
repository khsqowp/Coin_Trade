# Kraken CMC 2018 상위 30 코호트 직접 USD 쌍 파일명 screen 결과

실행일: 2026-11-28 (Asia/Seoul)
상태: **route screen fail; 가격 데이터 접근·전략 실험 없음.**

## 사전등록

- 비교 기준과 alias는 [Kraken direct USD filename preregistration](PREREG_KRAKEN_CMC201801_BASEUSD_PAIR_NAME_SCREEN_20261128.md)에 고정했다.
- 기존 CMC 2018 상위 30 코호트에서 BTC benchmark 제외 29개 후보만 사용했다. 직접 USD pair는 `고정 base alias + USD`와 정확히 일치하는 ZIP 내부 CSV filename stem으로 판정했다.

## 결과

- 정확한 직접 USD quote pair filename 일치: **20/29**.
- 기존 route lead 문턱: 25/29. 따라서 Kraken USD pair 이름은 해당 고정 29자산 코호트의 충분한 후보 입력을 제공하지 못한다.
- 존재한 20개: `XRPUSD`, `ETHUSD`, `BCHUSD`, `ADAUSD`, `LTCUSD`, `XLMUSD`, `DASHUSD`, `XMRUSD`, `NEOUSD`, `EOSUSD`, `QTUMUSD`, `NANOUSD`, `TRXUSD`, `ETCUSD`, `LSKUSD`, `ICXUSD`, `OMGUSD`, `ZECUSD`, `USDTUSD`, `WAVESUSD`.
- 파일명이 없었던 8개 identity-confirmed base: `IOTAUSD`, `XEMUSD`, `BTGUSD`, `XVGUSD`, `BTSUSD`, `ARDRUSD`, `STRATUSD`, `PPTUSD`.
- `BCC`는 사전등록대로 identity 미확정 실패다.

## 범위 한계

- 검사한 것은 이미 정규 데이터 루트에 있던 Kraken OHLCVT ZIP의 central-directory filename metadata다. 파일명만 읽고 CSV member, 가격행, 날짜 범위, API, 외부 파일은 열지 않았다.
- `PRESENT`는 pair filename 존재만 뜻한다. 각 거래쌍의 2018년·2022년 실제 데이터 시작일, 12개월 연속성, 상장·폐지 처리, 품질·benchmark 수익, 데이터 이용권의 법적 범위를 입증하지 않는다.
- 이 screen은 기존 Binance BASEBTC 실험을 수정·대체하지 않는다. 사후에 20개로 분모를 줄여 전략 gate를 통과시킬 수 없다.

## 다음 조치

이 동일한 CMC cohort에 대한 Kraken USD 및 BASEBTC filename screen은 모두 25/29 미달로 route 후보에서 제외한다. 다음으로는 기존 데이터 카탈로그에서 공개적으로 허용된 더 넓은 PIT·상폐 가격 경로를 찾되, 시장/quote/cohort 변경은 별도 사전등록하고 기존 gate를 완화하지 않는다.

## 검증

- 고정 alias와 exact-suffix 규칙으로 29 ticker를 순회한 결과를 기록했다.
- ZIP manifest·central-directory filename 외 가격자료 본문을 읽지 않았다.
- 다운로드·API·장부·백테스트·전략 테스트: 수행하지 않았다.
