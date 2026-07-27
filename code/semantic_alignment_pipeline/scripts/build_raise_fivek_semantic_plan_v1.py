#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


PACKAGE_ROOT = Path(__file__).resolve().parents[1]
if str(PACKAGE_ROOT) not in sys.path:
    sys.path.insert(0, str(PACKAGE_ROOT))

from semantic_alignment.semantic_plan import build_raise_fivek_semantic_plan  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Build the full-scope RAISE+FiveK semantic center plan while preserving "
            "frozen group splits exclusively for lineage isolation"
        )
    )
    parser.add_argument("--prototypes", type=Path, required=True)
    parser.add_argument("--group-index", type=Path, required=True)
    parser.add_argument("--prototype-metadata", type=Path, required=True)
    parser.add_argument("--post-audit", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--clusters", type=int, default=64)
    parser.add_argument("--seed", type=int, default=20260725)
    parser.add_argument("--n-init", type=int, default=8)
    parser.add_argument("--max-iter", type=int, default=100)
    parser.add_argument("--backend", choices=("auto", "numpy", "torch"), default="auto")
    parser.add_argument("--device", default="cuda")
    parser.add_argument("--representatives-per-source", type=int, default=3)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    result = build_raise_fivek_semantic_plan(
        args.prototypes,
        args.group_index,
        args.prototype_metadata,
        args.post_audit,
        args.output_dir,
        clusters=args.clusters,
        seed=args.seed,
        n_init=args.n_init,
        max_iter=args.max_iter,
        backend=args.backend,
        device=args.device,
        representatives_per_source=args.representatives_per_source,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
