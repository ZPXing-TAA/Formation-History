#!/usr/bin/env bash
set -euo pipefail

RUN_ID="${1:-pilot_open6_v1_20260717}"
MODE="${2:-open6}"
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
SOURCE="${AI_ROOT_PIPELINE_SOURCE:-$(cd -- "$SCRIPT_DIR/.." && pwd)}"
ROOT="${AI_ROOT_HOME:-$SOURCE/.runtime}"
RUN_DIR="$ROOT/runs/$RUN_ID"
LOG_DIR="$RUN_DIR/worker_logs"
PID_DIR="$RUN_DIR/worker_pids"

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

case "$MODE" in
  open6)
    start_lane gpu6_flux \
      bash "$SOURCE/scripts/run_worker_ss420h.sh" \
      "$RUN_ID" gen_flux1_dev_001 6

    start_lane gpu7_qwen \
      bash "$SOURCE/scripts/run_worker_ss420h.sh" \
      "$RUN_ID" gen_qwen_image_2512_001 7

    start_lane gpu3_chain \
      bash "$SOURCE/scripts/run_worker_chain_ss420h.sh" \
      "$RUN_ID" 3 \
      gen_z_image_001 \
      gen_z_image_turbo_001 \
      gen_sd35_medium_001 \
      gen_sd35_large_001
    ;;
  prompt_route_v1)
    start_lane gpu6_flux \
      bash "$SOURCE/scripts/run_worker_ss420h.sh" \
      "$RUN_ID" gen_flux1_dev_001 6

    start_lane gpu3_sd35_medium \
      bash "$SOURCE/scripts/run_worker_ss420h.sh" \
      "$RUN_ID" gen_sd35_medium_001 3

    start_lane gpu7_sd35_large \
      bash "$SOURCE/scripts/run_worker_ss420h.sh" \
      "$RUN_ID" gen_sd35_large_001 7
    ;;
  *)
    echo "unknown qualification mode: $MODE" >&2
    exit 2
    ;;
esac
