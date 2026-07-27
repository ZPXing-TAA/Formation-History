# AIGC Detection: Final Provenance Chain Formulation

Date: 2026-05-24

## 1. Goal

The detection problem should not be formulated as only:

```text
Is this image AI-generated?
```

The practical target is:

```text
Given an observed image, estimate the digital provenance chain that could
have produced it, identify AI or non-AI manipulations within that chain,
localize modified regions when relevant, and report calibrated uncertainty.
```

The primary supervision should emphasize the digital processing pipeline:

1. `initial_digital_event`: the earliest known event creating a digital visual asset.
2. `chain_events`: intermediate carrier transformations and manipulations.
3. `last_acquisition_event`: an optional subsequent capture/recapture event, populated only when an already digital asset is acquired again after `initial_digital_event`.
4. Secondary labels: manipulation scope, region masks, semantic change degree, and lightweight content context.

Content types such as scene, portrait, document, poster, or illustration are secondary. They should not define the primary provenance classes.

## 2. One Provenance Event Chain, Not Two

Carrier transformations and manipulations should be distinguished in the label schema because they describe different evidence:

| Event Kind | Question Answered | Examples |
|---|---|---|
| `acquisition_or_creation` | How did a digital visual asset enter the chain? | camera capture, scan, screenshot, file export, AI generation |
| `carrier_transformation` | Did an existing digital/physical carrier change state? | print, screen display, camera recapture, scan recapture |
| `manipulation_or_processing` | Were pixels or represented content altered? | recompression, resize, local AI edit, object removal, compositing |

They do not form independent chains. They are ordered events in a single chain:

```text
initial digital event
  -> zero or more carrier transformations and/or manipulations
  -> optional last acquisition event (only for subsequent recapture/capture)
  -> possible post-acquisition processing
  -> observed image
```

For a composite image, the chain generalizes to a provenance graph:

```text
source chain A ----\
                    -> compositing/edit event -> final chain -> observed image
source chain B ----/
```

The graph is needed only where multiple source regions merge. Ordinary samples can be annotated as one ordered chain.

## 3. Initial Digital Event

### Definition

`initial_digital_event` is the earliest known event that creates the first digital visual asset being tracked.

It is an image-level label for a single-source example. For a composite with independently sourced regions, each source branch may have its own initial event.

### Categories

| Category | Transform Type | Explanation |
|---|---|---|
| `physical_to_digital_camera_capture` | physical -> digital | A camera sensor first digitizes a physical carrier or real optical state. The content itself is not part of this label. |
| `physical_to_digital_scanner_capture` | physical -> digital | A scanner first digitizes a physical carrier. The carrier may be paper, a print, or any scannable surface; content type is separate. |
| `digital_to_digital_screenshot_capture` | digital -> digital | A digital display/framebuffer state is directly captured as an image. |
| `digital_to_digital_file_export` | digital -> digital | A non-AI digital visual source is exported/rasterized/rendered into an image file. This includes document and graphics export without making their content top-level labels. |
| `model_to_digital_ai_generation` | model -> digital | A generative model directly produces the first digital image asset. This includes unconditional or prompted full-image generation. |
| `unknown` | unknown | The earliest digital event is not known reliably. |

### Important Exclusion

Recompression is not an `initial_digital_event`.

```text
PNG -> JPEG
JPEG -> social-media resized JPEG
JPEG -> WebP
```

These transform an already existing digital asset. They must be annotated as chain processing/manipulation events, such as `digital_recompression` or `platform_reencoding`.

## 4. Last Acquisition Event

### Definition

`last_acquisition_event` is an optional subsequent capture/recapture event for an already-created digital asset. It is populated only if an acquisition event occurs strictly after `initial_digital_event`.

It is therefore not a duplicate of `initial_digital_event`. If a camera photo is digitally edited and recompressed without being captured again, its `last_acquisition_event` is `none`.

For physical recapture, a preceding digital-to-physical carrier transformation is required:

```text
digital asset -> print/screen display/projection -> camera/scanner recapture
```

