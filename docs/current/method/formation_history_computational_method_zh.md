# 形成历史计算方法

日期：2026-07-09

> 九类形成历史的数据协议、各 part 的总体计划与外部泛化要求见
> `formation_history_parts_overall_plan_zh.md`。

本文档保存了形成历史推断的计算建模讨论。它应当足够清晰，以指导实现、训练和测试，同时保持研究想法在概念上的简洁性。

## 1. 问题

在推理阶段，仅给定一张最终 RGB 图像 `I`，推断这张图像是如何形成的。源图像、编辑提示词、mask、生成器和 seed 可能在数据集构建和训练期间可用，但在测试时需要隐藏。

该方法应区分那些通常会被普通 real-vs-AI 检测或编辑定位混为一谈的情况：

- 真实照片；
- 真实拼接：真实背景加上从另一张真实照片中粘贴的目标区域；
- 局部 AI 编辑：保留真实源背景，在某个 mask 内生成 AI 目标；
- 无语义编辑的整图 image-to-image 再生成；
- 带局部语义编辑的整图 image-to-image 再生成；
- 无源的文本/噪声到图像生成；
- 真实+AI 合成：真实背景中插入 AI 生成的物体或区域；
- AI+真实合成：AI 生成或 AI 再生成的背景中插入真实物体或区域；
- 多源合成：三个或更多真实/AI 来源被组合成一张图像。

核心原则是：

> 局部语义变化并不意味着局部像素溯源变化。

例如，一次局部提示词编辑可能会重生成整张图，而语义上只改变一个物体。反之，inpainting 可能保留真实背景像素，仅生成目标区域。

## 2. 潜变量

### 2.1 图像级历史

令：

```text
H in {
  real,
  real_splice,
  text_to_image,
  i2i_global,
  i2i_global_local_semantic,
  inpaint_pixel_local,
  real_background_ai_insert,
  ai_background_real_insert,
  multi_source_composite
}
```

不要把 `ambiguous` 当作普通监督历史类别。歧义是一种推断状态：当最终 RGB 证据无法唯一确定某个历史时，模型可以选择拒答，或把概率分配给一组彼此兼容的历史。

具体历史如下：

| History | 背景溯源 | 目标区域溯源 | 语义干预 | 可操作的预期证据 |
|---|---|---|---|---|
| `real` | 来源实例 `a1`，类型为 camera | 来源实例 `a1`，类型为 camera | 否 | 全局只有一个相机实例；`C` 高，`G` 低，`R_ij` 相同 |
| `real_splice` | 来源实例 `a1`，类型为 camera | 来源实例 `a2`，类型为 camera | 局部 | 两个或更多相机实例；`C` 全局高，`G` 低，拼接边界两侧 `R_ij` 不同 |
| `inpaint_pixel_local` | mask 外为来源实例 `a1`，类型为 camera | mask 内为来源实例 `a2`，类型为 generator | 局部 | mask 外为相机实例，mask 内为生成器实例；`S` 局部 |
| `i2i_global` | 全图为来源实例 `a1`，类型为 generator | 全图为来源实例 `a1`，类型为 generator | 无预期变化 | 全局只有一个生成器实例；`G` 高，`S` 低 |
| `i2i_global_local_semantic` | 来源实例 `a1`，类型为 generator | 来源实例 `a1`，类型为 generator | 局部 | 全局只有一个生成器实例；`G` 高，`S` 局部 |
| `text_to_image` | 来源实例 `a1`，类型为 generator | 来源实例 `a1`，类型为 generator | 不相对于源图定义 | 全局只有一个生成器实例，source-copy 标签缺失 |
| `real_background_ai_insert` | 来源实例 `a1`，类型为 camera | 来源实例 `a2`，类型为 generator | 局部 | 存在相机到生成器的来源边界 |
| `ai_background_real_insert` | 来源实例 `a1`，类型为 generator | 来源实例 `a2`，类型为 camera | 局部 | 存在生成器到相机的来源边界 |
| `multi_source_composite` | 至少两个来源实例 | 至少一个附加来源实例 | 局部或多处 | 来源图至少含三个连通分量，或存在重复的 camera/generator 转换 |

