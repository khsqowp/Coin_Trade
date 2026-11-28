# Zenodo BTC/USDT/DAI 2020–2025 dataset gate — 2026-11-28

## 판정

**CC BY 4.0 라이선스는 표시되어 있으나 고정 코호트·2018 gate를 충족하지 못해 부적격이다.** Zenodo record 17055252는 BTC-USD, USDT-USD, DAI-USD 세 자산의 일봉 자료를 2020-05-01부터 2025-05-01까지 제공한다고 설명한다. 2018 자료가 없고 자산 수는 3개뿐이므로 25/29와 2018·2022 각 12/12 조건을 만족할 수 없다. 파일 내용이나 행은 열지 않았다.

## 공개 metadata 검토

- 레코드는 2025년 석사 논문을 위해 만든 세 데이터셋이라고 설명하며, 원천은 CoinDesk Index CC API라고 기재한다.
- 파일명은 `df_bitcoin.csv`, `df_usdt.csv`, `df_dai.csv`이고, UTC daily frequency 및 OHLCV 필드가 설명되어 있다. 파일별 metadata checksum은 보이지만 실제 파일 검증은 하지 않았다.
- Zenodo Rights metadata는 Creative Commons Attribution 4.0 International(CC BY 4.0)을 표시한다. 레코드 수준에서 출처 표기를 전제로 한 재사용 허가 근거로 기록한다. 원천 CoinDesk 데이터에 적용되는 별도 제공자 약관과 교차 라이선스 범위는 독립 확인하지 않았다.
- 전 기간 일봉 시계열이라는 설명은 월별 manifest, 결측 없는 연속성, 고정 29자산의 상장/가용성 증거가 아니다. 단일 원천/venue 주문 실행 데이터라고도 설명되어 있지 않다.

## 고정 gate 대조

- metadata에 명시된 자산: **3/29**, 최소 25/29 미달.
- 2018 기간: **없음**, 2018년 12개월 기준 불충족.
- 2022 자료: 상위 기간 범위에 포함되지만 12/12월 개별 완전성과 연속성은 manifest로 입증되지 않음.
- fixed-29 동일 자산 및 단일 venue 조건: **불충족/미입증**.
- 기존 threshold는 변경하지 않았다. 이 출처를 통과로 세지 않는다.

## 실행·결과

- Zenodo 공개 description, 자산명, 기간, 일빈도 설명, file metadata 및 Rights metadata만 확인했다.
- Preview, 데이터 파일, 가격 행, API, 다운로드, 공유 장부, 백테스트는 사용하지 않았다.
- 판정: **연구 입력 부적격**. 주된 탈락 사유는 fixed-29 수와 2018 범위 미달이다.

## 출처

- [Zenodo record 17055252 — Bitcoin, USDT, and DAI Daily Market Data](https://zenodo.org/records/17055252)
- [CC BY 4.0 license deed](https://creativecommons.org/licenses/by/4.0/)
