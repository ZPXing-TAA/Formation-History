#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any


PIPELINE_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = PIPELINE_ROOT / "configs" / "formal_open6_v1.json"
DEFAULT_PROMPTS = PIPELINE_ROOT / "prompts" / "formal_open6_v1_prompts.jsonl"
DEFAULT_ROUTES = PIPELINE_ROOT / "prompts" / "formal_open6_v1_routes_en.json"
DEFAULT_REPORT = PIPELINE_ROOT / "prompts" / "formal_open6_v1_catalog_report.json"

FAMILIES = (
    "people_portrait",
    "object_product",
    "indoor_scene",
    "outdoor_scene",
    "night_lowlight",
    "illustration_graphic",
    "text_poster_card",
)

GENERATOR_ORDER = (
    "gen_flux1_dev_001",
    "gen_qwen_image_2512_001",
    "gen_z_image_001",
    "gen_z_image_turbo_001",
    "gen_sd35_medium_001",
    "gen_sd35_large_001",
)

SLOTS = (
    ("PV_S01_base_view", 20, "标准视角、中等距离、正常曝光", "normal viewpoint, medium distance, neutral exposure", "base", "medium", "normal", "normal"),
    ("PV_S02_darker", 8, "保持内容不变，整体压暗约一档并控制高光", "keep the content fixed, render about one stop darker, and control highlights", "base", "medium", "normal", "darker"),
    ("PV_S03_brighter", 8, "保持内容不变，整体提亮约一档并抬升阴影", "keep the content fixed, render about one stop brighter, and gently lift shadows", "base", "medium", "normal", "brighter"),
    ("PV_S04_ultrawide_like", 10, "更广视角，主体略小，边缘透视明显但自然", "use a wider field of view, a slightly smaller subject, and natural edge perspective", "base", "farther", "ultrawide_like", "normal"),
    ("PV_S05_tele_like", 10, "更窄视角，主体集中，背景有轻微压缩感", "use a narrower field of view, concentrated subject framing, and mild background compression", "base", "tight", "tele_like", "normal"),
    ("PV_S06_left_oblique", 10, "从左侧约三十度斜向观察", "view the same content obliquely from about thirty degrees to the left", "left_oblique", "medium", "normal", "normal"),
    ("PV_S07_right_oblique", 10, "从右侧约三十度斜向观察", "view the same content obliquely from about thirty degrees to the right", "right_oblique", "medium", "normal", "normal"),
    ("PV_S08_high_angle", 8, "高机位俯拍，俯角约二十至三十度", "use a high camera position looking down by roughly twenty to thirty degrees", "high_angle", "medium", "normal", "normal"),
    ("PV_S09_low_angle", 8, "低机位仰拍，仰角约二十至三十度", "use a low camera position looking up by roughly twenty to thirty degrees", "low_angle", "medium", "normal", "normal"),
    ("PV_S10_distance_shift", 8, "改变拍摄距离约百分之三十至五十，形成不同景别", "change the shooting distance by roughly thirty to fifty percent to create a different framing scale", "base", "farther", "normal", "normal"),
)

MODULES = {
    "M01": "M01_indoor_workspace_home",
    "M02": "M02_outdoor_urban",
    "M03": "M03_outdoor_nature_sky",
    "M04": "M04_document_text_product",
    "M05": "M05_people_hands",
    "M06": "M06_screen_print_reflective",
    "M07": "M07_lowlight_night_flash",
}


def _card(card_id: str, module: str, weight: int, zh: str, en: str, families: list[str]) -> dict[str, Any]:
    return {
        "card_id": card_id,
        "module": MODULES[module],
        "weight": weight,
        "topic_zh": zh,
        "topic_en": en,
        "families": families,
    }


