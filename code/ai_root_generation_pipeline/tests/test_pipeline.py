from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from ai_root_pipeline.config import DEFAULT_REGISTRY, load_registry
from ai_root_pipeline.ledger import TaskLedger
from ai_root_pipeline.prompt_routing import load_prompt_route_catalog
from ai_root_pipeline.review import apply_review_decisions
from ai_root_pipeline.splits import assign_splits
from ai_root_pipeline.tasks import build_tasks, read_jsonl, write_plan
from ai_root_pipeline.verify import export_manifest, verify_outputs
from ai_root_pipeline.worker import run_worker


PIPELINE_ROOT = Path(__file__).resolve().parent.parent


class PipelineIntegrationTest(unittest.TestCase):
    def test_fake_backend_end_to_end_and_resume(self) -> None:
        registry = load_registry(DEFAULT_REGISTRY)
        generator_id = "gen_z_image_turbo_001"
        prompt = read_jsonl(PIPELINE_ROOT / "prompts" / "pilot_prompts.jsonl")[0]
        prompt["requested_resolution"] = [96, 64]
        prompt["requested_aspect_ratio"] = "3:2"
        tasks = build_tasks(
            [prompt], registry, [generator_id], base_seed=7,
            collection_date="20260717", sweep_override=2
        )
        self.assertEqual(len(tasks), 2)
        self.assertNotEqual(tasks[0]["seed"], tasks[1]["seed"])

        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            task_path = root / "tasks.jsonl"
            report_path = write_plan(task_path, tasks)
            self.assertTrue(report_path.is_file())
            ledger_path = root / "state" / "tasks.sqlite3"
            ledger = TaskLedger(ledger_path)
            self.assertEqual(ledger.seed(tasks), (2, 0))
            self.assertEqual(ledger.seed(tasks), (0, 2))
            ledger.close()

            result = run_worker(
                ledger_path=ledger_path,
                output_root=root / "output",
                generator=registry[generator_id],
                model_path=root / "unused-fake-model",
                gpu_id="3",
                backend="fake",
                max_tasks=None,
                lease_seconds=60,
                max_attempts=2,
                fail_fast=True,
            )
            self.assertEqual(result, {"completed": 2, "failed": 0})
            self.assertEqual(
                run_worker(
                    ledger_path=ledger_path,
                    output_root=root / "output",
                    generator=registry[generator_id],
                    model_path=root / "unused-fake-model",
                    gpu_id="3",
                    backend="fake",
                    max_tasks=None,
                    lease_seconds=60,
                    max_attempts=2,
                    fail_fast=True,
                ),
                {"completed": 0, "failed": 0},
            )

            verification = verify_outputs(root / "output")
            self.assertEqual(verification["error_count"], 0)
            self.assertEqual(verification["sidecars_checked"], 2)
            self.assertEqual(verification["counts_by_qa_status"], {"review": 2})

            sidecar = next((root / "output" / "ai_generated_root").rglob("*.json"))
            record = json.loads(sidecar.read_text(encoding="utf-8"))
            preview = root / "output" / record["relative_preview_path"]
            original_preview = preview.read_bytes()
            Image.new("RGB", (600, 400), "white").save(preview, format="JPEG")
            invalid_preview = verify_outputs(root / "output")
            self.assertTrue(any(
                "preview exceeds 512 px" in error for error in invalid_preview["errors"]
            ))
            preview.write_bytes(original_preview)

            decisions = root / "decisions.jsonl"
            decisions.write_text(
                json.dumps({"sample_id": tasks[0]["sample_id"], "decision": "pass"}) + "\n" +
                json.dumps({"sample_id": tasks[1]["sample_id"], "decision": "fail", "reason": "test rejection"}) + "\n",
                encoding="utf-8",
            )
            self.assertEqual(
                apply_review_decisions(root / "output", decisions, "test_reviewer"),
                {"pass": 1, "fail": 1},
            )
            verification = verify_outputs(root / "output")
            self.assertEqual(verification["error_count"], 0)
            self.assertEqual(verification["counts_by_qa_status"], {"fail": 1, "pass": 1})

            manifest = root / "manifest.jsonl"
            self.assertEqual(export_manifest(root / "output", manifest), 2)
            exported = read_jsonl(manifest)
            self.assertEqual([record["sample_id"] for record in exported], sorted(task["sample_id"] for task in tasks))


