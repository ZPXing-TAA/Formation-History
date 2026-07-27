#!/usr/bin/env python3
"""Derive formation_sample_v2 from v1.

v2 is the envelope layer. It widens where v1 was too narrow and adds the
fields required by fa_qwen_dense_v2, fh_holdout_v1 and
fh_geometry_encoding_v1 -- all as OPTIONAL. Every document valid under v1
remains valid under v2 after the schema_version string is updated, with one
deliberate exception recorded in BREAKING below.

Strict obligations live in detector_ready_profile_v1.schema.json, not here.

Run:  python3 data/schemas/build_v2_schema.py
"""

from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).parent
V1 = HERE / "formation_sample_v1.schema.json"
V2 = HERE / "formation_sample_v2.schema.json"

BREAKING = [
    "schema_version const changes from formation_sample_v1 to "
    "formation_sample_v2, so every existing document must be migrated. "
    "Nothing else in this envelope invalidates a previously valid document."
]


def load() -> dict:
    return json.loads(V1.read_text())


def widen_enums(s: dict) -> None:
    role = s["properties"]["sample_role"]["enum"]
    if "held_out_operation" not in role:
        role.append("held_out_operation")

    axes = s["$defs"]["split"]["properties"]["holdout_axes"]["items"]["enum"]
    if "operation_family" not in axes:
        axes.append("operation_family")

    # Annotation sources are authored on the 1024 production canvas per
    # fh_geometry_encoding_v1 rule 1, then transformed into dense targets on
    # the 896 detector view. Both coordinate spaces must be expressible.
    for path in (
        s["$defs"]["denseLabels"]["properties"]["coordinate_space"],
        s["$defs"]["maskAsset"]["properties"]["coordinate_space"],
    ):
        if "canonical_1024_pixels" not in path["enum"]:
            path["enum"].append("canonical_1024_pixels")


def add_quota_accounting(s: dict) -> None:
    """fh_holdout_v1 turns on quota_credit, which v1 never defined."""
    s["properties"]["quota_credit"] = {
        "type": "integer",
        "enum": [0, 1],
        "description": (
            "Immutable quota fact. 1 = this unit counts against a frozen Part "
            "collection quota. 0 = external eval-only tranche, outside quota. "
            "Generator-axis held-out units keep 1: they were collected against "
            "Part 3's frozen 3,900 and are excluded by split assignment, not by "
            "quota accounting. See fh_holdout_v1 core_principle.mechanisms. "
            "This field must NEVER be used to express evidence completeness or "
            "to select a validation profile: doing so lets an incomplete record "
            "escape its obligations by understating its quota status. Use "
            "contract_status for completeness and sample_role for obligations."
        ),
    }
    s["properties"]["contract_status"] = {
        "enum": ["evidence_complete", "evidence_incomplete"],
        "description": (
            "Whether every fact the record's own role requires has been "
            "recorded. Orthogonal to quota_credit. A record may be "
            "quota-bearing and incomplete (mid-production), or outside quota "
            "and complete (a finished eval-only tranche). Only "
            "evidence_complete records may hold a detector-facing sample_role."
        ),
    }
    s["properties"]["contract_gaps"] = {
        "type": "array",
        "uniqueItems": True,
        "items": {"type": "string", "minLength": 1},
        "description": (
            "Dotted field paths still missing when contract_status is "
            "evidence_incomplete. Written by the migrator and re-derived on "
            "every audit, so a stale record cannot report itself complete."
        ),
    }
    s["properties"]["attempt_index"] = {
        "type": "integer",
        "minimum": 0,
        "description": (
            "Technical retry index within one root-generation unit. Does not "
            "create a new quota unit and must never be used for best-of "
            "selection."
        ),
    }
    s["properties"]["holdout_mechanism"] = {
        "enum": [
            "external_eval_only_tranche",
            "split_assignment_inside_frozen_quota",
            "attribute_level_stratification",
        ],
        "description": (
            "Present only on held_out_* records. Names which fh_holdout_v1 "
            "mechanism excluded this record, so that the quota_credit value "
            "can be checked against it."
        ),
    }