A subsequent direct screenshot is also a valid re-acquisition in the digital domain:

```text
digital asset -> displayed/composed in an interface -> screenshot capture
```

It is not necessarily the last operation in the full chain. For example, recompression may happen after a subsequent acquisition.

### Categories

| Category | Transform Type | Explanation |
|---|---|---|
| `none` | not applicable | No subsequent capture/recapture occurred after `initial_digital_event`; digital editing or recompression may still occur. |
| `physical_to_digital_camera_capture` | physical -> digital | An already-created digital asset is printed, displayed, or projected and subsequently photographed. |
| `physical_to_digital_scanner_capture` | physical -> digital | An already-created digital asset is transferred to a physical carrier and subsequently scanned. |
| `digital_to_digital_screenshot_capture` | digital -> digital | An already-created digital asset is subsequently captured through a direct screenshot/screen capture. |
| `unknown` | unknown | A later acquisition may have occurred, but its type cannot be reliably labeled. |

### Labeling Rule for Saves and Recompression

`digital_to_digital_file_export` and `model_to_digital_ai_generation` are initial-event categories, not `last_acquisition_event` categories. When they operate on an already tracked digital asset, represent them as an appropriate chain event, such as compositing/export processing or `global_ai_regeneration`.

Use `digital_to_digital_file_export` as `initial_digital_event` when a digital source representation is made into the first image asset being tracked, for example:

```text
editable graphic/layout -> exported image
rendered visual scene -> image
digital document page -> raster image
new digital composite -> flattened output image
```

Use processing labels instead when an already tracked raster image is merely converted, resized, or recompressed:

```text
camera JPEG -> resized JPEG
screenshot PNG -> compressed WebP
AI PNG -> social-platform JPEG
```

Use `last_acquisition_event` only when the already-created digital asset is subsequently acquired by camera, scanner, or direct screenshot capture.

## 5. Chain Events

Each event should be represented with a compact common structure:

```json
{
  "event_type": "digital_recompression",
  "event_kind": "manipulation_or_processing",
  "order": 3,
  "scope": "global",
  "region_mask": null,
  "semantic_change_degree": "none"
}
```

### 5.1 Carrier Transformation Events

These track transitions between digital and physical carriers. They do not by themselves assert that depicted content changed.

| Event Type | Transform Type | Meaning | Label Granularity |
|---|---|---|---|
| `digital_to_physical_print` | digital -> physical | A digital asset is printed to a physical surface. | global |
| `digital_to_physical_screen_display` | digital -> physical optical state | A digital asset is displayed on a screen for later optical recapture. | global |
| `digital_to_physical_projection` | digital -> physical optical state | A digital asset is projected for later capture. | global |
| `physical_to_digital_camera_recapture` | physical -> digital | A prior printed/displayed/projection carrier is photographed again. | global; optional evidence map |
| `physical_to_digital_scanner_recapture` | physical -> digital | A prior printed physical carrier is scanned again. | global; optional evidence map |

When a recapture is the latest acquisition anchor, its top-level value is also recorded in `last_acquisition_event` as camera capture or scanner capture.

### 5.2 Manipulation and Processing Events

These change pixels, signal characteristics, or represented content.

| Event Type | Meaning | Scope | Required Dense Label? |
|---|---|---|---|
| `digital_recompression` | JPEG/WebP/AVIF or similar encoding of an existing raster asset | global by default | no |
| `platform_reencoding` | Platform/app output involving recompression, resize, or metadata removal | global by default | no |
| `resize_or_crop` | Spatial resampling or cropping | global | no |
| `color_or_tone_adjustment` | Global appearance adjustment | global | no |
| `denoise_or_sharpen` | Filtering of existing pixels | global | no |
| `manual_local_retouch` | Local human/manual alteration | local | yes, when controlled |
| `splicing_or_compositing` | Combining source regions into a new asset | local or multi-region | yes |
| `local_ai_edit` | AI inpainting, outpainting, object change, face change, or background replacement affecting a region | local | yes |
| `global_ai_regeneration` | Existing image is globally transformed/regenerated by an AI model | global | full-image label; soft map optional |

