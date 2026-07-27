from __future__ import annotations

import hashlib
import importlib.util
import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

import numpy as np

from .group_prototypes import canonical_sha256
from .io import read_jsonl, sha256_file, write_json, write_jsonl


REVIEW_MANIFEST_SCHEMA = "raise_fivek_semantic_review_manifest_v1"
REVIEW_ANCHOR_SCHEMA = "raise_fivek_semantic_review_anchor_v1"
CLUSTER_SUMMARY_SCHEMA = "raise_fivek_machine_cluster_summary_v1"
REVIEW_REPORT_SCHEMA = "raise_fivek_semantic_review_report_v1"
CANDIDATE_CATALOG_SCHEMA = "raise_fivek_semantic_cluster_catalog_candidate_v1"
CANDIDATE_CATALOG_REPORT_SCHEMA = (
    "raise_fivek_semantic_cluster_catalog_candidate_report_v1"
)
PLAN_BUNDLE_SCHEMA = "raise_fivek_semantic_plan_bundle_v1"
REPRESENTATIVE_SCHEMA = "raise_fivek_semantic_representative_v1"
EMBEDDING_MANIFEST_SCHEMA = "semantic_embedding_input_manifest_v1"
SOURCES = ("fivek", "raise")

SUMMARY_INSTRUCTION = (
    "These images are nearest examples from one semantic group in a visual-content "
    "space. Summarize only their shared visible subject matter, activities, setting, "
    "lighting, and composition. The examples may be diverse; state that clearly rather "
    "than inventing a narrow theme. Return one compact JSON object only with keys "
    "semantic_summary, scene_types, main_subjects, activities, settings, lighting, "
    "composition, multimodal, diversity_notes, and confidence. semantic_summary and "
    "diversity_notes must be short English strings; the six plural content fields must "
    "be arrays of short English strings; multimodal must be a boolean; confidence must "
    "be high, medium, or low. Discuss visible content only and omit technical appearance "
    "and provenance."
)

FORBIDDEN_SUMMARY_PATTERNS = tuple(
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        r"\bdataset\b",
        r"\bsplit\b",
        r"\bdevice\b",
        r"\bphone\b",
        r"\bsmartphone\b",
        r"\bdslr\b",
        r"\braw\b",
        r"\bjpeg\b",
        r"\bisp\b",
        r"\breal\b",
        r"\bgenerated\b",
        r"\bsynthetic\b",
        r"\bai[- ]generated\b",
        r"\bquality\b",
        r"\bcompression\b",
        r"\bnoise\b",
        r"\bsharpness\b",
        r"\bwhite balance\b",
    )
)

DEMOGRAPHIC_REVIEW_PATTERN = re.compile(
    r"\b(ages?|children|elderly|ethnic(?:ity|ities)?|gender|girls?|boys?|men|women|"
    r"nationalit(?:y|ies)|race|religio(?:n|us))\b",
    re.IGNORECASE,
)


def _json_object(text: str) -> dict[str, Any]:
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.IGNORECASE)
    try:
        value = json.loads(cleaned)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
        if not match:
            raise
        value = json.loads(match.group(0))
    if not isinstance(value, dict):
        raise ValueError("cluster-summary response is not a JSON object")
    return value


def _short_string(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"cluster-summary field is not a non-empty string: {field}")
    return value.strip()


def _string_list(value: Any, field: str) -> list[str]:
    if not isinstance(value, list) or any(
        not isinstance(item, str) or not item.strip() for item in value
    ):
        raise ValueError(f"cluster-summary field is not a string list: {field}")
    return [item.strip() for item in value]


