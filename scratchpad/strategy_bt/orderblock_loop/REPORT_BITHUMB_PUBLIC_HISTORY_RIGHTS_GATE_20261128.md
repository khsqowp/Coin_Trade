# Bithumb 공개 역사자료 권리 게이트 — 2026-11-28

## 판정

**데이터 게이트 미통과, fixed-29 coverage 미측정.** 저장소의 기존 source-report 목록 및 `data_sources/CRYPTO_SOURCES.md`에서 Bithumb에 대한 별도 역사자료 게이트 보고서를 찾지 못해 새 후보로 골랐다. 공식 API 문서는 일봉 캔들 조회를 제공하지만, 공식 API 약관에서 확인 가능한 문구는 API를 통해 얻은 시장가격·계정·정산 등 정보를 다른 사람에게 이전하지 못하게 한다. 개인 연구용 장기 로컬 저장·가공 권한은 명시적으로 확인하지 못했고, 현재 약관 본문도 이번 열람에서 표시되지 않았다. 따라서 fixed-29 metadata 조회 전에 멈췄다.

## 공식 자료에서 확인한 범위

- 공식 API 문서는 `GET /v1/candles/days`가 지정 시장의 일봉 캔들을 반환한다고 설명한다. 한 요청의 최대 개수는 200이며, 응답 정렬은 최신에서 과거 순이다. 이는 API 자료 설명이며 과거 전체 월별 archive 또는 checksum manifest를 증명하지 않는다.
- 공식 API 이용약관 PDF는 시장가격·호가 정보 조회를 서비스 범위에 포함하고, API로 취득한 투자정보·시장가격·계정·정산·잔액 등의 데이터를 다른 사람에게 이전하는 것을 금지한다. 개인의 비상업 연구를 위한 반복 저장·가공·내부 백테스트 사용 허용 여부는 해당 조항만으로 확정할 수 없다.
- Bithumb의 현 API 약관 페이지를 열었으나 본문이 표시되지 않았다. 이용 가능한 PDF는 2018-10-18 발효 문서이므로 현재 약관 전체를 대표한다고 단정하지 않는다.
- 이 단계에서는 2018/2022 월별 키, 고정 29자산 심볼 매핑, 월별 연속성, checksum을 조사하지 않았다. 기존 25/29 및 양 연도 각 12/12 기준은 그대로이며 결과는 **미측정**이다.

## 실행·결과

- 공식 약관·API 문서만 읽기 전용으로 확인했다.
- API 호출, 계정 생성, 키 발급, 다운로드, 시장/심볼 listing, 가격·체결 행 조회, 공유 장부 접근, 백테스트는 하지 않았다.
- 적격 fixed-29 자산 수: **미측정**. 2018 coverage: **미측정**. 2022 coverage: **미측정**.
- 판정: **중단**. 개인 내부 연구용 저장·가공 권리와 합법적인 과거자료 접근 방식이 공식 문서로 확인되기 전에는 더 진행하지 않는다.

## 공식 출처

- [Bithumb 일봉 캔들 API 문서](https://apidocs.bithumb.com/v2.1.0/reference/%EC%9D%BCday-%EC%BA%94%EB%93%A4-%EC%A1%B0%ED%9A%8C)
- [Bithumb API 이용약관 PDF](https://www.bithumb.com/resources/data/20180911_bithumb_APIService_EN.pdf)
- [Bithumb API 약관 페이지](https://en.bithumb.com/member_operation/info_agree?key=info_api)
