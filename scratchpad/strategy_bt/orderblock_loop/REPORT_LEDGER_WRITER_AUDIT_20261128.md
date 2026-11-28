# TRAIN ledger writer 잠금 범위 감사

확인일: 2026-11-28 (Asia/Seoul)
범위: 저장소 Python 소스 정적 확인. `TRAIN_TRIALS.csv` 본문·행, 가격자료, 실행 프로세스 상태는 열거나 검색하지 않았다.

## 결론

R46의 sentinel/flock만으로 저장소의 공유 ledger writers 전체를 배제할 수 없다. 두 독립 소스 감사가 no-lock 후보 24개 모두에서 ledger append 경로를 확인했고, 이 중 20개가 호출하는 `resource_guard.heavy_task()`는 실제 잠금이 아니다.

## 재현 가능한 소스 검색

다음 정적 스캔은 `/Users/user/CODE/Coin_Trade/`에서 Python 파일만 읽고 `.git`, `trading_data`, `tests`를 제외했다. 데이터 경로 환경변수는 정확한 정규 경로로 설정했다.

```sh
TRADING_DATA_DIR=/Users/user/CODE/Coin_Trade/trading_data PYTHONDONTWRITEBYTECODE=1 python3 -B -c 'from pathlib import Path; root=Path("."); refs=[]; writers=[]; locked=[]; unlocked=[]; pats=(".open(\"a\"", ".open(\"a+\"", ".open(\"a+b\"", "os.O_APPEND", "open(\"a\"", "open(\"a+\""); locks=("fcntl", "flock", ".cointrade_train_trials.lock", ".ob_attrition_train_trials.lock", "LOCK_NAME");
for p in root.rglob("*.py"):
 if any(x in p.parts for x in (".git","trading_data","tests")): continue
 try: s=p.read_text(encoding="utf-8")
 except (OSError,UnicodeError): continue
 if "TRAIN_TRIALS" in s: refs.append(p)
 if any(x in s for x in pats) and "TRAIN_TRIALS" in s:
  writers.append(p); (locked if any(x in s for x in locks) else unlocked).append(p)
print("source refs",len(refs),"candidate append/writer files",len(writers),"lock-token files",len(locked),"no-lock-token files",len(unlocked))'
```

출력은 `source refs 72`, `candidate append/writer files 51`, `lock-token files 27`, `no-lock-token files 24`였다. 이는 문자열 기반 후보 검색이지 27개가 올바르게 잠긴다는 증명은 아니다.

## 24개 no-lock-token 후보 독립 확인

두 검토자는 겹치지 않는 각 12개 소스 파일만 읽었다. 총 24/24에서 공유 `TRAIN_TRIALS.csv`에 도달하는 append 코드 경로를 확인했다.

- 20개는 `resource_guard.heavy_task(...)` 범위에서 계산·append한다. 이 범위가 잠금이라고 처음 분류됐으나, 현재 `resource_guard.py`는 `heavy_task()` 본문에서 root 여유 공간만 검사하고 `yield`하며 docstring에 `Run without serialization`이라고 명시한다. 따라서 파일 잠금을 취득하지 않는다.
- 4개는 지정된 코드 범위에서 `heavy_task`도 직접 lock도 확인되지 않았다. 식별된 두 파일은 `search_volreg_r1_prereg.py`, `search_volreg_r1_test_freeze.py`; 나머지 두 파일은 두 번째 12개 검토 목록에서 `search_etf_regime_hedge_v1.py`, `volreg_r1_lib.py`다.
- `search_crypto_r18_ob_matched_candle.py`는 정상 계산·append는 `heavy_task` 안에 있지만 실패 append 분기는 context 밖에 있다. 어차피 해당 context는 현재 직렬화하지 않는다.

검토 대상은 다음과 같다.

```text
search_crypto_r3.py
search_crypto_r16_warmup_ablation.py
search_crypto_r7.py
search_volreg_r1_prereg.py
search_crypto_r11_exit_distance.py
search_crypto_r6.py
search_crypto.py
search_crypto_r15.py
search_crypto_r9.py
search_crypto_r18_ob_matched_candle.py
search_crypto_r10.py
search_volreg_r1_test_freeze.py
search_crypto_r14.py
search_equities_r3.py
search_equities_r4.py
search_crypto_r8.py
search_crypto_r13.py
search_etf_regime_hedge_v1.py
search_crypto_r12_btc_daily_alignment.py
search_equities_r5.py
search_crypto_r17_reclaim_followthrough.py
search_equities.py
search_crypto_r4.py
volreg_r1_lib.py
```

