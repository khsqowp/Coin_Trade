# 공유 장부 잠금 회귀검사 범위 재점검 — 2026-11-28

## 결론

현재 소스에는 공용 writer-lock helper를 호출하는 연구 Python 모듈이 다수 있지만, 단일 `test_ledger_writer_lock.py`의 명시적 writer 목록은 그 호출 모듈 전체를 열거하지 않는다. 이 결과만으로 누락 모듈이 비협조 writer라고 단정할 수는 없지만, 테스트 목록 자체를 완전한 writer 인벤토리 증거로 쓸 수 없다. 실데이터 실행은 승인되지 않는다.

## 정적 확인 범위

- 읽기 범위는 `scratchpad/strategy_bt/orderblock_loop/`의 1단계 Python 소스와 `tests/test_ledger_writer_lock.py`였다. 공유 ledger 행, 시장가격, 캐시, 환경 외부 경로는 읽지 않았다.
- AST로 1단계 Python 모듈 안에서 `locked_append`, `open_locked_append`, `open_locked_append_fd`, `acquire_process_writer_lock` 중 하나를 호출하는 파일을 세었다. 총 **55개 모듈**이 포착됐다. 이 숫자는 helper 호출 모듈 수이지 실제 ledger writer의 완전한 수가 아니다.
- 같은 AST로 `test_ledger_writer_lock.py`의 네 고정 목록(`LEGACY_CRYPTO_APPENDERS`, `LEGACY_SAME_FD_LOCK_APPENDERS`, `LOCKED_STREAM_APPENDERS`, `LOCKED_NONHELPER_APPENDERS`)을 읽어 위 55개 중 **30개**가 명시돼 있음을 확인했다. **25개**는 이 테스트 파일의 명시 목록에 없다.
- 목록에 없는 모듈은 `search_crypto.py`, `search_crypto_r10.py`, `search_crypto_r11_exit_distance.py`, `search_crypto_r12_btc_daily_alignment.py`, `search_crypto_r13.py`, `search_crypto_r14.py`, `search_crypto_r15.py`, `search_crypto_r16_warmup_ablation.py`, `search_crypto_r17_reclaim_followthrough.py`, `search_crypto_r18_ob_matched_candle.py`, `search_crypto_r3.py`, `search_crypto_r4.py`, `search_crypto_r46_retest_wick_anchored_stop.py`, `search_crypto_r6.py`, `search_crypto_r7.py`, `search_crypto_r8.py`, `search_crypto_r9.py`, `search_equities.py`, `search_equities_r3.py`, `search_equities_r4.py`, `search_equities_r5.py`, `search_etf_regime_hedge_v1.py`, `search_volreg_r1_prereg.py`, `search_volreg_r1_test_freeze.py`, `volreg_r1_lib.py`다.
- 이 모듈 중 일부는 별도 테스트가 있거나 실제 append 경로가 아닐 수 있다. 따라서 위 목록은 곧바로 코드 결함을 뜻하지 않는다. 반대로 helper 이름의 호출 유무만으로 읽기·중복검사·분모 확인까지 동일 잠금 아래에서 이뤄진다는 것도 입증되지 않는다.

## 판정과 필요한 보완

현재 `ledger_writer_lock.py`는 stable sidecar flock을 사용하며 helper를 호출하는 참여 프로세스끼리 append 시점의 상호배제를 제공한다. 이 static audit은 모든 쓰기 진입점을 완전 분류하지 않았고, 각 runner의 ledger 사전조회와 append가 하나의 일관된 잠금 구간에 들어가는지도 검증하지 않았다. 기존 R46의 독립 코드 리뷰 반려와 실행 전 gate는 그대로 유효하다.

다음 보완은 실제 CSV 쓰기 호출과 동적 호출 경로를 기준으로 writer 목록을 자동 탐지하고, 모든 발견 writer의 잠금 계약·사전조회 순서·중복 ID/분모 재검사를 테스트로 증명하는 것이다. 현재 실데이터 백테스트, `TRAIN_TRIALS.csv` 열람/append, 새 전략 후보 승격은 수행하지 않았다.

## 합성 잠금 시험 재실행

- `TRADING_DATA_DIR=/Users/user/CODE/Coin_Trade/trading_data`와 저장소 내부 실행기 `PYTHONPATH`를 지정한 뒤 `test_ledger_writer_lock.py`를 실행해 **10/10 통과**했다.
- 시험은 합성 임시 장부로 동일·경쟁 프로세스 flock, 원시 FD 잠금 유지, ledger inode 교체, 기존 appender의 helper 사용 및 R39/R40 잠금 스트림을 확인했다. 실제 장부·시장 데이터는 열거나 쓰지 않았다.
- 첫 실행은 `PYTHONPATH` 누락으로 테스트 import 단계에서 실패했다. 저장소 내부 경로를 지정한 재실행에서 전부 통과했다. 이 합성 결과는 앞서 확인한 25개 목록 누락을 메우지 않으며, 사전 장부조회부터 append까지의 모든 실행기 경합이나 R46 실데이터 gate를 승인하지 않는다.

## 미국 RB batch writer 잠금 경합 수정 — 2026-11-28

- 상세 AST 재검사에서 `search_rb500_us.py`와 `search_rb1000_us.py`가 `RUNS/.cointrade_train_trials.lock`을 먼저 잡고 행 수를 읽은 뒤, 별도 stable sidecar 잠금을 요청하는 순서를 확인했다. 다른 공용 잠금 참여 writer는 private lock을 사용하지 않으므로 분모 확인과 실제 append 사이 경합이 가능했다.
- 코드 리뷰에서 새 순서를 global lock → private lock으로 바꾸면 이미 실행 중인 옛 코드와 교착할 수 있다는 HIGH 결함을 찾았다. 두 실행기에서 별도 private flock을 제거하고, 공용 process lock 아래에서 행 수 확인·분모 검사·append를 진행하도록 수정했다. 같은 함수 안에서 private `flock`을 다시 쓰지 않는다는 AST assertion도 추가했다.
- 수정 후 독립 코드 리뷰는 교착 결함이 제거됐다고 확인했다. 테스트는 **11/11 통과**했고, 저장소 범위 지정 `git diff --check`에 진단 출력이 없었다.
- 읽기 전용 process 검사에서 실행 중인 Python 연구 runner는 관측되지 않았다. 대상 ledger의 `lsof`에는 `pidinfo`의 `txt` mapping만 있었고 데이터 쓰기 FD는 보이지 않았다. `ps`는 권한 승인을 받아 실행했다. 이 순간 관측은 비협조 writer가 이후 시작하지 않는다는 보증은 아니다.
- 수정 전 코드로 이미 실행 중인 옛 writer는 분모를 먼저 읽은 후 공용 lock을 기다릴 수 있다. 이번 process snapshot에는 관련 Python runner가 보이지 않았지만, 실제 장부 행·시장자료 실행·append는 하지 않았다. 따라서 이 수정은 두 현재 runner를 보강했을 뿐, 저장소의 모든 writer에 대한 R46 실행 승인은 아니다.
