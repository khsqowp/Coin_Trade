# 연구 실행기 경로 사전검사 보강 — 2026-11-28

## 결론

기존 경로 지침이 남아 있는 코인 RB1000 실행기 fallback 하나와 KR/US 주식 실행기 네 개의 직접 호출 사전검사 공백을 보완했다. 연구 실행에서 환경변수가 빠지거나 오염되면 데이터·장부·유니버스 파일을 열기 전에 실패하도록 했다. 이 작업은 전략 성과 검증이 아니며 후보 수는 변하지 않는다.

## 변경

- `search_coinb_rb1000.py`: `Path.home()` 기반 fallback을 제거했다. `run()` 첫 동작에서 공용 `require_trading_data_dir()`가 정확한 `TRADING_DATA_DIR`를 검증한다. 환경변수가 비었거나 다른 경로면 이후 로컬 모듈 import, 장부·가격 접근, 출력 생성 없이 예외로 종료한다.
- `search_equities.py`, `search_equities_r3.py`, `search_equities_r4.py`, `search_equities_r5.py`: `run()` 첫 동작에서 정확한 환경변수를 검사한다. 유니버스·멤버십·장부·결과 경로는 저장소 안인지, 분할 파일은 canonical `trading_data/` 안인지 먼저 검사하고 나서 파일 내용을 읽는다. 각 시세 입력은 기존 `data_access.load_bars()` 안의 정규 데이터 경로 검사를 통과해야 한다.
- 테스트 추가: `test_search_coinb_rb1000.py`는 빈 환경변수에서 장부 요약 함수가 호출되기 전에 중단되는지 확인한다. `test_equity_runner_path_preflight.py`는 주식 실행기 네 개에서 빈 환경변수 및 14개 경로 이탈 조건을 실제 파일 열기·장부 검증 전에 거부하는지 확인하도록 구성했다.

## 검증 기록

- `test_search_coinb_rb1000.py`: **17/17 통과** (Python 3.12, 지정된 `TRADING_DATA_DIR`, bytecode 생성 비활성화). 전부 합성 fixture이고 시장 가격 행·공유 장부 행을 읽지 않았다.
- 주식 실행기 사전검사 단위시험은 Python 3.12 환경에서 `pyarrow` 모듈이 없어 runner import 단계에서 실행되지 않았다. 의존성 설치나 네트워크 사용은 하지 않았다.
- 변경 runner 5개와 테스트 2개 AST 파싱 **7/7 통과**. 각 `run()`의 첫 실행 동작이 정확한 `TRADING_DATA_DIR` 검증인지 **5/5 통과**. 공용 helper에 빈 환경변수를 전달했을 때 오류를 내는 것도 확인했다.
- 저장소 내 63개 `search_*.py` 파일을 경로 흔적 기준으로 정적으로 훑었다. `Path.home()` 기본값 **0건**, 시스템 임시 경로 참조 **0건**. `expanduser()`는 4건 남아 있지만, 해당 가격 입력은 `data_access.load_bars()`에서 canonical 데이터 루트 포함 여부를 검증한 뒤 읽는다.
- 기존 변경 파일 `git diff --check`와 새 테스트 파일 `git diff --no-index --check` 통과. 독립 코드 리뷰어가 변경 코드와 테스트 fixture를 검토해 승인했다.

## 접근 제한과 결과

- `/Users/user/CODE/Coin_Trade/trading_data/` 외부 파일·디렉터리를 조회하거나 생성하지 않았다. 금지된 폐기 위치를 조회하지 않았고 작성자를 추적하지 않았다.
- `TRAIN_TRIALS.csv` 행, 가격 데이터, 외부 API, 계정·키, 다운로드, 백테스트, 장부 기록을 사용하지 않았다.
- 현재 목표 후보는 코인 0/2, 국장 0/2, 미장 0/2다. 이번 변경은 저장 경로를 지키기 위한 실행 안전성 보강이다.
