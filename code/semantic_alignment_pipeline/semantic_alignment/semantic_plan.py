from __future__ import annotations

import hashlib
import io
import json
import math
import os
import re
import shutil
import uuid
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

import numpy as np

from .group_prototypes import (
    PROTOTYPE_STORE_SCHEMA,
    _hold_bundle_locks,
    _jsonl_from_bytes,
    _stable_file_bytes,
    canonical_sha256,
)
from .io import sha256_file, write_json, write_jsonl


SEMANTIC_PLAN_SCHEMA = "raise_fivek_semantic_plan_bundle_v1"
SEMANTIC_SCOPE_SCHEMA = "raise_fivek_semantic_scope_v1"
SEMANTIC_ASSIGNMENT_SCHEMA = "raise_fivek_semantic_assignment_v1"
SEMANTIC_REPRESENTATIVE_SCHEMA = "raise_fivek_semantic_representative_v1"
SEMANTIC_AUDIT_SCHEMA = "raise_fivek_semantic_plan_audit_v1"
SEMANTIC_DISTRIBUTION_SCHEMA = "raise_fivek_semantic_distribution_v1"
SEMANTIC_CONTRACT_SCHEMA = "raise_fivek_semantic_plan_contract_v1"
POST_AUDIT_SCHEMA = "formation_history_post_embedding_shortcut_audit_v1"

FORMAL_SCOPE_COUNTS = {"fivek": 5000, "raise": 7822}
FORMAL_INPUT_DATASETS = frozenset({"fivek", "fodb", "raise"})
SCOPE_DATASETS = ("fivek", "raise")
ALLOWED_SPLITS = ("train", "validation", "test")
GROUP_INDEX_FIELDS = {
    "schema_version",
    "prototype_index",
    "semantic_group_id",
    "dataset_id",
    "split",
    "eligible_for_center_fit",
    "member_count",
    "fit_weight_sum",
    "prototype_method",
    "medoid_image_id",
    "medoid_cosine_similarity",
}
FIVEK_ROOT = re.compile(r"^fivek:a\d{4}$")


@dataclass(frozen=True)
class _KMeansRun:
    seed: int
    centers: np.ndarray
    labels: np.ndarray
    scores: np.ndarray
    objective: float
    iterations: int
    converged: bool
    empty_cluster_recoveries: int


def _decode_json(payload: bytes, path: Path) -> dict[str, Any]:
    try:
        value = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"input is not valid UTF-8 JSON: {path}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"input JSON is not an object: {path}")
    return value


def _validate_sha256(value: Any, context: str) -> str:
    normalized = str(value or "").lower()
    if len(normalized) != 64 or any(
        character not in "0123456789abcdef" for character in normalized
    ):
        raise ValueError(f"{context} is not a SHA-256 value")
    return normalized


