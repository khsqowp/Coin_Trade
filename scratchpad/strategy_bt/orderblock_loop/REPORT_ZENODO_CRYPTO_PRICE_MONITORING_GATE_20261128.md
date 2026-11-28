# Zenodo Crypto Price Monitoring dataset 게이트 — 2026-11-28

## 판정

**재사용 라이선스는 메타데이터에서 확인되지만 연구 입력으로는 부적격이다.** Zenodo 레코드는 CC BY 4.0을 표시하고 가격 차이 분석 및 트레이딩 알고리즘 개발을 사용 예로 든다. 그러나 데이터는 2022-11-01과 2022-11-08이라는 두 날짜의 모니터링 스냅샷 파일 두 개뿐이며, 2018년 자료, 연속 월별 시계열, 고정 29자산 코호트의 전체 목록을 제시하지 않는다. 파일 내용은 열지 않았고 다운로드하지 않았다.

## 공식 레코드 metadata

- Zenodo record 7749159는 논문 “Price Arbitrage for DeFi Derivatives”를 지원하는 자료라고 설명한다.
- 레코드가 명시한 두 파일명은 `Pricemon_results_2022_11_01.csv`와 `Pricemon_results_2022_11_08.csv`다. 각각의 파일 크기와 MD5는 레코드 metadata에 있지만, 파일 내용이나 timestamp별 자산 목록은 확인하지 않았다.
- 설명된 필드는 심볼, 통합 심볼, UTC 시각, 가격, 가격 출처이며 출처 예시는 Chainlink, Mycellium, Bitfinex, FTX, Binance다. 단일 거래소의 캔들 archive가 아니다.
- 레코드 라이선스는 Creative Commons Attribution 4.0 International(CC BY 4.0)이다. 레코드 설명은 시장 간 가격 차이 분석과 거래 알고리즘 개발을 사용 예로 든다. 이 권리는 해당 Zenodo record에 기재된 데이터셋에 대한 정보다. 원천 제공자별 별도 약관과 원시 파일 전체의 출처 권한까지 독립 입증한 것으로 확대하지 않는다.

## 고정 gate 대조

- 동일 단일 venue fixed-29의 유효 심볼 수: **미측정**. 기록은 복수 가격 출처를 한 자료 안에 포함한다고 설명하므로 venue 간 자산 수를 합산해 기준을 채우지 않는다.
- 2018년 월별 coverage: **미측정 / 기록에 제시된 날짜 범위 밖**.
- 2022년 12개월 연속 coverage: **불충족**. metadata는 11월 1일과 11월 8일 두 날짜의 파일만 제시한다.
- 충분한 timestamp 빈도와 전체 기간의 연속성: **입증 안 됨**. 데이터 사전 설명만으로 고정 샘플 분포나 bar 연속성을 가정하지 않는다.
- 기존 문턱 25/29 및 2018·2022 각각 12/12개월은 그대로다. 이 출처는 통과로 세지 않는다.

## 실행·결과

- Zenodo record 페이지의 공개 description, 파일명·크기·checksum 표시, 라이선스 메타데이터만 확인했다.
- Preview, CSV 파일, 파일 행, 다운로드 endpoint는 열지 않았다. API·계정·공유 장부·백테스트도 사용하지 않았다.
- 판정: **연구 입력 부적격**. 날짜 coverage와 fixed-venue 코호트 조건이 메타데이터 수준에서 충족되지 않는다.

## 출처

- [Zenodo record 7749159 — Crypto Price Monitoring Dataset for On-chain Derivatives Research](https://zenodo.org/records/7749159)
- [CC BY 4.0 license deed](https://creativecommons.org/licenses/by/4.0/)