24개 후보의 실제 append 함수를 다시 대조했다. 첫 12개는 `_append*`/`append_ledger`에서 ledger 파일을 직접 열어 쓰며, append 함수의 `flock` 호출이 없었다. 나머지 후보도 직접 append 경로다. 별도 helper `scratchpad/strategy_bt/common/ledger.py`에는 `append_row()` 내부 `flock`이 있지만, `orderblock_loop` 소스에는 그 helper를 호출하는 코드가 없고 helper의 7열 형식도 이 orderblock ledger의 11열 형식과 다르다. 따라서 이 helper의 잠금은 해당 후보 writer들을 보호하지 않는다.

`search_wonyotti_flow_bitmex_2018_2019_v1.py`는 24개 후보 목록 밖의 별도 writer다. 독립 소스 검토에 따르면 자체 `append_ledger()`에서 ledger FD에 `flock(LOCK_EX)`을 걸고 그 함수 안에서 행 검사와 append를 수행한다. 그러나 실행 전체와 초기에 읽는 전역 분모까지 잠그지는 않는다. 이 예외는 다른 writer들의 상호배제를 증명하지 않는다.

## 27개 lock-token 후보의 실제 잠금 범위

두 독립 검토자가 나머지 27개를 겹치지 않게 14개와 13개로 나누어 run lifecycle과 실패 append까지 읽었다. 모두 공유 장부 기록 경로가 있다. “잠금 토큰 존재”만으로 잠금 안전을 판단할 수 없다는 초기 결론이 확인됐다.

- R21–R26은 `.cointrade_train_trials.lock`을 계산 전체 동안 사용하지만 R19의 `.ob_attrition_train_trials.lock`과는 서로 배타적이지 않다.
- R19는 `.ob_attrition_train_trials.lock`만 전체 실행에 사용하며 R21–R26 그룹과 공통 잠금이 없다.
- R27–R38은 두 marker를 실행 전체에 보유하는 코드가 있으나 장부 파일 자체의 append `flock`은 없거나, 분모 확인과 append의 원자적 결합을 보장하지 않는다. R34–R38의 append는 직전 writer 검사에 의존한다.
- R39–R40은 전체 marker와 append `flock`이 있으나 분모 확인이 append lock과 분리되어 있다.
- R41–R43과 R46은 append 구간에서 장부 `flock`으로 분모 확인과 append를 함께 보호한다. R46은 run-directory `flock`과 두 marker도 보유한다.
- `search_kr_r14_batch.py`와 `search_rb500_us.py`는 별도 전체 실행 lock 없이 append 시점에만 `flock`을 사용한다. 이 구간은 장부 분모 재확인과 기록을 보호하지만 비협조적 예전 writer는 같은 프로토콜을 따르지 않을 수 있다.
- lock 파일을 `O_EXCL`로 만들고 별도 `flock`을 적용하는 구현은 stale marker, 소유자 종료, unlink 실패, 서로 다른 잠금 경로의 교차 실행을 각각 고려해야 한다. R19의 `lsof` writer 검사 역시 잠금 프로토콜을 따르지 않는 writer와 원자적으로 상호배제하지 않는다.

따라서 27개 모두가 안전하다거나 27개 모두가 완전히 무잠금이라고 말할 수 없다. 확인된 사실은 잠금 namespace가 혼재하고, 일부는 lock 범위가 계산 전체이며 일부는 append만 보호하고, 공용 파일을 쓰는 모든 실행을 일관된 하나의 프로토콜로 묶지 못했다는 점이다.

## 재개 전 필요한 최소 설계

