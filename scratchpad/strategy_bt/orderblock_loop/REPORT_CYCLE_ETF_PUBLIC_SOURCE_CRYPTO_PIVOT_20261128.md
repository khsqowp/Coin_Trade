# 공개 ETF 원천 2곳 검토와 로컬 코인 경로 대조 — 2026-11-28

## 판정

이번 회차에서 성격이 다른 두 공개 경로를 확인했다. Kaggle 공개자료는 CC0 및 분할·배당 조정 OHLCV로 소개되지만 2017년 11월에 끝난다. Cboe 공식 ETF 일별 OHLCV는 2010년부터라고 안내하지만 구매형 데이터다. 둘 다 무료·무계정·2018/2022·개인 내부 연구권을 함께 만족하지 않는다. 이미 승인된 Binance Vision 로컬 코인 자료도 문서화된 고정 코호트와 2018 품질 기준을 통과하지 못한다. 따라서 신규 전략 실행 적격 입력은 0개다. 임계값 완화, ETF 간 합성 연결, 다른 quote/venue로의 치환은 하지 않았다.

고정 주식 게이트: CAGR ≥20%, MDD ≤30%, Sharpe ≥1, OOS 체결 거래 ≥200회. 기존 연구자료·보고서에 기록된 기준만 적용했다.

## 공개 후보 A — Kaggle Huge Stock Market Dataset

