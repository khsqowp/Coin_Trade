# 공용 연구 장부 기록기 잠금 감사 — 2026-11-28

## 결론

연구 실행 코드에서 실제 공유 장부를 기록하는 경로를 다시 정적 감사했다. 19개 코인 실행기의 raw append와 미국 주식 실행기 2개의 별도 lockfile-only append를 실제 장부 inode 잠금으로 전환했다. 저장소 안 Python 파일 92개를 AST로 분석했고, 남은 raw append 7개(R39–R44 및 `search_crypto_rb500.py`)는 append FD 자체를 `flock`으로 잠근다. 이미 실행 중인 구버전 프로세스가 없다는 증거는 별도로 시점 한정 점검했다.

## 적용 범위

- `ledger_writer_lock.py`에 `open_locked_append_fd()`를 추가했다. 기존 텍스트 스트림 잠금 함수를 사용하고, 같은 열린 파일 설명자의 중복 FD를 반환한다. 호출자는 기존 raw FD `write`/`fsync`/오류 처리/`close` 동작을 유지하며, FD가 닫힐 때까지 inode 잠금도 유지된다.
- 직접 append를 하던 19개 실행기 R19, R21–R38을 helper로 전환했다.
- `search_rb500_us.py`와 `search_rb1000_us.py`도 실제 장부 FD에 helper 잠금을 적용했다. 별도 `.cointrade_train_trials.lock`은 기존 프로세스 간 직렬화를 위해 유지했다.
- `tests/test_ledger_writer_lock.py`가 위 21개 실행기에서 helper 사용과 raw append 부재를 정적으로 검사하고, 기존 7개 실행기에서 raw append FD 자체를 잠그는지도 검사한다. 중복 FD가 실제로 같은 inode 잠금을 유지하는 동작도 합성 파일로 시험한다.

## 현재 정적 감사 결과

- 분석 대상: `scratchpad/strategy_bt/orderblock_loop/*.py`, 92개 파일 모두 AST 파싱 성공.
- 공용 `ledger_writer_lock` helper를 호출하는 파일: 47개.
- raw `os.open(...O_APPEND)` 7개는 R39–R44 및 `search_crypto_rb500.py`에 있으며, 각 파일은 기록 전에 같은 FD에 `flock(LOCK_EX)`를 적용한다.
- 21개 이전 direct writer의 raw append는 0개이며, 모두 helper로 전환됐다.
- `open(..., "a+")` 정적 일치 2개는 미국 러너의 별도 lockfile 열기다. `ledger_writer_lock.py`의 `os.fdopen(..., "a+")`는 inode 잠금이 이미 획득된 장부 FD다.
- 이 분석은 현재 Python 소스 안의 주요 append 패턴을 대상으로 한다. 다른 언어, 외부 프로세스, 과거에 이미 시작된 프로세스는 이 정적 감사만으로 배제하지 않는다.

## 검증

실행 명령:

```sh
TRADING_DATA_DIR=/Users/user/CODE/Coin_Trade/trading_data PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/Users/user/CODE/Coin_Trade/scratchpad/strategy_bt/orderblock_loop /Users/user/CODE/Coin_Trade/trading_data/cache/orderblock/venv/bin/python -B -m unittest discover -s /Users/user/CODE/Coin_Trade/scratchpad/strategy_bt/orderblock_loop/tests -p 'test_ledger_writer_lock.py' -v
```

결과: **6/6 통과**. 합성 잠금 획득·경합 차단·파일 무변경·정규 장부 경로 검증, 21개 전환 writer의 정적 검사, 기존 7개 writer의 same-FD `flock` 검사다. 추가로 92개 Python 파일의 AST 구문 분석에서 오류 0건, raw append 7건은 위 7개 same-FD 잠금 writer로만 한정됨을 확인했다. 샌드박스는 지정 데이터 루트 안의 테스트 픽스처 생성을 첫 시도에서 차단해 승인 경로로 같은 테스트를 재실행했다. 중간 blocking-lock 수정 직후 10개 파일에서 들여쓰기 오류를 발견했고, 이를 바로잡은 뒤 위 검증을 다시 수행했다.

이번 감사는 실제 `TRAIN_TRIALS.csv`의 행을 열거나 쓰지 않았고, 시장 데이터를 읽지 않았으며, 백테스트·수집·서버 작업도 실행하지 않았다. 잠금 추가만으로 라운드별 분모 선예약이나 중단된 trial 복구가 완성되는 것은 아니다. 다음 실행 전에는 기존 writer 프로세스가 없는지 확인하고, 누적 분모·trial identity·중복 재개 규칙을 별도로 검증해야 한다.

## 저장 경로 규칙 확인

2026-11-28 단일 저장 경로 규칙이 `AGENTS.md`, `CLAUDE.md`, `CODEX.md`, `docs/STORAGE_RULES.md` 각 파일의 상단에 이미 기록되어 있음을 확인했다. 모든 거래 연구 파일은 `/Users/user/CODE/Coin_Trade/` 안에, 데이터·캐시·로그·임시파일은 `/Users/user/CODE/Coin_Trade/trading_data/` 안에 둔다. 관련 실행은 정확한 `TRADING_DATA_DIR`를 부모와 자식 프로세스에 전달한다. 폐기 경로의 존재 확인이나 작성자 추적은 하지 않는다. 이 경계의 밖에서 발생한 파일은 이 작업에서 확인·검색·열기·이동·삭제하지 않았다.

## 후속 보강 — 경로 교체 경쟁 잠금

