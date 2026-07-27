# Formation History 项目完整教程与当前进展

日期：2026-07-24  
文档定位：从零理解项目的统一入口  
当前阶段：研究与数据协议已基本成形；统一 schema 已建立；严格六类数据、baseline 与模型实现尚未开始

---

## 0. 这份文档解决什么问题

这个项目已经积累了研究计划、计算方法、九类数据计划、数据审计、模型规范、迁移记录和若干代码目录。每份文件各自解决一个问题，但第一次接触时容易出现三个困难：

1. 不清楚项目究竟是在做普通 AIGC 检测、图像篡改定位，还是完整 provenance chain。
2. 不清楚九类标签、`S/G/C/B` 稠密图和更宽泛的 `A/T/R` 来源变量之间是什么关系。
3. 容易把“代码跑通”“图像已经生成”“样本通过严格验收”“论文命题已经得到验证”混成同一种完成状态。

本文件把整个项目重新串成一条主线，依次回答：

- 为什么要做 Formation History；
- 它相对普通 real-vs-AI 检测增加了什么；
- 模型在训练和测试时分别能看到什么；
- 九类历史如何定义；
- `S/G/C/B` 与 `A/T/R` 分别表示什么、如何关联；
- 当前 FA-Qwen-LR 模型准备如何实现；
- 数据为什么必须保存 source graph、mask、hash 和 replay；
- 目前哪些工作确实完成，哪些只完成了一部分；
- 下一阶段应该按什么顺序推进。

如果只记住一句话，请记住：

> Formation History 不是判断“一张图像是不是 AI”，而是只根据最终 RGB 图像，估计它经历了哪一种形成机制，并分别定位语义变化、生成器重采样、相机证据和来源/编辑边界。

![Formation History 的 S/G/C/B 概念分层](../implementation_evidence/assets/formation_history_tutorial/image2_v2/variable_system_image2_v2_labeled_4k.png)

*图 0-0：由 `gpt-image-2` 生成的 4K Formation History 概念插图，技术标签由 TeX 单独排版。该图只帮助理解 `H`、`S/G/C/B` 与 `A/T/R` 的分工，不是数据样本、dense-label 真值或 benchmark 证据。*

### 0.1 先统一符号：`H`、`S/G/C/B` 和 `A/T/R` 到底是什么

这组符号分成三个层次，不能混着理解：

| 层次 | 变量 | 它回答的问题 | 当前 FA-Qwen-LR MVP 是否直接预测 |
|---|---|---|---:|
| 图像级 | `H` | 整张图最符合哪一种形成历史？ | 是 |
| 像素级稠密监督 | `S/G/C/B` | 每个位置发生了什么、保留了什么证据、边界在哪里？ | 是 |
| 来源实例级扩展 | `A/T/R` | 图中有几个可见来源、每个来源是什么类型、两个位置是否同源？ | 否，属于后续扩展 |

这里的“位置”可以是最终图像中的像素 `x`，也可以是模型特征网格中的 patch `i`。数据标签首先在 canonical `896 x 896` 像素坐标中构造，再映射到各个模型输出尺度。

![Formation History 的 H、S/G/C/B 与 A/T/R 三层变量系统](../implementation_evidence/assets/formation_history_tutorial/image2_v2/variable_system_image2_v2_labeled_4k.png)

*图 0-1：Formation History 的三层变量系统。背景由 `gpt-image-2` 生成，标签由 TeX 排版；source graph 只参与数据构造、监督与审计，不进入测试输入。*

#### 0.1.1 `H`：整张图像的形成历史

`H` 是一个图像级离散变量：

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

模型实际输出的是九类后验 $q(H\mid I)$，不是只输出一个没有置信度的 hard label。`H` 是对整张图形成机制的摘要；它不能替代下面的局部变量。

#### 0.1.2 `S`：Semantic intervention，语义干预图

严格定义：

$$
S(x)=1.
$$

表示最终位置 `x` 所描绘的语义内容，相对一个**被明确追踪的比较源状态**，在受控形成过程中被有意改变。增加、删除或替换物体，改变属性、身份、文字或背景，都可以产生 `S=1`。

`S` 不表示：

- RGB 数值是否改变；
- 该像素是否经过生成器；
- 任意自然图像边缘；
- 模型“觉得这里看起来可疑”。

例如，全图 I2I 会让几乎所有 RGB 数值变化，但若指令只把“白杯子”改成“蓝花瓶”，则通常是全图 `G=1`、杯子/花瓶区域 `S=1`。反过来，两个真实来源的拼接可以使插入物体区域 `S=1`，但全图仍然 `G=0`。

最重要的状态规则是：source-free T2I 没有被追踪的比较源，因此它的 `S` 是 `undefined`，不是全零。全零意味着“这个问题有定义，并且我们观察到没有语义改变”；`undefined` 意味着“相对源的语义改变这个问题根本无法提出”。

#### 0.1.3 `G`：Generator resampling，生成器采样/重采样图

严格定义：

$$
G(x)=1.
$$

表示最终位置 `x` 的**可见贡献**，在受控形成过程中最后由已登记的生成模型采样或重采样，并且之后没有被非生成来源的可见内容替换。

因此：

- T2I 和强全图 I2I：通常全图 `G=1`；
- local inpainting：编辑支持区内 `G=1`；
- 独立 AI 前景被确定性粘贴到真实背景：前景继续继承 `G=1`，背景不会因此变成 `G=1`；
- JPEG、resize、crop、sharpen 或颜色调整不会凭空创建 `G=1`。

`G` 是过程标签，不是“肉眼看起来像 AI”的分数，也不等于“谱系里曾经出现过生成器”。如果一个 AI 背景区域后来被真实前景完全覆盖，最终该位置继承真实前景的标签，而不是继续因为祖先中有 AI 就标 `G=1`。

#### 0.1.4 `C`：Camera-evidence retention，相机采集证据保留图

严格定义：

$$
C(x)=1.
$$

表示按照当前受控 recipe 和标签 policy，最终位置 `x` 的可见贡献**预期仍保留可用的相机采集证据**。

`C` 特别容易被误读，所以要明确：

```text
C 是 evidence retention，不是 camera ancestry。
```

例如：

```text
相机照片 -> 强全图 I2I -> 最终图
```

最终图当然有相机祖先，但生成器已经重采样全图；当前 MVP policy 将其标为全图 `C=0, G=1`。local inpainting 则通常是 mask 外 `C=1`、mask 内 `C=0, G=1`。

`C` 比因果 edit mask 更依赖过程假设。对于弱 I2I、屏幕翻拍、打印再拍、扫描和强后处理，如果当前协议无法可靠断言证据是否保留，应标成 `unknown` 或从对应 loss 中屏蔽，而不是硬造 0/1 标签。

#### 0.1.5 `B`：Boundary，受控来源/编辑边界图

严格定义：

$$
B(x)=1.
$$

表示 `x` 位于受控局部编辑支持区或不同可见来源实例之间的固定宽度过渡带。

它不是 Canny edge，不是所有物体轮廓，也不是 generic tampering mask。一个未编辑真实物体即使轮廓很清楚，也不应因此得到 `B=1`。

对局部 causal mask `M`，MVP 在 canonical `896 x 896` 坐标中使用：

$$
B=\operatorname{Dilate}(M,3)-\operatorname{Erode}(M,3).
$$

对多来源合成，则从相邻位置的 `source_region_id` 不同之处导出边界，再扩张到相同宽度。alpha 羽化区域仍由 `B` 覆盖；其中无法可靠二值判定 `C/G` 的 mixed pixels 另外进入 `uncertain_region` 并从 `C/G` loss 中屏蔽。

#### 0.1.6 `S/G/C/B` 不是四选一

四张图使用独立的二值/概率头，而不是一个四类 softmax，因为它们表达的是不同命题：

