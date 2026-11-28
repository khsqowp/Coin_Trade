# 미장 PIT 가격 데이터 공개 경로 추가 점검 — 2026-11-27

## 판정

S&P 500 범위에서는 일별 PIT 구성 이력과 구성 종목 가격을 결합했다고 주장하는 공개 자료가 발견됐다. 그러나 공개 저장소라는 사실과 무료 다운로드가 데이터 재사용 허가를 뜻하지 않는다. 저장소가 라이선스를 명시했는지, 데이터에 포함된 CRSP 파생 부분을 개인 로컬 연구에 재사용할 권리가 있는지 확인되지 않아 다운로드·사용 승인하지 않았다.

## 발견 내용

- `Johnbrick123/sp500-data` README는 1970년부터 S&P 500의 일별 구성원과 가격을 제공한다고 주장한다.
- 그 설명에 따르면 1996년 이후 자료는 CRSP와 다른 공급자 또는 아카이브를 대조했고, 1970–1995 구간의 구성원·가격은 CRSP 자료에서 가져왔다. 오래된 구간에는 OHLCV가 없다고 설명한다.
- README에는 `membership_intervals.parquet`, `prices.parquet`, 상장폐지/기업행위 관련 검증에 대한 설명이 보인다. 다만 이는 제공자 자체의 주장으로, 이번에는 산출물·코드·행 데이터를 검증하지 않았다.
- 공개 검색 결과와 GitHub README 조회만으로 데이터 이용허락 텍스트를 확인하지 못했다. 원자료 중 CRSP에서 나온 가격·구성 이력은 저장소 작성자가 공개했다는 이유만으로 재사용 가능하다고 볼 수 없다.

## 연구 기준과의 관계

- 본 자료는 미국 전체 거래소의 PIT 코호트가 아니라 S&P 500으로 제한된 후보 경로다. 별도 고정 S&P 500 전략을 사전등록하면 연구 범위를 정의할 수 있지만, 현재 미국 후보의 종목군 기준을 이 결과에 맞춰 사후 변경하지 않는다.
- 2018년과 2022년 구성·가격 완전성, 상폐/합병의 실제 현금·주식 정산 처리, 2026-06-01 cutoff, 데이터별 사용권과 독립 가격 검증이 아직 확인되지 않았다.
- 따라서 G 게이트는 닫혀 있고, 미장 통과 후보 수는 변하지 않는다.

## 실행 범위

- 저장소 README 및 공개 웹 검색 결과만 확인했다. 파일·데이터셋 다운로드, Git clone, 계정 생성, API 키 발급, 구매, 제공자 연락, 백테스트는 하지 않았다.
- 다음 단계는 데이터 파일을 받기 전에 저장소의 명시적 데이터 라이선스와 각 원자료 공급자의 재사용 조건을 문서로 확인하는 것이다. 권리와 고정 PIT 범위가 확인되기 전에는 해당 자료를 G 연구 입력으로 사용하지 않는다.

## 출처

- [S&P 500 PIT 가격 저장소 README](https://github.com/Johnbrick123/sp500-data/blob/main/README.md)
- [CRSP 미국 주식 데이터베이스 공식 설명](https://indexes.morningstar.com/research-data-products/crsp-us-stock-databases)
- [GitHub의 저장소 라이선스 안내](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/licensing-a-repository)
