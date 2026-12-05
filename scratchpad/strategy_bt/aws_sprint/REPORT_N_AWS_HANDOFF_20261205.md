# 레인 N AWS 인계 · 2026-12-05

**NEWI-42와 NEWI-24의 TRAIN 전용 러너 준비 완료.** 실제 TRAIN은 총괄의 1회 실행으로 남긴다. 두 가족은 `TRAIN_ONLY_NOT_G`다.

- NEWI-42는 승인 ETF 11종의 추세 확산 폭과 직전 관측일 VIX·국채곡선으로 성장 및 방어 비중을 바꾼다. NEWI-24는 Cboe 변동성 상대값으로 DIA·EEM·QQQ·SPY 중 하나를 고르고 스트레스 때 IEF를 섞는다. NEWI-24는 NEWI-35의 ETF 모멘텀·데드밴드와 신호가 다르지만 주식 노출을 공유한다. 실측 `|ρ| < 0.5`는 확인되지 않아 독립 군집 판정은 보류한다. JSON에는 승자 기본 경로의 날짜별 NAV를 포함한다. 기존 NEWI-35 JSON에는 대응 날짜별 NAV가 없다.
- 두 사전등록의 독립 검토 PASS 및 `prereg_lint.py` 고정 프로필 검증 2/2 PASS. 레인 전용 lint 진입점을 사용했다. Registry 주식 목록에 NEWI-24·42 및 가족명 중복 0건, NEWI-35는 REJECT #267. `47d1d4c`에서 NEWI-42 +12, NEWI-24 +16 총 +28을 한 번 예약했다. 실행 장부에는 이번 레인의 실행 행이 없다. 총괄은 실제 실행 뒤 예약과 실행 행을 대사한다.
- 별도 독립 코드 검토 PASS. Python 3.12.3, pandas 3.1.1, numpy 2.5.5, exchange_calendars 4.13.4, PyArrow 26.0.1에서 합성 7/7 PASS. 28셀 × 3경로 JSON, 다음 시가·한 봉 지연, 미래값 교체, 컷오프 초과 행, 조합 입력 결측 처리, 해시·중복키·경로·덮어쓰기 차단 검증.
- 원격 업로드는 총괄 확인을 사용했다. 이 레인의 S3 HEAD/GET 0회. v3 원격 매니페스트 크기 및 해시는 확인되지 않았다. 세 Parquet의 바이트와 물리 행 수는 로컬 분할본의 고정값이다. 실제 패널 신호 결측, 당시 공개본의 정정 여부, 전략 결과는 확인되지 않았다. TEST 및 홀드아웃 열람 0회, 지출 0건.

## 배치와 입력

동일 폴더에 `newi42.py`, `newi24.py`, `lane_n.py`, `newi35.py`, `f_stage1.py`, `research_paths.py`, 두 사전등록과 공통 계약을 둔다. `research_paths.py`의 저장소 경로는 `../orderblock_loop/research_paths.py`다. 인스턴스에 PyArrow를 포함한다. 매니페스트는 `manifest/MANIFEST_v3.csv`를 로컬 `raw/MANIFEST.csv`로 받는다.

| S3 키 | 바이트 | 사용 |
|---|---:|---|
| `manifest/MANIFEST_v3.csv` | 미확인 | 24·42, 고유 키 14,482개 |
| `raw/cache/orderblock/train_split/2018-10-26/us_design_etf.parquet` | 1,191,630 | 24·42 |
| `raw/cache/orderblock/train_split/2018-10-26/treasury_par_yield_curve_train.parquet` | 198,819 | 42 |
| `raw/cache/orderblock/train_split/2018-10-26/cboe_index_history_train.parquet` | 676,317 | 24·42 |

[고정 해시와 공통 계약](LANE_N_PROTOCOL_20261205.md) · [NEWI-42 사전등록](PREREG_US_NEWI42_20261205.md) · [NEWI-24 사전등록](PREREG_US_NEWI24_20261205.md)

## 총괄 실행 명령

코드를 배치한 폴더에서 실행한다. `trading_data/aws_sprint/n/raw`와 출력 상위 폴더는 미리 존재해야 한다. 각 JSON 경로는 새 파일이어야 한다.

```bash
export TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data PYTHONDONTWRITEBYTECODE=1 && python3.12 -B newi42.py --data-root="$TRADING_DATA_DIR/aws_sprint/n/raw" --out="$TRADING_DATA_DIR/aws_sprint/n/newi42_train.json" && python3.12 -B newi24.py --data-root="$TRADING_DATA_DIR/aws_sprint/n/raw" --out="$TRADING_DATA_DIR/aws_sprint/n/newi24_train.json"
```
