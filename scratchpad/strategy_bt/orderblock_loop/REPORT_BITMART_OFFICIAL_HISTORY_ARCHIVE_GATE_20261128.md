# BitMart 공식 역사자료 archive 선별 결과

조사일: 2026-11-28 (Asia/Seoul)
판정: **2018·2022 고정 코호트에 쓸 공식 월별 정적 archive를 확인하지 못했다. source gate 미통과.**

## 공식 자료 확인

- BitMart 공식 Spot API 문서는 공개 market-data API를 설명하고 candle/kline 기능을 제공한다. 이번 조사에서는 API를 호출하지 않았다.
- 공식 도움말에서 확인된 파일 export는 로그인한 사용자의 본인 주문·체결 기록이다. 이는 거래소 전체의 과거 월별 OHLC·체결 아카이브가 아니다.
- 공식 공개 자료에서 2018·2022년 월별 정적 archive key 목록이나 checksum sidecar 규칙을 찾지 못했다. 따라서 fixed-29 metadata gate로 진입할 경로가 확인되지 않았다.
- BitMart의 공식 공지는 2026-08-26부터 거래 운영을 중단하는 절차와 2027-01-31 거래 종료 계획을 안내한다. 이는 사용자 개인 기록 접근 안내이며, 공개 시장자료 archive의 장기 유지 약속이 아니다.

## 판정과 경계

고정 분모는 29개, 요구 문턱은 단일 venue 25/29, 연도별 12개월이다. 해당 venue가 월별 공개 key·checksum과 개인 연구/로컬 보관 권리를 제공하는지 확인되지 않아 분자는 계산하지 않았으며 `PASS`는 불가하다. 거래소 운영 종료 공지를 이유로 기존 자료를 삭제하거나 다른 venue 자료와 대체하지 않는다.

이번 회차에서 계정·API key·API 호출·파일 다운로드·가격 및 체결 행·공유 장부는 접근하지 않았다. 외부 업체의 BitMart snapshot을 공식 BitMart archive로 취급하지 않았다.

## 다음 단계

아직 검토되지 않은 독립 거래소의 공식 정적 archive 명부를 계속 찾는다. 시장자료 재사용 약관이 모호하거나 사전 동의를 요구하면 월별 key probe 전 단계에서 중단한다. fixed-29, 2018/2022, 25/29 기준을 유지한다.

## 공식 출처

- [BitMart Spot API documentation](https://developer-pro.bitmart.com/en/spot/)
- [BitMart help center: exporting personal contract order records](https://www.bitmart.com/en-US/support/articles/28421981478683/28423348205851/26057220788763)
- [BitMart official notice on orderly cessation of trading](https://bitmart.zendesk.com/hc/en-us/articles/53544595916059-Important-Notice-Regarding-the-Orderly-Cessation-of-BitMart-Operations)
