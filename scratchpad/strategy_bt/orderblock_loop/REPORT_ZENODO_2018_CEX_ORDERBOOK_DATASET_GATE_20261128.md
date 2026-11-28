# Zenodo 2018–2019 CEX order-book dataset gate — 2026-11-28

## 판정

**재사용 권리는 CC0로 명시되어 있으나, 연도 및 고정 코호트 요건에서 부적격이다.** Zenodo record 10215364는 Bitcoin 관련 고빈도 order-book snapshots를 2018–2019년에 여러 중앙화 거래소에서 분 단위로 수집했다고 밝힌다. 그러나 2022 자료가 없고 코호트는 Bitcoin 한 자산으로 설명되어 기존 fixed-29 최소 25/29를 충족하지 못한다. 파일은 열거나 다운로드하지 않았다.

## 공개 metadata 확인

- 저장소의 기존 report inventory 및 `data_sources/CRYPTO_SOURCES.md`에서 record 10215364 또는 해당 논문 제목을 찾지 못해 새 후보로 검토했다.
- Zenodo record는 University of Copenhagen, University of Vienna, University of Potsdam 및 연구 파트너 소속 저자를 표시한다.
- 설명은 Bitcoin 관련 정보 세 종류를 다루며, 고빈도 주문장 정보는 주요 CEX에서 2018–2019년 분 단위로 수집한 전체 과거 history라고 기술한다. 이는 논문에 사용된 수집 구간과 설명된 자산을 나타낼 뿐, 2022년 또는 29자산 데이터를 증명하지 않는다.
- Rights metadata는 Creative Commons Zero v1.0 Universal(CC0)를 명시한다. 이 레코드 데이터셋에 대한 재사용 권리 근거로 삼으며, 별도 서비스 계약을 요구하는 내용은 레코드에서 확인하지 못했다.
- 이 자료는 여러 거래소를 다루므로 각 거래소별 자료를 합쳐 단일 venue의 29자산 수를 부풀리지 않는다.

## 고정 gate 대조

- metadata상 코호트: **Bitcoin 단일 자산 관련 자료**, 최소 25/29 미달.
- 2018 구간: **예**. 정확한 월별 행 coverage 및 각 거래소별 시작·종료시점은 파일 metadata에서 확인하지 않았다.
- 2022 구간: **없음**, 필수 12개월 불충족.
- 단일 venue 동일성: 여러 CEX를 합쳐 얻는 조건이므로 **불충족**.
- CC0 라이선스가 있더라도 날짜와 fixed-29 결함을 보완하지 못한다. 기존 gate는 변경하지 않는다.

## 실행·결과

- Zenodo 공개 레코드의 저자 소속, description, 기간, asset scope 및 Rights metadata만 확인했다.
- Preview, README, RDS 파일, 데이터 행, 다운로드/API, shared ledger, backtest는 사용하지 않았다.
- 적격성 판정: **부적격**. 단일 자산·다중 venue 자료이며 2022 범위가 없다.

## 출처

- [Zenodo record 10215364 — Building trust takes time dataset](https://zenodo.org/records/10215364)
- [CC0 1.0 Universal](https://creativecommons.org/publicdomain/zero/1.0/)
