# Binance 현물 OHLCV 2018·2022 로컬 품질 대사

확인일: 2026-11-26  
범위: 저장소 내부 `trading_data/external/crypto/binance/spot_klines_1m/` 및 manifest. 가격값은 계산 검증에만 사용했고 숫자 시세를 보고서에 출력하지 않았다. 다운로드한 검증 원본은 `trading_data/cache/spot_archive_recovery_audit/`에만 보관했다.

## 결론

Binance Vision 약관은 순수 개인·비생산 과거 백테스트를 허용하지만, 현재 보유 현물 자료는 2018년 약세장 강건성 게이트를 통과할 품질이 아니다. 2018년과 2022년 모두 12개월 Parquet 경로가 있는 심볼은 BTCUSDT, ETHUSDT, BNBUSDT, LTCUSDT 네 개뿐이다. 이 네 자산의 2018 파일에는 긴 timestamp gap과 비정상 minute boundary가 있어 2018 결과를 신뢰 가능한 검증 구간으로 계산하면 안 된다. 2022 로컬 파일의 기본 timestamp·OHLC 검사는 통과했지만, 이를 가지고 전략 후보를 검증한 것은 아니다.

## 라이선스와 경로

공식 Binance Vision 약관 v1.0은 2026-08-26 갱신됐으며, 비상업 이용 범위에 “purely personal non-production research” 목적의 알고리즘 과거 백테스트를 포함한다. 상업 이용·라이브 자동 주문·제3자 유료 신호 배포는 제외하며, 정확성·완전성을 보증하지 않는다. [Binance Vision 이용조건](https://github.com/binance/binance-public-data/blob/master/TERMS_AND_CONDITIONS.md)

파일 timestamp가 약관 갱신 뒤에 생성됐다는 것은 취득시점의 직접 증거가 아니므로, 현재 manifest·파일 자체만으로 과거 취득 계약 시점을 증명하지 않는다. 이 대사는 약관을 지킨 개인 백테스트 범위의 현물 입력 가능성을 조사한 데이터 품질 감사다. 어떤 실거래·상업용·외부 공개 이용도 승인하지 않는다.

## 로컬 manifest 기반 코호트

`MANIFEST.csv`의 Binance 현물 1분 klines 경로를 월 단위로 대사했다. 2018년 1–12월과 2022년 1–12월에 모두 12개 월별 경로가 있는 종목은 네 개다. 2018년에 일부 월만 있는 추가 로컬 심볼은 ADAUSDT 9개월, XRPUSDT 8개월, ETCUSDT 7개월, TRXUSDT 7개월이다. 이들은 12개월 완전 코호트가 아니다.

## 파일 무결성 검증 결과

네 심볼의 2018·2022 월별 Parquet 총 48개를 로컬 manifest SHA-256과 대조했다. **48/48 파일에서 해시 불일치 0, manifest 행수 불일치 0**이었다. 각 파일의 행을 스트리밍해 검사한 결과는 다음과 같다.

| 연도 | 심볼 | 행수 | 중복·역순 | OHLC 오류 | 분 단위 gap 수 / 빈 슬롯 | 비정상 close-time 행 |
|---|---|---:|---:|---:|---:|---:|
| 2018 | BTCUSDT | 521,624 | 0 / 0 | 0 | 9 / 3,975 | 5 |
| 2018 | ETHUSDT | 521,624 | 0 / 0 | 0 | 9 / 3,975 | 5 |
| 2018 | BNBUSDT | 521,624 | 0 / 0 | 0 | 9 / 3,975 | 5 |
| 2018 | LTCUSDT | 521,623 | 0 / 0 | 0 | 9 / 3,976 | 5 |
| 2022 | BTCUSDT | 525,600 | 0 / 0 | 0 | 0 / 0 | 0 |
| 2022 | ETHUSDT | 525,600 | 0 / 0 | 0 | 0 / 0 | 0 |
| 2022 | BNBUSDT | 525,600 | 0 / 0 | 0 | 0 / 0 | 0 |
| 2022 | LTCUSDT | 525,600 | 0 / 0 | 0 | 0 / 0 | 0 |

2018년의 gap 시각은 네 코인에서 일치했다. 큰 공백은 최대 2,010분이고, 모두 9개 연속 구간에서 3,975–3,976개의 분 슬롯이 빠졌다. BTC·ETH·BNB·LTC는 2018년 초부터 연말까지 파일 시점은 덮지만, 이 공백만으로 실제 무거래와 수집 누락을 구별할 수 없다. BTC·ETH·BNB에는 각각 20·101·5,342개의 `count=0` 행이 있었고 LTC에는 6,732개였다. 음수 volume/count는 없었고, OHLC 값 관계 오류도 없었다. `count=0`은 무거래 봉 가능성 때문에 별도 처리 없이 유효 거래로 간주하면 안 된다.

### 공식 원본 ZIP 대조 — 2018-02

2018-02 Binance Vision Spot 공식 ZIP과 `.CHECKSUM` sidecar 네 쌍을 저장소 내부 `trading_data/cache/spot_archive_recovery_audit/`로 받았다. 네 ZIP 모두 공식 sidecar SHA-256과 일치했고, 각 ZIP 크기도 로컬 manifest의 `src_zip_bytes`와 일치했다. ZIP 내 CSV 행수는 Parquet 행수와 일치했고, 모든 `open_time`/`close_time` 쌍이 원본과 Parquet에서 정확히 같았다. 따라서 발견한 2018-02 timestamp 비정상은 현재 Parquet 변환에서 새로 발생한 현상이 아니라 다운로드한 공식 원본 파일에도 있다.

각 2018-02 원본에서 1,201행의 `open_time`이 정각 분 경계에 맞지 않았으며, 네 심볼 각각에서 같은 위치·같은 행수로 나타났다. 시작 timestamp는 BTCUSDT 14,789ms, ETHUSDT 14,800ms, BNBUSDT 15,787ms, LTCUSDT 16,812ms만큼 분 시작에서 밀려 있었다. 그 구간 안의 다수 행은 서로 60초 간격이지만 원래 분 경계인지 확정할 추가 독립 원천이 없다. 월 전체에서 timestamp 연속성도 깨져 있어 단순히 초·밀리초를 내림해 고치는 것은 허용하지 않는다.

확인에 사용한 공식 API 설명은 kline `open time`이 구간 시작, `close time`이 구간 종료(1분봉 예시는 `T=1672515839999`)라고 정의한다. 2018-02의 off-minute `open_time` 및 해당 시각 이상 행은 이 정의에 맞지 않는다. [Binance Spot Kline 공식 설명](https://github.com/binance/binance-spot-api-docs/blob/master/web-socket-streams.md)

## 실행 및 안전 경계

- 공식 원본 ZIP 4개와 SHA sidecar 4개만 받았으며 모두 `Coin_Trade/trading_data/cache/spot_archive_recovery_audit/` 안에 저장했다. 계정·인증키가 필요하지 않았다.
- 전체 48개 월별 Parquet 행 검사는 메모리 스트리밍으로 수행했다. 2018·2022 외의 가격 행은 열지 않았다.
- 전략 backtest, 장부 접근·수정, 후보 점수화는 하지 않았다.
- 원본 Parquet은 수정하지 않았고, timestamp를 정규화하거나 gap을 보간하지 않았다.

## 다음 단계와 판정

현 상태에서 2018 검증을 통과했다고 주장하지 않는다. 다음으로는 공식 Binance Vision archive의 당시 현물 종목 자료 범위를 좁혀 같은 기준을 만족하는 더 넓은 종목군이 있는지 조사한다. 추가 종목을 확보해도 모든 거래소·시점별 상장 상태, 거래 중단·상폐, 최소 연속성 기준을 대사하기 전에는 전략 G를 통과한 것으로 보지 않는다. 현재 현물 탐색을 하더라도 이 네 심볼은 강건성 승인 후보가 아니라 제한 TRAIN 진단만 가능하다. 코인 오더블록의 유효 승인 후보는 0/2로 유지한다.
