# 레인 P2 서버 실행 인계 (`NEWI-37` · `NEWI-03` R2) · 2026-12-06

**`PLAN_I` 코인 Tier 2 (`NEWI-37` · `NEWI-03`) R2 TRAIN 전용 러너 준비 완료.** 실제 TRAIN은 총괄의 서버 1회 실행으로 남긴다. 두 가족 모두 `TRAIN_ONLY_NOT_G`이며 공식 `codex3` 미승인 상태다.

## 1. `um_metrics` `OI == 0` 실측 QA 검증 (TRAIN 경계 내부 전용)

선행 R1 러너(`i_crypto_lane_p.py`, 동결 PREREG SHA-256 `42a35c220d578893cad346a22b9d9f6e3cb47102d579c4160111f401dfe5018c`)가 입력 검증에서 `ValueError: invalid sum_open_interest_value`로 중단된 원인을 `trading_data/external/crypto/binance/um_metrics` 및 스테이징 `trading_data/aws_sprint/p/raw/crypto/binance/um_metrics` 양쪽에서 직접 검증했다(대상: 15종목 × `2021-12`~`2023-11` 360개 파일, `< 2023-11-06 00:00:00` 필터 적용; `>= 2023-11-06` TEST 및 `>= 2026-06-01` 홀드아웃 미열람, 가격·수익률 미열람).

- **총 읽은 행:** `3,045,119`행 (원본·스테이징 완전 일치)
- **`sum_open_interest_value == 0` 행:** **`1,982`행 (`61/360` 파일)**
  - `2022-03`: 15파일 1,756행 (예: `BTCUSDT` `2022-03-07 15:30:00`~`2022-03-08 07:10:00` 117행)
  - `2022-09`: 2파일 2행
  - `2023-04`: 15파일 150행
  - `2023-06`: 15파일 60행
  - `2023-08`: 14파일 14행
  - `2023-11`(`< 2023-11-06 00:00:00`): 0행 (배경 메모의 76파일·`2023-11` 언급은 컷오프 이후 행 포함 전수 기준이며, 본 검증은 TEST/홀드아웃 봉쇄를 위해 `2023-11-06` 이후 행을 열람하지 않음)
- **비정상 값:** 음수(`< 0`) `0`행, `NaN` `0`행, `inf` `0`행.
- **월별 유효(`> 0`) 커버리지 최소치:** 정식월 `98.68%` (`AAVEUSDT 2022-03`, `8,810 / 8,928`, 문턱 `90%` 상회), 절단 최종월(`2023-11`) `100.00%` (문턱 `75%` 상회).
- **4시간봉 영향:** `OI == 0`이 포함된 `(symbol, 4h_bar)`는 총 `122`개이며, 이 중 `45`개(`2022-03-07 16:00Z·20:00Z`, `2022-03-08 00:00Z` × 15종목)는 유효 5분 행 수가 36개 미만으로 `oi_flush = NaN`(진입 신호 미발생) 처리된다.

## 2. R2 사전등록 동결 · 코드 검증 · 분모 승계

- **사전등록 개정 및 동결:** [PREREG_I_CRYPTO_LANE_P_R2_20261206.md](PREREG_I_CRYPTO_LANE_P_R2_20261206.md)
  - 개정 내용: 유한 `sum_open_interest_value <= 0` 행을 결측으로 간주해 유효 5분 시계열 및 `oi_flush` 계산에서 제외(신호 미발생, 직전값 전방채움·보간·0 대입 금지), `NaN`/`inf`/비숫자형 및 타임스탬프 오류는 전 행 fail-closed 유지, 월별 커버리지(`>= 0.90` / `>= 0.75`) 및 4시간봉 유효 행(`>= 36`)은 엄격 양수(`> 0`) 행 기준으로 강제, 결과 JSON의 `data_quality.um_metrics_oi_nonpositive`에 결측 행·파일·4시간봉 집계 기록.
  - 나머지 전략 사양(`NEWI-37` 9셀 + `NEWI-03` 9셀), 컷오프(`1699286400000` / `1699228800000`), 체결·비용·펀딩·평탄도·지표는 R1과 완전 불변.
  - 린트: `lint_lane_p_r2.py` PASS.
  - 독립 사전검토: 서브에이전트 `d6e9e99e` **PASS** (검토본 SHA-256 `7750976b...`, BLOCKER 0 · MINOR 4 전부 반영 후 동결).
  - 동결 커밋·해시: 커밋 `f1e2029`, SHA-256 `0ddba730e2e703508388cf93e1c97a45958595a840c82a6f2676d8daa0bd7c1d` (`supersedes_prereg_sha256`: `42a35c220d578893cad346a22b9d9f6e3cb47102d579c4160111f401dfe5018c`).
  - **분모:** 선행 R1 동결 시 이미 `+18` 단일 예약(전략 성과 산출 0건·장부 행 0건)되었으므로 기존 `+18` 예약을 승계하며 **추가 분모 계상 `+0`**.
