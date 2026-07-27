# AIGC Detection: Provenance-Chain Training Set Construction Protocol

Date: 2026-05-25

## 1. Purpose and Relationship to the Formulation

This document specifies how to construct a first training and evaluation
dataset for provenance-chain-based AIGC detection. It complements
`AIGC_provenance_chain_final_formulation.md`, which is normative for the
meaning of:

```text
initial_digital_event
chain_events
last_acquisition_event
dense_masks
semantic_change_degree
```

This protocol does not introduce replacement provenance classes. It defines
which practical chains to collect, how to generate reliable labels, how to
manage sources and rights, how large the first release should be, and how to
validate that the resulting data supports provenance prediction rather than
shortcut learning.

### 1.1 Deployment Prior

Version 1 targets images encountered in ordinary open-web sharing:

```text
creation or capture
  -> routine editing or AI manipulation where applicable
  -> sharing, resize, screenshot, or recompression
  -> possible screen/print recapture
  -> observed image
```

International and mainland-China sharing workflows are both represented, but
are retained as separate evaluation/reporting strata rather than collapsed
into one unnamed "social media" transformation.

### 1.2 Design Principles

1. **Practical chains first.** Frequently encountered online processing should
   dominate the corpus; rare carrier pathways should be present as challenge
   coverage, not artificially balanced to the same frequency.
2. **Complete supervision comes from controlled generation.** Training and
   controlled evaluation samples are created through logged recipes. Images
   with incomplete natural-world provenance are not treated as fully labeled
   examples.
3. **Dense labels must be causal.** A local manipulation mask is recorded from
   the operation that performed the change and propagated through later
   geometry; it is not guessed from an image-difference threshold.
4. **Release rights are a dataset property.** Image availability on the web,
   or permission to use a model output internally, does not by itself imply
   permission to redistribute an image.
5. **Audit metadata is not a visual cue.** C2PA or equivalent records support
   audit and reproducibility but must never be provided to the pixel detector
   as a prediction shortcut.

## 2. Version 1 Dataset Composition

The v1 release consists of a public controlled core, a separately declared
rights-dependent supplement, and a natural realism evaluation slice.

| Partition | Target Observed Images | Label Status | Distribution Status | Intended Use |
|---|---:|---|---|---|
| Public controlled train core | 500,000 | `controlled_complete` | Redistributable assets and annotations | Supervised training |
| Public controlled validation | 25,000 | `controlled_complete` | Redistributable assets and annotations | Model selection and calibration |
| Public controlled test | 50,000 | `controlled_complete` | Redistributable assets and annotations | Held-out benchmark evaluation |
| Contemporary-generator supplement | Up to 50,000 | `controlled_complete` | Images distributed only when provider/source rights permit; otherwise manifests/recipes as permitted | Training ablation and current-model coverage |
| Natural/open-web realism evaluation | 10,000 | `verified_partial` | Released or accessed only under source/platform rights | Challenge evaluation on verified labels only |

All controlled samples have a complete logged event chain. Natural evaluation
samples may label only verifiable facts, for example a known upload/download
operation or a consented source creator's original file. An unknown chain
event is unknown, not a negative label.

### 2.1 Minimum Coverage Quotas

The public controlled training core must meet the following minimum quotas.
A composed chain may satisfy more than one quota because a practical observed
image may contain multiple transformations.

| Coverage Requirement | Minimum Images | Rationale |
|---|---:|---|
| Online transport/reencoding, including resize, recompression, or controlled platform processing | 200,000 | Most open-web images undergo routine signal processing |
| Masked local AI editing or source mixing | 100,000 | Supports dense localization and mixed-provenance prediction |
| Conventional non-AI editing hard negatives | 50,000 | Prevents "edited equals AI" shortcut behavior |
| Global AI regeneration of an existing image | 30,000 | Covers image-to-image workflows beyond AI-first generation |
| Screen/print/scan carrier recapture | 10,000 | Covers re-digitization without over-weighting expensive carriers |

These are coverage floors, not mutually exclusive class counts. The final
release statistics must report single-event and composed-chain frequencies
separately.

Within the transport quota, at least `40,000` training outputs should come
from authentic controlled platform round trips, split evenly where feasible
between international and mainland-China workflow strata. Within the
carrier-recapture quota, target `4,000` screen-to-camera samples, `4,000`
print-to-camera samples, and `2,000` print-to-scan samples.

## 3. Practical Chain Selection

### 3.1 Selection Matrix

