# 레인 L 미국 ETF 입력 검증 · 2026-12-05

**DATA_BLOCKED.** PLAN_I Tier 1에서 Yahoo 추가 입력이 필요 없는 NEWI-35와 NEWI-42를 우선 후보로 확인했다. 두 가족의 필수 승인 ETF 파일이 레인 H의 S3 매니페스트에 없어 실행 가능 가족은 0개다.

## 확인 근거

- 로컬 승인 파일 `cache/orderblock/train_split/2018-10-26/us_design_etf.parquet`는 1,191,630바이트다. SHA-256은 `3c5a244f6d7d2870b1de529b5f6f3ef9aa0502ac77396b90152f0602ed1acbe2`다. 기존 인벤토리는 11종, 51,226행 및 TRAIN 컷오프 초과 0행을 기록했다. [기존 인벤토리](../orderblock_loop/REPORT_US_DAILY_DATA_INVENTORY_20261202.md)
- 레인 H의 로컬 업로드 목록을 업로더와 같은 키 정렬, 헤더, CSV 줄바꿈으로 메모리에서 재구성했다. 14,479키·1,939,380바이트·SHA-256 `1e1050ca0d54fd9966d0cd7bbe3793605571f2f7fc9329a62faa5179d415a2cd`가 H 발행본 기록과 일치했다. 해당 목록의 `us_design_etf.parquet` 키는 0개다. S3 실시간 재조회는 하지 않았다. [H 적재 보고](UPLOAD_REPORT_20261205.md) · [업로더](upload.py)
- NEWI-07은 Yahoo 해외 지수, NEWI-08은 CBOE DSPX와 승인 범위 밖 섹터 ETF, NEWI-13은 Yahoo 선행지수와 구성 신호, NEWI-15는 승인 범위 밖 4개 팩터 ETF가 필요하다. 매니페스트에 있는 Yahoo ETF 원본은 21,452,621바이트이며 TEST·홀드아웃 혼합으로 보고됐다. 이 파일의 가격 행은 열지 않았다. [PLAN_I](PLAN_I_RESULT_DRIVEN_20261205.md) · [마스터 계획](MASTER_PLAN_20261205.md)
- `registry.py list`의 266개 출력에서 후보 ID 또는 후보명 일치는 0건이다. 이 결과는 이름 대조 범위다. 경제 가설 중복 심사는 사전등록 전에 남아 있다.

## 필요한 입력

| 대상 | 파일 | 바이트 | 매니페스트 |
|---|---|---:|---|
| 공통 | `MANIFEST.csv` | 1,939,380 | H 발행본 |
| NEWI-35·42 | `us_design_etf.parquet` | 1,191,630 | 키 없음 |
| NEWI-42 | `raw/equities/macro/treasury_par_yield_curve.parquet` | 216,228 | 키 있음 |
| NEWI-42 | `raw/equities/vix/cboe_index_history.parquet` | 844,876 | 키 있음 |

NEWI-42의 보조 파일은 행 경계와 당시 공개 시점 검증이 남아 있다. 총괄이 승인 TRAIN ETF 파생본의 허용 키와 해시를 제공하고 업데이트된 매니페스트를 승인해야 입력 검증을 재개할 수 있다.

사전등록·lint·독립 리뷰·동결·러너·합성 테스트는 입력 검증에서 중단했다. 분모 +0, 실제 TRAIN 0회, TEST·홀드아웃 행 접근 0회, AWS 호출 0회다. 제공 가능한 실행 명령은 없다.
