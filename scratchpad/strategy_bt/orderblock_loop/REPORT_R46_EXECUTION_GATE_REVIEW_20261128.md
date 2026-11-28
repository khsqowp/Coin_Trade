# R46 실행 게이트 재검토 — 2026-11-28

## 결론

R46은 합성 검증은 통과했지만 실데이터 TRAIN은 실행하지 않았다. source hash/import 문제와 R46 내부 동시 실행은 보완했으나, 저장소의 모든 기존 ledger writer가 공통 잠금에 참여한다는 보장이 없어 독립 리뷰어 두 명이 현재 스냅샷을 반려했다. 전략 성과는 아직 확인되지 않았다.

## 이번 스냅샷

- 코드·테스트·사전등록: `search_crypto_r46_retest_wick_anchored_stop.py`, `tests/test_search_crypto_r46_retest_wick_anchored_stop.py`, `PREREG_R46_RETEST_WICK_ANCHORED_STOP.md`.
- 25개 입력 소스 composite SHA-256: `e802d7893b680b001d2453ef933c142f35c8b8e39fc57744e780a729a5cb4d19`.
- R46 사전등록 SHA-256: `d336d790c40f439e641ef5f6ff5de722186b7a6b5b7b3b57d29449cd5e506729`.
- 마스터 사전등록 SHA-256: `a8b00d3321a9758c1e696c38e089a93a6a0c83f1819baa6140e291b101c44230`.
- 합성 단위시험: 22/22 통과. 신호·손절·목표·R14 생명주기·미래변조·분모·hash-pinned import·공유 sentinel 및 디렉터리 flock 동작만 검증했다. 시장 데이터 성과를 검증하지 않는다.
- 서로 독립된 두 코드 리뷰가 위 해시를 재계산했다. 두 리뷰 모두 **REJECT — 실행 승인 아님** 판정이다.

## 반려 근거

1. `runs/` directory `flock`은 R46 인스턴스끼리만 상호 배제한다.
2. 공용 sentinel 둘은 이를 확인하는 구형 러너를 막지만, 모든 append 경로가 그 잠금 규약을 따른다는 증거가 없다.
3. 저장소 파이썬 파일에 대한 제한적 문자열 기반 정적 점검은 append 후보 43개를 찾았고, 이 가운데 16개는 공용 sentinel 문자열을 포함하지 않았다. 이는 코드 실행이나 ledger 접근이 아닌 소스 문자열 휴리스틱이며, 실제 writer 전체의 완전한 분류는 아니다.
4. writer 부재 `lsof` 검사는 한 시점의 관측이다. non-cooperating writer가 이후 시작하거나 자동 reaper가 살아 있는 sentinel을 제거하는 상황을 코드만으로 막지 못한다.
5. sentinel 경로를 inode 비교한 뒤 unlink하는 구간과 데이터 경로의 사전검사 후 실제 open 사이에는 같은 사용자 프로세스가 경로를 바꾸는 이론적 경쟁 구간이 남는다.

## 전략 연구 상태에 미치는 영향

- R46는 R14 진입의 wick 기반 stop/고정 0.50R target을 시험하는 단일 TRAIN 진단이다. 독립 전략이나 G 승인 후보가 아니다.
- 두 리뷰어 모두 신호의 다음 봉 시가 진입, 등록된 12bp 왕복비용, adverse-only funding, M2 분모 및 지연 source import 설계는 정적 코드상 등록 규칙과 맞는다고 보았다. 어느 리뷰도 시장자료·장부·cache를 읽거나 성과를 계산하지 않았다.
- R46의 역사 시세 계산·장부 append는 **미실행**이다. 22개 테스트는 모두 합성 입력이다.
- 기존 워뇨띠 공개 체결흐름 연구의 Binance 1h 교차거래소 OOS와 BitMEX 동일거래소 OOS는 이미 각각 비용 후 기대값이 음수로 보고되어 있다. 이를 재튜닝하지 않는다.
- 검토된 KR/US 데이터 게이트 문서 기준으로 검증된 후보는 각각 0개다. KR ETF 사전등록은 미실행이고, US 매크로 오버레이도 실데이터 검증 전 상태다. 이는 성과가 0%라는 뜻이 아니라 유효한 결과가 아직 없다는 뜻이다.

