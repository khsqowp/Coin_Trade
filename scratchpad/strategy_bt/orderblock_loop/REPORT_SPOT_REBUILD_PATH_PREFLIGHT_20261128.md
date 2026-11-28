# Binance Spot 재구성기 경로 사전검사 — 2026-11-28

## 결론

Spot 체결→UTC 1분봉 재구성기를 실데이터 없이 경로 안전성만 보완했다. 저장소 내부 격리 테스트 6개가 통과했지만, 데이터 게이트와 전략 검증은 열리지 않았으며 수익 전략 후보 수는 코인 0/2, 국장 0/2, 미장 0/2다.

## 범위와 변경

- 수정 파일: `rebuild_spot_utc_from_trades.py`, `test_rebuild_spot_utc_from_trades.py`.
- 독립 검토에서 고정 출력 부모 디렉터리가 없으면 `mkdir(exist_ok=False)` 단계가 실패한다는 결함을 확인했다. `prepare_output_directory()`를 추가해 부모 경로를 데이터 루트 내부로 검증한 뒤 생성하고 재검증하며, run-id 하위 경로도 생성 전에 검증한다.
- 검토자는 수정 후 해당 두 파일에서 새로 확인한 경로 결함은 없다고 판단했다. `research_paths.py` 구현은 검토 범위에 없었으므로 실제 helper의 symlink/race 방어 수준은 이 검토로 입증되지 않았다.
- 테스트는 실제 파일시스템 경로 helper를 mock 처리한 합성 경로 테스트다. 따라서 이 테스트는 호출 순서와 거부 동작만 확인하며 helper 자체의 containment 구현을 증명하지 않는다.

## 검증 기록

- 첫 격리 실행에서 6개 중 5개 통과, 1개 실패했다. 실패는 안전한 부모 `mkdir(parents=True, exist_ok=True)` 호출도 금지하는 기존 테스트 기대값 때문이었다. 테스트 기대값을 부모 생성 허용·탈출 run-id 디렉터리 생성 금지로 고친 뒤 같은 6개 케이스를 다시 실행했다.
- 재실행 명령은 `TRADING_DATA_DIR`, `TMPDIR`, `HOME`, `XDG_CACHE_HOME`를 모두 저장소의 `trading_data/cache/orderblock/.pytest_tmp/` 아래로 고정했고, `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1`, `PYTHONDONTWRITEBYTECODE=1`, `-p no:cacheprovider`를 적용했다. 결과: **6 passed, 8 deselected in 0.12s**. pytest 플러그인 자동 로드는 비활성화된 출력이었다.
- 같은 테스트 파일의 더 이른 4개 케이스 실행에서는 `anyio`와 `langsmith`가 자동 로드됐고 `HOME`/`XDG_CACHE_HOME` 고정 여부를 확인하지 못했다. 외부 경로의 생성·미생성 여부는 확인하지 않았으며, 보고 가능한 결론은 **실행 환경에서 외부 plugin 경로 봉쇄를 확인하지 못함**이다. 외부 위치는 조회하지 않았다.
- 격리 테스트 경로는 저장소 내부로 확인 후 만들었으며, 테스트 후 비어 있는 전용 임시 디렉터리만 제거했다.
- 변환기 본 실행, 가격 데이터 읽기, 공유 장부 읽기·쓰기, 네트워크/API/다운로드, 전략 백테스트는 수행하지 않았다. `TRAIN_TRIALS.csv`의 행이나 집계도 읽지 않았다.

## 연구 상태와 다음 단계

- Binance Vision의 현행 공식 저장소 약관은 자료를 무료로 제공하고, CC BY-NC-SA 4.0 조건 아래 **개인 비상업·비생산 연구를 위한 알고리즘 과거 백테스트**를 허용 사용으로 명시한다. 따라서 Binance Vision 자료의 개인 로컬 백테스트 권리 근거는 확인됐다. [Vision Dataset Terms](https://github.com/binance/binance-public-data/blob/master/TERMS_AND_CONDITIONS.md#4-scope-of-non-commercial-use-and-express-prohibitions)
- 저장소 이슈의 Binance public-data 기여자 답변은 개인 trader가 본인 용도의 비공개 연구를 하는 경우를 해당 허용 범위에 든다고 설명한다. 또한 2026-08-26 이전 다운로드는 다운로드 당시 약관을 따르며, 그 이후 기존 사본을 계속 사용하거나 새 자료를 사용하면 현행 약관을 수락하는 것으로 설명한다. 이는 저장소 기여자의 공개 답변이며 법무부서의 개별 서면 회신은 아니다. 기존 파일의 최초 다운로드 시점/당시 약관은 이 작업에서 확인하지 않았다. [Issue #502 clarification](https://github.com/binance/binance-public-data/issues/502)
- 개인 과거 백테스트 사용권 확인은 데이터 범위·완전성 승인과 별개다. 기존 source sweep에서 Binance Spot 고정 코호트는 2018년 최대 24/29 BASEBTC 이름 일치로 25/29 문턱을 못 넘었고, 2022 코호트·월별 연속성 및 2018/2022 동일 코호트도 완전히 입증되지 않았다. 따라서 데이터 gate는 계속 닫혀 있고 후보 수는 변하지 않는다. [Spot source gate](REPORT_SPOT_CROSSVENUE_CMC201801_SOURCE_GATE_20261128.md)
- 기존 2018 4자산 체결 재구성은 재실행하지 않았으며 전략 성과로 간주하지 않는다.
- read-only `ps`는 권한 오류, `pgrep`은 `sysmon service not found`로 실패했다. 특정 ledger 파일의 `lsof`에는 write FD가 관찰되지 않았으나, 이 결과만으로 전체 writer 부재나 활성 프로세스 부재를 단정할 수 없다.
- 다음 작업은 남은 Spot 소스의 권리·고정 코호트·연속성 증거를 기존 메타데이터만으로 좁혀 확인하는 것이다. 게이트가 열리기 전에는 변환 및 전략 실험을 시작하지 않는다. 경로 helper 자체의 symlink/race 보완은 별도 범위·검토가 필요하며, 이번 변경으로 그 성질을 보증하지 않는다.