1. `TRAIN_TRIALS.csv` writer 진입점을 문자열 후보가 아니라 AST/호출 그래프와 직접 append 함수로 완결 목록화한다. 실패 행과 예외 시 append도 포함한다.
2. 새 실행만 통제하는 공용 lock으로는 구형/비협조 writer를 막을 수 없다. 각 실행이 시작 전 ledger writer protocol을 따르는지 확인하고, 연구 기간에 다른 ledger writer를 시작하지 않는 운영 게이트를 함께 둔다. 현재 OS에서 프로세스 목록 확인 권한이 막혔고 `lsof`에는 `pidinfo`의 `txt` mapping만 관측되어 활성 writer 유무는 확인되지 않았다. 이는 쓰기 FD가 아니다.
3. 분모가 전역인 설계는 “실험 시작 때 N 확인 → 오랜 계산 → append”를 서로 다른 실험이 동시에 하면 충돌한다. 비용 큰 계산은 병렬 허용하되, 시작 직전 짧은 원자적 reservation/attempt-ID 등록과 append 단계만 공용 ledger lock으로 직렬화하거나, 고정된 사전등록된 denominator로 각 run을 독립시키는 방식 중 하나를 택한다. 어느 방식도 구현·검증 전에는 기존 run을 실행하지 않는다.
4. 락 helper는 정규 데이터 경로에만 reservation/lock metadata를 기록하고, 정전·프로세스 종료·동일 파일 경로 교체·부분 append·재시작의 합성 다중프로세스 테스트를 갖춰야 한다. 현재 `heavy_task()`를 전역 lock으로 바꾸는 것은 계산 전 구간을 직렬화하므로 해결책으로 사용하지 않는다.
5. 프로토콜 전환은 기존 연구 스크립트와 장부의 dirty 변경을 보존하며 작은 단위로 수행한다. 현재 worktree 변경은 사용자 소유일 수 있으므로, 명확한 소유권과 영향 분석 없이 다수 실행기를 일괄 수정하지 않는다.

## 현재 실행 게이트

`ps`는 OS가 `Operation not permitted`로 거부했다. 허용된 `lsof` 확인에는 `TRAIN_TRIALS.csv`의 데이터 FD가 아니라 Python의 `txt` mapping만 나왔다. 따라서 공유 장부 writer가 현재 없다는 사실은 증명되지 않았다. 장부 본문·행과 파일 metadata는 읽지 않았다. 현재 실행자 부재와 writer protocol이 모두 증명되기 전까지 R46 및 다른 ledger-writing 실험은 시작하지 않는다. 순수 코드 리뷰와 합성 격리 테스트 설계는 계속할 수 있지만, 이번 턴에는 실행하지 않았다.

## 후속 합성 테스트 확인 — 2026-11-28

현재 R46 소스와 테스트를 대상으로 다음 명령을 재실행했다.

```sh
TRADING_DATA_DIR=/Users/user/CODE/Coin_Trade/trading_data PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/Users/user/CODE/Coin_Trade/scratchpad/strategy_bt/orderblock_loop python3 -B -m unittest discover -s scratchpad/strategy_bt/orderblock_loop/tests -p 'test_search_crypto_r46_retest_wick_anchored_stop.py' -v
```

결과는 22/22 통과다. 첫 시도는 `PYTHONPATH` 누락으로 import 단계 실패, 두 번째는 테스트의 canonical `trading_data/cache/orderblock/r46_lock_tests` 임시 디렉터리 생성 권한 거부로 21개 통과·1개 오류였다. 정규 저장소 데이터 경로 내 합성 테스트 실행 권한을 받아 같은 명령을 재실행한 뒤 전체 통과했다. 테스트 대상은 합성 OHLCV·잠금 동작이며 시장 데이터나 공유 장부 행을 열지 않았고, 전략 성과를 증명하지 않는다.

위 실행은 기능 검증용 합성 시험만 추가했으며, 앞 절의 현재 공유 writer 부재가 확인되지 않았다는 결론은 바뀌지 않았다. R46 실데이터 실행은 계속 미승인이다.

## 경로 규칙 재확인

`AGENTS.md`, `CODEX.md`, `CLAUDE.md`, `docs/STORAGE_RULES.md`에는 거래 연구 파일의 정규 저장소와 데이터 루트, 모든 실행에 필요한 `TRADING_DATA_DIR`, 폐기된 경로 금지, 위임 에이전트·로그·임시파일에도 같은 제한을 적용하는 규칙이 기록돼 있다. 본 감사와 에이전트 지시도 정규 저장소 범위로 제한했다. 금지 경로를 확인하거나 접근해 작성자를 찾지 않았다. 저장소 내부 자료만으로 외부 작성 주체를 식별할 수 있는 근거는 확인하지 않았다.