| Decision | Included Event or Chain Family | Collection Priority | Label Consequence | Justification |
|---|---|---:|---|---|
| High-volume origin events | `physical_to_digital_camera_capture`, `model_to_digital_ai_generation`, `digital_to_digital_file_export`, `digital_to_digital_screenshot_capture` | High | Global origin label required | They cover ordinary photographs, AI-first media, designed/rasterized images, and direct digital captures encountered online |
| High-volume signal transport | `resize_or_crop`, `digital_recompression`, `platform_reencoding` | High | Global ordered event; no dense label | Common online transmission operations change forensic signal without necessarily changing depicted content |
| High-volume subsequent acquisition | Direct screenshot of an already digital asset | High | `last_acquisition_event = digital_to_digital_screenshot_capture` | Screenshot-based reposting or context capture is routine and distinguishable from file re-encoding |
| High-volume AI/content manipulation | `local_ai_edit`, `splicing_or_compositing`, `global_ai_regeneration` | High | Local events require masks; global regeneration uses full-image scope | Directly serves detection and localization of AI-altered or mixed provenance |
| Hard-negative processing | `color_or_tone_adjustment`, `denoise_or_sharpen`, controlled `manual_local_retouch` | Medium | Non-AI event label; masks for controlled local retouch | Provides non-generative edits with overlapping low-level traces |
| Sampled carrier transformation | `digital_to_physical_screen_display` -> `physical_to_digital_camera_recapture` | Medium-low | Global carrier events; mask warping when prior local edits exist | Tests displayed-image recapture and moire/reflection/display effects |
| Sampled carrier transformation | `digital_to_physical_print` -> `physical_to_digital_camera_recapture` | Medium-low | Global carrier events; mask warping when applicable | Covers printed images photographed by phones |
| Sampled carrier transformation | `digital_to_physical_print` -> `physical_to_digital_scanner_recapture` | Medium-low | Global carrier events; mask warping when applicable | Covers scanning of digitally edited or AI-origin printed assets |
| Deferred from v1 | `digital_to_physical_projection` and projection recapture | Deferred | Not in v1 quotas | Additional collection variability and lower selected open-web priority do not justify v1 cost |
| Excluded from fully supervised training | Uncontrolled scraped-web image chains | Excluded | May appear only in rights-cleared, partially verified evaluation | Full event order and rights cannot be labeled reliably at training scale |

### 3.2 Practical Chain Templates

Recipes should instantiate both single-event and composed chains. Required
templates include:

| Template ID Family | Example Chain | Required Supervision |
|---|---|---|
| `native_share_*` | camera capture -> platform reencoding | Complete global chain |
| `ai_share_*` | AI generation -> resize/recompression or platform reencoding | Complete global chain; `ai_origin_region = full_image` |
| `export_share_*` | self-authored render/export -> screenshot or platform reencoding | Complete global chain |
| `local_ai_share_*` | camera/export source -> local AI edit -> online processing | Global chain plus `ai_edited_region` |
| `mixed_source_share_*` | camera/export background + AI source -> compositing -> online processing | Branch origins plus `source_region_id`, `spliced_region`, and `ai_origin_region` |
| `conventional_edit_*` | camera/export source -> tone/filter/retouch -> online processing | Non-AI manipulation chain; local mask where controlled |
| `global_regen_*` | camera/export source -> global AI regeneration -> online processing | Global regeneration event and full-image scope |
| `screen_recapture_*` | any prior digital chain -> screen display -> camera recapture -> optional reencoding | Carrier chain and optional warped prior masks |
| `print_camera_*` | any prior digital chain -> print -> camera recapture -> optional reencoding | Carrier chain and optional warped prior masks |
| `print_scan_*` | any prior digital chain -> print -> scanner recapture -> optional reencoding | Carrier chain and optional warped prior masks |

Within each family, parameters should vary in realistic ranges recorded by the
recipe: image dimensions, encoder and quality, crop/resize scale, screenshot
device/display settings, print medium, scanner/camera identity, lighting, and
platform workflow. A severity value may be used for stratified evaluation but
does not replace event labels.

### 3.3 Digital Algorithms and Processing Software

The event taxonomy is intentionally tool-independent, but collection cannot
be. For each nominal event, v1 should use at least one reproducible training
implementation and reserve a materially different implementation for transfer
evaluation.

| Provenance Event | Training-Core Algorithm and Software | Held-Out Software or Workflow Test | Required Parameter Logging |
|---|---|---|---|
| `resize_or_crop` | `libvips` batch runner using recorded crop geometry and `nearest`, `bilinear`, `bicubic`, and Lanczos-family resize kernels with realistic emphasis on bicubic/Lanczos output | `ImageMagick` resize/export and native mobile or desktop app exports not used for that recipe during training | Library/version, interpolation kernel, input/output dimensions, crop rectangle, color profile handling |
| `digital_recompression` to JPEG | `libjpeg-turbo` with quality, chroma subsampling, progressive/baseline, and repeated-save depth recorded | `mozjpeg` plus native application JPEG export | Codec/version, quality or target setting, `4:2:0`/`4:2:2`/`4:4:4`, progressive flag, save generation |
| `digital_recompression` to WebP/AVIF | Google `libwebp` and AOMedia `libavif` reference encoders | Alternative application or OS encoders that write the same format | Codec/version, lossy/lossless mode, quality/quantizer, speed/effort, alpha handling |
| `platform_reencoding` | Authentic controlled platform round trips only; do not simulate these labels with an offline codec | Platform/application/version held out from training | Original and downloaded hashes, dimensions, codec, metadata retention, decoded-pixel difference summary, account/workflow permission record |
| `digital_to_digital_file_export` | Self-authored SVG/HTML/document assets rendered through Inkscape/LibreOffice or headless Chromium via Playwright | A second renderer or application family not used for corresponding train templates | Renderer/version, source asset hash, viewport/page settings, export format, fonts/assets bundled |
| `digital_to_digital_screenshot_capture` | Native OS screenshot for actual screen capture; Playwright screenshots are permitted only when the event is a controlled browser-render export/capture recipe and recorded as such | Unseen OS/device screenshot implementation | OS/device/application/version, display scale, viewport, crop behavior, output format |
| `color_or_tone_adjustment` and `denoise_or_sharpen` | OpenCV for parameterized operations plus `darktable` or `RawTherapee` for realistic photo-workflow exports | Mobile native editor or Adobe Lightroom/Camera Raw workflow when licensed and controlled | Software/version, operation stack and settings, export codec |
| `manual_local_retouch` and `splicing_or_compositing` | GIMP or Krita layer/mask workflow and deterministic alpha compositing runner | Affinity Photo or Adobe Photoshop-controlled workflow when available and rights-cleared | Software/version, source hashes, layer order, alpha/source masks, export settings |

