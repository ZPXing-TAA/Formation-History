# 形成历史推断研究计划

日期：2026-07-08

> 九类数据的当前完成度、统一 shortcut gates、建设顺序与退出标准见
> `formation_history_parts_overall_plan_zh.md`。

## 一句话目标

构建一个仅基于最终图像的取证框架，用于推断图像是如何形成的，并区分相机后裔像素、生成器重采样像素以及发生语义编辑的区域，而不是只做真实/AI 二分类，或只定位“看起来像被编辑过”的区域。

## 核心论点

现有方法通常把几个不同问题混在一起：

- 这张图看起来像 AI 生成的吗？
- 某个局部区域是否被篡改？
- 两个 patch 是否彼此一致？
- 某个 patch 是否包含相机/EXIF 类证据？

我们的目标问题更广：

> 在决策时仅给定最终 RGB 图像，推断潜在形成历史及其对应图的后验分布。

关键区别在于：语义上的局部性和像素溯源上的局部性不是一回事。一次局部提示词编辑可能触发整图 image-to-image 再生成，因此即便语义上只改了一个物体，所有像素也可能都经过生成器重采样。相反，局部 inpainting 可能会保留大部分摄影像素不变。

## 这不是什么

这个项目不应被表述为：

- 另一篇手工残差特征检测论文；
- 另一篇 EXIF 预测/自一致性检测论文；
- 另一套局部编辑 mask benchmark；
- 另一篇逆 ISP 重建论文；
- 一种把残差、直方图、相机和语义特征不断融合以换取更高准确率的配方。

旧的 sRGB-to-RAW 分支仍可作为负证据和背景参考，但新论文的中心应当是形成历史分解。

## 最接近的已有工作与缺口

### Huh 等人的 Self-Consistency

Huh 等人利用相机/EXIF 派生监督来学习图像区域之间是否相互一致。这确实属于真实相机证据，但它主要回答的是一个相对问题：不同 patch 是否看起来来自同一采集来源？

缺口：它并不能区分局部语义干预与整图再生成，也没有显式推断相机后裔像素与生成器重采样像素。

### EXIF-As-Language 与 SDAIE

EXIF-as-language 学习图像与相机元数据之间的关联。SDAIE 及相关 EXIF 预文本方法，则将相机元数据预测/排序作为 AI 生成图像检测的自监督证据。

缺口：这些方法仍然把相机元数据证据作为判别代理。它们没有把 text-to-image、整图 image-to-image 再生成、局部提示词编辑、局部 inpainting 和合成建模为不同的潜在因果历史。

### 现代 AI 编辑与定位 Benchmark

UniAIDet、NeXT-IMDL、LocateEdit-Bench、DiffSeg30k、TGIF2、BR-Gen、INP-X 和 DiffusionPrint 已经开始面向现代生成器、图像编辑、inpainting 和定位问题。

缺口：它们通常问的是“有没有 AI/篡改”和“篡改在哪”，而不是最终图像究竟来自无源生成、整图条件再生成、局部语义编辑但整图重采样，还是局部像素替换。

INP-X 尤其重要，因为它表明检测器可能过度依赖全局伪影，而不是关注真正被合成的局部区域。这支持了我们的中心论点：现有检测器经常把生成器伪影、被编辑的语义以及像素溯源混为一谈。

## 问题表述

### 输入

仅输入最终 RGB 图像。

在数据集构建和训练期间，源图像、提示词、mask、生成器、seed 和编辑操作可能是可用的；但在推理阶段，它们都不可用。

### 需要推断的潜变量

1. 图像级形成历史：
   - 真实相机照片；
   - 无源的文本/噪声到图像生成；
   - 无意图语义编辑的整图 image-to-image 再生成；
   - 带局部语义编辑的整图 image-to-image 再生成；
   - 保留背景像素的局部 inpainting/编辑；
   - 合成/混合历史；
   - 不确定/有歧义。

2. 相机后裔图 `C(x)`：
   - 像素/patch `x` 直接继承自相机采集的概率。

3. 生成器重采样图 `G(x)`：
   - 像素/patch `x` 由生成模型采样或重采样得到的概率。

4. 语义干预图 `S(x)`：
   - 位置 `x` 所描绘的场景内容是被编辑指令、mask 或提示词有意改变的概率。

这些图彼此相关，但不可互相替代。

### 期望输出

对每张图像输出：

- 各历史类别的校准后后验分布；
- 带不确定性的 `C(x)`、`G(x)` 与 `S(x)` 图；
- 选择性决策：只有在置信度足够时才作答，否则标记为歧义样本。

