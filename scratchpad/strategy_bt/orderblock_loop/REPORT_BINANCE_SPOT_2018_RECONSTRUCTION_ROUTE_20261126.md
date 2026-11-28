# Binance 현물 2018 분봉 대체 검증 경로

기준일: 2026-11-26
범위: 공식 문서·공개 저장소만으로 2018 Spot 1분봉의 오프셋/공백을 교차 확인하거나 재구성할 수 있는 경로를 평가했다. 촛불·체결 데이터 다운로드, API 시세 질의, 키 발급, 비용 지출, 백테스트, 장부 접근은 하지 않았다.

## 결론

현재 확인만으로는 2018 데이터 게이트를 열 수 없다. 공개 경로 두 개는 추가 검증 대상으로 남지만, 어느 것도 현 시점에서 원본의 공백과 시각 문제를 실제로 복구했다는 증거가 없다.

## 공식 근거

1. Binance Public Data README는 Spot `klines` 월별 파일의 원천을 `/api/v3/klines`로, `aggTrades` 자료를 `/api/v3/aggTrades`로, 개별 `trades` 파일을 `/api/v3/historicalTrades`로 설명한다. 공개 아카이브에는 날짜 단위·월 단위 파일과 SHA-256 체크섬이 제공된다. [Binance Public Data README](https://github.com/binance/binance-public-data/blob/master/README.md)
2. Binance Spot API 공식 문서는 `data-api.binance.vision`의 공개 시장자료 REST URL이 인증을 요구하지 않는다고 명시하고, 그 목록에 `GET /api/v3/klines`와 `GET /api/v3/aggTrades`가 있다. [Market Data Only URLs](https://github.com/binance/binance-spot-api-docs/blob/master/faqs/market_data_only.md)
3. Binance Public Data 이슈 #77의 공식 저장소 기여자는 과거 ZIP 자료가 `/api/v3/klines`에서 내려받아진다고 답했고, 일부 누락은 서버 유지보수 중 거래가 없어서 생긴 것으로 보며 API 서버에도 없다고 설명했다. 이는 아카이브와 REST Kline이 독립 원천이라고 볼 수 없다는 근거다. 해당 답변은 2021년 사례이며, 현재 확인된 2018년 Spot 분봉 각각의 원인을 판정해 주지는 않는다. [이슈 #77](https://github.com/binance/binance-public-data/issues/77)
4. 이슈 #379는 BTCUSDT 2018-02-08의 1분봉 누락 신고다. 후속 작성자는 해당 날짜에 29개 행만 있었다고 보고했고, “Binance was down”은 일반 사용자의 추정 댓글이다. 공식 저장소 기여자의 확정 답변으로 간주하지 않는다. [이슈 #379](https://github.com/binance/binance-public-data/issues/379)
5. README는 과거 수정 파일을 공개한다고 설명하고 2022-08-08 Kline 수정 아카이브를 열거하지만, 표에는 수정 대상 심볼·기간이 없다. 이 수정 ZIP이 2018년 2월 이상이나 현재 QA 대상 4개 심볼을 고쳤다는 근거는 확인되지 않았다. [수정 기록](https://github.com/binance/binance-public-data/blob/master/README.md#updates)

## 대체 경로 평가

| 경로 | 확인된 범위 | 복구 가능성 | 현재 판정 |
|---|---|---|---|
| 공식 Spot Kline REST (`/api/v3/klines`) | 공개·무인증 endpoint. Binance 아카이브 README는 같은 endpoint를 월별 Kline 원천으로 설명한다. | 현재 응답과 과거 ZIP을 비교해 버전 차이가 있는지 확인할 수 있다. 다만 독립 출처가 아니고, 유지보수 공백 등 원천에 기록이 없으면 새 값을 만들 수 없다. 이번에는 시세 응답을 받지 않아 실제 차이 여부가 미확인이다. | 복구 미입증. 보조 교차검사 후보만 유지. |
| 공식 Spot 개별 체결 아카이브 (`trades`) | README가 `/api/v3/historicalTrades`를 원천으로 설명한다. 공개 월·일 단위 아카이브 경로가 있다. | 2018년 대상 월 파일이 존재하고 완전성이 검증되면 실제 체결의 UTC 분별 OHLCV를 독립 집계할 수 있다. 체결이 있었던 분은 원시 이벤트로 경계를 계산하므로 Kline open-time 오프셋을 그대로 답습하지 않는다. 거래가 전혀 없었던 분의 봉을 만들거나 거래소 중단 구간을 메우려면 별도 규칙/증거가 필요하므로 임의로 채울 수 없다. 2018년 파일 가용성·연속 ID·완전성은 아직 확인하지 않았다. | 유효한 다음 조사 후보. 데이터 검증 전에는 복구로 인정 불가. |
| 공식 Spot 집계 체결 아카이브 (`aggTrades`) | README가 `/api/v3/aggTrades`를 원천으로 설명하고 각 행에 가격, 수량, 첫·마지막 원시 체결 ID와 시각을 담는다고 설명한다. | 대상 파일이 완전하다면 거래가 있었던 분의 가격 범위와 수량을 만들 수 있지만, 개별 `trades`보다 압축된 자료이므로 정확한 체결 건수 및 일부 필드 재현 가능성을 먼저 대사해야 한다. 2018년 월 가용성과 완전성은 아직 확인하지 않았다. | 보조 후보. 개별 체결 파일보다 우선하지 않는다. |
| 고정 간격 Kline (1h/4h/1d)로 재집계 | 같은 Binance Kline 계열에서 파생된다. | 빠진 분이 포함된 고시간봉을 재구성할 수 없고, 원천 시각 이상이 집계값으로 전파될 수 있다. | 복구 경로로 부적격. |
| 2022 수정 아카이브 | 공개 README에는 Kline 수정 ZIP이 있으나 수정 대상 상세가 목록에 없다. | 2018년 대상 포함 여부와 기존 데이터와의 관계를 확인하지 못했다. | 심볼/파일 인덱스 확인 전에는 사용 근거 없음. |

## 다음 허용 검증 단계

1. 공개 객체 메타데이터만 조회해 BTCUSDT·ETHUSDT·BNBUSDT·LTCUSDT의 2018년 `trades` 및 `aggTrades` 월별 키와 체크섬 키가 모두 있는지 집계한다. 시세 ZIP은 이 단계에서 받지 않는다.
2. 대상 원천이 존재하면 다운로드 전 저장 위치·용량·약관 및 현재 연구 규칙을 확인한다. 승인된 원본 자료를 `trading_data/cache/` 아래에서만 검증한다.
3. 원시 체결로 UTC 1분 OHLCV를 독립 구현하고, 연속 체결 ID 범위·파일별 checksum·달력 커버리지·독립적인 수기 표본 계산을 대사한다. `aggTrades`만으로는 거래 수를 단정하지 않는다.
4. 체결이 없는 분은 자동으로 직전 종가 봉으로 채우지 않는다. 원본 Binance Kline과의 공식 의미가 대상 Spot/기간에도 적용됨을 확인하기 전에는 결측으로 남기고 연속성 게이트를 닫는다.
5. 재구성 자료가 기존 Kline과 일치하는지/불일치하는지를 기간별로 기록한다. 차이가 있으면 둘 중 수익에 유리한 값을 고르지 않고 원인을 설명할 때까지 부적격 처리한다.

## 데이터 게이트 판정

2018년 1분봉을 복원할 가능성이 있는 현실적 경로는 공식 개별 체결 아카이브다. 하지만 해당 월 객체의 존재, 전체 체결 범위, 청크 누락 여부, 문제 구간 재현 가능성을 아직 확인하지 않았다. 공식 Kline REST도 아카이브와 같은 데이터 원천이라 독립적인 정답으로 간주할 수 없다. 따라서 2018년 품질 문제는 미해결이며 전략 성과 검증에는 사용 불가 상태다.