def parse_cluster_summary(text: str) -> dict[str, Any]:
    value = _json_object(text)
    expected = {
        "semantic_summary",
        "scene_types",
        "main_subjects",
        "activities",
        "settings",
        "lighting",
        "composition",
        "multimodal",
        "diversity_notes",
        "confidence",
    }
    if set(value) != expected:
        raise ValueError("cluster-summary response fields differ")
    parsed = {
        "semantic_summary": _short_string(value["semantic_summary"], "semantic_summary"),
        "scene_types": _string_list(value["scene_types"], "scene_types"),
        "main_subjects": _string_list(value["main_subjects"], "main_subjects"),
        "activities": _string_list(value["activities"], "activities"),
        "settings": _string_list(value["settings"], "settings"),
        "lighting": _string_list(value["lighting"], "lighting"),
        "composition": _string_list(value["composition"], "composition"),
        "multimodal": value["multimodal"],
        "diversity_notes": _short_string(value["diversity_notes"], "diversity_notes"),
        "confidence": _short_string(value["confidence"], "confidence").lower(),
    }
    if not isinstance(parsed["multimodal"], bool):
        raise ValueError("cluster-summary multimodal field is not boolean")
    if parsed["confidence"] not in {"high", "medium", "low"}:
        raise ValueError("cluster-summary confidence is unsupported")
    visible_text = json.dumps(parsed, ensure_ascii=False, sort_keys=True)
    violations = sorted(
        {pattern.pattern for pattern in FORBIDDEN_SUMMARY_PATTERNS if pattern.search(visible_text)}
    )
    if violations:
        raise ValueError(f"cluster-summary contains forbidden provenance terms: {violations}")
    return parsed


def _load_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"invalid JSON input: {path}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"JSON input is not an object: {path}")
    return value


def _validate_plan_bundle(plan_dir: Path) -> tuple[dict[str, Any], dict[str, Path]]:
    bundle_path = plan_dir / "bundle_manifest.json"
    if not bundle_path.is_file():
        raise FileNotFoundError(f"semantic plan bundle is missing: {bundle_path}")
    bundle = _load_json(bundle_path)
    if bundle.get("schema_version") != PLAN_BUNDLE_SCHEMA or bundle.get("status") != "complete":
        raise ValueError("semantic plan bundle is not complete")
    if bundle.get("quota_created") is not False or bundle.get("generation_plan_created") is not False:
        raise ValueError("semantic review requires a pre-quota semantic plan")
    outputs = bundle.get("outputs")
    if not isinstance(outputs, dict) or not outputs:
        raise ValueError("semantic plan bundle has no outputs")
    paths: dict[str, Path] = {}
    for name, identity in outputs.items():
        if not isinstance(identity, dict):
            raise ValueError("semantic plan output identity is malformed")
        path = plan_dir / str(identity.get("path") or "")
        if (
            not path.is_file()
            or path.stat().st_size != identity.get("size_bytes")
            or sha256_file(path) != identity.get("sha256")
        ):
            raise ValueError(f"semantic plan output differs from bundle: {name}")
        paths[name] = path
    return bundle, paths