### AI Generation Versus AI Edit

Use the following distinction:

| Situation | Initial/Last Anchor Label | Manipulation Label |
|---|---|---|
| AI creates an image without an existing image asset being preserved | `model_to_digital_ai_generation` | optional `global_ai_generation` summary |
| Existing image is locally modified by AI while most of its source provenance remains | retain the source acquisition anchor unless a later recapture/export creates a new tracked carrier | `local_ai_edit` with required region mask |
| Existing image is globally regenerated by an AI model | initial event remains that of the source; `last_acquisition_event` is `none` unless a later camera/scanner/screenshot capture occurs | `global_ai_regeneration` |

## 6. Global and Dense Labels

Dense labels are required for local source mixing or local content alteration. They are not necessary for every technical processing event.

| Label | Granularity | Required When |
|---|---|---|
| `initial_digital_event` | global or per source branch | always, or `unknown` |
| `last_acquisition_event` | global final image | always; use `none` when no subsequent re-acquisition occurs and `unknown` only when a possible later acquisition cannot be resolved |
| `chain_event_presence` | global per event | controlled-chain training samples |
| `chain_event_order` | ordered event list | controlled-chain training samples |
| `ai_origin_region` | dense, overlapping | AI content is inserted/composited or mixed with non-AI regions |
| `ai_edited_region` | dense, overlapping | local AI editing occurs |
| `spliced_region` / `source_region_id` | dense | multiple source assets are composited |
| `recapture_evidence_region` | dense optional | localized physical/display/print recapture evidence is available |
| `uncertain_region` | dense optional | ground truth or evidence is ambiguous |

Dense provenance maps should be multi-label, not mutually exclusive. For example, the same pixels can be:

```text
AI-origin
printed
camera-recaptured
platform-recompressed
```

## 7. Semantic Change Degree, Not Benign/Malicious

Do not use `benign` versus `malicious` as a primary dataset label. Benignity depends on application context and claim:

```text
retouching may be acceptable in an advertisement
retouching may be material in an identity document
an AI-created image may be acceptable as artwork
the same image may be misleading if claimed as news evidence
```

Instead, optionally annotate the objective degree to which a manipulation changes visible meaning:

| `semantic_change_degree` | Meaning | Typical Examples |
|---|---|---|
| `none` | Alters encoding or signal presentation without intended content change | recompression, metadata removal, routine resize |
| `low` | Alters appearance while preserving principal depicted facts | mild color/tone correction, denoise, minor retouch |
| `medium` | Changes depicted elements or layout in a meaningful way | object insertion/removal, text change, background replacement |
| `high` | Changes identity, event interpretation, evidential meaning, or globally generates/regenerates the content | face identity edit, forged evidence region, full AI generation |
| `unknown` | Degree cannot be labeled reliably | uncontrolled or weakly sourced web sample |

This is a secondary event attribute. It supports later claim-conditioned risk assessment but does not replace provenance labels.

## 8. Example Chains

### 8.1 Camera Photo With Local AI Edit and Recompression

```text
physical world -> camera photo -> local AI inpainting -> JPEG recompression -> observed image
```

```json
{
  "initial_digital_event": "physical_to_digital_camera_capture",
  "last_acquisition_event": "none",
  "chain_events": [
    {
      "event_type": "local_ai_edit",
      "event_kind": "manipulation_or_processing",
      "scope": "local",
      "semantic_change_degree": "medium",
      "region_mask": "mask_ai_edit.png"
    },
    {
      "event_type": "digital_recompression",
      "event_kind": "manipulation_or_processing",
      "scope": "global",
      "semantic_change_degree": "none",
      "region_mask": null
    }
  ]
}
```

### 8.2 AI Image Printed and Photographed by a Phone

```text
AI generation -> print -> camera recapture -> platform recompression -> observed image
```

