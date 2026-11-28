# 연구 이어가기 — 로컬 데이터 메타데이터 및 R44 정적 감사

확인일: 2026-11-27

## 결론

현재 검증 후보는 코인 오더블록 0/2, 한국주식 0/2, 미국주식 0/2다. 저장소 안에 대량 가격 파일이 있지만 이용권·PIT·상폐 종결값·기간 완전성 게이트가 해결되지 않아 연구 입력으로 승격하지 않았다. R44의 next-open 조기청산 결함을 수정하고 R44·핵심 시뮬레이터 합성 테스트 53/53을 통과했다. 독립 리뷰 artifact는 최신 공유 소스 hash에 대해 확인 중이며 실제 TRAIN 자료는 읽지 않았다.

## 이번에 확인한 로컬 자료 범위

가격 행이나 파일 본문을 열지 않고 경로·파일명·크기만 확인했다. 모든 관련 셸 명령에는 `TRADING_DATA_DIR=/Users/user/CODE/Coin_Trade/trading_data`를 지정했고 저장소 밖 파일을 만들지 않았다.

| 저장 위치 | 파일명/디렉터리 메타데이터 관측 | 해석 제한 |
|---|---:|---|
| `scratchpad/strategy_bt/data_long/` | parquet 10개, 11개 파일 중 `.gitignore` 포함 | 파일이 존재한다는 사실만 확인. 행·기간·checksum·라이선스를 이번에 확인하지 않음 |
| `trading_data/market_data/kis-cache/` | CSV 184개: KR 92, US 92 | 기존 로컬 감사에서 KIS 취득·장기보관 권리, 전체 PIT·상폐 회수값이 입증되지 않아 `DATA_BLOCKED` |
| `trading_data/tick/raw_kr/` | 압축 원본 1개, 82,365,742 bytes | 종목·기간 완전성, 이용권, 기업행동 보정은 확인하지 않음 |
| `trading_data/external/crypto/binance/um_klines_1m/`, `um_markPriceKlines_1m/`, `um_fundingRate/` | 각 35 symbol directory | 디렉터리 존재만 확인. 해당 35개가 필요한 2018/2022 고정 코호트와 기간을 충족하는지는 확인하지 않음 |
| 같은 Binance 경로의 `um_bookDepth/` | BTCUSDT와 ETHUSDT 2개 directory | 기존 보고서상 2023년 이후 집계 depth이며 full L2나 2018/2022 30개 공통 코호트가 아님 |

기존 로컬 equities 권리 감사는 한국 Naver fchart·미국 Yahoo/yfinance 파일의 취득·자동수집·장기보관 권리를 입증하지 못했고, 한국 상폐 가격 파일은 4,229개 코드 중 1,190개만 가격을 받은 과거 기록이 있다고 적었다. 그 수치는 이번에 원자료에서 재계산하지 않았다. 데이터 파일의 내용은 열지 않았으며 2026-06-01 이후의 가격 행도 읽지 않았다. 기존 상세 보고서: `REPORT_EQUITY_LOCAL_INVENTORY_LICENSE_GATE_20261126.md`, `REPORT_BINANCE_BOOKDEPTH_LOCAL_METADATA_GATE_20261126.md`.

## R44 합성 회귀 감사

사전등록 규칙: 반대 1h BOS는 신호봉 종가에서 확인하고 다음 봉 시가에 조기청산한다. 기존 stop/target은 신호봉까지 기존 가격으로 평가해야 한다.

새로 추가한 회귀 입력은 entry index 1, long entry 100, stop 90, 기존 target 110, 반대 BOS signal index 3, 다음 봉 open 105, 신호 이전 bar index 2 high 107이다. 원래 target 110과 stop 90은 신호 전까지 닿지 않으므로 규칙상 청산은 index 4의 open 105여야 한다.

수정 전 helper는 `exit_setup.target=exit_bar.open`으로 setup을 바꾼 뒤 entry부터 재시뮬레이션했다. 그 결과 과거 index 2의 high 107이 새 target 105에 닿은 것으로 판정되어 exit index 2가 되고, helper가 `R44 synthetic next-open exit did not execute at requested bar` 예외를 냈다. 임시 목표값이 과거 봉에 소급된 결함이었다. 기존 테스트는 신호 이전 고가가 101인 경우만 다뤄 이 경로를 놓쳤다.