def build_semantic_review_manifest(
    plan_dir: Path,
    embedding_manifest_path: Path,
    output_path: Path,
    report_path: Path,
    *,
    expected_clusters: int = 64,
    overwrite: bool = False,
) -> dict[str, Any]:
    if expected_clusters < 1:
        raise ValueError("expected_clusters must be positive")
    outputs = (output_path.resolve(strict=False), report_path.resolve(strict=False))
    if len(set(outputs)) != len(outputs):
        raise ValueError("review manifest output paths must be distinct")
    existing = [path for path in outputs if path.exists()]
    if existing and not overwrite:
        raise FileExistsError(f"review manifest output exists: {existing}")
    plan_dir = plan_dir.expanduser().resolve()
    embedding_manifest_path = embedding_manifest_path.expanduser().resolve()
    bundle, plan_paths = _validate_plan_bundle(plan_dir)
    if not embedding_manifest_path.is_file():
        raise FileNotFoundError(f"embedding manifest is missing: {embedding_manifest_path}")
    embedding_rows = read_jsonl(embedding_manifest_path)
    by_image_id: dict[str, dict[str, Any]] = {}
    for row in embedding_rows:
        image_id = str(row.get("image_id") or "")
        if (
            row.get("schema_version") != EMBEDDING_MANIFEST_SCHEMA
            or not image_id
            or image_id in by_image_id
        ):
            raise ValueError("embedding manifest has invalid or duplicate image IDs")
        by_image_id[image_id] = row
    representative_rows = read_jsonl(plan_paths["representatives"])
    selected = [row for row in representative_rows if row.get("representative_scope") in SOURCES]
    if not selected:
        raise ValueError("semantic plan has no per-source representatives")
    anchors: list[dict[str, Any]] = []
    seen_images: set[str] = set()
    ranks: dict[tuple[int, str], list[int]] = defaultdict(list)
    for representative in selected:
        if representative.get("schema_version") != REPRESENTATIVE_SCHEMA:
            raise ValueError("semantic representative schema differs")
        if (
            representative.get("representative_role") != "audit_only_not_generation_prompt"
            or representative.get("generation_prompt_eligible") is not False
        ):
            raise ValueError("semantic representative is eligible for generation prompts")
        image_id = str(representative.get("lineage_root_id") or "")
        if not image_id or image_id in seen_images:
            raise ValueError("review representatives contain duplicate lineage roots")
        seen_images.add(image_id)
        source = str(representative["representative_scope"])
        cluster = int(representative["cluster_id"])
        rank = int(representative["rank"])
        ranks[(cluster, source)].append(rank)
        source_row = by_image_id.get(image_id)
        if source_row is None:
            raise ValueError(f"representative is absent from embedding manifest: {image_id}")
        if (
            source_row.get("dataset_id") != source
            or source_row.get("split") != representative.get("split")
            or source_row.get("semantic_group_id") != representative.get("semantic_group_id")
        ):
            raise ValueError(f"representative lineage binding differs: {image_id}")
        image_path = Path(str(source_row.get("image_path") or "")).expanduser().resolve()
        if not image_path.is_file():
            raise FileNotFoundError(f"representative proxy is missing: {image_path}")
        proxy_sha256 = str(source_row.get("proxy_sha256") or "")
        if len(proxy_sha256) != 64:
            raise ValueError(f"representative proxy has no SHA-256: {image_id}")
        anchors.append(
            {
                "schema_version": REVIEW_ANCHOR_SCHEMA,
                "review_anchor_id": f"rf-k64-c{cluster:02d}-{source}-r{rank:02d}",
                "cluster_id": cluster,
                "center_rank": rank,
                "dataset_id": source,
                "split": representative["split"],
                "image_id": image_id,
                "semantic_group_id": representative["semantic_group_id"],
                "image_path": str(image_path),
                "proxy_sha256": proxy_sha256,
                "cluster_cosine_similarity": representative[
                    "cluster_cosine_similarity"
                ],
                "model_input_fields": ["image_pixels", "fixed_content_only_instruction"],
                "generation_prompt_eligible": False,
            }
        )
    expected_cluster_ids = set(range(expected_clusters))
    observed_cluster_ids = {row["cluster_id"] for row in anchors}
    if observed_cluster_ids != expected_cluster_ids:
        raise ValueError("review representatives do not cover every semantic cluster")
    for (cluster, source), observed_ranks in ranks.items():
        if sorted(observed_ranks) != list(range(1, len(observed_ranks) + 1)):
            raise ValueError(f"representative ranks are not contiguous: {cluster}/{source}")
    anchors.sort(key=lambda row: (row["cluster_id"], row["center_rank"], row["dataset_id"]))
    write_jsonl(output_path, anchors)
    report = {
        "schema_version": REVIEW_MANIFEST_SCHEMA,
        "status": "complete_candidate_review_manifest",
        "plan_bundle_path": str((plan_dir / "bundle_manifest.json").resolve()),
        "plan_bundle_sha256": sha256_file(plan_dir / "bundle_manifest.json"),
        "plan_output_fingerprint_sha256": bundle["output_fingerprint_sha256"],
        "semantic_representatives_sha256": sha256_file(plan_paths["representatives"]),
        "embedding_manifest_path": str(embedding_manifest_path),
        "embedding_manifest_sha256": sha256_file(embedding_manifest_path),
        "review_manifest_path": str(output_path.resolve()),
        "review_manifest_sha256": sha256_file(output_path),
        "instruction_sha256": hashlib.sha256(SUMMARY_INSTRUCTION.encode("utf-8")).hexdigest(),
        "clusters": expected_clusters,
        "anchors": len(anchors),
        "unique_lineage_roots": len(seen_images),
        "anchors_by_source": dict(sorted(Counter(row["dataset_id"] for row in anchors).items())),
        "anchors_by_split": dict(sorted(Counter(row["split"] for row in anchors).items())),
        "model_input_fields": ["image_pixels", "fixed_content_only_instruction"],
        "metadata_visible_to_model": False,
        "generation_prompt_eligible": False,
        "quota_or_generation_authorized": False,
    }
    write_json(report_path, report)
    return report