이번 점검은 코드 정적 열람, 두 개의 제한된 소스 리뷰, 합성 단위시험만 수행했다. 시장 데이터 백테스트, 다운로드, 데이터 파일 삭제·이동, 커밋·푸시는 없었다. 공유 ledger 본문은 열지 않았다. 연구 자료는 정규 저장소 안에서만 다뤘다.

## R46 중복 trial ID 게이트 및 단일 경로 지시 재확인 — 2026-11-28

- R46 `_ledger_summary()`에 누락·중복 `trial_id` 거부 로직이 추가됐다. 인메모리 synthetic CSV로 중복 ID를 거부하는 테스트를 포함해 R46 테스트가 23/23 통과했다. 이 확인은 공유 장부를 열거나 쓰지 않았고 실데이터 결과를 만들지 않았다.
- 현재 R46 CODE_FILES는 26개이고 composite SHA-256은 `e59b33a5889d8f61ec7de955317c1b8d312ca2a24c846f3c71d30aa7336962d5`다. 기존 hash 리뷰는 이 변경을 포함하지 않으므로 재사용하지 않는다. 새 hash 독립 리뷰와 장부 요약 읽기 승인은 아직 대기다.
- 2026-11-27 19:28 UTC 독립 리뷰 1건은 이 hash를 재계산해 일치 확인 후 APPROVE했다. 승인 2건 중 1건만 확보되어 실행 허용 조건은 미충족이다. 최신 read-only `lsof`는 PID 12991 `pidinfo`의 `txt` mapping만 보여 write FD를 관측하지 못했으며, 전체 writer 부재의 증명으로 취급하지 않는다.
- `AGENTS.md`, `CODEX.md`, `CLAUDE.md`의 2026-11-28 상단 지침에 연구 산출물은 저장소 안에서만 생성, 정확한 `TRADING_DATA_DIR` 전달, 하위 프로세스/캐시/임시 경로 사전 확인, 외부 경로 의심 시 재조회·열람·이동·삭제 금지 및 내부 근거만으로 주체 식별이라는 차단 규칙이 이미 기록돼 있음을 확인했다. 세 파일을 새로 덮어쓰지 않았으며, 이번 변경 diff의 `git diff --check`가 통과했다.

R46 독립 리뷰에서 추가로 발견된 해시 경계 결함도 수정했다. top-level `ledger_writer_lock` import를 제거하고 `ledger_writer_lock.py` 및 `research_paths.py`를 27개 hash-pinned source set과 검증 모듈 집합에 포함했다. 승인 및 해시 게이트 통과 후 helper를 import하게 바꾸었으며, missing `trial_id` 픽스처를 추가했다. R46 synthetic tests 25/25, 두 파일 AST 2/2, scoped `git diff --check` 통과. 새 composite SHA-256은 `4a8a9de6d73239d812c5c0d641df08bb082a2435f95ce9c9f03e74461c590c00`이고 이 스냅샷에 대한 독립 재리뷰는 0/2 완료다. 공유 장부 행·가격 데이터는 미열람·미실행이다.

후속 리뷰에서 두 독립 승인 모두 새 hash와 일치함을 확인했다. 두 exact-hash 승인 파일을 추가했고 실행기의 승인 검증기를 통과시켰다. 데이터와 장부 행을 읽지 않는 경로 preflight/hash-pinned runtime import도 통과했다. 독립 리뷰는 R46 코드를 가격 데이터 없이 검토한 것이며, 장부 요약 열람은 별도로 승인받지 않아 여전히 미실행이다.

## 현재 worktree AST 재확인 — 2026-11-28

이번 지속 작업에서 저장소 코드만 AST로 다시 훑었다. 정확한 `TRADING_DATA_DIR`를 환경에 지정했고, `TRAIN_TRIALS.csv`는 이름 참조 여부만 검사했으며 ledger 파일을 열거나 행을 출력하지 않았다. `open(..., "a")`/`Path.open("a")` 등 실제 append 모드 호출을 후보로 잡고, 호출 위치의 주변 함수에서 대상 ledger 경로와 잠금 범위를 확인했다.