## 科学假设

### H1：不同形成历史会留下可分离的统计痕迹

真实照片、无源生成、整图 image-to-image 再生成和局部 inpainting，在相机证据、生成器伪影和跨 patch 依赖性方面存在统计差异。这种分离不会完美，但在受控协议和部分真实分布迁移下应当是可测的。

### H2：现有方法会系统性混淆语义编辑 mask 与像素溯源图

现有检测器/定位器往往会根据数据偏置去标记语义编辑区域、全局再生成区域，或者全局生成器伪影。只要语义局部性和溯源局部性不一致，它们就在诊断样例上失效。

### H3：显式监督不同潜变量会提升泛化

如果一个模型同时预测历史类别、相机后裔图、生成器重采样图和语义干预图，那么它应当比二分类 real/AI 检测器或单一编辑区域分割器泛化更好，尤其是在未见编辑模型和未见重采样强度下。

### H4：仅从最终 RGB 出发，某些历史天然具有歧义

论文不应声称可完美识别。一张由详细提示词生成的无源图像，在没有源图的情况下，可能与整图 image-to-image 再生成极为相似。正确的科学立场应是校准推断，而不是保证恢复真实历史。

## 数据集与 Benchmark 计划

### 数据来源

使用真实相机图像作为源图像，最好覆盖多样化相机和真实后处理流程。候选池包括：

- 现有本地 RAISE/sRGB 和 RAISE RAW 子集；
- MIT-Adobe FiveK 或类似真实摄影集合；
- 其他公开相机图像数据集，前提是许可允许重分发或至少允许发布衍生 benchmark 元数据。

生成/编辑图像应来自当前且多样的生成器：

- text-to-image：Midjourney、DALL-E/GPT-image 系列（若可用）、Stable Diffusion 各变体、FLUX、Firefly、Ideogram 或类似公开集合；
- image-to-image/编辑：Photoshop Generative Fill、FLUX Kontext、Qwen-Image-Edit、Step1X-Edit、SDXL img2img/inpainting 以及其他当前开放模型；
- Synthbuster 中的旧生成器只作为 baseline 和连续性检查，不应成为主 benchmark。

### 受控历史类型

为以下历史构造样本：

1. `real`：最终图像是原始照片或轻度后处理后的相机图像。
2. `text_to_image`：最终图像由文本/噪声生成，不使用源图像。
3. `i2i_global`：源照片作为条件输入，整图被重采样，但没有预期语义改动。
4. `i2i_global_local_semantic`：源照片作为条件输入，整图被重采样，但仅指示局部内容发生变化。
5. `inpaint_pixel_local`：源照片在 mask 外直接复制，仅 mask 内像素由生成器产生。
6. `splice_or_composite`：传统或混合来源的局部操纵。
7. `postprocessed`：对上述样本再施加 JPEG、resize、crop、screenshot、社交媒体式重压缩等后处理。

### 在 Benchmark 构建期间保存的标签

对每个样本保存：

- 最终图像路径；
- 源图像路径（若适用），但对测试时方法隐藏；
- 生成器/工具及版本；
- 提示词/编辑指令；
- 随机 seed（若可得）；
- 名义编辑 mask（若适用）；
- 源复制 mask，用于定义哪些像素被精确或近似精确保留自源图；
- 生成器重采样图 `G(x)`；
- 语义干预图 `S(x)`；
- 相机后裔图 `C(x)`；
- 后处理操作；
- 数据划分：train/validation/test/unseen-generator/unseen-operation。

### 关键诊断集

1. 语义局部、像素全局：
   - 仅做很小语义改动的整图 image-to-image 再生成。
   - 预期：`G(x)` 全局高，`S(x)` 局部。

2. 语义局部、像素局部：
   - 背景像素直接复制自源图的 inpainting。
   - 预期：`G(x)` 局部，`S(x)` 局部，mask 外 `C(x)` 较高。

3. 无语义编辑、像素全局：
   - 保持内容不变的整图 image-to-image 再生成。
   - 预期：`G(x)` 全局高，`S(x)` 低。

4. 无源整图 AI：
   - text-to-image。
   - 预期：`G(x)` 全局高，`C(x)` 全局低，`S(x)` 未定义/较低。

5. 真实相机：
   - 原始照片。
   - 预期：`C(x)` 全局高，`G(x)` 全局低，`S(x)` 低。

这些集合直接测试一个方法是否真正理解形成历史，而不仅仅是在检测某个“看起来被编辑过”的区域。

## 方法计划

### 先做 Baseline，再做模型