def _model_bundle_manifest(model_path: Path) -> tuple[list[dict[str, Any]], str]:
    rows: list[dict[str, Any]] = []
    for path in sorted(model_path.iterdir(), key=lambda item: item.name):
        if path.is_file():
            rows.append(
                {
                    "relative_path": path.name,
                    "size_bytes": path.stat().st_size,
                    "sha256": sha256_file(path),
                }
            )
    if not rows:
        raise ValueError("cluster-summary model bundle is empty")
    return rows, canonical_sha256(rows)


def summarize_semantic_clusters(
    review_manifest_path: Path,
    output_path: Path,
    report_path: Path,
    *,
    model_path: Path,
    device: str = "cuda",
    cluster_ids: Sequence[int] | None = None,
    max_edge: int = 640,
    max_new_tokens: int = 384,
) -> dict[str, Any]:
    if max_edge < 64 or max_new_tokens < 32:
        raise ValueError("invalid cluster-summary inference limits")
    try:
        import torch
        from PIL import Image, ImageOps
        from transformers import AutoProcessor, Qwen3VLForConditionalGeneration
    except ImportError as exc:
        raise RuntimeError("cluster summaries require torch, Pillow, and Qwen3-VL") from exc
    review_manifest_path = review_manifest_path.expanduser().resolve()
    model_path = model_path.expanduser().resolve()
    if not review_manifest_path.is_file() or not model_path.is_dir():
        raise FileNotFoundError("review manifest or local model bundle is missing")
    anchors = read_jsonl(review_manifest_path)
    by_cluster: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for anchor in anchors:
        if anchor.get("schema_version") != REVIEW_ANCHOR_SCHEMA:
            raise ValueError("review anchor schema differs")
        if anchor.get("model_input_fields") != [
            "image_pixels",
            "fixed_content_only_instruction",
        ]:
            raise ValueError("review anchor exposes unsupported model inputs")
        by_cluster[int(anchor["cluster_id"])].append(anchor)
    selected_clusters = sorted(set(cluster_ids) if cluster_ids is not None else by_cluster)
    if not selected_clusters or any(cluster not in by_cluster for cluster in selected_clusters):
        raise ValueError("requested cluster IDs are absent from the review manifest")
    completed = {
        int(row["cluster_id"]): row
        for row in (read_jsonl(output_path) if output_path.is_file() else [])
    }
    manifest_sha256 = sha256_file(review_manifest_path)
    for row in completed.values():
        if row.get("review_manifest_sha256") != manifest_sha256:
            raise ValueError("existing cluster summaries use a different review manifest")
    model_bundle, model_bundle_sha256 = _model_bundle_manifest(model_path)
    model_kwargs = {"dtype": torch.bfloat16, "local_files_only": True}
    if importlib.util.find_spec("accelerate") is not None:
        model = Qwen3VLForConditionalGeneration.from_pretrained(
            model_path, device_map={"": device}, **model_kwargs
        )
    else:
        model = Qwen3VLForConditionalGeneration.from_pretrained(model_path, **model_kwargs)
        model.to(device)
    model.eval()
    processor = AutoProcessor.from_pretrained(model_path, local_files_only=True)

    for cluster in selected_clusters:
        if completed.get(cluster, {}).get("summary_status") == "complete":
            continue
        cluster_anchors = sorted(
            by_cluster[cluster],
            key=lambda row: (row["center_rank"], row["dataset_id"]),
        )
        images = []
        response: str | None = None
        try:
            for anchor in cluster_anchors:
                image_path = Path(anchor["image_path"])
                if sha256_file(image_path) != anchor["proxy_sha256"]:
                    raise ValueError(f"review proxy hash differs: {anchor['review_anchor_id']}")
                with Image.open(image_path) as source:
                    image = ImageOps.exif_transpose(source).convert("RGB")
                image.thumbnail((max_edge, max_edge))
                images.append(image)
            content = [{"type": "image", "image": image} for image in images]
            content.append({"type": "text", "text": SUMMARY_INSTRUCTION})
            conversations = [{"role": "user", "content": content}]
            inputs = processor.apply_chat_template(
                [conversations],
                tokenize=True,
                add_generation_prompt=True,
                return_dict=True,
                return_tensors="pt",
            ).to(model.device)
            with torch.inference_mode():
                generated = model.generate(
                    **inputs,
                    max_new_tokens=max_new_tokens,
                    do_sample=False,
                )
            trimmed = generated[0][len(inputs.input_ids[0]) :]
            response = processor.decode(
                trimmed, skip_special_tokens=True, clean_up_tokenization_spaces=False
            )
            parsed = parse_cluster_summary(response)
            completed[cluster] = {
                "schema_version": CLUSTER_SUMMARY_SCHEMA,
                "cluster_id": cluster,
                "summary_status": "complete",
                "review_status": "machine_draft_needs_human_review",
                "review_manifest_sha256": manifest_sha256,
                "instruction_sha256": hashlib.sha256(
                    SUMMARY_INSTRUCTION.encode("utf-8")
                ).hexdigest(),
                "model_path": str(model_path),
                "model_bundle_sha256": model_bundle_sha256,
                "review_anchor_ids": [row["review_anchor_id"] for row in cluster_anchors],
                "review_image_count": len(cluster_anchors),
                **parsed,
                "raw_model_response": response,
                "generation_prompt_eligible": False,
                "quota_or_generation_authorized": False,
            }
        except Exception as exc:
            completed[cluster] = {
                "schema_version": CLUSTER_SUMMARY_SCHEMA,
                "cluster_id": cluster,
                "summary_status": "failed",
                "review_status": "machine_draft_failed",
                "review_manifest_sha256": manifest_sha256,
                "instruction_sha256": hashlib.sha256(
                    SUMMARY_INSTRUCTION.encode("utf-8")
                ).hexdigest(),
                "model_path": str(model_path),
                "model_bundle_sha256": model_bundle_sha256,
                "review_anchor_ids": [row["review_anchor_id"] for row in cluster_anchors],
                "review_image_count": len(cluster_anchors),
                "summary_error": f"{type(exc).__name__}: {exc}",
                **({"raw_model_response": response} if response is not None else {}),
                "generation_prompt_eligible": False,
                "quota_or_generation_authorized": False,
            }
        finally:
            for image in images:
                image.close()
        write_jsonl(output_path, (completed[key] for key in sorted(completed)))
    selected_rows = [completed[cluster] for cluster in selected_clusters]
    report = {
        "schema_version": REVIEW_REPORT_SCHEMA,
        "status": (
            "complete_machine_draft_needs_human_review"
            if all(row["summary_status"] == "complete" for row in selected_rows)
            else "incomplete_machine_draft"
        ),
        "review_manifest_path": str(review_manifest_path),
        "review_manifest_sha256": manifest_sha256,
        "summary_output_path": str(output_path.resolve()),
        "summary_output_sha256": sha256_file(output_path),
        "model_path": str(model_path),
        "model_bundle_manifest": model_bundle,
        "model_bundle_sha256": model_bundle_sha256,
        "instruction": SUMMARY_INSTRUCTION,
        "instruction_sha256": hashlib.sha256(SUMMARY_INSTRUCTION.encode("utf-8")).hexdigest(),
        "requested_clusters": selected_clusters,
        "complete_clusters": sum(row["summary_status"] == "complete" for row in selected_rows),
        "failed_clusters": sum(row["summary_status"] != "complete" for row in selected_rows),
        "metadata_visible_to_model": False,
        "generation_prompt_eligible": False,
        "quota_or_generation_authorized": False,
    }
    write_json(report_path, report)
    return report


