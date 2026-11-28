# 연구 회차 후속 — 출처 중복 대사와 신규 시장별 자료 screen (2026-11-28)

## 판정

새로 확인한 CoinDesk, Hyperliquid Zenodo, Blockmetric, 한국 KOSPI Zenodo, 미국 HF Data Library 경로는 기간·자산 범위·데이터 종류·사용조건 가운데 필수 항목을 충족하지 못했다. BitMEX, Coin Metrics, 한국 KOSPI feature panel, FinzData, MarketParquet은 앞선 저장소 보고서에서 이미 평가된 출처이므로 신규 discovery로 세지 않았다. SEC EDGAR/Form 25도 이벤트 보조자료이지 가격 패널이 아니다. 코인 오더블록·국장·미장 후보는 각 0/2다. 이는 전략 수익성 실패가 아니라 데이터 적격성 미통과다.

## 사전 고정 기준

기존 G 기준을 바꾸지 않았다. 2018·2022 구간, 고정 코호트와 기간별 완전성, PIT 구성, 상장폐지 이후 최종 회수액, 개인 연구·로컬 보관·가공 권리가 입증되어야 한다. 코인 오더블록은 역사 L2 호가 자료가 필요하다. 구매·계정·API 키·API 호출·다운로드·외부 문의를 하지 않았고 `TRAIN_TRIALS.csv` 및 가격 행도 열지 않았다.

## 출처별 결과

| 시장/출처 | 공개 자료에서 확인한 점 | 남은 차단 조건 | 판정 |
|---|---|---|---|
| 코인 — CoinDesk Data Order Book **(이번 회차 신규)** | 공급자 설명은 분당 전체 호가 스냅샷, 역사 L1/L2 업데이트, 스냅샷 보정 절차를 안내한다. 역사 L2 저장 시작은 2020-09이며 거래소별 차이가 있다고 명시한다. Trial은 API 또는 private server 방식이라고 안내한다. | 2018 데이터가 없다. 25/29 고정 코호트·2022 월별 연속성·개인 장기 보관/가공권·가격은 미확인이다. trial·API·문의는 하지 않았다. | 기간 gate 실패 |
| 코인 — Oxford Hyperliquid open-book Zenodo dataset **(이번 회차 신규)** | Zenodo record는 2026-03 공개, 약 195.3GB의 Level 4 order lifecycle/BTC·ETH·SOL book diffs (2025-12) 및 250+ perp 계약 trade records (2025-10~2026-01)를 열거한다. | L2/book data는 2025-12 BTC·ETH·SOL만이다. 2018·2022가 없고 고정 25/29와 무관하다. record 페이지에서 별도 재사용 license 표시가 확인되지 않았다. 파일은 받지 않았다. | 기간 및 자산 수 gate 실패 |
| 코인 — Blockmetric historical-data page **(이번 회차 신규)** | 공개 문서는 reconstructed price candles가 2019-09-08부터라고 하고, 2026-11-03 이후 매일 고정한 별도 archive 및 30초 aggregated L2 snapshots를 설명한다. L2 전체 해상도는 48시간, 이후 5분 간격은 30일 보존이라고 적혀 있다. 전체 archive는 $1,290부터, business dataset license라고 표시한다. | L2 이력은 최근 수십 일 범위라 2018·2022 주문장 자료가 아니다. 역사 캔들은 L2를 대체하지 않고 2018 가격도 없다. 전체 아카이브 구매는 승인 범위를 벗어나며 하지 않았다. | 기간 gate 실패; 유료 archive 미구매 |
| 국장 — Zenodo `Is the sentiment priced?` 학술 데이터 **(이번 회차 신규)** | 레코드는 KOSPI·KOSDAQ 비금융 보통주 중 상폐종목을 포함하며 2000-02~2022-06 stock excess-return 자료라고 설명한다. record license는 CC BY 4.0이다. | OHLCV·실제 일별 체결가격·주문 시점별 상장군·상폐 최종 회수액을 제공하는 자료라고 명시하지 않는다. FnGuide와 한국은행 CD 금리에서 만든 return panel이라 오더블록/가격 기반 전략 재현 입력이 아니다. 원자료 권리와 전체 표본 완전성도 metadata만으로 판단하지 않았다. | 학술 return 분석에는 참고 가능; 가격 전략 G 미통과 |
| 미장 — HF Data Library / IEX HIST **(이번 회차 신규)** | 공개 설명은 IEX HIST 기반 미국 주식·ETF 1분 OHLCV를 2022-03-07부터 1,253개 ticker에 제공하고 CC BY 4.0으로 표시한다. | 제공자 이용조건은 academic research only, not for trading이라고 명시한다. 추가로 2018 자료가 없고 현행 ticker universe, 상폐·PIT membership 및 최종 회수값을 입증하지 않는다. 데이터 파일/API는 사용하지 않았다. | 권리·기간·PIT gate 미통과 |
| 코인 — BitMEX **(기존 결과 통합)** | 아카이브 인덱스의 `trade`, `quote`, `porl` 목록만으로 과거 L2 스냅샷·증분을 입증할 수 없다. 기존 상세 결과는 [`REPORT_BITMEX_2018_COHORT_AND_RIGHTS_GATE_20261126.md`](REPORT_BITMEX_2018_COHORT_AND_RIGHTS_GATE_20261126.md)에 있다. | 2018·2022 25/29 고정자산, 월별 연속성, PIT 계약, 보관·가공권 미입증. | 기존 미통과 유지 |
| 코인 — Coin Metrics Community **(기존 결과 재확인)** | 공식 Community 아카이브는 코인별 CSV 및 CC BY-NC 4.0을 표시하지만 과거 거래소 L2 아카이브가 아니다. 기존 상세 screen은 [`REPORT_COINMETRICS_COMMUNITY_MARKET_GATE_20261124.md`](REPORT_COINMETRICS_COMMUNITY_MARKET_GATE_20261124.md)에 있다. | 역사 L2 부재, Community 역사 market data 제한, 고정 코호트 범위 미입증. | 기존 미통과 유지 |
| 국장 — KOSPI daily features **(기존 결과 재확인)** | 공개 자료는 KOSPI 948종목, 2021-01-04~2026-05-29, 1,214,339행 및 OHLCV 필드를 주장하고 CC BY-NC 4.0을 표시한다. 원천 가격 권리는 제공처에 남는다고 명시한다. 기존 상세 평가는 [`REPORT_VENDOR_GATE_RESEARCH_FOLLOWUP_20261124.md`](REPORT_VENDOR_GATE_RESEARCH_FOLLOWUP_20261124.md)에 있다. | 2018 자료 부재. 전체 PIT·상폐 최종 회수액·원천 가격의 로컬 반복 가공권 미입증. | 기존 미통과 유지 |
| 미장 — FinzData·MarketParquet **(기존 결과 재확인)** | 두 공급자의 무료/유료 범위는 [`REPORT_VENDOR_GATE_RESEARCH_FOLLOWUP_20261124.md`](REPORT_VENDOR_GATE_RESEARCH_FOLLOWUP_20261124.md) 및 [`REPORT_US_PIT_FREE_DATA_ROUTE_AUDIT_20261126.md`](REPORT_US_PIT_FREE_DATA_ROUTE_AUDIT_20261126.md)에 이미 기록돼 있다. 현재 공식 페이지도 장기 archive가 유료이며 무료 기간은 전체 요구구간에 못 미친다고 표시한다. MarketParquet의 개인 연구·로컬 보관 허용은 구매 archive에 적용된다. | 구매 승인 없음. 상폐 후 최종 현금·주식 회수값과 2018/2022 전체 PIT 분모는 입증되지 않았다. 이번 회차에 계정·구매를 하지 않았다. | 기존 미통과 유지 |
| 미장 — SEC EDGAR/Form 25 **(공식 보조경로)** | SEC EDGAR API는 제출 이력과 XBRL 재무자료를 설명하며, Form 25는 거래소 상장폐지 절차와 효력일을 기록한다. | OHLCV 가격, 완전한 historical membership, 상폐 후 최종 회수액을 제공하지 않는다. 다른 출처의 가격 결손을 단독으로 메울 수 없다. API 호출 및 공시 대량 조회는 하지 않았다. | 이벤트 메타데이터 보조자료만 |

