#!/usr/bin/env python3
from __future__ import annotations

import argparse
import gc
import json
import platform
import time
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import torch
from jsonschema import Draft202012Validator, FormatChecker
from PIL import Image, ImageDraw

from semantic_alignment.qualification import (
    P6_MODEL_ID,
    P6_OPERATIONS,
    P6_PIPELINE,
    P6_REVISION,
    append_jsonl,
    asset_ref,
    ensure_run_root,
    qualification_cell_id,
    sha256_file,
    utc_now,
    validate_qualification_record,
    write_json,
)


def package_version(name: str) -> str | None:
    try:
        return version(name)
    except PackageNotFoundError:
        return None


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def load_image(root: Path, asset: dict[str, Any], mode: str) -> Image.Image:
    path = (root / asset["path"]).resolve()
    path.relative_to(root.resolve())
    return Image.open(path).convert(mode)


def save_png(path: Path, image: Image.Image) -> None:
    if path.exists():
        raise FileExistsError(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path, "PNG", optimize=False, compress_level=4)


def overlay(image: Image.Image, mask: Image.Image, color: tuple[int, int, int]) -> Image.Image:
    tint = Image.new("RGB", image.size, color)
    alpha = mask.convert("L").point(lambda value: 112 if value else 0)
    return Image.composite(tint, image.convert("RGB"), alpha)


def inner_transition_restore(
    source: Image.Image,
    raw: Image.Image,
    mask: Image.Image,
    width_px: int,
) -> tuple[Image.Image, Image.Image]:
    binary = (np.asarray(mask.convert("L")) > 0).astype(np.uint8)
    distance = cv2.distanceTransform(binary, cv2.DIST_L2, 5)
    alpha = np.clip(distance / max(1, width_px), 0.0, 1.0)
    source_array = np.asarray(source.convert("RGB"), dtype=np.float32)
    raw_array = np.asarray(raw.convert("RGB"), dtype=np.float32)
    restored = np.rint(
        raw_array * alpha[:, :, None] + source_array * (1.0 - alpha[:, :, None])
    ).clip(0, 255).astype(np.uint8)
    alpha_image = Image.fromarray(np.rint(alpha * 255).astype(np.uint8), "L")
    return Image.fromarray(restored, "RGB"), alpha_image


def operation_recipe_map(payload: dict[str, Any]) -> dict[str, dict[str, Any]]:
    recipes = {row["operation_family"]: row for row in payload.get("recipes", [])}
    if set(recipes) != P6_OPERATIONS:
        raise ValueError("recipe contract must define exactly the four P6 operations")
    return recipes