def build_candidate_cluster_catalog(
    plan_dir: Path,
    summary_path: Path,
    summary_report_path: Path,
    output_path: Path,
    report_path: Path,
    *,
    expected_clusters: int = 64,
    overwrite: bool = False,
) -> dict[str, Any]:
    if expected_clusters < 1:
        raise ValueError("expected_clusters must be positive")
    output_paths = (output_path.resolve(strict=False), report_path.resolve(strict=False))
    existing = [path for path in output_paths if path.exists()]
    if existing and not overwrite:
        raise FileExistsError(f"candidate catalog output exists: {existing}")
    plan_dir = plan_dir.expanduser().resolve()
    summary_path = summary_path.expanduser().resolve()
    summary_report_path = summary_report_path.expanduser().resolve()
    bundle, plan_paths = _validate_plan_bundle(plan_dir)
    required_plan_outputs = {"assignments", "distributions"}
    if not required_plan_outputs.issubset(plan_paths):
        raise ValueError("semantic plan lacks assignment or distribution outputs")
    if not summary_path.is_file() or not summary_report_path.is_file():
        raise FileNotFoundError("machine summaries or their report are missing")
    summary_report = _load_json(summary_report_path)
    if (
        summary_report.get("schema_version") != REVIEW_REPORT_SCHEMA
        or summary_report.get("status") != "complete_machine_draft_needs_human_review"
        or summary_report.get("summary_output_sha256") != sha256_file(summary_path)
        or summary_report.get("complete_clusters") != expected_clusters
        or summary_report.get("failed_clusters") != 0
    ):
        raise ValueError("machine summary report is incomplete or unbound")
    summaries = read_jsonl(summary_path)
    summary_by_cluster: dict[int, dict[str, Any]] = {}
    for row in summaries:
        cluster = int(row.get("cluster_id", -1))
        if (
            row.get("schema_version") != CLUSTER_SUMMARY_SCHEMA
            or row.get("summary_status") != "complete"
            or row.get("review_status") != "machine_draft_needs_human_review"
            or row.get("generation_prompt_eligible") is not False
            or cluster in summary_by_cluster
        ):
            raise ValueError("machine cluster summaries are malformed or duplicated")
        summary_by_cluster[cluster] = row
    expected_ids = set(range(expected_clusters))
    if set(summary_by_cluster) != expected_ids:
        raise ValueError("machine summaries do not cover every cluster")

    assignments = read_jsonl(plan_paths["assignments"])
    assignment_by_cluster: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for row in assignments:
        cluster = int(row.get("cluster_id", -1))
        if cluster not in expected_ids:
            raise ValueError("semantic assignment references an unknown cluster")
        assignment_by_cluster[cluster].append(row)
    if set(assignment_by_cluster) != expected_ids:
        raise ValueError("semantic assignments do not cover every cluster")
    distributions = _load_json(plan_paths["distributions"])
    if (
        distributions.get("schema_version") != "raise_fivek_semantic_distribution_v1"
        or distributions.get("cluster_count") != expected_clusters
    ):
        raise ValueError("semantic distributions have an unsupported schema")
    source_posteriors = {
        int(row["cluster_id"]): row
        for row in distributions["balanced_source_posterior_by_cluster"]
    }
    if set(source_posteriors) != expected_ids:
        raise ValueError("source posterior rows do not cover every cluster")
    equal_source_shares = distributions["equal_source_mixture"]["shares"]
    if len(equal_source_shares) != expected_clusters:
        raise ValueError("equal-source mixture has the wrong dimension")

    catalog_rows: list[dict[str, Any]] = []
    flag_counts: Counter[str] = Counter()
    for cluster in range(expected_clusters):
        summary = summary_by_cluster[cluster]
        members = assignment_by_cluster[cluster]
        margins = np.asarray(
            [float(row["assignment_margin"]) for row in members], dtype=np.float64
        )
        counts_by_source = dict(
            sorted(Counter(str(row["dataset_id"]) for row in members).items())
        )
        counts_by_split = dict(
            sorted(Counter(str(row["split"]) for row in members).items())
        )
        distribution_counts = {
            source: int(distributions["by_source"][source]["counts"][cluster])
            for source in SOURCES
        }
        if any(counts_by_source.get(source, 0) != count for source, count in distribution_counts.items()):
            raise ValueError(f"cluster source counts differ from distributions: {cluster}")
        posterior = source_posteriors[cluster]
        review_text = json.dumps(
            {
                "semantic_summary": summary["semantic_summary"],
                "scene_types": summary["scene_types"],
                "main_subjects": summary["main_subjects"],
                "activities": summary["activities"],
                "settings": summary["settings"],
                "diversity_notes": summary["diversity_notes"],
            },
            ensure_ascii=False,
        )
        flags: list[str] = []
        if summary["multimodal"]:
            flags.append("multimodal_cluster")
        if float(posterior["source_purity"]) >= 0.9:
            flags.append("source_purity_ge_0_90")
        if float(margins.mean()) < 0.05:
            flags.append("mean_assignment_margin_lt_0_05")
        if DEMOGRAPHIC_REVIEW_PATTERN.search(review_text):
            flags.append("demographic_or_identity_language")
        flag_counts.update(flags)
        catalog_rows.append(
            {
                "cluster_id": cluster,
                "review_status": "machine_draft_needs_human_review",
                "semantic_summary": summary["semantic_summary"],
                "scene_types": summary["scene_types"],
                "main_subjects": summary["main_subjects"],
                "activities": summary["activities"],
                "settings": summary["settings"],
                "lighting": summary["lighting"],
                "composition": summary["composition"],
                "multimodal": summary["multimodal"],
                "diversity_notes": summary["diversity_notes"],
                "machine_confidence_uncalibrated": summary["confidence"],
                "semantic_units": len(members),
                "semantic_units_by_source": counts_by_source,
                "semantic_units_by_split": counts_by_split,
                "balanced_source_posterior": {
                    "fivek": float(posterior["fivek"]),
                    "raise": float(posterior["raise"]),
                },
                "balanced_source_purity": float(posterior["source_purity"]),
                "equal_source_mixture_share": float(equal_source_shares[cluster]),
                "assignment_margin": {
                    "minimum": float(margins.min()),
                    "p05": float(np.quantile(margins, 0.05)),
                    "mean": float(margins.mean()),
                    "median": float(np.median(margins)),
                },
                "review_image_count": int(summary["review_image_count"]),
                "human_review_flags": flags,
                "generation_prompt_eligible": False,
                "quota_or_generation_authorized": False,
            }
        )
    catalog = {
        "schema_version": CANDIDATE_CATALOG_SCHEMA,
        "status": "complete_machine_draft_needs_human_review",
        "plan_id": bundle["plan_id"],
        "plan_output_fingerprint_sha256": bundle["output_fingerprint_sha256"],
        "summary_path": str(summary_path),
        "summary_sha256": sha256_file(summary_path),
        "summary_report_path": str(summary_report_path),
        "summary_report_sha256": sha256_file(summary_report_path),
        "cluster_count": expected_clusters,
        "machine_confidence_role": "uncalibrated_display_only",
        "clusters": catalog_rows,
        "generation_prompt_eligible": False,
        "quota_or_generation_authorized": False,
    }
    write_json(output_path, catalog)
    report = {
        "schema_version": CANDIDATE_CATALOG_REPORT_SCHEMA,
        "status": "complete_candidate_catalog_audit",
        "catalog_path": str(output_path.resolve()),
        "catalog_sha256": sha256_file(output_path),
        "cluster_count": expected_clusters,
        "focused_clusters": sum(not row["multimodal"] for row in catalog_rows),
        "multimodal_clusters": sum(row["multimodal"] for row in catalog_rows),
        "human_review_flag_counts": dict(sorted(flag_counts.items())),
        "clusters_with_no_review_flags": sum(
            not row["human_review_flags"] for row in catalog_rows
        ),
        "all_machine_confidences_high": all(
            row["machine_confidence_uncalibrated"] == "high" for row in catalog_rows
        ),
        "machine_confidence_calibrated": False,
        "generation_prompt_eligible": False,
        "quota_or_generation_authorized": False,
    }
    write_json(report_path, report)
    return report
