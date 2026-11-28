# Zenodo 4-coin 2018 dataset gate — 2026-11-28

## 판정

**CC BY 4.0 재사용 라이선스 표시는 확인했지만, fixed-29 및 공통 연도 조건 불충족으로 부적격이다.** Zenodo record 15268767은 BTC·ETH·XRP·LTC 4개 자산의 자료로 2018-01-01부터 2020-12-31까지를 설명한다. 2022 구간은 없으며, 4개 자산은 단일 venue fixed-29 기준 25개에 미달한다. 파일 행이나 Preview는 열지 않았다.

## 공개 metadata에서 확인한 사실

- 레코드는 “A Hybrid SVR-Based Framework for Cryptocurrency Price Forecasting and Strategy Backtesting” 연구를 위한 자료이며, 저자는 자산을 BTC, ETH, XRP, LTC 네 개로 명시한다.
- 제목과 설명에 표시된 기간은 2018-01-01~2020-12-31이다. timestamp별 실제 빈도 및 연속성은 파일을 열지 않아 확인하지 않았다.
- 레코드는 가격 데이터, 기술지표, 전략별 결과 등을 포함한다고 설명한다. 사전 연구에서 파생된 예측·전략 출력이 섞인 자료이므로 raw observation과 결과물을 혼동할 위험도 있다. 이번 평가에는 어느 파일도 사용하지 않았다.
- Zenodo Rights metadata는 Creative Commons Attribution 4.0 International(CC BY 4.0)을 표시한다. 이 레코드 라이선스는 개인 연구·파생분석 재사용에 유리한 근거지만, 원천 거래소별 권리 또는 모든 원자료의 출처 권한까지 별도 입증하지는 않는다.

## 고정 gate 대조

- 이 레코드가 명시한 자산 수: **4/29**, 25/29 기준 미달.
- 2018 자료가 있다고 명시됨: **예**, 다만 월별 timestamp coverage 미확인.
- 2022 자료: **없음**, 12개월 기준 불충족.
- 단일 venue identity 및 거래소별 출처: **미입증**.
- 기존 fixed-29 최소 25개, 2018·2022 각 12/12개월 조건을 그대로 적용했다. 이 자료는 통과로 세지 않는다.

## 실행·결과

- Zenodo 공개 설명, 저자/소속, 파일명 metadata, 기간 및 Rights metadata만 읽었다.
- 다운로드, Preview, 파일 행, 데이터 API, shared ledger, 백테스트는 사용하지 않았다.
- 판정: **coverage 기준 부적격**. 세부 timestamp 빈도와 연속성은 미측정이며, 기준 미달 해소를 위해 파일 내용을 확인하지 않는다.

## 출처

- [Zenodo record 15268767 — four-coin 2018–2020 study dataset](https://zenodo.org/records/15268767)
- [CC BY 4.0 license deed](https://creativecommons.org/licenses/by/4.0/)
