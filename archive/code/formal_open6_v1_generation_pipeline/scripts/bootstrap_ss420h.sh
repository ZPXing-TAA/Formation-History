#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
SOURCE="${AI_ROOT_PIPELINE_SOURCE:-$(cd -- "$SCRIPT_DIR/.." && pwd)}"
ROOT="${AI_ROOT_HOME:-$SOURCE/.runtime}"
BASE_PYTHON="${AI_ROOT_BASE_PYTHON:-python3}"
VENV="${AI_ROOT_VENV:-$ROOT/venv}"

command -v "$BASE_PYTHON" >/dev/null
test -f "$SOURCE/pyproject.toml"
mkdir -p "$ROOT" "$ROOT/runs" "$ROOT/datasets" "$ROOT/logs"

if [[ ! -x "$VENV/bin/python" ]]; then
  "$BASE_PYTHON" -m venv --system-site-packages "$VENV"
fi

"$VENV/bin/python" -m pip install --upgrade pip setuptools wheel
"$VENV/bin/python" -m pip install --upgrade -e "$SOURCE"
"$VENV/bin/ai-root" --registry "$SOURCE/registries/generators.json" validate-registry --require-models
"$VENV/bin/python" -m unittest discover -s "$SOURCE/tests" -v

echo "READY venv=$VENV source=$SOURCE"
