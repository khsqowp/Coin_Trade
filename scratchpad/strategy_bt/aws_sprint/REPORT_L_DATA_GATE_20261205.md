# 레인 L 미국 ETF 입력 및 AWS 인계 · 2026-12-05

**NEWI-35 실행 준비 1/2. NEWI-42 DATA_BLOCKED.** 총괄이 승인 ETF TRAIN 객체를 v2에 추가했다고 확인했다. 로컬 파일은 1,191,630바이트, SHA-256 `3c5a244f6d7d2870b1de529b5f6f3ef9aa0502ac77396b90152f0602ed1acbe2`이며 Parquet 메타데이터는 51,226행이다. S3 HEAD/GET은 이번 레인에서 실행하지 않아 원격 바이트와 v2 파일 크기는 별도 확인되지 않았다.

## NEWI-35 인계

- `registry.py list --track stock`에서 NEWI-35·42 ID 및 가족명 일치 0건. 독립 사전검토에서 NEWI-35의 데드밴드·최소 간격 설계를 검토한 뒤 12셀을 한 번 예약했다.
- 초기 동결 `ea2f2531`의 편도 6bp를 첫 실행 전에 운영 매뉴얼 §3.5의 미국 비용으로 정정했다. R2는 편도 기본 10bp, 비용 2배 20bp이며 12셀 예약을 승계한다. R2 lint PASS, 독립 사전검토본 `1e07697f`, 최종 동결 `e9ac0efb`. [R2 사전등록](PREREG_US_NEWI35_R2_20261205.md)
- 러너 `fb2edfd1`, 테스트 `68fb3faf`. 합성 5/5 통과. 미래 가격 변조, 다음 시가·한 봉 지연·최소 간격, 비용, 파일 해시 고정, 컷오프 초과 거부, 12셀×3경로 JSON, 출력 덮어쓰기 거부를 확인했다. 별도 독립 코드 리뷰는 해시 확인 후 재개방 문제를 발견했고, 검증한 바이트로만 디코딩하도록 수정한 구현을 PASS로 판정했다. [러너](newi35.py) · [합성 테스트](test_newi35.py)
- 실제 TRAIN·TEST·홀드아웃 접근 및 AWS 호출 각 0회, 실행 장부 추가 0행, 지출 $0. 실제 패널의 XNYS 정렬·가격 QA 및 11종의 실제 배당·분할 장부 일치는 확인 안 됐다. 2022·귀무 및 G 판정은 이 진단 범위 밖이다. 공식 codex3 미승인.

| S3 키 | 로컬 `--data-root` 기준 | 바이트 |
|---|---|---:|
| `manifest/MANIFEST_v2.csv` | `MANIFEST.csv` | 미확인(14,480키) |
| `raw/cache/orderblock/train_split/2018-10-26/us_design_etf.parquet` | `cache/orderblock/train_split/2018-10-26/us_design_etf.parquet` | 1,191,630 |

총괄 AWS 1회 실행 명령. 저장소 루트에서 실행하며 `trading_data/aws_sprint/l/raw/`에 위 두 파일을 배치한다. AWS 환경의 `.venv`에는 `exchange_calendars==4.13.4`, NumPy, pandas, PyArrow가 필요하다.

```bash
TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data PYTHONDONTWRITEBYTECODE=1 .venv/bin/python scratchpad/strategy_bt/aws_sprint/newi35.py --data-root=/home/noroot/CODE/Coin_Trade/trading_data/aws_sprint/l/raw --out=/home/noroot/CODE/Coin_Trade/trading_data/aws_sprint/l/newi35_train.json
```

## NEWI-42와 대체 가족

- 국채 원본 `raw/equities/macro/treasury_par_yield_curve.parquet`(216,228바이트)는 컷오프 이후 2,014행, CBOE 원본 `raw/equities/vix/cboe_index_history.parquet`(844,876바이트)는 컷오프 이후 42,549행이 기존 인벤토리에 기록돼 있다. 승인된 TRAIN 분리본의 객체 키·크기·해시가 필요하다. v2 갱신 공지는 ETF만 추가했다. 물리 분리와 혼합 파일 직접 접근 차단은 마스터 계획의 실행 조건이다. [입력 인벤토리](../orderblock_loop/REPORT_US_DAILY_DATA_INVENTORY_20261202.md) · [마스터 계획](MASTER_PLAN_20261205.md)
- 대체 Tier 1 중 NEWI-23·24는 CBOE, NEWI-28·30은 공식 국채 입력이 필요하다. NEWI-07·08·13·15·26·36·39는 권리 보류, 추가 종목 또는 교차시장 입력에 걸린다. 승인 ETF만 쓰는 NEWI-09·12는 Tier 2다. NEWI-42는 동결·러너·실행 명령 없이 분모 +0으로 보류한다. [PLAN_I](PLAN_I_RESULT_DRIVEN_20261205.md)

## 최초 v1 검사 기록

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