- 一个像素可以同时是 `S=1` 和 `G=1`：生成器在这里完成了有意语义修改；
- 一个真实拼接区域可以是 `S=1, C=1, G=0`：语义上插入了内容，但来源仍是相机；
- 边界位置可以同时属于 `B=1` 和 `S=1`；
- 在干净、硬边界的受控样本里 `C/G` 经常近似互补，但在 alpha 混合、未知数字来源、recapture 或弱重采样下不能强制 `C+G=1`；
- `S=0`、`S=undefined` 和 `S=unknown` 是三种完全不同的监督状态。

![四种形成过程下彼此独立的 S/G/C/B 标签](../implementation_evidence/assets/formation_history_tutorial/image2_v2/sgcb_four_cases_image2_v3_labeled_4k.png)

*图 0-2：同一个可见对象，在未编辑真实图、真实拼接、局部 AI inpaint 和强全图 I2I 中对应完全不同的 `S/G/C/B` 组合；4×4 mask 模式按协议生成，技术行标签由 TeX 排版。*

#### 0.1.7 `A`：Source-instance assignment，来源实例分配

假设最终图中有 `K_I` 个可见来源实例。对像素或 patch `i`：

$$
K_I\in\{1,2,\ldots,K_{\max}\},
\qquad
A_i\in\{1,2,\ldots,K_I\}.
$$

`A_i=k` 表示位置 `i` 的最终可见贡献被分配给第 `k` 个来源实例。这里的实例是“最终图中仍有可见贡献的独立来源分支”，不是 source DAG 中每一个历史操作节点。

例如真实背景上粘贴一个独立生成前景时，背景可记为实例 1、前景可记为实例 2。全图 I2I 的最终 raster 通常只有一个可见 generator 输出实例；输入相机图仍保存在祖先 DAG 中，但不再作为第二个最终可见实例。

数字 `1`、`2` 本身没有固定语义。交换两个实例 ID 后，来源划分仍然完全相同。因此不能把 `A_i` 当作普通的、带固定类别含义的 semantic segmentation 标签；训练时应使用 pairwise supervision、Hungarian matching 后的实例 mask，或 permutation-invariant embedding。

#### 0.1.8 `T_k^{src}`：Source-instance type，来源实例类型

对每个来源实例 `k` 定义：

$$
T_k^{\mathrm{src}}\in
\left\{
\mathrm{camera},
\mathrm{generator},
\mathrm{physically\_mixed\_boundary},
\mathrm{unknown}
\right\}.
$$

`T_k^{src}` 回答“第 `k` 个来源实例是什么类型”，而 `T_{A_i}^{src}` 给出位置 `i` 所属实例的类型。

其中 `physically_mixed_boundary` 只用于 alpha matting、羽化、抗锯齿或模糊造成的真实物理混合边界；它不是一个可以随意吸收困难样本的兜底类别，也不是新的独立谱系根。若未来纳入普通非 AI 数字图形或渲染资产，需要显式增加 `non_ai_digital` 等类型并升级 policy，不能默默塞进 `camera` 或 `unknown`。

本文把来源类型写成 `T_k^{src}`，是为了避免与模型的 latent reasoning 步数混淆；后者统一记为 `N_reason`。

#### 0.1.9 `R_ij`：Source-instance relation，位置对的同源关系

当前最小定义是：

$$
R_{ij}\in
\left\{
\mathrm{same\_source\_instance},
\mathrm{different\_source\_instance},
\mathrm{unknown}
\right\}.
$$

在真值完全可观测时：

$$
R_{ij}=
\begin{cases}
\mathrm{same\_source\_instance}, & A_i=A_j,\\
\mathrm{different\_source\_instance}, & A_i\ne A_j.
\end{cases}
$$

`R_ij` 的价值是识别“类型相同、实例不同”。未编辑真实图和两张真实照片的拼接都可能全图 `C=1, G=0`；但是前者任意两个位置通常同属一个 camera 实例，后者跨拼接区域的位置属于两个不同 camera 实例。只看 `C/G` 无法表达这个差别，`A/R` 可以。

给定一致的全部 `R_ij`，原则上可以把 patch 聚类并恢复 `A`，但只能恢复到实例 ID 的任意置换；给定 `A` 又可以直接导出 `R`。工程上没有必要计算所有全分辨率位置对，通常采用采样 patch pair、稀疏邻域图或低秩关系头。

未来完整 provenance graph 可以把 `R` 扩展为 `derived_from`、`composited_with`、`before/after` 等事件关系；除非明确写成扩展版关系，本项目当前提到 `R_ij` 时默认只指上面的同源/异源关系。

![A/T/R 来源实例划分、来源类型与同源关系](../implementation_evidence/assets/formation_history_tutorial/image2_v2/atr_source_partition_image2_v2_labeled_4k.png)

*图 0-3：由 `gpt-image-2` 生成并经 TeX 标签叠加的来源实例图；`A` 给出 partition，$T_{A_i}^{\mathrm{src}}$ 给出位置所属实例的类型，$R_{ij}=\mathbf{1}[A_i=A_j]$ 给出不依赖实例编号排列的同源监督。*

#### 0.1.10 两组变量之间的关系，以及当前做到哪一步

最简关系可以写成：

```text
A_i              -> 位置 i 属于哪个可见来源实例
T_{A_i}^{src}    -> 该来源实例的类型
R_ij             -> i 与 j 是否属于同一个来源实例

S_i              -> 位置 i 是否发生有意语义改变
G_i              -> 位置 i 的可见贡献是否由生成器采样/重采样
C_i              -> 位置 i 是否保留相机采集证据
B_i              -> 位置 i 是否位于受控编辑/来源过渡带

H                -> 对整张图形成机制的全局归纳
```

`A/T/R` 偏向“谁和谁来自同一个来源”；`S/G/C/B` 偏向“这个位置经历了什么、保留了什么”。两组变量相关，但不能互相替代。特别是：

- `T_k^{src}=camera` 描述来源实例类型，`C_i=1` 描述最终证据保留；二者在干净相机 root 上一致，但经过重采样或 recapture 后不能简单画等号；
- `T_k^{src}=generator` 与 `G_i=1` 在受控生成分支上通常一致，但 `G` 的传播仍以最终可见贡献和 event policy 为准；
- `S` 与来源类型正交：真实来源也能被有意插入或替换，因此可以出现 `S=1, G=0`；
- `B` 可以从 `A` 的空间不连续处导出，也可以来自单一 source 内的 local causal edit 边界。

四个典型例子把这些区别串起来：

| 形成过程 | `S/G/C/B` | `A/T/R` |
|---|---|---|
| 未编辑真实图 | `S=0, G=0, C=1, B=0` | 一个 camera 实例；任意可见位置同源 |
| 两张真实图拼接 | 插入区 `S=1`，全图 `G=0, C=1`，接缝 `B=1` | 两个 camera 实例；跨区域 `R=different` |
| 相机图局部 inpaint | 接受的语义区 `S=1`，mask 内 `G=1`，mask 外 `C=1`，mask 边缘 `B=1` | mask 外 camera 实例、mask 内 generator 实例；跨 mask `R=different` |
| 强全图 I2I 且无语义改变 | `S=0, G=1, C=0, B=0` | 一个最终可见 generator 实例；输入相机只保留在祖先 DAG |

当前实现边界也必须说清：FA-Qwen-LR MVP 的计划输出是 `H + S/G/C/B`；`A/T/R` 目前是更完整方法中的扩展目标，不是已经实现的模型 head。数据 schema 已允许在可控多来源样本中保存 `source_region_id`（相当于 `A` 的真值载体）和 source graph，并可由此派生实例类型与 `R`，目的是保证当前监督可信并为后续模型升级留路，而不是把这些 metadata 作为测试输入。

---

## 1. 项目要解决的科学问题

### 1.1 普通 real-vs-AI 二分类为什么不够

二分类通常把图像归成：

```text
real
AI-generated
```

但现实中的图像形成过程远不止两种。例如：

- 一张相机照片完全没有编辑；
- 两张真实照片被拼接；
- 相机照片只在一个 mask 内被 AI inpaint；
- 相机照片被整张送入 image-to-image 模型重新采样；
- 整张图被重新采样，但只有一个物体在语义上发生改变；
- AI 生成的物体被粘贴到真实背景；
- 真实物体被粘贴到 AI 背景；
- 三个或更多独立来源被合并。