Two labeling constraints avoid conflating process with implementation:

1. An offline JPEG/WebP/AVIF transform receives `digital_recompression`, even
   if its parameters imitate a platform. It receives `platform_reencoding`
   only after an authentic registered platform workflow produces the output.
2. If an uploaded platform asset is retrieved unchanged at the pixel/file
   level, the traversal remains in the audit record but no
   `platform_reencoding` event is asserted.

### 3.4 AI Generation and Editing Roster

AI-system selection should combine reproducible pipelines with contemporary
hosted systems. The concrete checkpoint/API identifiers are frozen in the
release registry after terms review; product family names below are candidate
collection targets, not permanent claims about the latest model.

| Role | Algorithms to Sample | Public/Reproducible Candidate Pipeline | Contemporary Hosted Candidate Supplement | Dense-Label Rule |
|---|---|---|---|---|
| AI-first full-image origin | Text-to-image diffusion or rectified-flow generation | Hugging Face `diffusers` with rights-approved open checkpoint families such as SDXL or FLUX-family checkpoints whose release terms pass review | OpenAI Image API, Google Vertex AI Imagen, Adobe Firefly Services, and a rights-reviewed mainland-China provider such as Alibaba Cloud Wanx | `ai_origin_region = full_image` |
| Local AI edit | Mask-conditioned inpainting, outpainting, generative fill, background/object replacement | `diffusers` mask-conditioned inpainting/fill pipeline with stored prompt, seed, model, and supplied mask | Hosted image-edit endpoints from the candidate providers when terms permit | Preserve the supplied edit mask as `ai_edited_region`; inserted AI-origin pixels also receive `ai_origin_region` where known |
| Global AI regeneration | Image-to-image diffusion/flow regeneration or whole-image style/content transformation | `diffusers` image-to-image pipeline with stored strength/conditioning parameters | Hosted image-to-image/edit endpoints where output rights permit training | `scope = global`; use full-image supervision rather than invented local masks |
| AI source for a composite | Generated object or region inserted by deterministic compositing | Rights-approved generated assets plus deterministic alpha compositing | Rights-cleared hosted outputs where distributable or supplement-only | Alpha/instance map becomes `ai_origin_region`, `spliced_region`, and `source_region_id` |

For reproducible model execution, use `diffusers` pipeline interfaces for
text-to-image, image-to-image, and inpainting/fill generation, retaining
prompts, negative prompts where applicable, seeds, schedulers, inference
steps, guidance/strength settings, masks, and checkpoint revision hashes.
Checkpoint eligibility is decided by the rights gate; for example, SDXL- or
FLUX-family checkpoints are only incorporated when the precise checkpoint
terms permit the dataset's intended training and redistribution uses.

For v1, the controlled training corpus should contain at least four frozen AI
generator/editor families across the above roles, with no single family
providing more than `35%` of AI-manipulated training samples. At least one
additional family or materially changed hosted model version is reserved for
cross-generator evaluation. An instruction-based edit that does not accept or
produce a reliable local mask is labeled `global_ai_regeneration`, not
`local_ai_edit`.

### 3.5 Platform Workflow Roster

Platforms must be tested by controlled round trips of dataset-owned assets
under terms reviewed at collection time. The following v1 candidate roster
captures public posting and private/messaging sharing; an unavailable or
non-permitted candidate is replaced by another workflow in the same stratum
before the release registry is frozen.

| Reporting Stratum | Candidate Platform Workflows | Required Modes Where Available | Reason for Inclusion |
|---|---|---|---|
| International | Instagram photo post/story retrieval, X image post retrieval, WhatsApp image send/receive | Default compressed mode and any explicitly offered HD/original mode recorded separately | Covers public-feed and messaging-style online dissemination |
| International reserve/test | Telegram photo send/receive or Discord image upload/retrieve | Inline/compressed image path versus file/original path recorded separately when supported | Provides an unseen application backend for transfer testing |
| Mainland China | WeChat chat or Moments controlled share/retrieve, Weibo image post/retrieve, Xiaohongshu controlled image-note publish/retrieve | Default and quality-preserving options recorded separately where present | Covers prominent regional messaging and content-sharing workflows |
| Mainland China reserve/test | One eligible application/workflow not used in training, selected after permissions review | Same measurement protocol as training workflows | Enables within-region unseen-platform evaluation |

For each platform output, compute and save file hash, decoded-pixel hash,
dimensions, file format, metadata-retention report, and a pixel-difference
summary against the submitted input. Accounts, retrieval method, application
version, device/OS, collection date, and applicable terms snapshot are part
of the platform registry.

Before production sampling, characterize each candidate workflow with a probe
panel of at least `256` controlled assets crossing JPEG/PNG inputs where
accepted, short edges of approximately `512`, `1080`, `2048`, and `4096`
pixels, natural/AI-first/local-edit content, and portrait/landscape layouts.
Repeat the probe on each registered client/device path. Admit a workflow into
the `platform_reencoding` collection only after the output characterization
shows which transforms actually occur; retain no-change round trips as audit
observations rather than fabricated reencoding labels.

### 3.6 Hardware Roster for Capture and Recapture

Hardware diversity is needed for both acquisition anchors and carrier
transformations. Exact available SKUs are frozen at collection time; the
following device families and technologies define the minimum v1 acquisition
design.

