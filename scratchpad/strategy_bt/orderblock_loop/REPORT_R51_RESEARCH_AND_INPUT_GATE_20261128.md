# R51 연구 설계·입력 게이트 점검 — 2026-11-28

## 결론

새 전략으로 승인된 결과는 없다. 펀딩 변화 충격 뒤 반전은 R13의 funding 수준+가격 이탈, R34의 OB funding 부호, RB1000 C8의 결제 전 시각과 규칙 수준에서 구분되는 단일 진단으로 사전등록 초안·순수 신호함수·합성 테스트를 만들었다. 다만 같은 funding 연구군의 파생 가설이며 독립 전략 수로 세지 않는다. 권리·coverage는 자료별 공식 근거가 일부 있지만 checksum/Parquet lineage와 실제 공표시각이 미확인이고, 자유공간이 40 GiB 아래라 시장 데이터 실행은 차단했다.

## [1/4] 기존 연구와 신규성 대사

- `PREREG_RB500_COIN.md`는 Donchian 돌파·시계열 모멘텀·변동성 압축 돌파·BTC 레짐 알트 상대강도·거래량 급증·EMA 눌림·RSI(2)·가격/거래량 청산 프록시·달력효과 500설정을 열거한다. 보고서상 유일한 핵심+Bonferroni 통과 셀 RB-246도 2022 손실·현물 생존편향·미실행 강건성 때문에 G 후보가 아니다.
- `PREREG_RB1000_COINB.md`는 단기/장기 횡단면 반전·모멘텀·저변동, BTC–ETH 스프레드, BTC shock lead-lag, 거래량 및 실현변동성 레짐, funding 정산 전 진입을 포함한다. 기록된 결론은 최종 후보 0이다.
- R39 오더블록 breadth는 M2 66.08%, EV +9.67 bp, PF 1.093으로 선별선 미달. R42의 BTC 상대강도 필터는 기준 대비 EV/PF를 악화했다. R50의 제안된 volume-location 필터는 기존 R4 변위와 중복으로 기각됐으며 세 봉 origin cluster 가설은 아직 실행되지 않았다.
- 독립 레드팀은 R51을 다음 조건으로만 구조적으로 구분했다: 절대 funding 수치가 아니라 각 심볼 funding **변화량**의 30개 과거 변화 MAD 기준 ±3 충격을 식별하고 반대 방향을 취한다. 가격 구조 확인을 진입조건에 넣지 않는다. 이 구분은 새 독립 전략 발견이나 기존 funding 계열의 실패 해소 증거가 아니다.

## [2/4] 정량 설계 초안

전체 규칙은 `PREREG_R51_FUNDING_CHANGE_SHOCK_20261128.md`에 기록했다.

- 표본 정의: 심볼별 funding rate에서 현재 이벤트 변화량을 계산하고, 앞선 30개 변화량의 중앙값과 MAD로 강건 z를 만든다. 최소 31개 과거 rate가 필요하며 MAD=0·결측·비유한·잘못 정렬된 시각은 신호 금지.
- 신호: z≥+3이면 숏, z≤−3이면 롱. 단일 고정 설정, 자산별 최적화 및 격자 탐색 없음.
- 시점/진입: 계산시각+60분 전 사용 금지, 계산시각+120분 이상 첫 1h 시가에 진입. 이는 보수적 가정이며 실제 공표시각 확인을 대신하지 않는다.
- 손익 규칙: 1h ATR14 기준 2R 거리 손절, 1R 목표, 48개 1h봉 최대보유, 동일봉 stop 우선, 다음 봉 시가 만기청산. 편도 4 bp 수수료+2 bp 슬리피지, 왕복 최소 12 bp; 시각·방향에 맞는 funding cashflow도 반영.
- 사후 방향 대조는 동일 shock 시점에 `sign(d_t)` 방향으로 진입해 R51 반대 포지션과 비교한다. seeded 200회 무작위, 1,000회 최소 48시간 원형 이동도 포함한다. 60/40 시간순 분할, OOS 200건·20심볼·24개월 미달이면 증거 부족. 본문은 2026-05-31 UTC까지며 2026-06-01 이후 자료를 쓰지 않는다.
- 기존 최종 G 문턱을 유지한다. 현재 알려진 UM funding/가격 범위는 2020년 이후라 2018 문턱을 만족하지 못하고, 글로벌 고정 25/29 코호트도 입증되지 않았다. R51은 G 판정 불가. 기존 TRAIN 장부 분모를 읽지 않았으므로 다중검정 분모도 미확정이며, 실행 전 분모 승인/확정이 없으면 p값 합격 주장을 금지한다.

## [3/4] 입력·권리·coverage 분리 판정

이번 회차는 저장소 카탈로그, 파일명 목록, `MISC_MANIFEST.csv`의 컬럼 및 선택된 파일 메타데이터만 검토했다. 가격/funding 행, `TRAIN_TRIALS.csv`, 원본 데이터 내용을 열지 않았다.

