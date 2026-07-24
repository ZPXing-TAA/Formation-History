from __future__ import annotations

import csv
import tempfile
import unittest
from pathlib import Path

import numpy as np

from semantic_alignment.captioning import (
    build_caption_anchor_manifest,
    build_prompt_catalog_from_captions,
    select_fill_tasks,
)
from semantic_alignment.io import read_jsonl, write_jsonl


class CaptioningTests(unittest.TestCase):
    def test_fixed_anchor_count_uses_every_cluster(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            camera_manifest = root / "camera.jsonl"
            embeddings = root / "camera.npy"
            assignments = root / "assignments.jsonl"
            summary = root / "clusters.csv"
            output = root / "anchors.jsonl"
            records = [
                {
                    "image_id": f"raise:{index}",
                    "image_path": f"/{index}.jpg",
                    "width": 1024,
                    "height": 768,
                }
                for index in range(8)
            ]
            write_jsonl(camera_manifest, records)
            np.save(
                embeddings,
                np.asarray(
                    [
                        [1.0, 0.00], [0.99, 0.01], [0.95, 0.05], [0.90, 0.10],
                        [0.00, 1.0], [0.01, 0.99], [0.05, 0.95], [0.10, 0.90],
                    ],
                    dtype=np.float32,
                ),
            )
            write_jsonl(
                assignments,
                [
                    {
                        "image_id": record["image_id"],
                        "cluster_id": index // 4,
                        "cluster_similarity": 1.0 - (index % 4) * 0.01,
                    }
                    for index, record in enumerate(records)
                ],
            )
            with summary.open("w", encoding="utf-8", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=["cluster_id", "shortfall"])
                writer.writeheader()
                writer.writerows(
                    [
                        {"cluster_id": 0, "shortfall": 0},
                        {"cluster_id": 1, "shortfall": 0},
                    ]
                )

            report = build_caption_anchor_manifest(
                camera_manifest,
                embeddings,
                assignments,
                summary,
                output,
                anchors_per_cluster=3,
                embedding_space_label="Qwen3-VL-Embedding-2B",
                cluster_seed=17,
            )

            anchors = read_jsonl(output)
            self.assertEqual(report["records"], 6)
            self.assertEqual(report["clusters"], 2)
            self.assertEqual({row["cluster_id"] for row in anchors}, {0, 1})
            self.assertEqual(len({row["image_id"] for row in anchors}), 6)
            self.assertEqual({row["semantic_embedding_space"] for row in anchors}, {"Qwen3-VL-Embedding-2B"})
            self.assertEqual({row["semantic_cluster_seed"] for row in anchors}, {17})

    def test_caption_to_prompt_catalog_and_exact_fill(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            captions = root / "captions.jsonl"
            prompts = root / "prompts.jsonl"
            routes = root / "routes.json"
            write_jsonl(
                captions,
                [
                    {
                        "caption_anchor_id": "raise-c02-a001",
                        "caption_status": "complete",
                        "cluster_id": 2,
                        "image_id": "raise:one",
                        "caption": "an ordinary street with low buildings",
                        "lighting": "overcast daylight",
                        "composition": "a wide eye-level view",
                        "width": 4288,
                        "height": 2848,
                    }
                ],
            )
            report = build_prompt_catalog_from_captions(captions, prompts, routes)
            prompt = read_jsonl(prompts)[0]
            self.assertEqual(report["prompts"], 1)
            self.assertEqual(prompt["semantic_cluster_id"], 2)
            self.assertEqual(prompt["render_style_family"], "photographic")
            self.assertTrue(routes.is_file())

            tasks = root / "expanded.jsonl"
            write_jsonl(
                tasks,
                [
                    {
                        "task_id": f"task-{i}",
                        "generator_id": "a" if i % 2 else "b",
                        "semantic_cluster_id": 2,
                        "caption_anchor_id": "raise-c02-a001",
                        "seed_index_in_group": (i % 4) + 1,
                    }
                    for i in range(8)
                ],
            )
            summary = root / "clusters.csv"
            with summary.open("w", encoding="utf-8", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=["cluster_id", "shortfall"])
                writer.writeheader()
                writer.writerow({"cluster_id": 2, "shortfall": 5})
            fill = root / "fill.jsonl"
            fill_report = select_fill_tasks(tasks, summary, fill)
            self.assertEqual(fill_report["records"], 5)
            self.assertEqual(len(read_jsonl(fill)), 5)


if __name__ == "__main__":
    unittest.main()