### 2.2 来源实例划分

对每张图像，假设存在一个未知且与图像相关的来源实例数量：

```text
K_I in {1, 2, ..., K_max}
```

对像素或 patch 位置 `i`，定义潜在来源实例分配：

```text
A_i in {1, 2, ..., K_I}
```

对每个来源实例 `k`，定义其来源类型：

```text
T_k in {
  camera,
  generator,
  physically_mixed_boundary,
  unknown
}
```

二元组 `(A_i, T_{A_i})` 即为该 patch 的溯源。

`K_I` 在概念上并不局限于 2。双源拼接只是最简单的例子。实现上，第一个模型可以设一个最大来源实例数，比如 `K_max = 4` 或 `K_max = 8`，但那只是工程上的上限，而不是科学假设。

`physically_mixed_boundary` 只应用于那些由 alpha matting、羽化、运动模糊、抗锯齿或跨组件边界压缩所产生的真实边界 patch。不要把它当成通用的不确定标签。

由此得到两个稠密图：

```text
C_i = Pr(T_{A_i} = camera)
G_i = Pr(T_{A_i} = generator)
```

### 2.3 语义干预

对像素或 patch 位置 `i`：

```text
S_i in {
  unchanged,
  semantically_changed,
  undefined,
  unknown
}
```

稠密语义干预图定义为：

```text
Smap_i = Pr(S_i = semantically_changed)
```

### 2.4 来源一致性

对 patch 对 `(i, j)`：

```text
R_ij in {
  same_source_instance,
  different_source_instance,
  unknown
}
```

这个关系是必要的，因为仅凭 `C/G/S` 无法区分：

```text
未编辑真实图像：
  C 处处高，G 处处低，S 低，R_ij 相同

真实拼接：
  C 处处高，G 处处低，S 局部，拼接边界两侧 R_ij 不一致
```

Huh 风格的 self-consistency 可以被视为主要聚焦于真实相机证据上的 `R_ij` 特例。我们的模型把这个关系嵌入到一个更广义的形成历史模型中，同时考虑 AI 重采样与语义干预。

## 3. 期望的模型性质

模型应满足以下性质。

1. 仅基于最终图像推断。  
   源图像和编辑元数据属于训练监督，而不是测试时输入。

2. 因子化但耦合的推断。  
   `H`、来源实例分配 `A_i`、实例类型 `T_k`、语义干预 `S_i` 和成对一致性 `R_ij` 是不同变量，但应被联合推断。

3. 保留高分辨率取证信息。  
   模型不应通过把整图压到 224 或 336 像素，破坏高频相机/生成器痕迹。

4. 语义与取证分离。  
   语义推理可以使用低通视图；取证推理应保留带通和高通证据。

5. 自回归潜推理。  
   推理应保留顺序计算结构，但不应依赖隐藏的文本链式思维。

6. 稠密输出。  
   模型必须输出图和关系证据，而不仅是图像级标签。

7. 经校准的歧义表达。  
   当仅凭最终 RGB 无法识别历史时，模型应通过后验概率和选择性预测表达不确定性。

8. 超越生成器身份的泛化。  
   目标是形成状态推断，而不是记忆某个生成器的伪影。

## 4. 提议的架构

工作名称：

```text
Frequency-Routed Autoregressive Formation Reasoner
```

简称：

```text
FRAF
```

该架构包含四个组成部分：

1. 低通语义 MLLM 流；
2. 高频取证流；
3. 自回归连续潜推理模块；
4. 稠密形成解码器。

### 4.1 多尺度频率路由

给定高分辨率图像 `I`，计算其多尺度分解：

```text
I -> {L_J, B_j^o}
```

其中：

- `L_J` 是粗尺度低通图像；
- `B_j^o` 是尺度 `j`、方向 `o` 上的带通或高通子带。

