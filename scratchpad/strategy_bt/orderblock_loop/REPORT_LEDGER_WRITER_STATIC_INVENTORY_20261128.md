# 장부 writer 정적 인벤토리 — 실행 전 게이트

확인일: 2026-11-28 (Asia/Seoul)
범위: `scratchpad/strategy_bt/orderblock_loop/**/*.py`의 현재 소스와 잠금 회귀 테스트. `TRAIN_TRIALS.csv` 행은 읽거나 검색하지 않았고, writer·백테스트를 실행하지 않았다.

## 결론

현재 장부 writer들은 공통 flock 파일 inode, append helper, 또는 일부 전용 writer 경로를 사용한다. 다만 `test_ledger_writer_lock.py`는 28개 수동 등록 writer만 대상으로 하고, 새로 추가된 writer를 자동 발견해 그 잠금 경로를 검증하지 않는다. 따라서 이 테스트만으로 모든 실행 가능 writer가 잠금 계약을 지킨다고 증명할 수 없다. 이는 소스 감사 범위의 결함이며, writer가 실제로 잠금 없이 장부를 쓰고 있다는 증거는 아니다.

## 확인된 구현 유형

1. **공용 append helper:** `ledger_writer_lock.py`는 정규 저장소 내 canonical 장부에 대해 `O_NOFOLLOW`, 절대 경로 검사, 같은 파일 inode의 `fcntl.flock(LOCK_EX)`, inode 재확인, regular-file 검사를 수행한다. `locked_append()`는 flush와 `fsync()`도 수행한다. R46의 현재 `_append_record()`는 실행 흐름에서 잠금된 stream을 받아 쓰며, `run()`은 ledger append 전에 `open_locked_append(..., nonblocking=True)`로 해당 stream을 연다.
2. **고정 목록의 legacy runner:** `tests/test_ledger_writer_lock.py`의 `LEGACY_CRYPTO_APPENDERS`는 21개 파일에 `open_locked_append_fd` 사용을 요구하고, `LEGACY_SAME_FD_LOCK_APPENDERS`는 7개 파일에서 `O_APPEND` FD와 동일 FD에 대한 `flock`을 AST로 확인한다. 두 목록은 수동 관리된다.
3. **별도 same-file flock 경로:** 현재 `search_kr_r14_batch.py::append_ledger()`는 장부 파일을 `a+b`로 열고 그 FD에 flock을 건다. `search_wonyotti_flow_bitmex_2018_2019_v1.py::append_ledger()`는 `r+b`로 연 같은 장부 FD를 잠근 뒤 기존 내용을 검증하고 갱신한다. 두 경로는 정규 장부 inode에 대한 협력 잠금이지만, 앞의 두 수동 목록에는 포함되지 않는다.
4. **helper를 통한 raw append:** R39의 `_append()`는 `_durable_append()`로 위임하며, 후자는 `O_APPEND` FD에 비차단 flock을 걸고 기록한다. R40–R44 및 기존 RB500 crypto writer의 same-FD 잠금은 두 번째 수동 목록에서 확인 대상으로 관리한다.
5. **비장부 산출물 혼입:** 하위 `EXPLORE*` 스크립트에도 `TRAIN_TRIALS.csv` 문자열 및 CSV 저장 함수가 일부 있다. 검색 일치만으로 장부 writer라고 판정할 수는 없으며, 각 출력 대상 경로를 소스에서 별도로 대조해야 한다.

## 감사 한계와 실패 방지 조치

- 회귀 테스트는 등록된 28개 legacy 파일의 일부 잠금 패턴을 확인하지만, 전체 프로덕션 소스에서 장부 경로에 쓰는 함수를 발견하는 자동 인벤토리 검사가 없다. 공용 helper를 호출하는 신규 러너, 다른 시장 writer, helper indirection은 그 수동 목록의 완전성으로 보증되지 않는다.
- 실제 동시 writer 부재는 이번 조사에서 확인하지 않았다. `lsof`가 빈 결과를 내더라도 순간 관측만 입증할 뿐이다. 실험 실행 전에는 모든 writer가 동일 canonical 장부 inode의 flock에 참여하는지, 실행 직전 writer 부재가 확인되는지, 이후 경쟁·경로 교체를 막는지 각각 증명해야 한다.
- 이번 확인 시각의 `lsof -nP -- <canonical TRAIN_TRIALS.csv>`는 출력 없이 종료코드 1을 반환했다(해당 경로의 열린 FD 일치 없음). 프로세스 목록 조회는 `ps`의 `operation not permitted`로 실패했다. 따라서 그 순간 경로를 연 FD가 없었다는 관측만 남기며, 모든 runner 부재나 연구 프로세스 전체의 종료를 확인했다고 주장하지 않는다.
- 가장 구체적인 후속 구현은 프로덕션 Python 파일을 자동 순회해 장부 경로에 연결된 모든 write/append 경로를 식별하고, helper 호출·같은 FD flock·제외 사유를 명시적으로 대조하는 정적 회귀 테스트다. 테스트는 추가 후 실행·독립 코드리뷰가 필요하다. 그 전에는 기존 경로의 미완전성을 이유로 R46 실행을 허용하지 않는다.
- 이 보고서는 잠금 구조를 설명할 뿐, 장부의 현재 행 수·시도 분모·R46 사전등록 일치를 입증하지 않는다. 장부 행 열람 및 실데이터 실행은 미실행 상태다.

## 영향받지 않은 연구 게이트

- R46을 포함한 코인 오더블록 후보는 계속 0/2, 한국주식 0/2, 미국주식 0/2다.
- Binance 고정 Spot BASEBTC 코호트의 공식 HEAD 조회는 DNS 해석에서 실패해 `unverified`다. Kraken 전체 archive는 저장공간 여유 규칙과 이용권 미확인 때문에 내려받지 않았다.
- 한국 무료 일별 가격 API의 상폐·과거 완전성 및 변경금지 라이선스 해석은 미해결이다. 미국 전체 PIT/상폐 시계열 자료도 확인된 무상·허용 경로가 없다.
