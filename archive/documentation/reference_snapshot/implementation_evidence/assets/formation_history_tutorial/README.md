# Formation History tutorial figures

The diagrams in this directory are deterministic scientific figures. Equations
and Chinese labels are typeset by TeX rather than drawn by an image model.

Editable sources live in `tex/`:

- `formation_history_concept_labeled_v1.tex`
- `variable_system_overview.tex`
- `sgcb_four_cases.tex`
- `atr_source_partition.tex`

The current document uses the Image2 4K figures under `image2_v2/`. The older
TikZ-heavy figures remain as editable historical artifacts, but are no longer
referenced by the tutorial because their dense layout becomes blurry at
Markdown preview width.

`formation_history_concept_imagegen_v1.png` is the only model-generated
concept illustration in this directory. Its exact prompt and generation
settings are recorded in `formation_history_concept_imagegen_v1.prompt.md`.
Technical labels are added by the TeX source rather than generated as pixels
by the image model.

Each source is compiled with Tectonic, for example:

```bash
cd tex
tectonic --outdir ../ variable_system_overview.tex
```

The vector PDF is the rendering master. The PNG is a 2400-pixel-wide document
preview generated from the PDF.
