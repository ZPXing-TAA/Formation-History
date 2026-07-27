# Camera-source dataset candidate audit

Audit date: 2026-07-24 (Asia/Shanghai)

Scope: RAISE, MIT-Adobe FiveK, VISION native, FODB original, and the datasets currently present under `ss420h:/data0/xzp/dataset/camera-source`. Counts marked **server-verified** were computed from the files or metadata on ss420h; other facts come from the linked official dataset pages or original papers.

## Executive conclusion

RAISE is an excellent pristine RAW anchor but a weak sole source for camera diversity: all 8,156 images come from three Nikon DSLR models, with 71.2% from the D7000 and 27.9% from the D90. The most useful candidate pool is therefore not one replacement dataset but three complementary branches:

1. **MIT-Adobe FiveK RAW/DNG** for additional RAW-camera and photographer/content diversity.
2. **FODB original JPEG** for controlled cross-device comparisons on shared scenes.
3. **VISION native JPEG** for broader mobile-camera/ISP diversity and a harder, less-controlled external test.

For the Formation History pipeline, a practical first discussion candidate is **RAISE + FiveK as the RAW-root pool, FODB original as the controlled mobile-JPEG pool, and VISION native as an external/mobile generalization pool**. Mixing these datasets without dataset-aware splits and a common RGB rendering policy would create strong shortcuts from format, resolution, ISP, and corpus identity.

## Server inventory

The top level of `ss420h:/data0/xzp/dataset/camera-source` currently contains only:

| Entry | Type | Resolved location | Server status |
|---|---|---|---|
| `RAISE-All` | directory | `/data0/xzp/dataset/camera-source/RAISE-All` | Complete: 8,156 NEF + 8,156 TIFF; about 312 GiB |
| `FODB` | directory | `/data0/xzp/dataset/camera-source/FODB` | Three ZIP files and extracted data; about 44 GiB including archives and inspection images |
| `MIT-Adobe-FiveK` | symlink | `/data0/xzp/dataset/rgb-raw/MIT-Adobe-FiveK` | Official archive + extracted package; 5,000 DNG; about 95 GiB including duplicate archive/extraction |

No VISION directory was found under `/data0/xzp/dataset` in the targeted name search, so VISION is a public candidate but is not currently present in this server inventory.

## Candidate comparison

| Dataset/subset | Capture source | Native material relevant here | Device distribution | Collection/content structure | Main value | Main caveat |
|---|---|---:|---|---|---|---|
| RAISE | Three Nikon DSLR models | 8,156 NEF and corresponding TIFF | D7000 5,804 (71.2%); D90 2,276 (27.9%); D40 76 (0.9%) | Diverse subjects/scenarios; local metadata labels 6,954 outdoor and 1,202 indoor images | Untouched high-resolution RAW anchor with rich metadata | One brand, three models, severe model imbalance; cannot support broad camera/ISP claims alone |
| MIT-Adobe FiveK input | Different photographers using mostly DSLR cameras | 5,000 DNG | 35 camera model strings; Canon 3,104 (62.1%), Nikon 1,586 (31.7%), Leica 148, Sony 92, Fujifilm 42, Kodak 28 | Broad scenes/subjects/lighting; 5 experts independently retouched every image in Lightroom | Best readily available RAW complement; also supplies controlled human global-edit histories | Still 93.8% Canon/Nikon; physical camera-instance identity is not fully reliable; corpus was built for photographic enhancement, not source-camera identification |
| VISION native | Rear/highest-quality camera of 35 phones/tablets | 11,732 native JPEG images; 648 native videos | 35 physical devices, 11 brands; Apple 13 and Samsung 8 devices (60% together) | Flat-field and unconstrained natural images; max quality/resolution when possible; mostly landscape | Broad mobile ISP/JPEG/device coverage and realistic portable-camera traces | No RAW; scenes are not strictly repeated across devices; geography is not systematically documented; still brand-skewed |
| FODB original | 27 smartphones photographing the same scene set | 3,851 original/native JPEG images | 27 devices, 25 models, 9 brands; Samsung 7; Apple/Huawei 4 each; Google/LG/Motorola 3 each; Sony/Wiko/BQ 1 each | Nominally 143 shared scenes per device; 10 native images missing overall | Strongest source for scene-controlled camera/ISP comparison and scene-disjoint splitting | All scenes were acquired in or around Forchheim, Germany; original is ISP-produced JPEG, not RAW; relatively few images per device |

## Details and implications

### RAISE