추가 테스트에서 공유 장부 파일 inode 잠금만으로는 장부 경로가 교체된 뒤 새 writer가 새 inode를 잠글 수 있다는 경합을 확인했다. 이에 `ledger_writer_lock.py`는 저장소 데이터 루트 아래의 고정 sidecar `.train_trials.writer.lock`에 프로세스 수명 동안 잠금을 보유하고, 그 다음 장부 inode 잠금을 획득하도록 보강했다. 일곱 raw append 지점(R39–R44 및 `search_crypto_rb500.py`)도 같은 sidecar를 먼저 획득하도록 연결했다. lock 경로는 `O_NOFOLLOW`, regular-file 및 inode 일치 검사를 수행하고, 이미 열린 lock inode가 경로에서 교체된 사실을 발견하면 쓰기를 거부한다. 파일은 프로세스 간 안정적인 잠금 namespace이므로 삭제·교체하면 안 된다.

초기 재검증은 `test_ledger_writer_lock.py` **8/8 통과**였다(저장소 venv, canonical data root, 합성 파일만). 후속으로 sidecar 순서와 R39/R40 denominator 검증을 검사하도록 테스트를 늘려 현재 **10/10 통과**한다. R39 합성 테스트는 **16/16**, R40은 **23/23** 통과했다. 세 실행 묶음 총 **49/49**다. 추가로 orderblock_loop 하위 Python **191개 AST 파싱 오류 0건**을 확인했다. 테스트가 사용하는 영속 sidecar는 정규 `trading_data/cache/orderblock/` 아래에 있으며 제거하지 않는다. 첫 샌드박스 실행은 해당 canonical 데이터 폴더의 테스트 fixture 생성 권한에서 막혔고, 승인된 재실행에서 통과했다. 중간에 writer 정적 테스트 2개는 R39/R40 구현이 raw-FD flock에서 locked stream으로 바뀐 뒤 오래된 테스트 기대 때문에 실패했다. 테스트 분류를 고친 후 10/10 통과했다.

정확한 R46 composite code hash `3cbb4bfd4d8fdc422347c9803ded39c78e5f40ee9fc35b0c606ce20826dab9b2`에 대한 새 독립 리뷰 1건은 해시 일치와 신호·체결·비용·펀딩·M2 구현을 확인했으나 전체 writer 경로에 조건부 판정을 남겼다. 두 번째 새 hash-pinned 리뷰도 같은 해시를 확인하고 전체 writer/실행 승인 게이트가 미해결이라 `REJECT`했다. 그 뒤 추가된 코드 변경으로 R39/R40은 denominator/schema/round-ID 검증을 sidecar 및 ledger inode 잠금을 보유한 상태에서 수행한다. `search_kr_r14_batch`와 Wonyotti append 경로도 ledger 열기 전에 같은 sidecar를 비대기 획득하며, 각각 기존 ledger flock 아래 행 수를 재검증한다. 새 구현 합성 시험은 통과했지만 해당 변경 뒤 독립 리뷰는 다시 받지 않았다. 그러므로 R46 실데이터 실행 승인은 여전히 0건이다.

이 변경은 해당 helper 및 연결된 writer들이 sidecar 프로토콜을 따르는 경우의 상호배제를 보강한다. 이미 실행 중인 구버전·비협력 프로세스, 외부 프로그램, 다른 경로로 직접 쓰는 writer를 없애거나 차단했다는 뜻은 아니다. sidecar 잠금은 배치 writer가 처음 append한 뒤 프로세스 종료까지 유지되므로 writer 프로세스 간에는 직렬화되며, 계산 자체의 병렬 실행은 별도 코드가 append에 도달하기 전까지 가능하다.

## 남은 게이트

1. 2026-11-28 읽기 전용 `ps` 검색과 해당 저장소 안 장부 경로의 `lsof` 확인에서는 연구 writer나 열린 장부 FD가 출력되지 않았다. 이는 그 시각의 관측일 뿐, 이미 끝난 프로세스·다른 프로세스 이름·이후 시작하는 writer까지 배제하지 않는다.
2. 알려진 R39/R40 분모 경합은 같은 locked stream에서 schema·행 수·round 중복을 검증한 뒤 append하도록 수정했다. KR batch와 Wonyotti의 same-ledger flock 경로도 공용 sidecar를 먼저 획득하게 했다. 이 추가 변경 후 독립 코드 리뷰를 다시 받지 않았다.
3. 한 위임 리뷰에서 금지된 광범위 검색이 실수로 공유 장부 행을 출력했다는 보고가 있었다. 리뷰어는 그 출력을 근거로 사용하지 않았고 이 보고서에 행 내용도 옮기지 않았다. 본 작성자는 공유 장부를 열거나 검색하지 않았다. 해당 출력은 이 감사의 증거로 사용하지 않으며 이후 장부 행 접근은 별도 명시 승인 전까지 금지한다.
4. 공유 장부를 여는 승인 범위를 확인한 뒤에만 현재 분모와 과거 trial identity를 대사한다. 이 감사에서는 장부 행을 읽지 않았다.
5. writer 경로 전체의 자동 발견·실패 행/보조 경로 대조를 마무리하고, 최신 변경을 독립 재검토받는다. 현재 최신 검사 범위는 핵심 알려진 경로이며 전체 writer graph 완결은 확인 안 됨이다.
6. R48 등 새 코인 가설은 기존 preregistration과 구조적 중복을 검토하고, 새 trial denominator를 사전 고정한 다음에만 실행한다.
7. 국장·미장은 기존 데이터권리·PIT·상장폐지·행동정보 게이트가 열리기 전까지 전략 수익 후보로 간주하지 않는다.