현재도 공용 파일 자체에 `flock`을 적용하지 않은 직접 ledger append 8개가 확인된다.

- `search_equities.py`
- `search_equities_r3.py`
- `search_equities_r4.py`
- `search_equities_r5.py`
- `search_etf_regime_hedge_v1.py`
- `search_volreg_r1_prereg.py`
- `search_volreg_r1_test_freeze.py`
- `volreg_r1_lib.py`

각 파일의 append 호출은 `TRAIN_TRIALS.csv`에 쓰는 경로이며, 해당 쓰기 구간에서 공용 helper 또는 ledger FD `flock`을 확인하지 못했다. 반면 `search_kr_r14_batch.py`의 `a+b` append는 같은 FD에 `flock`을 적용한다. 검색에서 발견된 테스트 픽스처·실험용 결과 CSV·`O_EXCL` lock marker는 ledger append로 오인하지 않도록 제외했다.

따라서 앞서 기록한 “8개 미전환 writer”는 현재 worktree에서도 유지된다. 이는 신규 전략 실험이나 ledger append를 뜻하지 않는다. 8개 writer의 상호 배제와 전역 시도 분모의 reservation/원자 대사가 아직 함께 해결되지 않았으므로 R46 및 공유 ledger에 쓰는 모든 실데이터 실험은 계속 실행 금지다.

## 8개 writer 잠금 이행 및 합성 검증 — 2026-11-28

위 AST 재확인 뒤 확인된 8개 writer를 `ledger_writer_lock.locked_append()`로 전환했다. 공통 helper는 canonical `TRAIN_TRIALS.csv`만 저장소 예외 경로로 허용하고, 합성 writer fixture는 exact `TRADING_DATA_DIR` 하위에서만 허용한다. 모든 경우 `O_NOFOLLOW`, 파일 inode 확인, 정규 파일 확인과 해당 inode의 exclusive `flock`을 적용한다.

- R2–R5 equity writer는 append lock을 잡은 뒤 장부의 기존 `trial_id`를 스트림에서 읽어 계획 ID 중복을 거부한다. R2/R3 기본 split 경로의 `Path.home()` fallback도 제거하고 정확한 환경변수 검증을 요구한다.
- R2 출력 경로와 R3–R5 전달 ledger 경로는 경로를 읽거나 디렉터리를 만들기 전에 `validate_append_target()`으로 검사한다. canonical ledger 외 경로는 정규 `TRADING_DATA_DIR` 하위만 허용한다.
- ETF regime 및 VOLREG prereg/TEST writer는 잠금 안에서 고정 ledger 행 수와 계획된 ID의 중복 여부를 다시 검사한다. ETF `append_rows()`에 `planned_ids`를 전달하도록 수정해 기존 범위 참조 오류를 제거했다.
- R2/R3/R4/R5 테스트 fixture는 기본 시스템 임시 디렉터리 대신 정규 `trading_data/cache/orderblock/` 아래에 생성·정리한다.
- 합성 테스트 결과: lock helper 3/3, R2 split 경로 1/1, R3 18/18, R4 13/13, R5 15/15 — 총 50/50 통과. 이 테스트는 실제 시장 데이터나 공유 장부 행을 읽거나 쓰지 않고, 격리 합성 장부만 사용했다.
- R46 잠금 회귀시험은 공용 helper 수정 뒤 22/22 통과했다. 따라서 이 변경 턴의 두 관련 실행 묶음은 equity/lock 50/50 및 R46 synthetic 22/22로 각각 기록한다. 최초 시스템 Python 3.9 실행은 helper의 `str | None` 타입힌트에서 실패했고 equity tests는 시스템 Python에 pandas가 없어 import 오류였다. 이후 저장소 venv Python으로 재실행했다. 한 번의 50개 equity/lock 재실행은 이전 픽스처가 남긴 `other.csv` 때문에 1개 실패했으며, 이를 SHA 매니페스트 대조 후 제거하고 PID 고유 fixture로 바꾼 뒤 50/50 통과했다.
- 변경된 코드·테스트 15개 파일 Python AST 파싱 통과, 해당 범위 `git diff --check` 통과. 현재 orderblock 소스 AST 검색에서 literal append-mode open은 R14와 RB500 두 곳만 남았다. R14는 ledger FD 자체에 `flock`을 걸고, RB500은 열린 경로가 ledger가 아니라 lock 파일이며 그 lock FD에 `flock`을 건다.