def delta_candidates(
    source: Image.Image,
    output: Image.Image,
    causal: Image.Image,
) -> tuple[Image.Image, Image.Image, Image.Image, Image.Image, dict[str, Any]]:
    left = np.asarray(source.convert("RGB"), dtype=np.int16)
    right = np.asarray(output.convert("RGB"), dtype=np.int16)
    mask = np.asarray(causal.convert("L")) > 0
    absolute = np.abs(right - left)
    delta_max = absolute.max(axis=2)
    inside_values = delta_max[mask]
    adaptive = float(np.percentile(inside_values, 60)) if inside_values.size else 0.0
    high_threshold = max(24, int(round(adaptive)))
    low_threshold = 10
    raw_low = np.logical_and(mask, delta_max >= low_threshold).astype(np.uint8)
    raw_high = np.logical_and(mask, delta_max >= high_threshold).astype(np.uint8)

    # This cleaned support is visualization-only. It is never written as S evidence.
    display_support = raw_low.copy()
    kernel = np.ones((3, 3), np.uint8)
    display_support = cv2.morphologyEx(display_support, cv2.MORPH_OPEN, kernel)
    display_support = cv2.morphologyEx(display_support, cv2.MORPH_CLOSE, kernel)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(display_support, 8)
    cleaned = np.zeros_like(display_support)
    retained = 0
    for component in range(1, count):
        if int(stats[component, cv2.CC_STAT_AREA]) >= 32:
            cleaned[labels == component] = 1
            retained += 1
    display_support = cleaned
    low_image = Image.fromarray(raw_low * 255, "L")
    high_image = Image.fromarray(raw_high * 255, "L")
    display_image = Image.fromarray(display_support * 255, "L")
    normalized_delta = np.clip(delta_max * 3, 0, 255).astype(np.uint8)
    preview = Image.merge("RGB", tuple(Image.fromarray(normalized_delta, "L") for _ in range(3)))
    changed20 = np.logical_and(mask, delta_max >= 20)
    stats_payload = {
        "derivation": "dual_channel_absolute_rgb_delta_inside_M_raw_low10_and_raw_adaptive_p60_min24",
        "stored_S_candidate_channel": "raw_low_threshold_no_morphology",
        "low_threshold_rgb_max": low_threshold,
        "low_candidate_pixels": int(raw_low.sum()),
        "low_candidate_fraction_of_M": float(raw_low.sum() / max(1, mask.sum())),
        "high_confidence_threshold_rgb_max": high_threshold,
        "high_confidence_candidate_pixels": int(raw_high.sum()),
        "high_confidence_fraction_of_M": float(raw_high.sum() / max(1, mask.sum())),
        "p60_channel_role": "diagnostic_high_confidence_not_semantic_ground_truth",
        "display_overlay_morphology": "open_close3_min_component32",
        "display_overlay_pixels": int(display_support.sum()),
        "display_connected_components_retained": retained,
        "mean_absolute_rgb_delta_inside_M": float(absolute[mask].mean()) if mask.any() else 0.0,
        "changed_fraction_inside_M_threshold20": float(changed20.sum() / max(1, mask.sum())),
        "status": "candidate_pending_human_review",
        "does_not_assert": "semantic correctness or operation compliance",
    }
    return low_image, high_image, display_image, preview, stats_payload


def outside_metrics(source: Image.Image, raw: Image.Image, restored: Image.Image, mask: Image.Image) -> dict[str, Any]:
    source_array = np.asarray(source.convert("RGB"), dtype=np.int16)
    raw_array = np.asarray(raw.convert("RGB"), dtype=np.int16)
    restored_array = np.asarray(restored.convert("RGB"), dtype=np.int16)
    outside = np.asarray(mask.convert("L")) == 0
    raw_delta = np.abs(raw_array - source_array).max(axis=2)
    restored_delta = np.abs(restored_array - source_array).max(axis=2)
    if np.count_nonzero(restored_delta[outside]) != 0:
        raise AssertionError("inner_transition_restore changed pixels outside M")
    return {
        "raw_outside_changed_pixel_count": int(np.count_nonzero(raw_delta[outside])),
        "raw_outside_changed_fraction": float(
            np.count_nonzero(raw_delta[outside]) / max(1, int(outside.sum()))
        ),
        "restoration_invariant": "unit_tested_by_construction_not_a_review_dimension",
    }


def gate(status: str, evidence_refs: list[str] | None = None) -> dict[str, Any]:
    return {"status": status, "evidence_refs": evidence_refs or []}


def rights_from_preflight(preflight: dict[str, Any]) -> dict[str, Any]:
    rights = preflight.get("rights", {})
    return {
        "model_license": rights.get("license", "FLUX [dev] Non-Commercial License v2.0"),
        "use_scope": "non_commercial_research_qualification",
        "output_redistribution_status": "conditional_review_and_ai_disclosure",
        "reviewed_url": rights.get("official_url", "https://bfl.ai/legal/non-commercial-license-terms"),
        "reviewed_at": rights.get("reviewed_at") or preflight.get("checked_at"),
    }