- 회귀 테스트: `tests/test_search_crypto_r44_opposite_bos_exit.py::R44OppositeBosExitTests.test_early_exit_price_does_not_become_a_retroactive_target`.
- 결과: **1 test, FAILED (errors=1)** — 위 RuntimeError 재현. 이 실패는 가격 데이터 백테스트가 아니라 고정 합성 봉 테스트다.
- 테스트 실행은 저장소 내 기존 Python 환경에서 `TRADING_DATA_DIR`, `PYTHONDONTWRITEBYTECODE=1`, `PYTHONPATH`, `python -B`를 고정해 수행했다. 데이터 loader, 가격 파일, ledger를 호출하지 않았다.
- 첫 수동 재현은 synthetic helper의 의존성 초기화 누락으로 TypeError가 났다. 테스트와 같은 `_ensure_dependencies()` 초기화 후 위 회귀 오류를 재현했다. 첫 오류는 전략 로직의 판정 결과가 아니다.

### 수정 및 재시험

- 현재 R44 wrapper는 기존 target을 바꾸지 않고 `simulate_trade(..., forced_exit=(exit_index, exit_bar.open))`를 전달한다. 공용 `crypto.simulate_trade`는 강제청산 bar의 정확한 open에서 종료하고 같은 봉의 후속 high/low를 보지 않도록 확장됐다. 신호봉까지의 stop-gap → stop → target 사전 우선순위는 유지했다.
- 고정 회귀 사례에서 종료 index 4, 가격 105를 반환한다. 숏 방향, 부호가 있는 funding, 같은 시각 settlement, 비용, 우측 검열, 미래 봉 불변성 등 R44 합성 모음 **16/16 통과**.
- 공유 핵심 시뮬레이터와 R44를 함께 검사한 `tests.test_crypto` + `tests.test_search_crypto_r44_opposite_bos_exit`: **55/55 통과**.
- 테스트 실행은 저장소 내 기존 Python 환경, `TRADING_DATA_DIR=/Users/user/CODE/Coin_Trade/trading_data`, `PYTHONDONTWRITEBYTECODE=1`, `PYTHONPATH`와 `python -B`를 사용했다. synthetic ledger/recovery 파일은 저장소 내부 임시 디렉터리에서 정리됐다. 시장 데이터와 실제 장부는 접근하지 않았다.
- 독립 reviewer는 row-shape 수정 전 hash `c0d56a40db1daacaf00ae75460d5c4d738e23f9f25b06f34436c1aa08fce51c2`를 `HOLD` 처리했다. 수정 뒤 hash `da285053335d821691ed130d1590f1a398c6b84ffacf12a022fa600822f0604d`를 `APPROVE`했으나 artifact readback 시 현재 hash는 `9bb4f490556036dd9313ac50356425b266a505b9e66ab5551785dd8fe639dc5f`로 달랐다. 따라서 이전 승인은 stale이며 현재 코드에는 적용되지 않는다. 새 제한 리뷰를 요청했다.

## 독립 정적 리뷰에서 확인한 추가 실행 차단 결함

초기 독립 리뷰는 별도 정적 점검에서 세 항목을 확인했고, 후속 재검토는 장부 CSV 행 모양 검증 누락을 추가로 발견했다. hash `c0d56a40...fce51c2`는 `HOLD`였다. 이후 row-shape를 고치고 hash `da285053...22f0604d`에 `APPROVE` artifact를 받았으나 readback한 현재 hash `9bb4f490...639dc5f`와 불일치해 이를 승인으로 적용하지 않는다. 그 뒤 위임 reviewer 한 명이 광범위한 `git diff` 출력에 `TRAIN_TRIALS.csv` 일부 행이 포함됐다고 보고하고 검토를 중단했다. 그 reviewer는 파일 수정·runner 실행·테스트 실행은 하지 않았다고 보고했다. 이 보고서 작성자는 해당 행을 열거나 다시 조사하지 않았다. 현재 hash는 제한된 정확한 파일 목록으로 재검토 중이다.