## 다음 선행 작업

1. 모든 ledger append 진입점을 정적으로 완전 분류한다. 파일명 검색 휴리스틱을 완료 판정으로 쓰지 않는다.
2. 공통 writer lock 계약을 정하고, 실행 시작 전부터 ledger 검사·trial append 후 종료까지 모든 활성·재실행 가능 러너가 같은 계약을 지키도록 보강한다. 기존 결과·가설·파라미터는 변경하지 않는다.
3. 두 명의 독립 리뷰어가 정확한 갱신 hash와 writer 목록을 재검토한다. APPROVE 2건 전에는 R46 가격 데이터를 열지 않는다.
4. 동일 시점에 구형 writer를 시작하려는 합성 경쟁 테스트로 상호배제를 확인한 후에만 별도 preflight를 수행한다.
5. KR·US는 원자료 권리, PIT 유니버스, 상장폐지/최종가치, 기업행위 데이터 게이트를 해소하기 전까지 가격 백테스트를 추가하지 않는다.

## 범위 및 저장 경계

이번 변경·테스트·정적 검토는 `/Users/user/CODE/Coin_Trade/`와 `/Users/user/CODE/Coin_Trade/trading_data/`에만 지정했다. 폐기된 데이터 경로는 접근하지 않았고, 서버·주문 API·외부 다운로드·시장 가격 데이터·TRAIN ledger 행은 읽지 않았다. R46 테스트가 만든 임시 디렉터리는 canonical `trading_data/cache/orderblock/` 아래에서 테스트가 생성·정리했다.

## 2026-11-28 writer 잠금 이행 후 상태 보충

R46 전 단계에서 발견된 8개 equity/VOLREG 무잠금 writer를 공용 `ledger_writer_lock.locked_append()`로 전환했다. R2–R5는 잠금 구간에서 기존 deterministic trial ID 중복을 검사하고, ETF/VOLREG는 고정 ledger 행 수와 계획 ID를 잠금 안에서 다시 검증하도록 보완했다. ETF append 함수의 계획 ID 전달 결함도 수정했다.

lock helper 및 KR/US equity writer 회귀시험은 합성 입력으로 50/50 통과했고, 수정된 Python 15개 파일 AST 파싱과 scoped `git diff --check`도 통과했다. 시장 데이터·공유 `TRAIN_TRIALS.csv` 행은 열거나 쓰지 않았다.

이 보강은 현재 확인한 코드의 append 상호배제와 ID 중복 거부를 강화한 것이다. 활성 writer 프로세스가 없다는 사실을 증명한 것은 아니며, 이전 source hash의 리뷰 승인을 승계하지도 않는다. 따라서 R46의 실데이터 실행 게이트는 아직 열리지 않았다. 실행 전에는 writer 부재를 허용된 방식으로 확인하고, 갱신된 정확한 source hash에 대해 독립 리뷰 승인 2건을 다시 받아야 한다.

## 최신 preflight 대기 상태 — 2026-11-28

- 현재 `CODE_FILES` composite SHA-256: `9ea7acf86495f102aa399475a9af03ae996629a39c49aab619632961fecef1c2`. 이 값은 현 R46 코드의 `_code_hash()`로 코드 파일만 읽어 계산했다. 최신 R46 preregistration SHA-256은 `f0096387976862cf6fd7f19e1ffafe2c0de44835cc04d208af6bd0237662ab06`, master `PREREG.md` SHA-256은 `a8b00d3321a9758c1e696c38e089a93a6a0c83f1819baa6140e291b101c44230`이다.
- 이 hash에 대한 독립 review artifact 2개는 아직 준비되지 않아 R46 자체 preflight를 통과하지 못한다. 승인 형식이 필요한 현재 source hash 리뷰를 요청했다.
- read-only `lsof` 관측은 대상 ledger에 `pidinfo`의 `txt` mapping만 표시했고 data/write FD는 나타내지 않았다. `ps`는 `Operation not permitted`로 거부됐다. 따라서 이 관측은 writer FD를 발견하지 못했다는 뜻이지 모든 실행 프로세스 부재 증명은 아니다.
- R46 preflight는 `TRAIN_TRIALS.csv` 요약을 읽어야 한다. 사용자 승인 전 ledger 행을 읽지 않았으므로 count gate 판정은 아직 불가하며, 이 사유로 가격 데이터 열기·백테스트·ledger append는 계속 금지다.

