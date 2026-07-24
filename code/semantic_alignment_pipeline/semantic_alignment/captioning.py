from __future__ import annotations

import csv
import importlib.util
import json
import math
import re
from pathlib import Path
from typing import Any

import numpy as np

from .io import read_jsonl, write_json, write_jsonl


PRODUCTION_GENERATORS = [
    "gen_flux1_dev_001",
    "gen_qwen_image_2512_001",
    "gen_z_image_001",
    "gen_sd35_medium_001",
    "gen_sd35_large_001",
]


def _normalize(values: np.ndarray) -> np.ndarray:
    return values / np.maximum(np.linalg.norm(values, axis=1, keepdims=True), 1e-12)


def build_caption_anchor_manifest(
    camera_manifest_path: Path,
    camera_embeddings_path: Path,
    assignments_path: Path,
    cluster_summary_path: Path,
    output_path: Path,
    *,
    outputs_per_anchor: int = 20,
    anchors_per_cluster: int | None = None,
    embedding_space_label: str = "unspecified",
    cluster_seed: int | None = None,
) -> dict[str, Any]:
    if outputs_per_anchor < 1:
        raise ValueError("outputs_per_anchor must be at least 1")
    if anchors_per_cluster is not None and anchors_per_cluster < 1:
        raise ValueError("anchors_per_cluster must be at least 1")
    camera_records = read_jsonl(camera_manifest_path)
    embeddings = np.asarray(np.load(camera_embeddings_path, mmap_mode="r"), dtype=np.float32)
    if len(camera_records) != len(embeddings):
        raise ValueError("camera manifest and embedding counts differ")
    assignments = {record["image_id"]: record for record in read_jsonl(assignments_path)}
    with cluster_summary_path.open("r", encoding="utf-8", newline="") as handle:
        summaries = {int(row["cluster_id"]): row for row in csv.DictReader(handle)}

    valid = np.isfinite(embeddings).all(axis=1)
    valid &= np.linalg.norm(np.nan_to_num(embeddings), axis=1) > 1e-8
    values = _normalize(embeddings[valid])
    valid_records = [record for index, record in enumerate(camera_records) if valid[index]]
    records_by_cluster: dict[int, list[int]] = {}
    for index, record in enumerate(valid_records):
        assignment = assignments.get(record["image_id"])
        if assignment:
            records_by_cluster.setdefault(int(assignment["cluster_id"]), []).append(index)

    output: list[dict[str, Any]] = []
    for cluster in sorted(summaries):
        shortfall = int(summaries[cluster]["shortfall"])
        if shortfall <= 0 and anchors_per_cluster is None:
            continue
        members = records_by_cluster.get(cluster, [])
        if anchors_per_cluster is not None and not members:
            raise ValueError(f"cluster {cluster} has no camera members")
        needed = (
            min(anchors_per_cluster, len(members))
            if anchors_per_cluster is not None
            else math.ceil(shortfall / outputs_per_anchor)
        )
        if len(members) < needed:
            raise ValueError(f"cluster {cluster} has {len(members)} members but needs {needed} anchors")
        members.sort(
            key=lambda index: (
                -float(assignments[valid_records[index]["image_id"]]["cluster_similarity"]),
                valid_records[index]["image_id"],
            )
        )
        # Avoid extreme boundary samples, then use k-center selection for within-cluster diversity.
        pool_size = max(needed, math.ceil(len(members) * 0.8))
        pool = members[:pool_size]
        selected = [pool[0]]
        minimum_distance = 1.0 - values[pool] @ values[pool[0]]
        while len(selected) < needed:
            for chosen in selected:
                local = 1.0 - values[pool] @ values[chosen]
                minimum_distance = np.minimum(minimum_distance, local)
            for chosen in selected:
                minimum_distance[pool.index(chosen)] = -1.0
            selected.append(pool[int(np.argmax(minimum_distance))])
        for anchor_number, index in enumerate(selected, start=1):
            source = valid_records[index]
            output.append(
                {
                    "caption_anchor_id": f"raise-c{cluster:02d}-a{anchor_number:03d}",
                    "cluster_id": cluster,
                    "cluster_shortfall": shortfall,
                    "outputs_per_anchor": outputs_per_anchor,
                    "image_id": source["image_id"],
                    "image_path": source["image_path"],
                    "width": source.get("width"),
                    "height": source.get("height"),
                    "native_tags": source.get("native_tags") or [],
                    "camera_model": source.get("camera_model"),
                    "cluster_similarity": float(assignments[source["image_id"]]["cluster_similarity"]),
                    "semantic_reference_dataset": "RAISE",
                    "semantic_reference_count": len(camera_records),
                    "semantic_embedding_space": embedding_space_label,
                    "semantic_cluster_count": len(summaries),
                    "semantic_cluster_seed": cluster_seed,
                    "semantic_anchor_policy": (
                        f"central80_kcenter_fixed_{anchors_per_cluster}"
                        if anchors_per_cluster is not None
                        else f"central80_kcenter_outputs_per_{outputs_per_anchor}"
                    ),
                }
            )
    write_jsonl(output_path, output)
    return {
        "records": len(output),
        "clusters": len({record["cluster_id"] for record in output}),
        "outputs_per_anchor": outputs_per_anchor,
        "anchors_per_cluster": anchors_per_cluster,
        "embedding_space_label": embedding_space_label,
        "cluster_seed": cluster_seed,
        "output": str(output_path),
    }


