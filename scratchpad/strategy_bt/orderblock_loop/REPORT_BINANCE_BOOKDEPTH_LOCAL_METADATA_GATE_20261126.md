# Binance USDⓈ-M `bookDepth` 로컬 메타데이터 게이트

확인일: 2026-11-26. 범위는 저장소 내부 `trading_data/external/crypto/binance/um_bookDepth/`의 디렉터리·파일명·파일 크기, Binance 공식 공개 문서다. Parquet 행·값·후보 성과는 읽지 않았다. 공유 시도 장부도 읽지 않았다.

## 확인된 로컬 범위

- `BTCUSDT`, `ETHUSDT` 두 심볼 디렉터리에 월별 Parquet 47개씩, 총 94개(약 1.03 GB)가 있다.
- 파일명 범위는 각 심볼 `2023-01`부터 `2026-11`까지로 보이며, 봉인 cutoff `2026-06-01` 이전의 월 이름은 심볼당 41개(2023-01~2026-05), 합계 82개다. 2026-06 이후 파일은 열지 않았다.
- 이번 메타데이터 점검에서 파일 SHA-256, schema, row count, 내부 timestamp 연속성, 각 월의 원본 URL/공식 checksum 연계는 확인하지 않았다. 따라서 보유 자료의 원본 동일성·내용 완전성은 미확인이다.

## 무엇을 나타내는 자료인가

Binance 공개 데이터 저장소의 공식 안내는 거래 가능한 데이터의 공개 archive 및 checksum 체계를 설명한다. Binance 공식 `binance-public-data` 저장소 issue #447의 Binance collaborator 답변은 각 timestamp에서 `bookDepth`가 mid-price 기준 ±5% 내 여러 고정 가격대의 누적 심도를 제공하며, `depth`는 코인 수량, `notional`은 명목가치라고 정의한다. 따라서 이 자료는 특정 가격대별 집계 요약이다. 주문별 가격 레벨·수량 업데이트를 담은 full L2 order-book snapshot/replay로 해석하지 않는다.

Binance Vision 데이터 약관 v1.0(2026-08-26)은 자료 접근을 무료로 제공하고, 개인 비생산 연구 및 개인용 비상업 역사 백테스트를 허용한다고 명시한다. 실거래 주문 실행, 상업적 주문 생성, 제3자 유료 신호 배포 등은 제외된다. 이 약관은 자료와 파생 분석물에도 적용된다고 밝히며, 라이선스 표기는 CC BY-NC-SA 4.0이다. 단, 로컬 파일을 언제 어떤 약관으로 내려받았는지에 대한 파일별 취득 기록은 이번 메타데이터 점검으로 입증하지 않았다.

## 목표 적합성 판정

- 자료가 포착하는 범위는 2개 계약, 2023-01 이후다. 2018·2022 공통 코호트와 30개 이상 심볼의 G 기준에 부족하다.
- 가격대별 총량/명목가치만으로는 대기열, 개별 호가 갱신, 실제 흡수/재충전 이벤트를 재구성할 수 없다. 그런 미시구조 가설은 이 입력만으로 검증 불가다.
- 주문장 수량을 feature로 추가하는 제한 TRAIN 연구의 잠재 입력일 수는 있지만, 이를 독립 전략이나 full L2 검증으로 세지 않는다. 실행 전 별도 사전등록, 2026-06-01 cutoff 전용 reader, 원본/hash·schema·연속성 대사가 필요하다. 동시 실행 상태를 확인할 수 없었으므로 이번에는 Parquet 행 검사나 전략 실행을 시작하지 않았다.

**결론:** 로컬 `bookDepth`는 2심볼의 집계 깊이 자료라는 메타데이터만 확인됐다. 완전한 L2 또는 G 후보 데이터로 승인하지 않는다. 코인 오더블록 G 통과 후보는 계속 0/2다.

## 공식 출처

- Binance Public Data repository: https://github.com/binance/binance-public-data
- Binance collaborator explanation for `bookDepth` fields: https://github.com/binance/binance-public-data/issues/447
- Binance Vision Dataset Terms v1.0: https://github.com/binance/binance-public-data/blob/master/TERMS_AND_CONDITIONS.md