这些情况在普通二分类中可能都被压成“AI”或“edited”。这样做会丢失最重要的形成机制差异。

### 1.2 普通篡改定位为什么也不够

篡改定位通常回答：

```text
哪里被编辑了？
```

但“语义上哪里发生变化”和“哪些像素被生成器重新采样”不是同一个问题。

考虑同一个编辑目标：把桌上的白色杯子改成蓝色花瓶。

方案 A：全图 I2I + 局部语义指令

```text
整张图被扩散模型重新采样
只有杯子区域在语义上发生改变
```

因此：

```text
G = 全图 1
S = 杯子/花瓶区域 1
```

方案 B：局部 inpainting

```text
只在杯子 mask 内生成花瓶
mask 外像素直接保留原图
```

因此：

```text
G = mask 内 1
S = mask 内的语义变化区域 1
C = mask 外 1
```

两张最终图在视觉上可能非常相似，但形成历史不同。项目的中心问题正是：模型能否学习这种差异。

### 1.3 项目的推理边界

训练和数据构造阶段可以使用：

- 原始源图；
- prompt 和 negative prompt；
- mask；
- seed；
- 模型和版本；
- strength、scheduler、步数等生成参数；
- alpha、transform、z-order；
- source graph；
- 文件哈希和重放记录。

测试阶段只能使用：

```text
一张最终 RGB 图像
```

不能把 sidecar、EXIF、文件名、模型 ID、prompt 或 source graph 输入模型。构造期 metadata 的作用是产生可信监督和审计证据，而不是在推理时帮助模型作弊。

---

## 2. Formation History 与完整 Provenance Chain 的关系

这两个概念相邻，但当前项目必须明确区分。

### 2.1 更宽泛的 provenance chain 目标

完整 provenance chain 希望恢复：

- 最初的数字创建/采集事件；
- 中间的编辑和载体转换；
- 事件是否发生；
- 事件顺序；
- 多来源分支和合并；
- 最后一次截图、相机翻拍或扫描；
- 不确定的部分图结构。

它更接近：

```text
最终图像 -> 一个带事件节点、来源节点和偏序关系的 provenance graph
```

### 2.2 当前 Formation History MVP 的目标

当前 FA-Qwen-LR v0.2 明确收窄为：

```text
最终 RGB
  -> 九类形成历史后验 H
  -> 语义干预图 S
  -> 生成器重采样图 G
  -> 相机证据图 C
  -> 来源/编辑边界图 B
```

当前第一版不直接预测：

- 任意原子事件集合；
- 任意事件顺序；
- 完整 source DAG；
- 来源实例分配 `A_i`；
- 来源实例类型 `T_k^{src}`；
- 所有 patch pair 的关系 `R_ij`；
- 完整训练式 abstention head。

因此，当前论文或实验描述应该是：

> 基于最终 RGB 的多模态形成历史分类与稠密 AI 干预定位模型。

不应该提前声称：

> 已经实现完整 provenance-chain reconstruction。

### 2.3 为什么数据仍然要保存完整 source graph

虽然第一版模型不预测完整 DAG，数据构造仍然必须保存 DAG，因为它用于：

1. 确定最终图像真正来自哪些来源；
2. 自动导出 `G/C/S/B`；
3. 防止不同来源后代跨 split；
4. 验证 composite 是否真的来自多个独立 source；
5. 验证输出能否重放；
6. 为未来增加 `A/T/R` 和事件头保留升级路径。

关键边界是：

```text
source graph 是训练真值和审计证据
source graph 不是测试输入
```

---

## 3. 项目的九类形成历史

当前全局历史标签记为 `H`，共九类。

| Part | History label | 核心形成机制 | 主要 dense pattern |
|---:|---|---|---|
| 1 | `real` | 单一相机来源，无受控 AI/拼接事件 | `C=1, G=0, S=0, B=0` |
| 2 | `real_splice` | 两个独立真实相机来源的确定性拼接 | 全局 `C=1`，插入区 `S=1`，来源边界 `B=1` |
| 3 | `text_to_image` | 无保留源图的文本/噪声到图像 | `G=1, C=0, S=undefined` |
| 4 | `i2i_global` | 对源图进行整图生成器重采样，无有意语义变化 | `G=1, C=0, S=0` |
| 5 | `i2i_global_local_semantic` | 整图重采样，同时局部语义改变 | 全图 `G=1`，局部 `S=1` |
| 6 | `inpaint_pixel_local` | 只在显式 mask 内生成，mask 外保留源像素 | mask 内 `G/S=1`，mask 外 `C=1` |
| 7 | `real_background_ai_insert` | 真实背景 + 独立 AI 前景 source | 背景 `C=1`，前景 `G=1` |
| 8 | `ai_background_real_insert` | AI 背景 + 独立真实前景 source | 背景 `G=1`，前景 `C=1` |
| 9 | `multi_source_composite` | 3-5 个可见独立来源组合 | 按 source 分区继承 `G/C`，多处 `B` |

### 3.1 九类必须互斥

不能仅凭自然语言类别名称判断，因为一些类别会发生逻辑重叠。例如三张真实图拼接，同时满足“真实拼接”和“至少三个来源”。

建议使用以下形成操作优先级：

1. 显式单源 local inpaint 优先归 Part 6；
2. 最终可见独立来源 `K_visible >= 3` 归 Part 9；
3. 两个 camera 来源归 Part 2；
4. camera base + 独立 generator insert 归 Part 7；
5. generator base + 独立 camera insert 归 Part 8；
6. 单一 generator 输出再区分 Part 3、4、5；
7. 没有 AI、拼接或局部编辑的单 camera 图归 Part 1。

这个判定必须在 dataset writer 中执行，不能等图像生成后再让人凭视觉猜。

### 3.2 当前 taxonomy 尚未覆盖的情况

第一版九类不是现实世界所有历史的完备枚举。仍需明确排除或扩展：

- 两个独立 AI source 的二源合成；
- 同一真实图内部的 copy-move；
- 单源传统手工 retouch；
- 多步编辑但最终只剩一个可见 source；
- 形成机制在最终 RGB 上无法唯一识别的自然图像。

这些情况不能被随意塞进最相似的类别。应在生产前冻结“排除、扩展或兼容集合”策略。

---

## 4. 模型真正要预测的变量

### 4.1 图像级历史 `H`

```text
q(H | I)
```

模型输出九类后验，而不仅是一个 hard label。后验用于：

- top-1 分类；
- calibration；
- compatible-history 概率质量；
- selective prediction；
- 分析易混淆历史。

### 4.2 语义干预图 `S`

`S(x)=1` 表示位置 `x` 所描绘的语义内容相对受控源被有意改变。

包括：

- 增加物体；
- 删除物体；
- 替换物体；
- 改变属性；
- 改变文字；
- 改变身份；
- 替换背景。

`S` 不是 RGB 差分。全图 I2I 可能让所有像素数值变化，但只有一个物体属于 `S=1`。

### 4.3 生成器重采样图 `G`

`G(x)=1` 表示最终可见贡献在受控形成过程中由生成模型采样或重采样。

规则示例：

- T2I：全图 `G=1`；
- 全图 I2I：全图 `G=1`；
- local inpaint：mask 内 `G=1`；
- 独立 AI 前景经确定性 alpha composite 后，前景仍继承 `G=1`；
- JPEG、resize 或 sharpen 本身不会创建新的 `G=1`。

### 4.4 相机证据图 `C`

`C` 当前定义为 camera-evidence region，而不是 camera ancestry。

这一区分很重要：

```text
相机照片 -> 全图 I2I
```

它在谱系上有 camera ancestor，但当前 MVP 认为强全图重采样后不再保留可靠相机采集证据，因此：

```text
C=0 everywhere
```

`C` 是最依赖过程模型的标签，因而解释时必须比 `S` 或 causal mask 更谨慎。

### 4.5 边界图 `B`

`B` 表示受控来源或编辑的过渡带，不是普通图像边缘。

MVP 规则：