- Kaggle 원저자 페이지는 미국 주식과 ETF의 과거 일별 가격·거래량 데이터셋으로 소개하며 마지막 갱신은 9년 전으로 표시한다. [Kaggle 원저자 페이지](https://www.kaggle.com/borismarjanovic/price-volume-data-for-all-us-stocks-etfs/home)
- 학술자료는 최대 7,195개 주식과 1,344개 ETF, OHLCV 범위를 설명한다. 별도의 공개 데이터셋 메타데이터 기록은 마지막 업데이트가 2017-11-10이고, CSV에 Date/Open/High/Low/Close/Volume/OpenInt가 있으며 배당·분할 조정이라고 인용한다. CC0를 기록한 Kaggle 메타데이터의 2차 인덱스도 확인했다. [데이터셋 인용 연구](https://link.springer.com/article/10.1186/s13677-022-00323-4), [마지막 갱신·필드 설명](https://www.selectdataset.com/dataset/d24eaad53ce58780764fd99d3af8720b/huge-stock-market-dataset), [Kaggle 라이선스 메타데이터 사본](https://huggingface.co/datasets/bigcomputer/meta-kaggle-notebook/viewer/default/train?p=24)
- 판정: 공개 기록상 개인 연구에 쓸 수 있는 CC0 데이터셋으로 보이지만, Kaggle 다운로드가 로그인 없이 가능한지는 확인하지 않았다. 무엇보다 기간이 2017-11-10에 끝나 2018 약세장과 2022 구간이 모두 빠진다. 승인 데이터로 승격하지 않는다.

## 공식 후보 B — Cboe Equity & ETF Quotes

- Cboe 공식 데이터 판매 페이지는 Equities & ETFs의 1분~EOD OHLC·거래량을 설명하고, 역사 데이터가 2010년부터 현재까지라고 표시한다. 데이터 제공은 Historical 구매 또는 구독으로 분류되어 있다. [Cboe Equity & ETF Quotes](https://datashop.cboe.com/equity-etf-quotes)
- 판정: 기간과 OHLCV 필드 설명은 가장 가까운 적격 스키마지만, 무료 사용권이 아니다. 가격·라이선스·구매 조건은 열어 보거나 문의하지 않았고 구매하지 않았다. 따라서 현재 지시의 no-payment gate를 통과하지 않는다.

## 조건부 피벗 — 이미 보유한 Binance Vision 자료

다음 증거는 이번 회차에서 가격 행을 다시 열어 얻은 것이 아니라 기존 저장소 내부의 2026-11-28 로컬 메타데이터·품질 보고서에서 대조했다.

- [Binance Vision 로컬 입력 게이트](REPORT_BINANCE_SPOT_AGGTRADES_LOCAL_GATE_20261128.md)는 CMC 2018 고정 29자산의 월별 `aggTrades`와 checksum을 정규 데이터 트리에서 확인하지 못했고, 25/29 가용 여부를 `확인불가`로 남겼다.
- [고정 BASEBTC 코호트 파일명 대조](REPORT_LOCAL_BINANCE_BASEBTC_INVENTORY_GATE_20261128.md)는 Binance 현물 1분 자료에 대해 2018과 2022 모두 고정 BASEBTC 29쌍 중 파일 경로가 0/29라고 기록한다. 이는 별도의 공식 1시간 ZIP 목록을 대체하지 않는다.
- [현물 2018·2022 파일 품질 대사](REPORT_BINANCE_SPOT_2018_2022_LOCAL_QA_20261126.md)는 두 해의 12개월 파일이 있는 로컬 심볼이 BTCUSDT·ETHUSDT·BNBUSDT·LTCUSDT 네 개뿐이고, 2018년에 각 심볼에서 9개 timestamp gap 구간 및 비정상 minute boundary가 있음을 기록한다. 기존 보고서의 Binance Vision 이용조건은 개인·비상업 과거 백테스트를 포함한다고 하지만, 파일 취득 당시 권리 provenance는 별도 미입증이다.
- 이에 따라 이미 정해진 29자산 분모, 2018/2022, cutoff, 비용 및 G를 지키면서 이 로컬 입력을 새 OB 전략 검증으로 쓰는 것은 부적격이다. 네 USDT 심볼로 좁히거나 관측 가능한 현재 생존자만 골라 실행하지 않는다.

## 다음 실험 설계와 실행 차단점

**다음 한 건은 새 전략 파라미터 탐색이 아니라 기존 고정 Binance spot 1시간 객체 매트릭스의 메타데이터 적격성 판정이다.** 기존 사전등록인 `PREREG_BINANCE_SPOT_CMC201801_TOP30_1H_OBJECT_MATRIX_20261126.md`와 관련 보고서를 재사용한다. 사전고정된 CMC 2018 상위 30자산에서 BTC benchmark를 제외한 29자산 중, 같은 거래소·고정 quote 규칙에 따라 2018년과 2022년 각각 모든 12개 월별 객체와 checksum이 확인되는 자산이 25개 이상일 때만 원천 객체 문턱을 통과한다. 이 문턱을 충족해도 취득 provenance, 파일 checksum, 연속성, PIT, 테스트 경로 및 사전등록 실행 승인은 별도 게이트다.

현재 이 판정은 실행되지 않았다. 사용자의 이번 지시는 새 API 요청·가격 행 열람·다운로드를 금지하므로, CLI·HTTP·S3 목록 요청을 하지 않았다. 기존 보고서에는 API/목록 권한 승인 대기와 고정 코호트 완전성 미입증이 남아 있다. 승인된 열람 경로나 갱신된 공식 문서가 생기기 전에는 이 메타데이터 조회도 시작하지 않는다. 현재 확인 가능한 eligible strategy inputs는 0, 전략 실행은 0회, 후보 수 증가는 0이다.

## 안전 및 변경 범위

- 공유 `TRAIN_TRIALS.csv`를 열거나 수정하지 않았다.
- 가격 데이터 행, API, 다운로드, 계정, 인증키, 결제, 백테스트, 테스트 실행은 하지 않았다.
- 데이터·캐시·로그·임시파일은 만들지 않았다. 새 연구 기록만 이 저장소 안에 작성했다.
- 사전등록, 기존 데이터, 기존 보고서는 수정하지 않았다. 커밋·푸시는 하지 않았다.

## 참고 링크

- [Kaggle Huge Stock Market Dataset 원저자 페이지](https://www.kaggle.com/borismarjanovic/price-volume-data-for-all-us-stocks-etfs/home)
- [Huge Stock Market Dataset을 설명한 학술자료](https://link.springer.com/article/10.1186/s13677-022-00323-4)
- [Cboe Equity & ETF Quotes 공식 범위·판매 페이지](https://datashop.cboe.com/equity-etf-quotes)
- [기존 Binance 고정 코호트 메타데이터 검토](REPORT_BINANCE_SPOT_S3_PIT_COHORT_CHECK_20261124T0845Z.md)