## 실제 테스트와 기록 수치

- 이번 신규 CoinDesk screen에서 가격 행, 월별 archive 파일 목록, API 응답 또는 다운로드 파일을 검사하지 않았다. 고정 코호트별 커버리지와 연속성은 **확인 안 됨**이다.
- 전략 사전등록, 백테스트, 무작위 귀무, 비용 스트레스, OOS 판정은 실행하지 않았다. 전략 결과 수치는 없다.
- 이전에 평가된 출처를 신규 discovery count로 더하지 않았다. 시장별 후보 수는 코인 오더블록 0/2, 한국주식 0/2, 미국주식 0/2다.

## 근거 링크

- [CoinDesk Order Book Data](https://data.coindesk.com/order-book)
- [Oxford Hyperliquid Level 4 order-book dataset](https://zenodo.org/records/18184441)
- [Blockmetric historical data and archive details](https://blockmetric.io/historical-data)
- [Zenodo Korean KOSPI/KOSDAQ excess-return dataset](https://zenodo.org/records/8395057)
- [HF Data Library U.S. 1-minute data and terms](https://hfdatalibrary.com/)
- [BitMEX public archive index](https://public.bitmex.com/?prefix=data%2Ftrade%2F)
- [BitMEX Terms of Service](https://static.bitmex.com/documents/Terms_of_Service__June_2025.pdf)
- [Coin Metrics Community archive](https://github.com/coinmetrics/data)
- [한국 KOSPI daily features dataset](https://huggingface.co/datasets/podongchip/kospi-daily-stock-features-2021-2026)
- [SEC EDGAR API scope](https://www.sec.gov/search-filings/edgar-application-programming-interfaces)
- [SEC Form 25](https://www.sec.gov/files/form25.pdf)
- [FinzData historical stock data](https://finzdata.com/historical-stock-data)
- [MarketParquet data license](https://marketparquet.com/license)
- [MarketParquet pricing](https://marketparquet.com/pricing)

## 다음 회차

다음은 검색 결과에서 확인됐지만 아직 고정 자산·기간별 문서 대사를 하지 않은 독립 후보 하나를 우선 검사한다. 코인에서는 CoinDesk와 달리 저장소가 공개된 연구 데이터셋 중 2018 이전 L2 기록을 찾되, BTC 단일/제한 거래소 표본이면 고정 25/29 조건 실패로 판정한다. 국장에서는 기존 KRX·FSC·Koscom·Hugging Face 경로를 되풀이하지 않고, 새 공공 연구 저장소가 발견될 때만 기간·상폐·원천권리를 확인한다. 미장은 앞서 기록된 SEC·FinzData·MarketParquet을 다시 후보로 올리지 않고, 신규 공식/학술 가격 패널의 재사용 라이선스와 PIT·상폐 대가를 확인한다. 어떤 조건 하나라도 미입증이면 데이터를 받거나 전략 검증을 시작하지 않는다.
