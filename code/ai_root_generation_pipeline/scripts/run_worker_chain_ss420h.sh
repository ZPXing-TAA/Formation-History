#!/usr/bin/env bash
set -u

if [[ $# -lt 3 ]]; then
  echo "usage: $0 RUN_ID GPU_ID GENERATOR_ID [GENERATOR_ID ...]" >&2
  exit 2
fi

RUN_ID="$1"
GPU_ID="$2"
shift 2

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
SOURCE="${AI_ROOT_PIPELINE_SOURCE:-$(cd -- "$SCRIPT_DIR/.." && pwd)}"
ROOT="${AI_ROOT_HOME:-$SOURCE/.runtime}"
overall_rc=0

for generator_id in "$@"; do
  echo "starting generator=$generator_id gpu=$GPU_ID"
  if bash "$SOURCE/scripts/run_worker_ss420h.sh" "$RUN_ID" "$generator_id" "$GPU_ID"; then
    echo "completed generator=$generator_id gpu=$GPU_ID"
  else
    rc=$?
    overall_rc=$rc
    echo "failed generator=$generator_id gpu=$GPU_ID rc=$rc" >&2
  fi
done

exit "$overall_rc"
