#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
from typing import Any

from PIL import Image

from common import RUN_ID, ensure_pilot_root, sha256_file, utc_now, write_json


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.open(encoding="utf-8") if line.strip()]


def rooted(root: Path, value: str) -> Path:
    path = Path(value)
    return path.resolve() if path.is_absolute() else (root / path).resolve()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    root = ensure_pilot_root(args.root)
    errors: list[str] = []
    checks: dict[str, Any] = {}

    marker = load_json(root / "CONTROL/PILOT_ONLY_DO_NOT_PROMOTE.json")
    for field, expected in {
        "run_id": RUN_ID,
        "quota_credit": 0,
        "formal_admission": False,
        "promotion_authorized": False,
        "write_back_authorized": False,
    }.items():
        if marker.get(field) != expected:
            errors.append(f"boundary marker {field} differs")
    checks["boundary_marker"] = "pass" if not errors else "fail"

    json_paths = [
        *root.glob("records/*.json"),
        *root.glob("records/revisions/*.json"),
        *root.glob("results/*.json"),
        *root.glob("p[2-9]/results/*.json"),
        *root.glob("shared/traces/*.json"),
        *root.glob("shared/qwen/results/*.json"),
        *root.glob("shared/qwen/pilot/*.json"),
    ]
    for path in json_paths:
        try:
            load_json(path)
        except Exception as exc:
            errors.append(f"JSON parse failed: {path}: {exc}")
    jsonl_paths = [
        root / "attempts/attempt_ledger.jsonl",
        root / "audits/part_human_visual_verdicts_v2.jsonl",
        root / "audits/qwen_human_comparison_v2.jsonl",
        root / "shared/qwen/pilot/pilot_requests_v2.jsonl",
        root / "shared/qwen/pilot/pilot_request_index_v2.jsonl",
        root / "shared/qwen/results/pilot_qwen3vl_8b_results_v2.jsonl",
    ]
    for path in jsonl_paths:
        try:
            load_jsonl(path)
        except Exception as exc:
            errors.append(f"JSONL parse failed: {path}: {exc}")
    checks["structured_files_parsed"] = len(json_paths) + len(jsonl_paths)

    records = [load_json(path) for path in [*root.glob("records/*.json"), *root.glob("records/revisions/*.json")]]
    boundary_failures = [
        row.get("sample_id", "unknown")
        for row in records
        if row.get("quota_credit") != 0 or row.get("formal_admission") is not False
    ]
    if boundary_failures:
        errors.append(f"record boundary failures: {boundary_failures}")
    checks["record_boundary"] = {"records": len(records), "failures": len(boundary_failures)}

    attempts = load_jsonl(root / "attempts/attempt_ledger.jsonl")
    ledger_files = 0
    ledger_hash_failures = []
    for row in attempts:
        if (
            row.get("run_id") != RUN_ID
            or row.get("quota_credit") != 0
            or row.get("formal_admission") is not False
            or row.get("sample_role") != "pilot_only"
        ):
            errors.append(f"attempt boundary failure: {row.get('attempt_id')}")
        for artifact in [*row.get("inputs", []), *row.get("outputs", [])]:
            path = rooted(root, artifact["path"])
            ledger_files += 1
            try:
                path.relative_to(root)
            except ValueError:
                ledger_hash_failures.append(f"outside_root:{path}")
                continue
            if not path.is_file():
                ledger_hash_failures.append(f"missing:{path}")
            elif sha256_file(path) != artifact["sha256"]:
                ledger_hash_failures.append(f"hash:{path}")
    if ledger_hash_failures:
        errors.append(f"attempt ledger artifact failures: {ledger_hash_failures[:10]}")
    checks["attempt_ledger"] = {
        "attempts": len(attempts),
        "artifact_hashes_checked": ledger_files,
        "failures": len(ledger_hash_failures),
    }

    detector_count = 0
    master_count = 0
    geometry_failures = []
    for part in range(2, 10):
        for path in (root / f"p{part}/detector_views_896_png").glob("*.png"):
            detector_count += 1
            with Image.open(path) as image:
                if image.size != (896, 896) or image.format != "PNG":
                    geometry_failures.append(str(path))
        for path in (root / f"p{part}/outputs_1024").glob("*.png"):
            master_count += 1
            with Image.open(path) as image:
                if image.size != (1024, 1024) or image.format != "PNG":
                    geometry_failures.append(str(path))
    if geometry_failures:
        errors.append(f"canonical geometry failures: {geometry_failures}")
    checks["canonical_geometry"] = {
        "detector_png_896_checked": detector_count,
        "master_png_1024_checked": master_count,
        "failures": len(geometry_failures),
    }

    p5_support = load_jsonl(root / "manifests/p5_postedit_semantic_support_v2.jsonl")
    p5_failures = []
    for row in p5_support:
        if row["m_equals_s"] or row["containment"]["tolerance_px"] != 18:
            p5_failures.append(row["sample_id"])
        if sha256_file(rooted(root, row["causal_mask_M"])) == sha256_file(
            rooted(root, row["semantic_support_S"])
        ):
            p5_failures.append(f"hash_equal:{row['sample_id']}")
    if p5_failures:
        errors.append(f"P5 M/S contract failures: {p5_failures}")
    checks["p5_m_s_contract"] = {
        "records": len(p5_support),
        "m_not_equal_s": sum(not row["m_equals_s"] for row in p5_support),
        "tolerance_px": sorted({row["containment"]["tolerance_px"] for row in p5_support}),
        "failures": len(p5_failures),
    }

    requests = load_jsonl(root / "shared/qwen/pilot/pilot_requests_v2.jsonl")
    qwen_results = load_jsonl(root / "shared/qwen/results/pilot_qwen3vl_8b_results_v2.jsonl")
    qwen_failures = []
    forbidden_context = {"dataset", "lineage", "editor", "model", "history_label", "acceptance"}
    for request in requests:
        if set(request["context"]) & forbidden_context:
            qwen_failures.append(f"context:{request['request_id']}")
        if "p2" in request["request_id"].lower() or "part" in request["request_id"].lower():
            qwen_failures.append(f"nonopaque_id:{request['request_id']}")
        for image in request["images"]:
            if "p2-p9-pilot-v1-20260726" in image["path"]:
                qwen_failures.append(f"first_pilot_input:{request['request_id']}")
            elif sha256_file(Path(image["path"])) != image["sha256"]:
                qwen_failures.append(f"image_hash:{request['request_id']}:{image['role']}")
    for result in qwen_results:
        if (
            result.get("response_status") != "complete_diagnostic"
            or result.get("calibration_status") != "unvalidated"
            or result.get("formal_admission_authorized") is not False
            or result.get("requires_human_review") is not True
        ):
            qwen_failures.append(f"result_policy:{result.get('request_id')}")
    if qwen_failures:
        errors.append(f"Qwen workflow failures: {qwen_failures}")
    checks["qwen"] = {
        "requests": len(requests),
        "results": len(qwen_results),
        "tasks": sorted({row["task"] for row in requests}),
        "parse_or_runtime_failures": sum(row["response_status"] != "complete_diagnostic" for row in qwen_results),
        "policy_or_hash_failures": len(qwen_failures),
    }

    composite = load_json(root / "shared/traces/compositing_p2_p7_p8_p9_v2_a2.json")
    placement_failures = []
    for part in (7, 8, 9):
        for case in composite["parts"][str(part)]["cases"]:
            if case["qa"].get("fake_occlusion_holes") != 0:
                placement_failures.append(case["sample_id"])
            shadow_path = rooted(root, case["artifacts"]["shadow_layer"])
            if not shadow_path.is_file():
                placement_failures.append(f"shadow:{case['sample_id']}")
    p9_case = composite["parts"]["9"]["cases"][0]
    if not p9_case["qa"].get("all_components_mask_admitted") or len(p9_case["layers"]) != 3:
        placement_failures.append("p9_upstream_or_layer_count")
    if placement_failures:
        errors.append(f"placement accounting failures: {placement_failures}")
    checks["placement_accounting"] = {
        "a2_cases_checked": sum(len(composite["parts"][str(part)]["cases"]) for part in (7, 8, 9)),
        "p9_layers": len(p9_case["layers"]),
        "fake_occlusion_holes": 0,
        "failures": len(placement_failures),
    }

    report_path = root / "reports/FORMATION_HISTORY_V2_P2_P9_PILOT_ROUND2_REPORT_zh.md"
    report_text = report_path.read_text(encoding="utf-8")
    embedded = re.findall(r"!\[[^]]*\]\(([^)]+)\)", report_text)
    broken_embeds = [value for value in embedded if not (report_path.parent / value).resolve().is_file()]
    if broken_embeds:
        errors.append(f"report image links are broken: {broken_embeds}")
    checks["report"] = {
        "embedded_images": len(embedded),
        "parts_with_headings": sum(f"## P{part} " in report_text for part in range(2, 10)),
        "broken_images": len(broken_embeds),
    }

    aggregate = load_json(root / "results/p2_p9_pilot_round2_results_v2.json")
    if (
        aggregate["boundary"].get("quota_credit") != 0
        or aggregate["boundary"].get("formal_admission") is not False
        or set(aggregate["parts"]) != {str(part) for part in range(2, 10)}
    ):
        errors.append("aggregate result boundary or Part coverage differs")
    checks["aggregate_result"] = {"parts": len(aggregate["parts"]), "boundary": aggregate["boundary"]}

    audit = {
        "schema_version": "fhv2_pilot_integrity_audit_v2",
        "run_id": RUN_ID,
        "audited_at": utc_now(),
        "status": "pass" if not errors else "fail",
        "checks": checks,
        "errors": errors,
        "quota_credit": 0,
        "formal_admission": False,
    }
    write_json(root / "results/pilot_integrity_audit_v2.json", audit)
    print(json.dumps(audit, indent=2, ensure_ascii=False, sort_keys=True))
    return 0 if not errors else 2


if __name__ == "__main__":
    raise SystemExit(main())
