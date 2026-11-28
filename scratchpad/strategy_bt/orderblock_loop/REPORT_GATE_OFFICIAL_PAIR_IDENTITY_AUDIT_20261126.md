# Gate 공식 pair 식별 감사 — 초기 결과

확인일: 2026-11-26. 사전등록: `PREREG_GATE_OFFICIAL_PAIR_IDENTITY_AUDIT_20261126.md`. 이 보고서는 30개 자산 전수대사 완료본이 아니다. 공식 공지 검색에서 나온 일부 사례만 기록한다.

## 확인된 사실

1. Gate의 2017-10-14 공식 공지는 USDT 시장을 BTC, ETH, LTC, BCC, ZEC, DASH, QTUM에 추가했다고 적고, ETC_USDT 링크도 함께 제시한다. 따라서 고정 crosswalk에서 alt의 quote를 BTC로만 제한하면 공식적으로 입증된 USDT pair를 놓칠 수 있다. 다만 공지의 `BCC`가 당시 Bitcoin Cash를 가리키는지, CMC snapshot의 BitConnect(BCC)를 가리키는지는 이 문서에서 확인되지 않아 `ambiguous`로 둔다.
2. Gate의 2018-02-13 Stellar 공지는 XLM 거래 시작 시각을 명시하고 XLM_USDT, XLM_BTC, XLM_ETH 세 pair를 적는다. 이는 2018-01-01 snapshot 뒤에 확인된 상장 근거다. 기존 CMC 고정 코호트에서는 XLM을 제거하지 않으며, 이 공지만으로 1월 자료나 연속성을 주장하지 않는다.
3. Gate의 2018-04-05 Verge/Nano 공지는 XVG와 NANO에 각각 USDT와 BTC pair 링크를 제시한다. 이 또한 2018-01-01 뒤에 확인된 근거이므로 해당 자산의 1월 가용성을 증명하지 않는다.
4. Gate API v4 공식 문서는 현재 지원하는 spot pair 목록의 각 항목에 `sell_start`와 `buy_start` Unix timestamp 필드를 설명한다. 이는 현재 목록의 pair 시작 시각 메타데이터라는 잠재적 보조 경로다. 현재 문서는 상장폐지된 pair의 완전한 과거 목록이나 2018/2022 장기 OHLCV를 보증하지 않는다. 이 API endpoint를 호출하지 않았다.

## 30자산 코호트에 미치는 영향

- 기존 720-object probe는 사전 고정한 30개의 BTC quote 문자열을 검사한 결과로 유지한다. 이 보고서는 기존 pair mapping이나 응답 결과를 덮어쓰지 않는다.
- 확인된 공식 공지 일부만으로도 BTC-only pair 가정이 완전하지 않음이 드러났다. 또, Gate listing이 CMC snapshot 기준일 뒤였던 자산이 있어 단순히 pair 객체가 있다는 것과 snapshot 시점부터 거래 가능했다는 것을 구분해야 한다.
- `BCC`는 특히 ticker 문자열만으로 CMC의 BitConnect와 Gate 공지의 거래자산을 같은 자산이라고 볼 수 없는 식별 문제다. 원본 이름이 일치하지 않는 동안에는 Gate pair를 BitConnect 자료로 연결하지 않는다.
- 따라서 현 결과는 기존 30개 fixed cohort의 완전성을 입증하지 않고, Gate 2018/2022 두 해가 같은 30자산에서 연속 거래 가능했다는 주장도 지지하지 않는다. 오더블록 성과시험은 없으며 crypto 후보는 0/2다.

## Spot 자료와 perpetual 연구의 구분