def _json_object(text: str) -> dict[str, Any]:
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.IGNORECASE)
    try:
        value = json.loads(cleaned)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
        if not match:
            raise
        value = json.loads(match.group(0))
    if not isinstance(value, dict) or not str(value.get("caption", "")).strip():
        raise ValueError("caption response is not a JSON object with a caption")
    return value


def caption_anchors(
    anchor_manifest_path: Path,
    output_path: Path,
    *,
    model_path: Path,
    device: str = "cuda",
    max_new_tokens: int = 180,
    batch_size: int = 4,
) -> dict[str, Any]:
    try:
        import torch
        from PIL import Image, ImageOps
        from transformers import AutoProcessor, Qwen3VLForConditionalGeneration
    except ImportError as exc:
        raise RuntimeError("captioning requires torch, Pillow, and Qwen3-VL support") from exc

    anchors = read_jsonl(anchor_manifest_path)
    completed = {
        record["caption_anchor_id"]: record
        for record in (read_jsonl(output_path) if output_path.is_file() else [])
    }
    for anchor in anchors:
        anchor_id = anchor["caption_anchor_id"]
        if anchor_id in completed:
            completed[anchor_id] = {**completed[anchor_id], **anchor}
    pending = [
        anchor
        for anchor in anchors
        if completed.get(anchor["caption_anchor_id"], {}).get("caption_status") != "complete"
    ]
    if not pending:
        failed = sum(record.get("caption_status") != "complete" for record in completed.values())
        write_jsonl(output_path, (completed[key] for key in sorted(completed)))
        return {"records": len(completed), "failed": failed, "output": str(output_path)}
    if batch_size < 1:
        raise ValueError("batch_size must be at least 1")

    model_kwargs = {
        "dtype": torch.bfloat16,
        "local_files_only": True,
    }
    if importlib.util.find_spec("accelerate") is not None:
        model = Qwen3VLForConditionalGeneration.from_pretrained(
            model_path,
            device_map={"": device},
            **model_kwargs,
        )
    else:
        model = Qwen3VLForConditionalGeneration.from_pretrained(model_path, **model_kwargs)
        model.to(device)
    model.eval()
    processor = AutoProcessor.from_pretrained(model_path, local_files_only=True)
    instruction = (
        "Describe the visible photographic content for constructing a semantically matched "
        "text-to-image prompt. Return one compact JSON object only with keys caption, scene_type, "
        "main_subjects, lighting, composition, and photographic_challenges. The caption must be one "
        "literal English sentence. Describe only visible content, do not identify people, do not "
        "transcribe private text, and do not mention image quality or whether the image is real."
    )

    def generate_texts(conversations: list[list[dict[str, Any]]]) -> list[str]:
        inputs = processor.apply_chat_template(
            conversations,
            tokenize=True,
            add_generation_prompt=True,
            return_dict=True,
            return_tensors="pt",
            processor_kwargs={"padding": True},
        ).to(model.device)
        with torch.inference_mode():
            generated = model.generate(**inputs, max_new_tokens=max_new_tokens, do_sample=False)
        trimmed = [out[len(original) :] for original, out in zip(inputs.input_ids, generated)]
        return processor.batch_decode(
            trimmed, skip_special_tokens=True, clean_up_tokenization_spaces=False
        )

    for offset in range(0, len(pending), batch_size):
        batch = pending[offset : offset + batch_size]
        work: list[tuple[dict[str, Any], Any, list[dict[str, Any]]]] = []
        for anchor in batch:
            anchor_id = anchor["caption_anchor_id"]
            try:
                with Image.open(anchor["image_path"]) as source:
                    image = ImageOps.exif_transpose(source).convert("RGB")
                if not anchor.get("width") or not anchor.get("height"):
                    anchor = {
                        **anchor,
                        "width": image.width,
                        "height": image.height,
                    }
                image.thumbnail((896, 896))
                messages = [
                    {
                        "role": "user",
                        "content": [
                            {"type": "image", "image": image},
                            {"type": "text", "text": instruction},
                        ],
                    }
                ]
                work.append((anchor, image, messages))
            except Exception as exc:
                completed[anchor_id] = {
                    **anchor,
                    "caption_status": "failed",
                    "caption_model": str(model_path),
                    "caption_error": f"{type(exc).__name__}: {exc}",
                }

        generated_texts: list[str | Exception] = []
        if work:
            try:
                generated_texts = generate_texts([messages for _, _, messages in work])
            except Exception:
                if torch.cuda.is_available():
                    torch.cuda.empty_cache()
                for _, _, messages in work:
                    try:
                        generated_texts.append(generate_texts([messages])[0])
                    except Exception as exc:
                        generated_texts.append(exc)
                        if torch.cuda.is_available():
                            torch.cuda.empty_cache()

        for (anchor, image, _), result in zip(work, generated_texts):
            anchor_id = anchor["caption_anchor_id"]
            try:
                if isinstance(result, Exception):
                    raise result
                parsed = _json_object(result)
                completed[anchor_id] = {
                    **anchor,
                    "caption_status": "complete",
                    "caption_model": str(model_path),
                    "caption": str(parsed["caption"]).strip(),
                    "scene_type": parsed.get("scene_type"),
                    "main_subjects": parsed.get("main_subjects") or [],
                    "lighting": parsed.get("lighting"),
                    "composition": parsed.get("composition"),
                    "photographic_challenges": parsed.get("photographic_challenges") or [],
                    "raw_caption_response": result,
                }
            except Exception as exc:
                completed[anchor_id] = {
                    **anchor,
                    "caption_status": "failed",
                    "caption_model": str(model_path),
                    "caption_error": f"{type(exc).__name__}: {exc}",
                }
            finally:
                image.close()
        write_jsonl(output_path, (completed[key] for key in sorted(completed)))
    failed = sum(record.get("caption_status") != "complete" for record in completed.values())
    return {"records": len(completed), "failed": failed, "output": str(output_path)}