The original paper describes 8,156 untouched, high-resolution RAW images with annotations and metadata. The server copy is complete at the official count: 8,156 NEF files and 8,156 TIFF files. The local CSV gives the following camera-model distribution:

| Nikon model | Images | Share | Main lens in metadata |
|---|---:|---:|---|
| D7000 | 5,804 | 71.2% | 18–200 mm f/3.5–5.6G VR |
| D90 | 2,276 | 27.9% | 18–105 mm f/3.5–5.6G VR |
| D40 | 76 | 0.9% | mostly 35 mm f/1.8G / 18–55 mm |

This confirms the concern: even a model-balanced subsample would still be Nikon-only and would have at most 76 images per model if all three models were forced to equal size. RAISE should remain an anchor, not the only real-camera root pool.

### MIT-Adobe FiveK

The official page says 5,000 photographs were contributed by different photographers, captured in RAW with SLR cameras, and chosen to span scenes, subjects, and illumination. Five trained photography students each retouched all 5,000 images in Lightroom. The server contains the official DNG package and Lightroom catalog.

The camera counts below were computed from the server Lightroom catalog and normalized from its 12 catalog renditions/copies per original image:

| Camera model | Images | Camera model | Images |
|---|---:|---|---:|
| Canon EOS 5D | 777 | Canon EOS DIGITAL REBEL XSi | 627 |
| Nikon D700 | 590 | Nikon D70s | 456 |
| Canon EOS 20D | 365 | Canon EOS 40D | 314 |
| Canon EOS-1D Mark II | 244 | Nikon D70 | 219 |
| Nikon D80 | 145 | Canon EOS 30D | 115 |
| Canon EOS 10D | 111 | Canon EOS DIGITAL REBEL | 104 |
| Sony DSLR-A900 | 92 | Canon EOS 5D Mark II | 87 |
| Leica D-LUX 3 | 84 | Nikon D100 | 83 |
| Canon EOS-1Ds Mark II | 79 | Canon EOS DIGITAL REBEL XTi | 72 |
| Leica M8 | 64 | Canon PowerShot G9 | 57 |
| Canon PowerShot G10 | 55 | Fujifilm FinePix S2 Pro | 41 |
| Canon EOS D60 | 35 | Nikon D300 | 34 |
| Nikon D40X | 30 | Kodak DCS460D | 28 |
| Nikon D2H | 20 | Canon PowerShot S70 | 17 |
| Canon EOS-1D Mark III | 15 | Canon DIGITAL REBEL XT | 15 |
| Canon EOS-1D Mark II N | 9 | Nikon D200 | 6 |
| Canon EOS D30 | 6 | Nikon E990 | 3 |
| Fujifilm FinePix F700 | 1 |  |  |

The semantic metadata are also useful for controlled sampling: 3,593 outdoor, 1,055 indoor, 277 unknown, and 75 unlabelled; subject counts are 1,869 man-made, 1,341 people, 1,089 nature, 300 animals, 35 abstract, and 366 unlabelled.

FiveK is therefore a strong RAW complement, but it is not a balanced camera benchmark. It should be sampled by camera model (and photographer/file family when possible), and camera model should never cross a strict train/test protocol if the claim is unseen-camera generalization.

### VISION native

The original paper reports that each device used its best-quality camera—generally the upper rear camera—and the highest available quality/resolution. Images include flat surfaces (sky/walls) and natural images; all native images are old-style JPEG, usually YCbCr 4:2:0, with a few 4:2:2 exceptions. The native subset contains 11,732 images from 35 phones/tablets across Apple, Asus, Huawei, Lenovo, LG, Microsoft, OnePlus, Samsung, Sony, Wiko, and Xiaomi.

The full VISION release adds Facebook high/low-quality and WhatsApp copies for many natural images, but those social copies should be excluded when discussing `VISION native`. The official README also lists six misplaced video files (two native plus their four platform derivatives); those are video errata and do not change the native-image count.

For this project, VISION is valuable primarily as a mobile-ISP/JPEG generalization set. It is not a drop-in RAW replacement for RAISE.

### FODB original

The server copy matches the official quantitative structure: 3,851 images in each of `orig`, `facebook`, `instagram`, `telegram`, `twitter`, and `whatsapp`, totaling 23,106 database images outside the inspection composites. The original/native branch consists of the 3,851 `orig` JPEGs.

FODB's important design feature is that the 27 devices photograph the same nominal set of 143 scenes. This supports strict scene-grouped splitting and lets us compare device traces without letting object/scene identity dominate. The acquisition geography, however, is concentrated in and around Forchheim, Germany.

