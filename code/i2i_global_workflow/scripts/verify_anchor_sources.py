#!/usr/bin/env python3
"""Verify that selected Part 4 source proxies exist and match frozen hashes."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return "sha256:" + digest.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("manifests", nargs="+", type=Path)
    args = parser.parse_args()
    seen_anchors: set[str] = set()
    missing: list[dict[str, str]] = []
    mismatched: list[dict[str, str]] = []
    checked = 0
    for manifest in args.manifests:
        with manifest.open("r", encoding="utf-8") as handle:
            for line_number, line in enumerate(handle, start=1):
                if not line.strip():
                    continue
                record = json.loads(line)
                anchor_id = record["anchor_id"]
                if anchor_id in seen_anchors:
                    raise ValueError(f"duplicate anchor ID across manifests: {anchor_id}")
                seen_anchors.add(anchor_id)
                source = record["source_record"]
                path = Path(source["path"])
                expected = source["asset_sha256"]
                if not path.is_file():
                    missing.append({"anchor_id": anchor_id, "path": str(path)})
                    continue
                observed = _sha256(path)
                checked += 1
                if observed != expected:
                    mismatched.append(
                        {
                            "anchor_id": anchor_id,
                            "path": str(path),
                            "expected": expected,
                            "observed": observed,
                        }
                    )
    report = {
        "schema_version": "formation_history_part4_source_preflight_v1",
        "status": "pass" if not missing and not mismatched else "fail",
        "anchor_records": len(seen_anchors),
        "files_hashed": checked,
        "missing_count": len(missing),
        "hash_mismatch_count": len(mismatched),
        "missing": missing,
        "hash_mismatches": mismatched,
    }
    print(json.dumps(report, ensure_ascii=True, sort_keys=True, indent=2))
    return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