def build_record(
    *,
    root: Path,
    run_id: str,
    case: dict[str, Any],
    preflight: dict[str, Any],
    source_asset: dict[str, Any],
    semantic_asset: dict[str, Any],
    mask_asset: dict[str, Any],
    attempt_index: int,
    prompt: str,
    seed: int,
    steps: int,
    guidance: float,
    strength: float,
    max_sequence_length: int,
    output_assets: dict[str, dict[str, Any]] | None,
    S_asset: dict[str, Any] | None,
    evidence_refs: list[str],
    failure_code: str | None,
    attempt_status: str,
) -> dict[str, Any]:
    operation = case["operation_family"]
    recipe_version = case["recipe_version"]
    cell = {
        "part": 6,
        "producer_or_model_family": P6_MODEL_ID,
        "operation_family": operation,
        "recipe_version": recipe_version,
    }
    mask_status = case["mask_machine_gate"]
    completed = output_assets is not None
    s_layer = (
        {
            "status": "candidate_pending_human_review",
            "asset": S_asset,
            "coordinate_space": "canonical_1024_pixels",
            "established_after_edit": True,
            "evidence_type": "source_output_delta_candidate",
            "human_review_status": "pending",
        }
        if completed
        else {
            "status": "not_established_no_output",
            "asset": None,
            "coordinate_space": "canonical_1024_pixels",
            "established_after_edit": True,
            "evidence_type": (
                "no_output_preflight_blocked"
                if attempt_status == "not_started_preflight_blocked"
                else "no_output_attempt_failed"
            ),
            "human_review_status": "not_applicable_no_output",
        }
    )
    output_refs = list(output_assets.values()) if output_assets else []
    return {
        "schema_version": "fhv2_qualification_record_v1",
        "run_id": run_id,
        "sample_id": f"{case['case_id']}-flux1-fill-a{attempt_index}",
        "part": 6,
        "history_label": "inpaint_pixel_local",
        "sample_role": "qualification_only",
        "quota_credit": 0,
        "formal_admission": False,
        "pilot_outputs_promoted": False,
        "semantic_plan_id": None,
        "qualification_cell_id": qualification_cell_id(cell),
        "qualification_cell": cell,
        "recipe": {
            "recipe_version": recipe_version,
            "model_id": P6_MODEL_ID,
            "model_revision": P6_REVISION,
            "pipeline": P6_PIPELINE,
            "prompt": prompt,
            "negative_prompt": None,
            "seed": seed,
            "mask_workflow": case["mask_recipe"]["workflow"],
            "preprocess": {
                "canvas": [1024, 1024],
                "normalization": "PIL.ImageOps.fit_LANCZOS_center_0.5_0.5",
                "mask_mode": "white_is_edit",
                "semantic_instance_asset_id": semantic_asset["asset_id"],
                "num_inference_steps": steps,
                "guidance_scale": guidance,
                "strength": strength,
                "max_sequence_length": max_sequence_length,
                "torch_dtype": "bfloat16",
                "offload": "diffusers.enable_model_cpu_offload",
            },
            "postprocess": {
                "outside_M_exact_restoration": True,
                "detector_view": "896x896_lossless_png_LANCZOS",
                "S": "source_output_delta_candidate_pending_human_review",
            },
            "codec_path": "lossless_png_1024_master_to_lossless_png_896_detector",
            "operation_contract": case["operation_contract"],
        },
        "admission_status": (
            "pending_blinded_human_qualification"
            if completed and mask_status == "pass"
            else "diagnostic_rejected"
        ),
        "component_admission": {
            "mask_machine_pass": gate(mask_status, [case["M_overlay_ref"]]),
            "portable_component_pass": gate("not_evaluated"),
            "full_sample_pass": gate("not_evaluated"),
        },
        "visual_gates": {},
        "layers": {
            "M_causal": {
                "asset": mask_asset,
                "coordinate_space": "canonical_1024_pixels",
                "frozen_before_edit": True,
            },
            "S": s_layer,
        },
        "upstream_components": [],
        "vlm": {
            "mode": "shadow_only",
            "admission_authority": "none",
            "machine_pass_may_reduce_human_review": False,
        },
        "rights": rights_from_preflight(preflight),
        "gate_evidence_refs": evidence_refs,
        "attempt": {
            "attempt_id": f"{case['case_id']}:flux1-fill:a{attempt_index}",
            "attempt_index": attempt_index,
            "status": attempt_status,
            "source_assets": [source_asset],
            "mask_assets": [semantic_asset, mask_asset],
            "output_assets": output_refs,
            "failure_code": failure_code,
            "recorded_at": utc_now(),
        },
    }