class RegistryTest(unittest.TestCase):
    def test_registry_has_six_unique_models(self) -> None:
        registry = load_registry(DEFAULT_REGISTRY)
        self.assertEqual(len(registry), 6)
        self.assertEqual(len({record["model_code"] for record in registry.values()}), 6)


class PromptRoutingTest(unittest.TestCase):
    def setUp(self) -> None:
        self.registry = load_registry(DEFAULT_REGISTRY)
        self.prompt = read_jsonl(PIPELINE_ROOT / "prompts" / "pilot_prompts.jsonl")[0]
        self.routes = load_prompt_route_catalog(
            PIPELINE_ROOT / "prompts" / "pilot_prompt_routes_en.json"
        )

    def _task(self, generator_id: str) -> dict:
        return build_tasks(
            [self.prompt], self.registry, [generator_id], base_seed=7,
            collection_date="20260718", sweep_override=1,
            prompt_route_catalog=self.routes,
        )[0]

    def test_flux_routes_short_english_to_clip_and_full_english_to_t5(self) -> None:
        task = self._task("gen_flux1_dev_001")
        self.assertEqual(task["canonical_prompt_text"], self.prompt["prompt_text"])
        self.assertEqual(task["prompt_routing_profile"], "clip_t5_english")
        self.assertIn("candid indoor workspace", task["effective_prompt_text"].lower())
        self.assertIn("natural, unstaged photograph", task["effective_prompt_2"].lower())
        self.assertIsNone(task["effective_prompt_3"])
        self.assertIsNone(task["effective_negative_prompt_text"])
        self.assertTrue(task["prompt_route_hash"].startswith("sha256:"))

    def test_sd35_routes_two_clip_inputs_and_full_t5_input(self) -> None:
        task = self._task("gen_sd35_medium_001")
        self.assertEqual(task["prompt_routing_profile"], "dual_clip_t5_english")
        self.assertEqual(task["effective_prompt_text"], task["effective_prompt_2"])
        self.assertNotEqual(task["effective_prompt_text"], task["effective_prompt_3"])
        self.assertEqual(
            task["effective_negative_prompt_text"], task["effective_negative_prompt_2"]
        )
        self.assertIsNotNone(task["effective_negative_prompt_3"])

    def test_native_models_keep_canonical_prompt(self) -> None:
        task = self._task("gen_qwen_image_2512_001")
        self.assertEqual(task["prompt_routing_profile"], "native_single")
        self.assertEqual(task["effective_prompt_text"], self.prompt["prompt_text"])
        self.assertIsNone(task["effective_prompt_2"])
        self.assertEqual(task["effective_negative_prompt_text"], self.prompt["negative_prompt_text"])

    def test_english_routing_profile_fails_closed_without_catalog(self) -> None:
        with self.assertRaisesRegex(ValueError, "requires an English route"):
            build_tasks(
                [self.prompt], self.registry, ["gen_flux1_dev_001"], base_seed=7,
                collection_date="20260718", sweep_override=1,
            )

    def test_prompt_generator_scope_produces_exact_assignments(self) -> None:
        first = dict(self.prompt)
        first["generator_ids"] = ["gen_qwen_image_2512_001"]
        second = dict(self.prompt)
        second["prompt_group_id"] = "pgrp_scope_test_second"
        second["prompt_variant_id"] = "pv_scope_test_second"
        second["generator_ids"] = ["gen_z_image_001"]
        tasks = build_tasks(
            [first, second], self.registry,
            ["gen_qwen_image_2512_001", "gen_z_image_001"],
            base_seed=7, collection_date="20260718", sweep_override=1,
        )
        self.assertEqual([task["generator_id"] for task in tasks], [
            "gen_qwen_image_2512_001", "gen_z_image_001"
        ])