이 결과는 현재 소스의 append 상호배제와 고정 ID 충돌 거부를 보강한 것이다. 모든 장기 실행 프로세스의 부재를 원자적으로 증명한 것, 전체 연구 설정의 누적 분모가 사전등록과 일치하는 것, 경로 검사와 open 사이 TOCTOU 제거를 입증한 것은 아니다. 신규 backtest·데이터 접근·공유 ledger append는 수행하지 않았다. R46 실데이터 실행 전에는 정확한 최신 source hash의 독립 게이트 리뷰 2건과 별도 writer 부재 확인이 여전히 필요하다.

### 테스트 실수로 생성된 단일 파일 정리 매니페스트

- 정확한 경로: `scratchpad/strategy_bt/orderblock_loop/other.csv`
- 생성 주체: 본 작업의 이전 합성 lock 테스트 버전. 테스트 픽스처로 `header\n` 7바이트를 썼음.
- 확인된 크기: 7 bytes. SHA-256: `565f129f4727ecb986814e0278dd2d0b21521159ac19a1292403826302d62462`.
- 정리 조건: 이 정확한 경로의 내용이 UTF-8 `header\n` 및 위 SHA-256과 일치할 때만 제거한다. 다르면 아무것도 지우지 않고 보고한다.
- 정리 완료: 저장소 내부에서 정확한 7바이트 본문·SHA-256 대조 후 해당 단일 파일만 제거했다. 이후 테스트는 PID 고유의 미존재 거부 경로만 검사하며 source tree에 fixture를 쓰지 않는다.

## 공용 장부 잠금 helper와 R46 재검증 — 2026-11-28

- `ledger_writer_lock.py`를 추가했다. helper는 정해진 orderblock ledger의 실제 파일 inode에 `O_NOFOLLOW`와 비대기 `flock`을 적용하고, 경로·심볼릭 링크·inode가 기대와 다르면 거부한다. 성공 시 호출자는 잠금이 유지된 파일 스트림으로만 요약 확인과 append를 해야 한다.
- R46은 데이터 전처리 전부터 ledger inode를 독점 잠그고, 같은 스트림에서 분모를 확인한 뒤 결과를 append하도록 변경했다. R46 실행 간 marker에도 `flock`을 추가했다. 사전등록은 남은 직접 writer가 같은 계약에 이행하기 전까지 실제 가격자료 접근을 금지한다고 기록한다.
- 합성 helper 테스트 3/3, R46 회귀 테스트 22/22 통과. helper 테스트에는 별도 프로세스에서의 nonblocking flock 거부 검증을 추가했다. 두 테스트 명령 모두 `TRADING_DATA_DIR=/Users/user/CODE/Coin_Trade/trading_data` 및 저장소 내 Python 경로를 명시했고, 필요한 임시 파일은 canonical 데이터 루트에서 테스트가 생성·정리했다. AST 파싱도 네 변경 Python 파일에서 통과했다.
- 이 검증은 lock API와 R46 합성 동작만 검사한다. 아직 24개 직접 writer 및 별도 blocking-flock writer 전체를 helper에 이행하지 않았고, 기존 세션의 실제 무 writer 상태도 입증하지 않았다. 따라서 가격 데이터 백테스트·공유 장부 append는 실행하지 않았다.
- 이번 코드 변경으로 `REPORT_R46_EXECUTION_GATE_REVIEW_20261128.md`에 적힌 R46 composite source hash와 독립 리뷰 판정은 현재 스냅샷 승인으로 재사용할 수 없다. 전체 writer 이행·합성 경쟁검사 후 정확한 새 해시로 독립 검토 2건을 다시 받아야 한다.
- R2 공용 writer와 R3/R4/R6/R7/R8을 포함한 16개 기존 직접 append writer를 helper로 전환했다. 앞서 식별한 직접 writer 후보 24개 중 8개 파일은 아직 미이행이며, 별도 blocking-flock writer와 실행 전체/append 간 분모 재확인 경계도 남아 있다. 전체 연구 게이트는 계속 닫혀 있다.
- 이번 연속 작업에서 helper/R2/R3/R4/R6/R7/R8/R46 합성 테스트 73/73을 재실행해 통과했다. 앞서 R9–R18 변경 후 각각 재실행해 통과한 테스트는 추가 137개다. 합산 210개 통과는 개별 fixture·잠금 경로 검증이며 저장소 전체 writer 상호배제나 전략 엣지를 증명하지 않는다.
- 승인된 read-only 프로세스 확인에서는 연구 러너 이름과 `TRAIN_TRIALS.csv`를 연 파일 descriptor가 관측되지 않았다(출력은 `lsof` 헤더만). 이는 확인 시점의 관측일 뿐, 다른 실행 주체나 비협조 writer가 없음을 원자적으로 보증하지 않는다. `ps`·`lsof` 결과를 확인한 뒤에도 전략 데이터·공유 장부 실행은 시작하지 않았다.
- 본문에는 공유 ledger의 행·내용·metadata를 인용하지 않았다. 시장 데이터·워뇨띠 원시 체결·외부 경로는 열지 않았다. 커밋·푸시는 하지 않았다.