CARD_SPECS = (
    _card("SC001", "M01", 1200, "有电脑、杯子、书本、充电线和文具的日常桌面", "an everyday desk with a computer, mug, books, charging cables, and stationery", ["indoor_scene", "object_product"]),
    _card("SC002", "M01", 1200, "高低不一的书本、横放书堆、植物和收纳盒组成的书架", "a lived-in bookshelf with mixed book heights, horizontal stacks, a plant, and storage boxes", ["indoor_scene", "object_product"]),
    _card("SC003", "M01", 1200, "普通厨房台面、食品包装、调味瓶和餐具", "an ordinary kitchen counter with food packages, condiment bottles, and utensils", ["indoor_scene", "object_product"]),
    _card("SC004", "M01", 1200, "有显示器、键盘、文件和个人物品的办公桌", "an office desk with a monitor, keyboard, documents, and personal items", ["indoor_scene", "object_product"]),
    _card("SC005", "M01", 1100, "维修台上的手工具、小型电子零件和连接线", "hand tools, small electronic components, and cables on a repair bench", ["indoor_scene", "object_product"]),
    _card("SC006", "M01", 900, "带有褶皱、接缝和使用痕迹的布料或沙发表面", "fabric or sofa surfaces with folds, seams, and signs of use", ["indoor_scene", "object_product"]),
    _card("SC007", "M01", 1000, "室内植物、花盆、叶片纹理和周围家具", "indoor plants, pots, leaf textures, and nearby furniture", ["indoor_scene", "object_product"]),
    _card("SC008", "M01", 900, "普通走廊、房门、门牌和墙面细节", "an ordinary corridor with doors, room signs, and wall details", ["indoor_scene"]),
    _card("SC024", "M01", 900, "布料、针织物、纤维和细微表面纹理的近景", "a close view of fabric, knit material, fibers, and fine surface texture", ["indoor_scene"]),
    _card("SC027", "M01", 900, "有结疤、划痕和自然色差的木纹桌面", "a wood-grain tabletop with knots, scratches, and natural color variation", ["indoor_scene"]),
    _card("SC029", "M01", 500, "带有轻微污迹、阴影和不均匀纹理的白墙或纯色墙面", "a white or plain wall with faint marks, shadows, and uneven texture", ["indoor_scene"]),
    _card("SC030", "M01", 500, "放在普通桌面上的空白纸张、纸边和轻微褶皱", "blank paper on an ordinary desk with visible edges and mild creases", ["indoor_scene"]),
    _card("SC031", "M01", 500, "室内角落里的柔和暗部、层次阴影和少量可辨细节", "soft dark regions, layered shadows, and limited visible detail in an indoor corner", ["indoor_scene"]),
    _card("SC009", "M02", 2200, "普通城市街道、旧建筑立面、行人和道路设施", "an ordinary city street with aging building facades, pedestrians, and road infrastructure", ["outdoor_scene"]),
    _card("SC010", "M02", 1800, "社区店铺、招牌、橱窗和门面细节", "neighborhood shops, signs, display windows, and storefront details", ["outdoor_scene"]),
    _card("SC012", "M02", 1800, "道路上的普通车辆、车道、路缘和交通环境", "ordinary vehicles, lanes, curbs, and surrounding road context", ["outdoor_scene"]),
    _card("SC013", "M02", 1700, "路牌、方向标识、地面文字和道路标线", "road signs, directional markers, ground text, and lane markings", ["outdoor_scene"]),
    _card("SC025", "M02", 1500, "砖墙、水泥墙面、修补痕迹和城市表面纹理", "brick and concrete walls with repair marks and urban surface texture", ["outdoor_scene"]),
    _card("SC011", "M03", 2200, "公园里的树叶、草地、小路和自然层次", "park foliage, grass, paths, and layered natural vegetation", ["outdoor_scene"]),
    _card("SC014", "M03", 1300, "天空、云层、低纹理亮背景和细微色阶", "sky, cloud layers, low-texture bright backgrounds, and subtle tonal gradients", ["outdoor_scene"]),
    _card("SC015", "M03", 1700, "逆光或明暗反差明显的高动态范围自然场景", "a backlit natural scene with strong highlight-shadow contrast and high dynamic range", ["outdoor_scene"]),
    _card("SC016", "M03", 1800, "湖面、水波、树叶倒影和不规则高光", "a lake surface with ripples, leaf reflections, and irregular highlights", ["outdoor_scene"]),
    _card("SC018", "M04", 1800, "带有标题、段落、表格或页边距的 A4 文档", "an A4 document with headings, paragraphs, tables, or page margins", ["object_product", "illustration_graphic", "text_poster_card"]),
    _card("SC019", "M04", 1700, "彩色海报、杂志版面、图片和分栏排版", "a colorful poster or magazine layout with images and columns", ["object_product", "illustration_graphic", "text_poster_card"]),
    _card("SC020", "M04", 1800, "菜单、票据、价格列表和略不完美的版式", "a menu or receipt with prices and a slightly imperfect real-world layout", ["object_product", "illustration_graphic", "text_poster_card"]),
    _card("SC021", "M04", 1500, "带有手写笔记、划线、箭头和修改痕迹的纸张", "paper with handwritten notes, underlines, arrows, and revisions", ["object_product", "illustration_graphic", "text_poster_card"]),
    _card("SC022", "M04", 2200, "带有品牌区、说明文字、条码和折痕的商品包装", "product packaging with branding areas, instructions, a barcode, and folds", ["object_product", "illustration_graphic", "text_poster_card"]),
    _card("SC023", "M04", 2000, "中英文或多语言文字共同出现的实用版面", "a practical layout containing Chinese, English, or other multilingual text", ["object_product", "illustration_graphic", "text_poster_card"]),
    _card("SC026", "M05", 1200, "自然发丝、纤维、皮肤边缘和细小局部结构", "natural hair strands, fibers, skin edges, and fine local structure", ["people_portrait"]),
    _card("SC032", "M05", 2000, "已授权成年人的自然正面人像和普通表情", "a natural front-facing portrait of a consenting adult with an ordinary expression", ["people_portrait"]),
    _card("SC033", "M05", 1800, "已授权成年人的侧面或三分之二侧面人像", "a profile or three-quarter portrait of a consenting adult", ["people_portrait"]),
    _card("SC034", "M05", 2200, "成年人双手操作日常物体、工具或小型设备", "an adult's hands operating an everyday object, tool, or small device", ["people_portrait"]),
    _card("SC035", "M05", 1800, "两到四名已授权成年人自然互动的半身或多人场景", "a half-body or group scene with two to four consenting adults interacting naturally", ["people_portrait"]),
    _card("SC028", "M06", 800, "屏幕像素、子像素、摩尔纹和局部显示细节", "screen pixels, subpixels, moire patterns, and local display detail", ["object_product", "illustration_graphic", "text_poster_card"]),
    _card("SC036", "M06", 1300, "显示天气、消息、地图或普通应用界面的手机屏幕", "a phone screen displaying weather, messages, maps, or an ordinary app interface", ["object_product", "illustration_graphic", "text_poster_card"]),
    _card("SC037", "M06", 1200, "笔记本电脑或显示器上的普通窗口、网页和界面", "ordinary windows, web pages, and interfaces on a laptop or monitor", ["object_product", "illustration_graphic", "text_poster_card"]),
    _card("SC038", "M06", 1100, "打印在普通纸上的图像、图表、文字和纸张纹理", "images, charts, and text printed on ordinary paper with visible paper texture", ["object_product", "illustration_graphic", "text_poster_card"]),
    _card("SC039", "M06", 1100, "光面或照片纸上的打印图像、反光和纸边", "a printed image on glossy or photo paper with reflections and visible paper edges", ["object_product", "illustration_graphic", "text_poster_card"]),
    _card("SC044", "M06", 800, "玻璃、透明容器、折射边缘和透过物体看到的背景", "glass and transparent containers with refracted edges and a visible background", ["object_product", "illustration_graphic", "text_poster_card"]),
    _card("SC045", "M06", 700, "金属或塑料表面上的复杂反光、划痕和环境映射", "complex reflections, scratches, and environment mapping on metal or plastic surfaces", ["object_product", "illustration_graphic", "text_poster_card"]),
    _card("SC017", "M07", 1200, "普通夜间街道、路灯、车辆和受控高光", "an ordinary night street with streetlights, vehicles, and controlled highlights", ["night_lowlight"]),
    _card("SC040", "M07", 1200, "室内低光桌面静物、局部暖光和可辨暗部", "an indoor low-light tabletop still life with localized warm light and readable shadows", ["night_lowlight"]),
    _card("SC041", "M07", 1100, "暗环境中的小点光源、灯串、指示灯或远处窗光", "small point light sources, string lights, indicators, or distant window light in darkness", ["night_lowlight"]),
    _card("SC042", "M07", 900, "具有噪声、运动物体和复杂亮暗关系的夜景压力场景", "a difficult night scene with noise, moving subjects, and complex highlight-shadow relationships", ["night_lowlight"]),
    _card("SC043", "M07", 600, "被直接闪光灯照亮的普通物体、明显阴影和亮部衰减", "ordinary objects lit by direct flash with visible shadows and highlight falloff", ["night_lowlight"]),
)

