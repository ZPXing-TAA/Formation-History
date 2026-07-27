from __future__ import annotations

import copy
import json
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker

from validate_formation_sample import (
    DENSE_TRUTH_TABLE,
    DETECTOR_FACING_ROLES,
    PROFILE_PATH,
    SCHEMA_PATH,
    SCHEMA_PATHS,
    _build_validators,
    contract_gaps,
    dataset_errors,
    semantic_errors,
)
from migrate_v1_to_v2 import audit_record, migrate_record


EXAMPLES = Path(__file__).parent / "examples"
EXAMPLE_PATH = EXAMPLES / "i2i_global_local_semantic.json"
V2_DETECTOR_READY_PATH = EXAMPLES / "i2i_global_local_semantic_v2_detector_ready.json"
V2_PENDING_PATH = EXAMPLES / "i2i_global_local_semantic_v2_pending.json"
STRICT_CANON_FIELDS = (
    "production_canvas",
    "resample_implementation_pin",
    "scale_factor",
    "scale_factor_bucket",
    "codec_generations",
)


def strip_strict_fields(record: dict) -> None:
    """Remove every field the strict profile requires."""
    for field in STRICT_CANON_FIELDS:
        record["canonicalization"].pop(field, None)
    record["canonicalization"]["interpolation"] = "bicubic"
    record["dense_labels"]["policy_version"] = "fa_qwen_dense_v1"
    record["dense_labels"].pop("tile_resampling_stats_asset_id", None)
    record["dense_labels"]["provenance_maps"].pop("transition_band", None)
    record["dense_labels"]["model_targets"]["C"].pop("c_label_mode", None)
    record["dense_labels"]["model_targets"]["S"].pop("s_evidence_mode", None)


class FormationSampleValidatorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        cls.validator = Draft202012Validator(cls.schema, format_checker=FormatChecker())
        cls.example = json.loads(EXAMPLE_PATH.read_text(encoding="utf-8"))

    def test_example_passes_schema_and_semantic_validation(self) -> None:
        self.assertEqual(list(self.validator.iter_errors(self.example)), [])
        self.assertEqual(semantic_errors(self.example), [])

    def test_broad_part5_record_without_pair_passes(self) -> None:
        record = copy.deepcopy(self.example)
        record["split"]["assignment_unit"] = "root_lineage"
        record["split"].pop("paired_group_id")
        record["qa"]["shortcut_controls"].pop("paired_control_sample_ids")
        pair_check = next(
            check
            for check in record["qa"]["structural_checks"]
            if check["check_id"] == "part4_part5_pair_match"
        )
        pair_check["status"] = "not_applicable"
        self.assertEqual(list(self.validator.iter_errors(record)), [])
        self.assertEqual(semantic_errors(record), [])

    def test_paired_core_requires_group_and_one_control(self) -> None:
        record = copy.deepcopy(self.example)
        record["split"].pop("paired_group_id")
        record["qa"]["shortcut_controls"]["paired_control_sample_ids"] = []
        errors = semantic_errors(record)
        self.assertTrue(any("requires split.paired_group_id" in item for item in errors))
        self.assertTrue(any("exactly one Part 4" in item for item in errors))

    def test_broad_part5_rejects_pair_metadata(self) -> None:
        record = copy.deepcopy(self.example)
        record["split"]["assignment_unit"] = "root_lineage"
        pair_check = next(
            check
            for check in record["qa"]["structural_checks"]
            if check["check_id"] == "part4_part5_pair_match"
        )
        pair_check["status"] = "not_applicable"
        errors = semantic_errors(record)
        self.assertTrue(any("must omit split.paired_group_id" in item for item in errors))
        self.assertTrue(any("must omit paired_control_sample_ids" in item for item in errors))

    def test_pending_split_requires_collection_role(self) -> None:
        record = copy.deepcopy(self.example)
        record["sample_role"] = "training"
        self.assertTrue(
            any("must be used together" in item for item in semantic_errors(record))
        )

    def test_unknown_reference_is_rejected(self) -> None:
        record = copy.deepcopy(self.example)
        record["formation"]["events"][0]["input_node_ids"] = ["node:missing"]
        self.assertTrue(
            any("unknown node" in message for message in semantic_errors(record))
        )

    def test_cycle_is_rejected(self) -> None:
        record = copy.deepcopy(self.example)
        record["formation"]["nodes"][0]["lineage_parent_ids"] = [
            "node:observed_000001"
        ]
        self.assertIn("formation graph contains a cycle", semantic_errors(record))

    def test_non_observed_map_cannot_retain_a_mask(self) -> None:
        record = copy.deepcopy(self.example)
        entry = record["dense_labels"]["model_targets"]["S"]
        entry["status"] = "unknown"
        entry["reason"] = "test mutation"
        self.assertTrue(
            any("must not have mask_asset_id" in message for message in semantic_errors(record))
        )

    def test_t2i_requires_undefined_semantic_target(self) -> None:
        record = copy.deepcopy(self.example)
        record["formation"]["history_label"] = "text_to_image"
        errors = semantic_errors(record)
        self.assertTrue(any("model_to_digital_ai_generation" in item for item in errors))
        self.assertTrue(any("S.status=undefined" in item for item in errors))

    def test_public_release_requires_verified_rights(self) -> None:
        record = copy.deepcopy(self.example)
        record["rights"]["release_status"] = "public_redistribution_allowed"
        errors = semantic_errors(record)
        self.assertTrue(any("rights record to be verified" in item for item in errors))
        self.assertTrue(any("public_redistribution=true" in item for item in errors))

    def test_inpaint_requires_outside_mask_identity_check(self) -> None:
        record = copy.deepcopy(self.example)
        record["formation"]["history_label"] = "inpaint_pixel_local"
        record["formation"]["events"][0]["event_type"] = "local_ai_edit"
        record["formation"]["events"][0]["scope"] = "local"
        errors = semantic_errors(record)
        self.assertTrue(
            any("outside_mask_pixel_identity_pre_postprocess" in item for item in errors)
        )

    def test_source_asset_cannot_cross_splits(self) -> None:
        second = copy.deepcopy(self.example)
        second["sample_id"] = "fhv1:00000002"
        second["sample_role"] = "test"
        second["split"]["name"] = "test"
        second["split"]["lineage_group_id"] = "lineage:other"
        second["split"]["semantic_group_id"] = "semantic:other"
        second["split"]["paired_group_id"] = "pair:other"
        errors = dataset_errors([self.example, second])
        self.assertTrue(any("source asset" in item and "crosses splits" in item for item in errors))