它可以由小波、Laplacian pyramid、steerable pyramid，或学习式可逆/下采样滤波器实现。第一版应优先采用标准小波或 Laplacian pyramid，以保证清晰性。

路由方式：

```text
L_J       -> MLLM 语义流
B_j^o     -> 取证编码器
空间对齐    -> 融合与稠密解码
```

动机：

```text
语义证据通常是低频的、物体级的
取证证据通常是高频的、局部的、脆弱的
```

这不是一个手工小波特征检测器。频率分解在这里只是一个计算上的路由先验。

### 4.2 MLLM 语义流

使用开源 MLLM，如 Qwen2.5-VL，作为语义流。

输入：

```text
低通或下采样图像 L_J
任务指令文本
```

输出：

```text
语义 token E_sem
```

MLLM 提供：

- 物体与场景理解；
- 合理的语义编辑候选区域；
- 语言条件下的任务表示；
- 可选的最终证据报告。

但不能单独信任 MLLM 去完成相机或生成器溯源，因为其视觉编码器可能会丢弃低层取证证据。

### 4.3 取证流

输入：

```text
带通/高通子带 {B_j^o}
可选的原生分辨率 RGB crop
```

输出：

```text
空间取证 token E_for
```

取证流应尽可能保留：

- 相机采集痕迹；
- demosaicing 或设备一致性证据；
- 生成器重采样痕迹；
- 压缩与缩放伪影；
- 局部来源不一致性。

可选架构：

- 用 CNN 或 ConvNeXt 风格 stem 捕捉局部纹理；
- 用轻量分层 transformer 建模长程取证一致性；
- 使用空间特征金字塔，以便在多分辨率上解码稠密图。

### 4.4 自回归连续潜推理

这是它区别于普通 slot attention 的最重要之处。

并行学习的 slots：

```text
z_1, ..., z_K 同时进行 attention
```

并不足够。它们适合做集合预测，但不能保留类似 chain-of-thought 推理的自回归结构。

因此应采用连续潜推理：

```text
z_1 -> z_2 -> ... -> z_T
```

其中每个潜状态都由之前的潜状态和图像证据因果地产生：

```text
h_t = Transformer(E_sem, E_for, instruction, z_<t)
z_t = projection(h_t)
```

`z_t` 是连续嵌入，而不是词 token，也不是隐藏的文本化推理过程。

因果 attention 约束：

```text
z_t 可以看到：
  E_sem, E_for, instruction, z_1...z_{t-1}

z_t 不可以看到：
  z_{t+1}...z_T
```

回答头则可以访问所有潜状态：

```text
H, A_i, T_k, S_i, R_ij = decoder(E_sem, E_for, z_1...z_T)
```

这种方式保留了顺序推理计算，同时避免隐藏文本。

相关灵感包括：

- pause-token computation；
- hidden computation with filler tokens；
- Quiet-STaR 风格内部推理学习；
- Coconut 风格连续思维链；
- 多模态 continuous-thought 变体。

但我们的用法不同：这些潜状态并非通过自由形式文本 rationale 监督，而是间接通过形成变量监督。

### 4.5 溯源引导的潜状态监督

潜推理状态不应完全无约束，但也不应通过文本 chain-of-thought 进行监督。

不要要求 `z_t` 解码一句自然语言，而是在选定潜步骤上附加轻量预测探针：

```text
z_t + spatial evidence tokens -> q_t(A_i), q_t(T_k), q_t(S_i), q_t(R_ij), q_t(H)
```

监督仍然来自可观测的形成变量：

```text
A_i : 来源实例划分
T_k : 每个实例的来源类型
S_i : 语义干预
R_ij : 来源实例一致性
H   : 图像级历史
```

这样潜轨迹就有了计算语义：

```text
z_1...z_T 应逐步细化溯源与形成证据，
而不是产出隐藏的自然语言推理。
```

一个可行的实现可以采用中间头：

