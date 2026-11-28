# R43 실행 전 정적 게이트 보완 — 2026-11-27

## 범위와 판정

이 기록은 R43 코드 안전성과 합성 테스트만 다룬다. 오더블록 결과, 시장데이터 품질, 전략 성과, 후보 승인에 관한 증거가 아니다. **R43 실데이터 실행과 ledger 기록은 하지 않았다.**

## 고친 항목

1. `search_crypto_r43_ob_opposing_zone_barrier.py`의 `_ledger_rows()`가 장부 전체를 `list(reader)`로 보관하던 구현을 `_ledger_summary()`로 바꿨다. CSV schema 확인 뒤 한 행씩 읽고 행 수와 R43 중복 여부만 반환한다. 현재 작업에서 실제 `TRAIN_TRIALS.csv`는 열지 않았다.
2. 실행기가 로컬 의존성 import를 시작하기 전 `sys.dont_write_bytecode`를 설정하게 했다. 테스트 모듈은 import 시점에 로컬 의존성을 먼저 불러오므로, 테스트 실행 명령에도 `python -B`와 `PYTHONDONTWRITEBYTECODE=1`을 고정했다.
3. `REVIEW_R43_CODE_REVIEW.md` 승인 artifact 검증을 추가했다. 파일이 저장소 내부의 일반 파일인지, `reviewer_type: independent`, `decision: APPROVE`, `reviewed_source_sha256`가 현재 composite source hash와 일치하는지 확인한다. 파일 누락·HOLD·hash 불일치 시 dependency import와 데이터 접근 전에 중단한다.
4. ledger append는 실제 쓰기 시도 여부를 예외에 담아 호출부에 전달한다. 확정된 사전 쓰기 거부와 쓰기 시도 뒤 불확실한 실패는 trial ID·결과·input fingerprint·code hash를 저장소 내부 exclusive/no-follow recovery JSON에 각각 `append_rejected_before_write` 또는 `append_outcome_uncertain`으로 남긴다. 불확실한 경우 ledger append를 재시도하지 않는다.
5. 합성 테스트에 streaming ledger summary, review artifact exact-hash 일치, 두 append 실패 상태의 recovery 기록 및 재시도 금지를 추가했다.

## 검증

- 성공 명령은 저장소 내 기존 `scratchpad/bb_stoch_stc/.venv/bin/python`을 사용했다. `TRADING_DATA_DIR=/Users/user/CODE/Coin_Trade/trading_data`, `PYTHONDONTWRITEBYTECODE=1`, `PYTHONPATH=/Users/user/CODE/Coin_Trade/scratchpad/strategy_bt/orderblock_loop`, `-B`를 지정했다.
- `tests/test_search_crypto_r43_ob_opposing_zone_barrier.py`: **20/20 통과**.
- 실행 과정에서 합성 ledger와 recovery JSON만 `trading_data/cache/` 아래 임시 폴더에 만들었다가 테스트 cleanup으로 제거했다. 실제 장부·가격 자료를 읽거나 변경하지 않았다.
- 시스템 기본 `python3`로 한 번 실행했을 때 `pandas`가 없어 import 단계에서 실패했다. 테스트는 실행되지 않았다. 이어서 저장소 안에 이미 있던 venv로 재실행해 위 20/20 결과를 얻었다. 패키지 설치나 네트워크 호출은 하지 않았다.
- 첫 interrupt-recovery fixture 실행은 mock이 실제 `os.write` 호출 대신 함수 객체를 반환해 테스트 오류가 났다. mock을 호출형 side effect로 수정한 뒤 같은 시나리오를 재실행해 통과했다. 해당 실패에서는 실제 장부에 쓰지 않았다.
- R43 composite source hash: `973e786b825ddd0c310de876a35733f5e072af9645b47b351443a92c1ddbd987`.
- 독립 리뷰는 환경변수 hash만으로 독립 검토를 증명하지 못하는 문제, 테스트 import의 bytecode 위험, append 거부 시 결과 기록 유실 가능성, close 오류의 append 상태 오분류, ledger descriptor cleanup 오류, `KeyboardInterrupt` 처리 누락을 차례로 지적했다. 해당 지적을 보완했고 interrupt 복구 테스트를 포함해 20/20 통과했다. 독립 리뷰어는 25개 파일 composite hash `973e786b825ddd0c310de876a35733f5e072af9645b47b351443a92c1ddbd987`를 재계산해 일치시켰고, 승인 artifact를 `APPROVE`로 기록했다. 실행기의 실제 hash gate도 같은 artifact와 hash를 통과했다. 리뷰어는 테스트를 재실행하지 않았으므로 20/20은 이 작업자의 실행 결과다.

## 남은 실행 전 조건

- 승인된 독립 review artifact가 현재 composite hash와 일치한다. 실행기 hash gate 통과를 확인했다.
- 고정 cutoff/universe/split/data-integrity 조건을 실행 전에 확인해야 한다.
- R43 사전등록은 장부 행 수·중복·writer를 대사하도록 요구한다. 이번 작업은 장부를 열지 않았다. 이 조건의 권한과 실행 시점은 별도로 충족되어야 한다.
- R43 append safety 개선은 장부 접근을 승인하지 않는다. 장부 행 대사와 trial registration은 수행하지 않았다.
- 실데이터 실행에는 장부 행 수·중복·writer 대사가 여전히 필요하다. 현재 작업은 그 행을 열지 않았다.
- 저장소 내부 주식 파일의 이용권, PIT/상폐 완전성도 이번 코드 개선으로 해결되지 않았다.

## 현재 후보 판정

R43는 R14 종속 단일 TRAIN 필터이고, 실행하지 않았으며 G 통과가 아니다. 시장별 검증 후보 수는 코인 0/2, 한국 0/2, 미국 0/2로 유지한다.
