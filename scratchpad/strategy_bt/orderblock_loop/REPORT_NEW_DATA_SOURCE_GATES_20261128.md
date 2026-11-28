# 신규 데이터 경로 게이트 재점검 — 2026-11-28

## 결론

이번 보완 조사에서 고정 G를 열 수 있는 새 데이터 경로는 확인되지 않았다. 코인은 Bybit·OKX, 국장은 KIND·OpenDART·KRX 화면, 미장은 Market History·HistoricalData.net을 확인했지만, 필요한 PIT 유니버스·상장폐지 최종가치·개인 연구권을 한 경로에서 모두 충족하지 못했다. 계정·구독·구매·다운로드·시장가격 행 열람은 하지 않았다.

## 시장별 신규 경로 판정

| 시장 | 새로 확인한 경로 | 확인된 범위 | G에 남은 차단점 | 판정 |
|---|---|---|---|---|
| 코인 | Bybit 공개 K-line·funding 자료 | 공식 문서는 OHLC와 funding history API를 각각 제공한다고 설명한다. | 2018·2022 각 30개 이상 선물의 연속 파일, 상폐 계약 PIT 목록, 비상업 로컬 백테스트 이용권을 확인하지 못했다. | 미통과 |
| 코인 | OKX 역사자료 | 공식 페이지는 다운로드 가능한 OHLC와 funding 자료의 시작시점을 안내한다. funding은 2022-03부터, OHLC는 2023-07부터다. | 2018 OHLC 부재, 30개 심볼 연속성, PIT·상폐 계약 및 재사용 권리 미확인. | 미통과 |
| 국장 | KIND 상장폐지현황 | 시장·기간을 지정한 상폐 이벤트 조회와 Excel 출력 화면이 있다. | 전체 과거 시점별 상장 멤버십·조정 OHLC·정산가·2018/2022 완전성·연구 재사용권이 입증되지 않는다. | 보조 자료만 가능 |
| 국장 | OpenDART 주요사항보고서 | 2015년 이후 일부 증자 등 공시 이벤트 필드를 제공한다. 인증키 필요. | 가격/OHLC가 아니며 모든 배당·분할·합병·정산 및 효력일 조정의 완전성을 입증하지 못한다. | 기업행위 보강 후보만 |
| 국장 | KRX Data Marketplace / 전종목 시세 화면 | ETF 등 증권상품의 일별자료 상품과 조회일별 전종목 OHLC 화면이 있다. | 무료 개인 연구 경로, 과거 일괄 내보내기, 상폐 종목, 조정 OHLC 및 전체 PIT를 확인하지 못했다. | G 자료원 미입증 |
| 미장 | Market History | 공개 문서는 최근 2년 일봉, 비활성 종목 이력, 조정 가격 및 기업행위 필드를 설명한다. | 공급자 문서가 과거 누락 상폐 종목을 현재 추가 중이라고 밝힌다. 과거 PIT 구성원장·상폐 회수액·전체 완전성·정확한 무료 할당량 및 개인 연구권은 미입증. | 저비용 표본 점검 후보, G 미통과 |
| 미장 | HistoricalData.net | 공개 페이지는 2003-10 이후 활성·상폐 OHLCV, 조정 가격과 기업행위 필드를 설명하며 일봉 아카이브 가격을 $190으로 표시한다. | PIT membership, 상폐 후 정산수익, 상폐 코호트 완전성 및 개인 비상업 라이선스를 확인하지 못했다. 구매하지 않았다. | 견적 후보, G 미통과 |

출처: [Bybit K-line](https://bybit-exchange.github.io/docs/v5/market/kline), [Bybit funding history](https://bybit-exchange.github.io/docs/v5/market/history-fund-rate), [OKX historical data](https://www.okx.com/en-us/historical-data), [KIND 상장폐지 현황](https://kind.krx.co.kr/investwarn/delcompany.do?method=searchDelCompanyMain), [OpenDART 주요사항 API](https://opendart.fss.or.kr/guide/detail.do?apiGrpCd=DS005&apiId=2020025), [KRX 상품자료](https://data.krx.co.kr/contents/MDC/DATA/datasale/index.cmd?prodType=EP&viewNm=dataProdList), [KRX 전종목 시세](https://data.krx.co.kr/contents/MDC/MDI/outerLoader/index.cmd?screenId=MDCSTAT015), [Market History 자료 범위](https://getmarkethistory.com/docs/guides/historical-stock-market-data/), [HistoricalData.net 범위·가격](https://historicaldata.net/stocks.html?direct=1), [HistoricalData.net FAQ](https://historicaldata.net/faq.html).

## 워뇨띠 공개 규칙의 별도 백테스트 상태

- 워뇨띠의 공개 체결자료는 정규 데이터 저장소 안에 이미 보관돼 있어 재다운로드할 필요가 없다. 기존 순체결흐름 두 시험은 Binance OOS 654건에서 비용 후 EV −9.20bp/PF 0.787, BitMEX OOS 932건에서 EV −23.93bp/PF 0.312로 탈락했다. 실제 포지션·의사결정 규칙 복원으로 해석하지 않는다.
- 외부 Bollinger/RSI/EMA 역추세 proxy는 워뇨띠 실전법이 아니다. 외부 글은 2024-03~2026-03 BTC·ETH 64건 합계에서 24개 조합을 비교한 뒤 설정을 골랐다고 밝힌다. 이 구간을 새 검증에 재사용하지 않는다.
- 새 사전등록 [`PREREG_WONYOTTI_PUBLIC_PROXY_HISTORICAL_20261128.md`](PREREG_WONYOTTI_PUBLIC_PROXY_HISTORICAL_20261128.md)는 2020-01~2023-12 BTC·ETH 단일 고정 규칙의 사후 역사 일반화 진단으로 한정했다. 이는 시간순 미사용 TEST나 코인 G 후보가 아니다.
- 월 파일명만 확인한 결과, BTCUSDT·ETHUSDT 각각 2020-01~2023-12 1분봉과 funding 파일이 48/48개월 존재한다. 내부 행 연속성, funding 정산행 일치, 실제 OOS 거래 수와 성과는 아직 확인하지 않았다.
- 해당 실행기 합성 단위 테스트 16/16 통과. 실제 백테스트는 `TRAIN_TRIALS.csv` 행의 제한 집계·신규 행 append에 대한 사용자 승인 응답과 데이터 preflight 전이므로 미실행이다. 출처가 공개한 64건/24개월 빈도를 단순 비례 적용하면 20개월 TEST는 약 53건으로 예상되지만, 이는 외부 수치 기반 추정이며 관측 결과가 아니다.

## 재개 게이트

1. G를 완화하지 않는다. 각 시장에서 필요한 데이터권리·PIT·상폐 현금흐름 증거가 확보되지 않으면 후보는 `데이터 차단`으로 유지한다.
2. 새 비용이 발생하는 공급자, 계정·API 키, 라이선스 계약은 구매·가입 전에 별도 사용자 승인을 받는다.
3. 워뇨띠 proxy는 승인된 제한 장부 집계 후 한 번만 실행하고, 예상 밖의 낮은 거래 수라도 결과를 숨기거나 파라미터를 바꾸지 않는다. 200건 미달이면 기준 미달 진단으로 기록하며 G 후보로 승격하지 않는다.
4. 모든 실행과 산출물은 저장소 내부의 정규 데이터 경로로만 제한한다. 경로 이상이 의심되면 확인·추적 없이 즉시 중단한다.