For Formation History, `orig` should be used as the root branch; the five social-media variants are already-transformed descendants and should be retained only if platform recompression is explicitly one of the declared formation events.

## Recommended discussion shortlist

### Candidate A — RAW-first, lowest pipeline change

- Roots: RAISE TIFF/NEF + FiveK DNG rendered through one fixed, recorded RAW-to-sRGB pipeline.
- Why: preserves the current RAW-origin logic while expanding from 3 Nikon models to 35 additional model strings and more photographers/content.
- Risk: Canon/Nikon still dominate; camera identity and corpus identity remain correlated unless sampling and splits are explicit.

### Candidate B — Controlled mixed-device pool

- Roots: RAISE + FiveK + FODB `orig`.
- Why: adds 27 mobile devices and, uniquely, shared-scene capture. FODB can serve as a controlled stress test for source-camera shortcuts.
- Risk: RAW-rendered DSLR images and native mobile JPEGs have obvious corpus/format differences. The experiment must avoid mapping dataset identity to formation-history labels.

### Candidate C — Broadest generalization protocol

- Development roots: RAISE + FiveK + FODB `orig`.
- External hold-out: VISION native, grouped by physical device.
- Why: tests transfer to a distinct mobile acquisition protocol and ISP family without letting VISION influence training choices.
- Risk: VISION has no strict cross-device scene alignment and is Apple/Samsung-heavy, so per-device macro metrics are required.

**Preferred first discussion point:** Candidate C, with two reported evaluations: (1) FODB scene-disjoint/device-macro evaluation and (2) VISION device-held-out external evaluation. This uses each dataset for the aspect it is best at rather than pretending all four are interchangeable sources.

## Split and preprocessing guardrails

1. Treat each camera root and all of its generated/edited descendants as one lineage group; no lineage may cross splits.
2. For FODB, group by scene ID before splitting; never place the same scene from different phones in different splits.
3. For VISION, group by physical device ID and report macro averages across devices/brands.
4. For FiveK, group by original DNG and use camera-model-disjoint evaluation when making unseen-camera claims. Where serial/photographer metadata are missing, do not infer a physical device from the model name alone.
5. Render RAISE/FiveK RAW using one deterministic pipeline and record demosaic, white balance, color space, bit depth, tone mapping, resizing, and JPEG quality.
6. Do not let a dataset appear in only one formation class. Each root corpus used for training must generate the same declared history family, or corpus identity will become a label shortcut.
7. Report both image-weighted and device/brand-macro metrics; otherwise large RAISE/FiveK camera groups dominate the result.
8. Preserve FODB social versions and FiveK expert renditions as optional descendant histories, not as independent real roots.

## Licensing notes

- RAISE: scientific, non-commercial use; copies/derivatives must retain notice, license, and original-site link.
- FiveK: research-only licenses, split across `filesAdobe.txt` and `filesAdobeMIT.txt`; retain the relevant license with copies/derivatives.
- VISION: Creative Commons Attribution-ShareAlike 4.0.
- FODB: research use allowed; modification, commercial use, or redistribution requires formal agreement with the authors. This restriction matters if generated descendants would be redistributed.

## Primary sources

| Source | Link |
|---|---|
| RAISE paper, *RAISE: A Raw Images Dataset for Digital Image Forensics* | https://doi.org/10.1145/2713168.2713194 |
| RAISE official site | http://mmlab.science.unitn.it/RAISE/ |
| MIT-Adobe FiveK official page | https://data.csail.mit.edu/graphics/fivek/ |
| FiveK paper, *Learning Photographic Global Tonal Adjustment with a Database of Input/Output Image Pairs* | https://doi.org/10.1109/CVPR.2011.5995413 |
| VISION paper | https://doi.org/10.1186/s13635-017-0067-2 |
| VISION official README/license/errata | https://lesc.dinfo.unifi.it/VISION/README.txt |
| FODB paper | https://arxiv.org/abs/2011.02241 |
| FODB official README/license | https://faui1-files.cs.fau.de/public/mmsec/datasets/fodb/README.md |

## Search-service note

The bundled paper-search run encountered two upstream API errors, so the factual audit above relies on the original papers, official dataset pages/README files, and server-side metadata rather than missing API records:

- Semantic Scholar: `429 Client Error` for the dataset query after bounded retries.
- OpenAlex semantic-search endpoint: `504 Server Error: Gateway Timeout` after bounded retries.

Direct DOI/official-site retrieval and a normal OpenAlex work lookup remained available and were used to identify the primary papers.