- **R2 러너 및 합성 검증:** 기존 동결본(`PREREG_I_CRYPTO_LANE_P_20261205.md`, `i_crypto_lane_p.py`, `test_i_crypto_lane_p.py`)을 수정하지 않고 R2 버전으로 분리 생성했다.
  - [i_crypto_lane_p_r2.py](i_crypto_lane_p_r2.py) SHA-256: `0ca85ec6dd0c426c6c7e39676b6c08969b91d3420e0789eb2cc19fe92e286696`
  - [test_i_crypto_lane_p_r2.py](test_i_crypto_lane_p_r2.py) SHA-256: `f7427a2df6c27fca8774e928d3af5e0bef4200ce9b27fff189845e6b658facba`
  - 합성 테스트: `unittest` **31/31 PASS** (R2 `16/16` + R1 회귀 `15/15`, 16.905s) — `OI == 0` / `< 0` 제외·비전방채움·36행 문턱·허위 `-100%` 차단·월별 유효 커버리지 fail-closed·`NaN`/`inf`/타임스탬프 오류 fail-closed·미래 `OI == 0` 및 컷오프 이후 변조 불변·JSON `data_quality` 정확 집계·`2023-12`/`2026-06` 미개방·`MANIFEST.csv`·경로 가드·수기 회계 검산 통과.
  - 독립 코드리뷰: 서브에이전트 `3974fb52` **PASS** (BLOCKER 0 · MINOR 4).

## 3. 스테이징 입력 및 결과 출력 경로

- **입력 스테이징 (기배치 확인):** `/home/noroot/CODE/Coin_Trade/trading_data/aws_sprint/p/raw` (`MANIFEST.csv` 1,831줄 = 헤더 + 1,830키, `crypto/binance/{um_klines_1m,um_fundingRate,um_markPriceKlines_1m,um_metrics}` 정규 파일).
- **결과 JSON 예정 경로 (미존재 확인):** `/home/noroot/CODE/Coin_Trade/trading_data/newi37_03_train_server_20261206.json`
  - 실행 완료 시 출력 JSON에 `prereg_sha256`, `supersedes_prereg_sha256`, `code_sha256`, `data_quality.um_metrics_oi_nonpositive`(결측 행 수·파일 수·4시간봉 집계 포함), `input_manifest`, `benchmarks`, `cells`(18셀 × 3시나리오), `families`가 기록된다.

## 4. 총괄 실행 명령 (서버 1회 TRAIN)

```bash
cd /home/noroot/CODE/Coin_Trade && export TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data PYTHONDONTWRITEBYTECODE=1 && /home/noroot/CODE/Coin_Trade/.venv/bin/python -B scratchpad/strategy_bt/aws_sprint/i_crypto_lane_p_r2.py --data-root="$TRADING_DATA_DIR/aws_sprint/p/raw" --out="$TRADING_DATA_DIR/newi37_03_train_server_20261206.json"
```

## 5. 실행 안 함 · 미확인 항목

- 실제 TRAIN 실행 `0회` (총괄 실행 대기), TEST(`>= 2023-11-06`)·홀드아웃(`>= 2026-06-01`) 열람 `0건`, AWS 호출 및 지출 `$0`, `TRAIN_TRIALS.csv` 수정 `0행`.
- 실제 스테이징 파일 1,830개 전수 SHA 대조 및 `um_klines_1m` 1분 연속성·`um_fundingRate` 8시간 정산·`um_markPriceKlines_1m` 커버리지 QA는 총괄의 1회 실행 시 검증된다.
- 두 가족 모두 생존자 15종목 코호트·2018년 UM 이력 부재·귀무/다중검정/공식 `codex3` 미승인 상태의 `TRAIN_ONLY_NOT_G` 진단이다.