## 합성 중복 ID 게이트 보강 — 2026-11-28

- `_ledger_summary()`가 누락되거나 중복된 `trial_id`를 거부하도록 보강했다. 이 검사는 장부를 실제 읽을 때의 검증 규칙이며, 이번 확인에서는 공유 장부를 열지 않았다.
- 동일 `trial_id`를 두 번 넣은 메모리 내 CSV 픽스처로 거부 동작을 시험했다. R46 합성 단위시험은 23/23 통과했으며, 시장 데이터·공유 장부 행·실험 결과를 검증하지 않는다.
- 현재 26개 `CODE_FILES` composite SHA-256은 `e59b33a5889d8f61ec7de955317c1b8d312ca2a24c846f3c71d30aa7336962d5`다. R46 사전등록 SHA-256은 `f0096387976862cf6fd7f19e1ffafe2c0de44835cc04d208af6bd0237662ab06`, master prereg SHA-256은 `a8b00d3321a9758c1e696c38e089a93a6a0c83f1819baa6140e291b101c44230`다.
- 이전 `9ea7acf...` hash 리뷰는 새 소스 변경 때문에 승계되지 않는다. 새 hash에 대한 독립 리뷰 artifact 2개와 승인, 허용된 writer 부재 확인, 장부 요약 열람 승인 모두 확보 전에는 R46 실데이터 실행을 시작하지 않는다.

## 현재 해시 리뷰 및 FD 관측 — 2026-11-27 19:28 UTC

- 독립 리뷰어 1은 `e59b33a5…6962d5`를 직접 재계산해 일치 확인 후 APPROVE했다. 중복 ID 픽스처와 잠금 중 재검사, 등록 분모 gate를 확인했고 장부·가격·cache 데이터는 읽지 않았다.
- 두 번째 독립 리뷰 결과는 아직 대기다. 요구되는 review artifact 파일은 아직 없으며, 단일 승인은 R46 실행 조건을 충족하지 않는다.
- 대상 ledger에 대한 `lsof -nP -Fpcfn` 최신 관측은 PID 12991, command `pidinfo`, descriptor `txt`만 보였다. 데이터 쓰기 FD는 관측되지 않았으나, 이는 모든 writer 프로세스 부재를 증명하지 않는다. 장부 행은 읽지 않았다.
- 장부 요약 열람에 대한 사용자 승인도 아직 확인되지 않아 row-count/trial-ID 대사와 R46 실행·append는 보류 상태다.

## 리뷰 결함 수정 및 새 실행 스냅샷 — 2026-11-27 19:28 UTC

- 두 번째 리뷰의 반려 사유는 잠금 helper가 R46 모듈 import 때부터 해시·리뷰 게이트보다 먼저 일반 import된다는 점이었다. 이를 고쳐 top-level import를 없앴다. `ledger_writer_lock.py`와 `research_paths.py`를 모두 `CODE_FILES` 및 hash-pinned project module set에 넣고, 두 모듈을 정적 경로 검사·코드 해시·리뷰 승인 확인 뒤 `_load_runtime_dependencies()`에서 불러오도록 변경했다.
- 장부의 `trial_id` 누락 검사에도 별도 synthetic 사례를 추가했다. R46 합성 테스트는 25/25 통과, AST 파싱 2/2 통과, 변경 범위 `git diff --check` 통과다.
- 새 스냅샷은 27개 `CODE_FILES`, composite SHA-256 `4a8a9de6d73239d812c5c0d641df08bb082a2435f95ce9c9f03e74461c590c00`다. 이전 해시에 대한 승인은 이 스냅샷에 적용되지 않는다. 새 해시의 독립 리뷰는 다시 요청했고 현재 0/2다.
- 이 수정은 import 무결성과 합성 동작만 검증한다. 승인 파일 두 개, 새 해시에 대한 독립 승인 2건, 장부 요약 열람 승인, writer 부재 증거가 모두 갖춰지기 전에는 R46 가격 입력/백테스트를 시작하지 않는다.

