# AIGC Detection: MLLM-Core Latent Provenance Model Specification

Date: 2026-05-31

## 1. Purpose

This document specifies the first computational model family for the
provenance-chain AIGC detection task defined in
`AIGC_provenance_chain_final_formulation.md` and trained/evaluated using the
dataset protocol in
`AIGC_provenance_chain_training_set_construction_protocol.md`.

The model is intentionally simple, but not image-only:

```text
decoded sRGB image + optional claim statement
  -> MLLM-core latent visual/provenance reasoning
  -> structured provenance outputs
```

The core building block is a multimodal large language model (MLLM) because
the task benefits from flexible image-text conditioning, broad visual
pretraining, and extensible structured prediction. The model still does not
treat AIGC detection as a single binary question. It predicts the partial
provenance graph needed by the formulation: origin, subsequent acquisition,
chain events, event ordering, dense local provenance maps, semantic change,
claim-conditioned consistency where applicable, and calibrated uncertainty.

## 2. Input Contract

The required detector input is one observed image decoded to an sRGB tensor.
The optional detector input is a user- or dataset-provided claim statement.

Allowed model input:

```text
image: float tensor with shape [3, H, W], decoded as sRGB
claim_text: optional string, or null when no claim is provided
```

The claim statement may describe an asserted provenance or evidential use,
for example:

```text
"This is an unedited camera photo."
"This image shows the original news event."
"This portrait was made by an AI image generator."
```

The claim statement is context, not ground truth. It may condition
claim-consistency or semantic-risk heads, but the primary provenance labels
remain predictions from the image and learned multimodal evidence.

Forbidden model inputs:

```text
metadata, EXIF, XMP, C2PA, manifests, rights records, filenames, directory
layout, sample ids, recipe ids, registry ids, hashes, platform labels,
camera/device/tool names, explicit codec parameters, handcrafted residual
maps, handcrafted frequency maps, handcrafted compression features, and any
other side channel not available from sRGB pixels or the optional claim text
```

The training and evaluation pipeline may use labels and manifests to compute
losses and metrics, but those fields must never enter the detector-facing
input path.

### 2.1 Image Preprocessing

Preprocessing should be minimal and label-independent:

1. Decode the observed image to RGB pixels.
2. Convert to sRGB if the decoder exposes a color profile; do not pass the
   profile itself to the model.
3. Resize or crop according to a fixed training recipe independent of labels
   and provenance metadata.
4. Normalize channel values with fixed constants.

The model may use multi-scale or high-resolution crops in later ablations,
but the primary v1 visual input remains sRGB pixels only.

### 2.2 Claim Text Preprocessing

Claim text is optional. When absent, use a fixed null-claim token or empty
claim template. When present, normalize only ordinary text formatting. Do not
append hidden labels, source identifiers, registry metadata, or collection
workflow hints.

The claim channel must be evaluated for leakage: if claim text trivially
names a dataset recipe or label, the sample is excluded from claim-conditioned
training for detector purposes.

## 3. Primary Model: MLLM-Core Latent Provenance Reasoner

The primary v1 model is the `MLLM-Core Latent Provenance Reasoner`.

It has four parts:

```text
sRGB visual encoder and projector
  + optional claim text tokenizer
  -> MLLM backbone
  -> latent visual/provenance reasoning loop
  -> structured prediction heads and dense decoder
```

The MLLM is the central computation block, not a report generator bolted onto
a conventional detector. A frozen or adapter-tuned MLLM is acceptable for the
first implementation, but the architecture should expose hidden states,
visual token embeddings, and attention maps needed for latent reasoning and
structured prediction.

### 3.1 Visual and Text Tokenization

The visual encoder maps the sRGB image into visual tokens in the MLLM's
joint embedding space. The text tokenizer maps the optional claim statement
and a fixed task prompt into text tokens.

The fixed task prompt should request structured provenance prediction, not
free-form chain-of-thought. It should not ask the model to explain itself in
natural language during detector inference.

