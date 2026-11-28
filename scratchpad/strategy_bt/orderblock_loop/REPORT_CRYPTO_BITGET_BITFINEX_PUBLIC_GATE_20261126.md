# Bitget·Bitfinex 공식 crypto 자료원 게이트

기준일: 2026-11-26
목적: 기존 Binance/Gate/Kraken 조사 뒤 추가로 확인된 공식 공개 시장자료 경로의 2018/2022 적합성 및 연구권 범위를 평가한다.
접근 범위: 공식 문서만 검토했다. 다운로드, API 호출, 계정·키 발급, 데이터 행 열람, 장부 접근은 하지 않았다.

## 판정 요약

Bitget의 Download Center는 spot OHLCV 및 파생 계약 OHLCV/mark/index/trade/depth를 제공하고, 대부분 자료가 2018-01-01부터라고 설명하는 가장 유력한 새 lead다. 다만 2018 USDT-M perpetual은 없었고(2019년 출시), 고정 30자산의 spot 상장·상폐 이력, 2022 동일 cohort 완전성, 비용, bulk 보관·가공 권리를 확인하지 못했다. 가입에는 신원확인 절차가 필요하므로 이 단계에서 가입·로그인·다운로드는 하지 않는다. Bitfinex는 public OHLC API와 `FIRST_TRADE` 메타데이터 필드를 문서화하지만, 상폐 시장 보존·PIT 전체 universe·bulk research retention right를 확인하지 못했다.

## Bitget

- 공식 Download Center 문서는 pair별 spot OHLCV와 contract별 futures OHLCV, mark/index 계열, trades, depth 자료를 제시하고 자료가 “in most cases” 2018-01-01부터라고 설명한다. 이 문구는 개별 파일의 최소 날짜나 모든 시장의 연속성을 보증하지 않는다. [공식 데이터 다운로드 문서](https://www.bitget.com/legacy-docs/uta/data-download-center), [공식 다운로드 센터](https://www.bitget.com/data-download)
- Bitget의 연혁 자료는 USDT-M futures가 2019년에 출시됐다고 기록한다. 따라서 이 파생상품 자료는 2018 전체 고정 코호트를 충족하지 못한다. Spot 아카이브는 가능한 대안이지만 기존 전략의 short/funding/contract 실행 규칙에 맞는지는 별도 사전등록 없이 바꾸지 않는다. [Bitget 공식 연혁](https://www.bitget.com/activity-hub/8thanniversary)
- 2026-11-04 갱신 약관은 비상업 개인/내부 사용에 필요한 비독점 라이선스를 제공한다고 하면서, Bitget IP 권리의 복사·다운로드·보관·파생물 생성 제한과 크롤링/자동 수집 금지를 별도로 둔다. 더 구체적으로 “User-created IP Rights”를 약관에 따라 사용자가 만든 권리로 정의하고, 그 권리를 자동 양도하도록 한다. 데이터 다운로드 센터가 금지 조항의 예외인지, 로컬 전략·분석물이 양도 대상인지, 공개 raw files를 장기 보관할 수 있는지 문서만으로 확정되지 않는다. 가입에는 신원확인 절차가 필요하다. 이 검토에서는 가입·로그인·다운로드를 하지 않는다. [Bitget 이용약관](https://www.bitget.com/support/articles/360014944032-terms-of-use)

## Bitfinex

- 공식 public candles 문서는 시작/끝 시각과 최대 10,000개 레코드 제한을 설명한다. pair 구성 API 문서는 시장별 `FIRST_TRADE` 정보를 반환할 수 있다고 설명한다. [캔들 문서](https://docs.bitfinex.com/reference/rest-public-candles), [시장 설정 문서](https://docs.bitfinex.com/reference/rest-public-conf)
- 현재 pair의 `FIRST_TRADE` 필드는 과거 delisted pair를 포함한 전체 상장 universe를 자동으로 만들지 않으며, 공식 문서는 fixed CMC cohort의 2018·2022 전기간 coverage나 data retention/research license를 보장하지 않는다. [API requirements](https://docs.bitfinex.com/docs/requirements-and-limitations)

## 다음 단계

1. Bitget Download Center의 공개 문서에서 파일별 date coverage, historical delisted pair retention, access price/login requirement를 추가 확인한다. 개인 이용 라이선스와 자동화/IP 제한 및 User-created IP assignment 조항의 적용이 문서로 해소되지 않는 한 데이터 사용을 승인하지 않는다.
2. 공식 자료로 고정 cohort의 2018/2022 coverage matrix를 재구성할 수 있을 때만 별도 preregistration을 검토한다. Spot이 현 전략의 고정 execution model을 대체한다고 간주하지 않는다.
3. Bitfinex는 현재 공개된 문서로 historical delisted market inventory 및 권리 입증이 안 되므로, API 호출로 상태를 추정하지 않는다.

이 자료원 검토는 가격·거래 원시자료를 추가하지 않았고 전략 성과를 산출하지 않았다. 코인 orderblock G 후보는 0/2다.