| 潜步骤 | 优先监督信号 | 目的 |
|---|---|---|
| 早期 `z_t` | 粗粒度 `S_i` 和候选来源边界 | 定位语义与结构区域 |
| 中期 `z_t` | `R_ij` 和来源实例划分 `A_i` | 将 patch 聚类为来源实例 |
| 后期 `z_t` | 实例类型 `T_k` 和全局历史 `H` | 分类来源并推断形成历史 |

这些角色只是训练先验，而不是硬性的架构定律。消融应比较：

```text
无中间潜监督
仅最终输出监督
溯源引导的中间监督
文本 CoT 监督
```

核心目标仍然是形成变量上的似然。中间监督应复用同一组变量，而不是引入无关的辅助任务。

对于来源实例划分监督，不要对任意实例 ID 直接做普通 CE。应采用训练目标中描述的 pairwise consistency、Hungarian 匹配后的 mask，或对比式来源实例嵌入。

### 4.6 稠密形成解码器

解码器预测：

```text
q(H | I)
q(A_i | I)
q(T_k | I)
q(S_i | I)
q(R_ij | I)
```

更利于实现的输出形式：

1. 图像级历史后验：

```text
H_head(z_1...z_T, pooled E_sem, pooled E_for)
```

2. 来源实例划分与类型图：

```text
A_head(E_for, E_sem, z_1...z_T) -> A_i
T_head(instance tokens, E_for, E_sem, z_1...z_T) -> T_k
```

3. 稠密语义干预图：

```text
S_head(E_sem, E_for, z_1...z_T) -> S_i
```

4. 来源一致性关系：

```text
R_head(pair tokens or sampled patch pairs) -> R_ij
```

出于效率考虑，不应在全分辨率上对所有 patch 对计算 `R_ij`。应采用采样 patch 对、区域 proposal、低秩关系头或稀疏图邻域。

## 5. 与 Qwen 类 MLLM 的集成

Qwen 风格 MLLM 已经会把视觉嵌入插入 LLM 序列。这里有三种可选集成层级。

### 5.1 冻结语义 Qwen

把 Qwen 当作冻结的语义特征提取器：

```text
L_J + instruction -> Qwen hidden states -> E_sem
```

训练部分包括：

- 取证流；
- 连续潜推理模块；
- 稠密形成解码器。

优点：

- 最容易、最省成本；
- 不会破坏 Qwen 的语言能力；
- 语义流和取证流分工清晰。

缺点：

- Qwen 无法适配取证语义；
- 如果任务语言很关键，能力可能不够强。

### 5.2 Adapter-Tuned Qwen

保留大部分 Qwen 权重冻结，只训练 LoRA/adapters：

```text
Qwen adapters + 取证流 + 潜推理 + 解码器
```

优点：

- 可以适配任务语义；
- 中等 GPU 条件下可行；
- 仍能保留预训练语言知识。

缺点：

- 可能对数据集特定推理模板过拟合。

### 5.3 Fully Coupled MLLM

把连续潜思维嵌入直接插入 Qwen 序列，并对多模态模型整体微调。

优点：

- 最接近在 MLLM 内部实现潜在自回归推理；
- 可能取得最高性能。

缺点：

- 成本高；
- 更难解释；
- 更容易让潜状态沦为语言流形上的捷径，而不是对取证证据的真正整合。

推荐的第一版实现：

```text
先做 5.1 冻结语义 Qwen，再做 5.2 adapter-tuned Qwen
```

不要从 5.3 起步。

## 6. 文本推理与潜推理

文本 chain-of-thought 可能会提升性能。即便从概念上不够理想，也必须把它作为一个消融分支来测试。

关键消融集：

| Variant | 机制 | 目的 |
|---|---|---|
| 无推理 | 直接从融合后的语义/取证 token 输出各个头 | baseline |
| Text CoT | 在回答前生成文本推理 | 测试语言推理带来的性能增益 |
| 并行潜 slots | 无因果链的学习式 slots | 测试 memory tokens 是否已经足够 |
| 连续潜 CoT | 自回归连续状态 `z_1 -> ... -> z_T` | 测试顺序的非文本推理 |
| Hybrid report | 连续潜 CoT 加上由结构化输出生成的受约束文本报告 | 最终面向用户的系统 |