### 3.2 Latent Visual/Provenance Reasoning Loop

The reasoning module should be based on current latent-reasoning methods, not
only on a few learned query tokens.

The v1 design combines the following mechanisms:

| Mechanism | Role in this detector |
|---|---|
| Continuous hidden-state feedback | Reuse MLLM hidden states as latent thought inputs, following continuous-reasoning work such as Coconut. |
| Latent visual token generation | Generate or refine continuous visual tokens inside the MLLM rather than verbalizing visual evidence. |
| Visual-token reconstruction/alignment | Ground generated latents by reconstructing selected visual tokens or dense supervision targets. |
| Latent visual refocusing | Let the model revisit image regions or visual tokens in latent space when event evidence is uncertain. |
| Feature-space alignment | Map decoder hidden states into input-compatible visual-latent space before feeding them back. |
| Provenance memory state | Maintain compact latent state for event presence, event order, local regions, and uncertainty. |

Learned query tokens may still be used as output anchors for provenance
heads, but they are not the full reasoning method. The main reasoning path is
an MLLM-native latent trajectory over image, optional text, and continuous
visual/provenance tokens.

### 3.3 Latent Reasoning Design Basis

As of 2026-05-31, the relevant method families are:

| Method Family | Useful idea for AIGC provenance detection |
|---|---|
| Coconut-style continuous thought | Feed continuous hidden states back into the language model instead of decoding intermediate reasoning text. |
| Latent Visual Reasoning (LVR) | Train the MLLM to generate latent states that reconstruct query-relevant visual tokens. |
| Mirage / Machine Mental Imagery | Interleave text tokens with latent visual tokens without generating pixel-level helper images. |
| Chain-of-Visual-Thought (COVT) | Use compact continuous visual tokens trained against dense visual supervision. |
| LaRe / latent refocusing | Refocus on visual evidence in latent space instead of cropping or injecting explicit visual tokens repeatedly. |
| GAP-style granular alignment | Correct feature-space mismatch before feeding generated hidden states back as visual latents. |
| Silent LVR findings | Validate whether latent tokens actually affect predictions; do not assume latent traces are faithful explanations. |

These methods motivate a detector that reasons in continuous multimodal
states and exposes only structured forensic outputs.

### 3.4 Structured Heads

The model must emit the following outputs:

```text
initial_digital_event_logits: [num_initial_event_classes]
last_acquisition_event_logits: [num_last_acquisition_classes]
chain_event_presence_logits: [num_chain_event_types]
chain_event_order_logits: [num_chain_event_types, num_chain_event_types]
semantic_change_degree_logits: [num_semantic_degree_classes]
confidence_logit: scalar
abstention_logit: scalar
claim_consistency_logits: optional, when claim labels exist
claim_relevance_logits: optional, when claim labels exist
dense_masks:
  ai_origin_region_logit_map: [H_out, W_out]
  ai_edited_region_logit_map: [H_out, W_out]
  spliced_region_logit_map: [H_out, W_out]
  source_region_id_logits: [num_source_slots, H_out, W_out] when applicable
  uncertain_region_logit_map: [H_out, W_out]
```

The heads predict provenance evidence directly. They do not produce a single
universal "AI probability" as the primary output. Such a score may be derived
later from the structured predictions for a specific application policy.

## 4. Reasoning and Explanation Policy

The primary detector uses MLLM latent visual/provenance reasoning, not
explicit natural-language reasoning as the explanation.

This remains true even if the chosen MLLM is a reasoning model that can emit
reasoning text. In this problem, generated reasoning text is not a valid
forensic explanation because the decisive evidence may be statistical,
distributed, or imperceptible to humans. Text can be helpful for presentation
or analyst workflow, but it is not the detector's proof.

The useful explanation surface is measurable provenance evidence:

```text
structured labels
ordered event scores
dense provenance maps
claim-consistency outputs when a claim is supplied
calibrated uncertainty
abstention behavior
transfer and ablation evidence
```

The system may optionally generate a natural-language report after inference,
but that report must be derived from structured outputs and should be treated
as presentation, not detector evidence.

## 5. Training Objective

Training uses controlled-complete samples wherever available and
verified-partial samples only for labels known to be verified.

Required losses:

| Target | Loss |
|---|---|
| `initial_digital_event` | Cross entropy over known initial-event classes |
| `last_acquisition_event` | Cross entropy, including `none` |
| `chain_event_presence` | Multi-label binary cross entropy |
| `chain_event_order` | Pairwise binary cross entropy or masked cross entropy over labeled event pairs |
| Dense masks | Pixel-wise BCE/Dice/Focal-style loss, ignoring `uncertain_region` where required by evaluation |
| `source_region_id` | Masked per-pixel cross entropy where source maps exist |
| `semantic_change_degree` | Cross entropy for labeled samples only |
| Claim consistency/relevance | Masked classification loss where claim labels exist |
| Calibration/confidence | Validation-calibrated confidence loss, selective-risk surrogate, or equivalent |
| Abstention | Selective prediction loss tied to validation risk/coverage targets |

Latent-reasoning auxiliary losses:

| Auxiliary Target | Purpose |
|---|---|
| Visual-latent reconstruction | Keep generated latents grounded in image evidence rather than language fluency. |
| Dense-supervision reconstruction | Encourage latent visual tokens to preserve local evidence needed for masks. |
| Latent-head alignment | Map decoder hidden states into input-compatible visual-latent space before reuse. |
| Latent utilization | Encourage later prediction heads to attend to or depend on latent states. |
| Latent dropout/noise consistency | Test robustness and detect latent tokens that act as unused placeholders. |

All losses must support label masks. Unknown fields in verified-partial
examples are not negatives.

### 5.1 Training Schedule

Use a staged schedule, keeping the implementation tractable:

1. Train a plain MLLM structured-head baseline from sRGB image and optional
   claim text, without latent feedback.
2. Add latent visual/provenance tokens with reconstruction and alignment
   losses while freezing most of the MLLM backbone or using LoRA/adapters.
3. Train dense decoders and provenance heads jointly with the latent loop.
4. Calibrate confidence and abstention on validation data.
5. Optionally apply reinforcement learning or direct preference optimization
   against structured provenance metrics, not against text-rationale style.
6. Report public-core-only and public-core-plus-supplement results when the
   supplement is available.

The plain MLLM model is a sanity-check baseline. The latent MLLM reasoner is
the primary model because event composition, ordering, local evidence, claim
conditioning, and uncertainty are structured multimodal reasoning tasks.

## 6. Baselines and Ablations

Required baselines:

| Model | Purpose |
|---|---|
| `MLLMStructuredHeads` | Same image/claim inputs and structured heads, without latent visual reasoning. |
| `ImageEncoderStructuredHeads` | Non-MLLM sRGB-only sanity baseline. |
| `TextCoTReportVariant` | Allows text rationales for reporting only; verifies that text reasoning is not treated as explanation. |

Required latent ablations:

```text
remove generated latent visual tokens
replace latent visual tokens with random or learned null tokens
disable latent-to-visual feature alignment
disable dense latent reconstruction
disable claim text
use image-only inputs
use claim-only inputs as a leakage check
```

Allowed ablations after the primary model is established:

```text
higher input resolution or multi-crop evaluation
larger latent depth, recurrence count, or latent-token budget
different MLLM backbones
different visual-latent reconstruction targets
loss weighting and calibration variants
```

Deferred ablation:

```text
handcrafted residual/frequency/compression inputs
```

This deferred ablation is admitted only if the image/claim MLLM model fails a
specific held-out transfer requirement and the added handcrafted input gives
a meaningful, reproducible gain without creating shortcut leakage.

## 7. Evaluation