| 게이트 | 확인된 증거 | 판정 |
|---|---|---|
| 후보 파일 보유 | 로컬 crypto `misc/`에 Alternative.me Fear & Greed, DefiLlama 공급량, CoinMetrics Community 파일명이 존재한다. Binance UM funding/1h OHLCV는 `CRYPTO_SOURCES.md`가 기존 보유로 기록하며 funding manifest 요약은 2,256 파일·35심볼·2020-01 이후다. | 로컬에 후보 입력 있음. R51은 그중 UM funding + UM 1h OHLCV만 후보로 삼음. |
| 연구권 | Binance Vision 공식 약관 재확인 보고서는 비상업 개인 과거 백테스트를 허용된 용도로 판정한다. | 문서상 조건부 통과. 실행 전 현재 약관/자료 범주 확인 필요. [Binance 공식 약관 조사](REPORT_BINANCE_VISION_PERSONAL_RESEARCH_TERMS_20261128.md) |
| 원본 무결성·변환 lineage | 카탈로그는 원본 ZIP checksum을 검증했다고 기술하지만, R51 대상 funding/1h 파일별 공식 `.CHECKSUM`→로컬 파일 해시→변환 기록을 이번 회차에서 대사하지 않았다. | 미확인. 데이터 게이트 닫힘. |
| 공개/관측 시점 | 기존 R34 보고서는 funding 자료의 계산/정산시각은 있으나 실제 공표 지연이 확인되지 않았다고 명시한다. R51의 2시간 지연은 가정이다. | 미확인. execution-valid 성과 주장 불가. |
| 시간/심볼 범위 | catalog상 funding은 2020-01부터 35심볼. 2018 자료와 고정 25/29 동시 기간은 입증되지 않았다. | 전체 글로벌 G 불충족. 해당 탐색 진단도 exact OOS month/symbol metadata 확인 전 실행 불가. |

DefiLlama 공급량을 후보로 쓰지 않은 이유: 공식 약관은 개인 비상업 이용권과 동시에 자료를 복사·수정하는 것을 금지하고 있다. 내부 백테스트용 영구 복제·가공 허용을 여기서 추론할 수 없어 R51 입력에서 제외했다. [DefiLlama 약관](https://defillama.com/terms). Alternative.me는 출처 표기를 요구하며 사용을 허용하지만 R51의 funding-event 입력이 아니므로 섞지 않는다. [Alternative.me 데이터 이용 규칙](https://alternative.me/crypto/fear-and-greed-index/).

## [4/4] KR/US 경로·작업·다음 통과조건

- 한국: 기존 공식 KRX/KSD/FSC 경로 자료에서 OHLCV·PIT·상폐 후 최종 회수대가·개인 반복 보관/가공권을 한 경로에서 증명하지 못했다. 이번 저장소 인벤토리에서 별개의 새 공식 경로를 확인하지 못했으며, 기존 후보를 재검색하거나 새 숫자를 만들지 않았다. 기존 판정: [KR 공식 경로 대사](REPORT_KR_OFFICIAL_ROUTE_AUDIT_20261128.md).
- 미국: Cboe EOD는 앞선 검토와 동일한 유료 제품으로 별도 전략 생성권을 확인하지 못했다. 무료 고정 universe PIT·상폐 최종가치 요건을 모두 증명하는 새 보유자료는 이번 회차에서 확인되지 않았다. 기존 판정: [Cboe 중복 대사](REPORT_US_CBOE_ROUTE_DUPLICATE_AUDIT_20261128.md).
- 디스크: 실행 직전 `df -h /Users/user/CODE/Coin_Trade`에서 가용량 28 GiB로 확인, AGENTS 최소 40 GiB보다 12 GiB 부족. 대규모 실데이터/백테스트/변환/bootstrap을 실행하지 않았다.
- 합성 테스트: `tests.test_r51_funding_shock` 13/13 통과. 검증 범위는 신호 방향·표본부족·MAD=0·비유한/None 입력·고정 threshold·미래 이벤트 prefix 불변성·시간 역행/중복/비정수 timestamp 및 결측 이벤트 뒤 history reset·같은 shock 시점의 방향 대조 계산이다. 실제 publication lag·체결·비용·funding accrual·통계적 성과는 검증하지 않는다.
- 생성 파일: 이 보고서, `PREREG_R51_FUNDING_CHANGE_SHOCK_20261128.md`, `r51_funding_shock.py`, `tests/test_r51_funding_shock.py`. 코드는 메타데이터/신호 로직과 합성 테스트만 담으며 데이터 로더·runner·장부 writer가 없다.
- 다음 단계는 저장공간 ≥40 GiB, 독립리뷰 통과, 파일별 원본 checksum과 변환 lineage, 공개시각 또는 보수적 시점 규칙 검증, OOS 고정 기간·심볼 커버리지, 사전등록/코드/테스트 해시, 허가된 다중검정 분모가 모두 충족된 뒤에만 검토한다. 어느 하나라도 미달이면 데이터 실행을 하지 않는다.

커밋·푸시 및 공유 장부 접근은 하지 않았다.