## 후속 지속 점검 — 2026-11-28

- 독립 검토자가 앞선 8개 미전환 writer와 R19–R46/보조 writer의 잠금 경로를 각각 나누어 정적 검토했다. 8개 파일에는 `flock`이 없고 `heavy_task`만 일부 호출되며, 분모 검사와 append가 같은 inode lock 안에 있지 않다. R19–R44는 marker 또는 직접 append lock의 namespace·범위가 혼재하고, 공용 helper 사용은 R46에서만 확인됐다.
- 결론은 기존과 동일하다. 코드 전체가 하나의 잠금·reservation 계약을 준수하지 않으므로 공용 장부에 쓰는 새 연구 실행은 보류한다. 기존 R41 보고서의 실행 수치는 같은 날짜의 정적 게이트 감사에서 미실행으로 적힌 기록과 상충한다. 장부를 재열람하지 않았으므로 이 차이는 미해결이며 R41 수치는 독립 대사 완료 전까지 보고서의 주장으로만 취급한다.
- 현재 프로세스/열린 파일 확인은 샌드박스에서 `ps`가 `Operation not permitted`로 거부됐다. 상승 권한 요청의 `lsof` 파일 descriptor 조회도 장부 metadata 접근으로 판정되어 거부됐다. 이를 우회하는 간접 조회는 하지 않는다. 따라서 지금 writer가 없는지 확인되지 않았다.
- 시장별 문서 리뷰는 검증 후보 0/6을 재확인했다. KR에서는 미실행 TR ETF 추세가 데이터·권리 게이트에 막혀 있고, US에서는 RB500 상위 수치가 생존편향 패널의 TRAIN 탐색 결과다. 코인 R39 breadth는 M2 66.08%, EV +9.67bp, PF 1.093으로 선별선 미달이며 R42–R44의 기존 변형도 통과하지 못했다. 이 수치들은 각 보고서의 주장으로 인용했으며 장부·원자료로 다시 대사하지 않았다.
- 코인 후속 가설 중 R48(4h BOS 확정 후 다음 4h 시가 진입, 재방문 대기 없음)이 R47 지정가보다 정보가치가 높다는 독립 검토가 나왔다. R47은 queue/L2 체결 자료 없이는 `unscorable`이다. R48도 아직 계획 초안이며, 고정 코호트 커버리지·시도 분모·writer 계약·독립 검토가 해결되지 않아 사전등록이나 실행으로 승격하지 않는다.
- 사용자가 요구한 절대 경로 규칙은 `CODEX.md`, `CLAUDE.md`, `AGENTS.md`, `docs/STORAGE_RULES.md`에서 확인했다. 이번 지속 점검은 저장소와 데이터 경로 밖을 확인·검색·생성하지 않았고, `TRAIN_TRIALS.csv` 및 시장 데이터 행은 열지 않았다.
