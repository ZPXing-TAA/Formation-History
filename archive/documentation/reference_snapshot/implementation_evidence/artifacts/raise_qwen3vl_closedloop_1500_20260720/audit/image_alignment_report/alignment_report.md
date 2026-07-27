# RAISE-only semantic alignment report

- Status: `complete`
- Real reference: RAISE TIFF only (8153 images)
- RAW/NEF used: no
- Candidate type: `generated_image`
- Candidate modality: `image`
- Candidate records: 1500
- Embedding space: `Qwen3-VL-Embedding-2B`
- Camera input: `JPEG-proxy-q95-512`
- Semantic clusters: 64
- Normalized Jensen-Shannon divergence: 0.013092
- Total variation distance: 0.110922
- RAISE target mass covered: 1.000000
- Requested aligned subset: 1500
- Selected candidates: 1337
- Selection shortfall: 163
- Selected by generator: gen_flux1_dev_001=277, gen_qwen_image_2512_001=268, gen_sd35_large_001=274, gen_sd35_medium_001=255, gen_z_image_001=263

## Interpretation

This report measures completed candidate images in the RAISE-derived Qwen3-VL-Embedding-2B space.

The clustering target describes semantic content only. It does not remove file-format,
resolution, compression, metadata, or source-dataset shortcuts. Those controls must be
applied independently when detector-ready images are exported.