def add_dense_fields(s: dict) -> None:
    """fa_qwen_dense_v2 new_required_fields, added here as optional.

    denseLabels and mapEntry are additionalProperties:false, so even an
    optional field is impossible without touching the container. That is the
    reason this file exists.
    """
    entry = s["$defs"]["mapEntry"]["properties"]
    entry["c_label_mode"] = {
        "enum": ["causal", "process_policy"],
        "description": (
            "Valid only on model_targets.C. causal for Parts 1,2,3,6,7,8,9; "
            "process_policy for Parts 4,5, where C=0 is a policy consequence "
            "of global resampling rather than a measured loss of camera "
            "evidence. FA spec 14.2 requires the two be reported separately."
        ),
    }
    entry["s_evidence_mode"] = {
        "enum": [
            "verified_none",
            "human_annotated_adjudicated",
            "deterministic_construction",
            "undefined",
        ],
        "description": (
            "Valid only on model_targets.S. Separates a QA-verified S=0 "
            "(Part 4) from a constructed S=0 and from a human-annotated "
            "positive support."
        ),
    }

    targets = s["$defs"]["denseLabels"]["properties"]["model_targets"]
    # Keep the field legal only where it means something.
    targets["allOf"] = [
        {
            "properties": {
                "S": {"not": {"required": ["c_label_mode"]}},
                "G": {"not": {"required": ["c_label_mode"]}},
                "B": {"not": {"required": ["c_label_mode"]}},
            }
        },
        {
            "properties": {
                "G": {"not": {"required": ["s_evidence_mode"]}},
                "C": {"not": {"required": ["s_evidence_mode"]}},
                "B": {"not": {"required": ["s_evidence_mode"]}},
            }
        },
    ]

    prov = s["$defs"]["denseLabels"]["properties"]["provenance_maps"]
    prov["properties"]["transition_band"] = {
        "$ref": "#/$defs/mapEntry",
        "description": (
            "Real soft-alpha or feather support. Holds what the removed "
            "fa_qwen_dense_v1 line-106 clause was trying to express, now "
            "that B is a fixed morphological band for every class."
        ),
    }

    dense = s["$defs"]["denseLabels"]["properties"]
    dense["tile_resampling_stats_asset_id"] = {
        "$ref": "#/$defs/id",
        "description": (
            "Per-tile output of g_resampling_gate_v1. Observation basis for "
            "G and C on Parts 4 and 5."
        ),
    }


def add_p5_annotation_fields(s: dict) -> None:
    """Make the 1024 P5 annotation source auditable from a 896 target record.

    mask_assets intentionally share one dense canvas, so placing the 1024
    authoring assets there would violate the existing dimension invariant.
    These source objects form a separate layer and point forward to their
    transformed 896 mask assets.
    """

    s["$defs"]["annotationFile"] = {
        "type": "object",
        "additionalProperties": False,
        "required": ["path", "sha256", "encoding"],
        "properties": {
            "path": {"$ref": "#/$defs/relativePath"},
            "sha256": {"$ref": "#/$defs/sha256"},
            "encoding": {
                "enum": ["polygon_json", "rle_json", "polygon_and_rle_json", "png_u8"]
            },
        },
    }
    s["$defs"]["productionAnnotation"] = {
        "type": "object",
        "additionalProperties": False,
        "required": [
            "annotation_id",
            "annotation_kind",
            "policy_version",
            "coordinate_space",
            "width",
            "height",
            "geometry_asset",
            "raster_asset",
            "review_status",
        ],
        "properties": {
            "annotation_id": {"$ref": "#/$defs/id"},
            "annotation_kind": {
                "enum": [
                    "operation_envelope",
                    "semantic_support",
                    "uncertainty_support",
                ]
            },
            "policy_version": {"const": "p5_annotation_v2"},
            "coordinate_space": {"const": "canonical_1024_pixels"},
            "width": {"const": 1024},
            "height": {"const": 1024},
            "geometry_asset": {
                "allOf": [
                    {"$ref": "#/$defs/annotationFile"},
                    {
                        "properties": {
                            "encoding": {
                                "enum": [
                                    "polygon_json",
                                    "rle_json",
                                    "polygon_and_rle_json",
                                ]
                            }
                        }
                    },
                ]
            },
            "raster_asset": {
                "allOf": [
                    {"$ref": "#/$defs/annotationFile"},
                    {"properties": {"encoding": {"const": "png_u8"}}},
                ]
            },
            "derived_mask_asset_id": {"$ref": "#/$defs/id"},
            "review_status": {"enum": ["double_reviewed", "adjudicated"]},
        },
        "allOf": [
            {
                "if": {
                    "properties": {
                        "annotation_kind": {
                            "enum": ["semantic_support", "uncertainty_support"]
                        }
                    },
                    "required": ["annotation_kind"],
                },
                "then": {"required": ["derived_mask_asset_id"]},
            }
        ],
    }
    s["$defs"]["annotationContainment"] = {
        "type": "object",
        "additionalProperties": False,
        "required": [
            "policy_version",
            "coordinate_space",
            "tolerance_px",
            "operation_envelope_annotation_id",
            "semantic_support_annotation_id",
            "check_id",
        ],
        "properties": {
            "policy_version": {"const": "p5_annotation_v2"},
            "coordinate_space": {"const": "canonical_1024_pixels"},
            "tolerance_px": {"const": 18},
            "operation_envelope_annotation_id": {"$ref": "#/$defs/id"},
            "semantic_support_annotation_id": {"$ref": "#/$defs/id"},
            "check_id": {"$ref": "#/$defs/id"},
        },
    }

    dense = s["$defs"]["denseLabels"]["properties"]
    dense["production_annotations"] = {
        "type": "array",
        "uniqueItems": True,
        "items": {"$ref": "#/$defs/productionAnnotation"},
        "description": (
            "P5 annotation-v2 source assets authored at 1024. They are kept "
            "separate from mask_assets, whose entries share the 896 dense-target "
            "canvas on detector-ready records."
        ),
    }
    dense["annotation_containment"] = {
        "$ref": "#/$defs/annotationContainment",
        "description": (
            "P5 operation-envelope containment assertion in the 1024 authoring "
            "space. The frozen tolerance is 18 pixels."
        ),
    }

    s["$defs"]["maskAsset"]["properties"]["source_annotation_ids"] = {
        "type": "array",
        "uniqueItems": True,
        "items": {"$ref": "#/$defs/id"},
        "description": (
            "1024 production annotation sources from which this detector-space "
            "mask was transformed."
        ),
    }


