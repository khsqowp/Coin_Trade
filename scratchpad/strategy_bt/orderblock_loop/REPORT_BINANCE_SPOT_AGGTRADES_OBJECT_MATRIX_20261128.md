# Binance Spot aggTrades 고정 코호트 공개 객체 matrix — 2026-11-28

## 판정

공식 공개 object listing metadata에서 고정 CMC 2018 코호트 29자산 중 **20개**가 고정 quote 순서상 하나의 quote로 2018년과 2022년 각각 12/12 월별 `aggTrades` ZIP 및 checksum key를 가졌다. 사전고정 문턱 25/29보다 5개 부족해 `SOURCE_SCREEN_FAIL`이다. `BCC`는 사전등록된 정체성 미확정 실패로 유지했다. 이 결과는 파일 본문·완전성·전략 검증 통과가 아니다.

## 기준과 방법

- 사전등록: [aggTrades 객체 matrix](PREREG_BINANCE_SPOT_AGGTRADES_OBJECT_MATRIX_20261128.md). 고정 CMC 2018 top-30 중 BTC benchmark 제외 29개, 기간 2018 및 2022 각 12개월, 자산별 quote 우선순위 BTC → USDT → ETH → BNB, 25/29 문턱.
- 기존 고정 Binance Spot 1h kline matrix는 이미 완료된 별도 screen으로, 19/29였다. 해당 prefix를 재조회하지 않았다. 새 screen은 다른 자료 유형인 `aggTrades`였다.
- 공식 Data Collection 문서에서 확인한 bucket endpoint `https://s3-ap-northeast-1.amazonaws.com/data.binance.vision`에 익명 `ListObjectsV2` prefix 요청을 보냈다. `Key`와 pagination 상태만 메모리에서 읽어 연월 ZIP과 `.zip.CHECKSUM` key의 쌍을 집계했다. archive key 목록 외 응답 속성은 출력·기록하지 않았다.
- quote 우선순위에서 앞선 quote의 두 연도가 모두 정상적으로 목록화됐고 하나라도 불완전하면 다음 고정 quote로 넘어갔다. 응답 오류·파싱 실패는 미확인으로 처리한다. 고정 정체성 미해결 `BCC`에는 키 요청을 보내지 않았다.
- `s3.amazonaws.com` 일반 host로 실행 전 시도한 ETHBTC 2018 요청은 HTTP 오류였고 공식 region endpoint가 아니므로 무효 처리했다. 올바른 공식 endpoint에서 ETHBTC 2018 prefix를 별도로 확인했을 때 12개 ZIP과 12개 checksum key가 목록에 있었다. 이 단일 관측은 최종 quote-order matrix와 별개이며 최종 집계에는 prefix 목록 결과만 반영했다.
- 도구의 web-open 경로는 XRPBTC prefix에서 파싱 가능한 목록 응답을 제공하지 못했다. 그 경로의 두 시도는 matrix 근거에서 제외했다. 유효한 matrix는 공식 endpoint를 사용한 저장소 내부 메모리 집계에서 나왔다.

## 결과 요약

| 최종 판정 | 자산 수 |
|---|---:|
| BTC quote에서 두 해 모두 12/12 | 19 |
| 첫 완전 quote가 ETH인 자산 | 1 (XVG/ETH) |
| 2018·2022 양쪽 12/12 불충족 | 8 |
| 정체성 미확정 고정 실패 | 1 (BCC) |
| 고정 분모 | 29 |
| 전체 통과 | **20/29 — 실패** |

두 해 모두 12/12로 확인된 완전 자산은 XRP, ETH, ADA, LTC, IOTA, XLM, DASH, XMR, NEO, EOS, QTUM, TRX, ETC, LSK, ICX, BTS, OMG, ZEC, WAVES가 BTC quote였고, XVG는 ETH quote였다. 이 목록은 Binance Spot `aggTrades` object key 존재만 뜻한다.

불완전한 8개는 BCH, XEM, BTG, NANO, ARDR, STRAT, PPT, USDT였다. 각 자산에서 순서대로 허용된 quote를 점검했으나 어떤 quote에서도 양쪽 연도 12/12를 채우지 못했다. 정확한 누락 key·무거래 여부를 가격 자료로 추론하지 않았다.

## 해석 한계

- ZIP key와 checksum sidecar key가 함께 있다는 것은 객체명이 목록에 있다는 증거다. ZIP 다운로드, checksum 본문 검증, 내부 trade ID 연속성, 중복·누락, coverage, 체결 방향·가격은 확인하지 않았다.
- Binance Public Data README는 Spot `aggTrades`가 `/api/v3/aggTrades` 자료형에서 만들어진다고 설명한다. 이 회차에는 exchange market-data API를 호출하지 않았다. [Binance Public Data README](https://github.com/binance/binance-public-data/blob/master/README.md)
- 이 20/29는 별도 Spot 데이터 screen 결과다. USDⓈ-M 선물 오더블록 성과·자산군의 최종 G 기준과 같지 않고, strategy candidate 수를 늘리지 않는다.
- 25/29 미달이므로 전략 사전등록, synthetic strategy tests, 가격 행 검사, `TRAIN_TRIALS.csv` 접근은 진행하지 않았다.

## 다음 가설

다음 고정 자료 가설은 Binance Spot **개별 raw `trades`** 월별 객체다. 이는 기존 four-symbol BNB/BTC/ETH/LTC 2018 변환·감사 이력과 겹치지 않도록 고정 29자산 전체의 2018·2022 object-key coverage를 별도 사전등록으로 대사한다. quote 우선순위와 25/29 문턱은 그대로 둔다. 상위 29 고정 코호트, 기간 또는 G 기준을 바꾸지 않는다. object screen 통과 전에는 데이터 본문·백테스트를 실행하지 않는다.

## 안전 경계

- 허용된 공개 S3 listing 외 네트워크 요청은 하지 않았다. Binance market-data API, object GET/HEAD, 인증·계정·키를 사용하지 않았다.
- JSON/XML listing response를 파일로 저장하지 않았다. ZIP, checksum 본문, trade row, shared ledger, 2026-06-01 이후 데이터를 열지 않았다.
- 공유 ledger 및 기존 data file은 읽거나 수정하지 않았다. 새 보고서와 사전등록만 저장소 내부에 추가한다. 커밋·푸시는 하지 않았다.
