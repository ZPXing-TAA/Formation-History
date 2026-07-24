#!/usr/bin/env bash
set -euo pipefail

if [[ $# -lt 3 ]]; then
  echo "usage: $0 RUN_ID GENERATOR_ID GPU_ID [MAX_TASKS]" >&2
  exit 2
fi

RUN_ID="$1"
GENERATOR_ID="$2"
GPU_ID="$3"
MAX_TASKS="${4:-}"
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
SOURCE="${AI_ROOT_PIPELINE_SOURCE:-$(cd -- "$SCRIPT_DIR/.." && pwd)}"
ROOT="${AI_ROOT_HOME:-$SOURCE/.runtime}"
VENV="${AI_ROOT_VENV:-$ROOT/venv}"
RUN_DIR="$ROOT/runs/$RUN_ID"
OUTPUT_ROOT="$ROOT/datasets/$RUN_ID"

args=(
  --registry "$SOURCE/registries/generators.json"
  run
  --ledger "$RUN_DIR/tasks.sqlite3"
  --output-root "$OUTPUT_ROOT"
  --generator-id "$GENERATOR_ID"
  --gpu-id "$GPU_ID"
)
if [[ -n "$MAX_TASKS" ]]; then
  args+=(--max-tasks "$MAX_TASKS")
fi

exec "$VENV/bin/ai-root" "${args[@]}"
