# Gate.io·Gemini 고정 코호트 공개 원천 재점검

조사일: 2026-11-28 (Asia/Seoul)
판정: **Gate 단독 18/29로 기준 미달. Gemini는 공식 문서에서 2018·2022 월별 정적 archive와 checksum 체계를 확인하지 못해 게이트 미통과. 전략시험은 실행하지 않았다.**

## Gate.io: 기존 메타데이터 결과의 정확한 범위

- Gate 현물 BTC quote 4h 월별 key 검사는 이미 수행되어 있어 재요청하지 않았다. 저장소 내부 `trading_data/external/crypto/gate/spot_ada_btc_4h_2018_2022_qa/CMC201801_TOP30_MATRIX_SUMMARY.json`은 총 720개 고유 URL, 본문 수신 0바이트를 기록한다.
- 기존 30개 pair 문자열 중 BTC benchmark `BTC_USDT`를 제외하면 2018년과 2022년 양쪽에서 12/12개월 key가 확인된 고정 자산은 18/29다. 기존 교차 venue 보고서의 18개 수치를 유지하며 Binance 수치와 더하지 않는다.
- 이전 identity 감사는 `BCC_BTC`가 CMC 2018 상위 30의 BitConnect를 뜻하지 않고 Gate의 당시 Bitcoin Cash ticker를 뜻한다고 확인했다. 따라서 해당 문자열을 BitConnect 자료로 계산하지 않는다. 이번 월별 결과는 고정 자산 identity가 확인된 매핑만의 완전성, OHLC 내용, 실제 연속성, 상장폐지 후 가치까지 증명하지 않는다.
- 공식 Gate 문서가 제시하는 archive key는 월별 `.csv.gz` 형식이다. 확인한 공식 historical quotation page와 2021 archive 안내에는 checksum sidecar 이름·위치·존재 보장이 설명되어 있지 않다. 따라서 checksum 검증은 미완료다. 존재하지 않는다고 단정하거나 임의 suffix를 만들어 대량 조회하지 않았다.
- **단일 Gate 문턱은 25/29이며 7개 미달**이다. 같은 Gate venue 안의 quote alternatives를 자산별로 고정해 조사하는 새 사전등록이 없다. 기존 BTC-quote matrix만으로 `PASS`를 낼 수 없다.

## Gate 데이터 이용 조건

- Gate의 공식 Historical Quotation 페이지는 자료를 전략 백테스트와 시장 미시구조 이해에 제공한다고 설명하며, 2021 공식 안내는 현물·선물 과거 자료를 퀀트 전략 backtest를 돕기 위해 제공한다고 명시한다. 이는 분석 목적의 긍정 근거다.
- 현재 일반 Gate User Agreement 16.1–16.2는 웹사이트·서비스 자료에 대한 지식재산권과 비상업·개인 사용용 제한 라이선스를 다룬다. 그러나 확인한 공개 문구는 archive 파일을 장기간 로컬 보관·가공·반복 분석하는 권한을 명시적으로 부여하지 않는다. 적용 계약 법인·지역도 고정되지 않았다. 그러므로 Gate 자료의 로컬 저장·가공 권리는 **미확인**으로 둔다.
- Gate는 현물 월별 자료의 백테스트 목적을 명시하지만, 이 표현만으로 장기 보관·파생 분석 허가를 확정하지 않는다. 본 회차에서 다운로드·계정·API key·외부 문의는 하지 않았다.

## Gemini 중복 대사

Gemini는 `REPORT_RESEARCH_CYCLE_GEMINI_US_ZENODO_20261128.md`에서 이미 심사했다. 그 보고서의 2018/2022 및 권리 게이트 결과를 그대로 유지하고, 이번 회차에는 재조회·재판정하지 않았다.

## 수행 범위와 제한

- 공식 공개 문서 및 기존 저장소 내 Gate 메타데이터 요약만 확인했다. Binance/Kraken 결과와 Gate를 합산해 Gate 단독 통과로 표시하지 않았다.
- 이 회차에서 Gate 키를 재요청하거나 checksum 파일을 확인하지 않았다. 기존 키 결과는 4h BTC-quote filename/월별 상태 증거이고, checksum sidecar 증거는 없다.
- Gemini API·가격/체결행·파일 본문·공유 `TRAIN_TRIALS.csv`·장부는 열지 않았다. 다운로드, 백테스트, 테스트, API key/account, commit/push는 없었다.
- 2018·2022의 실제 시계열 완전성, PIT membership, Gate 장기 로컬 사용권, delisting final value, 전략 성과는 확인되지 않았다.

## 공식 출처

- [Gate 2021 historical data backtesting announcement](https://www.gate.com/help/annlist/others/21688/Gate.io-Makes-all-Historical-Data-Downloads-Available-Transactions-Depth-Contract-Snapshots-for-Quantitative-Backtesting)
- [Gate Historical Quotation and archive path format](https://www.gate.com/developer/historical_quotes)
- [Gate User Agreement, intellectual property clauses](https://www.gate.com/legal/user-agreement)
- [Gemini official Market Data API](https://developer.gemini.com/trading/rest-api/market-data)
- [Gemini official REST Market Data documentation](https://developer.gemini.com/rest/market-data)