重要的是：文本 CoT 应根据性能和泛化能力来评估，而不只是根据概念上的“正确性”来评判。

公开解释应从结构化输出生成：

```text
H posterior
C/G/S 图
R_ij 来源一致性证据
confidence/calibration
```

模型不应声称“看到了某个可见伪影”，如果它的决策实际上是基于人眼不可见的取证证据。

## 7. 数据集要求

数据集必须是高分辨率并带形成标签的。

### 7.1 原生分辨率

尽可能包含：

```text
1K, 2K, 4K
```

对每张图像保留：

- 原生分辨率最终图像；
- 标准化低分辨率 MLLM 视图；
- 若预计算则保留 wavelet 或 pyramid 子带；
- 后处理变体。

高分辨率本身不是创新点。真正的创新点在于：评估高分辨率取证证据对于形成状态推断是否必要。

### 7.2 形成历史

必须覆盖的历史：

```text
real
real_splice
text_to_image
i2i_global
i2i_global_local_semantic
inpaint_pixel_local
real_background_ai_insert
ai_background_real_insert
multi_source_composite
```

`multi_source_composite` 只能用于真实多组件构造，而不是作为“难样本”的兜底类。每个组件都必须有已知来源类型和 mask。

### 7.3 标签

对每个样本保存：

- 最终图像；
- 源图像（若适用），但测试时隐藏；
- 编辑 mask（若适用）；
- source-copy mask；
- semantic-intervention mask；
- generator-resampled mask；
- camera-descendant mask；
- 对采样 patch 对的 source-consistency 标签；
- 合成图像中的组件 mask 和组件来源类型；
- 当构造被故意设计成最终 RGB 不可区分时，对应的兼容历史集合；
- 全局历史标签；
- 生成器/工具/版本；
- 提示词或编辑指令；
- 后处理历史；
- label-observation masks。

label-observation masks 非常关键：

```text
未知标签必须从 loss 中 mask 掉，
而不是被转成负标签或 0.5 伪标签。
```

## 8. 训练目标

核心损失应为对可观测潜变量的带 mask 负对数似然：

```text
L =
  lambda_H * CE(H*, q(H | I))
  + lambda_A * L_partition(A*, q(A | I))
  + lambda_T * sum_k mT_k CE(T_k*, q(T_k | I))
  + lambda_S * sum_i mS_i CE(S_i*, q(S_i | I))
  + lambda_R * sum_(i,j) mR_ij CE(R_ij*, q(R_ij | I))
```

其中 `m` 表示该标签是否可观测。

`A_i` 是来源实例分配，因此其数字标签在排列意义下是任意的。可采用以下实现方案之一：

1. 成对监督：

```text
L_partition = sum_(i,j) CE(1[A_i* = A_j*], q(R_ij | I))
```

这是最简单的方式，并且天然对应 source-consistency 评估。

2. 带匹配的集合预测：

```text
预测 K_max 个实例 mask
用 Hungarian matching 将预测 mask 与真实来源组件匹配
匹配后再应用 mask CE/Dice
```

3. 对比式实例嵌入：

```text
学习 patch embedding e_i
把来自同一来源实例的 patch 拉近
把来自不同来源实例的 patch 拉远
并对每个被发现的实例类型 T_k 进行分类
```

第一版实现应从成对监督加可选的匹配实例 mask 开始。不要假装来源实例 ID 是固定语义类别。

对软性的 physical mixing 标签：

```text
只有在构造过程提供了混合比例时，才使用 soft CE 或 KL
```

对于不可区分或被刻意设计为欠定的问题：

```text
L_amb =
  -log sum_{h in compatible(H*)} q(h | I)
```

这样可以避免在最终 RGB 无法识别时，强迫模型做任意区分。

兼容集合示例：

