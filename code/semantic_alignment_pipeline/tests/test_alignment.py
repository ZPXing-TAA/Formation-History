from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import numpy as np

from semantic_alignment.alignment import analyze_alignment
from semantic_alignment.io import read_jsonl, write_jsonl


class AlignmentTests(unittest.TestCase):
    def test_alignment_builds_target_sized_balanced_selection(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            camera_manifest = root / "camera.jsonl"
            candidate_manifest = root / "candidate.jsonl"
            camera_embeddings = root / "camera.npy"
            candidate_embeddings = root / "candidate.npy"
            output = root / "report"

            write_jsonl(
                camera_manifest,
                [
                    {"image_id": f"raise:{i}", "image_path": f"/{i}.tif", "native_tags": [tag]}
                    for i, tag in enumerate(["indoor", "indoor", "outdoor", "outdoor", "broken"])
                ],
            )
            write_jsonl(
                candidate_manifest,
                [
                    {
                        "image_id": f"planned:{i}",
                        "candidate_modality": "text",
                        "record_type": "planned_prompt",
                        "generator_id": "a" if i % 2 else "b",
                    }
                    for i in range(8)
                ],
            )
            np.save(
                camera_embeddings,
                np.asarray(
                    [[1.0, 0.0], [0.9, 0.1], [0.0, 1.0], [0.1, 0.9], [np.nan, np.nan]],
                    dtype=np.float32,
                ),
            )
            np.save(
                candidate_embeddings,
                np.asarray(
                    [[1.0, 0.0], [0.9, 0.1], [0.8, 0.2], [0.7, 0.3],
                     [0.0, 1.0], [0.1, 0.9], [0.2, 0.8], [0.3, 0.7]],
                    dtype=np.float32,
                ),
            )
            report = analyze_alignment(
                camera_manifest,
                camera_embeddings,
                output,
                candidate_manifest_path=candidate_manifest,
                candidate_embeddings_path=candidate_embeddings,
                clusters=2,
                desired_count=4,
                representative_count=1,
                seed=7,
            )
            selected = read_jsonl(output / "selected_candidates.jsonl")
            self.assertEqual(report["selected_count"], 4)
            self.assertEqual(report["camera_count"], 4)
            self.assertEqual(report["camera_embedding_error_count"], 1)
            self.assertEqual(report["alignment_evidence_level"], "planning_proxy")
            self.assertEqual(report["embedding_space"], "CLIP")
            self.assertEqual(len(selected), 4)
            self.assertTrue((output / "alignment_report.md").is_file())


if __name__ == "__main__":
    unittest.main()
