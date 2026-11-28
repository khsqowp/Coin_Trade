# 사전등록 — Gate Spot 공식 공지 대체 pair 객체 커버리지

등록 시점: 2026-11-26. 목적은 고정된 CMC 2018-01-01 상위 30 코호트 중 기존 `*_BTC` pair에서 일부/전부 404였던 자산의 공식 공지상 대체 pair 월 객체 존재 여부를 확인하는 것이다. 수익 자료, 전략 성과, 주문장 데이터는 열지 않는다. 결과는 전략 시도 횟수에 포함하지 않으며 G 통과로 판정하지 않는다.

## 고정 대상 및 근거 기반 pair

기존 30자산 분모는 변경하지 않는다. Gate 공식 공지에 명시된 2018년 거래 pair만 다음 보충 점검에 쓴다.

| 자산 | 고정 대체 pair | 공식 근거 |
|---|---|---|
| TRX | TRX_USDT, TRX_ETH | 2018-05 Gate TRX 메인넷 전환 공지 |
| XLM | XLM_USDT, XLM_ETH | 2018-02 Gate 상장 공지 |
| NANO | NANO_USDT | Gate NANO/XVG 상장 공지 |
| XVG | XVG_USDT | Gate NANO/XVG 상장 공지 |

각 고정 pair에 대해 Gate 공개 archive `spot/candlesticks_4h`의 2018-01~12 및 2022-01~12 월별 URL에 HTTP HEAD만 요청한다(총 6 pair × 24개월 = 144 요청). 기록 필드는 요청 URL, UTC 실행시각, 상태 코드, Content-Length, 오류 문자열이다. 응답 본문은 받지 않는다. 기존 30자산 분모/결측을 그대로 유지하고, 결과를 본 뒤 다른 quote pair를 추가하지 않는다.

## 판정 기준

- URL별 결과를 모두 보존하고 중복 job이 없는지 확인한다.
- HTTP 200은 해당 월 archive 객체가 현재 존재한다는 뜻뿐이다. 봉 내용, 해당 월 거래, 거래 당시 PIT 상장 상태, 체결 가능성은 증명하지 않는다.
- 404는 고정한 pair/month 객체가 없다는 뜻뿐이며 자산의 미상장 증거로 확대하지 않는다.
- 응답 본문 0 byte를 유지한다. 가격행·성과·전략은 읽지 않는다.
- 어떤 결과도 기존 고정 pair matrix를 덮어쓰지 않는다. 별도 파일로 저장한다.

## 실행 전 경로 게이트

모든 결과는 `/Users/user/CODE/Coin_Trade/trading_data/external/crypto/gate/official_alt_pair_coverage_20261126/` 아래에만 저장한다. 모든 실행에 `TRADING_DATA_DIR=/Users/user/CODE/Coin_Trade/trading_data`를 지정한다. 데이터 생성 경로를 검증할 수 없거나 외부 저장 fallback이 있으면 실행을 중단한다.
