# 사전등록 — Gate 공식 공지 기반 2018 고정 코호트 pair 식별 대사

등록 시점: 2026-11-26. 범위는 공식 문서 대사만이다. 가격·수익·월별 객체 결과를 조회하지 않는다.

## 질문

기존 `PREREG_GATE_SPOT_CMC201801_TOP30_OBJECT_MATRIX_20261126.md`가 고정한 CMC 2018-01-01 상위 30자산의 Gate spot pair 이름이 공식 Gate 공지에서 확인되는가? 같은 자산에 BTC quote 외 USDT quote가 공식적으로 존재했는가?

이 검토는 이미 수행한 720개 BTC-pair 월별 HEAD 결과를 수정하거나 재해석하지 않는다. 코호트는 기존 30개 그대로 고정한다. 현재까지 일부 공식 공지에서 다른 pair가 확인된 사실은 조사 동기일 뿐, 객체 가용성이나 전략 성과를 보지 않고 식별 규칙을 고정한다.

## 자료와 기록 방법

- Gate 공식 공지·공식 API 문서만 검색한다. 검색 query, 문서 URL, 게시 시각, 정확한 자산 이름/ticker, 문서에 적힌 pair 문자열을 기록한다.
- 각 자산의 동일성은 공식 공지의 자산 이름/ticker가 기존 CMC 30자산과 직접 대응할 때만 `confirmed`로 표기한다. 리브랜딩·ticker 재사용·토큰 스왑 가능성이 있으면 별도 `ambiguous`로 둔다.
- Pair는 해당 공지에서 실제 spot 거래 가능하다고 명시된 문자열만 기록한다. 공지의 일반 trade 링크, 현재 API 예시, 이후 생긴 pair는 2018 pair 증거로 세지 않는다.
- 증거 날짜를 CMC snapshot date `2018-01-01` 기준으로 나눈다. 기준일 이전에 확인된 pair는 `pre-snapshot`; 이후 pair는 `post-snapshot`; 날짜를 특정할 수 없으면 `date-unknown`이다.
- CMC membership·순위·과거 가격, archive URL/상태/Content-Length, 파일 내용, 봉·수익 자료를 조회하지 않는다. API 호출·키/계정 생성·다운로드·장부 접근·백테스트를 하지 않는다.

## 사전 고정된 산출·판정

- 30자산 각각에 대해 `asset identity`, `official pair evidence`, `announcement timestamp`, `evidence URL`, `quote asset`, `status`를 기록한다. 근거가 없으면 `unverified`; 충돌하면 `ambiguous`로 남긴다.
- 공식 근거가 확인된 대체 quote는 기존 BTC pair 결과를 지우거나 대체하지 않는다. 후속 metadata probe를 제안할 수 있는 별도 crosswalk 후보로만 표시한다.
- `pre-snapshot` pair 근거가 없는 자산은 시장이 없었다고 단정하지 않는다. 현재 확인 범위에서 증거가 없다는 뜻으로만 처리한다.
- 30개 중 몇 개가 확인되든 membership·성과·다중검정 분모를 바꾸지 않는다. 새 pair metadata probe가 필요하다고 판단되면 해당 probe를 별도 사전등록한 뒤 수행한다.

## 중단 조건

자료가 공식 출처가 아니거나 동일 자산 여부가 모호하면 추정 매핑을 하지 않는다. 검색 결과에 가격·수익값이 노출되면 그 값을 전략 선택에 사용하지 않으며 보고서에 노출 사실을 기록한다. 기존 BTC-pair probe에 대한 사후 코호트 변경은 금지한다.
