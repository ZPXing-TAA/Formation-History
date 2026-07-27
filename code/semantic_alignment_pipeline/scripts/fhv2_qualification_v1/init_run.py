#!/usr/bin/env python3
from __future__ import annotations

import argparse
from pathlib import Path

from semantic_alignment.qualification import initialize_run_root


def main() -> int:
    parser = argparse.ArgumentParser(description="Create a new quota-zero Formation History qualification root.")
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    args = parser.parse_args()
    root = initialize_run_root(args.root, args.run_id)
    print(root)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
