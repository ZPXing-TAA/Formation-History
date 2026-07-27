#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import os
import socket
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def parse_input(value: str) -> tuple[str, Path]:
    label, separator, raw_path = value.partition("=")
    if not separator or not label or not raw_path:
        raise argparse.ArgumentTypeError("inputs must use LABEL=PATH")
    return label, Path(raw_path).expanduser().resolve()


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(temp, path)


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(description="Freeze and later verify immutable production-run inputs")
    result.add_argument("--run-id", required=True)
    result.add_argument("--input", action="append", type=parse_input, required=True, dest="inputs")
    result.add_argument("--output", type=Path, required=True)
    return result


def main() -> int:
    args = parser().parse_args()
    labels = [label for label, _ in args.inputs]
    if len(labels) != len(set(labels)):
        raise ValueError("input labels must be unique")

    records: dict[str, dict[str, Any]] = {}
    for label, path in args.inputs:
        if not path.is_file():
            raise FileNotFoundError(path)
        records[label] = {
            "path": str(path),
            "bytes": path.stat().st_size,
            "sha256": sha256(path),
        }

    output = args.output.expanduser().resolve()
    if output.exists():
        frozen = json.loads(output.read_text(encoding="utf-8"))
        if frozen.get("run_id") != args.run_id or frozen.get("inputs") != records:
            raise ValueError(f"frozen input manifest differs from current inputs: {output}")
        print(json.dumps({"verified": True, "inputs": len(records), "output": str(output)}, indent=2))
        return 0

    payload = {
        "schema_version": "ai_root_frozen_inputs_v1",
        "run_id": args.run_id,
        "created_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "hostname": socket.gethostname(),
        "inputs": records,
    }
    atomic_json(output, payload)
    print(json.dumps({"created": True, "inputs": len(records), "output": str(output)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