class FormalCatalogTest(unittest.TestCase):
    def test_frozen_catalog_has_exact_scope_and_coverage(self) -> None:
        prompts = read_jsonl(PIPELINE_ROOT / "prompts" / "formal_open6_v1_prompts.jsonl")
        routes = json.loads(
            (PIPELINE_ROOT / "prompts" / "formal_open6_v1_routes_en.json").read_text()
        )
        report = json.loads(
            (PIPELINE_ROOT / "prompts" / "formal_open6_v1_catalog_report.json").read_text()
        )
        self.assertEqual(len(prompts), 4400)
        self.assertEqual(report["expanded_task_count"], 50500)
        self.assertEqual(len({record["prompt_group_id"] for record in prompts}), 4400)
        self.assertEqual(len({record["prompt_variant_id"] for record in prompts}), 4400)
        self.assertEqual({record["camera_anchor_card_id"] for record in prompts}, {
            f"SC{index:03d}" for index in range(1, 46)
        })
        self.assertEqual(len({record["prompt_slot_variant"] for record in prompts}), 10)
        self.assertEqual(set(routes["routes"]), {record["prompt_variant_id"] for record in prompts})
        self.assertTrue(all(record["generator_ids"] for record in prompts))
        self.assertLessEqual(
            max(len(route["prompt_en_short"].split()) for route in routes["routes"].values()),
            45,
        )

    def test_content_anchors_repeat_across_slot_variants(self) -> None:
        prompts = read_jsonl(PIPELINE_ROOT / "prompts" / "formal_open6_v1_prompts.jsonl")
        slots_by_anchor = {}
        for record in prompts:
            slots_by_anchor.setdefault(record["content_anchor_variant_id"], set()).add(
                record["prompt_slot_variant"]
            )
        self.assertTrue(any(len(slots) >= 5 for slots in slots_by_anchor.values()))


class SplitTest(unittest.TestCase):
    def test_prompt_and_seed_groups_never_cross_splits(self) -> None:
        records = []
        for group_index in range(30):
            for seed_index in range(4):
                records.append({
                    "sample_id": f"sample_{group_index:03d}_{seed_index}",
                    "prompt_group_id": f"prompt_group_{group_index:03d}",
                    "request_group_id": f"request_group_{group_index:03d}",
                    "seed_group_id": f"seed_group_{group_index:03d}",
                    "generator_id": "generator_a" if group_index % 2 else "generator_b",
                    "prompt_family": "people_portrait" if group_index % 3 else "object_product",
                    "qa_status": "pass",
                    "sample_status": "accepted",
                    "include_in_training": True,
                    "split": "pending_split",
                })
        assigned, report = assign_splits(records, seed=99)
        group_splits = {}
        for record in assigned:
            group_splits.setdefault(record["prompt_group_id"], set()).add(record["split"])
        self.assertTrue(all(len(splits) == 1 for splits in group_splits.values()))
        self.assertEqual(report["eligible_records"], 120)
        self.assertEqual(sum(report["actual_counts"].values()), 120)
        self.assertEqual(report["actual_counts"], report["target_counts"])
        self.assertEqual(assign_splits(records, seed=99)[1]["actual_counts"], report["actual_counts"])

    def test_content_anchor_slot_variants_never_cross_splits(self) -> None:
        records = []
        for anchor_index in range(20):
            for slot_index in range(2):
                records.append({
                    "sample_id": f"anchor_{anchor_index:03d}_slot_{slot_index}",
                    "content_anchor_variant_id": f"content_anchor_{anchor_index:03d}",
                    "prompt_group_id": f"prompt_group_{anchor_index:03d}_{slot_index}",
                    "request_group_id": f"request_group_{anchor_index:03d}_{slot_index}",
                    "seed_group_id": f"seed_group_{anchor_index:03d}_{slot_index}",
                    "generator_id": "generator_a",
                    "prompt_family": "indoor_scene",
                    "qa_status": "pass",
                    "sample_status": "accepted",
                    "include_in_training": True,
                })
        assigned, report = assign_splits(records, seed=101)
        anchor_splits = {}
        for record in assigned:
            anchor_splits.setdefault(record["content_anchor_variant_id"], set()).add(record["split"])
        self.assertTrue(all(len(splits) == 1 for splits in anchor_splits.values()))
        self.assertEqual(report["leakage_checks"]["content_anchor_variant_crosses_splits"], 0)


if __name__ == "__main__":
    unittest.main()