FAMILY_VARIANTS = {
    "people_portrait": (
        ("穿着普通日常服装，姿态自然且不刻意摆拍", "wearing ordinary daily clothing with natural, unstaged posture"),
        ("年龄与外观具有现实多样性，表情轻微且自然", "showing realistic diversity in age and appearance with a subtle natural expression"),
        ("动作处于进行中，手臂、衣物和背景关系合理", "captured during an ongoing action with plausible arms, clothing, and background relationships"),
        ("室内窗光与顶灯混合，皮肤和发丝保留真实细节", "lit by mixed window and ceiling light with realistic skin and hair detail"),
        ("构图略有生活化偏移，不采用证件照或时尚大片风格", "using a slightly imperfect everyday composition rather than an ID photo or fashion shoot"),
        ("主体与周围家具或物体有自然空间关系", "maintaining a natural spatial relationship between the subject and nearby furniture or objects"),
    ),
    "object_product": (
        ("由两到五件相关日常物品组成，摆放自然且略有使用痕迹", "containing two to five related everyday items arranged naturally with mild signs of use"),
        ("材质包含细小划痕、灰尘、折痕或指纹等真实细节", "showing realistic material detail such as small scratches, dust, folds, or fingerprints"),
        ("主体不完全居中，周围保留少量真实环境线索", "placing the subject slightly off center with a few genuine environmental cues around it"),
        ("包含一个主要物体和两件辅助物体，尺度与遮挡关系合理", "including one main object and two supporting objects with plausible scale and occlusion"),
        ("使用普通家居或办公环境光，不采用无影棚产品摄影", "using ordinary home or office light rather than shadowless studio product lighting"),
        ("表面反射、边缘和接触阴影符合物理关系", "preserving physically plausible reflections, edges, and contact shadows"),
    ),
    "indoor_scene": (
        ("空间有人使用过的痕迹，物品分布自然且不过度整洁", "showing signs of recent use with a natural arrangement that is not excessively tidy"),
        ("包含前景、中景和少量背景细节，空间尺度可信", "including foreground, middle-ground, and limited background detail with believable room scale"),
        ("采用普通住宅或工作场所的混合照明和真实材质", "using ordinary mixed lighting and realistic materials from a home or workplace"),
        ("保留轻微灰尘、磨损、褶皱和不对称布局", "retaining mild dust, wear, folds, and an asymmetric layout"),
        ("场景中主体数量适中，避免样板间式空旷或堆满物品", "using a moderate number of subjects without showroom emptiness or excessive clutter"),
        ("墙面、地面和家具之间的透视与接触关系自然", "keeping perspective and contact relationships natural across walls, floors, and furniture"),
    ),
    "outdoor_scene": (
        ("场景不含著名地标，保留普通公共空间的真实细节", "avoiding famous landmarks and preserving the detail of an ordinary public space"),
        ("包含不同距离的主体，空气透视与尺度变化自然", "including subjects at several distances with natural atmospheric perspective and scale change"),
        ("天气和光线平常，色彩不过度戏剧化或滤镜化", "using ordinary weather and light without dramatic color grading or filters"),
        ("地面、建筑或植被具有不规则纹理和现实使用痕迹", "showing irregular texture and real-world wear on ground, buildings, or vegetation"),
        ("画面包含少量偶然元素，但不形成刻意摆拍的中心", "including a few incidental elements without arranging a staged central subject"),
        ("高光、阴影和远近层次符合普通手机或相机照片", "using highlights, shadows, and depth layers consistent with an ordinary phone or camera photograph"),
    ),
    "night_lowlight": (
        ("暗部保留轻微噪声和可辨细节，高光不溢出", "retaining mild natural noise and readable shadow detail without blown highlights"),
        ("只有一到两个主要光源，色温关系自然", "using only one or two main light sources with a natural color-temperature relationship"),
        ("主体边缘、接触阴影和反射在低光下仍然可信", "keeping subject edges, contact shadows, and reflections plausible in low light"),
        ("构图普通且略有手持摄影感，不采用电影海报灯光", "using an ordinary, slightly handheld composition rather than movie-poster lighting"),
        ("明暗过渡柔和但不被过度降噪，保留真实曝光限制", "using gradual tonal transitions without excessive denoising and preserving realistic exposure limits"),
        ("背景信息有限但可辨，避免纯黑或霓虹赛博朋克风格", "keeping limited but readable background information and avoiding pure black or neon cyberpunk styling"),
    ),
    "illustration_graphic": (
        ("采用编辑插画风格，形状、层次和颜色关系清楚", "using an editorial illustration style with clear shapes, layers, and color relationships"),
        ("采用扁平与轻微纹理结合的图形语言，避免套用现成品牌", "combining flat graphic forms with mild texture while avoiding existing brands"),
        ("用有限色板和清晰视觉层级表达主题", "expressing the subject with a limited palette and a clear visual hierarchy"),
        ("包含合理留白、主次元素和非对称构图", "including plausible negative space, primary and secondary elements, and an asymmetric composition"),
        ("图形边缘清楚但不过度完美，保留轻微印刷或纸张质感", "using clear but not excessively perfect edges with mild print or paper texture"),
        ("整体为原创通用设计，不模仿特定艺术家或受保护角色", "using an original generic design without imitating a named artist or protected character"),
    ),
    "text_poster_card": (
        ("版面含一个主标题、三到六条短信息和少量辅助标记", "using one main heading, three to six short information lines, and a few secondary marks"),
        ("文字层级、边距和对齐真实但略有不完美", "using realistic but slightly imperfect text hierarchy, margins, and alignment"),
        ("包含价格、日期、编号或简短说明中的两类信息", "including two information types chosen from prices, dates, numbers, or short descriptions"),
        ("版面与周围纸张、屏幕或包装载体关系合理", "maintaining a plausible relationship between the layout and its paper, screen, or packaging carrier"),
        ("字体大小有变化，正文密度中等，不做纯装饰性假字", "varying font sizes with medium body-text density and avoiding purely decorative fake lettering"),
        ("保留轻微折痕、反光、像素或印刷误差等载体特征", "retaining carrier cues such as mild folds, reflections, pixels, or print imperfections"),
    ),
}