```text
B = Dilate(M, 3) - Erode(M, 3)
```

其中半径 3 在 canonical `896 x 896` 坐标中计算。多来源图则从相邻 source instance ID 不同的位置导出边界。

### 4.6 更宽泛的 `A/T/R`

完整形成分解还考虑：

- `A_i`：patch `i` 属于哪个来源实例；
- `T_k^{src}`：来源实例 `k` 是 camera、generator、physically mixed boundary 还是 unknown；
- `R_ij`：patch `i` 和 `j` 是否来自同一来源实例。

为什么 `R` 有必要：

```text
未编辑真实图：全图 C 高，G 低
真实拼接：同样全图 C 高，G 低
```

只看 `C/G` 无法区分二者。真实拼接需要通过来源实例不一致或 `R_ij` 识别。

当前 FA-Qwen-LR MVP 暂时使用 `B` 和历史头近似承接这部分任务；`A/T/R` 是后续扩展，不是当前已实现输出。

### 4.7 稠密标签不是互斥 softmax

`S/G/C/B` 使用独立 sigmoid，因为同一像素可能同时满足：

- 由生成器采样；
- 发生语义变化；
- 位于语义变化边界。

在 alpha 混合边界，`G` 和 `C` 甚至可能无法可靠二值化。当前策略是：

- 保留 soft alpha；
- 二值 source assignment 使用 `alpha >= 0.5`；
- mixed pixels 进入 `uncertain_region`；
- 从 `G/C` loss 中屏蔽该区域；
- `B` 仍覆盖完整 transition band。

---

## 5. 标签状态：0、undefined 和 unknown 绝不能混用

每张稠密图都有一个状态：

| 状态 | 含义 | 是否参与 loss |
|---|---|---:|
| `observed` | 有因果或策略派生真值 | 是，按 observation mask |
| `undefined` | 对该样本没有定义 | 否 |
| `unknown` | 概念有定义，但当前无法可靠观察 | 否 |
| `not_applicable` | 某个辅助 provenance map 不适用 | 否 |

最典型的例子是 T2I：

```text
S = undefined
```

原因是 T2I 没有一个受控源图，不能问“相对源图哪里发生了语义编辑”。把 T2I 的 `S` 写成全零，会错误地告诉模型“我们观察到全图没有语义干预”。

因此 dataset loader 必须同时返回：

```text
target tensor
loss-observation tensor
```

未观察标签不能编码成 0、0.5 或伪 soft target。

---

## 6. 最关键的科学对照：Part 4 / 5 / 6 matched family

项目最有辨识度的实验不是九类总体 accuracy，而是控制语义操作后比较不同像素形成机制。

对同一个真实源图 `I_s`，先冻结：

```text
e = 语义操作
m = 完全相同的目标 ROI / mask
```

然后构造：

```text
I_real       = 原始真实图
I_p4         = 全图 I2I，但不做语义变化
I_p5(e, m)   = 全图 I2I，执行语义操作 e
I_p6(e, m)   = local inpaint，执行相同 e 和 m
```

期望标签：

| 成员 | `S` | `G` | `C` |
|---|---|---|---|
| Real | 0 | 0 | 全图 1 |
| Part 4 | 0 | 全图 1 | 全图 0 |
| Part 5 | ROI 内 1 | 全图 1 | 全图 0 |
| Part 6 | ROI 内 1 | ROI 内 1 | ROI 外 1 |

必须尽量匹配：

- source image；
- edit type；
- target object；
- ROI 位置和大小；
- 分辨率；
- 输出格式；
- 后处理；
- 模型家族；
- strength stratum；
- prompt 模板风格；
- QA 难度。

如果 Part 5 用“马变斑马”，Part 6 却用“删除装饰物”，模型的区分可能来自物体、操作或 ROI，而不是全图与局部重采样。现有 27 张 visual mockup 正有这个问题，因此只能解释类别，不能验证中心因果命题。

---

## 7. 当前模型：FA-Qwen-LR

### 7.1 模型定位

当前具体 MVP 名称：

```text
FA-Qwen-LR
Forensics-Adapted Qwen2.5-VL with Continuous Latent Reasoning
```

它是早期 FRAF 思路的更具体、也更窄的实现规范。FRAF 强调低通语义流、高频取证流和更完整的 `A/T/R` 推断；FA-Qwen-LR 当前先解决 `H + S/G/C/B`。

二者不是完全相同的网络：早期 FRAF 设想把显式低通图送入 MLLM、把带通/高通子带送入取证流；当前 FA-Qwen-LR 让 Qwen semantic path 读取 canonical RGB，让 forensic adapter 读取 RGB、SRM 和 Bayar residual。是否重新加入显式 wavelet/Laplacian routing 应作为后续消融，而不是默认宣称已经实现。

### 7.2 总体数据流

```text
最终 RGB，896 x 896
        |
        +--------------------------+
        |                          |
        v                          v
Qwen2.5-VL semantic path     forensic adapter
语义/物体/场景                RGB + SRM + Bayar residual
        |                          |
        +--- 多层双向 gated interaction ---+
                           |
             +-------------+-------------+
             |                           |
             v                           v
      fused visual tokens        high-resolution FPN
             |                           |
             v                           +--> G
      Qwen language model                +--> C
             |                           +--> B
      h1 -> h2 -> ... -> h_{N_reason}
             |
        +----+----+
        |         |
        v         v
        H         S query -> SAM-style decoder
```

### 7.3 输入与 token 几何

当前 canonical 输入：

```text
896 x 896 x 3
```

假设 Qwen vision patch size 为 14：

```text
pre-merger grid  = 64 x 64 = 4096 tokens
2 x 2 merger 后 = 32 x 32 = 1024 tokens
```

一个 merged token 大约覆盖 `28 x 28` 输入像素。

所有维度必须在真正实现时对照实际 checkpoint `config.json`，不能只照规范中的假设值硬编码。

### 7.4 语义视觉路径

语义路径使用冻结的 Qwen2.5-VL vision encoder，主要提供：

- 物体识别；
- 场景语义；
- 物体关系；
- 编辑区域的语义上下文；
- 对局部异常是否有语义意义的判断。

初始阶段冻结它的原因：

- 保留预训练语义能力；
- 降低显存和训练不稳定性；
- 更容易把增益归因给 forensic adapter 和 latent 模块。

### 7.5 Forensic Adapter

建议输入：

```text
RGB                     3 channels
3 个固定 SRM x RGB      9 channels
Bayar constrained conv  8 channels
总计                   20 channels
```

Bayar kernel 约束：

```text
中心权重 = -1
其他权重之和 = 1
```

目标是抑制直接图像内容，突出局部预测残差。

当前候选 adapter：

- patch size 14；
- width 512；
- 6 个轻量 transformer blocks；
- 8 个 attention heads；
- MLP ratio 4；
- 多数层使用 local-window attention；
- 上层允许全局或池化交互。

它希望保留：

- camera acquisition traces；
- demosaicing/ISP 一致性；
- generator resampling artifacts；
- compression inconsistency；
- source/edit boundary；
- 高频不连续性。

### 7.6 高频特征金字塔

Forensic adapter 产生：

```text
F_hi: 224 x 224 x 256
```

即 output stride 4。它被共享给：

- `G` decoder；
- `C` decoder；
- `B` decoder；
- `S` 的 SAM-style semantic mask decoder。

### 7.7 语义和取证如何交互

建议在 Qwen vision 的四个深度附近交互：

```text
{7, 15, 23, 31}
```

具体层号要随 checkpoint 调整。

Forensic -> semantic：

```text
X <- X + tanh(alpha_l) * CrossAttention(X, A)
```

`alpha_l` 初始化为 0，因此训练开始时不会立刻破坏 pretrained semantic representation。

Semantic -> forensic：

```text
A <- A + beta_l * CrossAttention(A, X)
```

这让 forensic branch 知道当前局部纹理属于天空、皮肤、文字还是建筑，从而减少把正常复杂纹理误判为来源异常。

必须比较：