## 새 스냅샷 리뷰 완료 및 비데이터 preflight — 2026-11-27 19:28 UTC

- 두 독립 리뷰어가 27개 입력의 hash `4a8a9de6d73239d812c5c0d641df08bb082a2435f95ce9c9f03e74461c590c00`를 각각 재계산해 일치 확인 후 모두 APPROVE했다. 범위는 코드·사전등록·테스트 정적 검토로 제한됐다.
- 두 승인 요약을 `REVIEW_R46_CODE_REVIEW_1.md`, `REVIEW_R46_CODE_REVIEW_2.md`에 저장했다. 실행기 `_assert_review_artifacts()`로 파일의 독립성 유형·정확한 hash·승인을 확인했다.
- 정규 경로 사전검사, exact-hash review gate, hash-pinned runtime import가 데이터/장부 행 접근 전에 통과했다. 이는 출처 import 준비 완료만 증명하며 시장자료 성과는 증명하지 않는다.
- 기존 제한은 유지된다. 사용자 승인 없는 장부 행 요약은 읽지 않았고, 가격 데이터·백테스트·append는 미실행이다. 최신 lsof는 write FD를 관측하지 못했지만 writer 부재의 증명은 아니다.

## 최신 재개 점검 — 2026-11-28

- 현재 작업트리의 R46 runner가 선언한 27개 코드 파일을 함수 호출로 해시 계산한 결과는 `3cbb4bfd4d8fdc422347c9803ded39c78e5f40ee9fc35b0c606ce20826dab9b2`다. 저장된 두 `REVIEW_R46_CODE_REVIEW_*.md`는 `4a8a9de6...`에만 승인하므로 현재 해시 승인이 아니다.
- 현재 소스 기준 합성 테스트 `python -B -m unittest discover -s scratchpad/strategy_bt/orderblock_loop/tests -p 'test_search_crypto_r46_retest_wick_anchored_stop.py' -v`: **25/25 통과**. 첫 샌드박스 실행은 데이터 접근 전 임시 디렉터리 생성 권한으로 24통과·1실패였고, 승인된 저장소 내부 실행에서 전부 통과했다. 테스트는 합성 입력만 사용하며 가격 시세·공유 장부를 읽지 않았다.
- 현재 장부 파일의 `lsof` 관측은 `pidinfo`의 `txt` 매핑만 보였고 쓰기 핸들은 관측되지 않았다. 샌드박스 기본 `pgrep`은 프로세스 목록 접근 실패, 권한 승인 후 패턴 검색은 일치 항목을 출력하지 않았다. 이 관측은 전체 저장소의 모든 writer 부재를 증명하지 않는다.
- 데이터 볼륨 여유는 50 GiB로 40 GiB 최소선보다 높다. 이는 실행 승인이 아니다.
- `TRAIN_TRIALS.csv` 행은 이번에도 열지 않았고, R46 가격 입력·실데이터 계산·장부 append도 하지 않았다. 현재 해시에 대한 독립 승인 2건과 저장소 규칙상 필요한 장부 요약 접근 승인이 없으므로 R46은 실험 실행 게이트에서 계속 차단된다.

## 저장 경로 방어 회귀검사 — 2026-11-28

- `TRADING_DATA_DIR=/Users/user/CODE/Coin_Trade/trading_data`를 명시해 `python -B -m unittest discover -s scratchpad/strategy_bt/orderblock_loop/tests -p 'test_research_paths.py' -v` 실행: **8/8 통과**.
- 검사 대상은 저장소 데이터 루트 정확 일치, 환경변수 누락·다른 경로 거부, 저장소/데이터 루트 밖 경로 거부, 심볼릭 링크 거부, 독점 파일 생성 경계다. 임시 픽스처는 승인된 `trading_data` 하위에서 생성·정리했다.
- 이는 경로 가드의 합성 회귀검사다. R46 시장 데이터 실행, 공유 장부 요약 승인, 정확한 현재 코드 해시의 리뷰 승인이나 writer 부재를 뜻하지 않는다. 가격 데이터와 장부 행은 읽지 않았다.