| Hardware Role | Training Coverage | Held-Out Hardware Evaluation | Logged Factors |
|---|---|---|---|
| Native camera and camera recapture | At least three smartphone camera/ISP ecosystems: a recent Apple iPhone family, a recent Samsung/Google Android family, and a recent Huawei/Xiaomi/Honor family; include at least one non-flagship device | At least two exact devices absent from training, including one manufacturer or ISP family absent from the corresponding training stratum where feasible | Make/model, OS/camera-app version, lens, resolution, HDR/night/portrait processing mode, EXIF retained for audit only |
| Screen display before recapture | At least one IPS/LCD laptop or monitor and one OLED phone/tablet display, at multiple brightness levels | New physical display devices; include an additional display technology or manufacturer where feasible | Panel/device model, resolution, scaling, refresh/brightness setting, room illumination, viewing geometry |
| Print before camera/scanner recapture | At least one consumer color inkjet and one office color laser device; include matte/plain and photo/glossy paper where supported | Unseen printer model and printer-paper pairing | Printer/driver version, paper type, print quality, scale, color-management setting |
| Scanner recapture | At least one flatbed scanner and one office multifunction scanner path | Unseen scanner device or acquisition software/driver | Scanner/model/driver, DPI, color mode, enhancement flags, output codec |
| Illumination and fixture | Controlled diffuse illumination plus ordinary indoor handheld capture for training | New lighting/viewing geometry combinations | Light source class, approximate illuminance where measured, distance/angle, fixture identifier |

For recaptured samples retaining dense masks, use printable/displayable
fiducials outside the final released crop and an OpenCV registration pipeline:
detect ArUco-style markers, estimate a planar homography with RANSAC, refine
or reject using reprojection residuals, and warp masks only through the
accepted geometry. This implements the error gate in Section 7.3 without
making calibration marks visible to the detector.

## 4. Why These Transformations Are Selected

Transformation choice is based on deployment relevance and evidence from
recent benchmarks, not on enumerating every possible corruption.

| Evidence | Observation Relevant to This Protocol | Construction Decision |
|---|---|---|
| `Bridging the Gap Between Ideal and Real-world Evaluation` (ICCV 2025) introduces RRDataset with internet-transmission and re-digitization robustness evaluation. | Routine transmission and recapture operations can significantly affect AIGC detector robustness. | Include controlled platform processing and sampled screen/print/scan recapture as explicit ordered events. |
| `Semi-Truths: A Large-Scale Dataset of AI-Augmented Images for Evaluating Robustness of AI-Generated Image Detectors` (NeurIPS 2024 Datasets and Benchmarks Track) provides large-scale local AI augmentations and masks. | AI-altered images are frequently mixed-provenance rather than wholly generated; localization is a first-class requirement. | Allocate substantial masked local-edit and compositing coverage and retain causal dense labels. |
| `Community Forensics: Using Thousands of Generators to Train Fake Image Detectors` (CVPR 2025) emphasizes generator diversity for generalization. | Training on a narrow generator roster encourages model-specific overfitting. | Maintain a versioned generator/editor registry spanning multiple model families and hold out families at test time. |
| `A Bias-Free Training Paradigm for More General AI-generated Image Detection` (CVPR 2025) targets content and generator-related shortcut bias through semantically aligned training. | Apparent detection performance can reflect content bias rather than provenance evidence. | Include semantically comparable real/AI and non-AI edited controls and report held-out generalization. |
| `GenImage: A Million-Scale Benchmark for Detecting AI-Generated Image` (NeurIPS 2023) establishes million-scale, cross-generator evaluation and degraded-image robustness as important settings. | Useful detectors require scale and robustness evaluation beyond a small pilot corpus. | Set a substantial staged v1 size and require learning/generalization reporting before expanding. |

Only transformations for which this dataset records a known event are
annotated as provenance events. Generic stress-test corruptions may be used
later to analyze model robustness, but they must not be presented as observed
provenance unless a recipe actually applied them in a logged chain.

## 5. Sources, Copyright, and Release Rights

### 5.1 Source Pools

| Source Pool | Use in v1 | Release Rule |
|---|---|---|
| Open Images V7 photographic images | Principal permissively licensed photographic root pool; use verified license/attribution metadata and available segmentation annotations when appropriate | Verify the individual image's license and attribution before deriving or distributing assets; retain modification notice |
| Wikimedia Commons media | Supplement under-represented permitted content or carrier examples | Admit only media whose specific license permits the intended adaptation and redistribution, with required attribution/share-alike handling where applicable |
| Self-authored digital sources | Documents, graphics, vector layouts, web pages, and rendered assets for file-export and screenshot-origin classes | Release project-authored source and derived files under the dataset release policy |
| Commercial or hosted model outputs | Contemporary AI generation and editing coverage | Use in training only after terms review; redistribute output files only when terms and input-source rights permit |
| Natural platform examples | Realism evaluation only | Collect through permitted controlled workflows or consented/releasable sources; never assume scraped content is redistributable |

Open Images documentation states that images are released under their listed
Creative Commons terms while also advising users to verify each image's
license information. Wikimedia Commons likewise contains files under
file-specific free licenses and reuse obligations. Consequently, the pipeline
must not treat either collection name as a blanket redistribution permission.

### 5.2 Rights Record

Every root asset and every releasable derived lineage must resolve to a rights
record containing:

```json
{
  "rights_record_id": "rights_000001",
  "source_type": "open_images | wikimedia_commons | self_authored | model_output | controlled_platform | other",
  "source_url_or_internal_ref": "string",
  "author_or_rightsholder": "string",
  "license_or_terms_identifier": "string",
  "license_or_terms_snapshot_ref": "string",
  "retrieved_or_created_at": "ISO-8601 timestamp",
  "required_attribution": "string or null",
  "modification_notice": "string or null",
  "input_asset_rights_record_ids": ["rights_parent_id"],
  "permitted_for_training": true,
  "permitted_for_public_redistribution": true,
  "review_status": "verified | restricted | rejected",
  "review_notes": "string"
}
```

An asset cannot enter the public core until the rights record is `verified`
and `permitted_for_public_redistribution` is true. Assets permitted for
training but not public redistribution may be counted only in the declared
supplement and must never be silently included in public download archives.

### 5.3 Content and Safety Exclusions

Before release, remove or reject:

```text
unlicensed or license-uncertain image files for public distribution
scraped social-media files used as supervised training roots
personally identifying document information
unsafe face/identity alterations not covered by approved data governance
prohibited sexual, violent, or exploitative content
assets violating model-provider or source-platform terms
```

This filtering is applied before the asset is admitted to released splits;
rejection records may be retained without distributing rejected media.

## 6. Versioned Registries

Fixed product/model name lists become obsolete and can obscure rights changes.
Each dataset release therefore freezes registries alongside the manifests.

### 6.1 Generator and Editor Registry

The registry covers both generation and edit systems, including open and
commercial systems where authorized.

```json
{
  "generator_editor_id": "model_registry_id",
  "provider": "string",
  "model_family": "string",
  "model_or_api_version": "string",
  "algorithm_family": "diffusion | rectified_flow | hosted_unknown_or_undisclosed | other",
  "role": "full_generation | local_edit | global_regeneration",
  "access_mode": "local_weights | hosted_api | application_workflow",
  "collection_period": {
    "start": "YYYY-MM-DD",
    "end": "YYYY-MM-DD"
  },
  "terms_snapshot_ref": "string",
  "training_use_permitted": true,
  "output_redistribution_permitted": false,
  "source_image_constraints": "string",
  "release_visibility": "public_files | manifest_recipe_only | internal_only",
  "evaluation_role": "training | validation | held_out_family | held_out_version"
}
```

Selection requirements for a release are:

1. Cover multiple model families for AI-first creation, local editing, and
   global regeneration, rather than allocating all samples to one system.
2. Record exact version and collection period for hosted systems whose
   behavior may change without a local checkpoint.
3. Reserve at least one collected generator or editor family for controlled
   test evaluation rather than exposing every family during training.
4. Report results with and without the rights-dependent supplement.

### 6.2 Platform Processing Registry

The platform registry records authentic, permitted upload/download or sharing
workflows. It contains two reporting strata:

```text
international_workflows
mainland_china_workflows
```

Each registered workflow must record:

```json
{
  "platform_workflow_id": "platform_registry_id",
  "reporting_stratum": "international | mainland_china",
  "platform_or_application": "string",
  "workflow_description": "upload_download | send_receive | post_retrieve | controlled_screenshot",
  "client_version": "string",
  "device_or_os": "string",
  "collection_date": "YYYY-MM-DD",
  "evaluation_role": "training | validation | held_out_platform | held_out_version",
  "terms_or_permission_snapshot_ref": "string",
  "source_controlled_by_dataset_team": true,
  "retrieval_permitted": true,
  "observed_output_characterization": {
    "format": "string",
    "dimensions": "recorded",
    "metadata_retention": "recorded",
    "encoding_notes": "recorded"
  }
}
```

Platform transformations must come from controlled assets uploaded or shared
under permitted procedures. Scraping public users' images is not a substitute
for a controlled platform recipe and is excluded from fully supervised
training.

### 6.3 Tool and Device Registry

Non-model software and physical acquisition equipment are frozen with the
release in a compact supporting registry:

```json
{
  "registry_id": "tool_or_device_id",
  "registry_kind": "processing_tool | camera | display | printer | scanner",
  "manufacturer_or_project": "string",
  "model_or_software_version": "string",
  "algorithm_or_technology_family": "string",
  "configuration_summary": "string",
  "evaluation_role": "training | validation | held_out_software | held_out_hardware",
  "collection_period": {
    "start": "YYYY-MM-DD",
    "end": "YYYY-MM-DD"
  }
}
```

This record is sufficient to separate known training equipment from held-out
test equipment and to reproduce software transformations without turning
secondary hardware details into primary label categories.

## 7. Controlled Construction Workflow

### 7.1 Root Ingestion and Split Assignment

1. Ingest a root asset only after its rights record is complete enough to
   determine allowed uses.
2. Assign a stable `root_source_id` and cryptographic content hash.
3. Group near-duplicate or related roots before splitting, including alternate
   resolutions, burst frames, source renders, and derived previews.
4. Assign the grouped root lineage to one split before any derivatives are
   created.
5. Generate derivative chains only within the assigned split.

This ordering prevents a root image, its AI-edited derivative, and its
recompressed/recaptured variants from leaking across train and evaluation
sets.

### 7.2 Digital Recipe Runner

A deterministic recipe runner creates digital-chain samples. Each operation
must map to an event already defined in the formulation and emit:

```text
input hashes
output hash
event_type and event_kind
event order
scope and semantic_change_degree when assigned
operation parameters and software/model registry reference
input and output geometry
dense mask transformations when required
```

For routine encoding, crop, tone, or filtering operations, the runner logs
the exact implementation and parameters but creates no artificial local mask.
For local edits or composites, the runner refuses a
`controlled_complete` output unless the required source or operation mask is
present and valid.

