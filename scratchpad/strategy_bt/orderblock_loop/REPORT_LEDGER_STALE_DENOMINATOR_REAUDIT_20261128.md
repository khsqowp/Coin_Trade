# 공유 장부 분모 잠금 재감사 — 2026-11-28

## 결론

R46은 자체 실행 중 공용 process lock을 잡은 뒤 장부 요약을 읽지만, 현재 작업트리의 모든 장부 작성기가 그 계약을 지킨다는 증거는 없다. 읽기 전 분모를 얻고 나중에 잠금된 append를 수행하는 구형 코인 실행기 때문에 stale Bonferroni 분모가 append될 수 있다. 이 상태에서 R46 실데이터 실행을 승인하지 않는다.

## 조사 범위

- orderblock_loop Python source의 AST 기반 writer/caller 정적 인벤토리에서 shared `TRAIN_TRIALS.csv` append 가능 함수 56개를 식별했다.
- 장부 CSV 내용, 시세, 캐시를 읽지 않았고 실행기·테스트·백테스트를 구동하지 않았다.
- line evidence는 현재 source snapshot에 대한 reviewer의 read-only finding이며 파일·코드 변경 뒤 재검증해야 한다.

## 잠금 순서 판정

- **R46:** `search_crypto_r46_retest_wick_anchored_stop.py`는 `open_locked_append`에 진입한 다음 `_ledger_summary`를 읽는다. 자체 분모 순서는 맞지만 repository-wide serialization은 별개 문제다.
- **R2–R18:** 다수는 TRAIN에서 이전 장부 행 수를 먼저 읽고 데이터 처리 뒤 nonblocking append 잠금을 얻는다. 잠금 획득 자체는 동시 실행 일부를 거부하지만, 조회와 append 사이 다른 작성이 끝나면 이전 분모를 검사 없이 기록할 수 있다.
- **R19, R21–R38:** `_run_locked`에서 장부 상태·기준 분모를 먼저 읽고, 이후 `open_locked_append_fd`를 통해 shared lock을 얻어 append하는 stale-read 경로가 존재한다. R46 lock을 기다린 뒤 예전 분모를 append할 수 있어 위험이 더 직접적이다.
- **기타 writer 일부:** R39/R40은 locked append 안에서 재검사하고, R41–R44는 append-side ledger reconciliation을 사용한다. crypto RB500/coin-B/RB1000, KR R14, Wonyotti, VOLREG 일부는 append 직전 잠금 아래 recount/reject를 수행한다. US RB500/RB1000도 append-side 재검사를 한다. 이 판정은 해당 작성기 그룹이 stale 상태를 전혀 기록하지 못한다는 종합 증명은 아니다.

## 증거와 제한

- reviewer AST inventory: 56 writer functions.
- 직접 잠금 API 사용만으로는 충분하지 않다. 분모를 읽은 시점부터 append까지 동일 lock을 유지하거나, lock 획득 뒤 기대 분모와 식별 중복을 다시 검사해야 한다.
- 과거 실행기 source를 이미 메모리에 올린 장기 프로세스는 현재 파일 수정으로 갱신되지 않는다. 새 실데이터 실행 전에 허용된 read-only 프로세스/ledger writer 상태 확인이 별도로 필요하다.
- 현재 R46 독립 리뷰 승인은 과거 코드 해시를 대상으로 한다. writer lock 순서 또는 포함 코드가 바뀌면 그 승인을 승계하지 말고 새로운 정확 해시에 대해 다시 검토한다.

## 후속 방향

- R2–R18 및 R19/R21–R38 entrypoint가 첫 장부 읽기 전에 `acquire_process_writer_lock(nonblocking=True)`를 획득하고 process 종료까지 유지하도록 보강한다. 이미 안전한 append-side count/recheck는 보존한다.
- 합성 AST 회귀 테스트로 해당 그룹의 실행 진입점에서 lock → ledger read → data access → append 순서를 강제한다. 실제 장부·가격 데이터를 사용하지 않는다.
- 별도 독립 코드 리뷰, writer 부재 확인, 승인된 장부 요약/분모 대사, frozen source/data gate가 모두 통과하기 전에는 실데이터 실행이나 ledger append를 금지한다.

## 2026-11-28 후속 보강 및 재검토

- 첫 장부 접근 전 shared process lock을 얻도록 R2–R18 entrypoint 18개와 R19/R21–R38 entrypoint 19개를 보강했다. R2는 `search_crypto.py`이며 R5 실행기 파일은 현재 체크아웃에 없다. 각 프로세스는 종료까지 잠금을 유지한다. 병렬 계산은 한 실행기 내부에서 가능하지만, 이 37개 독립 실행기는 장부 보호를 위해 서로 직렬화된다.
- 회귀 테스트가 early runner를 저장소의 현재 파일에서 자동 발견하던 부분을 명시된 18개 파일 목록으로 바꿨다. 파일이 사라지거나 목록에 중복이 생기는 경우도 실패한다.
- 독립 재검토자는 현재 runner에서 경로 검증 뒤 잠금을 얻고 장부·데이터 작업을 하는 순서 결함을 찾지 못했다. 고정 early 목록은 체크아웃의 파일명과 일치한다고 확인했다.
- 지정 회귀 테스트는 `TRADING_DATA_DIR=/Users/user/CODE/Coin_Trade/trading_data`, 저장소 내부 `TMPDIR`, bytecode/cache 비활성화로 실행해 **13/13 통과**했다. 테스트 임시 디렉터리는 비어 있음을 확인한 뒤 제거했다. 파일별 trailing whitespace 없음, scoped `git diff --check` 통과.
- AST 잠금 순서 검사는 호출을 줄 번호로 정렬하므로 조건문·예외 흐름을 완전하게 모델링하지 않는다. 독립 검토에서도 이 미래 회귀 테스트 한계가 확인됐다. 현재 runner에는 잠금 전 장부·데이터 접근이 관측되지 않았지만, 이 검사는 형식 검증이나 전체 제어 흐름 증명이 아니다.
- 이 후속 작업은 장부 행·가격 데이터 열람, 백테스트, 수집, append를 하지 않았다. `AGENTS.md`, `CLAUDE.md`, `CODEX.md`의 단일 정규 저장경로·폐기 경로 접근 금지·중단 프로토콜이 현재 존재함을 확인했다. 실험 실행 승인이나 전략 성과 후보를 추가하지 않는다.