이 교차대사는 Gate **spot** pair 이름에 관한 것이다. Gate의 2018-12-11 공식 perpetual FAQ는 EOS_BTC contract를 예로 들면서 그 계약은 당시 열리지 않았다고 표시한다. Gate가 XMR/USD와 XLM/USD perpetual 거래 개시를 공지한 시점은 2019-01-17이다. 따라서 2018 spot candle/trade archive를 perpetual OHLCV·funding의 대체 자료로 취급할 수 없다. 이 공지들은 Gate perpetual의 전체 계약 목록이나 전 심볼 최초 거래일을 완전하게 제공하지 않으므로, 그 이상을 추론하지 않는다. [2018 Gate perpetual FAQ](https://www.gate.com/pt/help/futures/futures/16695), [XMR/XLM perpetual listing](https://www.gate.com/es/announcements/article/16746).

## 추가 공식 공지 대사 — BCC identity 오류 확정

Gate의 2017-12-27 공식 Bitcoin Diamond 공지는 BCH의 당시 ticker를 `BCC`라고 명시하며, Gate가 그 BCH를 지원한 거래소 중 하나였다고 설명한다. 이로써 Gate 공지의 `BCC`는 Bitcoin Cash를 뜻한다. 반면 기존 CMC snapshot crosswalk은 순위 20의 이름을 BitConnect, ticker를 BCC로 고정했다. 따라서 `BCC_BTC`는 CMC BitConnect 행에 연결할 수 없고, BitConnect 가격 대신 Bitcoin Cash를 대입하는 것도 금지한다. [Gate 공식 공지](https://www.gate.com/ru/announcements/article/16323).

Gate의 2017-12-31 BitShares 공지는 BTS/USDT와 BTS/BTC pair를 모두 제시한다. 2017-10-14 공지는 BTC, ETH, LTC, BCC, ZEC, DASH, QTUM 및 ETC의 USDT pair를 안내한다. 이는 일부 BTC-only 고정 매핑에 대체 quote가 공식적으로 존재할 수 있음을 뒷받침하지만, 다른 고정 자산의 2018 거래 가능성·완전성·권리를 대신 증명하지 않는다. [Gate BTS 공지](https://www.gate.com/zh-tw/announcements/article/16328), [Gate USDT 시장 공지](https://www.gate.com/id/announcements/article/16265).

**정정 범위:** 이미 수행한 BTC-pair 720-object 결과는 그 문자열들에 대한 객체 주소 확인으로만 보존한다. 자산 단위 coverage 결과로 확대해석하지 않는다. 특히 `BCC_BTC` 응답 0건은 BitConnect의 Gate 미상장을 입증하지 않는다. 단지 해당 잘못된 ticker mapping의 객체가 없었다는 뜻이다. 새 BTC/USDT crosswalk과 월별 객체 검사는 별도 사전등록 없이 시작하지 않는다.

## 고정 30자산별 공식 근거 상태 — 현재까지 검색한 공지 기준

아래 표는 전수 부재를 주장하지 않는다. `미확인`은 이번까지 확인한 공식 공지 검색 결과에서 올바른 자산 identity와 pair 시점을 함께 고정하지 못했다는 뜻이다. `기준일 전`은 공지상 2018-01-01 전에 pair 증거가 있고, `기준일 후`는 이후 공지에서만 pair를 확인했다는 뜻이다.

| CMC 고정 자산 | 현재 확인 상태 | 공식 근거 메모 |
|---|---|---|
| BTC | 기준일 전 | 2017-10 Gate USDT market notice |
| XRP | 미확인 | 2017-12 공지는 XRP 입출금 개발을 언급하지만 pair를 이 검색에서 확인하지 못함 |
| ETH | 기준일 전 | 2017-10 USDT market notice |
| Bitcoin Cash (BCH) | 기준일 후 | 2018-11 BCH_USDT, BCH_BTC 거래 링크 |
| ADA | 기준일 후 | 2018-08 Gate 공지에 ADA_BTC, ADA_USDT trade links |
| LTC | 기준일 전 | 2017-10 USDT market notice |
| IOTA (MIOTA) | 미확인 | Gate 공식 ticker/base identity의 연결 증거를 찾지 못함 |
| NEM (XEM) | 기준일 후 | 2020-12/2021-02 Gate 공지에서 XEM/USDT, XEM/ETH spot market 링크 |
| Stellar (XLM) | 기준일 후 | 2018-02 XLM_USDT, XLM_BTC, XLM_ETH 거래 시작 공지 |
| DASH | 기준일 전 | 2017-10 DASH_USDT notice |
| Monero (XMR) | 기준일 전 | 2017-12 XMR_USDT, XMR_BTC 공지 |
| NEO | 미확인 | 2017-12 공지에 출금 개발 상황은 있으나 pair 자체는 확인하지 못함 |
| EOS | 미확인 | 공식 spot pair 시작일·pair 문자열 미확인 |
| Bitcoin Gold (BTG) | 기준일 후 | 2025 Gate delisting 공지에서 BTG_USDT spot market; 최초 상장일 미확인 |
| QTUM | 기준일 전 | 2017-10 QTUM_USDT notice |
| Nano (NANO) | 기준일 후 | 2018-04 NANO_USDT, NANO_BTC 공지 |
| TRON (TRX) | 기준일 후 | 2018-05 TRX_USDT, TRX_ETH 공지; token migration 시점 자료 |
| Ethereum Classic (ETC) | 기준일 전 | 2017-10 USDT market notice의 ETC_USDT 링크 |
| Lisk (LSK) | 미확인 | 공식 spot pair 근거 미확인 |
| BitConnect (CMC ticker BCC) | identity 불일치 | Gate `BCC`는 BCH 당시 ticker로 확인; 같은 자산으로 매핑 금지 |
| ICON (ICX) | 기준일 후 | 2021-04 Gate 공지에서 ICX_USDT, ICX_ETH spot market 링크 |
| Verge (XVG) | 기준일 후 | 2018-04 XVG_USDT, XVG_BTC 공지 |
| BitShares (BTS) | 기준일 전 | 2017-12-31 BTS_USDT, BTS_BTC 공지 |
| OmiseGO (OMG) | 미확인 | 현 검색의 OMG USDT 결과는 2020 perpetual 계약으로 spot 자료 아님 |
| Zcash (ZEC) | 기준일 전 | 2017-10 ZEC_USDT notice |
| Ardor (ARDR) | 미확인 | 공식 spot pair 근거 미확인 |
| Stratis (STRAT) | 미확인 | 공식 spot pair 근거 미확인 |
| Populous (PPT) | 미확인 | 공식 spot pair 근거 미확인 |
| Tether (USDT) | 방향 미입증 | 기존 crosswalk의 USDT_BTC는 미확인; Gate 2017 공지에서는 역방향 BTC_USDT를 확인 |
| Waves (WAVES) | 미확인 | 현재 검색된 WAVES/USDT 언급은 최근 자료이며 2018 spot pair를 증명하지 않음 |

현 검색에서 9개 자산의 기준일 전 pair 근거, 9개의 기준일 후 pair 근거, 1개의 identity 불일치, 1개의 pair 방향 근거 공백이 확인됐다. 나머지 10개는 이 감사 범위에서 미확인이다. 이는 Gate에 해당 pair가 절대 없었다는 증거가 아니다. 공식 공지 자료만으로는 기존 30자산 crosswalk을 완성하지 못했으며, 다음 단계는 각 미확인 자산의 공식 listing/delisting 기록을 가격자료와 독립적으로 계속 조회하는 것이다.

후속 검색에서 NEO는 2020 margin pair, OMG·LSK는 perpetual pair, ARDR는 2023 perpetual pair 근거만 확인되어 spot 증거로 세지 않았다. Populous(PPT)의 현재 Gate 페이지에는 거래 미상장 표시가 있지만 과거 2018 상태를 입증하지 않는다. 이 때문에 해당 자산들은 여전히 `미확인`으로 둔다.

검색 결과 도구는 Gate 커뮤니티 게시물의 현재 가격 숫자를 일부 무관한 snippet에 함께 표시했다. 가격 숫자는 저장·인용·자산 선택·전략 판단에 사용하지 않았다. 이 검토에서 검색한 근거는 공식 공지/API 문서다.

## 수행하지 않은 작업과 다음 조치

가격·수익 행, 월별 archive 객체, archive 파일 내용을 열지 않았다. 외부 API endpoint 호출, 계정/API key, 다운로드, ledger 접근·기록, 백테스트도 하지 않았다. 이 보고서 단계에서 진행한 것은 공식 공지 및 API 문서 검색뿐이다.

다음은 같은 30개 자산 각각에 대해 Gate 공식 공지에서 이름·ticker·spot pair·시각을 먼저 대사하는 것이다. 근거가 없는 자산은 미확인, ticker/리브랜딩이 겹치는 자산은 모호로 남긴다. 그 전수 crosswalk과 새 pair availability probe는 별개 단계이며, 새 probe는 출처 기반 pair 목록과 범위를 별도 사전등록한 뒤에만 수행한다. 2022년 delisting/cash-recovery와 동일 코호트 커버리지는 별도 게이트로 남는다.

## 공식 출처

- Gate, “USDT markets are listed”, 2017-10-14: https://www.gate.com/id/announcements/article/16265
- Gate, “Stellar(XLM) and Mobius(MOBI) are listed on gate.io”, 2018-02-13: https://www.gate.com/pt-br/announcements/article/16371
- Gate, “gate.io listed Verge(XVG) and Nano (NANO)”, 2018-04-05: https://www.gate.com/vi/announcements/article/16425
- Gate, Bitcoin Diamond 공지에서 BCH의 당시 `BCC` ticker를 설명, 2017-12-27: https://www.gate.com/ru/announcements/article/16323
- Gate, BitShares 거래 pair 공지, 2017-12-31: https://www.gate.com/zh-tw/announcements/article/16328
- Gate, Monero 거래 pair 공지, 2017-12-29: https://www.gate.com/zh/announcements/article/16327
- Gate, Cardano 지갑 통합 및 거래 링크, 2018-08-22: https://www.gate.com/uk/announcements/article/16608
- Gate, TRON token migration 및 거래 링크, 2018-05-03: https://www.gate.com/pt-br/announcements/article/16423
- Gate, Bitcoin Cash 거래 pair 공지, 2018-11-14: https://www.gate.com/announcements/article/16670
- Gate, XEM spot market links, 2020-12-15: https://www.gate.com/ja/announcements/article/18582
- Gate, ICON spot market links, 2021-04-07: https://www.gate.com/id/announcements/article/20190
- Gate, BTG_USDT spot delisting notice, 2025-03-26: https://www.gate.com/zh/announcements/article/44102
- Gate, Populous(PPT) current trading status page (not historical evidence): https://www.gate.com/price/populous-ppt
- Gate, 2018-12-11 perpetual FAQ: https://www.gate.com/pt/help/futures/futures/16695
- Gate, XMR/XLM perpetual listing, 2019-01-17: https://www.gate.com/es/announcements/article/16746
- Gate API v4, `GET /spot/currency_pairs` documentation: https://www.gate.com/docs/apiv4/index.html
