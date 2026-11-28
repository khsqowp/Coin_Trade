# Poloniex 공식 역사 archive 선별 결과

조사일: 2026-11-28 (Asia/Seoul)
판정: **고정 29개 기준을 평가할 공식 2018·2022 월별 정적 archive를 확인하지 못했다. source gate 미통과.**

## 공식 자료 확인

- Poloniex 공식 Spot API 문서는 public HTTP endpoints가 market data 읽기에 쓰인다고 설명하고, Candles 및 Trades endpoint를 명시한다. 이는 API 인터페이스 자료이며 정적 archive manifest가 아니다.
- Poloniex 공식 안내의 account export는 사용자의 개인 거래 내역을 다운로드하는 기능이다. 이는 모든 거래소 시장의 공개 월별 이력과 구별된다.
- 따라서 계정 export의 자료를 시장 전체 데이터로 오인하지 않았다. API 조회, 계정 로그인, 파일 다운로드를 하지 않았다.
- 외부 historical-data 공급자에 있는 Poloniex 자료는 이 거래소 공식 원천의 증거로 세지 않았다. 발견된 Tardis 문서는 그 자체의 수집·제공 자료라고 설명하며, 공개 요약상 Poloniex 수집 구간이 2020-07-01부터여서 2018 gate를 충족하지 않는다.

## 고정 G와의 대조

이 회차에서 Poloniex의 동일 fixed-29 asset identity, 2018·2022 각각의 12개월 공식 static keys, checksum sidecar, 데이터의 내부 연구·장기 저장 권리를 함께 확인하지 못했다. 따라서 coverage numerator는 0으로 계산한 것이 아니라 **미측정**이며 `PASS`는 불가하다. 거래소별 문턱 25/29를 낮추거나 외부 공급자와 합쳐 세지 않는다.

## 다음 회차

다음으로는 기존 venue 목록과 중복되지 않는 거래소의 공식 archive 명부 또는 별도의 공개 학술 snapshot을 찾아, 파일이 공개됐다는 사실과 개인 연구·로컬 저장권을 각각 확인한다. 2018/2022 동일 고정 코호트와 25/29 요구는 유지한다. 유료 자료, 계정, API key, 다운로드, 가격행 조회 및 공유 장부는 사용하지 않는다.

## 공식 출처

- [Poloniex Spot API Introduction](https://api-docs.poloniex.com/spot/)
- [Poloniex public market data endpoints](https://api-docs.poloniex.com/spot/api/public/market-data)
- [Poloniex transaction history export instructions](https://www.poloniex.com/announcement/360055855453)
