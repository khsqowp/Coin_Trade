# Crypto.com Exchange 공식 시장자료 사용권 게이트

조사일: 2026-11-28 (Asia/Seoul)
판정: **시장자료를 내려받거나 저장·가공하는 권리는 사전 서면 동의 조건에 묶여 있다. 공식 문서에서 월별 고정 코호트 archive도 확인하지 못해 추가 조회를 시작하지 않았다.**

## 공식 자료와 권리

- Crypto.com Exchange API 문서는 public REST/WebSocket market data를 제공한다고 설명한다. 이번 회차는 API 요청을 하지 않았으며, API 문서만으로 2018년·2022년 월별 정적 파일 archive의 존재를 증명할 수 없다.
- Crypto.com Exchange 약관은 Exchange Materials에 시장자료를 포함하고, 이를 다운로드·복사·복제·수정·파생·저장하는 행위에 사전 서면 동의를 요구한다. 개인 비상업 연구나 로컬 반복 백테스트 예외는 확인되지 않았다.
- 공식 거래기록 export 자료는 사용자 본인의 계정 활동에 대한 내보내기이므로 거래소 전체 시장자료로 취급하지 않았다.

## fixed-29 판정

분모 29개, 2018·2022 각 12개월, 단일 venue 25/29 기준은 변경하지 않았다. 약관의 권리 제한 때문에 월별 객체 key·checksum 조회 전에 중단했다. coverage는 **미측정**이며, 결과를 실패한 자산 수나 수익성으로 해석하지 않는다. 계정·API key·API 호출·가격/체결행·다운로드·공유 장부는 사용하지 않았다.

## 공식 출처

- [Crypto.com Exchange Terms and Conditions](https://static2.crypto.com/exchange/assets/documents/tnc.pdf)
- [Crypto.com Exchange API](https://exchange-docs.crypto.com/exchange/v1/rest-ws/index.html)
- [Crypto.com Exchange transaction history export](https://help.crypto.com/en/articles/4837927-how-do-i-export-my-transaction-history-exchange)