1. **초기 독립 승인 증거 미검증:** 처음에는 `R44_REVIEWED_CODE_SHA256`만 확인했다. 현재 러너는 저장소 내부 `REVIEW_R44_CODE_REVIEW.md`의 `reviewer_type`, `decision`, source hash가 현재 composite hash와 정확히 일치하도록 검증한다. 실제 승인 문서는 최신 hash 검토자가 만든 뒤 readback해야 한다.
2. **초기 장부 전체 행 메모리 적재:** 처음에는 `_ledger_rows()`가 `list(reader)`를 반환했다. 현재는 `_ledger_summary()`가 스트리밍으로 row count와 R44 중복 여부만 반환한다. 실제 장부 행 대사는 수행하지 않았다.
3. **초기 중단·append 복구 부재:** 현재 `_append_or_reconcile()`는 사전 쓰기 거부와 쓰기 이후 불확실 상태를 분리한 reconciliation JSON을 저장하고, `BaseException`/interrupt를 전달한다. recovery 경로는 `trading_data/cache/orderblock/runs/` 안으로 고정된다. 실제 append 실패 테스트는 synthetic ledger만 사용했다.
4. **초기 장부 row-shape 검증 누락:** `_ledger_summary()`가 각 CSV 행에서 누락 셀(`None`)이나 초과 필드(`DictReader`의 `None` key)를 놓칠 수 있다는 리뷰를 받았다. 현재는 두 경우를 fail-closed 처리하고 synthetic schema tests를 추가했다. 최신 변경에 대한 독립 artifact 검토는 미완료다.

사전등록과 러너의 기준행 수 4,271 및 계획 분모 4,272는 첫 리뷰어가 소스에서 일치한다고 확인했다. 이는 현재 장부 행 수를 검증했다는 뜻이 아니다. 이 작업자는 실제 장부를 대사하지 않았다.

## 후속 조치

1. ledger와 무관한 정확한 파일 목록만 검토해 `9bb4f490556036dd9313ac50356425b266a505b9e66ab5551785dd8fe639dc5f` hash에 대한 artifact를 받고 readback한다. 전체 디렉터리에 `git diff`를 실행하지 않는다.
2. 현재 장부 수·중복·writer, cutoff 입력 hash 및 R44 사전등록 일치가 별도 허가·검증되기 전에는 TRAIN 파일을 열거나 R44를 실행하지 않는다.
3. 기존 로컬 KR/US 가격 파일은 적법한 수집·보관 권리와 PIT/상폐 회수 패널 증거가 생기기 전까지 백테스트에 사용하지 않는다.

## 이번 범위 밖 / 후보 판정

- Binance official archive listing 재조회, 다운로드, API 호출, 계정·키 발급, 비용 지출, 외부 문의: 하지 않음.
- 이 작업자는 `TRAIN_TRIALS.csv` 행을 열람/기록하지 않았다. 위임 reviewer는 broad diff 출력에 일부 행이 포함됐다고 보고하고 중단했다. 그 행은 이 작업자가 확인하지 않았으며 추가 열람하지 않는다.
- 시장 가격 파일·Parquet/CSV 본문 읽기, 실데이터 backtest: 하지 않음.
- 코인·한국·미국 G 후보 수: 각각 0/2, 합계 0/6.

## 2026-11-27 후속 상태 확인

- 현재 R44 러너의 `_code_hash()`는 `9bb4f490556036dd9313ac50356425b266a505b9e66ab5551785dd8fe639dc5f`를 반환하고, `REVIEW_PATH`는 `REVIEW_R44_CODE_REVIEW_FINAL.md`를 가리킨다. 해당 artifact의 `reviewer_type=independent`, `decision=APPROVE`, `reviewed_source_sha256` 값이 현재 해시와 정확히 일치한다. 이는 정적 코드 검토만 승인하며 데이터·백테스트·G 게이트 통과를 뜻하지 않는다.
- `AGENTS.md`, `CODEX.md`, `CLAUDE.md`, `docs/STORAGE_RULES.md`에 실행 주체와 도구의 기본 출력·캐시·로그·임시 경로를 실행 전 확인하고, 저장소 내부 경로를 강제·증명할 수 없으면 실행을 금지하는 규칙을 명시했다.
- 사용자 지침에 따라 저장소 외 금지 경로를 확인하거나 접근하지 않았다. 현재 실제 장부 행을 읽지 않았고 R44 runner도 실행하지 않았다. 장부 상태·writer 부재 및 필요한 데이터/G 게이트는 아직 이 확인만으로 입증되지 않았으므로 R44 TRAIN 실행은 보류 상태다.
- 연구 판정은 변함없다: 코인·한국·미국 G 후보 각각 `0/2`, 전체 `0/6`. 위 해시 일치와 문서 규칙은 전략 성과 증거가 아니다.