- 无 interaction；
- 单向 forensic -> semantic；
- 单向 semantic -> forensic；
- 双向 gated interaction；
- 简单 add/concat；
- late fusion。

### 7.8 Continuous Latent Reasoning

融合后的 1024 个 visual tokens 被投影到 Qwen LLM embedding space。假设 7B 配置：

```text
1024 x 3584
```

模型随后执行固定长度的连续 latent recurrence：

```text
h1 -> h2 -> ... -> h_{N_reason}
```

候选：

```text
N_reason in {4, 8, 16}
MVP 从 N_reason=8 开始
```

每个 `h_t` 是连续 hidden state，不经过 vocabulary projection，也不要求解码成自然语言 reasoning。

重要的科学口径：

> 这些 latent states 是顺序计算状态，不应被描述为忠实、可读的人类推理过程。

只有在以下条件成立时，才能声称 latent 有用：

- 相比 direct head、query token、parallel slots 有 held-out 增益；
- random/null/truncated latent intervention 会因果地改变预测；
- 增益不是 SRM/Bayar 或参数量单独带来的；
- held-out editor/generator 上仍成立。

### 7.9 Latent grounding

训练阶段用 causal ground-truth ROI 从 fused visual map 中取 `4 x 4 = 16` 个 target tokens。

不同类别的 ROI：

- local inpaint：`S OR G OR B`；
- real splice：`S OR B`；
- T2I/全图 I2I：全图；
- Part 5：`S OR semantic boundary`，不能用全图 `G`；
- real：全图 evidence scan。

target 使用 `StopGrad`，防止模型通过同时移动 target 和 latent 来让 loss 变小。

默认 normalized MSE：

```text
L_ground = mean_t || normalize(h_t) - stopgrad(normalize(v_t)) ||^2
```

必须比较 identity、linear projection 和 MLP projection，因为同维度不等于同一 representation basis。

### 7.10 输出头

History head：

```text
3584 -> 1024 -> 9
```

Semantic mask：

```text
[SEG_S] hidden state
  -> 3584 -> 256 query
  -> SAM-style two-way transformer with F_hi
  -> S at 224 x 224
  -> upsample to 896 x 896
```

Forensic dense heads：

```text
F_hi -> independent sigmoid G/C/B
```

### 7.11 三阶段训练

Stage 1：Forensic Evidence Pretraining

- 冻结 Qwen vision、projector 和 LLM；
- 训练 forensic stem、adapter、interaction、FPN、`G/C/B`；
- 用临时 history head 验证 fused token 是否包含全局形成信息。

Stage 2：Latent Grounding SFT

- 初始冻结 forensic adapter；
- 训练 LLM LoRA、special tokens、history head、semantic mask decoder；
- 用 detached ROI targets 约束 latent；
- 后段可低学习率解冻 forensic 高层和 gates。

Stage 3：Latent Relaxation

- 逐渐把 `L_ground` 降到 0 或很小；
- 联合优化 `H/S/G/C/B`；
- 让 latent 从视觉复制转向任务最优形成推断。

不需要 GRPO、DPO 或外部 teacher。当前所有目标都可以用受控监督直接训练。

### 7.12 Loss 如何对应科学变量

图像级历史：

```text
L_H = label-smoothed cross entropy over 9 histories
```

生成器和相机图：

```text
L_G = BCE(G_hat, G*) + lambda_GD * Dice(G_hat, G*)
L_C = BCE(C_hat, C*) + lambda_CD * Dice(C_hat, C*)
```

边界图：

```text
L_B = Focal(B_hat, B*) + lambda_BD * Dice(B_hat, B*)
```

Focal loss 用于处理边界像素稀少问题。

语义干预图：

```text
L_S = observed_S * [BCE(S_hat, S*) + lambda_SD * Dice(S_hat, S*)]
```

`observed_S=0` 时整项不进入 loss。T2I 不会因为没有 source-relative `S` 而被当作全零负样本。

可选短答案：

```text
<answer> i2i_global_local_semantic </answer>
```

只在 answer tokens 上计算 next-token loss，不在 latent positions 上计算 vocabulary cross entropy。

可以加入很小的 `C/G` 互补正则，但不能强制全局 `C+G=1`，因为弱重采样、后处理和 mixed boundary 下两者不一定严格互补。

每一个 loss 都必须支持 sample-level 和 pixel-level observation mask。

### 7.13 推理过程

测试时：

1. 读取最终 RGB 并 canonicalize；
2. 运行 semantic vision 和 forensic adapter；
3. 执行 gated interaction；
4. 从 FPN 预测 `G/C/B`；
5. 固定插入 latent control tokens；
6. 运行 `N_reason` 个连续 latent steps；
7. 从 `[LAT_H]` 预测九类后验；
8. 从 `[SEG_S]` 与 `F_hi` 解码 `S`；
9. 执行 post-hoc calibration 和 selective prediction。

测试时没有 ground-truth ROI、source、mask、prompt 或 latent target。

### 7.14 评价指标

图像级 `H` 至少报告：

- top-1 accuracy；
- macro-F1；
- per-class recall/confusion matrix；
- negative log-likelihood；
- Brier score；
- expected calibration error；
- compatible accuracy；
- risk-coverage curve。

稠密图至少报告：

- mIoU；
- Dice/F1；
- pixel AUPRC；
- boundary F-score；
- 按 mask area 和 boundary difficulty 分层结果。

最关键的 disentanglement slice 是：

```text
Part 5: S local, G global
Part 6: S local, G local
Part 4: S zero, G global
```

必须分别对 `S` 和 `G` 评分，不能只用一个 generic edit mask。

所有主要结果应按 generator、editor、camera、semantic category、native resolution 和 postprocess 分层，并报告 bootstrap 95% CI。

---

## 8. 为什么数据 schema 是整个项目的地基

如果先生成大量图，再事后补字段，最容易出现：

- 源图和后代跨 split；
- T2I 的 `S` 被错误写成 0；
- AI insert 与 inpaint 类别混淆；
- composite 没有 source partition；
- 无法证明 mask 外像素保留；
- 无法重放；
- 模型版本或 seed 丢失；
- rights 不足却混入公开集；
- 文件名或路径泄漏标签。

因此当前已经新增统一契约：

- `data/schemas/formation_sample_v1.schema.json`
- `data/schemas/formation_history_dense_label_policy_v1.md`
- `data/schemas/validate_formation_sample.py`
- `data/schemas/examples/i2i_global_local_semantic.json`

### 8.1 一条 sample record 的主要层次

```text
sample identity
dataset version / release tier
label status
split and holdout axes
observed asset + hashes
canonicalization
history label H
source/event DAG
dense S/G/C/B
extended provenance maps
postprocess chain
registry refs
rights
QA / replay / content safety
audit and source-manifest hashes
```

### 8.2 为什么同时保存文件 hash 和 decoded-pixel hash

文件 hash 回答：

```text
两个文件字节是否完全相同？
```

decoded-pixel hash 回答：

```text
忽略编码容器差异后，解码像素是否相同？
```

一张 PNG 和一张 JPEG 文件 hash 必然不同；两个 metadata 不同但像素相同的文件，decoded-pixel hash 可以相同。两者都需要。

### 8.3 Source/Event DAG

节点表示：

- source；
- intermediate；
- composite；
- physical carrier；
- observed state。

事件表示：

- local AI edit；
- global AI regeneration；
- splicing/compositing；
- resize/crop；
- recompression；
- platform reencoding；
- screen/print/recapture 等。

validator 检查：

- node/event/mask/rights ID 唯一；
- 引用存在；
- DAG 无环；
- event topological order 合法；
- source 可到达 observed node；
- observed node hash 与 observed asset 一致。

### 8.4 Split 规则

同一 root 及其所有后代必须属于同一 split。Composite 的所有 source branches 也必须作为一个 connected component 分配。

当前 schema 记录：

- `lineage_group_id`；
- `semantic_group_id`；
- `paired_group_id`；
- `holdout_axes`。

validator 会跨整份 JSONL 检查 source asset hash 和 group 是否跨 split。

### 8.5 Rights 和 content safety