在提出新网络之前，先评估现有方法是否在上述诊断分类上失败：

- 二分类 AI 检测器：NPR、FreqNet、DIRE、AEROBLADE、AIDE/FIRE 类检测器、Synthbuster 类 baseline；
- 相机/元数据方法：Huh self-consistency、EXIF-as-language 风格特征、SDAIE/SDAIE-dagger；
- 操纵定位：TruFor、MVSS-Net、PSCC-Net、IML-ViT、ObjectFormer、ManTraNet 类 baseline；
- 生成式 inpainting 定位：DiffusionPrint 和近期编辑定位 baseline；
- watermark/provenance 系统：如果可用则单独报告，因为它们依赖嵌入式溯源信息。

### 提议模型：形成历史分解网络

第一个模型应当刻意保持简单：

- 一个图像编码器，提取多尺度特征；
- 一个图像级历史分类头；
- 三个 dense 预测头，分别对应 `C(x)`、`G(x)` 和 `S(x)`；
- 一个不确定性或拒答头，用于处理歧义样本。

训练损失应直接对应声明的输出：

- 图像级历史使用交叉熵；
- 每个监督图使用二值分割损失；
- 校准/拒答先做后验评估，仅在确有必要时再并入训练。

除非具体的失败分析证明有必要，否则不要加入残差直方图、相机代理手工特征或多种辅助损失。

### 为什么这不同于 Huh/SDAIE

Huh/SDAIE 关心的是：图像内容是否包含相机一致性证据，或者 patch 之间是否和相机元数据派生线索保持一致。

本方法问的是：

- 这个像素是否属于相机后裔？
- 这个像素是否经过生成器重采样？
- 这处场景内容是否被语义性改变？
- 哪一种全局形成历史最能解释这张最终图像？
- 当仅从最终图像出发时，哪些历史之间本质上不可区分？

相对 patch 一致性可以作为一个诊断性 baseline，但不应成为中心问题表述。

## 评估计划

### 图像级指标

- 历史分类准确率与 macro-F1；
- 每个 one-vs-rest 历史类别的 AUROC/AUPRC；
- 校准误差；
- 固定 coverage 下的 selective risk；
- `text_to_image`、`i2i_global` 与 `i2i_global_local_semantic` 之间的混淆情况。

### 图级指标

分别评估 `C(x)`、`G(x)` 和 `S(x)`：

- IoU 与 F1；
- 边界容忍 F1；
- 平均精度；
- 像素概率的校准性；
- 按编辑尺寸和生成强度分层的误差。

### 泛化协议

1. 未见生成器：
   - 在多个生成器上训练，在保留的一个生成器家族上测试。

2. 未见操作：
   - 在 inpainting 和 text-to-image 上训练，在整图 image-to-image 局部提示词编辑上测试。

3. 未见源相机/领域：
   - 留出相机数据集或摄影领域。

4. 后处理鲁棒性：
   - JPEG、resize、crop、screenshot、社交媒体重压缩。

5. 源图不可用推断：
   - 所有方法在测试时都只能接收最终图像。

### 需要重点报告的预期失败模式

- 混淆无源 text-to-image 和整图 image-to-image 再生成；
- 经重压缩或截图后，相机证据变弱；
- 检测器能定位语义改动，但漏掉全局重采样；
- 检测器标出全局生成器伪影，却漏掉真正的语义编辑；
- watermark/provenance 方法在下载图像中不可用或缺失。

如实报告这些失败会让论文更有说服力。

## 里程碑

### Phase 0：冻结旧方向

目标：除非用于 baseline，否则停止继续添加残差或 inverse-ISP 实验。

交付物：

- 一份简短说明，解释为什么 sRGB-to-RAW 重建不是中心路径；
- 把旧脚本标记为 legacy/diagnostic；
- 保留现有数据清单。

### Phase 1：文献与分类备忘录

目标：写一份 4 到 6 页、定位清晰的备忘录。

任务：

- 阅读 Huh self-consistency、EXIF-as-language、SDAIE、SDAIE-dagger、UniAIDet、NeXT-IMDL、LocateEdit-Bench、INP-X、DiffusionPrint、TGIF2、DiffSeg30k、BR-Gen；
- 制作对比表：输入、监督、输出、覆盖历史、缺失情形；
- 冻结术语：camera-descended、generator-resampled、semantic-intervention、source-conditioned。

退出标准：

- 我们能在两分钟内解释清楚：这不只是 Huh/SDAIE/定位问题的重命名。

### Phase 2：小规模受控 Benchmark

目标：在训练新模型之前，先构建一个标签正确的 pilot benchmark。