Evaluation follows the training-set protocol baseline report.

Required metrics:

| Prediction Target | Metric |
|---|---|
| `initial_digital_event` | Macro-F1, per-class recall, calibration error |
| `last_acquisition_event` | Macro-F1, per-class recall including `none`, calibration error |
| `chain_event_presence` | Event mAP and per-event performance |
| `chain_event_order` | Pairwise event-order accuracy on chains with at least two labeled events |
| Dense masks | IoU and pixel/region F1, ignoring `uncertain_region` as specified |
| Claim consistency/relevance | Accuracy, Macro-F1, and calibration where claim labels exist |
| Uncertainty and abstention | Selective risk/coverage |
| Held-out factors | Transfer gaps relative to matched-reference performance |

Required held-out reporting:

```text
cross-generator/editor
cross-software/algorithm
cross-hardware/carrier
cross-platform workflow, with international and mainland-China strata reported
compound out-of-distribution chains
rights-dependent supplement ablation
learning curves over controlled-core subsets
claim-present versus claim-absent evaluation
latent-token ablation and intervention tests
```

Latent reasoning is considered useful only if it improves held-out structured
provenance metrics, dense localization, calibration, or selective-risk
behavior. A plausible-looking latent trace or generated text report is not
evidence of correctness.

## 8. Acceptance Criteria for v1

The v1 computational model is acceptable when:

1. It trains and evaluates using decoded sRGB pixels plus optional claim text
   as detector input.
2. It uses an MLLM as the central computation block.
3. It implements latent visual/provenance reasoning beyond simple learned
   query tokens.
4. It emits every required structured provenance output.
5. It supports label-masked training for verified-partial examples.
6. It reports the required metrics, held-out transfer gaps, claim-conditioned
   results, and latent-token ablations.
7. It does not claim natural-language rationales are detector explanations.

## 9. Non-Goals

The v1 model does not:

```text
consume metadata or audit records
consume handcrafted forensic feature maps
train on explicit chain-of-thought text as ground-truth explanation
produce a binary AI score as the primary task
make malicious/benign judgments
replace provenance labels with content-family labels
trust generated reasoning text as forensic evidence
```

These exclusions keep the algorithm as simple as possible while preserving
the problem's required provenance structure and MLLM flexibility.

## 10. Source Basis for Latent Reasoning

The latent-reasoning design is informed by recent primary sources:

1. Shibo Hao et al., *Training Large Language Models to Reason in a
   Continuous Latent Space*, arXiv:2412.06769, accepted to COLM 2025:
   <https://arxiv.org/abs/2412.06769>
2. Bangzheng Li et al., *Latent Visual Reasoning*, arXiv:2509.24251:
   <https://arxiv.org/abs/2509.24251>
3. Zeyuan Yang et al., *Machine Mental Imagery: Empower Multimodal Reasoning
   with Latent Visual Tokens*, CVPR 2026:
   <https://openaccess.thecvf.com/content/CVPR2026/html/Yang_Machine_Mental_Imagery_Empower_Multimodal_Reasoning_with_Latent_Visual_Tokens_CVPR_2026_paper.html>
4. Yiming Qin et al., *Chain-of-Visual-Thought: Teaching VLMs to See and
   Think Better with Continuous Visual Tokens*, arXiv:2511.19418:
   <https://arxiv.org/abs/2511.19418>
5. Jizheng Ma et al., *Multimodal Reasoning via Latent Refocusing*,
   arXiv:2511.02360:
   <https://arxiv.org/abs/2511.02360>
6. Yanting Miao et al., *Fill the GAP: A Granular Alignment Paradigm for
   Visual Reasoning in Multimodal Large Language Models*, arXiv:2605.12374:
   <https://arxiv.org/abs/2605.12374>
7. Dongyao Zhu et al., *Leveraging Latent Visual Reasoning in Silence*,
   arXiv:2605.18641:
   <https://arxiv.org/abs/2605.18641>