def add_geometry_fields(s: dict) -> None:
    canon = s["$defs"]["canonicalization"]["properties"]
    canon["production_canvas"] = {
        "type": "object",
        "additionalProperties": False,
        "required": ["width", "height"],
        "properties": {
            "width": {"const": 1024},
            "height": {"const": 1024},
        },
        "description": (
            "Lossless production master the detector view is derived from. "
            "All annotation, mask authoring and the Part 6 exterior "
            "pixel-identity check happen here."
        ),
    }
    canon["resample_implementation_pin"] = {
        "type": "object",
        "additionalProperties": False,
        "required": ["library", "version"],
        "properties": {
            "library": {"type": "string", "minLength": 1},
            "version": {"type": "string", "minLength": 1},
            "code_path_sha256": {"$ref": "#/$defs/sha256"},
        },
        "description": (
            "One library, one version, one code path for all nine classes. "
            "Unpinned resampling is the leak this field closes."
        ),
    }
    canon["scale_factor"] = {
        "type": "number",
        "exclusiveMinimum": 0,
        "description": (
            "Linear downscale factor from native source to production "
            "canvas. Recorded so the geometry shortcut audit can test it as "
            "a single feature. fh_geometry_encoding_v1 measured 4.8 for "
            "Part 1 against 1.0 for Parts 4/5."
        ),
    }
    canon["scale_factor_bucket"] = {
        "enum": ["1.0-1.25", "1.25-2.0", "2.0-3.0", "3.0-5.0"],
        "description": "Stratification bucket, shared across all nine classes.",
    }
    canon["codec_generations"] = {
        "type": "integer",
        "minimum": 0,
        "description": (
            "Number of lossy encode generations before the detector view. "
            "Must not be collinear with the class label: closed-API "
            "generators return pre-compressed JPEG, adding a generation "
            "that coincides exactly with the closed-API subset."
        ),
    }


def main() -> int:
    s = load()
    s["$id"] = "https://formation-history.local/schemas/formation_sample_v2.schema.json"
    s["title"] = "Formation History controlled sample v2"
    s["description"] = (
        "Envelope schema. Widened enums plus optional fields required by "
        "fa_qwen_dense_v2, fh_holdout_v1 and fh_geometry_encoding_v1. "
        "Strict obligations live in detector_ready_profile_v1.schema.json, "
        "which fires on detector-facing sample_role values and never on "
        "quota_credit. Breaking changes relative to "
        "v1: " + " ".join(BREAKING)
    )
    s["properties"]["schema_version"] = {"const": "formation_sample_v2"}

    widen_enums(s)
    add_quota_accounting(s)
    add_dense_fields(s)
    add_p5_annotation_fields(s)
    add_geometry_fields(s)

    V2.write_text(json.dumps(s, ensure_ascii=False, indent=2) + "\n")
    print(f"wrote {V2.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
