# 九类 Formation History 视觉 Pilot Prompt 记录

日期：2026-07-21

## 口径

- Part 1 与 Part 3 直接抽取已有 canonical Real/T2I 文件，没有重新生成。
- Part 2、4、5、6、7、8、9 使用 OpenAI built-in imagegen 编辑模式生成。
- 这些 prompt 用于验证类别定义、输入角色和视觉差异是否容易理解，不构成正式 benchmark 生成协议。
- 正式协议仍需冻结模型/版本/seed，保存精确 mask、transform、blend、z-order 和可重放 source graph。

## 共用约束

所有编辑 prompt 都明确：

```text
Style/medium: ordinary photorealistic camera image with realistic materials and everyday imperfections.
Avoid: illustration, cinematic grading, extra objects, text overlays, watermark.
```

## Part 2: real_splice

共用模板：

```text
Use case: compositing
Input images: Image 1 is the real-photo base; Image 2 is an independent real-photo insert source.
Constraints: both visible source regions must remain traceable to the two real inputs; preserve the base framing and all content outside the stated source mask.
```

三个操作：

1. 湖景为 base，将 Real 建筑片段作为远处湖岸建筑插入。
2. 建筑外墙为 base，仅把一个开窗内部替换为另一张 Real 湖景。
3. 旋转木马为 base，仅把中央装饰画板替换为 Real 建筑外墙片段。

## Part 4: i2i_global

共用模板：

```text
Use case: style-transfer
Primary request: Globally regenerate the entire image as a newly synthesized photorealistic reconstruction.
Constraints: all pixels may be resynthesized, but make no intentional semantic edit; do not add, remove, replace, or recolor any subject or object; preserve viewpoint, layout, crop, subject identities, scale, and scene meaning.
```

三个输入分别为 Real 旋转木马、Real 湖景、Real 建筑街景。

## Part 5: i2i_global_local_semantic

共用模板：

```text
Use case: precise-object-edit
Primary request: Globally regenerate the entire photograph while making exactly one intended local semantic change.
Constraints: the entire output is generator-resampled, but the intentional semantic change is local; no other semantic change is allowed.
```

三个局部语义操作：

1. 把中央白色旋转木马马匹替换为黑白条纹斑马。
2. 在湖面中景新增一艘小型红色帆船。
3. 仅把左下窗台白花替换为红色天竺葵。

## Part 6: inpaint_pixel_local

共用模板：

```text
Use case: precise-object-edit
Style/medium: seamless photorealistic local inpainting matching the source camera photograph.
Constraints: change only pixels inside the described local mask; preserve every pixel outside the mask exactly; no global restyling or resampling.
```

三个 nominal mask 操作：

1. 删除旋转木马画面最右侧的小型红色装饰物。
2. 删除湖景中央远处房屋，并用树木和湖岸补全。
3. 仅把建筑中下方窗台白花替换为小型绿色蕨类盆栽。

注意：built-in imagegen 没有返回精确 mask，也不能据此证明 mask 外像素完全相同；因此这三张不是 strict Part 6 样本。

## Part 7: real_background_ai_insert

共用模板：

```text
Use case: compositing
Input images: Image 1 is the real-photo background; Image 2 is the independent AI-generated foreground source.
Constraints: keep Image 1 framing and background content unchanged outside the inserted foreground mask; preserve the inserted source as one traceable node.
```

三个操作：

1. Real 湖景背景 + AI 旋转木马马匹前景。
2. Real 建筑背景 + AI 奶酪轮前景。
3. Real 旋转木马背景 + AI 常绿树前景。

## Part 8: ai_background_real_insert

共用模板：

```text
Use case: compositing
Input images: Image 1 is the AI-generated background; Image 2 is the independent real-photo foreground source.
Constraints: keep Image 1 framing and background content unchanged outside the inserted source mask; retain the inserted real source as a traceable node with its camera origin.
```

三个操作：

1. AI 山谷背景 + Real 湖岸芦苇前景。
2. AI 旋转木马背景 + Real 白花窗台前景。
3. AI 奶酪窖背景 + Real 摄影者前景。

## Part 9: multi_source_composite

共用模板：

```text
Use case: compositing
Source graph: three independent source nodes with Image 1 as base and Images 2–3 as separately masked inserts; preserve z-order and distinct masks.
Constraints: use all three inputs; do not merge the two insert sources into one untraceable region; no fourth source.
```

三个组合：

1. AI 山谷 base + Real 建筑 + AI 旋转木马马匹。
2. Real 建筑 base + AI 奶酪轮 + Real 摄影者。
3. AI 奶酪窖 base + Real 芦苇 + AI 旋转木马马匹。
