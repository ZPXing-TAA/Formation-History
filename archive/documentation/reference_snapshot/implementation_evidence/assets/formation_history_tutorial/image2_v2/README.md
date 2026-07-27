# Image2 4K tutorial figures

These figures replace the earlier dense TikZ card layouts in the tutorial.
Each background was generated with the bundled `image_gen` CLI fallback using
`gpt-image-2`, at `3840x2160` and high quality. The generated backgrounds do
not contain technical text. Large labels and formulas are added as a separate
TeX overlay and composited at the original 4K canvas size.

## Final figures

- `variable_system_image2_v2_labeled_4k.png`: global history, dense evidence, and source-instance overview.
- `sgcb_four_cases_image2_v3_labeled_4k.png`: strict four-column `S/G/C/B` comparison.
- `atr_source_partition_image2_v2_labeled_4k.png`: `A/T/R` source-instance explanation.

The `sgcb_four_cases_image2_v3` background was regenerated after rejecting an
earlier output whose masks contradicted the label policy. The accepted mask
patterns are:

```text
column 1: S=0, G=0, C=1, B=0
column 2: S=local, G=0, C=1, B=boundary
column 3: S=local, G=local, C=outside, B=boundary
column 4: S=0, G=1, C=0, B=0
```

The generated illustration is explanatory only. It is not dataset truth,
training input, or benchmark evidence.
