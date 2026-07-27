#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PACKAGE_ROOT = Path(__file__).resolve().parents[1]
if str(PACKAGE_ROOT) not in sys.path:
    sys.path.insert(0, str(PACKAGE_ROOT))

from semantic_alignment.group_prototypes import (
    aggregate_group_prototypes,
    build_embedding_manifest,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build Qwen input records and aggregate lineage-safe semantic prototypes"
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    manifest = subparsers.add_parser("build-manifest")
    manifest.add_argument("--lineage-manifest", type=Path, required=True)
    manifest.add_argument("--output", type=Path, required=True)
    manifest.add_argument("--report", type=Path, required=True)
    manifest.add_argument("--overwrite", action="store_true")

    aggregate = subparsers.add_parser("aggregate")
    aggregate.add_argument("--embedding-manifest", type=Path, required=True)
    aggregate.add_argument("--embeddings", type=Path, required=True)
    aggregate.add_argument("--prototypes", type=Path, required=True)
    aggregate.add_argument("--group-index", type=Path, required=True)
    aggregate.add_argument("--train-index", type=Path, required=True)
    aggregate.add_argument("--medoid-overlay", type=Path, required=True)
    aggregate.add_argument("--report", type=Path, required=True)
    aggregate.add_argument("--overwrite", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.command == "build-manifest":
        report = build_embedding_manifest(
            args.lineage_manifest,
            args.output,
            report_path=args.report,
            overwrite=args.overwrite,
        )
    else:
        report = aggregate_group_prototypes(
            args.embedding_manifest,
            args.embeddings,
            args.prototypes,
            args.group_index,
            args.train_index,
            args.medoid_overlay,
            args.report,
            overwrite=args.overwrite,
        )
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
