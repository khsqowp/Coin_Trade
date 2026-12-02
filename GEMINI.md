# Gemini CLI — Coin_Trade 세션 시작 규칙

이 파일은 Gemini CLI가 프로젝트 시작 때 자동으로 읽는 컨텍스트다. 모든 작업보다 먼저 아래 절차를 따른다.

1. AGENTS.md, docs/OPERATING_MANUAL.md, docs/STORAGE_RULES.md, docs/SESSION_PROMPTS.md를 읽는다.
2. 서버 상태 원본은 scratchpad/strategy_bt/orderblock_loop/STATUS.md 하나다. 맨 위 이어받기 가이드(HANDOFF)와 타임스탬프 로그 마지막 40줄을 확인한다. 이 서버 저장소 안에서 시작한 세션은 현재 작업트리의 원본을 읽는다.
3. 시작 전에 현재 활성 세션의 담당 범위와 미완료 변경을 확인하고, 다른 세션의 파일·상태를 덮어쓰지 않는다. 상태 변경과 작업 종료는 scripts/board_note.sh <agent> "<한 줄>"로만 추가 기록한다.
4. 작업 범위, 저장 경로, 데이터·캐시·로그·임시파일 경로를 점검한다. 연구 자료는 TRADING_DATA_DIR=/home/noroot/CODE/Coin_Trade/trading_data 경계 밖에서 읽거나 만들지 않는다. 기존 정책을 우회하지 않는다.
5. Mac 문서 미러의 HANDOFF.md·STATUS.md는 서버 원본이 아니다. Mac에서 시작한 세션은 ct-sync로 최신 사본을 받은 뒤 헤더의 서버 커밋과 동기화 시각을 확인하고, 실패하면 낡은 사본을 최신이라고 취급하지 않는다.

## 통신 경계

- 서버의 여섯 tmux 세션은 동일 서버 저장소와 STATUS.md append 로그를 공유한다. 상태판 기록은 승인이 아니며, 다른 세션에 직접 전달한 메시지와 구분한다.
- OAB/Handoff가 이 서버 세션을 등록·읽기·전달한다고 확인하기 전까지 해당 도구의 성공을 주장하지 않는다. 설치·MCP 등록만으로 기능 검증을 대체하지 않는다.
- 사용자 지시의 범위를 지키고, 이 문맥 작업 중에는 전략 연구, 거래 코드, 데이터, 컨테이너, 운영 서비스를 변경하지 않는다.