def _normalize_rows(values: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(values, axis=1, keepdims=True)
    if not np.isfinite(norms).all() or np.any(norms <= 1e-12):
        raise ValueError("semantic vectors contain zero or non-finite norms")
    return (values / norms).astype(np.float32, copy=False)


def _assign_numpy(
    values: np.ndarray, centers: np.ndarray, *, batch_size: int = 4096
) -> tuple[np.ndarray, np.ndarray]:
    labels = np.empty(len(values), dtype=np.int32)
    scores = np.empty(len(values), dtype=np.float32)
    for start in range(0, len(values), batch_size):
        end = min(start + batch_size, len(values))
        similarities = values[start:end] @ centers.T
        local = np.argmax(similarities, axis=1)
        labels[start:end] = local
        scores[start:end] = similarities[np.arange(end - start), local]
    return labels, scores


def _top_two_numpy(
    values: np.ndarray, centers: np.ndarray, *, batch_size: int = 4096
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    first_labels = np.empty(len(values), dtype=np.int32)
    first_scores = np.empty(len(values), dtype=np.float32)
    second_labels = np.empty(len(values), dtype=np.int32)
    second_scores = np.empty(len(values), dtype=np.float32)
    for start in range(0, len(values), batch_size):
        end = min(start + batch_size, len(values))
        similarities = values[start:end] @ centers.T
        order = np.argsort(-similarities, axis=1, kind="stable")[:, :2]
        rows = np.arange(end - start)
        first_labels[start:end] = order[:, 0]
        second_labels[start:end] = order[:, 1]
        first_scores[start:end] = similarities[rows, order[:, 0]]
        second_scores[start:end] = similarities[rows, order[:, 1]]
    return first_labels, first_scores, second_labels, second_scores


def _sample_kmeans_plus_plus(
    values: np.ndarray,
    clusters: int,
    rng: np.random.Generator,
    similarities_to_index: Callable[[int], np.ndarray],
) -> list[int]:
    first = int(rng.integers(0, len(values)))
    selected = [first]
    used = {first}
    closest_distance = np.maximum(0.0, 1.0 - similarities_to_index(first).astype(np.float64))
    for _ in range(1, clusters):
        closest_distance[list(used)] = 0.0
        total = float(closest_distance.sum())
        if not np.isfinite(total) or total <= 1e-18:
            index = next(candidate for candidate in range(len(values)) if candidate not in used)
        else:
            index = int(rng.choice(len(values), p=closest_distance / total))
            if index in used:
                index = next(
                    candidate for candidate in range(len(values)) if candidate not in used
                )
        selected.append(index)
        used.add(index)
        distance = np.maximum(
            0.0, 1.0 - similarities_to_index(index).astype(np.float64)
        )
        closest_distance = np.minimum(closest_distance, distance)
    return selected


def _recover_empty_centers_numpy(
    values: np.ndarray,
    labels: np.ndarray,
    scores: np.ndarray,
    centers: np.ndarray,
) -> int:
    counts = np.bincount(labels, minlength=len(centers))
    empty = np.flatnonzero(counts == 0)
    if not len(empty):
        return 0
    candidates = np.argsort(scores, kind="stable")
    used: set[int] = set()
    for cluster in empty:
        index = next(int(item) for item in candidates if int(item) not in used)
        used.add(index)
        centers[int(cluster)] = values[index]
    return len(empty)


def _spherical_kmeans_numpy(
    values: np.ndarray,
    *,
    clusters: int,
    seed: int,
    max_iter: int,
) -> _KMeansRun:
    rng = np.random.default_rng(seed)
    init = _sample_kmeans_plus_plus(
        values,
        clusters,
        rng,
        lambda index: values @ values[index],
    )
    centers = values[init].copy()
    previous: np.ndarray | None = None
    recoveries = 0
    converged = False
    iterations = 0
    for iterations in range(1, max_iter + 1):
        labels, scores = _assign_numpy(values, centers)
        if previous is not None and np.array_equal(labels, previous):
            converged = True
            break
        previous = labels.copy()
        new_centers = np.zeros_like(centers, dtype=np.float64)
        for cluster in range(clusters):
            members = values[labels == cluster]
            if len(members):
                new_centers[cluster] = members.sum(axis=0, dtype=np.float64)
        empty = np.flatnonzero(np.linalg.norm(new_centers, axis=1) <= 1e-12)
        if len(empty):
            recoveries += _recover_empty_centers_numpy(
                values, labels, scores, new_centers
            )
        centers = _normalize_rows(new_centers)
    labels, scores = _assign_numpy(values, centers)
    return _KMeansRun(
        seed=seed,
        centers=centers,
        labels=labels,
        scores=scores,
        objective=float(scores.astype(np.float64).mean()),
        iterations=iterations,
        converged=converged,
        empty_cluster_recoveries=recoveries,
    )


def _spherical_kmeans_torch(
    values: np.ndarray,
    *,
    clusters: int,
    seed: int,
    max_iter: int,
    device: str,
) -> _KMeansRun:
    os.environ.setdefault("CUBLAS_WORKSPACE_CONFIG", ":4096:8")
    try:
        import torch
    except ImportError as exc:
        raise RuntimeError("the torch clustering backend requires PyTorch") from exc
    if device.startswith("cuda") and not torch.cuda.is_available():
        raise RuntimeError("the requested CUDA clustering device is unavailable")
    torch.use_deterministic_algorithms(True)
    if hasattr(torch.backends, "cuda") and hasattr(torch.backends.cuda, "matmul"):
        torch.backends.cuda.matmul.allow_tf32 = False
    tensor = torch.from_numpy(np.asarray(values, dtype=np.float32)).to(device)
    rng = np.random.default_rng(seed)

    def similarities_to_index(index: int) -> np.ndarray:
        with torch.inference_mode():
            return (tensor @ tensor[index]).detach().cpu().numpy()

    init = _sample_kmeans_plus_plus(
        values, clusters, rng, similarities_to_index
    )
    centers = tensor[init].clone()
    previous = None
    recoveries = 0
    converged = False
    iterations = 0
    with torch.inference_mode():
        for iterations in range(1, max_iter + 1):
            similarities = tensor @ centers.T
            scores, labels = torch.max(similarities, dim=1)
            if previous is not None and torch.equal(labels, previous):
                converged = True
                break
            previous = labels.clone()
            new_centers = torch.zeros_like(centers)
            counts = torch.bincount(labels, minlength=clusters)
            for cluster in range(clusters):
                if int(counts[cluster].item()):
                    new_centers[cluster] = tensor[labels == cluster].mean(dim=0)
            empty = torch.nonzero(counts == 0, as_tuple=False).flatten().tolist()
            if empty:
                order = torch.argsort(scores, stable=True).detach().cpu().tolist()
                used: set[int] = set()
                for cluster in empty:
                    index = next(int(item) for item in order if int(item) not in used)
                    used.add(index)
                    new_centers[cluster] = tensor[index]
                recoveries += len(empty)
            centers = torch.nn.functional.normalize(new_centers, dim=1)
        similarities = tensor @ centers.T
        scores, labels = torch.max(similarities, dim=1)
        centers_array = centers.detach().cpu().numpy().astype(np.float32)
        labels_array = labels.detach().cpu().numpy().astype(np.int32)
        scores_array = scores.detach().cpu().numpy().astype(np.float32)
    return _KMeansRun(
        seed=seed,
        centers=centers_array,
        labels=labels_array,
        scores=scores_array,
        objective=float(scores_array.astype(np.float64).mean()),
        iterations=iterations,
        converged=converged,
        empty_cluster_recoveries=recoveries,
    )


def _adjusted_rand_index(left: np.ndarray, right: np.ndarray) -> float:
    left_ids, left_inverse = np.unique(left, return_inverse=True)
    right_ids, right_inverse = np.unique(right, return_inverse=True)
    contingency = np.zeros((len(left_ids), len(right_ids)), dtype=np.int64)
    np.add.at(contingency, (left_inverse, right_inverse), 1)

    def pairs(values: np.ndarray) -> float:
        values = values.astype(np.float64)
        return float(np.sum(values * (values - 1.0) / 2.0))

    total_pairs = len(left) * (len(left) - 1) / 2.0
    if total_pairs == 0:
        return 1.0
    observed = pairs(contingency)
    left_pairs = pairs(contingency.sum(axis=1))
    right_pairs = pairs(contingency.sum(axis=0))
    expected = left_pairs * right_pairs / total_pairs
    maximum = 0.5 * (left_pairs + right_pairs)
    denominator = maximum - expected
    return 1.0 if abs(denominator) <= 1e-15 else (observed - expected) / denominator


def _matched_center_similarity(left: np.ndarray, right: np.ndarray) -> dict[str, float]:
    similarities = left @ right.T
    try:
        from scipy.optimize import linear_sum_assignment

        rows, columns = linear_sum_assignment(-similarities)
    except ImportError:
        rows = np.arange(len(left))
        available = set(range(len(right)))
        selected: list[int] = []
        for row in rows:
            column = max(available, key=lambda item: float(similarities[row, item]))
            available.remove(column)
            selected.append(column)
        columns = np.asarray(selected, dtype=np.int64)
    matched = similarities[rows, columns].astype(np.float64)
    return {
        "mean": float(matched.mean()),
        "minimum": float(matched.min()),
        "p10": float(np.quantile(matched, 0.1)),
    }


def _js_divergence_bits(left: np.ndarray, right: np.ndarray) -> float:
    midpoint = (left + right) / 2.0

    def kl(first: np.ndarray, second: np.ndarray) -> float:
        mask = first > 0
        return float(np.sum(first[mask] * np.log2(first[mask] / second[mask])))

    return 0.5 * (kl(left, midpoint) + kl(right, midpoint))


def _distribution(labels: np.ndarray, mask: np.ndarray, clusters: int) -> dict[str, Any]:
    counts = np.bincount(labels[mask], minlength=clusters).astype(np.int64)
    total = int(counts.sum())
    shares = counts.astype(np.float64) / total if total else np.zeros(clusters)
    return {
        "total": total,
        "counts": counts.tolist(),
        "shares": shares.tolist(),
    }


def _canonicalize_clusters(
    centers: np.ndarray,
    values: np.ndarray,
    scope_rows: Sequence[Mapping[str, Any]],
) -> tuple[np.ndarray, np.ndarray]:
    labels, scores = _assign_numpy(values, centers)
    representatives: list[tuple[str, int]] = []
    for cluster in range(len(centers)):
        members = np.flatnonzero(labels == cluster)
        if not len(members):
            raise AssertionError("semantic center has no assigned members")
        best = min(
            (int(index) for index in members),
            key=lambda index: (
                -float(scores[index]),
                str(scope_rows[index]["semantic_group_id"]),
            ),
        )
        representatives.append((str(scope_rows[best]["semantic_group_id"]), cluster))
    old_order = np.asarray(
        [cluster for _, cluster in sorted(representatives)], dtype=np.int32
    )
    inverse = np.empty(len(centers), dtype=np.int32)
    inverse[old_order] = np.arange(len(centers), dtype=np.int32)
    return centers[old_order], inverse


def _validate_inputs(
    prototype_path: Path,
    group_index_path: Path,
    prototype_metadata_path: Path,
    post_audit_path: Path,
    *,
    expected_scope_counts: Mapping[str, int],
) -> tuple[np.ndarray, list[dict[str, Any]], dict[str, Any]]:
    paths = (prototype_path, group_index_path, prototype_metadata_path, post_audit_path)
    if len({path.resolve(strict=False) for path in paths}) != len(paths):
        raise ValueError("semantic-plan input paths must be distinct")
    for path in paths:
        if not path.is_file():
            raise FileNotFoundError(f"semantic-plan input is missing: {path}")
    payloads = {path: _stable_file_bytes(path) for path in paths}
    hashes = {path: hashlib.sha256(payloads[path]).hexdigest() for path in paths}
    metadata = _decode_json(payloads[prototype_metadata_path], prototype_metadata_path)
    audit = _decode_json(payloads[post_audit_path], post_audit_path)
    rows = _jsonl_from_bytes(payloads[group_index_path], group_index_path)
    if metadata.get("schema_version") != PROTOTYPE_STORE_SCHEMA:
        raise ValueError("prototype metadata has an unsupported schema")
    if audit.get("schema_version") != POST_AUDIT_SCHEMA or audit.get("status") != (
        "complete_post_embedding_integrity_audit"
    ):
        raise ValueError("post-embedding audit is not complete")
    prototype_hash = hashes[prototype_path]
    group_hash = hashes[group_index_path]
    metadata_hash = hashes[prototype_metadata_path]
    if _validate_sha256(metadata.get("prototype_sha256"), "prototype metadata hash") != (
        prototype_hash
    ):
        raise ValueError("prototype array differs from prototype metadata")
    if _validate_sha256(metadata.get("group_index_sha256"), "group index metadata hash") != (
        group_hash
    ):
        raise ValueError("group index differs from prototype metadata")
    gate = audit.get("prototype_store_gate")
    if not isinstance(gate, dict) or gate.get("status") != "complete":
        raise ValueError("post-embedding prototype gate is not complete")
    expected_gate = {
        "prototype_sha256": prototype_hash,
        "group_index_sha256": group_hash,
        "metadata_sha256": metadata_hash,
    }
    if any(gate.get(field) != value for field, value in expected_gate.items()):
        raise ValueError("post-embedding audit does not bind the prototype inputs")
    vision = audit.get("vision_external_holdout")
    if not isinstance(vision, dict) or vision.get("development_references") != 0:
        raise ValueError("VISION is not a zero-reference external holdout")
    if not rows or len(rows) != metadata.get("prototype_count"):
        raise ValueError("group index count differs from prototype metadata")
    if any(set(row) != GROUP_INDEX_FIELDS for row in rows):
        raise ValueError("group index fields differ from the frozen schema")
    if any(row.get("schema_version") != "semantic_group_prototype_index_v1" for row in rows):
        raise ValueError("group index contains an unsupported row schema")
    indices = [row.get("prototype_index") for row in rows]
    if indices != list(range(len(rows))):
        raise ValueError("prototype indices are not contiguous and ordered")
    group_ids = [str(row.get("semantic_group_id") or "") for row in rows]
    if not all(group_ids) or len(set(group_ids)) != len(group_ids):
        raise ValueError("semantic group IDs are empty or duplicated")
    observed_datasets = {str(row.get("dataset_id") or "") for row in rows}
    if not observed_datasets.issubset(FORMAL_INPUT_DATASETS):
        raise ValueError("group index contains a non-formal dataset")
    scope_source_counts = Counter(
        str(row["dataset_id"])
        for row in rows
        if str(row["dataset_id"]) in SCOPE_DATASETS
    )
    if dict(scope_source_counts) != dict(expected_scope_counts):
        raise ValueError(
            "RAISE/FiveK semantic scope counts differ: "
            f"expected={dict(expected_scope_counts)}, observed={dict(scope_source_counts)}"
        )
    scope_input_rows = [row for row in rows if row["dataset_id"] in SCOPE_DATASETS]
    lineage_roots: set[str] = set()
    scope_rows: list[dict[str, Any]] = []
    for scope_index, row in enumerate(scope_input_rows):
        split = str(row.get("split") or "")
        if split not in ALLOWED_SPLITS:
            raise ValueError("scope group has an unsupported split")
        if row.get("member_count") != 1 or row.get("prototype_method") != "singleton_copy":
            raise ValueError("RAISE/FiveK scope contains a non-singleton prototype")
        lineage_root = str(row.get("medoid_image_id") or "")
        if row["dataset_id"] == "fivek" and not FIVEK_ROOT.fullmatch(lineage_root):
            raise ValueError("FiveK lineage root is not a canonical aXXXX ID")
        if not lineage_root or lineage_root in lineage_roots:
            raise ValueError("RAISE/FiveK lineage roots are empty or duplicated")
        lineage_roots.add(lineage_root)
        scope_rows.append(
            {
                "schema_version": SEMANTIC_SCOPE_SCHEMA,
                "scope_index": scope_index,
                "prototype_index": int(row["prototype_index"]),
                "semantic_group_id": row["semantic_group_id"],
                "lineage_root_id": lineage_root,
                "dataset_id": row["dataset_id"],
                "split": split,
                "eligible_for_semantic_center_fit": True,
                "upstream_train_only_eligibility": bool(row["eligible_for_center_fit"]),
                "center_fit_weight": 1.0,
            }
        )
    prototype_payload = payloads[prototype_path]
    prototypes = np.load(io.BytesIO(prototype_payload), allow_pickle=False)
    expected_shape = (len(rows), int(metadata.get("embedding_dimension") or 0))
    if prototypes.shape != expected_shape or prototypes.dtype != np.float32:
        raise ValueError(
            f"prototype array shape/dtype differs: {prototypes.shape}/{prototypes.dtype}"
        )
    if not np.isfinite(prototypes).all() or not np.allclose(
        np.linalg.norm(prototypes, axis=1), 1.0, rtol=1e-5, atol=1e-6
    ):
        raise ValueError("prototype array contains non-finite or non-unit vectors")
    scope_indices = np.asarray(
        [row["prototype_index"] for row in scope_rows], dtype=np.int64
    )
    scope_values = np.asarray(prototypes[scope_indices], dtype=np.float32)
    input_binding = {
        "prototype_path": str(prototype_path.resolve()),
        "prototype_sha256": prototype_hash,
        "prototype_metadata_path": str(prototype_metadata_path.resolve()),
        "prototype_metadata_sha256": metadata_hash,
        "group_index_path": str(group_index_path.resolve()),
        "group_index_sha256": group_hash,
        "post_embedding_audit_path": str(post_audit_path.resolve()),
        "post_embedding_audit_sha256": hashes[post_audit_path],
        "lineage_manifest_sha256": metadata.get("lineage_manifest_sha256"),
        "embedding_sha256": metadata.get("embedding_sha256"),
        "extraction_contract_sha256": metadata.get("extraction_contract_sha256"),
    }
    return scope_values, scope_rows, input_binding


def build_raise_fivek_semantic_plan(
    prototype_path: Path,
    group_index_path: Path,
    prototype_metadata_path: Path,
    post_audit_path: Path,
    output_dir: Path,
    *,
    clusters: int = 64,
    seed: int = 20260725,
    n_init: int = 8,
    max_iter: int = 100,
    backend: str = "auto",
    device: str = "cuda",
    representatives_per_source: int = 3,
    expected_scope_counts: Mapping[str, int] = FORMAL_SCOPE_COUNTS,
) -> dict[str, Any]:
    if clusters < 2 or n_init < 1 or max_iter < 1 or representatives_per_source < 1:
        raise ValueError("invalid semantic clustering configuration")
    if sum(expected_scope_counts.values()) < clusters:
        raise ValueError("semantic scope is smaller than the requested center count")
    if backend not in {"auto", "numpy", "torch"}:
        raise ValueError("backend must be auto, numpy, or torch")
    output_dir = output_dir.expanduser().resolve(strict=False)
    if output_dir.exists():
        raise FileExistsError(f"semantic plan output already exists: {output_dir}")
    output_dir.parent.mkdir(parents=True, exist_ok=True)
    with _hold_bundle_locks([output_dir]):
        if output_dir.exists():
            raise FileExistsError(f"semantic plan output already exists: {output_dir}")
        values, scope_rows, input_binding = _validate_inputs(
            prototype_path.expanduser().resolve(),
            group_index_path.expanduser().resolve(),
            prototype_metadata_path.expanduser().resolve(),
            post_audit_path.expanduser().resolve(),
            expected_scope_counts=expected_scope_counts,
        )
        selected_backend = backend
        if selected_backend == "auto":
            try:
                import torch

                selected_backend = (
                    "torch" if not device.startswith("cuda") or torch.cuda.is_available() else "numpy"
                )
            except ImportError:
                selected_backend = "numpy"
        runner: Callable[..., _KMeansRun]
        if selected_backend == "torch":
            runner = lambda data, **kwargs: _spherical_kmeans_torch(
                data, device=device, **kwargs
            )
        else:
            runner = _spherical_kmeans_numpy
        runs = [
            runner(
                values,
                clusters=clusters,
                seed=seed + offset,
                max_iter=max_iter,
            )
            for offset in range(n_init)
        ]
        best = max(runs, key=lambda run: (run.objective, -run.seed))
        centers, label_map = _canonicalize_clusters(best.centers, values, scope_rows)
        first_labels, first_scores, second_labels, second_scores = _top_two_numpy(
            values, centers
        )
        margins = first_scores.astype(np.float64) - second_scores.astype(np.float64)
        cluster_counts = np.bincount(first_labels, minlength=clusters)
        if np.any(cluster_counts == 0):
            raise AssertionError("final semantic plan contains an empty center")

        source_values = np.asarray([row["dataset_id"] for row in scope_rows], dtype=object)
        split_values = np.asarray([row["split"] for row in scope_rows], dtype=object)
        distributions: dict[str, Any] = {
            "schema_version": SEMANTIC_DISTRIBUTION_SCHEMA,
            "cluster_count": clusters,
            "all_units": _distribution(
                first_labels, np.ones(len(scope_rows), dtype=bool), clusters
            ),
            "by_source": {},
            "by_split": {},
            "by_source_and_split": {},
        }
        for source in SCOPE_DATASETS:
            distributions["by_source"][source] = _distribution(
                first_labels, source_values == source, clusters
            )
        for split in ALLOWED_SPLITS:
            distributions["by_split"][split] = _distribution(
                first_labels, split_values == split, clusters
            )
            distributions["by_source_and_split"][split] = {
                source: _distribution(
                    first_labels,
                    (split_values == split) & (source_values == source),
                    clusters,
                )
                for source in SCOPE_DATASETS
            }
        fivek_share = np.asarray(
            distributions["by_source"]["fivek"]["shares"], dtype=np.float64
        )
        raise_share = np.asarray(
            distributions["by_source"]["raise"]["shares"], dtype=np.float64
        )
        equal_source = 0.5 * (fivek_share + raise_share)
        distributions["equal_source_mixture"] = {
            "source_weights": {"fivek": 0.5, "raise": 0.5},
            "shares": equal_source.tolist(),
        }
        distributions["source_js_divergence_bits"] = {
            "all": _js_divergence_bits(fivek_share, raise_share),
            **{
                split: _js_divergence_bits(
                    np.asarray(
                        distributions["by_source_and_split"][split]["fivek"]["shares"]
                    ),
                    np.asarray(
                        distributions["by_source_and_split"][split]["raise"]["shares"]
                    ),
                )
                for split in ALLOWED_SPLITS
            },
        }
        balanced_posteriors = []
        for cluster in range(clusters):
            denominator = fivek_share[cluster] + raise_share[cluster]
            fivek_posterior = (
                float(fivek_share[cluster] / denominator) if denominator else 0.5
            )
            balanced_posteriors.append(
                {
                    "cluster_id": cluster,
                    "fivek": fivek_posterior,
                    "raise": 1.0 - fivek_posterior,
                    "source_purity": max(fivek_posterior, 1.0 - fivek_posterior),
                }
            )
        distributions["balanced_source_posterior_by_cluster"] = balanced_posteriors

        assignment_rows = []
        for index, row in enumerate(scope_rows):
            assignment_rows.append(
                {
                    "schema_version": SEMANTIC_ASSIGNMENT_SCHEMA,
                    "scope_index": index,
                    "prototype_index": row["prototype_index"],
                    "semantic_group_id": row["semantic_group_id"],
                    "lineage_root_id": row["lineage_root_id"],
                    "dataset_id": row["dataset_id"],
                    "split": row["split"],
                    "cluster_id": int(first_labels[index]),
                    "cluster_cosine_similarity": float(first_scores[index]),
                    "second_cluster_id": int(second_labels[index]),
                    "second_cluster_cosine_similarity": float(second_scores[index]),
                    "assignment_margin": float(margins[index]),
                }
            )

        representative_rows: list[dict[str, Any]] = []
        for cluster in range(clusters):
            members = np.flatnonzero(first_labels == cluster)
            for source in ("all", *SCOPE_DATASETS):
                candidates = [
                    int(index)
                    for index in members
                    if source == "all" or scope_rows[int(index)]["dataset_id"] == source
                ]
                candidates.sort(
                    key=lambda index: (
                        -float(first_scores[index]),
                        str(scope_rows[index]["semantic_group_id"]),
                    )
                )
                for rank, index in enumerate(
                    candidates[:representatives_per_source], start=1
                ):
                    row = scope_rows[index]
                    representative_rows.append(
                        {
                            "schema_version": SEMANTIC_REPRESENTATIVE_SCHEMA,
                            "representative_role": "audit_only_not_generation_prompt",
                            "representative_scope": source,
                            "rank": rank,
                            "cluster_id": cluster,
                            "semantic_group_id": row["semantic_group_id"],
                            "lineage_root_id": row["lineage_root_id"],
                            "dataset_id": row["dataset_id"],
                            "split": row["split"],
                            "cluster_cosine_similarity": float(first_scores[index]),
                            "generation_prompt_eligible": False,
                        }
                    )

        stability_runs = []
        stability_pairs = []
        for run in runs:
            stability_runs.append(
                {
                    "seed": run.seed,
                    "selected": run.seed == best.seed,
                    "mean_assigned_cosine": run.objective,
                    "iterations": run.iterations,
                    "converged": run.converged,
                    "empty_cluster_recoveries": run.empty_cluster_recoveries,
                    "minimum_cluster_size": int(
                        np.bincount(run.labels, minlength=clusters).min()
                    ),
                    "matched_center_similarity_to_selected": _matched_center_similarity(
                        run.centers, best.centers
                    ),
                }
            )
        for left_index in range(len(runs)):
            for right_index in range(left_index + 1, len(runs)):
                stability_pairs.append(
                    {
                        "left_seed": runs[left_index].seed,
                        "right_seed": runs[right_index].seed,
                        "adjusted_rand_index": _adjusted_rand_index(
                            runs[left_index].labels, runs[right_index].labels
                        ),
                    }
                )

        split_counts = {
            split: int(np.sum(split_values == split)) for split in ALLOWED_SPLITS
        }
        counts_by_source_and_split = {
            source: {
                split: int(np.sum((source_values == source) & (split_values == split)))
                for split in ALLOWED_SPLITS
            }
            for source in SCOPE_DATASETS
        }
        contract = {
            "schema_version": SEMANTIC_CONTRACT_SCHEMA,
            "plan_id": "raise-fivek-all-prototypes-k64-v1",
            "input_binding": input_binding,
            "semantic_scope": {
                "allowlist": list(SCOPE_DATASETS),
                "fit_units": len(scope_rows),
                "fit_units_by_source": dict(sorted(Counter(source_values).items())),
                "fit_split_policy": "all_frozen_splits_share_center_vocabulary",
                "unit_weight": "one_per_semantic_group",
                "dataset_balance_applied_to_center_fit": False,
                "fodb_references": 0,
                "vision_references": 0,
            },
            "split_contract": {
                "role": "lineage_isolation_only_not_center_fit_filter",
                "assignment_source": "preserve_frozen_upstream_group_split",
                "allowed_splits": list(ALLOWED_SPLITS),
                "descendant_policy": "inherit_root_split",
                "fivek_group_policy": "all_DNG_and_A_through_E_TIFF_versions_share_aXXXX_split",
                "semantic_overlap_across_splits": "allowed_and_expected",
                "instance_or_lineage_overlap_across_splits": "forbidden",
            },
            "clustering": {
                "algorithm": "l2_normalized_spherical_kmeans_v1",
                "cluster_count": clusters,
                "base_seed": seed,
                "initializations": n_init,
                "maximum_iterations": max_iter,
                "backend": selected_backend,
                "device": device if selected_backend == "torch" else "cpu",
                "selection": "maximum_mean_assigned_cosine_then_lowest_seed",
                "cluster_id_canonicalization": "nearest_group_id_lexical_order",
            },
            "feature_policy": {
                "center_fit_inputs": ["normalized_semantic_group_prototype"],
                "forbidden_center_features": [
                    "dataset_id",
                    "split",
                    "camera_id",
                    "device_id",
                    "ISP",
                    "white_balance",
                    "aspect_ratio",
                    "formation_label",
                ],
                "dataset_id_use": "scope_filter_and_post_fit_audit_only",
                "split_use": "lineage_binding_and_post_fit_audit_only",
            },
            "evaluation_contract": {
                "raise_fivek_center_discovery": "transductive_full_scope",
                "vision": "unseen_external_holdout",
            },
            "quota_or_generation_authorized": False,
        }

        stage = output_dir.parent / (
            f".{output_dir.name}.staging-{os.getpid()}-{uuid.uuid4().hex}"
        )
        stage.mkdir(mode=0o750)
        try:
            paths = {
                "scope": stage / "semantic_scope.jsonl",
                "centers": stage / "semantic_centers.npy",
                "assignments": stage / "semantic_assignments.jsonl",
                "representatives": stage / "semantic_representatives.jsonl",
                "distributions": stage / "semantic_distributions.json",
                "contract": stage / "semantic_plan_contract.json",
                "audit": stage / "semantic_plan_audit.json",
            }
            write_jsonl(paths["scope"], scope_rows)
            np.save(paths["centers"], centers.astype(np.float32), allow_pickle=False)
            write_jsonl(paths["assignments"], assignment_rows)
            write_jsonl(paths["representatives"], representative_rows)
            write_json(paths["distributions"], distributions)
            write_json(paths["contract"], contract)
            audit = {
                "schema_version": SEMANTIC_AUDIT_SCHEMA,
                "status": "complete_semantic_alignment_plan_without_generation_quota",
                "scope_units": len(scope_rows),
                "scope_units_by_source": dict(sorted(Counter(source_values).items())),
                "scope_units_by_split": split_counts,
                "scope_units_by_source_and_split": counts_by_source_and_split,
                "all_scope_units_used_for_center_fit": True,
                "center_fit_units": len(scope_rows),
                "fodb_references": 0,
                "vision_references": 0,
                "lineage_roots_unique": True,
                "group_splits_preserved": True,
                "semantic_groups_crossing_splits": 0,
                "cluster_count": clusters,
                "cluster_size": {
                    "minimum": int(cluster_counts.min()),
                    "maximum": int(cluster_counts.max()),
                    "median": float(np.median(cluster_counts)),
                },
                "selected_seed": best.seed,
                "selected_mean_assigned_cosine": float(first_scores.mean()),
                "assignment_margin": {
                    "minimum": float(margins.min()),
                    "p01": float(np.quantile(margins, 0.01)),
                    "p05": float(np.quantile(margins, 0.05)),
                    "median": float(np.median(margins)),
                    "mean": float(margins.mean()),
                    "low_margin_le_0_01": int(np.sum(margins <= 0.01)),
                },
                "source_js_divergence_bits": distributions[
                    "source_js_divergence_bits"
                ],
                "balanced_source_purity": {
                    "mean": float(
                        np.mean([row["source_purity"] for row in balanced_posteriors])
                    ),
                    "maximum": float(
                        np.max([row["source_purity"] for row in balanced_posteriors])
                    ),
                },
                "stability_runs": stability_runs,
                "stability_pairs": stability_pairs,
                "representatives_role": "audit_only_not_generation_prompt",
                "quota_created": False,
                "generation_plan_created": False,
                "pre_generation_authorized": False,
                "input_binding": input_binding,
                "contract_sha256": sha256_file(paths["contract"]),
            }
            write_json(paths["audit"], audit)
            output_hashes = {
                name: {
                    "path": path.name,
                    "sha256": sha256_file(path),
                    "size_bytes": path.stat().st_size,
                }
                for name, path in sorted(paths.items())
            }
            bundle = {
                "schema_version": SEMANTIC_PLAN_SCHEMA,
                "plan_id": contract["plan_id"],
                "status": "complete",
                "input_binding": input_binding,
                "outputs": output_hashes,
                "output_fingerprint_sha256": canonical_sha256(output_hashes),
                "quota_created": False,
                "generation_plan_created": False,
                "pre_generation_authorized": False,
            }
            write_json(stage / "bundle_manifest.json", bundle)
            for key, expected in input_binding.items():
                if key.endswith("_path"):
                    hash_key = key.removesuffix("_path") + "_sha256"
                    if hash_key in input_binding:
                        path = Path(str(expected))
                        if not path.is_file() or sha256_file(path) != input_binding[hash_key]:
                            raise RuntimeError(f"semantic-plan input changed before commit: {path}")
            os.replace(stage, output_dir)
            return bundle
        except BaseException:
            shutil.rmtree(stage, ignore_errors=True)
            raise

