# Coinbase Exchange 공개 캔들 API 데이터 경로 게이트

확인일: 2026-11-28 (Asia/Seoul)
범위: Coinbase Developer Documentation과 Market Data Terms 공개 문서만 read-only 검토. API 요청·데이터 다운로드·계정·키는 사용하지 않았다.

## 판정

Coinbase Exchange REST 캔들은 새로운 공식 현물 데이터 lead지만, 기존 고정 29자산 전략의 2018·2022 완전성과 현행 사용권 범위를 증명하지 못했다. 현재 데이터 gate는 닫고 실제 전략 입력으로 사용하지 않는다.

## 기술 범위

- 공식 endpoint `GET /products/{product_id}/candles`는 timestamp, low, high, open, close, volume 캔들을 반환한다.
- 허용 granularity는 60·300·900·3600·21600·86400초이며 요청당 최대 300 candle이다. 더 긴 구간은 여러 요청이 필요하다.
- 공식 문서는 historical rates가 불완전할 수 있고 거래가 없던 구간은 게시되지 않는다고 경고한다. 따라서 endpoint 설명만으로 2018·2022의 연속된 1h series나 25/29 고정코호트를 입증할 수 없다.
- 현재 설명은 제품별 상장/폐지 과거 상태, 상폐자산의 잔존 가격, 최종 전환·청산 회수값을 보증하지 않는다.

## 이용권 범위와 미해결 점

- Market Data Terms §2는 개인·연구 목적의 제한적·취소 가능한 이용권을 부여한다고 적고, §1은 data package별 범위를 사용 전에 확인하라고 요구한다. §7은 상품에 적용되는 비용을 따르게 한다.
- 이 약관이 public unauthenticated Exchange REST candles에 어떻게 적용되는지, 현재 해당 feed가 무료 개인 연구 패키지인지, 로컬 장기보관·반복 backtest가 허용되는지는 문서만으로 특정되지 않았다.
- §3은 Market Data 및 파생물을 제3자에게 재배포하는 것을 제한하고, 특정 금융상품 benchmark로 쓰는 것을 제한한다. §3.5는 Market Data를 AI·ML 모델, 알고리즘, agent 등의 개발·훈련·검증·개선 및 AI 기술 관련 연구에 사용하는 것을 금지한다. 현재 이 연구가 해당 제한에서 면제된다고 단정하지 않는다.
- 별도 약관 해석을 얻기 위한 Coinbase 연락은 하지 않았다.

## 다음 허용 단계

공식 문서가 Exchange REST public candles를 개인 비생산 연구에 무료로 사용할 수 있고, 로컬 보관 및 자동화된 과거 백테스트를 허용한다고 명확히 보여주는지 계속 문서로 확인한다. 그 전에 API 호출·계정/키 생성·다운로드·데이터 행 열람·전략 테스트를 하지 않는다. 추후 이 데이터 경로가 허용돼도 기존 Binance BASEBTC 코호트와 합산하거나 대체하지 말고 독립된 venue/quote 사전등록을 먼저 고정한다.

## 출처

- Coinbase, [Get product candles](https://docs.cdp.coinbase.com/api-reference/exchange-api/rest-api/products/get-product-candles), 300 candle cap 및 incomplete/no-tick 경고.
- Coinbase, [Market Data Terms of Use](https://www.coinbase.com/legal/market_data), 최신 업데이트 표시 2026-08-07, §§1–3, 7.

## 검증 기록

- 공개 공식 문서만 열람했다. URL·coverage metadata 요청도 하지 않았다.
- 가격행/API/다운로드/키/계정/장부/backtest: 수행하지 않았다.
- 보고서 저장 경로: `/Users/user/CODE/Coin_Trade/` 내부.
