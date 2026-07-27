#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PACKAGE_ROOT = Path(__file__).resolve().parents[1]
if str(PACKAGE_ROOT) not in sys.path:
    sys.path.insert(0, str(PACKAGE_ROOT))

from semantic_alignment.multisource_lineage import (
    DEFAULT_SPLIT_RATIOS,
    finalize_multisource_lineage,
    parse_split_ratios,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Finalize RAISE, FiveK, and FODB proxy manifests into lineage-safe records"
    )
    parser.add_argument("--manifest", type=Path, action="append", required=True)
    parser.add_argument("--ledger", type=Path, action="append", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--namespace", default="formation-history-camera-lineage-v1")
    parser.add_argument(
        "--split",
        action="append",
        help="repeat NAME=RATIO; defaults to train=.8, validation=.1, test=.1",
    )
    parser.add_argument("--fodb-diagnostic-holdout-fraction", type=float, default=0.2)
    parser.add_argument("--expected-semantic-groups", type=int, default=12965)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    ratios = parse_split_ratios(args.split) if args.split else DEFAULT_SPLIT_RATIOS
    report = finalize_multisource_lineage(
        args.manifest,
        args.output,
        source_ledgers=args.ledger,
        report_path=args.report,
        namespace=args.namespace,
        split_ratios=ratios,
        fodb_diagnostic_holdout_fraction=args.fodb_diagnostic_holdout_fraction,
        expected_semantic_groups=args.expected_semantic_groups,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
