from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any


PROMPT_ROUTING_VERSION = "ai_prompt_routing_v1"
ALLOWED_ROUTING_PROFILES = {
    "native_single",
    "clip_t5_english",
    "dual_clip_t5_english",
}


def load_prompt_route_catalog(path: Path | None) -> dict[str, Any] | None:
    if path is None:
        return None
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload.get("schema_version") != "ai_prompt_route_catalog_v1":
        raise ValueError(f"invalid prompt route catalog schema: {path}")
    if not isinstance(payload.get("route_catalog_id"), str) or not payload["route_catalog_id"]:
        raise ValueError(f"prompt route catalog is missing route_catalog_id: {path}")
    routes = payload.get("routes")
    if not isinstance(routes, dict):
        raise ValueError(f"prompt route catalog routes must be an object: {path}")
    return payload


def _required_text(route: dict[str, Any], key: str, prompt_variant_id: str) -> str:
    value = route.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"route for {prompt_variant_id} is missing non-empty {key}")
    return value.strip()


def _optional_text(route: dict[str, Any], key: str) -> str | None:
    value = route.get(key)
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"route field {key} must be null or a non-empty string")
    return value.strip()


def route_prompt(
    prompt: dict[str, Any],
    generator: dict[str, Any],
    route_catalog: dict[str, Any] | None,
) -> dict[str, Any]:
    profile = generator["prompt_routing_profile"]
    if profile not in ALLOWED_ROUTING_PROFILES:
        raise ValueError(f"unsupported prompt routing profile: {profile}")

    canonical_prompt = prompt["prompt_text"]
    canonical_negative = prompt.get("negative_prompt_text")
    prompt_variant_id = prompt["prompt_variant_id"]
    catalog_id = route_catalog["route_catalog_id"] if route_catalog else "canonical_only"
    route = (route_catalog or {}).get("routes", {}).get(prompt_variant_id)

    effective_prompt: str
    effective_prompt_2: str | None = None
    effective_prompt_3: str | None = None
    effective_negative: str | None = None
    effective_negative_2: str | None = None
    effective_negative_3: str | None = None

    if profile == "native_single":
        effective_prompt = canonical_prompt
        if generator.get("supports_negative_prompt"):
            effective_negative = canonical_negative
    else:
        if not isinstance(route, dict):
            raise ValueError(
                f"generator {generator['generator_id']} requires an English route for {prompt_variant_id}"
            )
        short = _required_text(route, "prompt_en_short", prompt_variant_id)
        full = _required_text(route, "prompt_en_full", prompt_variant_id)
        negative_short = _optional_text(route, "negative_prompt_en_short")
        negative_full = _optional_text(route, "negative_prompt_en_full")
        effective_prompt = short
        if profile == "clip_t5_english":
            effective_prompt_2 = full
            if generator.get("supports_negative_prompt"):
                effective_negative = negative_short
                effective_negative_2 = negative_full
        elif profile == "dual_clip_t5_english":
            effective_prompt_2 = short
            effective_prompt_3 = full
            if generator.get("supports_negative_prompt"):
                effective_negative = negative_short
                effective_negative_2 = negative_short
                effective_negative_3 = negative_full

    hash_payload = {
        "version": PROMPT_ROUTING_VERSION,
        "catalog_id": catalog_id,
        "profile": profile,
        "canonical_prompt": canonical_prompt,
        "canonical_negative": canonical_negative,
        "effective_prompt": effective_prompt,
        "effective_prompt_2": effective_prompt_2,
        "effective_prompt_3": effective_prompt_3,
        "effective_negative": effective_negative,
        "effective_negative_2": effective_negative_2,
        "effective_negative_3": effective_negative_3,
    }
    digest = hashlib.sha256(
        json.dumps(hash_payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return {
        "prompt_routing_version": PROMPT_ROUTING_VERSION,
        "prompt_route_catalog_id": catalog_id,
        "prompt_routing_profile": profile,
        "prompt_route_hash": f"sha256:{digest}",
        "canonical_prompt_text": canonical_prompt,
        "canonical_negative_prompt_text": canonical_negative,
        "effective_prompt_text": effective_prompt,
        "effective_prompt_2": effective_prompt_2,
        "effective_prompt_3": effective_prompt_3,
        "effective_negative_prompt_text": effective_negative,
        "effective_negative_prompt_2": effective_negative_2,
        "effective_negative_prompt_3": effective_negative_3,
    }
