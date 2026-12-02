#!/usr/bin/env bash
# 공유 상태판 append 전용 도우미. 사용: scripts/board_note.sh <에이전트> <한 줄 메시지>
# 규칙: 로그는 append 전용(flock 직렬화), "이어받기 가이드" 구간은 claude1 만 수정. 기존 줄을 고치지 않는다.
set -euo pipefail
REPO=${COIN_TRADE_REPO:-/home/noroot/CODE/Coin_Trade}
FILE=${BOARD_FILE:-$REPO/scratchpad/strategy_bt/orderblock_loop/STATUS.md}
LOCK=${BOARD_LOCK:-$REPO/.git/board.lock}
[ $# -ge 2 ] || { echo "usage: $0 <agent> <message>" >&2; exit 2; }
agent=$1; shift
msg=${*//$'\n'/ }
case "$msg" in *password*|*passwd*|*secret*|*token=*|*API_KEY*) echo "비밀값 의심 문자열: 기록 거부" >&2; exit 3;; esac
line="$(date -Is) | $agent | $msg"
exec 9>"$LOCK"
flock -w 60 9 || { echo "lock timeout" >&2; exit 4; }
[ -n "$(tail -c1 "$FILE")" ] && printf '\n' >> "$FILE"
printf '%s\n' "$line" >> "$FILE"
[ -n "${BOARD_NO_GIT:-}" ] && exit 0
cd "$REPO"
rel=${FILE#"$REPO"/}
for i in 1 2 3 4 5; do
  if git add -- "$rel" 2>/dev/null && git commit -q -m "docs: board note by $agent" -- "$rel" 2>/dev/null; then break; fi
  sleep 1
done
git push -q 2>/dev/null || echo "push 보류(원격이 앞섬): 세션이 직접 fetch/rebase 후 push" >&2
