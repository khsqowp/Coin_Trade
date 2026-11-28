# 2018 코인 파생상품 공식 데이터 경로 추가 점검 — 2026-11-28

## 결론

이번 공식 문서 점검에서 기존의 30자산·2018/2022 기준을 열 수 있는 새로운 파생상품 자료 경로는 입증되지 않았다. OKX 보관소의 명시적 OHLC 및 펀딩 시작일은 2018년보다 늦고, Bybit는 공개 역사자료와 과거 캔들 조회 기능은 안내하지만 2018년 보관 범위·당시 종목 코호트를 공개 문서로 입증하지 못했다. BitMEX의 공식 발표는 XBT 무기한 계약이 2016년 출시됐고 ETHUSD 무기한이 2018-08-03 추가됐음을 확인하지만, 30개 심볼 요건 충족의 근거가 아니다.

## 공식 출처에서 확인한 사실

| 거래소 | 확인된 공식 설명 | 2018/2022 고정 기준에 대한 판정 |
|---|---|---|
| OKX | 공개 역사자료 페이지는 체결 이력 2021-09부터, OHLC 캔들 2023-07부터, 무기한 펀딩 2022-03부터 제공한다고 표시한다. [OKX Historical market data](https://www.okx.com/en-us/historical-data) | 문서에 명시된 다운로드 구간으로는 2018년을 충족하지 못한다. |
| Bybit | 공식 개발자 페이지는 공개 OHLCV·체결 CSV 역사자료 다운로드를 안내한다. 공식 V5 문서는 선형·역선형 계약의 과거 mark-price kline 조회 endpoint와 시간 구간 입력을 제공한다. Bybit는 스스로 플랫폼을 2018년 3월 공식 출시했다고 설명한다. [Bybit Historical Market Data](https://www.bybit.com/en/derivative-activity/history-data), [Bybit Get Mark Price Kline](https://bybit-exchange.github.io/docs/v5/market/mark-kline), [Bybit milestones](https://www.bybit.com/en/learn/this-week-in-bybit/bybit-major-milestones) | 거래소 시작 시점이 2018-03이므로 2018년 1–2월을 포함한 완전한 2018 달력연도 자료 경로가 될 수 없다. 공개 설명만으로는 이후 2018년 고정 심볼 수, funding·거래 캔들의 심볼별 연속성도 입증되지 않는다. |
| BitMEX | 공식 게시물은 XBTUSD 무기한 계약이 2016-05-13 출시됐고 ETHUSD 무기한 계약이 2018-08-03 출시됐다고 명시한다. [XBTUSD launch](https://www.bitmex.com/blog/site-announcement/2432), [ETHUSD perpetual launch](https://www.bitmex.com/blog/announcing-the-new-ethusd-perpetual-contract) | 두 계약의 출시일 증거는 30개 2018 코호트 증거가 아니다. 전체 당시 계약 목록·연속 OHLC·펀딩 및 권리는 별도 미확인이다. |

## 연구 판단

- 기존 목표의 표본·시장 조건을 낮추지 않는다. 지금 단계에서 위 거래소 데이터를 새 코인 전략 성과의 근거로 쓰지 않는다.
- Bybit의 공개 archive 안내는 추가 조사 우선순위로 남길 수 있으나, 정식 데이터 적격성 게이트를 열려면 archive의 cutoff-safe 파일 목록/범위와 계약별 2018·2022 월별 완전성, 역사적 상장 코호트, funding 또는 해당 전략이 필요로 하는 비용 자료, 저장·연구 권리를 모두 입증해야 한다.
- 과거 시장의 정적 상장 목록만으로 생존편향이 제거됐다고 보지 않는다. 이후 상장된 계약을 2018 유니버스에 소급 추가하지 않는다.
- 현물 Binance·Gate 결과와 파생상품 결과를 서로 대체하거나 합산하지 않는다.
- 이번 조사로 전략 실행·백테스트는 0건, 가격 데이터 다운로드는 0건, 공유 장부 접근·기록은 0건이다.

## 저장·경로·검증 경계

- 이 보고서는 `/Users/user/CODE/Coin_Trade/scratchpad/strategy_bt/orderblock_loop/` 아래에만 둔다. 가격·체결 데이터나 캐시를 만들지 않았다.
- 데이터 경로 규칙은 기존 `AGENTS.md`, `CODEX.md`, `CLAUDE.md`, `docs/STORAGE_RULES.md`에 이미 기록되어 있다. 폐기된 위치의 존재 여부·내용·작성자는 확인하지 않았다.
- 정규 경로 helper 합성 테스트: `TRADING_DATA_DIR=/Users/user/CODE/Coin_Trade/trading_data`를 지정해 `test_research_paths.py` 실행, **8/8 통과**. 테스트는 승인된 권한으로 정규 저장소 데이터 디렉터리 안에만 잠시 합성 fixture를 생성하고 정리했다.
- 외부 자료는 공개 공식 페이지의 설명만 읽었다. 계정·API key·private API·데이터 다운로드를 사용하지 않았다.