def build_prompt_catalog_from_captions(
    captions_path: Path,
    prompts_path: Path,
    routes_path: Path,
    *,
    catalog_id: str = "raise_aligned_photo_v1_20260719",
) -> dict[str, Any]:
    captions = read_jsonl(captions_path)
    prompts: list[dict[str, Any]] = []
    routes: dict[str, dict[str, str]] = {}
    for record in captions:
        if record.get("caption_status") != "complete":
            continue
        anchor_id = record["caption_anchor_id"]
        cluster = int(record["cluster_id"])
        caption = str(record["caption"]).strip().rstrip(".")
        lighting = str(record.get("lighting") or "ordinary available light").strip()
        composition = str(record.get("composition") or "a natural viewpoint").strip()
        full = (
            f"Create a natural, unstaged camera photograph showing {caption}. "
            f"Use {lighting} and {composition}. Keep ordinary imperfections, realistic materials, "
            "plausible spatial relationships, and documentary photographic rendering."
        )
        short = f"A natural camera photograph showing {caption}, with {lighting} and {composition}."
        negative = (
            "illustration, painting, CGI, 3D render, vector graphic, poster, collage, watermark, "
            "fantasy stylization, excessive HDR, oversmoothed surfaces"
        )
        width = int(record.get("width") or 4)
        height = int(record.get("height") or 3)
        if height > width:
            resolution, ratio, orientation = [768, 1024], "3:4", "portrait_locked"
        else:
            resolution, ratio, orientation = [1024, 768], "4:3", "landscape_locked"
        variant_id = f"pv_{anchor_id}_base"
        prompts.append(
            {
                "prompt_catalog_id": catalog_id,
                "prompt_template_id": f"pt_{anchor_id}",
                "prompt_variant_id": variant_id,
                "prompt_group_id": f"pgrp_{anchor_id}",
                "prompt_family": "raise_camera_aligned",
                "visual_domain": "photographic_raise_aligned",
                "prompt_language": "en",
                "prompt_text": full,
                "negative_prompt_text": negative,
                "prompt_constraint_strength": "high",
                "text_rendering_expected": False,
                "requested_aspect_ratio": ratio,
                "requested_resolution": resolution,
                "camera_anchor_module": f"RAISE_cluster_{cluster:02d}",
                "camera_anchor_card_id": f"RAISE_C{cluster:02d}",
                "content_anchor_variant_id": anchor_id,
                "prompt_slot_variant": "RAISE_semantic_anchor",
                "view_geometry_bucket": "base",
                "distance_bucket": "medium",
                "lens_feel_bucket": "normal",
                "exposure_feel_bucket": "normal",
                "orientation_policy": orientation,
                "slot_alignment_confidence": "semantic_cluster",
                "render_style_family": "photographic",
                "shortcut_risk_tag": "low",
                "content_density_bucket": "medium",
                "generator_ids": PRODUCTION_GENERATORS,
                "semantic_cluster_id": cluster,
                "source_raise_image_id": record["image_id"],
                "caption_anchor_id": anchor_id,
                "semantic_reference_dataset": record.get("semantic_reference_dataset", "RAISE"),
                "semantic_reference_count": record.get("semantic_reference_count"),
                "semantic_embedding_space": record.get("semantic_embedding_space"),
                "semantic_cluster_count": record.get("semantic_cluster_count"),
                "semantic_cluster_seed": record.get("semantic_cluster_seed"),
                "semantic_anchor_policy": record.get("semantic_anchor_policy"),
                "semantic_caption_model": record.get("caption_model"),
            }
        )
        routes[variant_id] = {
            "prompt_en_short": short,
            "prompt_en_full": full,
            "negative_prompt_en_short": negative,
            "negative_prompt_en_full": negative,
        }
    write_jsonl(prompts_path, prompts)
    write_json(
        routes_path,
        {
            "schema_version": "ai_prompt_route_catalog_v1",
            "route_catalog_id": f"{catalog_id}_routes_en_v1",
            "routes": routes,
        },
    )
    return {
        "prompts": len(prompts),
        "prompts_path": str(prompts_path),
        "routes_path": str(routes_path),
    }


