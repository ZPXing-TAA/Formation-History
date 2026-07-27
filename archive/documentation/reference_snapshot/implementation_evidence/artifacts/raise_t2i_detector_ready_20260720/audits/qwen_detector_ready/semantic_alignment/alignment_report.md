# RAISE-only semantic alignment report

- Status: `complete`
- Real reference: RAISE TIFF only (7844 images)
- RAW/NEF used: no
- Candidate type: `detector_ready_image`
- Candidate modality: `image`
- Candidate records: 1500
- Embedding space: `Qwen3-VL-Embedding-2B detector-ready`
- Camera input: `JPEG-q95-1024x768-4:4:4`
- Semantic clusters: 64
- Normalized Jensen-Shannon divergence: 0.037105
- Total variation distance: 0.157449
- RAISE target mass covered: 0.996303
- Requested aligned subset: 1500
- Selected candidates: 1262
- Selection shortfall: 238
- Selected by generator: ungrouped=1262

## Interpretation

This report measures completed candidate images in the RAISE-derived Qwen3-VL-Embedding-2B detector-ready space.

The clustering target describes semantic content only. It does not remove file-format,
resolution, compression, metadata, or source-dataset shortcuts. Those controls must be
applied independently when detector-ready images are exported.
