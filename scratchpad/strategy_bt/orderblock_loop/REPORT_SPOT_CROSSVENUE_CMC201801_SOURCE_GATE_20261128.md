# Binance·Gate 혼합 현물 source gate — metadata-only 결과

## 판정

새로 사전등록한 Binance·Gate 현물 조합은 **이 실행에서 source gate를 통과하지 못했다**. 기준은 기존 고정 CMC 2018 분모 29개 중 25개였고, 사전 확인된 결합 coverage는 19/29였다. 추가 Binance 조회 두 건이 모두 `URLError`로 끝나 정확한 파일 상태가 미확인되었다. 오류를 파일 부재로 해석하지 않으며, 사전등록 규칙에 따라 동일 URL을 재요청하지 않았다.

## 사전등록 및 기존 입력 근거

- 사전등록: [PREREG_SPOT_CROSSVENUE_CMC201801_SOURCE_GATE_20261128.md](PREREG_SPOT_CROSSVENUE_CMC201801_SOURCE_GATE_20261128.md)
- 측정 전 사전등록 UTF-8 문서 SHA-256: `621a342193cf20b4d1cc787548c7d3edf54fc0c4a8480397bf8be1aa7311e71e`.
- Gate BTC-quote 현물 4h 기존 월별 객체 matrix에서 고정 코호트 후보 중 18개가 2018·2022 각각 12/12월이었다. 해당 matrix는 `trading_data/external/crypto/gate/spot_ada_btc_4h_2018_2022_qa/CMC201801_TOP30_MATRIX_SUMMARY.json`에 있으며, 파일명·월별 객체 count만 입증한다.
- Binance Spot BASEBTC 기존 보고서는 11개 pair의 2018·2022 완전 ZIP/checksum status 200, 네 pair의 특정 월 ZIP 404, 13 pair 미조회를 기록한다. Binance 완전 11개 중 Gate 18개와 겹치지 않는 고유 자산은 XLM 하나다. 결합 source-complete 기준값은 따라서 19/29다. 근거: [Binance BASEBTC HEAD 결과](REPORT_BINANCE_VISION_BASEBTC_HEAD_COVERAGE_20261128.md).
- Gate의 18개 완전 pair와 Binance의 11개 완전 pair는 spot BTC-quote 자료다. 이는 USD-M perpetual 주문장·펀딩·체결 결과를 대체하지 않는다. 이번 검사는 별도 spot 경로다.

## 신규 요청 및 fail-fast 결과

- 사전등록된 고정 순서의 첫 두 Binance pair `XVGBTC`, `ARDRBTC`에 대해 각 pair의 첫 예정 key인 2018-01 1h ZIP에 metadata-only HEAD를 보냈다. 두 요청 모두 Python `urllib.error.URLError`로 끝났고 HTTP status를 받지 못했다. 예외의 하위 원인은 출력하지 않았으므로 DNS, 연결 또는 다른 구체 원인을 단정하지 않는다.
- ZIP 요청이 오류로 미확인되어 두 pair의 `.zip.CHECKSUM` 요청은 보내지 않았다. 나머지 월·심볼도 사전등록의 두 비완전 pair fail-fast 기준에 따라 요청하지 않았다. 총 외부 요청은 2건이고 ZIP 본문 GET·다운로드는 0건이다.
- 두 pair는 `unverified`이며 404/객체 부재가 아니다. 두 결과 모두 고정 source-complete 수에 포함할 수 없다. 이 실행의 확인된 결합 수는 19/29다. 남은 다섯 후보가 모두 성공한다고 가정해도 이번 실행에서 증거로 셀 수 있는 최대치는 24/29로, 25/29 threshold에 못 미친다. 따라서 이 사전등록 실행은 fail-closed `FAIL/UNVERIFIED`다.

## 범위와 다음 단계

- 가격행, 실제 ZIP/checksum 본문, 로컬 manifest 행, `TRAIN_TRIALS.csv` 행을 열지 않았다. 다운로드, API key/account, 백테스트, 테스트, ledger write, 수정 또는 commit/push는 하지 않았다.
- 이번 `FAIL/UNVERIFIED`는 이 고정 Binance·Gate spot route와 현재 관측에 한정된다. 두 URL의 실제 상태나 Gate 자료의 장기 로컬 보관권을 확정하지 않는다.
- 전략 실험 전환은 아직 허용되지 않는다. 다음 데이터 route는 새 가설과 사전등록이 필요하다. route가 coverage 기준을 넘더라도 Gate 보관·연구 이용권, 선택한 자산의 전체 연도/실제 candle 연속성, PIT, 2026-06-01 이후 고정 TEST, 비용·통계·미사용 자산·forward 게이트를 별도로 통과해야 한다.
- 후보는 계속 코인 오더블록 0/2, 한국주식 0/2, 미국주식 0/2다.