目标规模：

- 1,000 张真实源图像；
- 1,000 张 text-to-image；
- 1,000 张无语义编辑的整图 image-to-image；
- 1,000 张带局部语义编辑的整图 image-to-image；
- 1,000 张保留背景复制的局部 inpainting；
- 500 张合成/传统编辑；
- 另为其中一部分加入后处理变体。

退出标准：

- manifest 和标签完整；
- 诊断样例经过视觉核验；
- “语义局部/像素全局”和“语义局部/像素局部”两类情况被清楚区分。

### Phase 3：Baseline 压力测试

目标：证明现有方法到底混淆了什么。

任务：

- 在所有历史类型上运行二分类检测器；
- 运行定位方法，并将其预测分别与 `G(x)` 和 `S(x)` 对比；
- 如果实现可用，则评估 Huh/SDAIE 风格的相机证据方法；
- 生成混淆矩阵和失败案例面板。

退出标准：

- 新问题表述能够暴露出至少一个系统性盲点，而且证据清晰。

### Phase 4：第一个形成历史模型

目标：训练一个最简单、但能直接预测所声明潜变量的模型。

模型：

- 共享编码器；
- 历史分类头；
- `C(x)`、`G(x)`、`S(x)` 三个预测头；
- 不确定性输出先用校准评估，不要过度设计。

退出标准：

- 在“语义局部/像素全局”和“语义局部/像素局部”诊断案例上，性能优于 baseline；
- 对 held-out generator 的结果做诚实报告。

### Phase 5：扩展与论文级验证

目标：检验这个想法是否超越 pilot 规模后仍然成立。

任务：

- 加入更多生成器和编辑工具；
- 加入留出的真实领域；
- 加入更强的后处理；
- 在可能情况下与公开 benchmark 协议比较；
- 准备发布包：benchmark 元数据、脚本，以及在许可不允许图像重分发时的评测服务器。

退出标准：

- 在未见生成器和未见操作测试下，核心结论保持稳定；
- 论文叙事不依赖某一个检测器准确率数字。

## 依赖图

```mermaid
flowchart TD
    A["冻结旧的 RAW/inverse-ISP 方向"] --> B["文献与分类备忘录"]
    B --> C["定义潜变量与标签"]
    C --> D["Pilot benchmark 生成脚本"]
    D --> E["视觉与元数据 QA"]
    E --> F["Baseline 压力测试"]
    F --> G["失败分类与论文主张检查"]
    G --> H["第一个形成历史模型"]
    H --> I["留出生成器/操作评估"]
    I --> J["扩展 benchmark"]
    J --> K["论文实验与发布包"]

    C --> L["C/G/S 图的标注协议"]
    L --> D
    B --> M["已有工作对比表"]
    M --> G
```

## 近期立即要做的事

1. 写文献/分类备忘录。
2. 确定本地或服务器端实际可用的 pilot 生成器与编辑工具。
3. 在生成图像之前先搭建 benchmark manifest schema。
4. 每类历史先生成 50 个样本做视觉烟测。
5. 在训练任何新模型之前，先在烟测集上跑 baseline 检测器。

## 需要常备在手边的参考文献

- Huh et al., "Fighting Fake News: Image Splice Detection via Learned Self-Consistency": https://minyoungg.github.io/selfconsistency/
- Zheng et al., "EXIF as Language": https://openaccess.thecvf.com/content/CVPR2023/html/Zheng_EXIF_As_Language_Learning_Cross-Modal_Associations_Between_Images_and_Camera_Metadata_CVPR_2023_paper.html
- SDAIE, "Self-Supervised AI-Generated Image Detection: A Camera Metadata Perspective": https://arxiv.org/abs/2512.05651
- Bi-Level Optimization for Self-Supervised AI-Generated Face Detection: https://arxiv.org/abs/2507.22824
- UniAIDet: https://arxiv.org/abs/2510.23023
- NeXT-IMDL: https://arxiv.org/html/2512.23374v1
- LocateEdit-Bench: https://arxiv.org/html/2602.05577v1
- INP-X: https://arxiv.org/html/2602.00192
- DiffusionPrint: https://openaccess.thecvf.com/content/CVPR2026W/AIMS/papers/Giakoumoglou_DiffusionPrint_Learning_Generative_Fingerprints_for_Diffusion-Based_Inpainting_Localization_CVPRW_2026_paper.pdf
- DiffSeg30k: https://arxiv.org/html/2511.19111v1
- TGIF2: https://arxiv.org/html/2603.28613v1
- BR-Gen: https://arxiv.org/html/2504.11922v4
