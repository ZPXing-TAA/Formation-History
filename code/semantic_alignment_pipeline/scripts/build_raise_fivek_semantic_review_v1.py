#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


PACKAGE_ROOT = Path(__file__).resolve().parents[1]
if str(PACKAGE_ROOT) not in sys.path:
    sys.path.insert(0, str(PACKAGE_ROOT))

from semantic_alignment.semantic_review import (  # noqa: E402
    build_candidate_cluster_catalog,
    build_semantic_review_manifest,
    summarize_semantic_clusters,
)


def _cluster_ids(value: str) -> list[int]:
    try:
        values = sorted({int(item) for item in value.split(",") if item.strip()})
    except ValueError as exc:
        raise argparse.ArgumentTypeError("clusters must be comma-separated integers") from exc
    if not values or any(item < 0 for item in values):
        raise argparse.ArgumentTypeError("clusters must be non-negative integers")
    return values


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build and machine-summarize candidate RAISE+FiveK semantic review anchors"
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    manifest = subparsers.add_parser("build-manifest")
    manifest.add_argument("--plan-dir", type=Path, required=True)
    manifest.add_argument("--embedding-manifest", type=Path, required=True)
    manifest.add_argument("--output", type=Path, required=True)
    manifest.add_argument("--report", type=Path, required=True)
    manifest.add_argument("--expected-clusters", type=int, default=64)
    manifest.add_argument("--overwrite", action="store_true")

    summarize = subparsers.add_parser("summarize")
    summarize.add_argument("--review-manifest", type=Path, required=True)
    summarize.add_argument("--output", type=Path, required=True)
    summarize.add_argument("--report", type=Path, required=True)
    summarize.add_argument("--model-path", type=Path, required=True)
    summarize.add_argument("--device", default="cuda")
    summarize.add_argument("--clusters", type=_cluster_ids)
    summarize.add_argument("--max-edge", type=int, default=640)
    summarize.add_argument("--max-new-tokens", type=int, default=384)

    catalog = subparsers.add_parser("build-catalog")
    catalog.add_argument("--plan-dir", type=Path, required=True)
    catalog.add_argument("--summaries", type=Path, required=True)
    catalog.add_argument("--summary-report", type=Path, required=True)
    catalog.add_argument("--output", type=Path, required=True)
    catalog.add_argument("--report", type=Path, required=True)
    catalog.add_argument("--expected-clusters", type=int, default=64)
    catalog.add_argument("--overwrite", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.command == "build-manifest":
        result = build_semantic_review_manifest(
            args.plan_dir,
            args.embedding_manifest,
            args.output,
            args.report,
            expected_clusters=args.expected_clusters,
            overwrite=args.overwrite,
        )
    elif args.command == "summarize":
        result = summarize_semantic_clusters(
            args.review_manifest,
            args.output,
            args.report,
            model_path=args.model_path,
            device=args.device,
            cluster_ids=args.clusters,
            max_edge=args.max_edge,
            max_new_tokens=args.max_new_tokens,
        )
    else:
        result = build_candidate_cluster_catalog(
            args.plan_dir,
            args.summaries,
            args.summary_report,
            args.output,
            args.report,
            expected_clusters=args.expected_clusters,
            overwrite=args.overwrite,
        )
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