每个带 asset 的 source/node 应解析到 rights record。公开发布要求：

- rights 已 verified；
- 允许训练；
- 允许 derivative；
- 允许公开再分发。

训练可用但不可公开分发的图像必须进入独立 supplement 或 recipe-only tier，不能静默混入 public core。

### 8.6 QA 与 replay

严格样本必须：

- `qa.status=accepted`；
- 没有 failed/pending required checks；
- content safety accepted；
- mask 尺寸/坐标正确；
- hash 可复验；
- split 无泄漏。

确定性 alpha composite 必须 exact replay。生成模型可以不承诺跨硬件 bit-exact replay，但必须冻结输入、模型 revision、prompt、seed、scheduler 和参数。

Part 6 额外要求：

```text
outside_mask_pixel_identity_pre_postprocess = pass
```

### 8.7 当前 schema 仍需补的内容

当前 `formation_sample_v1` 已经覆盖 hard history label、dense observation state、DAG、rights、QA、replay 和 split，但在正式冻结前仍建议补：

- `compatible_history_set`；
- `ambiguity_reason`；
- 更明确的 evaluation slices；
- native asset 与多个 derived detector views 的统一资产索引；
- 独立 registry schemas；
- dataset-release level manifest 和统计摘要。

因此当前状态应称为：

```text
可执行 schema draft，已经通过示例和测试
尚未经过真实 Part 1/3 adapter 的批量压力测试
```

---

## 9. 数据构造的正确状态机

不能用“图片文件存在”代表完成。建议每张样本经过：

```text
planned
  -> generated
  -> machine_verified
  -> visually_qa_passed
  -> label_complete
  -> replay_verified / recipe_frozen
  -> split_frozen
  -> holdout_validated
  -> strict_eligible
  -> benchmark_released
```

四个容易混淆的项目级状态：

1. **代码可运行**：runner 或 validator 有测试，能产生输出。
2. **数据已生成**：图像文件和 sidecar 存在。
3. **strict 数据完成**：与类别相关的 QA、标签、split、rights、replay 和 holdout 全部通过。
4. **科学闭环完成**：baseline、外部 holdout、calibration 和统计检验支持研究主张。

当前项目在不同模块上分别处于这四个层次，不能简单说“完成 2/9”。

---

## 10. Shortcut：模型可能学到什么错误答案

### 10.1 技术 shortcut

- 文件格式与类别共线；
- 某类全是 PNG，另一类全是 JPEG；
- chroma subsampling 不同；
- 分辨率不同；
- EXIF/ICC 不同；
- 文件名包含 `real`、`ai`、`edit`；
- 目录结构泄漏生成器；
- 某类固定使用一种 sharpen 或 resize。

这些属于硬控制问题。

### 10.2 语义 shortcut

如果 real 主要是普通生活摄影，T2I 主要是梦幻风景，模型可以按内容分类，而不是按形成历史分类。

当前语义对齐管线用 RAISE 的 Qwen3-VL embedding 分布指导 T2I prompt quota，并保留 matched diagnostic subset。它的目的不是让所有语义 probe 必须变成 0.5，而是暴露内容偏差并建立受控诊断。

### 10.3 生成器/相机 shortcut

如果训练和测试都包含相同生成器、相机或数据集，模型可能只识别设备或模型指纹。

必须冻结：

- generator-family holdout；
- editor-family holdout；
- camera-family holdout；
- real-dataset holdout；
- operation holdout；
- semantic-category holdout；
- native-resolution holdout；
- postprocess holdout。

### 10.4 预处理 shortcut

当前 Real/T2I detector-ready 视图都统一到 1024 x 768 JPEG，但形成过程仍不对称：

- Real 往往从更高分辨率 3:2 相机图 crop/resize；
- T2I 往往接近原生 1024 x 768。

统一最终尺寸不等于统一处理历史，而且可能削弱取证信号。因此正式数据应保留：

```text
native final asset
canonical model view
semantic/MLLM view
postprocess variants
exact transform chain
```

任何 standardized view 都不能覆盖 native asset。

---

## 11. 当前代码模块分别做什么

### 11.1 `ai_root_generation_pipeline`

定位：上游 T2I root producer snapshot。

已实现：

- 六模型 registry；
- prompt route；
- deterministic task planning；
- SQLite WAL ledger；
- worker lease/retry/resume；
- PNG、sidecar、preview、response；
- file/pixel hash 与 pHash；
- machine verification；
- human QA 回填；
- group-safe split builder。

不实现：

- img2img；
- inpainting；
- local AI edit；
- 九类 Formation History label writer；
- `S/G/C/B`。

本地当前测试：

```text
13 passed
```

### 11.2 `semantic_alignment_pipeline`

定位：RAISE 与 T2I 的语义分布、manifest、detector-ready 和 shortcut diagnostics。

已实现：

- RAISE manifest；
- decoded-RGB dedup；
- CLIP/Qwen embedding；
- cluster/quota analysis；
- caption anchors；
- T2I task catalog；
- full pool 与 matched diagnostic subset；
- detector-ready export；
- shortcut audit scripts。

它不生成 Formation History masks，也不是最终九类 writer。

本地当前测试：

```text
21 passed
```

### 11.3 `local_editing_workflow`

定位：来自旧 Provenance chain 的上游 legacy adapter snapshot。

可借用能力：

- mask ledger；
- synthetic mask smoke test；
- deterministic manual retouch；
- pixel hash；
- SAM/grounded-SAM mask helpers；
- local AI runner；
- operation/editor registry；
- outside-mask preservation 的部分工程模式。

局限：

- 输出 `provenance_chain_v1`；
- 没有九类 `H`；
- 没有统一 `S/G/C/B`；
- 旧文档引用未迁移的 `pilot_export_workflow`；
- 原 runs 未复制；
- 5-sample smoke test 不能计入 Formation History strict 数据。

旧文档中的“production-ready”仅适用于当时旧 workflow 的有限验收，不代表当前 benchmark 或模型已经 production-ready。

### 11.4 `data/schemas`

这是当前新增的 Formation History-owned contract：

- JSON Schema；
- dense-label policy；
- semantic validator；
- Part 5 示例；
- regression tests。

本地当前测试：

```text
8 passed
```

### 11.5 外部依赖

下列模块仍由原 Provenance chain workspace 拥有：

- `camera_intake_workflow`；
- `real_pilot`。

Formation History 只消费它们导出的 versioned manifests 和 asset hashes，不应把其代码重新复制到当前 `code/`。

---

## 12. 当前数据的真实完成情况

### 12.1 Part 1：Real

当前有效 RAISE full pool：

```text
7,844 images
```

背景：

- 8,156 条官方记录；
- 3 张 TIFF 损坏；
- decoded-RGB exact dedup 又移除 309 个重复视觉条目；
- 最终完整有效 Real pool 为 7,844。

已完成：

- 解码和去重；
- detector-ready 统一技术视图；
- full pool manifest；
- semantic reference；
- matched diagnostic subset 中 1,262 张 Real。

未完成：

- 第二真实数据集；
- camera-family holdout；
- real-dataset holdout；
- native-resolution 正式视图；
- `formation_sample_v1` adapter；
- 外部真实域验证。

判断：

```text
可用开发池，Part 1 部分完成
不是完成外部泛化闭环的 strict benchmark class
```

### 12.2 Part 3：T2I

最新 v2 记录：

```text
1,500 completed
0 pending
0 running
0 failed
```

五个生成器各 300：

- FLUX；
- Qwen-Image；
- Z-Image；
- SD3.5 Medium；
- SD3.5 Large。

机器完整性：

```text
1,500 PNG
1,500 sidecars
1,500 previews
1,500 internal responses
verify error_count = 0
file-byte duplicate groups = 0
decoded-pixel duplicate groups = 0
```

当前关键状态：

```text
qa_status=review: 1,500
```

因此 v2 当前是：

```text
generated + machine_verified
not visually_qa_passed
not strict_eligible
```

仍需：