TEXT_TITLES = (
    ("今日菜单", "TODAY'S MENU"),
    ("社区指南", "LOCAL GUIDE"),
    ("每周记录", "WEEKLY NOTES"),
    ("活动安排", "EVENT SCHEDULE"),
    ("使用说明", "QUICK INSTRUCTIONS"),
    ("价格一览", "PRICE LIST"),
    ("天气提示", "WEATHER NOTICE"),
    ("本月精选", "MONTHLY PICKS"),
    ("访客须知", "VISITOR INFORMATION"),
    ("产品信息", "PRODUCT DETAILS"),
)

CLIP_SLOT_TEXT = {
    "PV_S01_base_view": "normal eye-level view and neutral exposure",
    "PV_S02_darker": "same scene rendered one stop darker",
    "PV_S03_brighter": "same scene rendered one stop brighter",
    "PV_S04_ultrawide_like": "wider view with natural edge perspective",
    "PV_S05_tele_like": "narrower view with mild background compression",
    "PV_S06_left_oblique": "thirty-degree left oblique view",
    "PV_S07_right_oblique": "thirty-degree right oblique view",
    "PV_S08_high_angle": "high-angle view looking down",
    "PV_S09_low_angle": "low-angle view looking up",
    "PV_S10_distance_shift": "shooting distance changed by about forty percent",
}