### 7.3 Physical and Display Carrier Capture

Screen, print-camera, and print-scan samples require a carrier acquisition
record with the original displayed/printed asset, relevant device identifiers,
capture setting metadata available to the collection team, and a registration
result when dense masks must survive recapture.

For samples with prior local masks:

1. Include registration aids outside the delivered crop or use a calibrated
   collection geometry that permits source-to-observation mapping.
2. Estimate the geometric map from pre-carrier source to observed image.
3. Propagate all relevant dense masks through the same map.
4. Assign ambiguous mask borders or poorly mapped regions to
   `uncertain_region`.
5. Retain dense supervision after recapture only when registration has median
   reprojection error no greater than `0.25%` of the image diagonal and
   95th-percentile error no greater than `0.5%` of the diagonal.
6. If the threshold fails, retain the global carrier chain only when otherwise
   valid, or reject the sample from dense-label evaluation.

## 8. Annotation and Audit Interfaces

### 8.1 Authoritative Training Manifest

The v1 manifest retains the label taxonomy in the formulation and adds
construction/audit fields:

```json
{
  "schema_version": "provenance_chain_v1",
  "sample_id": "sample_000001",
  "root_source_ids": ["root_000001"],
  "source_branches": null,
  "parent_asset_hashes": ["sha256:..."],
  "output_asset_hash": "sha256:...",
  "split": "train | validation | controlled_test | natural_evaluation",
  "recipe_id": "local_ai_share_0001",
  "label_status": "controlled_complete | verified_partial",
  "initial_digital_event": "physical_to_digital_camera_capture",
  "last_acquisition_event": "none",
  "chain_events": [
    {
      "event_type": "local_ai_edit",
      "event_kind": "manipulation_or_processing",
      "order": 1,
      "scope": "local",
      "semantic_change_degree": "medium",
      "mask_path": "masks/sample_000001_ai_edited.png",
      "operation_registry_ref": "model_registry_id"
    },
    {
      "event_type": "platform_reencoding",
      "event_kind": "manipulation_or_processing",
      "order": 2,
      "scope": "global",
      "semantic_change_degree": "none",
      "mask_path": null,
      "operation_registry_ref": "platform_registry_id"
    }
  ],
  "dense_masks": {
    "ai_origin_region": null,
    "ai_edited_region": "masks/sample_000001_ai_edited.png",
    "spliced_region": null,
    "source_region_id": null,
    "uncertain_region": null
  },
  "registry_refs": {
    "generator_editor_ids": ["model_registry_id"],
    "tool_ids": [],
    "device_ids": [],
    "platform_workflow_ids": ["platform_registry_id"]
  },
  "rights_record_ids": ["rights_000001"],
  "c2pa_manifest_ref": "audit/sample_000001.c2pa",
  "secondary_context": {
    "content_family": "optional",
    "claim_context": "optional"
  }
}
```

For `verified_partial` examples, labels must explicitly identify fields that
are verified and fields that are unknown. Absence of a verified event in this
slice does not assert `none`.

### 8.2 Automatic Global Labels

Controlled global labels are emitted by the recipe graph:

| Manifest Field | Authoritative Source |
|---|---|
| `initial_digital_event` | Registered root creation/acquisition operation |
| `chain_events` and order | Executed recipe operation graph |
| `last_acquisition_event` | Last registered subsequent camera/scanner/direct screenshot acquisition, or `none` if no such operation executed |
| `scope` | Operation registry definition and mask requirement |
| Registry references | Concrete software/model/device/platform records used by the operation |

No annotator should manually infer a controlled sample's global provenance
from appearance when the executed recipe already supplies it.

### 8.3 Dense Labels

| Dense Label | Generation Method | Required Condition |
|---|---|---|
| `ai_edited_region` | Mask supplied to or emitted by a local AI edit operation and transformed along the image chain | Every controlled `local_ai_edit` |
| `ai_origin_region` | Full-image mask for AI-first images, or alpha/source mask for inserted AI-origin content | AI-origin pixels exist in the sample |
| `spliced_region` | Composition alpha/instance mask | Controlled `splicing_or_compositing` |
| `source_region_id` | Per-source instance map propagated from the composite recipe | Multi-source composite samples |
| `uncertain_region` | Border/area made unreliable by mask registration, occlusion, or unresolved ground truth | When dense truth is not reliable for all pixels |

Pixel differences may be saved as analysis artifacts, but they are not the
ground truth mask: compression and generative blending can create changed
pixels outside the intended manipulated region or suppress visible change
inside it.

### 8.4 C2PA Audit Records

The JSON manifest above is authoritative for machine-learning supervision. For
every released controlled sample, the release pipeline must emit and validate
a C2PA 2.4 audit record using action and ingredient assertions. Where the
standard cannot losslessly express a dataset-private recipe parameter, that
parameter remains in the authoritative JSON while the applicable C2PA actions
and ingredients are still recorded and validated. The audit record:

```text
documents ingredients and performed actions
enables integrity/reproducibility checks
can carry AI-generation/edit provenance assertions when applicable
is stored as a sidecar or audit copy
is removed from, or never made accessible to, the model input path
```

Models must be evaluated on pixels and permitted image-derived inputs only.
Embedded credentials, filenames, directory layout, manifest presence, and
metadata retention are leakage channels and must be stripped or normalized in
detector-facing assets.

Use the official Content Authenticity Initiative `c2patool` or corresponding
C2PA SDK for manifest creation and verification, pinning its version in the
tool registry and storing verification logs with release QA artifacts.