- 逐图或冻结协议的分层人工 QA；
- v2 实际图像 embedding 回验；
- category/cluster/generator diagnostics；
- shortcut probes；
- generator-family holdout；
- `formation_sample_v1` adapter；
- final detector-ready v2 manifests。

注意：旧 v1 的 1,262 T2I matched subset 是诊断资产，不是当前主训练集规模。

### 12.3 九类 visual mockup

当前每类有 3 张视觉示意，共：

```text
9 x 3 = 27 images
```

其中 Part 1/3 来自已有 canonical Real/T2I 资产，Part 2/4/5/6/7/8/9 主要是 imagegen 视觉原型。

这些图片可以：

- 教人理解类别；
- 检查 prompt 叙事；
- 讨论 edit taxonomy；
- 设计标注 UI。

不能证明：

- mask 外像素相同；
- 全图是否真的被重采样；
- visible region 是否真的来自独立 source；
- transform/z-order/alpha 是否可重放。

正确名称：

```text
task-definition visual mockups
```

不能计入 strict 样本。

### 12.4 Part 2/4/5/6/7/8/9

当前正式 strict 数量：

```text
0
```

已有视觉原型和旧代码基础，但还没有使用统一 schema、严格 source graph、成套 dense labels、frozen split 和 replay gate 构建正式样本。

### 12.5 九类状态总表

| Part | 计划规模 | 当前数据状态 | 当前 strict 状态 | 最近的硬任务 |
|---:|---:|---|---:|---|
| 1 Real | 冻结完整有效池 | 7,844 full pool | 未完成外部 holdout | adapter + camera/dataset holdout |
| 2 Real splice | 750 candidate / >=500 strict | 只有视觉 mockup | 0 | 双真实 source + deterministic composite fixture |
| 3 T2I | 1,500 | v2 1,500 generated/machine verified | 0 accepted v2 | QA + adapter + generator holdout |
| 4 Global I2I | 1,500 / >=1,000 strict | 只有视觉 mockup | 0 | paired runner + content preservation QA |
| 5 Global I2I local semantic | 1,500 / >=1,000 strict | 只有视觉 mockup | 0 | 与 Part 4/6 同操作、同 ROI |
| 6 Local inpaint | 1,500 / >=1,000 strict | 只有视觉 mockup | 0 | causal mask + outside-mask identity |
| 7 Real bg + AI insert | 750 / >=500 strict | 只有视觉 mockup | 0 | independent AI alpha asset + replay |
| 8 AI bg + Real insert | 750 / >=500 strict | 只有视觉 mockup | 0 | paired Part 7/8 source swap |
| 9 Multi-source | 750 / >=500 strict | 只有视觉 mockup | 0 | 3-5 source DAG + source partition |

项目级准确口径：

```text
2/9 类有正式数据建设活动
9/9 类有任务定义视觉示意
0/9 类完成 strict + external-generalization 闭环
```

---

## 13. 当前模型与实验完成情况

### 13.1 已完成

- 研究问题和九类基本定义；
- FRAF 概念模型；
- FA-Qwen-LR v0.2 科学与实现规范；
- tensor/module 候选 contract；
- 三阶段训练计划；
- baseline 和 ablation 列表；
- MVP acceptance criteria。

### 13.2 未完成

- 没有 FA-Qwen-LR Python/PyTorch 实现；
- 没有 forensic adapter module；
- 没有 Qwen gated interaction；
- 没有 continuous latent recurrence implementation；
- 没有 `H/S/G/C/B` training dataset loader；
- 没有训练 checkpoint；
- 没有 baseline 结果；
- 没有 held-out generator/editor evaluation；
- 没有 latent intervention 实验；
- 没有 calibration/selective risk 结果。

因此当前模型状态是：

```text
architecture/specification clear
implementation not started
```

---

## 14. 当前完成度按工作层分解

| 工作层 | 已完成 | 未完成 | 当前判断 |
|---|---|---|---|
| 科学问题 | final-RGB formation inference、S/G 分离已明确 | compatible history 的正式训练协议 | 基本清晰 |
| Taxonomy | 九类与初步 precedence | 两 AI source、copy-move、传统 retouch 边界 | 需冻结边界 |
| Dense labels | `S/G/C/B` v1 policy 已写 | recapture、弱 I2I 的 `C` policy | MVP 可用但需压力测试 |
| Schema | JSON Schema + validator + example + tests | legacy adapters、release manifest、ambiguity fields | 可执行 draft |
| Real data | 7,844 full pool | 外部 real/camera holdout | 开发池可用 |
| T2I data | v2 1,500 机器完整 | 人工 QA、v2 audit/holdout | 生成完成，验收未完 |
| Part 4/5/6 | 任务定义和视觉例子 | strict matched families | 尚未建设 |
| Composite data | 视觉例子、旧确定性工具思路 | strict DAG/masks/replay | 尚未建设 |
| Model | 完整规范 | 代码、训练、结果 | 未实现 |
| Evaluation | 指标和消融计划 | 任何真实实验结果 | 未开始 |
| Governance | rights/content safety schema | 逐资产 rights records | 协议有，数据未落实 |

---

## 15. 当前最重要的科学风险

### 风险 1：模型学的是生成器 ID，不是形成机制

缓解：generator/editor family holdout，跨模型 paired design，按 family 分层报告。

### 风险 2：模型学的是内容

缓解：full pools + matched diagnostic subset、semantic probes、paired families、semantic category holdout。

### 风险 3：模型学的是 resize/JPEG path

缓解：保存 native asset、对称 postprocess、处理链记录、postprocess holdout。

### 风险 4：`S` 和 `G` 真值定义不一致

缓解：使用 `fa_qwen_dense_v1` policy；所有 writer 只从 causal graph 和 mask 派生，不从 RGB diff 猜。

### 风险 5：`C` 不是直接可观测真值

缓解：把 `C` 作为 process-policy label 单独报告；测试弱/强 I2I policy sensitivity；避免把 `C` 结果与 causal mask 等量齐观。

### 风险 6：Part 5/6 没有真正 matched

缓解：同源、同操作、同 ROI 的四成员 family；先做 50 groups，再扩规模。

### 风险 7：连续 latent 只是额外参数

缓解：direct Qwen、query token、parallel slots、text-CoT baseline；random/null/truncated intervention；held-out transfer。

### 风险 8：九类在 RGB 上天然欠定

缓解：compatible history set、calibration、selective risk、拒答；不强迫模型用 shortcut 完成不可识别任务。

### 风险 9：rights 导致最终数据无法发布

缓解：rights 在 source 入库时检查，不在生成完以后补；public、training-only、recipe-only 分层。

---

## 16. 推荐的修正版实施顺序

### R0：冻结研究与标签协议

需要完成：

- 确认九类 precedence；
- 决定未覆盖历史的排除/扩展规则；
- 为 schema 增加 compatible history/ambiguity；
- 确认 `fa_qwen_dense_v1`；
- 冻结 896 canonical 和 native-view policy；
- 冻结 split/holdout axes。

退出条件：同一形成记录只能得到一个 constructed hard label，所有未观察 dense label 都有明确状态。

### R1：真实数据 adapter 和确定性 fixtures

需要完成：

- Real -> `formation_sample_v1` adapter；
- T2I sidecar -> `formation_sample_v1` adapter；
- constant `S/G/C/B` mask builder；
- source/event/mask/rights refs；
- native/canonical asset mapping；
- Part 2 deterministic composite fixtures；
- Part 6 outside-mask identity fixture；
- schema validator 批量跑真实 JSONL。

退出条件：至少 50 条真实迁移记录和多个负例都能稳定通过/拒绝。

### R2：构建严格的约 50-group smoke benchmark

不要先扩 1,500/类。先构建约 50 个 matched source families：

```text
Real
Part 4
Part 5
Part 6
```

再加少量 Part 2。每条必须有 causal masks、hash、QA、split 和 registry。

退出条件：人工检查能确认每个 family 的主要变化变量确实是 formation mechanism。

### R3：立即运行简单 baseline

至少包括：

- ordinary real/AI classifier；
- RGB-only CNN/ViT；
- direct multi-head `H/S/G/C/B` baseline；
- Qwen structured head without latent；
- forensic adapter without latent；
- shortcut-only probes。