```json
{
  "initial_digital_event": "model_to_digital_ai_generation",
  "last_acquisition_event": "physical_to_digital_camera_capture",
  "chain_events": [
    {
      "event_type": "digital_to_physical_print",
      "event_kind": "carrier_transformation",
      "scope": "global",
      "order": 1
    },
    {
      "event_type": "physical_to_digital_camera_recapture",
      "event_kind": "carrier_transformation",
      "scope": "global",
      "order": 2
    },
    {
      "event_type": "platform_reencoding",
      "event_kind": "manipulation_or_processing",
      "scope": "global",
      "semantic_change_degree": "none",
      "order": 3
    }
  ],
  "dense_labels": {
    "ai_origin_region": "full_image",
    "recapture_evidence_region": "optional_full_image"
  }
}
```

### 8.3 Human Digital Graphic Exported as an Image

```text
digital design source -> file export -> observed image
```

```json
{
  "initial_digital_event": "digital_to_digital_file_export",
  "last_acquisition_event": "none",
  "chain_events": []
}
```

Content such as poster, illustration, or document may be retained only as a secondary context label.

### 8.4 Camera Background With AI-Inserted Object, Then Printed and Scanned

```text
camera photo ----\
                  -> local AI edit/composite -> print -> scanner recapture -> observed image
AI object source -/
```

```json
{
  "source_branches": [
    {
      "source_id": "background",
      "initial_digital_event": "physical_to_digital_camera_capture"
    },
    {
      "source_id": "inserted_object",
      "initial_digital_event": "model_to_digital_ai_generation"
    }
  ],
  "last_acquisition_event": "physical_to_digital_scanner_capture",
  "chain_events": [
    {
      "event_type": "splicing_or_compositing",
      "event_kind": "manipulation_or_processing",
      "scope": "local",
      "semantic_change_degree": "medium",
      "region_mask": "mask_inserted_object.png"
    },
    {
      "event_type": "digital_to_physical_print",
      "event_kind": "carrier_transformation",
      "scope": "global"
    },
    {
      "event_type": "physical_to_digital_scanner_recapture",
      "event_kind": "carrier_transformation",
      "scope": "global"
    }
  ]
}
```

## 9. Minimal Actionable Training Annotation Schema

The first dataset release should use a compact schema:

```json
{
  "sample_id": "string",
  "initial_digital_event": "physical_to_digital_camera_capture | physical_to_digital_scanner_capture | digital_to_digital_screenshot_capture | digital_to_digital_file_export | model_to_digital_ai_generation | unknown",
  "last_acquisition_event": "none | physical_to_digital_camera_capture | physical_to_digital_scanner_capture | digital_to_digital_screenshot_capture | unknown",
  "chain_events": [
    {
      "event_type": "string",
      "event_kind": "carrier_transformation | manipulation_or_processing",
      "order": 1,
      "scope": "global | local",
      "semantic_change_degree": "none | low | medium | high | unknown",
      "mask_path": null
    }
  ],
  "dense_masks": {
    "ai_origin_region": null,
    "ai_edited_region": null,
    "spliced_region": null
  },
  "secondary_context": {
    "content_family": "optional",
    "claim_context": "optional"
  }
}
```

Mandatory labels for controlled training data:

```text
initial_digital_event
last_acquisition_event (`none` when no subsequent re-acquisition occurs)
ordered chain_events
scope of every manipulation
dense masks for local AI edits and composites
```

Optional labels:

```text
semantic_change_degree
recapture evidence maps
content family
claim/context relevance
```

## 10. Computational Modeling Target

The model should predict a calibrated partial provenance graph:

```text
image encoder and forensic evidence branches
  -> initial digital event head
  -> chain event multi-label/order head
  -> last acquisition event head
  -> dense manipulation/source-region decoder
  -> semantic change degree head
  -> calibration and abstention head
```

The core model outputs are:

```text
1. probability distribution over initial_digital_event
2. probability distribution over optional subsequent `last_acquisition_event`, including `none`
3. occurrence and partial ordering of carrier/manipulation events
4. dense AI-edit and composite/source-region maps where applicable
5. calibrated uncertainty and abstention
```

The final forensic interpretation should be derived from this provenance evidence. It should not collapse the entire task into one universal AI probability.
