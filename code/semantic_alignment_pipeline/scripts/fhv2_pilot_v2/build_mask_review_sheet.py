#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path

from PIL import Image, ImageDraw

from common import ensure_pilot_root, save_png, write_json


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--results", type=Path, required=True)
    parser.add_argument("--output-name", required=True)
    args = parser.parse_args()
    root = ensure_pilot_root(args.root)
    with args.results.open(encoding="utf-8") as handle:
        rows = [json.loads(line) for line in handle if line.strip()]
    tile = 230
    roles = ("source", "mask_overlay", "checkerboard_cutout", "alpha_preview")
    sheet = Image.new("RGB", (len(roles) * tile, len(rows) * (tile + 34)), "white")
    draw = ImageDraw.Draw(sheet)
    for row_index, row in enumerate(rows):
        source_path = Path(row["source_path"])
        paths = {
            "source": source_path,
            **{role: root / row["artifacts"][role]["path"] for role in roles[1:]},
        }
        for column, role in enumerate(roles):
            image = Image.open(paths[role]).convert("RGB")
            image.thumbnail((tile, tile), Image.Resampling.LANCZOS)
            x = column * tile + (tile - image.width) // 2
            y = row_index * (tile + 34)
            sheet.paste(image, (x, y))
        y = row_index * (tile + 34) + tile + 3
        draw.text((4, y), f"{row['target_id']} | source / mask / cutout / alpha", fill="black")
        draw.text((4, y + 15), f"machine={row['machine_gate']} area={row.get('metrics', {}).get('area_fraction', 0):.4f}", fill="black")
    output = root / "shared/segmentation" / f"{args.output_name}.png"
    artifact = save_png(sheet, output)
    write_json(
        root / "shared/segmentation" / f"{args.output_name}.report.json",
        {
            "schema_version": "fhv2_mask_review_sheet_v2",
            "rows": len(rows),
            "roles": list(roles),
            "artifact": artifact,
            "human_review_status": "pending",
            "formal_admission": False,
        },
    )
    print(json.dumps({"rows": len(rows), "output": str(output)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