def make_contact_sheet(root: Path, cases: list[dict[str, Any]]) -> str:
    roles = ("source", "M_overlay", "raw", "restored", "delta", "S_overlay")
    tile = 210
    row_height = tile + 44
    sheet = Image.new("RGB", (len(roles) * tile, max(1, len(cases)) * row_height), "white")
    draw = ImageDraw.Draw(sheet)
    for row, case in enumerate(cases):
        for column, role in enumerate(roles):
            ref = case.get("evidence", {}).get(role)
            if ref:
                image = Image.open(root / ref).convert("RGB")
            else:
                image = Image.new("RGB", (tile, tile), (235, 235, 235))
                ImageDraw.Draw(image).text((8, 8), "NO OUTPUT", fill="black")
            image.thumbnail((tile, tile), Image.Resampling.LANCZOS)
            x = column * tile + (tile - image.width) // 2
            y = row * row_height + (tile - image.height) // 2
            sheet.paste(image, (x, y))
        y = row * row_height + tile + 3
        draw.text((3, y), f"{case['case_id']} | {case['operation_family']} | source / M / raw / restored / delta / S-candidate", fill="black")
        draw.text((3, y + 16), f"model={case['model_status']} mask={case['mask_machine_gate']} raw_spill={case.get('outside_metrics', {}).get('raw_outside_changed_pixel_count')}", fill="black")
    path = root / "reports" / "p6_flux1_fill_four_operation_contact_sheet.png"
    save_png(path, sheet)
    return str(path.relative_to(root))