## 현재 해시 독립 레드팀 판정 — 2026-11-28

- 서로 분리된 두 검토자가 R46의 선언된 27개 입력을 읽기 전용으로 재해시해 현재 composite SHA-256 `3cbb4bfd4d8fdc422347c9803ded39c78e5f40ee9fc35b0c606ce20826dab9b2`를 일치 확인했다. 두 검토 모두 **REJECT**다. 기존 APPROVE 문서의 대상 해시는 `4a8a9de6...`라 현재 소스에 적용되지 않는다.
- 공통 blocker: `lsof` 기반 순간 writer 확인과 advisory lock 획득 사이 경쟁 가능성이 있고, 기존 직접 append 또는 다른 락 계약을 쓰는 러너는 공용 상호배제를 보장하지 않는다. 현재 테스트는 이 writer 경쟁을 재현하지 않는다.
- 추가 테스트 공백: R46 비용 12bp·펀딩 회계 경계/금액의 종단 사례, 현재 해시 승인 성공경로, 파일경로 검사와 실제 open 간 교체 경쟁이 충분히 검증되지 않았다. 이는 리뷰상 미검증 항목이지 확인된 수익 계산 오류는 아니다.
- 정적 코드 검토는 다음 시가 진입, 확인봉 기반 손절, 동봉 stop 우선, 경로 가드 등의 설계가 대체로 사전등록과 맞는다고 보았지만, 위 차단 때문에 R46 실데이터 실행 승인은 불가하다. 리뷰어들은 공유 장부 행·시장가격·캐시를 읽거나 테스트/러너를 실행하지 않았다.

### 공유 장부 작성기 정적 인벤토리 — 2026-11-28

- 별도 검토자 3명이 각자 담당한 코인, 국장·미장, 워뇨띠·보조도구 범위에서 실제 CSV append 지점을 소스만으로 조사했다. 조사 범위에서 공용 잠금 체계를 전혀 쓰지 않는 작성기는 발견되지 않았다. 이는 현재 활성 프로세스가 없음을 증명하지 않는다.
- 작성기 사이 잠금 계약은 일관되지 않는다. 일부는 공통 helper와 blocking sidecar 잠금을 쓰고, 일부는 별도 sidecar와 공통 잠금을 서로 다른 순서로 잡으며, 일부는 직접 `flock`을 수행한다. 몇몇 코인 러너는 잠금 획득 전 ledger의 기존 행·중복·분모를 읽는다. 따라서 경합 시 사전검사가 오래된 상태일 수 있고, blocking 구간에서 대기하거나 두 잠금 순서 사이 교착할 가능성도 소스상 배제되지 않는다.
- R46은 실행 후 append 구간뿐 아니라 실행 전 순간 writer 검사와 자체 잠금에 의존한다. 정적 목록만으로 비협조 writer의 부재나 검사-잠금 사이 경쟁을 배제하지 못한다. 두 독립 리뷰의 현재 해시 `3cbb4bfd...` 반려는 유효하며, 어떤 실데이터 실행도 허용하지 않는다.
- 후속 수정은 모든 활성 writer의 잠금 획득 순서와 ledger read/check/append를 단일 비차단 계약으로 원자화하고, 이행 대상 전체 인벤토리 및 동시 실행 테스트를 갖추는 별도 변경으로 설계해야 한다. 기존 runner를 광범위하게 일괄 수정하거나 공유 ledger를 읽어가며 진단하는 작업은 이번 점검에서 하지 않았다.
- 조사자는 `TRAIN_TRIALS.csv` 행, 시세, 캐시를 열거나 실험을 실행하지 않았다. 이 절은 정적 소스 조사이며 현재 프로세스 상태 확인으로 해석하면 안 된다.

## 공용 장부 잠금 순서 보강 — 2026-11-28

