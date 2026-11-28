# MEXC 공식 시장자료 이용권 게이트

조사일: 2026-11-28 (Asia/Seoul)
판정: **MEXC 페이지에 spot chart data가 있어도, 공개 약관은 사전 서면 동의 없이 복사·다운로드·저장·가공을 허용하지 않는다. 사용권 게이트를 통과하지 못해 fixed-29 월별 metadata probe를 시작하지 않았다.**

## 확인한 공식 자료

- MEXC의 공식 `Cryptocurrency Price History Data Download` 페이지에는 Spot Chart Data와 Trading Pair, Daily/Monthly 간격 항목이 있다. 이는 MEXC가 역사 차트 자료를 제공하는 표면 경로가 있다는 증거다. 해당 화면에서 고정 29개 자산의 2018·2022 월별 파일 존재와 checksum은 입증되지 않는다.
- MEXC User Agreement의 지식재산/자료 조항은 사전 서면 동의 없이 서비스의 정보를 수정·복제·복사·다운로드·저장·재전송하거나 파생물을 만드는 행위를 금지하는 문구를 포함한다. 문구에 개인 비상업 연구 예외는 확인되지 않았다.
- 따라서 사용자가 개인 로컬 백테스트를 목적으로 하더라도 현재 공개 문서만으로 로컬 보관·가공 허가가 확인되지 않는다. 권리 조건을 건너뛰고 공개 심볼/월 파일을 확인하는 추가 metadata 수집도 진행하지 않았다.

## 고정 29개 게이트와 범위

- 단일 venue 기준은 29개 중 25개, 2018년과 2022년 각 12개월 완전성이다. 기준·분모는 고정했다.
- MEXC 페이지에서 고정 자산별 2018/2022 월 key 및 checksum을 조회하지 않았다. 따라서 coverage는 `0/29`가 아니라 **미측정**이며, 권리 게이트 실패로 `PASS` 판정은 불가하다.
- 계정·API key·API 호출·파일 다운로드·가격/체결행 접근은 없었다. 외부 공급자 snapshot을 MEXC 공식 데이터로 취급하지 않았다.

## 다음 단계

다음 source sweep은 기존 venue와 중복되지 않는 독립 공개 archive를 찾되, 공식 재사용 약관이 명백히 허용되지 않으면 월별 metadata probe에 진입하지 않는다. 고정 코호트·2018/2022·25/29 조건은 유지한다. 별도 사용자 승인 없이 데이터 구매나 외부 문의는 하지 않는다.

## 공식 출처

- [MEXC historical price data download page](https://www.mexc.com/market-data-download)
- [MEXC User Agreement](https://www.mexc.com/terms)