先回答：

- 标签能不能学；
- `S` 和 `G` 能不能分开；
- Part 5/6 是否真的可区分；
- 区分是否来自生成器、格式或语义 shortcut。

### R4：扩到六类各 500 strict

六类：

```text
real
text_to_image
real_splice
i2i_global
i2i_global_local_semantic
inpaint_pixel_local
```

每类至少 500 strict 后实现第一个 Formation History 模型。不要等 Part 7-9 完成才训练。

### R5：实现并验证 FA-Qwen-LR

顺序：

1. direct visual baseline；
2. RGB-only forensic adapter；
3. SRM/Bayar adapter；
4. one-way/bidirectional interaction；
5. direct Qwen structured model；
6. latent grounding `N_reason=8`；
7. latent relaxation；
8. intervention tests；
9. held-out editor/generator evaluation。

Go/No-Go：只有结构化形成分解在 held-out 条件下优于简单 baseline，才继续扩大复杂 source graph。

### R6：Part 7/8/9

核心通过后再建设：

- paired Real-bg/AI-insert 与 AI-bg/Real-insert；
- 3-5 source composite；
- instance/source map；
- alpha mixed boundary；
- z-order；
- exact deterministic replay。

### R7：鲁棒性和论文级验证

- JPEG/resize/blur/noise；
- screenshot/platform reencoding；
- generator/editor/camera/dataset/operation holdout；
- calibration；
- compatible accuracy；
- selective risk；
- bootstrap 95% CI；
- latent causal interventions。

---

## 17. 下一轮最具体的工程任务

当前最合理的连续任务不是继续做 visual mockup，而是：

```text
1. 接受或修订 formation_sample_v1
2. 补 compatible_history_set / ambiguity fields
3. 写 Real adapter
4. 写 T2I v2 adapter
5. 为 constant S/G/C/B 生成并哈希 mask
6. 抽 50 Real + 50 T2I 跑完整 validator
7. 建 Part 4/5/6 matched recipe schema
8. 生成第一批约 10-20 个 end-to-end fixtures
9. 再扩到约 50 groups
10. 立即训练 direct multi-head baseline
```

T2I v2 的 1,500 张 QA 可以并行进行，但不应再成为 schema、matched pilot 和 baseline 的串行阻塞项。

---

## 18. 如何判断项目真的前进了

不要只看生成图数量。每个里程碑应回答不同问题。

### 数据里程碑

- 多少样本是 generated；
- 多少 machine verified；
- 多少 visually accepted；
- 多少 label complete；
- 多少 replay verified；
- 多少 strict eligible；
- 多少进入 frozen holdout。

### 模型里程碑

- `H` 是否超过 direct baseline；
- `S/G` 是否在 support 不同的样本上分别有效；
- Part 5/6 paired difference 是否成立；
- unknown editor/generator 是否保持；
- native vs standardized 结果如何；
- latent intervention 是否真的影响结果；
- calibration/selective risk 是否合理。

### 论文主张里程碑

只有当以下证据同时存在，才能支持中心主张：

1. 同语义操作下，模型能区分全图与局部重采样；
2. `S` 和 `G` 分别按各自真值评估；
3. 增益在 held-out editor/generator 上存在；
4. shortcut-only probe 不能解释完整性能；
5. latent 或 interaction 的贡献经过控制消融；
6. 不可识别样本通过 calibration/compatible set 表达，而不是强行分类。

---

## 19. 当前本地验证结果

2026-07-24 在当前 workspace 重新执行：

```text
ai_root_generation_pipeline: 13 passed
semantic_alignment_pipeline: 21 passed
formation_sample schema tests: 8 passed
```

Schema 另外通过：

- Draft 2020-12 metaschema check；
- Part 5 完整示例验证；
- 故意错误的 map status 负例拒绝。

这些结果证明代码和 schema 的局部契约当前可运行，不证明远端数据、九类 benchmark 或模型训练已经完成。

本文件中的远端 v2 数量来自 2026-07-21 的本地进度快照；本次撰写没有重新 SSH 到 SS420H 对远端 ledger 做独立实时复核。

---

## 20. Repository 导航

建议阅读顺序：

1. 本文件：项目总览和当前状态；
2. `FA_Qwen_LR_scientific_method_specification.md`：当前模型规范；
3. `formation_history_computational_method_zh.md`：更宽泛计算思想；
4. `formation_history_parts_overall_plan_zh.md`：九类数据目标；
5. `formation_history_implementation_direction_review_report_zh.md`：当前路线问题；
6. `data/schemas/README.md`：统一数据契约；
7. `data/schemas/formation_history_dense_label_policy_v1.md`：dense label 传播；
8. `code/README.md`：代码 ownership 和边界；
9. `data/README.md`：外部数据位置和使用规则；
10. `transition/migration_manifest.json`：迁移范围和已知限制。

代码目录：

```text
code/
  ai_root_generation_pipeline/      T2I root producer snapshot
  semantic_alignment_pipeline/      Real/T2I semantic and shortcut support
  local_editing_workflow/            legacy local-editing adapter foundation

data/
  schemas/                           Formation History-owned sample contract

high level files/
  core/                              research plans and status
  provenance_foundation/             broader provenance definitions
  implementation_evidence/           reports, snapshots, visual mockups
  presentations/                      progress decks
```

大图像、远端 runs 和 checkpoints 不在当前 workspace。它们仍位于外部路径，必须通过 versioned manifest、hash 和 export date 引用。

---

## 21. 常见误解

### “T2I 已生成 1,500 张，所以 Part 3 完成了吗？”

没有。它完成了生成和 machine verification，但 1,500 张 v2 仍处于 `qa_status=review`，也没有完成 v2 holdout 和统一 schema adapter。

### “9 类都有图片，所以九类数据已经有了吗？”

没有。27 张是视觉解释 mockup，不是 strict formation samples。

### “统一成 1024 x 768 JPEG 就消除了格式 shortcut 吗？”

消除了一部分显式格式差异，但没有消除不同 resize history，而且可能损失 forensic evidence。必须保存 native asset。

### “S 是编辑 mask 吗？”

不完全是。`S` 是语义干预区域。模型输入 mask、RGB diff 和 `S` 可能不同。

### “G 是 AI-origin mask 吗？”

相关但不完全相同。`G` 按受控生成器采样/重采样过程定义；AI-origin 是更宽泛来源标签。当前 policy 规定独立 AI asset 在确定性合成后继续把 `G=1` 传播到其可见区域。

### “C 是相机祖先 mask 吗？”

不是。`C` 是相机采集证据保留，不是 genealogy。

### “continuous latent 就证明模型在 reasoning 吗？”

不证明。必须通过 baseline、held-out transfer 和 intervention 建立它的实际计算作用。

### “完整 source graph 是不是会在测试时提供？”

不会。它只用于训练标签和审计。

### “当前项目已经开始训练 FA-Qwen-LR 了吗？”

没有。模型目前只有详细规范，没有实现、checkpoint 或实验结果。

---

## 22. 最终心智模型

可以把整个项目理解为四层：

```text
第一层：受控世界
  保存源图、操作、mask、模型、seed、source graph、rights 和 replay

第二层：监督投影
  从受控世界导出 H、S、G、C、B 以及 observation masks

第三层：final-RGB 模型
  只看最终图像，用语义流 + 取证流 + latent computation 预测这些变量

第四层：科学验证
  用 paired design、holdout、calibration 和 intervention 判断模型是否真的学到形成机制
```

当前项目已经把第一层和第二层的设计原则讲清楚，并完成部分上游工程与统一 schema；但严格数据仍未形成规模，第三层模型尚未编码，第四层实验尚未开始。

所以最准确的项目状态是：

> 科学问题和首版模型方案已经清晰；Real/T2I 上游开发池和审计工具已经具备；统一 Formation History schema 刚建立；真正验证中心命题的 Part 4/5/6 matched strict dataset、baseline 和 FA-Qwen-LR 实现，是接下来必须完成的主线。
