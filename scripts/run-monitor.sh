#!/bin/bash
# Run a ChubbyFireBot command with a lock so cron jobs cannot overlap/timeout-stack.
set -u
BOT_DIR="${BOT_DIR:-$HOME/code/chubbyfirebot}"
STATE="$BOT_DIR/data/monitor-fail-count"
LOG="$BOT_DIR/logs/cron.log"
CMD="${1:-all}"
LOCK="$BOT_DIR/data/${CMD}.lock"
cd "$BOT_DIR" || exit 1
mkdir -p "$BOT_DIR/data" "$BOT_DIR/logs"
if [ -f "$LOCK" ]; then
  oldpid=$(cat "$LOCK" 2>/dev/null || true)
  if [ -n "$oldpid" ] && kill -0 "$oldpid" 2>/dev/null; then
    echo "[$(date)] skip $CMD — already running as PID $oldpid" >> "$LOG"
    exit 0
  fi
  rm -f "$LOCK"
fi
echo $$ > "$LOCK"
trap 'rm -f "$LOCK"' EXIT
if ./venv/bin/python -m src.main "$CMD" >> "$LOG" 2>&1; then
  ./venv/bin/python -c "from pathlib import Path; from src.ops_alert import record_success; record_success(Path(r'$STATE'))"
  exit 0
fi
COUNT=$(./venv/bin/python -c "from pathlib import Path; from src.ops_alert import record_failure; print(record_failure(Path(r'$STATE')))")
echo "[$(date)] ChubbyFireBot '$CMD' failed (streak=$COUNT)" >> "$LOG"
exit 1
