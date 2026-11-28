# Zenodo CoinMarketCap 4-coin daily dataset gate — 2026-11-28

## 판정

**CC BY 4.0 라이선스 표시는 있으나 fixed-29와 2018 기준 미달로 부적격이다.** Zenodo record 14749166은 BTC, ETH, XMR, USDT 네 자산의 daily OHLC, 거래량 및 시가총액 자료로 2020-06-01~2024-06-01 기간을 설명하고 CoinMarketCap에서 수집했다고 밝힌다. 2018 자료가 없고 자산도 4/29에 그쳐 고정 gate에 미달한다. 파일·preview·행은 열지 않았다.

## 공개 metadata 검토

- Zenodo 레코드 설명은 1,462개 항목의 일별 opening/high/low/close와 거래량·시가총액을 BTC·ETH·XMR·Tether 대상으로 제공한다고 한다.
- 레코드가 표시한 원천은 CoinMarketCap website이며, 단일 거래소·venue의 실행 가능한 시세 feed라고 설명하지 않는다.
- Zenodo Rights metadata는 Creative Commons Attribution 4.0 International(CC BY 4.0)을 표시한다. 레코드 수준의 재사용 허가 근거로 기록하지만, 원천 CoinMarketCap 자료에 대한 별도 권리와 고정 venue 월별 파일 완전성을 증명한다고 확대하지 않는다.
- 데이터는 기간 설명상 2020년부터 시작한다. 월별 manifest, 2018자료, 고정 29개 개별 자산 매핑 또는 연속성은 공개 description에서 확인되지 않는다.

## 고정 gate 대조

- metadata에 표시된 자산: **4/29**, 최소 25/29 미달.
- 2018: **자료 없음**, 필수 12개월 불충족.
- 2022: 상위 기간에는 포함되지만 개별 월별 manifest와 12/12 연속성은 입증되지 않음.
- 단일 venue 동일성 및 전체 fixed-29: **미입증**.
- 기존 문턱과 연도 조건은 유지한다. 이 자료는 통과로 세지 않는다.

## 실행·결과

- 공개 Zenodo record의 description, asset names, dates, source, file metadata 및 Rights field만 확인했다.
- 다운로드, preview, 파일 행, API, 장부, 백테스트는 사용하지 않았다.
- 판정: **연구 입력 부적격**. 25/29 및 2018/2022 월별 요건이 metadata상 입증되지 않는다.

## 출처

- [Zenodo record 14749166 — Cryptocurrency dataset](https://zenodo.org/records/14749166)
- [CC BY 4.0 license deed](https://creativecommons.org/licenses/by/4.0/)