class EnvelopeV2Tests(unittest.TestCase):
    """formation_sample_v2 accepts everything v1 did, and nothing less."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.v1 = json.loads(EXAMPLE_PATH.read_text(encoding="utf-8"))
        cls.envelopes, cls.profile = _build_validators()

    def test_both_envelope_versions_load(self) -> None:
        self.assertEqual(
            sorted(self.envelopes), ["formation_sample_v1", "formation_sample_v2"]
        )
        self.assertIsNotNone(self.profile, "detector_ready_profile_v1 failed to load")

    def test_v1_record_is_valid_under_v2_after_version_bump_only(self) -> None:
        """The only breaking change in the envelope is the version constant."""
        record = copy.deepcopy(self.v1)
        record["schema_version"] = "formation_sample_v2"
        self.assertEqual(
            list(self.envelopes["formation_sample_v2"].iter_errors(record)), []
        )

    def test_v2_required_list_matches_v1(self) -> None:
        v1 = json.loads(SCHEMA_PATHS["formation_sample_v1"].read_text(encoding="utf-8"))
        v2 = json.loads(SCHEMA_PATHS["formation_sample_v2"].read_text(encoding="utf-8"))
        self.assertEqual(v1["required"], v2["required"])

    def test_v2_only_widens_the_enums_it_claims_to_widen(self) -> None:
        v1 = json.loads(SCHEMA_PATHS["formation_sample_v1"].read_text(encoding="utf-8"))
        v2 = json.loads(SCHEMA_PATHS["formation_sample_v2"].read_text(encoding="utf-8"))
        self.assertEqual(
            set(v2["properties"]["sample_role"]["enum"])
            - set(v1["properties"]["sample_role"]["enum"]),
            {"held_out_operation"},
        )
        path = ("split", "properties", "holdout_axes", "items", "enum")
        old = v1["$defs"][path[0]][path[1]][path[2]][path[3]][path[4]]
        new = v2["$defs"][path[0]][path[1]][path[2]][path[3]][path[4]]
        self.assertEqual(set(new) - set(old), {"operation_family"})

    def test_c_label_mode_is_rejected_on_the_wrong_target(self) -> None:
        record = json.loads(V2_DETECTOR_READY_PATH.read_text(encoding="utf-8"))
        record["dense_labels"]["model_targets"]["S"]["c_label_mode"] = "causal"
        self.assertTrue(list(self.envelopes["formation_sample_v2"].iter_errors(record)))

    def test_s_evidence_mode_is_rejected_on_the_wrong_target(self) -> None:
        record = json.loads(V2_DETECTOR_READY_PATH.read_text(encoding="utf-8"))
        record["dense_labels"]["model_targets"]["C"]["s_evidence_mode"] = "verified_none"
        self.assertTrue(list(self.envelopes["formation_sample_v2"].iter_errors(record)))


class DetectorReadyProfileTests(unittest.TestCase):
    """The gate is sample_role, not quota_credit.

    quota_bearing_profile_v1 keyed obligations off quota_credit=1 while the
    migrator wrote quota_credit=0 for incomplete records, so understating the
    quota status waived every strict obligation. These tests pin the four
    reported bypasses shut.
    """

    @classmethod
    def setUpClass(cls) -> None:
        cls.envelopes, cls.profile = _build_validators()
        cls.record = json.loads(V2_DETECTOR_READY_PATH.read_text(encoding="utf-8"))
        cls.pending = json.loads(V2_PENDING_PATH.read_text(encoding="utf-8"))

    def _all_errors(self, record: dict) -> list[str]:
        errors = [error.message for error in self.profile.iter_errors(record)]
        if not list(self.envelopes["formation_sample_v2"].iter_errors(record)):
            errors.extend(semantic_errors(record))
        return errors

    def test_detector_ready_example_passes_everything(self) -> None:
        self.assertEqual(
            list(self.envelopes["formation_sample_v2"].iter_errors(self.record)), []
        )
        self.assertEqual(self._all_errors(self.record), [])

    def test_detector_ready_jpeg_is_rejected(self) -> None:
        record = copy.deepcopy(self.record)
        record["observed_asset"]["media_type"] = "image/jpeg"
        self.assertTrue(
            any("image/png" in message for message in self._all_errors(record))
        )

    def test_part5_requires_the_1024_annotation_source(self) -> None:
        record = copy.deepcopy(self.record)
        del record["dense_labels"]["production_annotations"]
        self.assertTrue(self._all_errors(record))

    def test_part5_containment_tolerance_is_fixed_at_18(self) -> None:
        record = copy.deepcopy(self.record)
        record["dense_labels"]["annotation_containment"]["tolerance_px"] = 16
        self.assertTrue(self._all_errors(record))

    def test_detector_target_must_reference_a_known_1024_annotation(self) -> None:
        record = copy.deepcopy(self.record)
        record["dense_labels"]["mask_assets"][0]["source_annotation_ids"] = [
            "annotation:missing"
        ]
        self.assertTrue(
            any(
                "unknown production annotation" in message
                for message in semantic_errors(record)
            )
        )

    def test_part5_s_target_must_back_reference_its_1024_source(self) -> None:
        record = copy.deepcopy(self.record)
        record["dense_labels"]["mask_assets"][0]["source_annotation_ids"] = []
        self.assertTrue(
            any(
                "must back-reference" in message for message in semantic_errors(record)
            )
        )

    def test_bypass_training_role_with_zero_credit_and_stripped_fields(self) -> None:
        """Reported bypass 1."""
        record = copy.deepcopy(self.record)
        record["quota_credit"] = 0
        record["sample_role"] = "training"
        record["split"]["name"] = "train"
        strip_strict_fields(record)
        self.assertTrue(self._all_errors(record))

    def test_bypass_held_out_editor_with_stripped_fields(self) -> None:
        """Reported bypass 2. A held-out tranche is outside quota but still
        feeds transfer_gap, so it carries the same obligations."""
        record = copy.deepcopy(self.record)
        record["quota_credit"] = 0
        record["sample_role"] = "held_out_editor"
        record["split"]["name"] = "test"
        record["split"]["holdout_axes"] = ["editor_family"]
        record["holdout_mechanism"] = "external_eval_only_tranche"
        strip_strict_fields(record)
        self.assertTrue(self._all_errors(record))

    def test_bypass_transition_band_unknown(self) -> None:
        """Reported bypass 3."""
        record = copy.deepcopy(self.record)
        record["dense_labels"]["provenance_maps"]["transition_band"] = {
            "status": "unknown",
            "definition": "x",
            "source_event_ids": [],
            "reason": "y",
        }
        self.assertTrue(self._all_errors(record))

    def test_bypass_wrong_s_evidence_mode_on_part5(self) -> None:
        """Reported bypass 4."""
        record = copy.deepcopy(self.record)
        record["dense_labels"]["model_targets"]["S"][
            "s_evidence_mode"
        ] = "deterministic_construction"
        self.assertTrue(
            any("contradicts fa_qwen_dense_v2" in item for item in semantic_errors(record))
        )

    def test_every_held_out_role_carries_the_obligations(self) -> None:
        axis = {
            "held_out_generator": "generator_family",
            "held_out_editor": "editor_family",
            "held_out_camera": "camera_model",
            "held_out_dataset": "camera_dataset",
            "held_out_postprocess": "postprocess_family",
            "held_out_operation": "operation_family",
        }
        for role, holdout_axis in axis.items():
            with self.subTest(role=role):
                record = copy.deepcopy(self.record)
                record["sample_role"] = role
                record["split"]["name"] = "test"
                record["split"]["holdout_axes"] = [holdout_axis]
                record["holdout_mechanism"] = (
                    "split_assignment_inside_frozen_quota"
                    if role == "held_out_generator"
                    else "external_eval_only_tranche"
                )
                record["quota_credit"] = 1 if role == "held_out_generator" else 0
                self.assertEqual(self._all_errors(record), [], f"{role} baseline")
                record["canonicalization"]["interpolation"] = "bicubic"
                self.assertTrue(self._all_errors(record), f"{role} unpinned kernel")

    def test_held_out_editor_still_needs_the_g_gate_stats(self) -> None:
        """A transfer_gap measured without the per-tile resampling basis cannot
        separate the editor from the kernel, so quota_credit=0 does not excuse
        a missing g-gate on a Part 4/5 record."""
        record = copy.deepcopy(self.record)
        record["sample_role"] = "held_out_editor"
        record["split"]["name"] = "test"
        record["split"]["holdout_axes"] = ["editor_family"]
        record["holdout_mechanism"] = "external_eval_only_tranche"
        record["quota_credit"] = 0
        del record["dense_labels"]["tile_resampling_stats_asset_id"]
        self.assertTrue(self._all_errors(record))

    def test_class_swap_without_relabelling_the_maps_is_rejected(self) -> None:
        record = copy.deepcopy(self.record)
        record["formation"]["history_label"] = "real"
        self.assertTrue(self._all_errors(record))

    def test_envelope_only_still_reports_the_substantive_defect(self) -> None:
        """--envelope-only suppresses the schema overlay, not the finding. A
        detector-facing record with an unpinned kernel or a stale dense policy
        must still be reported during the migration window."""
        record = copy.deepcopy(self.record)
        record["canonicalization"]["interpolation"] = "bicubic"
        self.assertTrue(any("lanczos" in item for item in semantic_errors(record)))
        record = copy.deepcopy(self.record)
        record["dense_labels"]["policy_version"] = "fa_qwen_dense_v1"
        self.assertTrue(
            any("fa_qwen_dense_v2" in item for item in semantic_errors(record))
        )

    def test_incomplete_record_cannot_hold_a_detector_facing_role(self) -> None:
        record = copy.deepcopy(self.record)
        record["contract_status"] = "evidence_incomplete"
        record["contract_gaps"] = ["canonicalization.scale_factor"]
        self.assertTrue(self._all_errors(record))

    def test_contract_status_is_required(self) -> None:
        record = copy.deepcopy(self.record)
        del record["contract_status"]
        self.assertTrue(
            any("contract_status" in message for message in self._all_errors(record))
        )

    def test_complete_status_cannot_carry_gaps(self) -> None:
        record = copy.deepcopy(self.record)
        record["contract_gaps"] = ["canonicalization.scale_factor"]
        self.assertTrue(
            any("contradicts contract_gaps" in item for item in semantic_errors(record))
        )

    def test_stale_gap_list_is_detected(self) -> None:
        record = copy.deepcopy(self.pending)
        record["contract_gaps"] = ["canonicalization.scale_factor"]
        self.assertTrue(
            any("contract_gaps is stale" in item for item in semantic_errors(record))
        )

    def test_collection_role_is_envelope_only(self) -> None:
        """The migration path stays open, without a per-record exemption."""
        record = copy.deepcopy(self.pending)
        self.assertEqual(record["sample_role"], "collection")
        self.assertEqual(
            list(self.envelopes["formation_sample_v2"].iter_errors(record)), []
        )
        self.assertEqual(self._all_errors(record), [])

    def test_quota_credit_is_still_checked_just_not_as_a_switch(self) -> None:
        record = copy.deepcopy(self.record)
        record["sample_role"] = "held_out_editor"
        record["split"]["name"] = "test"
        record["split"]["holdout_axes"] = ["editor_family"]
        record["holdout_mechanism"] = "external_eval_only_tranche"
        record["quota_credit"] = 1
        self.assertTrue(self._all_errors(record))

    def test_generator_holdout_keeps_credit_one(self) -> None:
        record = copy.deepcopy(self.record)
        record["sample_role"] = "held_out_generator"
        record["split"]["name"] = "test"
        record["split"]["holdout_axes"] = ["generator_family"]
        record["holdout_mechanism"] = "split_assignment_inside_frozen_quota"
        self.assertEqual(self._all_errors(record), [])
        record["quota_credit"] = 0
        self.assertTrue(self._all_errors(record))


class TruthTableAssertionTests(unittest.TestCase):
    """fa_qwen_dense_v2 listed truth_table_assertion as a requirement from the
    start; only Part 4's s_evidence_mode was ever checked."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.record = json.loads(V2_DETECTOR_READY_PATH.read_text(encoding="utf-8"))

    def test_contract_covers_all_nine_classes(self) -> None:
        self.assertEqual(len(DENSE_TRUTH_TABLE), 9)
        for label, entry in DENSE_TRUTH_TABLE.items():
            with self.subTest(label=label):
                for target in ("S", "G", "C", "B"):
                    self.assertIn("status", entry[target], f"{label}.{target}")
                self.assertIn("s_evidence_mode", entry["S"], label)
                self.assertIn("c_label_mode", entry["C"], label)
                self.assertIn("transition_band", entry, label)
                self.assertIn(
                    "unknown", entry["transition_band"]["forbidden_status"], label
                )

    def test_each_target_status_is_asserted(self) -> None:
        for target in ("S", "G", "C", "B"):
            with self.subTest(target=target):
                record = copy.deepcopy(self.record)
                entry = record["dense_labels"]["model_targets"][target]
                entry["status"] = "unknown"
                entry.pop("mask_asset_id", None)
                entry["reason"] = "test mutation"
                self.assertTrue(
                    any(
                        "contradicts fa_qwen_dense_v2" in item
                        for item in semantic_errors(record)
                    ),
                    f"{target} status mismatch not reported",
                )

    def test_s_evidence_mode_is_asserted_for_every_class(self) -> None:
        wrong = {
            "verified_none": "deterministic_construction",
            "deterministic_construction": "human_annotated_adjudicated",
            "human_annotated_adjudicated": "deterministic_construction",
            "undefined": "verified_none",
        }
        for label, entry in DENSE_TRUTH_TABLE.items():
            with self.subTest(label=label):
                record = copy.deepcopy(self.record)
                record["formation"]["history_label"] = label
                record["dense_labels"]["model_targets"]["S"]["s_evidence_mode"] = wrong[
                    entry["S"]["s_evidence_mode"]
                ]
                self.assertTrue(
                    any(
                        "s_evidence_mode" in item and "contradicts" in item
                        for item in semantic_errors(record)
                    ),
                    f"{label} s_evidence_mode mismatch not reported",
                )

    def test_transition_band_not_applicable_rejected_where_a_band_must_exist(
        self,
    ) -> None:
        """Parts 1, 3 and 4 have no boundary; the rest may have one."""
        for label, entry in DENSE_TRUTH_TABLE.items():
            allowed = entry["transition_band"]["allowed_status"]
            with self.subTest(label=label):
                self.assertNotIn("unknown", allowed)
                if label in {"real", "text_to_image", "i2i_global"}:
                    self.assertEqual(allowed, ["not_applicable"])
                else:
                    self.assertIn("observed", allowed)

    def test_unknown_class_label_is_reported(self) -> None:
        record = copy.deepcopy(self.record)
        record["formation"]["history_label"] = "real"
        self.assertTrue(semantic_errors(record))


class MigrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.v1 = json.loads(EXAMPLE_PATH.read_text(encoding="utf-8"))

    def test_migration_derives_modes_from_the_class(self) -> None:
        out, gaps = migrate_record(copy.deepcopy(self.v1))
        self.assertEqual(out["schema_version"], "formation_sample_v2")
        self.assertEqual(
            out["dense_labels"]["model_targets"]["C"]["c_label_mode"], "process_policy"
        )
        self.assertEqual(out["dense_labels"]["policy_version"], "fa_qwen_dense_v2")
        self.assertIn("canonicalization.scale_factor", gaps)
        self.assertIn("dense_labels.production_annotations", gaps)
        self.assertIn("dense_labels.annotation_containment", gaps)

    def test_incomplete_record_keeps_its_true_quota_credit(self) -> None:
        """Completeness is recorded in contract_status, never by understating
        quota_credit. The old behaviour wrote 0 here and thereby waived every
        strict obligation."""
        out, gaps = migrate_record(copy.deepcopy(self.v1))
        self.assertTrue(gaps)
        self.assertEqual(out["quota_credit"], 1)
        self.assertEqual(out["contract_status"], "evidence_incomplete")
        self.assertEqual(out["contract_gaps"], gaps)

    def test_incomplete_record_is_demoted_rather_than_exempted(self) -> None:
        record = copy.deepcopy(self.v1)
        record["sample_role"] = "training"
        record["split"]["name"] = "train"
        out, gaps = migrate_record(record)
        self.assertTrue(gaps)
        self.assertEqual(out["sample_role"], "collection")
        self.assertEqual(out["split"]["name"], "pending_split")

    def test_holdout_roles_get_the_credit_their_mechanism_implies(self) -> None:
        for role, expected in (
            ("held_out_generator", 1),
            ("held_out_editor", 0),
            ("held_out_operation", 0),
            ("training", 1),
        ):
            with self.subTest(role=role):
                record = copy.deepcopy(self.v1)
                record["sample_role"] = role
                out, _ = migrate_record(record)
                self.assertEqual(out["quota_credit"], expected)

    def test_external_holdout_credit_survives_repeated_audits(self) -> None:
        record = copy.deepcopy(self.v1)
        record["sample_role"] = "held_out_editor"
        once, first_gaps = migrate_record(record)
        twice, second_gaps = migrate_record(once)
        self.assertEqual(once["quota_credit"], 0)
        self.assertEqual(twice["quota_credit"], 0)
        self.assertEqual(once, twice)
        self.assertEqual(first_gaps, second_gaps)

    def test_diagnostic_record_gets_zero_quota_credit(self) -> None:
        record = copy.deepcopy(self.v1)
        record["sample_role"] = "diagnostic"
        out, _ = migrate_record(record)
        self.assertEqual(out["quota_credit"], 0)
        self.assertEqual(out["sample_role"], "diagnostic")

    def test_transition_band_is_unknown_not_zero(self) -> None:
        """An all-zero band would be a false claim of a hard edge."""
        out, _ = migrate_record(copy.deepcopy(self.v1))
        band = out["dense_labels"]["provenance_maps"]["transition_band"]
        self.assertEqual(band["status"], "unknown")
        self.assertNotIn("mask_asset_id", band)

    def test_migration_is_idempotent_and_keeps_reporting_gaps(self) -> None:
        """The v2 early return made a second pass report an unfixed record as
        complete, and made re-running after production a no-op."""
        once, first_gaps = migrate_record(copy.deepcopy(self.v1))
        twice, second_gaps = migrate_record(copy.deepcopy(once))
        self.assertEqual(once, twice)
        self.assertEqual(first_gaps, second_gaps)
        self.assertTrue(second_gaps)

    def test_evidence_completion_does_not_restore_a_formal_role(self) -> None:
        out, gaps = migrate_record(copy.deepcopy(self.v1))
        self.assertTrue(gaps)
        # Supply exactly the facts the audit named.
        out["canonicalization"].update(
            {
                "geometry_operation": "resize",
                "interpolation": "lanczos",
                "production_canvas": {"width": 1024, "height": 1024},
                "resample_implementation_pin": {"library": "pillow", "version": "11.0.0"},
                "scale_factor": 1.0,
                "scale_factor_bucket": "1.0-1.25",
                "codec_generations": 1,
            }
        )
        out["dense_labels"]["tile_resampling_stats_asset_id"] = "mask:tile_stats_000001"
        out["dense_labels"]["provenance_maps"]["transition_band"]["status"] = (
            "not_applicable"
        )
        ready = json.loads(V2_DETECTOR_READY_PATH.read_text(encoding="utf-8"))
        out["dense_labels"]["production_annotations"] = copy.deepcopy(
            ready["dense_labels"]["production_annotations"]
        )
        out["dense_labels"]["annotation_containment"] = copy.deepcopy(
            ready["dense_labels"]["annotation_containment"]
        )
        reaudited, remaining = migrate_record(out)
        self.assertEqual(remaining, [])
        self.assertEqual(reaudited["contract_status"], "evidence_complete")
        self.assertNotIn("contract_gaps", reaudited)
        self.assertEqual(reaudited["sample_role"], "collection")
        self.assertEqual(reaudited["split"]["name"], "pending_split")

    def test_audit_runs_on_both_versions(self) -> None:
        v1_status, v1_gaps = audit_record(copy.deepcopy(self.v1))
        self.assertEqual(v1_status, "evidence_incomplete")
        self.assertTrue(v1_gaps)
        ready = json.loads(V2_DETECTOR_READY_PATH.read_text(encoding="utf-8"))
        v2_status, v2_gaps = audit_record(ready)
        self.assertEqual(v2_status, "evidence_complete")
        self.assertEqual(v2_gaps, [])

    def test_gap_definition_is_shared_with_the_validator(self) -> None:
        out, gaps = migrate_record(copy.deepcopy(self.v1))
        self.assertEqual(gaps, contract_gaps(out))

    def test_modes_are_read_from_the_contract_not_reimplemented(self) -> None:
        for label, entry in DENSE_TRUTH_TABLE.items():
            with self.subTest(label=label):
                record = copy.deepcopy(self.v1)
                record["formation"]["history_label"] = label
                out, _ = migrate_record(record)
                targets = out["dense_labels"]["model_targets"]
                self.assertEqual(
                    targets["C"]["c_label_mode"], entry["C"]["c_label_mode"]
                )
                self.assertEqual(
                    targets["S"]["s_evidence_mode"], entry["S"]["s_evidence_mode"]
                )

    def test_part4_gets_verified_none(self) -> None:
        record = copy.deepcopy(self.v1)
        record["formation"]["history_label"] = "i2i_global"
        out, _ = migrate_record(record)
        self.assertEqual(
            out["dense_labels"]["model_targets"]["S"]["s_evidence_mode"], "verified_none"
        )


if __name__ == "__main__":
    unittest.main()
