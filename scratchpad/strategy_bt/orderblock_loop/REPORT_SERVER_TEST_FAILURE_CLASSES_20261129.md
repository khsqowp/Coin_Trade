# 서버 격리 테스트 실패 분류 — 2026-11-29

서버 pytest 출력은 `189 failed, 1029 passed, 44 deselected, 16 errors, 181 subtests passed in 40.65s`이다. 별도로 US 매크로 오버레이 모듈 하나를 파일 단위로 제외했다. 44건은 수집 후 선택에서 빠진 건수이며 실패·건너뜀과 구별한다. 이번 기록은 원인 분류만 한다. 기존 테스트·설정 수정 및 서버 전체 재실행은 하지 않았다.

| 원인 | 확인된 범위 |
|---|---|
| 옛 경로와 실가격 회귀 제외 | `test_data_quality.py`의 US TRAIN 해시 회귀 2개와 Mac 경로가 직접 또는 픽스처로 연결된 R10·R11·R38·공용 로더·경로 검사 테스트를 제외했다. US 매크로 오버레이 모듈은 공통 픽스처가 Mac 경로를 사용해 파일 단위로 제외했다. |
| 격리 권한·실데이터 보호 | 장부 잠금, HDD 임시 픽스처, 일부 저장소 전용 임시 디렉터리, 운영 로그와 런타임 상태가 차단됐다. RB1000-US의 실제 가격 패널 읽기 요청도 차단됐다. RB500-US 로더 테스트는 별도 실패 목록에 있으나 직접 실가격 접근 여부는 확인 안 됨이다. 가격 파일·공유 장부를 열지 않았다. |
| 옛 경로 잔존 | R43/HDD 연동 테스트 일부에서 간접 Mac 경로 임시 파일 참조가 실행 결과에 나타났다. 서버 이전 테스트의 옛 체크아웃 코드 경로와 NAS/Watchdog의 플랫폼별 도구·템플릿 참조도 실패했다. 해당 위치를 별도로 조회하지 않았고 외부 생성은 확인 안 됐다. |
| 패키지 누락 | 수집 출력에서 `numba`, `ccxt`, `pandas_ta` 누락을 확인했다. 오류 모듈은 아래에 기록한다. |
| 미분류 | 권한·옛 경로·누락 패키지 외 단언 실패도 있었다. 이 실행만으로 운영 코드 결함이나 데이터 부재를 확정하지 않았다. 원인별 189건 전수 대사는 출력 제한으로 확인 안 됐다. |

수집 오류가 보고된 모듈 16개는 다음과 같다.

- 오더블록 `test_search_crypto_r42_ob_btc_relative_strength.py`
- 루트 주식 `test_equity_peer_pairs.py`, `test_equity_psar_transfer.py`, `test_equity_round10_transfer.py`, `test_equity_round13_transfer.py`, `test_equity_round3_transfer.py`, `test_equity_round4_transfer.py`, `test_equity_showdown_transfer.py`, `test_equity_trx_dca_transfer.py`
- 루트 운영 `test_momentum_2x.py`, `test_momentum_heartbeat.py`, `test_profit_lock.py`, `test_resilience.py`, `test_resize_positions.py`, `test_sl_engine.py`, `test_transfer_guard.py`