## 9. Split Policy and Held-Out Evaluation

### 9.1 Leakage Prevention

Split assignment applies at root lineage level before generation. The pipeline
must check:

```text
no root_source_id crosses splits
no near-duplicate root group crosses splits
no derivative parent hash occurs in more than one split
no masked region source is reused across splits
no platform-transformed download is split apart from its controlled parent
```

### 9.2 Held-Out Factors

The controlled test set must not merely consist of new random seeds. Reserve
evaluation strata for:

| Held-Out Factor | Purpose |
|---|---|
| Generator/editor families or versions | Tests cross-model generalization |
| Camera, display, printer, and scanner devices | Tests carrier/device generalization |
| Platform workflow instances | Tests authentic processing transfer across reported platform strata |
| Encoding and geometric severity ranges | Tests robustness outside training parameter clusters |
| Composed chain templates | Tests whether event prediction generalizes to new event combinations |

Results must report international and mainland-China platform strata
separately, as well as their aggregate where useful.

### 9.3 Mandatory Transfer Evaluation

Cross-software and cross-hardware generalization are mandatory in this
dataset. They answer different questions:

```text
cross-software: did the model learn an event such as recompression or local
editing, or merely the traces of libjpeg-turbo, a particular editor, or a
single renderer?

cross-hardware: did the model learn screen/print/scan recapture, or merely the
ISP, display panel, printer, or scanner fingerprint of collected devices?
```

The `50,000`-image public controlled test set should be divided into the
following non-overlapping root-lineage-disjoint evaluation slices. Each
single-factor slice holds out the stated factor while matching the other
available factors as closely as practical; the compound slice measures the
harder deployment setting.

| Controlled Test Slice | Target Images | Withheld From Training | Main Interpretation |
|---|---:|---|---|
| Matched-reference test | 10,000 | New root lineages and seeds only; factor families represented in training | Establishes within-coverage baseline |
| Cross-generator/editor | 10,000 | AI generator/editor family or hosted model version | AI-operation transfer |
| Cross-software/algorithm | 7,500 | Processing implementation such as alternate JPEG/resize/export/edit software while preserving nominal event | Tool-backend transfer |
| Cross-hardware/carrier | 7,500 | Camera/display/printer/scanner device for applicable acquisition or recapture chains | Device and carrier transfer |
| Cross-platform workflow | 7,500 | Platform/application or materially changed client workflow, reported by regional stratum | Online dissemination transfer |
| Compound out-of-distribution | 7,500 | At least two of generator, software, hardware, platform, or chain-composition factors | Deployment stress evaluation |

Not every sample supports every factor: a pure offline recompression sample
does not contribute to cross-scanner evaluation, and a native camera image
without platform passage does not contribute to cross-platform evaluation.
The release report must therefore give denominators per event and per
transfer slice.

For each prediction task, report absolute test performance and a transfer gap:

```text
transfer_gap = matched_reference_metric - held_out_factor_metric
```

Report bootstrap confidence intervals using root lineage, not derivative
image, as the resampling unit. This prevents many derivatives of the same root
from making uncertainty appear artificially small.

## 10. Quality Assurance and Release Gates

### 10.1 Automated Validation

Every released controlled sample must pass:

| Check | Acceptance Condition |
|---|---|
| Schema validation | Values and required fields conform to the formulation and this protocol |
| Hash/ancestry validation | Referenced parent and output hashes resolve and event ancestry is internally consistent |
| Split isolation | No root or derivative lineage leakage is detected |
| Rights validation | All public files resolve to verified rights records permitting redistribution |
| Registry validation | Every used model/tool/device/platform identifier resolves to a frozen release registry entry |
| Mask validation | Required masks exist, have compatible dimensions/transform histories, and use permitted multi-label overlaps |
| Recapture registration | Dense recapture masks meet the error thresholds in Section 7.3 or are excluded from dense evaluation |
| C2PA/JSON consistency | When an audit record is emitted, its ingredients/actions do not conflict with authoritative JSON provenance |
| Shortcut audit | Detector-facing files do not expose manifests, credential markers, provenance filenames, or uncontrolled metadata cues |

### 10.2 Human Audit

Human review samples at least `1%` of every chain/model/device stratum, with a
minimum of `100` samples for any stratum containing at least that many
examples. Reviewers check:

```text
visible quality and absence of broken generation/edit outputs
whether local masks correspond to the intended changed/content-origin region
registration quality for recaptured locally manipulated samples
correct chain and registry association
attribution and rights-record completeness
privacy, identity-edit, sensitive-document, and prohibited-content filters
```

Audit failure rates, rejected counts, and remediation actions are included in
the release report.

## 11. Required Baseline Report

A dataset release is accompanied by baselines aligned with the provenance
formulation rather than only a binary AI score.

| Prediction Target | Required Metric or Report |
|---|---|
| `initial_digital_event` | Macro-F1, per-class recall, and calibration error |
| `last_acquisition_event` | Macro-F1, per-class recall including `none`, and calibration error |
| `chain_event_presence` | Event mean average precision and per-event performance |
| `chain_event_order` | Pairwise event-order accuracy on chains with at least two labeled events |
| `ai_origin_region`, `ai_edited_region`, `spliced_region` | IoU and pixel/region F1 on applicable controlled samples; ignore `uncertain_region` |
| Held-out factors | Performance and transfer gaps broken out by generator/editor family, processing software/algorithm, hardware device, platform stratum, severity range, and unseen chain composition |
| Uncertainty and abstention | Selective risk/coverage or equivalent abstention analysis, including the natural evaluation slice |
| Rights-dependent supplement | Public-core-only versus public-core-plus-supplement ablation |