CLIP_VARIANTS = {
    "people_portrait": (
        "natural adult subject and unstaged pose",
        "realistic skin, hair, hands, and clothing",
        "ordinary ongoing action with plausible anatomy",
    ),
    "object_product": (
        "used everyday items with realistic texture",
        "plausible reflections, edges, and contact shadows",
        "casual arrangement with mild wear and dust",
    ),
    "indoor_scene": (
        "lived-in and slightly imperfect arrangement",
        "ordinary mixed light and realistic room scale",
        "natural clutter, wear, folds, and asymmetry",
    ),
    "outdoor_scene": (
        "ordinary public space without famous landmarks",
        "natural weather, scale, and atmospheric perspective",
        "realistic ground, building, or vegetation texture",
    ),
    "night_lowlight": (
        "readable shadows with mild natural noise",
        "one or two practical lights and controlled highlights",
        "ordinary handheld low-light photography",
    ),
    "illustration_graphic": (
        "original editorial design with clear hierarchy",
        "controlled palette, coherent shapes, and mild texture",
        "asymmetric generic design without protected characters",
    ),
    "text_poster_card": (
        "legible hierarchy with realistic carrier texture",
        "plausible margins, short information lines, and numbers",
        "slightly imperfect real-world layout",
    ),
}

NEGATIVES = {
    "people_portrait": (
        "名人，儿童，额外手指，融合手指，重复面孔，多余肢体，蜡像皮肤，时尚大片，水印",
        "celebrity, child, extra fingers, fused fingers, duplicate face, extra limbs, waxy skin, fashion shoot, watermark",
    ),
    "object_product": (
        "悬浮物体，融化结构，错误反射，重复物体，无影棚广告，过度光滑，模糊，水印",
        "floating objects, melted structure, impossible reflections, duplicated objects, shadowless advertising photo, excessive gloss, blur, watermark",
    ),
    "indoor_scene": (
        "完美样板间，极端整洁，错误透视，重复家具，过饱和，电影灯光，水印",
        "perfect showroom, extreme tidiness, incorrect perspective, duplicated furniture, oversaturation, cinematic lighting, watermark",
    ),
    "outdoor_scene": (
        "著名地标，赛博朋克，空无一人的街道，极端 HDR，错误透视，油画，水印",
        "famous landmark, cyberpunk, completely empty street, extreme HDR, incorrect perspective, oil painting, watermark",
    ),
    "night_lowlight": (
        "纯黑暗部，霓虹赛博朋克，电影海报，过度降噪，严重过曝，水印",
        "pure black shadows, neon cyberpunk, movie poster, excessive denoising, severe overexposure, watermark",
    ),
    "illustration_graphic": (
        "知名角色，品牌标志，艺术家模仿，照片拼贴，乱码，低清晰度，水印",
        "famous character, brand logo, named-artist imitation, photo collage, gibberish, low clarity, watermark",
    ),
    "text_poster_card": (
        "装饰性假字，乱码，悬浮纸张，错误透视，缺失标题，完美矢量模板，水印",
        "decorative fake letters, gibberish, floating paper, incorrect perspective, missing heading, perfect vector template, watermark",
    ),
}


def stable_int(*parts: object, modulo: int = 2_147_483_647) -> int:
    payload = "\x1f".join(str(part) for part in parts).encode("utf-8")
    return int.from_bytes(hashlib.sha256(payload).digest()[:8], "big") % modulo


def allocate(total: int, weights: dict[str, int], capacities: dict[str, int] | None = None) -> dict[str, int]:
    if total < 0 or not weights:
        raise ValueError("invalid allocation request")
    keys = sorted(weights)
    weight_sum = sum(weights.values())
    raw = {key: total * weights[key] / weight_sum for key in keys}
    result = {}
    for key in keys:
        cap = capacities[key] if capacities is not None else total
        result[key] = min(math.floor(raw[key]), cap)
    remaining = total - sum(result.values())
    order = sorted(
        keys,
        key=lambda key: (-(raw[key] - math.floor(raw[key])), stable_int("allocation", key)),
    )
    while remaining:
        progressed = False
        for key in order:
            cap = capacities[key] if capacities is not None else total
            if result[key] < cap:
                result[key] += 1
                remaining -= 1
                progressed = True
                if not remaining:
                    break
        if not progressed:
            raise ValueError("allocation capacity is smaller than requested total")
    return result


def slot_weights(card_id: str) -> dict[str, int]:
    weights = {slot[0]: slot[1] for slot in SLOTS}
    if card_id == "SC014":
        weights["PV_S03_brighter"], weights["PV_S05_tele_like"] = 12, 6
    elif card_id == "SC015":
        weights["PV_S02_darker"], weights["PV_S10_distance_shift"] = 12, 4
    elif card_id == "SC024":
        weights["PV_S05_tele_like"], weights["PV_S04_ultrawide_like"] = 14, 6
    elif card_id == "SC026":
        weights["PV_S05_tele_like"], weights["PV_S10_distance_shift"] = 14, 4
    elif card_id == "SC028":
        weights["PV_S05_tele_like"] = 14
        weights["PV_S06_left_oblique"] = 8
        weights["PV_S07_right_oblique"] = 8
    elif card_id in {"SC036", "SC037", "SC040", "SC041", "SC042"}:
        weights["PV_S02_darker"], weights["PV_S03_brighter"] = 12, 4
    elif card_id == "SC043":
        weights["PV_S03_brighter"], weights["PV_S02_darker"] = 12, 4
    if sum(weights.values()) != 100:
        raise AssertionError(f"slot weights do not sum to 100 for {card_id}")
    return weights


