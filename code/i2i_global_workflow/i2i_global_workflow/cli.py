from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Sequence

from .planning import build_qualification_plan


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Build deterministic, non-executable Part 4 qualification contracts."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    build = subparsers.add_parser("build-plan")
    build.add_argument("--assignments", type=Path, required=True)
    build.add_argument("--source-manifest", type=Path, required=True)
    build.add_argument("--config", type=Path, required=True)
    build.add_argument("--registry", type=Path, required=True)
    build.add_argument("--output", type=Path, required=True)
    build.add_argument("--pilot-count", type=int)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.command == "build-plan":
        report = build_qualification_plan(
            args.assignments,
            args.source_manifest,
            args.config,
            args.registry,
            args.output,
            pilot_count=args.pilot_count,
        )
        print(json.dumps(report["audit"]["counts"], sort_keys=True))
        return 0
    raise AssertionError(f"unhandled command: {args.command}")
