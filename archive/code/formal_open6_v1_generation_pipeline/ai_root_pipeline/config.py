from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any


PIPELINE_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_REGISTRY = PIPELINE_ROOT / "registries" / "generators.json"
DEFAULT_MODEL_ROOT = PIPELINE_ROOT / ".runtime" / "models"

ALLOWED_ROLE_BUCKETS = {"production_pool", "held_out_analysis_candidate"}
ALLOWED_EXECUTION_STATUSES = {"mandatory", "analysis_candidate", "optional_older_baseline"}
ALLOWED_SEED_POLICIES = {
    "random_single", "fixed_single", "seed_sweep_4", "seed_sweep_8", "canonical_replay"
}
ALLOWED_OFFLOAD_MODES = {"none", "model", "sequential"}


def model_root() -> Path:
    return Path(os.environ.get("AI_ROOT_MODEL_DIR", str(DEFAULT_MODEL_ROOT))).expanduser()


def load_registry(path: Path = DEFAULT_REGISTRY, *, require_models: bool = False) -> dict[str, dict[str, Any]]:
    records = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(records, list) or not records:
        raise ValueError(f"registry must be a non-empty JSON array: {path}")

    result: dict[str, dict[str, Any]] = {}
    model_codes: set[str] = set()
    required = {
        "generator_id", "model_code", "provider_name", "model_family",
        "model_release_label", "local_model_subdir", "pipeline_class",
        "role_bucket", "execution_status", "seed_control_level",
        "recommended_seed_policy", "torch_dtype", "offload_mode",
        "default_generation", "rights_snapshot_ref", "redistribution_status",
        "prompt_routing_profile",
    }
    for index, record in enumerate(records):
        missing = sorted(required - set(record))
        if missing:
            raise ValueError(f"registry record {index} missing fields: {missing}")
        generator_id = record["generator_id"]
        model_code = record["model_code"]
        if generator_id in result:
            raise ValueError(f"duplicate generator_id: {generator_id}")
        if model_code in model_codes:
            raise ValueError(f"duplicate model_code: {model_code}")
        if record["role_bucket"] not in ALLOWED_ROLE_BUCKETS:
            raise ValueError(f"invalid role_bucket for {generator_id}: {record['role_bucket']}")
        if record["execution_status"] not in ALLOWED_EXECUTION_STATUSES:
            raise ValueError(f"invalid execution_status for {generator_id}")
        if record["recommended_seed_policy"] not in ALLOWED_SEED_POLICIES:
            raise ValueError(f"invalid seed policy for {generator_id}")
        if record["offload_mode"] not in ALLOWED_OFFLOAD_MODES:
            raise ValueError(f"invalid offload mode for {generator_id}")
        from .prompt_routing import ALLOWED_ROUTING_PROFILES
        if record["prompt_routing_profile"] not in ALLOWED_ROUTING_PROFILES:
            raise ValueError(f"invalid prompt_routing_profile for {generator_id}")
        if require_models:
            local_path = model_root() / record["local_model_subdir"]
            if not (local_path / "model_index.json").is_file():
                raise FileNotFoundError(f"model snapshot is incomplete or absent: {local_path}")
        result[generator_id] = record
        model_codes.add(model_code)
    return result


def registry_record(path: Path, generator_id: str, *, require_model: bool = False) -> dict[str, Any]:
    registry = load_registry(path, require_models=require_model)
    try:
        return registry[generator_id]
    except KeyError as exc:
        raise KeyError(f"unknown generator_id {generator_id!r}; available={sorted(registry)}") from exc