```text
{text_to_image, i2i_global}
  当无源生成和有源条件再生成被故意匹配，
  且最终图中看不到 source-copy 证据时。

{i2i_global, i2i_global_local_semantic}
  当名义上的局部编辑在视觉或语义上都不可观察时。

{real_background_ai_insert, inpaint_pixel_local}
  当两个标签在构造上描述的是同一情况；若 AI 目标
  是在真实背景上通过 inpainting/editing 工具生成，则优先用 inpaint_pixel_local。
```

评估时同时报告：

```text
strict accuracy: top-1 历史必须命中构造标签
compatible accuracy: top 预测只要命中兼容集合任一成员即可
selective risk: 当后验质量分散在兼容历史间时允许拒答
```

默认不要额外训练不确定性图。

不确定性来自：

- `q(H | I)` 的熵；
- `A_i`、`T_k` 和 `S_i` 图的熵；
- 来源一致性的不确定性；
- 校准曲线；
- 固定 coverage 下的 selective risk。

## 9. 训练日程

### Stage 1：组件预训练

在不适配 MLLM 的前提下，训练取证流和稠密解码器。

输入：

- 高频/带通取证证据；
- 来自冻结 Qwen 或冻结 ViT 的低分辨率语义 token。

目标：

- 来源实例划分 `A_i`、实例类型 `T_k`、语义干预 `S_i`、来源一致性 `R_ij` 和全局历史 `H`。

目标是：

- 验证形成变量是否在没有文本推理的情况下也可学习。

### Stage 2：加入连续潜推理

插入自回归连续潜状态：

```text
z_1 -> ... -> z_T
```

训练相同的最终输出。可选地加入溯源引导中间探针：

```text
z_t -> q_t(A_i), q_t(T_k), q_t(S_i), q_t(R_ij), q_t(H)
```

这些探针应复用和最终头相同的真实形成变量，以及相同的 label-observation masks。

消融内容：

- 潜步骤数 `T`；
- 仅最终输出监督 vs 溯源引导中间监督；
- 哪些潜步骤接收哪些溯源探针；
- 因果 vs 非因果的潜 masking。

目标是：

- 判断顺序潜计算是否能改善关系型案例与兼容集合决策。

### Stage 3：MLLM Adapter Tuning

训练 MLLM 语义流中的 LoRA/adapters。

目标是：

- 在保留取证 grounding 的前提下，提升语义干预推断和历史分类能力。

### Stage 4：文本推理消融

训练或 prompt 一个 text-CoT 版本：

```text
image -> generated textual reasoning -> answer
```

并与下述方式比较：

```text
continuous latent CoT -> structured outputs
```

目标是：

- 测量其性能提升、泛化、校准以及失败模式。

### Stage 5：受约束的证据报告

从结构化输出生成公开解释，而不是从隐藏的自由形式 CoT 生成。

示例报告：

```text
历史后验更支持“整图 image-to-image 再生成并带有局部语义编辑”。
语义干预证据呈局部。
生成器重采样证据呈全局。
相机后裔证据在全图范围内较弱。
这种模式与“保留摄影背景的局部 inpainting”不一致。
```

## 10. 测试协议

### 10.1 主要指标

图像级：

- `H` 的 accuracy 和 macro-F1；
- 每个历史类别的 AUROC/AUPRC；
- 无源生成与整图 i2i 再生成之间的混淆矩阵；
- 校准误差；
- 固定 coverage 下的 selective risk。

稠密图：

- `C`、`G` 和 `S` 的 IoU/F1；
- 平均精度；
- 边界容忍 F1；
- 稠密概率的校准性。

关系：

- `R_ij` 的 pairwise accuracy/AUROC；
- 来源边界检测性能；
- 不同距离和区域类型下的关系一致性。

### 10.2 高分辨率诊断测试

在同一批图像上分别测试：

```text
原生高分辨率
仅 MLLM 低分辨率视图
仅低通
仅高通
仅局部 crop/zoom
频率路由的完整模型
```

需要回答的问题：

