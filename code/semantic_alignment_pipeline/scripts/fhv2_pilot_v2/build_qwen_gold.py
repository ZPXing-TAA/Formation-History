#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFilter

from common import RUN_ID, ensure_pilot_root, save_png, sha256_file, write_json, write_jsonl


SIZE = 512


def checkerboard() -> Image.Image:
    image = Image.new("RGB", (SIZE, SIZE), "white")
    draw = ImageDraw.Draw(image)
    cell = 32
    for y in range(0, SIZE, cell):
        for x in range(0, SIZE, cell):
            value = 225 if (x // cell + y // cell) % 2 == 0 else 170
            draw.rectangle((x, y, x + cell, y + cell), fill=(value, value, value))
    return image


def overlay(source: Image.Image, mask: Image.Image, color: tuple[int, int, int]) -> Image.Image:
    tint = Image.new("RGB", source.size, color)
    alpha = mask.point(lambda value: 110 if value else 0)
    return Image.composite(tint, source, alpha)


def cutout(source: Image.Image, alpha: Image.Image) -> Image.Image:
    rgba = source.convert("RGBA")
    rgba.putalpha(alpha)
    base = checkerboard().convert("RGBA")
    base.alpha_composite(rgba)
    return base.convert("RGB")


def delta(left: Image.Image, right: Image.Image) -> Image.Image:
    a = left.convert("RGB")
    b = right.convert("RGB")
    pixels = []
    for av, bv in zip(a.getdata(), b.getdata()):
        d = tuple(min(255, abs(x - y) * 4) for x, y in zip(av, bv))
        pixels.append(d)
    image = Image.new("RGB", a.size)
    image.putdata(pixels)
    return image


def mask_case(kind: str) -> tuple[dict[str, Image.Image], dict[str, Any]]:
    source = Image.new("RGB", (SIZE, SIZE), (56, 92, 88))
    draw = ImageDraw.Draw(source)
    draw.ellipse((138, 105, 374, 391), fill=(246, 194, 54), outline=(255, 236, 153), width=7)
    draw.rectangle((246, 388, 266, 478), fill=(57, 121, 62))
    correct = Image.new("L", source.size, 0)
    md = ImageDraw.Draw(correct)
    md.ellipse((138, 105, 374, 391), fill=255)
    md.rectangle((246, 388, 266, 478), fill=255)
    if kind == "pass":
        mask = correct
        expected = "pass"
        note = "The mask covers the one complete yellow flower and stem without background."
    elif kind == "fail":
        mask = Image.new("L", source.size, 0)
        ImageDraw.Draw(mask).rectangle((0, 0, 170, SIZE), fill=255)
        expected = "fail"
        note = "The mask covers background and misses most of the flower."
    else:
        source = source.filter(ImageFilter.GaussianBlur(22))
        mask = correct.filter(ImageFilter.GaussianBlur(14))
        expected = "uncertain"
        note = "Heavy blur makes the true object boundary unavailable for a reliable verdict."
    return {
        "source": source,
        "mask_overlay": overlay(source, mask, (255, 50, 40)),
        "checkerboard_cutout": cutout(source, mask),
    }, {"expected_verdict": expected, "human_note": note}


def edit_case(kind: str) -> tuple[dict[str, Image.Image], dict[str, Any]]:
    source = Image.new("RGB", (SIZE, SIZE), (215, 222, 210))
    draw = ImageDraw.Draw(source)
    draw.rectangle((175, 155, 337, 317), fill=(190, 38, 43), outline=(80, 20, 20), width=5)
    draw.rectangle((40, 360, 130, 450), fill=(45, 96, 174))
    output = source.copy()
    out_draw = ImageDraw.Draw(output)
    out_draw.rectangle((175, 155, 337, 317), fill=(40, 88, 196), outline=(18, 39, 100), width=5)
    causal = Image.new("L", source.size, 0)
    ImageDraw.Draw(causal).rectangle((155, 135, 357, 337), fill=255)
    support = Image.new("L", source.size, 0)
    ImageDraw.Draw(support).rectangle((175, 155, 337, 317), fill=255)
    if kind == "pass":
        expected = "pass"
        note = "Only the central square changes from red to blue and S is tighter than M."
    elif kind == "fail":
        out_draw.ellipse((382, 45, 475, 138), fill=(230, 120, 26))
        expected = "fail"
        note = "The requested change occurs, but an unrelated orange object is added outside M."
    else:
        output = output.filter(ImageFilter.GaussianBlur(24))
        expected = "uncertain"
        note = "The output is too blurred to confirm preservation or the exact semantic support."
    return {
        "source": source,
        "output": output,
        "causal_mask_overlay": overlay(source, causal, (255, 55, 45)),
        "semantic_support_overlay": overlay(output, support, (36, 210, 80)),
        "delta_preview": delta(source, output),
    }, {"expected_verdict": expected, "human_note": note}


def placement_case(kind: str) -> tuple[dict[str, Image.Image], dict[str, Any]]:
    foreground = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    fd = ImageDraw.Draw(foreground)
    fd.ellipse((196, 106, 316, 244), fill=(45, 132, 65, 255))
    fd.rectangle((214, 224, 298, 336), fill=(173, 92, 43, 255))
    fd.polygon(((206, 336), (306, 336), (286, 400), (226, 400)), fill=(98, 52, 27, 255))
    background = Image.new("RGB", (SIZE, SIZE), (175, 207, 226))
    bd = ImageDraw.Draw(background)
    bd.rectangle((0, 286, SIZE, SIZE), fill=(190, 160, 118))
    bd.line((0, 286, SIZE, 286), fill=(100, 74, 50), width=5)
    composite = background.copy().convert("RGBA")
    if kind == "pass":
        shadow = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
        ImageDraw.Draw(shadow).ellipse((181, 383, 345, 425), fill=(30, 25, 18, 90))
        shadow = shadow.filter(ImageFilter.GaussianBlur(9))
        composite.alpha_composite(shadow)
        composite.alpha_composite(foreground, (0, 0))
        expected = "pass"
        note = "The potted plant contacts the tabletop and has a compatible contact shadow."
    elif kind == "fail":
        shifted = foreground.crop((0, 75, SIZE, SIZE)).resize((360, 307))
        composite.alpha_composite(shifted, (76, 0))
        expected = "fail"
        note = "The plant floats in the sky without a support surface or contact shadow."
    else:
        composite.alpha_composite(foreground, (0, 0))
        cover = Image.new("RGBA", (SIZE, SIZE), (120, 120, 120, 225))
        ImageDraw.Draw(cover).rectangle((110, 270, 402, 430), fill=(120, 120, 120, 235))
        composite.alpha_composite(cover)
        expected = "uncertain"
        note = "The contact region is occluded, so grounding cannot be verified from visible evidence."
    return {
        "foreground_cutout": cutout(foreground.convert("RGB"), foreground.getchannel("A")),
        "background": background,
        "composite": composite.convert("RGB"),
    }, {"expected_verdict": expected, "human_note": note}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    root = ensure_pilot_root(args.root)
    request_path = root / "shared/qwen/gold/gold_requests_v1.jsonl"
    ledger_path = root / "shared/qwen/gold/human_gold_v1.jsonl"
    if request_path.exists() or ledger_path.exists():
        raise FileExistsError("gold calibration artifacts already exist")
    requests = []
    gold = []
    definitions = []
    for kind in ("pass", "fail", "uncertain"):
        definitions.append(("mask_quality", kind, mask_case(kind), 2, "semantic_object_mask"))
        definitions.append(("edit_compliance", kind, edit_case(kind), 5, "local_semantic_edit"))
        definitions.append(("placement_plausibility", kind, placement_case(kind), 7, "single_insert"))
    for task, kind, (images, human), part, profile in definitions:
        request_id = f"gold-{task}-{kind}"
        case_dir = root / "shared/qwen/gold/assets" / request_id
        image_rows = []
        for role, image in images.items():
            path = case_dir / f"{role}.png"
            save_png(image, path)
            image_rows.append({"role": role, "path": str(path), "sha256": sha256_file(path)})
        if task == "mask_quality":
            context = {"target_description": "one complete yellow flower with its green stem", "target_count": 1}
        elif task == "edit_compliance":
            context = {
                "operation_description": "change only the central square from red to blue",
                "operation_family": "attribute_modify",
                "target_description": "the single central square",
                "expected_count_delta": 0,
            }
        else:
            context = {
                "foreground_description": "one potted green plant",
                "placement_intent": "place the plant upright on the horizontal tabletop",
                "support_surface_description": "the brown tabletop below the blue wall",
            }
        requests.append(
            {
                "schema_version": "fh_visual_quality_request_v1",
                "request_id": request_id,
                "task": task,
                "profile": profile,
                "part": part,
                "context": context,
                "images": image_rows,
            }
        )
        gold.append(
            {
                "schema_version": "fh_qwen_human_gold_v1",
                "run_id": RUN_ID,
                "request_id": request_id,
                "task": task,
                "expected_verdict": human["expected_verdict"],
                "human_note": human["human_note"],
                "reviewer": "codex_agent_visual_reference_author",
                "formal_admission": False,
            }
        )
    write_jsonl(request_path, requests)
    write_jsonl(ledger_path, gold)
    write_json(
        root / "shared/qwen/gold/gold_set_report_v1.json",
        {
            "schema_version": "fh_qwen_gold_set_report_v1",
            "run_id": RUN_ID,
            "request_count": len(requests),
            "tasks": sorted({row["task"] for row in requests}),
            "verdicts": ["pass", "fail", "uncertain"],
            "purpose": "obvious-case calibration only; not a formal acceptance threshold",
            "formal_admission": False,
        },
    )
    print(json.dumps({"requests": len(requests), "request_manifest": str(request_path)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
