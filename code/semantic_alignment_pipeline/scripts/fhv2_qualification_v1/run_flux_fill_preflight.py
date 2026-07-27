#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import platform
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path
from typing import Any

from semantic_alignment.qualification import (
    P6_MODEL_ID,
    P6_PIPELINE,
    P6_REVISION,
    ensure_run_root,
    utc_now,
    write_json,
)


LICENSE_URL = "https://bfl.ai/legal/non-commercial-license-terms"


def _version(package: str) -> str | None:
    try:
        return importlib.metadata.version(package)
    except importlib.metadata.PackageNotFoundError:
        return None


def _gpu_inventory() -> dict[str, Any]:
    command = [
        "nvidia-smi",
        "--query-gpu=index,name,memory.total,memory.free,driver_version",
        "--format=csv,noheader,nounits",
    ]
    try:
        result = subprocess.run(command, check=True, capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError) as exc:
        return {"status": "unavailable", "error": f"{type(exc).__name__}: {exc}"}
    rows = []
    for line in result.stdout.splitlines():
        index, name, total, free, driver = [item.strip() for item in line.split(",", 4)]
        rows.append(
            {
                "index": int(index),
                "name": name,
                "memory_total_mib": int(total),
                "memory_free_mib": int(free),
                "driver_version": driver,
            }
        )
    return {"status": "available", "gpus": rows}


def _hub_metadata() -> dict[str, Any]:
    try:
        from huggingface_hub import HfApi

        info = HfApi().model_info(P6_MODEL_ID, revision=P6_REVISION, token=True, files_metadata=True)
        total_bytes = sum((getattr(item, "size", None) or 0) for item in info.siblings)
        return {
            "status": "visible",
            "model_id": info.id,
            "requested_revision": P6_REVISION,
            "resolved_revision": info.sha,
            "revision_exact_match": info.sha == P6_REVISION,
            "gated": info.gated,
            "private": info.private,
            "license_name": getattr(info.card_data, "license_name", None),
            "license_field": getattr(info.card_data, "license", None),
            "file_count": len(info.siblings),
            "estimated_download_bytes": total_bytes,
        }
    except Exception as exc:  # hub errors vary across huggingface_hub versions
        return {"status": "error", "error": f"{type(exc).__name__}: {exc}"}


def _gated_access_dry_run() -> dict[str, Any]:
    sibling_cli = Path(sys.executable).resolve().with_name("hf")
    path_cli = shutil.which("hf")
    hf = str(sibling_cli) if sibling_cli.is_file() else path_cli
    if hf is None:
        return {"status": "cli_missing", "approved": False}
    command = [hf, "download", P6_MODEL_ID, "--revision", P6_REVISION, "--dry-run"]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=180)
    except (OSError, subprocess.SubprocessError) as exc:
        return {"status": "runtime_error", "approved": False, "error": f"{type(exc).__name__}: {exc}"}
    combined = (result.stdout + "\n" + result.stderr).strip()
    # Only retain a redacted diagnostic category; never persist credentials or full CLI debug output.
    lowered = combined.lower()
    if result.returncode == 0:
        status = "approved_dry_run_succeeded"
        approved = True
    elif "requires approval" in lowered or "access denied" in lowered:
        status = "gated_approval_missing"
        approved = False
    elif "401" in lowered or "unauthorized" in lowered:
        status = "authentication_rejected"
        approved = False
    else:
        status = "dry_run_failed_other"
        approved = False
    return {
        "status": status,
        "approved": approved,
        "returncode": result.returncode,
        "cli_path": hf,
    }


def _pipeline_runtime() -> dict[str, Any]:
    packages = {
        name: _version(name)
        for name in ("torch", "diffusers", "transformers", "accelerate", "huggingface_hub")
    }
    try:
        from diffusers import FluxFillPipeline  # noqa: F401

        available = True
        error = None
    except Exception as exc:
        available = False
        error = f"{type(exc).__name__}: {exc}"
    return {
        "python": platform.python_version(),
        "packages": packages,
        "pipeline": P6_PIPELINE,
        "pipeline_available": available,
        "pipeline_error": error,
        "installation_policy": "isolated_runtime_only; do_not_modify_existing_qwen_or_prnc_environments",
    }


def _license_review() -> dict[str, Any]:
    fetched_at = utc_now()
    try:
        with urllib.request.urlopen(LICENSE_URL, timeout=30) as response:
            content = response.read()
        page_status = "official_page_reachable"
        page_sha256 = "sha256:" + hashlib.sha256(content).hexdigest()
    except Exception as exc:
        page_status = f"official_page_unavailable:{type(exc).__name__}"
        page_sha256 = None
    return {
        "license": "FLUX [dev] Non-Commercial License v2.0",
        "official_url": LICENSE_URL,
        "official_page_status": page_status,
        "official_page_sha256": page_sha256,
        "reviewed_at": fetched_at,
        "model_use_boundary": "non-commercial and non-production research/evaluation only unless a separate commercial license is obtained",
        "output_boundary": [
            "BFL claims no ownership in Outputs.",
            "Outputs may be used subject to the license prohibitions and may not train, fine-tune or distill a model competitive with a FLUX dev model.",
            "Before public or non-public distribution, use content filtering or review for unlawful/infringing content.",
            "Distributed or displayed Output must disclose that AI generated or modified it.",
        ],
        "qualification_scope_assessment": "compatible_in_principle_with_non_commercial_quota_zero_research_after_gated_access",
        "formal_dataset_redistribution": "conditional_review_and_ai_disclosure; project rights sign-off still required before production",
        "legal_advice": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Read-only FLUX.1 Fill access/runtime/rights preflight.")
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--storage-path", type=Path, default=Path("/data0"))
    args = parser.parse_args()
    root = ensure_run_root(args.root, args.run_id)
    output = (root / args.output).resolve() if not args.output.is_absolute() else args.output.resolve()
    output.relative_to(root)

    hub = _hub_metadata()
    access = _gated_access_dry_run()
    runtime = _pipeline_runtime()
    disk = shutil.disk_usage(args.storage_path)
    rights = _license_review()
    blockers = []
    if hub.get("resolved_revision") != P6_REVISION:
        blockers.append("revision_not_exact")
    if not access.get("approved"):
        blockers.append(access.get("status", "gated_access_unknown"))
    if not runtime["pipeline_available"]:
        blockers.append("FluxFillPipeline_unavailable")
    if rights["official_page_status"] != "official_page_reachable":
        blockers.append("official_license_page_unavailable")
    estimated = hub.get("estimated_download_bytes") or 0
    if disk.free < estimated * 2:
        blockers.append("insufficient_free_space_for_model_and_working_headroom")

    payload = {
        "schema_version": "fhv2_flux_fill_preflight_v1",
        "run_id": args.run_id,
        "quota_credit": 0,
        "formal_admission": False,
        "model_launch_attempted": False,
        "checked_at": utc_now(),
        "hub": hub,
        "gated_access": access,
        "runtime": runtime,
        "gpu_inventory": _gpu_inventory(),
        "storage": {
            "path": str(args.storage_path),
            "total_bytes": disk.total,
            "used_bytes": disk.used,
            "free_bytes": disk.free,
        },
        "rights": rights,
        "blockers": blockers,
        "model_smoke_allowed": not blockers,
        "fallback_model_allowed": False,
    }
    write_json(output, payload)
    print(json.dumps({"output": str(output), "blockers": blockers, "model_smoke_allowed": not blockers}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