- 仅低分辨率 MLLM 输入是否会漏掉生成器重采样证据？
- 高频路由是否能恢复 `G_i` 和 `R_ij`？
- crop/zoom 是否只帮助局部可见伪影，还是也有助于全局形成状态？
- 原生分辨率证据是否能提升整图 i2i 与局部 inpainting 的区分能力？

### 10.3 泛化测试

留出：

- 生成器家族；
- 编辑工具；
- 真实相机/源数据集；
- 语义类别；
- 图像分辨率；
- 后处理类型。

最关键的留出操作是：

```text
在局部 inpainting 和 text-to-image 上训练，
在整图 image-to-image 局部语义编辑上测试
```

这直接检验中心论点。

### 10.4 文本推理压力测试

对 textual-CoT 变体：

- 测量有无文本推理时的性能；
- 当预测错误时，评估 rationale 是否仍看起来“合理”；
- 扰动或删除 rationale，观察决策是否改变；
- 比较分布内与 held-out generator 上的性能；
- 报告那些“文本 CoT 提升准确率但恶化校准或忠实性”的案例。

## 11. 最小首轮实验

在扩展之前，先构建一个小型受控 benchmark：

```text
500 real
500 real_splice
500 text_to_image
500 i2i_global
500 i2i_global_local_semantic
500 inpaint_pixel_local
```

尽可能使用高分辨率图像。

运行以下模型变体：

1. 低分辨率 Qwen/MLLM 分类器；
2. 仅取证流；
3. 语义+取证的直接输出头；
4. 语义+取证+并行潜 slots；
5. 语义+取证+自回归连续潜推理；
6. text-CoT MLLM baseline；
7. hybrid constrained report model。

成功标准：

```text
自回归潜形成推理应在
语义局部 / 溯源全局案例上带来提升，
且不依赖自由形式文本 rationale。
```

## 12. 与已有工作的关系

该方法应与以下工作进行定位比较：

- Huh 等人的 self-consistency：可视为 `R_ij` 的特例；
- EXIF-as-language 和 SDAIE：它们使用的是相机元数据证据，而不是完整形成状态推断；
- ForgeryGPT / ForgerySleuth / FakeShield / SIDA：MLLM 伪造检测、定位和解释；
- FakeReasoning、AIGI-Holmes、REVEAL：基于推理的取证 MLLM；
- Locate-Then-Examine 及高分辨率 MLLM 方法：通过 crop/zoom 对高分辨率图像做推理；
- RealHD、UniAIDet、NeXT-IMDL：现代高质量/高分辨率或广覆盖 AI 编辑 benchmark。

我们的目标差异在于：

```text
不只是高分辨率输入，
不只是文本式取证推理，
不只是编辑定位，
而是对形成变量 H、A_i、T_k、S_i 和 R_ij
进行高分辨率、频率路由、自回归潜推理。
```

## 13. 开放风险

1. 可识别性。  
   某些历史可能仅凭最终 RGB 根本无法区分。应使用 compatible-label likelihood 和 selective prediction。

2. 文本 CoT 可能优于潜 CoT。  
   把它当作经验性消融来处理。如果 text CoT 更强，应分析它到底是在真正泛化，还是在利用数据集先验。

3. 高频证据可能在后处理中很脆弱。  
   必须显式评估 JPEG、resize、screenshot 和社交媒体压缩。

4. Qwen 语义 token 可能压制取证流。  
   通过 stream dropout、证据专用头和消融来检查其依赖性。

5. 成对关系预测可能代价太高。  
   第一版应优先使用采样 patch 对或稀疏图关系。

6. 数据集构建可能泄露生成器/工具线索。  
   应留出工具、提示词、分辨率和后处理流程。

## 14. 工作性主张

中心计算主张是：

> 形成历史推断同时需要语义推理和人眼不可见的取证证据。一个带频率路由的 MLLM，如果加入自回归连续潜推理，就能够保留高分辨率取证痕迹，在不依赖隐藏文本 chain-of-thought 的前提下进行顺序推理，并输出结构化形成变量，而不是只给出一个二元真实性标签。