Natural/open-web realism evaluation is scored only for verified labels. For
example, if a sample is known to have undergone a specific controlled
platform workflow but its earlier creation history is not known, it
contributes to evaluation of the verified processing label and not to a
fabricated origin or negative-event score.

Before phase-2 scaling, report learning curves over controlled-core subsets
and error breakdowns by chain family. A larger corpus is warranted only when
it addresses identified coverage or generalization failures rather than
duplicating easy derivatives.

## 12. Release Package

The public release should contain:

```text
authoritative JSON/JSONL manifests
redistributable public image assets and dense masks
source attribution and rights tables
frozen generator/editor, tool/device, and platform workflow registries
deterministic digital recipes and permitted reconstruction instructions
C2PA audit sidecars or audit-validation outputs where created
QA and human-audit report
baseline evaluation report
explicit inventory of restricted supplement assets not distributed as files
```

The release report must distinguish:

```text
public files available for direct training
manifests/recipes released without image files due to rights constraints
internal or access-controlled supplement images used in reported experiments
natural evaluation data and the exact verified labels on which it is scored
```

## 13. References and Source Basis

The following sources motivate or constrain this protocol:

1. Open Images V7, dataset facts and licensing guidance:
   <https://storage.googleapis.com/openimages/web/factsfigures_v7.html>
2. Wikimedia Commons, guidance for reusing content outside Wikimedia:
   <https://commons.wikimedia.org/wiki/Commons:Reusing_content_outside_Wikimedia>
3. Creative Commons Attribution 4.0 International license summary:
   <https://creativecommons.org/licenses/by/4.0/>
4. Coalition for Content Provenance and Authenticity, C2PA Specification
   2.4: <https://spec.c2pa.org/specifications/specifications/2.4/specs/C2PA_Specification.html>
5. Chunxiao Li et al., *Bridging the Gap Between Ideal and Real-world
   Evaluation: Benchmarking AI-Generated Image Detection in Challenging
   Scenarios* (introducing RRDataset), ICCV 2025:
   <https://openaccess.thecvf.com/content/ICCV2025/html/Li_Bridging_the_Gap_Between_Ideal_and_Real-world_Evaluation_Benchmarking_AI-Generated_ICCV_2025_paper.html>
6. Anisha Pal et al., *Semi-Truths: A Large-Scale Dataset of AI-Augmented
   Images for Evaluating Robustness of AI-Generated Image Detectors*, NeurIPS
   2024 Datasets and Benchmarks Track:
   <https://proceedings.neurips.cc/paper_files/paper/2024/hash/d5cdf7e56422f2a229c497dd89c3b995-Abstract-Datasets_and_Benchmarks_Track.html>
7. Jeongsoo Park and Andrew Owens, *Community Forensics: Using Thousands of
   Generators to Train Fake Image Detectors*, CVPR 2025:
   <https://openaccess.thecvf.com/content/CVPR2025/html/Park_Community_Forensics_Using_Thousands_of_Generators_to_Train_Fake_Image_CVPR_2025_paper.html>
8. Fabrizio Guillaro et al., *A Bias-Free Training Paradigm for More General
   AI-generated Image Detection*, CVPR 2025:
   <https://openaccess.thecvf.com/content/CVPR2025/html/Guillaro_A_Bias-Free_Training_Paradigm_for_More_General_AI-generated_Image_Detection_CVPR_2025_paper.html>
9. Mingjian Zhu et al., *GenImage: A Million-Scale Benchmark for Detecting
   AI-Generated Image*, NeurIPS 2023:
   <https://proceedings.neurips.cc/paper_files/paper/2023/hash/f4d4a021f9051a6c18183b059117e8b5-Abstract-Datasets_and_Benchmarks.html>
10. `libvips`, reproducible image-processing library documentation:
    <https://www.libvips.org/API/current/>
11. `libjpeg-turbo`, JPEG codec documentation:
    <https://libjpeg-turbo.org/Documentation/Documentation>
12. Google WebP encoding API and AOMedia `libavif` reference encoder:
    <https://developers.google.com/speed/webp/docs/api> and
    <https://github.com/AOMediaCodec/libavif>
13. ImageMagick resize documentation and Mozilla `mozjpeg`:
    <https://imagemagick.org/script/resize.php> and
    <https://github.com/mozilla/mozjpeg>
14. OpenCV marker detection and homography documentation:
    <https://docs.opencv.org/4.x/d9/d6a/group__aruco.html> and
    <https://docs.opencv.org/4.x/d9/d0c/group__calib3d.html>
15. Microsoft Playwright screenshot documentation:
    <https://playwright.dev/docs/screenshots>
16. Hugging Face Diffusers image-to-image and inpainting documentation:
    <https://huggingface.co/docs/diffusers/en/using-diffusers/img2img> and
    <https://huggingface.co/docs/diffusers/en/using-diffusers/inpaint>
17. OpenAI Image API documentation:
    <https://platform.openai.com/docs/guides/image-generation>
18. Google Vertex AI Imagen image editing documentation:
    <https://cloud.google.com/vertex-ai/generative-ai/docs/image/edit-images>
19. Adobe Firefly Services API documentation:
    <https://developer.adobe.com/firefly-services/docs/firefly-api/>
20. Content Authenticity Initiative, `c2patool` documentation:
    <https://opensource.contentauthenticity.org/docs/c2patool/>
