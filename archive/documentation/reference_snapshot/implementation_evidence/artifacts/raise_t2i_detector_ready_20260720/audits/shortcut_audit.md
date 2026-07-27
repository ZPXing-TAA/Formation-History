# RAISE + T2I detector-ready shortcut audit

- Status: `complete_with_diagnostics`
- Records: 9344
- Real: 7844
- Text-to-image: 1500
- Semantic-matched diagnostic subset: 2524 ({'real': 1262, 'text_to_image': 1262})
- Hard errors: 0

| Probe | Balanced accuracy | ROC AUC | Indicator |
|---|---:|---:|---|
| Filename char n-gram | 0.5111 | 0.5120 | low |
| Semantic cluster only (full) | 0.5520 | 0.5908 | elevated |
| Semantic cluster only (matched diagnostic) | 0.5000 | 0.5000 | low |
| Low-complexity visual (matched diagnostic) | 0.6538 | 0.7676 | elevated |

All learned probes are diagnostic indicators, not pass/fail gates. Structural image,
duplicate, metadata, manifest, path, and split-leakage checks remain hard controls.