def model_inventory(model_path: Path) -> dict[str, Any]:
    files = [path for path in model_path.rglob("*") if path.is_file()]
    return {
        "path": str(model_path),
        "file_count": len(files),
        "bytes": sum(path.stat().st_size for path in files),
        "model_index_sha256": sha256_file(model_path / "model_index.json"),
        "duplicate_single_file_checkpoint_present": (model_path / "flux1-fill-dev.safetensors").is_file(),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run four quota-zero P6 FLUX.1 Fill smoke cells.")
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--preflight", type=Path, required=True)
    parser.add_argument("--recipe-contract", type=Path, required=True)
    parser.add_argument("--model-path", type=Path, required=True)
    parser.add_argument("--schema", type=Path, required=True)
    parser.add_argument("--gpu", type=int, default=0)
    parser.add_argument("--steps", type=int, default=28)
    parser.add_argument("--max-sequence-length", type=int, default=256)
    parser.add_argument("--seed-base", type=int, default=202607270610)
    args = parser.parse_args()
    root = ensure_run_root(args.root, args.run_id)
    trace_path = root / "results" / "p6_flux1_fill_smoke_trace.json"
    if trace_path.exists():
        raise FileExistsError(trace_path)
    manifest = load_json(args.manifest)
    recipe_payload = load_json(args.recipe_contract)
    recipes = operation_recipe_map(recipe_payload)
    preflight = load_json(args.preflight)
    if preflight.get("hub", {}).get("resolved_revision") != P6_REVISION:
        raise RuntimeError("preflight does not resolve the frozen FLUX revision")
    if not preflight.get("gated_access", {}).get("approved"):
        raise RuntimeError("preflight does not confirm gated access")
    model_path = args.model_path.resolve()
    if not (model_path / "model_index.json").is_file():
        raise FileNotFoundError(model_path / "model_index.json")
    schema = load_json(args.schema)
    schema_validator = Draft202012Validator(schema, format_checker=FormatChecker())

    from diffusers import FluxFillPipeline

    torch.cuda.set_device(args.gpu)
    load_started = time.perf_counter()
    pipe = FluxFillPipeline.from_pretrained(
        model_path,
        local_files_only=True,
        torch_dtype=torch.bfloat16,
    )
    pipe.enable_model_cpu_offload(gpu_id=args.gpu)
    if hasattr(pipe.vae, "enable_slicing"):
        pipe.vae.enable_slicing()
    if hasattr(pipe.vae, "enable_tiling"):
        pipe.vae.enable_tiling()
    pipe.set_progress_bar_config(disable=False)
    load_seconds = time.perf_counter() - load_started

    cases: list[dict[str, Any]] = []
    records: list[str] = []
    for index, case in enumerate(manifest["cases"]):
        case_id = case["case_id"]
        operation = case["operation_family"]
        frozen_recipe = recipes[operation]
        if case.get("recipe_version") != frozen_recipe["recipe_version"]:
            raise RuntimeError(f"manifest recipe mismatch for {operation}")
        operation_contract = case["operation_contract"]
        transition_width = operation_contract["transition_treatment"]["width_px"]
        strength = float(case["strength"])
        guidance = float(case.get("guidance_scale", 30.0))
        seed = args.seed_base + index
        source = load_image(root, case["source_asset"], "RGB")
        semantic = load_image(root, case["semantic_instance_asset"], "L")
        causal = load_image(root, case["M_causal_asset"], "L")
        output_dir = root / "assets" / "p6_outputs" / case_id
        output_dir.mkdir(parents=True, exist_ok=False)
        evidence = {
            "source": case["source_asset"]["path"],
            "M_overlay": case["M_overlay_ref"],
        }
        started_at = utc_now()
        call_started = time.perf_counter()
        output_assets: dict[str, dict[str, Any]] | None = None
        s_asset: dict[str, Any] | None = None
        outside: dict[str, Any] = {}
        delta_stats: dict[str, Any] = {}
        failure_code: str | None = None
        eligibility = operation_contract["target_eligibility"]
        eligible = case["mask_machine_gate"] == "pass" and eligibility["eligible_for_inference"]
        model_status = "not_started_preflight_blocked" if not eligible else "failed"
        if not eligible:
            failure_code = "PRE_INFERENCE_SOURCE_OR_MASK_GATE_REJECTED"
        else:
            try:
                generator = torch.Generator(device="cpu").manual_seed(seed)
                torch.cuda.reset_peak_memory_stats(args.gpu)
                result = pipe(
                    prompt=case["prompt"],
                    image=source,
                    mask_image=causal,
                    height=1024,
                    width=1024,
                    num_inference_steps=args.steps,
                    guidance_scale=guidance,
                    strength=strength,
                    max_sequence_length=args.max_sequence_length,
                    generator=generator,
                )
                raw = result.images[0].convert("RGB")
                restored, transition_alpha = inner_transition_restore(
                    source,
                    raw,
                    causal,
                    transition_width,
                )
                support, high_support, display_support, delta_preview, delta_stats = (
                    delta_candidates(source, restored, causal)
                )
                outside = outside_metrics(source, raw, restored, causal)
                paths = {
                    "raw": output_dir / "raw_model_output_1024.png",
                    "restored": output_dir / "outside_M_restored_1024.png",
                    "detector": output_dir / "detector_view_896.png",
                    "S_candidate": output_dir / "S_candidate_1024.png",
                    "S_high_confidence": output_dir
                    / "S_high_confidence_candidate_1024.png",
                    "delta": output_dir / "delta_preview_1024.png",
                    "S_overlay": output_dir / "S_candidate_overlay.png",
                    "transition_alpha": output_dir / "inner_transition_alpha_1024.png",
                }
                save_png(paths["raw"], raw)
                save_png(paths["restored"], restored)
                save_png(
                    paths["detector"],
                    restored.resize((896, 896), Image.Resampling.LANCZOS),
                )
                save_png(paths["S_candidate"], support)
                save_png(paths["S_high_confidence"], high_support)
                save_png(paths["delta"], delta_preview)
                save_png(
                    paths["S_overlay"],
                    overlay(restored, display_support, (35, 220, 80)),
                )
                save_png(paths["transition_alpha"], transition_alpha)
                output_assets = {
                    "raw": asset_ref(root, paths["raw"], f"{case_id}-raw"),
                    "restored": asset_ref(root, paths["restored"], f"{case_id}-restored"),
                    "detector": asset_ref(root, paths["detector"], f"{case_id}-detector"),
                    "S_candidate": asset_ref(
                        root, paths["S_candidate"], f"{case_id}-S-candidate"
                    ),
                    "S_high_confidence": asset_ref(
                        root,
                        paths["S_high_confidence"],
                        f"{case_id}-S-high-confidence",
                    ),
                    "transition_alpha": asset_ref(
                        root,
                        paths["transition_alpha"],
                        f"{case_id}-transition-alpha",
                    ),
                }
                s_asset = output_assets["S_candidate"]
                evidence.update(
                    {
                        "raw": str(paths["raw"].relative_to(root)),
                        "restored": str(paths["restored"].relative_to(root)),
                        "delta": str(paths["delta"].relative_to(root)),
                        "S_overlay": str(paths["S_overlay"].relative_to(root)),
                        "transition_alpha": str(
                            paths["transition_alpha"].relative_to(root)
                        ),
                    }
                )
                model_status = "completed_diagnostic"
            except Exception as exc:
                failure_code = f"INFERENCE_ERROR:{type(exc).__name__}:{exc}"
                (root / "logs" / f"{case_id}_inference_error.txt").write_text(
                    failure_code + "\n", encoding="utf-8"
                )
        elapsed = time.perf_counter() - call_started
        record = build_record(
            root=root,
            run_id=args.run_id,
            case=case,
            preflight=preflight,
            source_asset=case["source_asset"],
            semantic_asset=case["semantic_instance_asset"],
            mask_asset=case["M_causal_asset"],
            attempt_index=1,
            prompt=case["prompt"],
            seed=seed,
            steps=args.steps,
            guidance=guidance,
            strength=strength,
            max_sequence_length=args.max_sequence_length,
            output_assets=output_assets,
            S_asset=s_asset,
            evidence_refs=sorted(set(evidence.values())),
            failure_code=failure_code,
            attempt_status=model_status,
        )
        errors = [error.message for error in schema_validator.iter_errors(record)]
        errors.extend(validate_qualification_record(record, semantic_plans={}, root=root))
        record_path = root / "records" / f"{record['sample_id']}.json"
        write_json(record_path, record)
        records.append(str(record_path.relative_to(root)))
        ledger_row = {
            "schema_version": "fhv2_qualification_attempt_ledger_v1",
            "run_id": args.run_id,
            "attempt_id": record["attempt"]["attempt_id"],
            "attempt_index": 1,
            "stage": "p6_flux1_fill_four_operation_smoke",
            "status": model_status,
            "failure_code": failure_code,
            "quota_credit": 0,
            "formal_admission": False,
            "operation_family": operation,
            "qualification_cell_id": record["qualification_cell_id"],
            "record_ref": str(record_path.relative_to(root)),
            "source_sha256": case["source_asset"]["sha256"],
            "M_causal_sha256": case["M_causal_asset"]["sha256"],
            "output_hashes": {name: asset["sha256"] for name, asset in (output_assets or {}).items()},
            "model_id": P6_MODEL_ID,
            "model_revision": P6_REVISION,
            "pipeline": P6_PIPELINE,
            "recipe_version": case["recipe_version"],
            "prompt_contract_version": operation_contract["prompt_contract_version"],
            "mask_contract_version": operation_contract["mask_contract_version"],
            "method": operation_contract["method"],
            "prompt": case["prompt"],
            "seed": seed,
            "steps": args.steps,
            "guidance_scale": guidance,
            "strength": strength,
            "max_sequence_length": args.max_sequence_length,
            "torch_dtype": "bfloat16",
            "offload": "diffusers.enable_model_cpu_offload",
            "elapsed_seconds": elapsed,
            "record_validation_errors": errors,
            "recorded_at": utc_now(),
        }
        append_jsonl(root / "attempts" / "attempt_ledger.jsonl", [ledger_row])
        case_result = {
            "case_id": case_id,
            "root_id": case["root_id"],
            "operation_family": operation,
            "recipe_version": case["recipe_version"],
            "qualification_cell_id": record["qualification_cell_id"],
            "mask_machine_gate": case["mask_machine_gate"],
            "model_status": model_status,
            "failure_code": failure_code,
            "outside_metrics": outside,
            "S_candidate_stats": delta_stats,
            "evidence": evidence,
            "record_ref": str(record_path.relative_to(root)),
            "record_validation_errors": errors,
            "runtime": {
                "started_at": started_at,
                "elapsed_seconds": elapsed,
                "peak_cuda_allocated_bytes": int(torch.cuda.max_memory_allocated(args.gpu)),
                "peak_cuda_reserved_bytes": int(torch.cuda.max_memory_reserved(args.gpu)),
            },
            "visual_operation_verdict": "pending_blinded_human_review",
            "quota_credit": 0,
            "formal_admission": False,
        }
        write_json(root / "results" / "p6_cases" / f"{case_id}.json", case_result)
        cases.append(case_result)
        print(json.dumps({"case_id": case_id, "status": model_status, "elapsed_seconds": elapsed, "failure_code": failure_code}), flush=True)

    contact_sheet = make_contact_sheet(root, cases)
    trace = {
        "schema_version": "fhv2_p6_flux1_fill_smoke_trace_v1",
        "run_id": args.run_id,
        "quota_credit": 0,
        "formal_admission": False,
        "production_admission_granted": False,
        "model": {
            "model_id": P6_MODEL_ID,
            "revision": P6_REVISION,
            "pipeline": P6_PIPELINE,
            "inventory": model_inventory(model_path),
        },
        "recipe_versions": {
            operation: recipes[operation]["recipe_version"]
            for operation in sorted(P6_OPERATIONS)
        },
        "operation_recipe_contract_sha256": sha256_file(args.recipe_contract.resolve()),
        "operations": sorted(P6_OPERATIONS),
        "runtime": {
            "host": platform.node(),
            "python": platform.python_version(),
            "torch": torch.__version__,
            "diffusers": package_version("diffusers"),
            "transformers": package_version("transformers"),
            "accelerate": package_version("accelerate"),
            "device": f"cuda:{args.gpu}",
            "gpu_name": torch.cuda.get_device_name(args.gpu),
            "model_load_seconds": load_seconds,
        },
        "cases": cases,
        "contact_sheet": contact_sheet,
        "records": records,
        "finished_at": utc_now(),
    }
    write_json(trace_path, trace)
    report = [
        "# P6 FLUX.1 Fill 四操作 quota-zero smoke",
        "",
        f"- Run: `{args.run_id}`",
        f"- Model: `{P6_MODEL_ID}@{P6_REVISION}`",
        f"- Pipeline: `{P6_PIPELINE}`; four operation-specific recipes.",
        "- 本轮仅 qualification smoke：`quota_credit=0`，不授予 production admission。",
        "- `M_causal` 在编辑前冻结；`S` 仅为 source/output delta candidate，仍待盲态人工复核。",
        "- outside-M exact restoration 是单元测试覆盖的构造不变量；逐例只记录 raw model spill。",
        "",
        "| Operation | Recipe | Mask gate | Model | Raw outside-M spill | Raw-low S candidate | Record validation |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for case in cases:
        report.append(
            "| {operation_family} | {recipe_version} | {mask_machine_gate} | {model_status} | {outside} | {s_pixels} | {validation} |".format(
                **case,
                outside=case.get("outside_metrics", {}).get(
                    "raw_outside_changed_pixel_count", "n/a"
                ),
                s_pixels=case.get("S_candidate_stats", {}).get(
                    "low_candidate_pixels", "n/a"
                ),
                validation="pass" if not case["record_validation_errors"] else "fail",
            )
        )
    report.extend(
        [
            "",
            f"Contact sheet: `{contact_sheet}`",
            "",
            "当前结论只能回答 recipe 是否可执行以及工程 gate 是否闭合；operation correctness、atomicity、collateral change 和最终 GO/NO-GO 仍需逐例视觉复核。",
        ]
    )
    (root / "reports" / "P6_FLUX1_FILL_SMOKE_REPORT_zh.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    del pipe
    gc.collect()
    torch.cuda.empty_cache()
    invalid = [case["case_id"] for case in cases if case["record_validation_errors"]]
    print(json.dumps({"trace": str(trace_path), "contact_sheet": contact_sheet, "invalid_records": invalid}))
    return 0 if not invalid else 1


if __name__ == "__main__":
    raise SystemExit(main())
