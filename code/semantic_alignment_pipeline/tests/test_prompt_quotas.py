from __future__ import annotations

import csv
import json
import tempfile
import unittest
from pathlib import Path

from semantic_alignment.prompt_quotas import build_prompt_quotas


class PromptQuotaTests(unittest.TestCase):
    def test_builds_category_quotas_from_complete_real_distribution(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            summary = root / "clusters.csv"
            with summary.open("w", encoding="utf-8", newline="") as handle:
                writer = csv.DictWriter(
                    handle,
                    fieldnames=["cluster_id", "raise_count", "candidate_count"],
                )
                writer.writeheader()
                writer.writerows(
                    [
                        {"cluster_id": 0, "raise_count": 3, "candidate_count": 5},
                        {"cluster_id": 1, "raise_count": 1, "candidate_count": 3},
                    ]
                )
            mapping = root / "map.json"
            mapping.write_text(
                json.dumps(
                    {
                        "reference_count": 4,
                        "embedding_space": "test",
                        "cluster_seed": 7,
                        "categories": [
                            {"category_id": "major", "label": "Major"},
                            {"category_id": "minor", "label": "Minor"},
                        ],
                        "clusters": [
                            {
                                "cluster_id": 0,
                                "category_id": "major",
                                "semantic_summary": "major content",
                                "review_status": "reviewed",
                            },
                            {
                                "cluster_id": 1,
                                "category_id": "minor",
                                "semantic_summary": "minor content",
                                "review_status": "reviewed",
                            },
                        ],
                    }
                ),
                encoding="utf-8",
            )

            report = build_prompt_quotas(
                summary, mapping, root / "output", target_t2i_count=8
            )
            quota = json.loads(
                (root / "output/t2i_prompt_quotas.json").read_text(encoding="utf-8")
            )
            by_category = {row["category_id"]: row for row in quota["categories"]}

            self.assertEqual(report["reference_records"], 4)
            self.assertEqual(by_category["major"]["prompt_target_quota"], 6)
            self.assertEqual(by_category["minor"]["prompt_target_quota"], 2)
            self.assertEqual(report["supplement_total"], 1)
            self.assertEqual(report["reduce_or_replace_total"], 1)


if __name__ == "__main__":
    unittest.main()
