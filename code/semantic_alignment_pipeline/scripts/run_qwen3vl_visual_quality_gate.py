#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path


PACKAGE_ROOT = Path(__file__).resolve().parents[1]
if str(PACKAGE_ROOT) not in sys.path:
    sys.path.insert(0, str(PACKAGE_ROOT))

from semantic_alignment.visual_quality_gate import (  # noqa: E402
    MockQualityBackend,
    OpenAICompatibleQualityBackend,
    TransformersQualityBackend,
    build_mask_quality_evidence,
    load_quality_contract,
    preflight_local_model_bundle,
    run_quality_gate,
)


DEFAULT_CONTRACT = PACKAGE_ROOT / "configs" / "qwen3vl_visual_quality_gate_v1.json"


def _add_backend_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--backend",
        choices=("mock", "openai-compatible", "transformers"),
        required=True,
    )
    parser.add_argument("--base-url")
    parser.add_argument("--model-id")
    parser.add_argument("--model-path", type=Path)
    parser.add_argument("--device", default="cuda")
    parser.add_argument("--api-key-env", default="QWEN_API_KEY")
    parser.add_argument("--timeout-seconds", type=float, default=60.0)
    parser.add_argument("--max-new-tokens", type=int, default=768)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Prepare and run the diagnostic-only Qwen3-VL visual quality workflow. "
            "This command does not authorize formal sample admission."
        )
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    evidence = subparsers.add_parser(
        "prepare-mask-evidence",
        help="render overlay and checkerboard views from one source/mask pair",
    )
    evidence.add_argument("--source", type=Path, required=True)
    evidence.add_argument("--mask", type=Path, required=True)
    evidence.add_argument("--alpha", type=Path)
    evidence.add_argument("--output-dir", type=Path, required=True)
    evidence.add_argument("--prefix", default="mask")
    evidence.add_argument("--overwrite", action="store_true")

    preflight = subparsers.add_parser(
        "preflight", help="check a backend without running model inference"
    )
    preflight.add_argument("--contract", type=Path, default=DEFAULT_CONTRACT)
    _add_backend_arguments(preflight)

    run = subparsers.add_parser("run", help="run a request JSONL through one backend")
    run.add_argument("--contract", type=Path, default=DEFAULT_CONTRACT)
    run.add_argument("--requests", type=Path, required=True)
    run.add_argument("--output", type=Path, required=True)
    run.add_argument("--report", type=Path, required=True)
    run.add_argument("--overwrite", action="store_true")
    _add_backend_arguments(run)
    return parser


def _backend(args: argparse.Namespace):
    if args.backend == "mock":
        return MockQualityBackend()
    if args.backend == "openai-compatible":
        if not args.base_url or not args.model_id:
            raise ValueError("openai-compatible backend requires --base-url and --model-id")
        return OpenAICompatibleQualityBackend(
            base_url=args.base_url,
            model_id=args.model_id,
            api_key=os.environ.get(args.api_key_env),
            timeout_seconds=args.timeout_seconds,
            max_new_tokens=args.max_new_tokens,
        )
    if args.model_path is None:
        raise ValueError("transformers backend requires --model-path")
    return TransformersQualityBackend(
        model_path=args.model_path,
        device=args.device,
        max_new_tokens=args.max_new_tokens,
    )


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.command == "prepare-mask-evidence":
        result = build_mask_quality_evidence(
            args.source,
            args.mask,
            args.output_dir,
            prefix=args.prefix,
            alpha_path=args.alpha,
            overwrite=args.overwrite,
        )
    elif args.command == "preflight":
        contract = load_quality_contract(args.contract)
        if args.backend == "mock":
            result = {
                "schema_version": "fh_visual_quality_backend_preflight_v1",
                "backend": "mock",
                "workflow_id": contract["workflow_id"],
                "ready": True,
                "inference_executed": False,
            }
        elif args.backend == "openai-compatible":
            result = _backend(args).preflight()
        else:
            if args.model_path is None:
                raise ValueError("transformers preflight requires --model-path")
            result = preflight_local_model_bundle(args.model_path)
    else:
        result = run_quality_gate(
            args.requests,
            args.output,
            args.report,
            contract_path=args.contract,
            backend=_backend(args),
            overwrite=args.overwrite,
        )
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    if args.command == "preflight" and result.get("ready") is not True:
        return 2
    if args.command == "run" and result.get("failed"):
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