def select_fill_tasks(
    tasks_path: Path,
    cluster_summary_path: Path,
    output_path: Path,
) -> dict[str, Any]:
    tasks = read_jsonl(tasks_path)
    with cluster_summary_path.open("r", encoding="utf-8", newline="") as handle:
        shortfalls = {int(row["cluster_id"]): int(row["shortfall"]) for row in csv.DictReader(handle)}
    selected: list[dict[str, Any]] = []
    by_cluster: dict[int, list[dict[str, Any]]] = {}
    for task in tasks:
        by_cluster.setdefault(int(task["semantic_cluster_id"]), []).append(task)
    for cluster, needed in sorted(shortfalls.items()):
        if needed <= 0:
            continue
        available = by_cluster.get(cluster, [])
        if len(available) < needed:
            raise ValueError(f"cluster {cluster} needs {needed} fill tasks but has {len(available)}")
        available.sort(
            key=lambda task: (
                int(task.get("seed_index_in_group") or 0),
                str(task.get("caption_anchor_id") or ""),
                str(task.get("generator_id") or ""),
                str(task["task_id"]),
            )
        )
        per_generator: dict[str, list[dict[str, Any]]] = {}
        for task in available:
            per_generator.setdefault(str(task["generator_id"]), []).append(task)
        offsets = {generator: 0 for generator in per_generator}
        generators = sorted(per_generator)
        chosen: list[dict[str, Any]] = []
        while len(chosen) < needed:
            progressed = False
            for generator in generators:
                offset = offsets[generator]
                if offset < len(per_generator[generator]) and len(chosen) < needed:
                    chosen.append(per_generator[generator][offset])
                    offsets[generator] += 1
                    progressed = True
            if not progressed:
                break
        selected.extend(chosen)
    write_jsonl(output_path, selected)
    return {
        "records": len(selected),
        "clusters": len({int(task["semantic_cluster_id"]) for task in selected}),
        "output": str(output_path),
    }