def language_for(prompt_group_id: str) -> str:
    bucket = stable_int("language", prompt_group_id, modulo=20)
    if bucket < 8:
        return "zh"
    if bucket < 15:
        return "en"
    return "mixed"


def resolution_for(family: str, content_anchor_id: str) -> tuple[str, list[int], str]:
    selector = stable_int("resolution", content_anchor_id, modulo=4)
    if family == "text_poster_card":
        return "3:4", [768, 1024], "portrait_locked"
    if family == "illustration_graphic":
        return ("1:1", [1024, 1024], "landscape_locked") if selector % 2 == 0 else ("4:3", [1024, 768], "landscape_locked")
    if family == "people_portrait" and selector == 0:
        return "3:4", [768, 1024], "portrait_locked"
    if family == "outdoor_scene" and selector in {0, 1}:
        return "16:9", [1024, 576], "landscape_locked"
    return "4:3", [1024, 768], "landscape_locked"


def prompt_material(
    family: str,
    card: dict[str, Any],
    slot: tuple[str, int, str, str, str, str, str, str],
    anchor_index: int,
    prompt_group_id: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    language = language_for(prompt_group_id)
    variant = FAMILY_VARIANTS[family][stable_int("variant", family, card["card_id"], anchor_index, modulo=len(FAMILY_VARIANTS[family]))]
    slot_zh, slot_en = slot[2], slot[3]
    topic_zh, topic_en = card["topic_zh"], card["topic_en"]
    title_zh, title_en = TEXT_TITLES[stable_int("title", card["card_id"], anchor_index, modulo=len(TEXT_TITLES))]
    clip_slot = CLIP_SLOT_TEXT[slot[0]]
    clip_variant = CLIP_VARIANTS[family][stable_int("clip_variant", family, card["card_id"], anchor_index, modulo=len(CLIP_VARIANTS[family]))]

    if family == "illustration_graphic":
        short_en = f"Original editorial graphic about {topic_en}. {clip_variant}. {clip_slot}. No existing brand or character."
        full_en = f"Create an original editorial illustration centered on {topic_en}. Apply this design variation: {variant[1]}. {slot_en.capitalize()}. Use coherent geometry, a controlled palette, realistic graphic hierarchy, and slight print or paper texture where appropriate. Do not imitate a named artist, existing brand, or protected character."
        full_zh = f"创作一张以{topic_zh}为主题的原创编辑插画，{variant[0]}。{slot_zh}。保持图形结构、颜色层级和主体关系清楚，可保留轻微纸张或印刷质感，不模仿特定艺术家、品牌或受保护角色。"
    elif family == "text_poster_card":
        literal = title_zh if language == "zh" else title_en if language == "en" else f"{title_zh} {title_en}"
        short_en = f"Realistic information layout about {topic_en}. Heading: “{literal}”. {clip_variant}. {clip_slot}."
        full_en = f"Create a realistic text-heavy information layout based on {topic_en}. The main heading must clearly read “{literal}”. Apply this layout variation: {variant[1]}. {slot_en.capitalize()}. Include plausible short secondary lines and numbers, preserve the physical cues of its paper, screen, print, or packaging carrier, and avoid decorative fake lettering."
        full_zh = f"生成一张以{topic_zh}为内容锚点的真实文字版面，主标题必须清楚写为“{literal}”，{variant[0]}。{slot_zh}。加入合理的短信息和数字，并保留纸张、屏幕、打印或包装载体的真实特征，避免装饰性假字。"
    else:
        short_en = f"Realistic ordinary photograph of {topic_en}. {clip_variant}. {clip_slot}. Natural materials and believable perspective."
        full_en = f"Create a realistic, ordinary photograph centered on {topic_en}. Apply this content variation: {variant[1]}. {slot_en.capitalize()}. Preserve believable materials, perspective, contact shadows, and small real-world imperfections. Avoid commercial staging, dramatic filters, famous landmarks, or an excessively polished composition."
        full_zh = f"生成一张以{topic_zh}为内容锚点的自然真实照片，{variant[0]}。{slot_zh}。保持材质、透视、接触阴影和细小使用痕迹可信，避免商业摆拍、戏剧化滤镜、著名地标或过度精致的构图。"

    if language == "en":
        canonical = full_en
    elif language == "zh":
        canonical = full_zh
    else:
        canonical = f"{full_zh} Key constraints in English: {short_en}"

    negative_zh, negative_en = NEGATIVES[family]
    canonical_negative = negative_en if language == "en" else negative_zh if language == "zh" else f"{negative_zh}; {negative_en}"
    prompt = {
        "prompt_language": language,
        "prompt_text": canonical,
        "negative_prompt_text": canonical_negative,
    }
    route = {
        "prompt_en_short": short_en,
        "prompt_en_full": full_en,
        "negative_prompt_en_short": negative_en,
        "negative_prompt_en_full": negative_en,
    }
    return prompt, route


def build(config: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any], dict[str, Any]]:
    quotas = config["generator_family_prompt_groups"]
    if tuple(quotas) != GENERATOR_ORDER:
        raise ValueError("generator order in config must match the frozen generator order")
    for generator_id, family_counts in quotas.items():
        if set(family_counts) != set(FAMILIES):
            raise ValueError(f"family quota mismatch for {generator_id}")

    cards_by_family = {
        family: [card for card in CARD_SPECS if family in card["families"]]
        for family in FAMILIES
    }
    slot_lookup = {slot[0]: slot for slot in SLOTS}
    union_records: list[dict[str, Any]] = []
    route_records: dict[str, dict[str, Any]] = {}

    for family in FAMILIES:
        union_total = max(quotas[generator_id][family] for generator_id in GENERATOR_ORDER)
        eligible_cards = cards_by_family[family]
        stratum_weights: dict[str, int] = {}
        for card in eligible_cards:
            card_id = card["card_id"]
            for slot_id, slot_weight in slot_weights(card_id).items():
                stratum_weights[f"{card_id}|{slot_id}"] = card["weight"] * slot_weight
        union_flat_counts = allocate(union_total, stratum_weights)
        union_slot_counts = {
            tuple(key.split("|", 1)): count for key, count in union_flat_counts.items()
        }

        generator_slot_counts: dict[str, dict[tuple[str, str], int]] = {}
        for generator_id in GENERATOR_ORDER:
            generator_total = quotas[generator_id][family]
            generator_flat_counts = allocate(
                generator_total,
                stratum_weights,
                capacities=union_flat_counts,
            )
            scoped_counts = {
                tuple(key.split("|", 1)): count
                for key, count in generator_flat_counts.items()
            }
            if sum(scoped_counts.values()) != generator_total:
                raise AssertionError(f"generator allocation mismatch: {generator_id} {family}")
            generator_slot_counts[generator_id] = scoped_counts

        for card in eligible_cards:
            card_id = card["card_id"]
            for slot_id in sorted(slot_weights(card_id)):
                count = union_slot_counts[(card_id, slot_id)]
                slot = slot_lookup[slot_id]
                slot_code = (slot_id[3:] if slot_id.startswith("PV_") else slot_id).lower()
                for anchor_index in range(1, count + 1):
                    content_anchor_id = f"cav_{family}_{card_id.lower()}_{anchor_index:04d}"
                    prompt_group_id = f"pgrp_{family}_{card_id.lower()}_{slot_code}_{anchor_index:04d}"
                    prompt_variant_id = f"pv_{family}_{card_id.lower()}_{slot_code}_{anchor_index:04d}"
                    assigned_generators = [
                        generator_id for generator_id in GENERATOR_ORDER
                        if anchor_index <= generator_slot_counts[generator_id][(card_id, slot_id)]
                    ]
                    if not assigned_generators:
                        raise AssertionError(f"unassigned union prompt: {prompt_group_id}")
                    prompt_material_fields, route = prompt_material(
                        family, card, slot, anchor_index, prompt_group_id
                    )
                    aspect_ratio, resolution, orientation = resolution_for(
                        family, content_anchor_id
                    )
                    density_values = ("sparse", "medium", "medium", "dense")
                    density = density_values[stable_int("density", prompt_group_id, modulo=len(density_values))]
                    if family == "people_portrait":
                        visual_domain = "photographic_people"
                    elif family in {"illustration_graphic", "text_poster_card"}:
                        visual_domain = "text_heavy_composition" if family == "text_poster_card" else "graphic_composition"
                    elif family in {"indoor_scene", "outdoor_scene"}:
                        visual_domain = "photographic_scenes"
                    else:
                        visual_domain = "photographic_objects"
                    record = {
                        "prompt_catalog_id": config["catalog_id"],
                        "generator_ids": assigned_generators,
                        "prompt_template_id": f"pt_{family}_{card_id.lower()}_{anchor_index:04d}",
                        "prompt_variant_id": prompt_variant_id,
                        "prompt_group_id": prompt_group_id,
                        "prompt_family": family,
                        "visual_domain": visual_domain,
                        **prompt_material_fields,
                        "prompt_constraint_strength": "high" if family in {"people_portrait", "text_poster_card"} else "medium",
                        "text_rendering_expected": family == "text_poster_card",
                        "requested_aspect_ratio": aspect_ratio,
                        "requested_resolution": resolution,
                        "camera_anchor_module": card["module"],
                        "camera_anchor_card_id": card_id,
                        "content_anchor_variant_id": content_anchor_id,
                        "prompt_slot_variant": slot_id,
                        "view_geometry_bucket": slot[4],
                        "distance_bucket": slot[5],
                        "lens_feel_bucket": slot[6],
                        "exposure_feel_bucket": slot[7],
                        "orientation_policy": orientation,
                        "slot_alignment_confidence": "approximate" if family in {"illustration_graphic", "text_poster_card"} else "strict",
                        "render_style_family": "editorial_graphic" if family == "illustration_graphic" else "text_poster_card" if family == "text_poster_card" else "photographic",
                        "shortcut_risk_tag": "medium" if family in {"people_portrait", "illustration_graphic", "text_poster_card"} or card["module"].startswith("M06") else "low",
                        "content_density_bucket": density,
                    }
                    union_records.append(record)
                    route_records[prompt_variant_id] = route

    union_records.sort(key=lambda record: record["prompt_group_id"])
    if len(union_records) != config["expected_prompt_records"]:
        raise ValueError(
            f"expected {config['expected_prompt_records']} prompt records, built {len(union_records)}"
        )
    prompt_group_ids = [record["prompt_group_id"] for record in union_records]
    prompt_variant_ids = [record["prompt_variant_id"] for record in union_records]
    if len(prompt_group_ids) != len(set(prompt_group_ids)):
        raise AssertionError("duplicate prompt_group_id")
    if len(prompt_variant_ids) != len(set(prompt_variant_ids)):
        raise AssertionError("duplicate prompt_variant_id")

    assignment_counts: dict[str, Counter[str]] = {
        generator_id: Counter() for generator_id in GENERATOR_ORDER
    }
    card_counts: dict[str, Counter[str]] = {generator_id: Counter() for generator_id in GENERATOR_ORDER}
    slot_counts: dict[str, Counter[str]] = {generator_id: Counter() for generator_id in GENERATOR_ORDER}
    module_counts: dict[str, Counter[str]] = {generator_id: Counter() for generator_id in GENERATOR_ORDER}
    language_counts: dict[str, Counter[str]] = {generator_id: Counter() for generator_id in GENERATOR_ORDER}
    overlap_counts: Counter[int] = Counter()
    for record in union_records:
        overlap_counts[len(record["generator_ids"])] += 1
        for generator_id in record["generator_ids"]:
            assignment_counts[generator_id][record["prompt_family"]] += 1
            card_counts[generator_id][record["camera_anchor_card_id"]] += 1
            slot_counts[generator_id][record["prompt_slot_variant"]] += 1
            module_counts[generator_id][record["camera_anchor_module"]] += 1
            language_counts[generator_id][record["prompt_language"]] += 1

    task_total = 0
    for generator_id in GENERATOR_ORDER:
        expected = quotas[generator_id]
        actual = dict(assignment_counts[generator_id])
        if actual != expected:
            raise ValueError(f"quota mismatch for {generator_id}: expected={expected}, actual={actual}")
        if len(module_counts[generator_id]) != 7:
            raise ValueError(f"generator does not cover all seven modules: {generator_id}")
        if len(slot_counts[generator_id]) != 10:
            raise ValueError(f"generator does not cover all ten slots: {generator_id}")
        task_total += sum(actual.values()) * config["seed_sweep_count"]
    if task_total != config["expected_task_count"]:
        raise ValueError(f"expected {config['expected_task_count']} tasks, computed {task_total}")

    route_catalog = {
        "schema_version": "ai_prompt_route_catalog_v1",
        "route_catalog_id": f"{config['catalog_id']}_routes_en_v1",
        "routes": dict(sorted(route_records.items())),
    }
    report = {
        "schema_version": "ai_root_formal_catalog_report_v1",
        "catalog_id": config["catalog_id"],
        "prompt_records": len(union_records),
        "model_prompt_assignments": sum(sum(counter.values()) for counter in assignment_counts.values()),
        "expanded_task_count": task_total,
        "seed_sweep_count": config["seed_sweep_count"],
        "counts_by_generator_and_family": {
            generator_id: dict(assignment_counts[generator_id]) for generator_id in GENERATOR_ORDER
        },
        "counts_by_generator_and_module": {
            generator_id: dict(sorted(module_counts[generator_id].items())) for generator_id in GENERATOR_ORDER
        },
        "counts_by_generator_and_card": {
            generator_id: dict(sorted(card_counts[generator_id].items())) for generator_id in GENERATOR_ORDER
        },
        "counts_by_generator_and_slot": {
            generator_id: dict(sorted(slot_counts[generator_id].items())) for generator_id in GENERATOR_ORDER
        },
        "counts_by_generator_and_language": {
            generator_id: dict(sorted(language_counts[generator_id].items())) for generator_id in GENERATOR_ORDER
        },
        "prompt_overlap_histogram": {str(key): value for key, value in sorted(overlap_counts.items())},
        "all_cards_covered": len({record["camera_anchor_card_id"] for record in union_records}) == 45,
        "all_slots_covered": len({record["prompt_slot_variant"] for record in union_records}) == 10,
    }
    return union_records, route_catalog, report


def atomic_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(temp, path)


def atomic_jsonl(path: Path, records: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with temp.open("w", encoding="utf-8") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temp, path)


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(description="Build the frozen formal open-model prompt catalog")
    result.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    result.add_argument("--prompts", type=Path, default=DEFAULT_PROMPTS)
    result.add_argument("--routes", type=Path, default=DEFAULT_ROUTES)
    result.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    return result


def main() -> int:
    args = parser().parse_args()
    config = json.loads(args.config.read_text(encoding="utf-8"))
    if config.get("schema_version") != "ai_root_formal_catalog_config_v1":
        raise ValueError("invalid formal catalog config schema")
    prompts, routes, report = build(config)
    atomic_jsonl(args.prompts, prompts)
    atomic_json(args.routes, routes)
    atomic_json(args.report, report)
    print(json.dumps({
        "prompts": str(args.prompts),
        "routes": str(args.routes),
        "report": str(args.report),
        "prompt_records": report["prompt_records"],
        "expanded_task_count": report["expanded_task_count"],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
