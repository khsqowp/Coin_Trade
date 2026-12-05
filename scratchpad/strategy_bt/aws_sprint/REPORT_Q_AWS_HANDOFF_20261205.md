# 레인 Q AWS 인계 · 2026-12-05

**NEWI-23(Tier 1)과 NEWI-43(Tier 2)의 TRAIN 전용 러너 준비 완료.** 실제 TRAIN은 총괄의 AWS 1회 실행으로 남긴다. 두 가족 모두 `TRAIN_ONLY_NOT_G`다.

- **가족 선정 및 조합류 검토 결과:**
  - `NEWI-23` (`US-CBOE-FRONTBACK-KINK`, Tier 1, 91점, 16셀): Cboe `VIX9D/VIX`(초단기 패닉) × `VIX3M/VIX1Y`(장기 곡선 역전) 2차원 곡면으로 `SPY, QQQ, IEF, TLT, GLD` 비중을 매주(5 XNYS 세션) 전환한다(`2011-01-04 ~ 2018-10-26`, 2018년 약세장 게이트).
  - `NEWI-43` (`ANTI-NULL-CONTINUOUS-TILT-US`, Tier 2, 82점, 12셀): `SPY 60%` 고정 코어 + `40%` 위성을 롤링 표준화 `log(VIX)`와 미 국채 `10_yr` 20세션 금리 속도의 복합 점수에 대한 연속 로지스틱 함수로 `QQQ ↔ TLT/GLD`에 매주 배분한다(`2004-11-18 ~ 2018-10-26`, 2008·2018년 약세장 게이트).
  - 조합류 검토(`NEWI-13/15/16`): `NEWI-13`은 미분리 `yahoo_daily_indices`, `NEWI-15`는 Yahoo `RIGHTS_HOLD` 승인 외 팩터 ETF(`MTUM/USMV/QUAL/VLUE`), `NEWI-16`은 승인 외 ETF(`DBC/UUP`)가 필요해 제외했다. `NEWI-23`·`NEWI-43`은 기적재된 `MANIFEST_v3.csv`의 3개 TRAIN 분할 파일만으로 Yahoo `RIGHTS_HOLD` 승인 외 ETF 0종, 신규 S3 업로드 및 `MANIFEST_v4.csv` 발행 없이 완결된다.
  - 기존 레인 L(`NEWI-35` #267)·레인 N(`NEWI-42` #268, `NEWI-24` #269) 및 전체 레지스트리(271건)와 신호·입력 지수·배분 구조가 중복되지 않는다. 다만 미국 주식 노출을 공유하므로 실측 상관 `|ρ| < 0.5`는 미확인이며 JSON의 `winner_base_daily_nav`로 사후 대조할 수 있다.
- **사전등록·동결·분모:** `lint_lane_q.py`(`prereg_lint.lint_fixed_profile` 사용) 2/2 PASS, 독립 사전검토(`9473a418`) PASS 후 `e3df65c`에서 동결했다(SHA-256: `PREREG_US_NEWI23_20261205.md` `fc0b25a46286e642f5b7f0800d1b4fc145a5cb9847cc423338d9f627f020896c`, `PREREG_US_NEWI43_20261205.md` `0a3dfc28db7e55bb96430ffaf85eb4c41ef4125bf2e8da089a22d1b6d311c291`, `LANE_Q_PROTOCOL_20261205.md` `2c3da11f3809bf8a2f292681892fd05ad5dd97c82679f7e28004e022adc3e3a7`). 분모는 `NEWI-23 +16`, `NEWI-43 +12` 총 **`+28` 단일 예약**(잠정 `6,324 → 6,352`, 역사 분모 대사 미확인, 실행 장부 행 추가 0).
- **코드 검증·합성 테스트:** 독립 코드 리뷰(`86466efc`) 차단 결함 0건으로 PASS(`lane_q.py` `16d6ad18...`, `newi23.py` `ec8fca44...`, `newi43.py` `b44093ab...`). Python 3.12.3, pandas 3.1.1, numpy 2.5.5, exchange_calendars 4.13.4, PyArrow 26.0.1에서 보강된 합성 테스트 `test_lane_q.py` 9/9 PASS(1.65s): 28셀 × 3경로 JSON, 원시 Cboe/Treasury 및 가공 신호 미래 변조 인과성(접두 불변), `t+2 >= final` 지연 주문 생략, 컷오프 초과·비자정·null 날짜 차단, `MANIFEST.csv` 해시·중복키·변조 차단, 경로 탈출·덮어쓰기 차단, NEWI-43 부호·수치 독립 대조 검증 완료.
- **미확인·실행 안 함 항목:** 실제 TRAIN 실행 0회, TEST·홀드아웃(`>2018-10-26`) 열람 0회, AWS S3 HEAD/GET·인스턴스 호출 0회, 지출 $0, 실행 장부 추가 0행. 원격 `manifest/MANIFEST_v3.csv`의 원격 바이트·해시, 실제 패널 신호 결측·가격 QA, 역사적 공개본 정정 여부, 실측 상관 및 2022년·귀무·G 판정은 확인 안 됨. 공식 `codex3` 미승인.

## 배치와 입력

AWS 평탄 코드 폴더에 `newi23.py`, `newi43.py`, `lane_q.py`, `lane_n.py`, `newi35.py`, `f_stage1.py`, `research_paths.py`(저장소 원본 `../orderblock_loop/research_paths.py`), 동결 문서 3종(`LANE_Q_PROTOCOL_20261205.md`, `PREREG_US_NEWI23_20261205.md`, `PREREG_US_NEWI43_20261205.md`)을 함께 둔다. `manifest/MANIFEST_v3.csv`를 로컬 `raw/MANIFEST.csv`로 받는다.

| S3 키 | 로컬 `--data-root` 기준 | 바이트 | SHA-256 | 사용 |
|---|---|---:|---|---|
| `manifest/MANIFEST_v3.csv` | `MANIFEST.csv` | 미확인(14,482키) | 원격 미확인 | 23·43 |
| `raw/cache/orderblock/train_split/2018-10-26/us_design_etf.parquet` | `cache/orderblock/train_split/2018-10-26/us_design_etf.parquet` | 1,191,630 | `3c5a244f6d7d2870b1de529b5f6f3ef9aa0502ac77396b90152f0602ed1acbe2` | 23·43 |
| `raw/cache/orderblock/train_split/2018-10-26/cboe_index_history_train.parquet` | `cache/orderblock/train_split/2018-10-26/cboe_index_history_train.parquet` | 676,317 | `107b7ff639d362a622fc04f8d4f43453e0625ca26249884b69d19521ec60d0bb` | 23·43 |
| `raw/cache/orderblock/train_split/2018-10-26/treasury_par_yield_curve_train.parquet` | `cache/orderblock/train_split/2018-10-26/treasury_par_yield_curve_train.parquet` | 198,819 | `c965879c2c605124a97e1d8d881a54fa377655fc454a5fb46b3e12e333e5e21f` | 43 |

- Parquet 합계: 3파일, **2,066,766 바이트(약 1.97 MiB)** + `manifest/MANIFEST_v3.csv` 1파일.
- [공통 계약](LANE_Q_PROTOCOL_20261205.md) · [NEWI-23 사전등록](PREREG_US_NEWI23_20261205.md) · [NEWI-43 사전등록](PREREG_US_NEWI43_20261205.md)

## 총괄 실행 명령 (한 줄)

코드를 배치한 평탄 폴더에서 실행한다(`$TRADING_DATA_DIR/aws_sprint/q/raw` 및 상위 출력 폴더는 사전 존재, 출력 JSON은 미존재 신규 경로여야 함).

```bash
export TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data PYTHONDONTWRITEBYTECODE=1 && python3.12 -B newi23.py --data-root="$TRADING_DATA_DIR/aws_sprint/q/raw" --out="$TRADING_DATA_DIR/aws_sprint/q/newi23_train.json" && python3.12 -B newi43.py --data-root="$TRADING_DATA_DIR/aws_sprint/q/raw" --out="$TRADING_DATA_DIR/aws_sprint/q/newi43_train.json"
```
