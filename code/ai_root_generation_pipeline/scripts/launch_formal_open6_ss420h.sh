#!/usr/bin/env bash
set -euo pipefail

RUN_ID="${1:-formal_open6_v1_20260718}"
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
SOURCE="${AI_ROOT_PIPELINE_SOURCE:-$(cd -- "$SCRIPT_DIR/.." && pwd)}"
ROOT="${AI_ROOT_HOME:-$SOURCE/.runtime}"
RUN_DIR="$ROOT/runs/$RUN_ID"
LOG_DIR="$RUN_DIR/worker_logs"
PID_DIR="$RUN_DIR/worker_pids"

for prerequisite in \
  "$RUN_DIR/tasks.sqlite3" \
  "$RUN_DIR/formal_plan_audit.json" \
  "$RUN_DIR/frozen_inputs.sha256.json"; do
  if [[ ! -f "$prerequisite" ]]; then
    echo "missing formal-run prerequisite: $prerequisite" >&2
    exit 2
  fi
done

if ! python3 - "$RUN_DIR/formal_plan_audit.json" <<'PY'
import json
import sys

with open(sys.argv[1], encoding="utf-8") as stream:
    report = json.load(stream)
if report.get("passed") is not True:
    raise SystemExit(1)
PY
then
  echo "formal plan audit did not pass" >&2
  exit 2
fi

mkdir -p "$LOG_DIR" "$PID_DIR"

start_lane() {
  local lane="$1"
  shift
  local pid_file="$PID_DIR/$lane.pid"
  local log_file="$LOG_DIR/$lane.log"

  if [[ -f "$pid_file" ]]; then
    local old_pid
    old_pid="$(<"$pid_file")"
    if kill -0 "$old_pid" 2>/dev/null; then
      echo "lane=$lane already_running pid=$old_pid log=$log_file"
      return 0
    fi
  fi

  nohup "$@" >"$log_file" 2>&1 </dev/null &
  local pid=$!
  echo "$pid" >"$pid_file"
  echo "lane=$lane started pid=$pid log=$log_file"
}

# The two shorter lanes join Qwen after their primary queues drain. SQLite task
# claims are atomic, so this rebalances the long Qwen tail without duplicating work.
start_lane gpu6_flux_then_qwen \
  bash "$SOURCE/scripts/run_worker_chain_ss420h.sh" \
  "$RUN_ID" 6 \
  gen_flux1_dev_001 \
  gen_qwen_image_2512_001

start_lane gpu7_qwen \
  bash "$SOURCE/scripts/run_worker_ss420h.sh" \
  "$RUN_ID" gen_qwen_image_2512_001 7

start_lane gpu3_open_models_then_qwen \
  bash "$SOURCE/scripts/run_worker_chain_ss420h.sh" \
  "$RUN_ID" 3 \
  gen_z_image_001 \
  gen_z_image_turbo_001 \
  gen_sd35_medium_001 \
  gen_sd35_large_001 \
  gen_qwen_image_2512_001