- R46에서 `open_locked_append()`가 공용 안정 잠금을 획득한 뒤 `_assert_no_ledger_writer()`를 실행하도록 순서를 바꿨다. 공용 helper를 따르는 다른 프로세스가 writer scan과 장부 요약 사이에 새로 진입하는 경쟁 구간을 줄이기 위한 변경이다. 잠금은 R46의 요약 확인과 append가 끝날 때까지 열린다.
- `test_ledger_writer_lock.py`에 R46 잠금 → writer scan → ledger summary 순서를 AST로 확인하는 회귀검사를 추가했다. 해당 검사, 기존 crypto entrypoint 잠금 순서 검사, R46 경로 사전검사 등 지정한 3개 테스트가 통과했다.
- 첫 샌드박스 실행은 정식 `trading_data/cache/orderblock/...` 하위 합성 임시 디렉터리 생성이 `Operation not permitted`로 거부돼 실패했다. 이후 승인된 읽기·쓰기 경로 실행으로 재검증해 `test_ledger_writer_lock.py` 13/13, `test_search_crypto_r46_retest_wick_anchored_stop.py` 25/25가 통과했다. 테스트는 합성 잠금·가격 픽스처만 다루며 공유 ledger 행·실제 가격 데이터 성과를 확인하지 않는다. 금지된 경로로 우회하지 않았다.
- 이번 검증 명령에 전역 `git diff --check`를 포함해 기존 사용자 변경 장부의 diff 한 행이 터미널 출력에 노출됐다. 장부를 새로 읽거나 수정한 것은 아니지만, 승인 없는 기존 행 노출은 절차 위반이다. 해당 내용을 재인용하거나 장부를 다시 조회하지 않는다.
- 잠금 순서 변경으로 기존 리뷰 해시는 무효다. 현 R46 composite SHA-256은 `7f76e021a3f25761605cfd3d99f2e2254ca45ab5e18b0a3261722caa4879b5d9`이며, 한 독립 reviewer가 이를 재계산해 일치 확인 후 REJECT했다. 다른 reviewer는 저장소 접근 실패로 hash·코드 검토를 완료하지 못했다. 따라서 현재 해시에 대한 독립 승인 2건은 없다.
- 저장소 밖 프로세스 조회가 허용된 read-only 명령에서 연구 runner 이름과 ledger open-file holder가 출력되지 않았다. 이는 그 시점의 관측일 뿐 writer가 시작하지 않을 보장은 아니며, reviewer 쪽에서는 process 목록 권한이 거부됐다. 공유 장부 요약 승인도 미확인이다. 실데이터 실행·장부 append는 계속 금지한다.

## 교차 프로세스 writer 경쟁 테스트 보강 — 2026-11-28

- 잠금 제거 시도는 자동 변경 검토에서 interprocess writer 격리를 약화한다는 이유로 거부되어 적용하지 않았다. 기존 디렉터리·sentinel·공용 안정 writer 잠금은 그대로 보존한다.
- R46 해시 대상 합성 테스트에 두 프로세스 경쟁 사례를 추가했다. 부모 프로세스가 공용 helper로 synthetic ledger를 잠근 동안 자식 프로세스가 기존 `open_locked_append_fd()` 경로를 사용해 같은 파일에 append하려 하면 잠금 획득에 실패하고 synthetic file 내용도 그대로인지 확인한다.
- 실제 실행 결과: 단독 경쟁 테스트 통과, R46 합성 테스트 **26/26 통과**, 공용 writer lock 테스트 **13/13 통과**. 모두 합성 입력이며 실제 ledger 행·시장 가격·전략 성과를 읽거나 검증하지 않는다.
- 새 R46 composite SHA-256은 `d902efabe7d666fb9b2ddbc18458ac815e00bcbfd1925aa116a7a2d6b031887b`다. 이전 `7f76e021…`에 대한 검토는 이 새 hash에 적용되지 않는다. 새 hash 독립 리뷰 2건, 공유 장부 요약 열람 승인, 즉시 실행 직전 writer 재검증이 아직 필요하므로 R46 실데이터 실행은 계속 금지한다.
