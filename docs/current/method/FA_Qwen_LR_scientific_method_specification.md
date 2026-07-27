# FA-Qwen-LR：面向图像形成历史分析、具备连续潜变量推理能力的取证适配 Qwen2.5-VL

**文档类型：** 科学方法与实现规范  
**状态：** 供内部评审与实验实现使用的研究草案  
**版本：** 0.2  
**日期：** 2026-07-23  

---

## 摘要

本文档规定了 **FA-Qwen-LR**：一种多模态取证模型，用于仅从最终观测到的 RGB 图像预测其粗粒度形成历史，并定位多种互补的 AI 介入形式。该方法结合了：(1) 预训练的 Qwen2.5-VL 语义视觉通路；(2) 专门设计的取证适配器，用于保留底层采集、重采样、残差和边界证据；(3) 带门控的双向语义—取证交互；(4) Qwen 语言模型内部的连续自回归潜变量推理；以及 (5) 结构化的全局预测头与密集预测头。

首个实现版本预测全局形成历史类别 $H$、语义干预图 $S$、生成器重采样图 $G$、相机证据图 $C$ 和编辑/来源边界图 $B$。其核心科学目标，是区分**图像中哪些位置被生成模型重采样**与**图像中哪些位置所表达的语义发生了实质变化**。对于仅包含局部语义干预、但整幅图像均经过全局再生成的图像，这一区分尤其重要。

训练过程完全采用监督学习，无需强化学习，共分为三个阶段：取证证据预训练、潜变量锚定，以及带联合微调的潜变量松弛。在潜变量锚定阶段，将语言模型的连续隐藏状态与分离梯度的、区域条件化的视觉目标对齐；这些视觉目标取自同一份经交互融合的视觉表示。随后逐步退火或移除对齐损失，使潜变量轨迹能够针对形成历史分类和语义干预定位进行优化，而不是一直充当视觉复制机制。

当前模型的范围有意窄于完整的溯源链表述。更准确地说，它是一个**形成历史分类与定位的最小可行产品（MVP）**，尚不是完整的溯源链重建系统。原子事件预测、事件排序、来源实例分配以及经过校准的拒答，仍属于计划中的扩展。

---

## 1. 范围与科学定位

### 1.1 原始研究目标

更广泛的项目将 AIGC 检测表述为溯源推断，而不是二元的真实图像与 AI 图像分类。完整目标是得到一个经过校准的局部溯源图，其中包含：

- 初始数字事件；
- 后续采集或再捕获事件；
- 中间处理与载体事件；
- 事件是否发生及其偏序关系；
- 密集的来源区域与操作区域；
- 不确定性与拒答。

完整任务可概括为：

```text
观测图像
  -> 估计一个合理的数字溯源链或溯源图
  -> 定位 AI 操作与非 AI 操作
  -> 报告经过校准的不确定性
```

### 1.2 当前模型的范围

FA-Qwen-LR 有意从一个范围更窄的监督任务开始：

$$
I \longrightarrow \left\{q(H\mid I),\hat S,\hat G,\hat C,\hat B\right\},
$$

其中：

- $I\in\mathbb{R}^{896\times896\times3}$ 是观测到的 sRGB 图像；
- $H$ 是粗粒度形成历史类别；
- $S$ 是语义干预图；
- $G$ 是生成器重采样图；
- $C$ 是相机证据图；
- $B$ 是编辑/来源边界图。

首个版本**不**预测：

- 原子级初始数字事件标签；
- 最后采集事件标签；
- 任意链事件是否存在；
- 链事件排序；
- 来源实例分配 $A_i$；
- 来源实例类型 $T_k$；
- 图像块对关系 $R_{ij}$；
- 作为主要训练输出的经过校准的拒答。

这些省略项缩小了方法所能声称的范围。因此，v0.2 系统应表述为：

> **一种具备连续潜变量推理能力的多模态形成历史分类器与密集 AI 干预定位器。**

当前阶段不应将其表述为完整的溯源链重建模型。

### 1.3 主要研究问题

首个实现版本旨在检验四项假设：

1. **取证适配：** 专用取证通路能否恢复被面向语义的 MLLM 视觉编码器削弱或丢弃的底层证据？
2. **语义—取证融合：** 与相互独立或后期融合的分支相比，双向交互能否改善对底层异常的解释？
3. **潜变量推理效用：** 与直接预测头、可学习查询 token、并行潜变量槽位以及显式文本思维链相比，自回归连续潜变量状态能否改善留出条件下的形成历史预测与定位？
4. **重采样—语义分离：** 模型能否区分生成器重采样的空间支撑集 $G$ 与语义干预的空间支撑集 $S$？

第四项假设是当前 MVP 最具辨识度的科学主张。

---

## 2. 任务定义

### 2.1 形成历史标签空间

建议的全局标签为：

$$
H\in\mathcal H,
$$

其中：

$$
\mathcal H=\left\{
\begin{aligned}
&\texttt{real},\\
&\texttt{real\_splice},\\
&\texttt{text\_to\_image},\\
&\texttt{i2i\_global},\\
&\texttt{i2i\_global\_local\_semantic},\\
&\texttt{inpaint\_pixel\_local},\\
&\texttt{real\_background\_ai\_insert},\\
&\texttt{ai\_background\_real\_insert},\\
&\texttt{multi\_source\_composite}
\end{aligned}
\right\}.
$$

这些类别旨在概括宽泛的形成原型，而不是枚举每一个处理事件。

### 2.2 必需的类别判定策略

单一 softmax 分类器要求各类别互斥。然而，若干候选类别在操作层面可能重叠。例如，将 AI 生成物体插入真实照片，既可以通过局部修复实现，也可以通过确定性合成实现。因此，在模型训练前必须冻结一套规范性的标签层级。

推荐的优先级规则如下：

1. 当存在显式的不同来源分支时，分配来源合成类。
2. 在来源合成内部，如果标签可靠，则进一步区分背景与插入区域的来源类型。
3. 仅当单一来源图像在未引入独立跟踪来源分支的情况下被局部编辑时，分配 `inpaint_pixel_local`。
4. 当整幅图像经生成式再生成，且另行标注了局部语义干预时，分配 `i2i_global_local_semantic`。
5. 当整幅图像经再生成，但未定义局部语义干预时，分配 `i2i_global`。
6. 当首个被跟踪的栅格资产是在没有保留来源图像的情况下生成时，分配 `text_to_image`。
7. 仅当不存在被跟踪的 AI 生成、AI 编辑或来源合成事件时，分配 `real`。

这一层级必须编码在数据生成逻辑中，而不能事后从像素反推。

### 2.3 不确定性处理

在受控且标签完备的训练集中，不应将 `unknown` 作为普通的第十类加入。不确定性应改为通过以下方式表达：

- 后验置信度 $\max_h q(h\mid I)$；
- 后验熵；
- 期望校准误差；
- 选择性风险—覆盖率分析；
- 兼容历史集合或 top-$k$ 历史；
- 后续模型版本中可选的拒答预测头。

对于仅有部分标签经过核验的自然样本，未知标签必须被掩蔽，而不能转换为负标签。

---

## 3. 密集标签语义

每个密集输出的科学含义必须独立于其视觉外观被固定下来。

### 3.1 语义干预图 $S$

$$
S^*(x)\in\{0,1\}
$$

表示位置 $x$ 是否属于相对于被跟踪来源、其所表达的语义内容被有意改变的区域。

示例包括：

- 物体插入、移除或替换；
- 人脸或身份改变；
- 文本替换；
- 背景替换；
- 嵌入在全局图生图再生成过程中的局部内容变化。

它并不简单表示 RGB 值发生变化的所有像素。

### 3.2 生成器重采样图 $G$

$$
G^*(x)\in\{0,1\}
$$

表示在被跟踪的形成过程中，位置 $x$ 是否被生成模型重新合成或重采样。

示例：

- 全图 T2I：处处有 $G^*(x)=1$；
- 全图 I2I：处处有 $G^*(x)=1$；
- 局部修复：在给定编辑支撑或由因果传播得到的编辑支撑内，有 $G^*(x)=1$；
- 不含生成式重合成的确定性 alpha 合成：插入像素可能源自 AI，但合成操作本身并不意味着所有输出像素都被生成器重采样。

数据流水线必须明确规定抗锯齿边界和生成式混合区域的标签构造方式。MVP 可保留硬二元掩码，后续再评估软支撑图。

### 3.3 相机证据图 $C$

当前术语 `camera-descendant map`（相机后代图）在语义上存在歧义。一幅全局再生成图像可以源自相机图像，却可能已不再保留强相机采集痕迹。当前示例将 $C$ 视为保留相机证据的区域图，而不是谱系祖先关系图。

因此，推荐定义为：

$$
C^*(x)=\text{在受控 recipe 下，位置 }x\text{ 预期保留相机采集证据的程度}。
$$

对于二元 MVP：

- 原生相机照片：处处有 $C^*(x)=1$；
- 纯 T2I：处处有 $C^*(x)=0$；
- 强全图 I2I 再生成：按照当前简化标签策略，处处有 $C^*(x)=0$；
- 真实背景加 AI 插入：背景 $C^*=1$，插入的 AI 区域 $C^*=0$；
- AI 背景加真实插入：背景 $C^*=0$，插入的真实区域 $C^*=1$，但需考虑合成与后处理影响。

这一标签部分依赖于过程模型。它不像因果编辑掩码那样是可直接观测的真值。因此，必须谨慎解释使用 $C$ 得到的结果。

**推荐命名：** 使用 `camera_evidence_region`（相机证据区域），而不是 `camera_descendant_region`（相机后代区域）。

### 3.4 边界图 $B$

$$
B^*(x)\in\{0,1\}
$$

用于标识受控的来源转换或编辑转换，包括：

- 来源合成边界；
- 局部 AI 编辑边界；
- 语义干预边界；
- 确定性几何变换后保留的过渡带。

必须规定可复现的边界生成规则。例如：

$$
B^*=\operatorname{Dilate}(M,r)-\operatorname{Erode}(M,r),
$$

其中，$M$ 是因果区域掩码，$r$ 是在归一化图像坐标中定义的固定半径，或在规范化缩放后以像素为单位定义的固定半径。

### 3.5 多标签重叠

这些密集图并不互斥。一个像素可以同时：

- 被生成器重采样；
- 发生语义变化；
- 位于编辑边界附近；
- 在后续生成处理之前源自相机来源。

因此，模型应使用相互独立的 sigmoid 输出，而不是在 $S,G,C,B$ 上使用单个逐像素 softmax。

---

## 4. 输入与预处理契约

### 4.1 规范图像输入

主要输入是一幅最终观测到的 RGB 图像：

$$
I\in\mathbb{R}^{896\times896\times3}.
$$

选择这一规范分辨率是因为：

$$
896=14\times64=28\times32.
$$

假设 Qwen 视觉 patch 大小为 14，空间合并器为 $2\times2$：

- 合并前网格：$64\times64=4096$ 个 token；
- 合并后网格：$32\times32=1024$ 个 token；
- 每个合并 token 约覆盖输入图像中的 $28\times28$ 个像素。

本文档中给出的精确张量维度基于目标 Qwen2.5-VL checkpoint 配置。在实现前，必须对照实际 checkpoint 的 `config.json` 加以验证。

### 4.2 规范数据生成顺序

推荐的受控生成顺序为：

```text
来源资产
  -> 与标签无关地缩放/裁剪至 896 × 896
  -> 在规范几何条件下执行 T2I、I2I、局部修复、拼接或合成
  -> 可选后处理，例如 JPEG、缩放后恢复、截图或锐化
  -> 最终观测到的 896 × 896 图像
```

这一顺序减少了生成后再缩放编辑支撑所引入的歧义。未来的所有部署数据不必都遵守它，但首个受控训练集建议采用该顺序。

### 4.3 捷径控制

后处理操作必须在不同历史类别之间保持平衡。下列因素不得成为确定性的类别线索：

- 输出格式；
- JPEG 质量；
- 色度子采样；
- 图像尺寸；
- 色彩配置文件行为；
- 锐化或去噪；
- 生成器特定的水印或填充；
- 目录名、文件名、元数据或 manifest 字段。

### 4.4 与原始纯 sRGB 规范的关系

原始模型规范禁止将手工构造的残差图或频率图作为检测器的主要输入。FA-Qwen-LR 在取证分支内部引入了固定 SRM 滤波器和受约束残差滤波器。这是一项有意为之的修订。

为保证科学归因，实验必须区分：

1. **纯 RGB Qwen 基线**；
2. **纯 RGB Qwen + 可训练取证适配器**；
3. **RGB + 固定 SRM/Bayar 预处理 + 取证适配器**；
4. **完整的语义—取证交互 + 潜变量推理模型**。

如果缺少这些对照，就无法将性能提升明确归因于潜变量推理。

---

## 5. 模型概览

```text
                                  最终 RGB 图像 I
                                      896 × 896
                                          │
                         ┌────────────────┴────────────────┐
                         │                                 │
                         ▼                                 ▼
               Qwen 语义视觉通路                  取证适配器通路
               语义/物体/场景证据                 残差/采集/编辑证据
               patch 14，网格 64 × 64             patch 14，网格 64 × 64
                         │                                 │
                         │       K 个深度位置的             │
                         ├──────── 带门控双向交互 ──────────┤
                         │                                 │
                         ▼                                 ▼
              交互融合后的 ViT token              高分辨率取证特征金字塔
                         │                                 │
                   2 × 2 空间合并器                         ├── G 解码器
                         │                                 ├── C 解码器
                         ▼                                 └── B 解码器
                32 × 32 = 1024 个视觉 token
                 投影到 LLM 嵌入维度
                         │
                         ▼
                   Qwen 语言模型解码器
                         │
              <lvr_start> h1 → ... → hT <lvr_end>
                         │
                 ┌───────┴────────┐
                 ▼                ▼
              [LAT_H]          [SEG_S]
                 │                │
                 ▼                ▼
             历史预测头       语义掩码查询
                                  │
                                  ▼
                         SAM 风格掩码解码器
                         KV：高分辨率 F_hi
                                  │
                                  ▼
                                 S_hat
```

该架构包含四个计算子系统：

1. 预训练语义视觉通路；
2. 取证适配器与密集解码器；
3. 语义—取证交互；
4. 连续潜变量推理与结构化读出。

---

## 6. 语义视觉通路

### 6.1 骨干网络

语义通路使用预训练的 Qwen2.5-VL 视觉编码器。对于假设采用的 checkpoint，其中间层输出表示为：

$$
X^{(l)}\in\mathbb{R}^{4096\times d_v},
$$

其中示例值为 $d_v=1280$。

语义通路预期保留下列信息：

- 物体与场景语义；
- 空间结构；
- 物体关系；
- 语义合理性；
- 解释局部异常所需的上下文证据。

### 6.2 冻结策略

在首个实现中，Qwen 视觉骨干应保持冻结。这一策略有三个目的：

- 保留预训练的视觉—语义表示；
- 降低显存和优化成本；
- 更容易将收益归因于取证适配器和潜变量模块。

后续实验可使用显著更低的学习率解冻最后若干视觉块。

---

## 7. 取证适配器

### 7.1 取证输入张量

建议的取证输入为：

$$
I_{\mathrm{for}}=\operatorname{Concat}
\left(I_{\mathrm{rgb}},R_{\mathrm{SRM}},R_{\mathrm{Bayar}}\right).
$$

一种具体配置为：

- RGB：3 个通道；
- 对 RGB 三通道分别应用三个固定 SRM 滤波器：9 个通道；
- Bayar 受约束卷积：8 个通道；
- 总计：20 个通道。

这一通道数是设计选择，而不是科学要求。

### 7.2 Bayar 受约束卷积

受约束的预测误差卷积核满足：

$$
w_{0,0}=-1,
\qquad
\sum_{(i,j)\neq(0,0)}w_{i,j}=1.
$$

其目的是抑制直接图像内容，突出局部预测残差。每次优化器更新后都必须重新施加该约束，或通过参数重参数化实现约束。

### 7.3 Patch 嵌入

取证 stem 使用：

$$
A^{(0)}=\operatorname{Conv}_{14,14}(I_{\mathrm{for}}),
$$

得到：

$$
A^{(0)}\in\mathbb{R}^{4096\times d_a},
$$

建议的适配器宽度为 $d_a=512$。

### 7.4 适配器块

首个实现使用六个轻量级 Transformer 块：

- 隐藏维度：512；
- 注意力头数：8；
- MLP 扩展比：4；
- 大多数块使用局部窗口注意力；
- 上层块可选择使用全局交互或池化交互。

适配器预期建模：

- 采集痕迹；
- 残差统计；
- 生成器重采样伪影；
- 局部压缩不一致；
- 来源与编辑转换；
- 高频不连续性。

### 7.5 高分辨率特征金字塔

适配器输出高分辨率特征图：

$$
F_{\mathrm{hi}}\in\mathbb{R}^{224\times224\times256},
$$

对应输出步幅 4。轻量级 FPN 或渐进式解码器可以融合：

- 浅层高频特征；
- 中层编辑边界证据；
- 交互条件化的语义上下文。

该特征图由密集 $G/C/B$ 解码器和语义掩码解码器共享。

---

## 8. 带门控的语义—取证交互

### 8.1 交互位置

当前方案在 Qwen 视觉网络的下列深度附近插入交互：

$$
\mathcal L_{\mathrm{int}}=\{7,15,23,31\}.
$$

如果所选 checkpoint 的视觉块数量不同，必须相应调整这些索引。

### 8.2 取证到语义的注入

在交互深度 $l$：

$$
\Delta X^{(l)}=
\operatorname{CA}_{A\rightarrow X}
\left(Q=X^{(l)},K=A^{(m)},V=A^{(m)}\right),
$$

$$
X^{(l)}\leftarrow
X^{(l)}+\tanh(\alpha_l)\Delta X^{(l)}.
$$

标量 $\alpha_l$ 初始化为零。因此：

$$
\tanh(\alpha_l)=0
\quad\Rightarrow\quad
X^{(l)}_{\mathrm{modified}}=X^{(l)}_{\mathrm{pretrained}}
$$

在初始化时成立。

这样可以保护预训练语义表示，使其免受尚未训练的取证特征干扰。

### 8.3 语义到取证的引导

$$
\Delta A^{(m)}=
\operatorname{CA}_{X\rightarrow A}
\left(Q=A^{(m)},K=X^{(l)},V=X^{(l)}\right),
$$

$$
A^{(m)}\leftarrow A^{(m)}+\beta_l\Delta A^{(m)},
$$

其中 $\beta_l$ 可以是固定值，也可以是可学习参数。

这一方向为取证通路提供物体与场景上下文，帮助模型区分具有实际意义的来源不一致与天然复杂纹理。

### 8.4 待测试的交互替代方案

完整双向模块应与以下方案比较：

- 无交互；
- 仅取证到语义；
- 仅语义到取证；
- 线性投影后的简单相加；
- 拼接后接 MLP；
- 在预测头处进行后期融合。

---

## 9. 交互融合视觉 Token

经过最后一个视觉块和 $2\times2$ 空间合并器后：

$$
V_{\mathrm{vit}}\in\mathbb{R}^{1024\times d_m}.
$$

原始多模态投影器将这些 token 映射到语言模型嵌入维度：

$$
V=P_{\mathrm{Qwen}}(V_{\mathrm{vit}})
\in\mathbb{R}^{1024\times d_{\mathrm{llm}}}.
$$

对于假设采用的 Qwen2.5-VL-7B 配置：

$$
d_{\mathrm{llm}}=3584.
$$

将空间张量重建为：

$$
V_{\mathrm{map}}
\in\mathbb{R}^{32\times32\times3584}.
$$

这些融合 token 承担两项作用：

1. 作为 Qwen 语言模型的常规视觉条件；
2. 作为提取潜变量锚定目标的来源特征。

---

## 10. 连续潜变量推理

### 10.1 控制序列

推理模式由推理流水线确定性触发，而不是由模型生成。概念性序列如下：

```text
<vision_start>
  V_1 ... V_1024
<vision_end>

<user>
分析图像形成历史与语义干预。
</user>

<assistant>
<lvr_start>
  h_1 -> h_2 -> ... -> h_T
<lvr_end>
[LAT_H]
[SEG_S]
<answer> history_class </answer>
</assistant>
```

模型无需预测潜变量模式何时开始或结束。这样可避免控制 token 生成错误，并使推理长度保持确定。

### 10.2 第一个潜变量状态

设初始嵌入上下文为：

$$
X_0=[V,E_{\mathrm{instruction}},e_{\mathrm{start}}].
$$

第一个潜变量状态为：

$$
h_1=\operatorname{LastHidden}\left(\operatorname{LLM}_\theta(X_0)\right),
$$

且：

$$
h_1\in\mathbb{R}^{d_{\mathrm{llm}}}.
$$

此处不应用词表投影。

### 10.3 自回归潜变量递推

对于 $t\geq2$：

$$
e_t^{\mathrm{latent}}=h_{t-1},
$$

$$
h_t=\operatorname{LastHidden}
\left(
\operatorname{LLM}_\theta[X_0,h_1,\ldots,h_{t-1}]
\right).
$$

由此得到连续轨迹：

$$
h_1\rightarrow h_2\rightarrow\cdots\rightarrow h_T.
$$

默认候选值为 $T=16$，但 MVP 应比较：

$$
T\in\{4,8,16\}.
$$

从 $T=8$ 开始可能得到更稳定、显存效率更高的实现。

### 10.4 计算意义

不应将潜变量轨迹描述为忠实、可供人类阅读的推理过程。它是基于视觉上下文学习到的递归计算。其效用必须通过因果干预和留出性能来确立，而不能通过展示一条看似合理的轨迹来证明。

---

## 11. 潜变量视觉目标

### 11.1 目的

潜变量锚定是一项用于初始化和塑造表示的目标。其目的，是确保潜变量位置携带与任务相关的视觉—取证证据，而不是充当任意的额外参数或仅包含语言信息的状态。

### 11.2 ROI 构造

训练阶段专用的 ROI 掩码由因果真值标签导出。

#### 局部修复

$$
M_{\mathrm{ROI}}=S^*\lor G^*\lor B^*.
$$

#### 真实图像拼接

$$
M_{\mathrm{ROI}}=S^*\lor B^*.
$$

#### 全图 T2I 或全局 I2I

$$
M_{\mathrm{ROI}}=\mathbf 1.
$$

#### 带局部语义干预的全局 I2I

由于全局有 $G^*=1$，仅使用 $G^*$ 会使目标退化为全局池化。建议的 ROI 为：

$$
M_{\mathrm{ROI}}=S^*\lor B_S^*,
$$

并可选择扩展一个有限的上下文带。

#### 真实图像

$$
M_{\mathrm{ROI}}=\mathbf 1.
$$

对于真实图像，目标表示紧凑的全图证据扫描，而不是异常区域。

### 11.3 映射到 Token 坐标

可通过下式得到硬 token 支撑掩码：

$$
M_{32}=\operatorname{MaxPool}_{28,28}(M_{\mathrm{ROI}}),
$$

而软覆盖率为：

$$
W_{32}=\operatorname{AvgPool}_{28,28}(M_{\mathrm{ROI}}).
$$

软图可用于加权池化或目标质量分析。

### 11.4 ROIAlign 目标压缩器

对于局部连通支撑，先取得边界框：

$$
b=(x_1,y_1,x_2,y_2),
$$

将其向外扩展一至两个 token 单元，然后计算：

$$
\hat V=
\operatorname{ROIAlign}(V_{\mathrm{map}},b,4\times4).
$$

于是：

$$
\hat V\in\mathbb{R}^{4\times4\times d_{\mathrm{llm}}}.
$$

按固定的行优先空间顺序展平，得到：

$$
\{\hat v_1,\ldots,\hat v_{16}\}.
$$

对于全图目标：

$$
\hat V=
\operatorname{AdaptiveAvgPool}_{4\times4}(V_{\mathrm{map}}).
$$

### 11.5 多个不连通区域

将多个区域的并集边界框作为 ROI 仅适合作为 MVP 的简化方案。对于多来源合成，该边界框可能包含过多无关背景。

更强的、感知连通分量的压缩器应：

1. 识别连通分量；
2. 以确定性方式对分量排序或采样；
3. 根据分量面积、语义重要性或固定配额分配潜变量槽位；
4. 对每个分量分别应用 ROIAlign；
5. 拼接或聚合到固定的潜变量预算。

这一扩展对于 `multi_source_composite` 尤其重要。

### 11.6 目标梯度分离

目标需要分离梯度：

$$
\hat v_t=
\operatorname{StopGrad}
\left(
\operatorname{Normalize}
\left[
\operatorname{ROIPool}(V_{\mathrm{map}})
\right]_t
\right).
$$

梯度分离可防止锚定损失通过同时移动潜变量预测和视觉目标来降低自身数值。

---

## 12. 潜变量锚定目标

### 12.1 默认归一化 MSE

定义：

$$
\bar h_t=\frac{h_t}{\|h_t\|_2+\epsilon},
\qquad
\bar v_t=\frac{\hat v_t}{\|\hat v_t\|_2+\epsilon}.
$$

默认损失为：

$$
\mathcal L_{\mathrm{ground}}=
\frac1T\sum_{t=1}^{T}
\left\|\bar h_t-\operatorname{StopGrad}(\bar v_t)\right\|_2^2.
$$

对于单位归一化向量：

$$
\|\bar h-\bar v\|_2^2=2-2\cos(\bar h,\bar v),
$$

因此，除尺度差异外，该目标等价于余弦对齐。

### 12.2 投影头的不确定性

尽管 $h_t$ 与 $\hat v_t$ 维度相同，但相同维度并不能证明它们位于同一表示基底中。因此，恒等映射是一项待检验假设，而不是既定事实。

必须比较：

1. 恒等对齐；
2. 可学习线性投影；
3. 两层 MLP 投影；
4. 经过层归一化的线性投影。

例如：

$$
\tilde h_t=W_ph_t,
$$

或：

$$
\tilde h_t=W_2\operatorname{GELU}(W_1h_t).
$$

应选择能够持续改善锚定质量和下游迁移性能的最小对齐模块。

### 12.3 替代损失

必须或建议比较的方案包括：

- 原始 MSE；
- 归一化 MSE；
- 余弦损失；
- Smooth L1；
- 使用匈牙利匹配的 token 集合匹配；
- 序列级对比对齐；
- 池化目标对齐。

### 12.4 锚定能够与不能证明什么

锚定可以表明潜变量状态编码了被选中的视觉证据，但它本身**不能**证明：

- 存在多步推理；
- 存在忠实的因果解释；
- 最终预测头使用了潜变量轨迹；
- 泛化性能得到改善。

这些主张需要通过干预实验与受控基线加以验证。

---

## 13. 结构化读出

### 13.1 历史读出

在潜变量片段之后插入 `[LAT_H]`。令：

$$
z_H=h_{\mathrm{LAT_H}}
\in\mathbb{R}^{d_{\mathrm{llm}}}.
$$

两层分类器输出：

$$
q(H\mid I)=
\operatorname{Softmax}
\left(W_2\operatorname{GELU}(W_1z_H)\right).
$$

候选预测头为：

$$
3584\rightarrow1024\rightarrow9.
$$

分类损失为：

$$
\mathcal L_H=
\operatorname{CE}_{\mathrm{smooth}}
(q(H\mid I),H^*).
$$

### 13.2 语义掩码查询

令：

$$
z_S=h_{\mathrm{SEG_S}}
\in\mathbb{R}^{d_{\mathrm{llm}}}.
$$

将其投影到掩码解码器维度：

$$
q_S=W_Sz_S
\in\mathbb{R}^{256}.
$$

掩码解码器需要这一投影；它在概念上不同于前文讨论的可选潜变量对齐投影。

### 13.3 SAM 风格语义解码器

轻量级双向 Transformer 更新查询和高分辨率图像特征：

```text
SEG 查询关注 F_hi
  -> 查询自注意力
  -> F_hi 反向关注更新后的查询
```

掩码 logit 为：

$$
\ell_S(u,v)=\langle q'_S,F'_{\mathrm{hi}}(u,v)\rangle,
$$

并且：

$$
\hat S(u,v)=\sigma(\ell_S(u,v)).
$$

解码器在 $224\times224$ 分辨率下预测，再上采样至 $896\times896$。

### 13.4 密集取证预测头

相互独立的解码器预测：

$$
\hat G,\hat C,\hat B\in[0,1]^{896\times896}.
$$

由于各图可以重叠，因此优先采用相互独立的 sigmoid 预测头。

---

## 14. 损失函数

### 14.1 生成器重采样损失

$$
\mathcal L_G=
\mathcal L_{\mathrm{BCE}}(\hat G,G^*)+
\lambda_{GD}\mathcal L_{\mathrm{Dice}}(\hat G,G^*).
$$

### 14.2 相机证据损失

$$
\mathcal L_C=
\mathcal L_{\mathrm{BCE}}(\hat C,C^*)+
\lambda_{CD}\mathcal L_{\mathrm{Dice}}(\hat C,C^*).
$$

由于 $C^*$ 部分依赖于过程标签策略，其结果应与因果含义更直接的掩码分开报告。

### 14.3 边界损失

$$
\mathcal L_B=
\mathcal L_{\mathrm{Focal}}(\hat B,B^*)+
\lambda_{BD}\mathcal L_{\mathrm{Dice}}(\hat B,B^*).
$$

由于边界像素只占图像的一小部分，Focal loss 在这里很有用。

### 14.4 语义干预损失

令 $m_S\in\{0,1\}$ 表示 $S^*$ 是否有定义：

$$
\mathcal L_S=
 m_S\left[
\mathcal L_{\mathrm{BCE}}(\hat S,S^*)+
\lambda_{SD}\mathcal L_{\mathrm{Dice}}(\hat S,S^*)
\right].
$$

对于不存在相对来源语义干预的 T2I，应令 $m_S=0$，而不是使用全零目标。

### 14.5 短答案语言模型损失

模型可选择生成一个简短答案：

```text
<answer> i2i_global_local_semantic </answer>
```

仅对答案 token 应用下一 token 预测损失：

$$
\mathcal L_{\mathrm{NTP}}=
-\sum_{j\in\mathcal Y_{\mathrm{answer}}}
\log p_\theta(y_j\mid y_{<j},I,h_{1:T}).
$$

潜变量位置不应用词表交叉熵。

### 14.6 可选的 $C/G$ 正则项

对于被标为纯相机证据支撑或纯生成器重采样支撑的区域：

$$
\mathcal L_{CG}=
\frac1{HW}
\sum_{u,v}
m_{\mathrm{pure}}(u,v)
\left|
\hat C(u,v)+\hat G(u,v)-1
\right|.
$$

在弱再生成、后处理或边界不确定的情况下，相机证据与生成器证据并不总是互补，因此该项权重必须保持较小。

### 14.7 标签掩码

每个监督损失都必须支持逐样本和逐像素观测掩码。未知或未定义标签不等于负标签。

---

## 15. 三阶段监督训练

首个版本不需要 GRPO、DPO 或外部教师模型。

### 15.1 阶段 1：取证证据预训练

#### 目标

在引入递归潜变量计算前，先学习稳定的采集、重采样和边界特征。

#### 冻结模块

```text
Qwen 视觉骨干              冻结
Qwen 多模态投影器          冻结
Qwen 语言模型              冻结
LLM LoRA                   禁用或冻结
潜变量读出 token           不使用
```

#### 可训练模块

```text
取证输入 stem
取证适配器块
语义到取证交互
取证到语义门控（可选择延后启用）
高分辨率 FPN
密集 G/C/B 解码器
临时的融合 token 历史辅助预测头
```

#### 辅助历史预测头

可在池化后的融合视觉 token 上使用临时预测头：

$$
q_{\mathrm{aux}}(H)=
\operatorname{MLP}(\operatorname{Pool}(V)).
$$

其目的是在训练 LLM 之前，验证交互融合 token 是否包含全局形成证据。

#### 阶段 1 目标函数

$$
\mathcal L_{\mathrm{stage1}}=
\mathcal L_G+
\mathcal L_C+
0.5\mathcal L_B+
0.2\mathcal L_{H,\mathrm{aux}}.
$$

这些权重是初始化起点，而不是固定的科学常数。

### 15.2 阶段 2：潜变量锚定 SFT

#### 目标

将连续潜变量状态锚定到区域条件化的语义—取证视觉证据。

#### 初始冻结策略

```text
Qwen 视觉骨干              冻结
Qwen 投影器                冻结
取证适配器                 初始冻结
交互模块                   初始冻结
密集 G/C/B 预测头          冻结或使用极低学习率
```

#### 可训练模块

```text
LLM LoRA
lvr 控制 token 嵌入
[LAT_H] 与 [SEG_S] 嵌入
历史分类器
语义掩码解码器
可选的潜变量对齐投影
```

#### 阶段 2 目标函数

$$
\mathcal L_{\mathrm{stage2}}=
\lambda_{\mathrm{ground}}\mathcal L_{\mathrm{ground}}+
\lambda_H\mathcal L_H+
\lambda_S\mathcal L_S+
\lambda_{\mathrm{NTP}}\mathcal L_{\mathrm{NTP}}.
$$

建议的初始权重：

$$
\lambda_{\mathrm{ground}}=0.1,
\quad
\lambda_H=1,
\quad
\lambda_S=1,
\quad
\lambda_{\mathrm{NTP}}=0.2.
$$

在阶段 2 的后半段，可以用 LLM-LoRA 学习率的 0.05–0.1 倍解冻最后一至两个取证块和交互门控。锚定目标始终保持梯度分离。

### 15.3 阶段 3：潜变量松弛与联合微调

#### 目标

允许潜变量轨迹从视觉重建方向移动到任务最优的形成历史推断方向。

#### 锚定退火

一种调度方式为：

$$
\lambda_{\mathrm{ground}}(e)=
0.1\max\left(0,1-\frac{e}{E_{\mathrm{anneal}}}\right).
$$

另一种方案是在阶段 3 开始时令 $\lambda_{\mathrm{ground}}=0$。

#### 可训练模块

```text
取证适配器                 低学习率
交互门控                   可训练
FPN 与密集解码器           低学习率
LLM LoRA                   可训练
历史分类器                 可训练
语义掩码解码器             可训练
特殊 token 嵌入            可训练
```

在默认配置中，Qwen 视觉骨干、Qwen 投影器和基础 LLM 仍保持冻结。

#### 阶段 3 目标函数

$$
\begin{aligned}
\mathcal L_{\mathrm{stage3}}={}&
\lambda_H\mathcal L_H+
\lambda_S\mathcal L_S+
\lambda_G\mathcal L_G+
\lambda_C\mathcal L_C\\
&+\lambda_B\mathcal L_B+
\lambda_{\mathrm{NTP}}\mathcal L_{\mathrm{NTP}}+
\lambda_{CG}\mathcal L_{CG}.
\end{aligned}
$$

建议的初始化为：

$$
\lambda_H=1,
\quad
\lambda_S=1,
\quad
\lambda_G=\lambda_C=0.5,
\quad
\lambda_B=0.25,
$$

$$
\lambda_{\mathrm{NTP}}\in[0.1,0.2],
\qquad
\lambda_{CG}=0.05.
$$

### 15.4 为什么不需要强化学习

所有必需输出都有受控标签或训练掩码。核心目标均可微，能够通过监督学习优化。后续可以测试强化学习对结构化决策校准的作用，但建立首个模型并不需要强化学习。

---

## 16. 推理流程

真值掩码和潜变量视觉目标仅在训练期间使用。

推理时：

```text
1. 解码最终 RGB 图像并进行规范化处理。
2. 运行语义视觉通路和取证适配器。
3. 应用带门控的交互，得到融合视觉 token。
4. 从取证特征金字塔解码 G_hat、C_hat 和 B_hat。
5. 确定性插入 <lvr_start>。
6. 运行 T 个连续自回归潜变量步骤。
7. 确定性插入 <lvr_end>、[LAT_H] 和 [SEG_S]。
8. 从 [LAT_H] 预测 q(H | I)。
9. 使用 [SEG_S] 与 F_hi 解码 S_hat。
10. 可选生成简短、规范的历史标签。
11. 应用事后校准和可选的选择性预测。
```

推理期间无法使用 ROI、$S^*$、$G^*$、$B^*$ 或 $\hat v_t$。

---

## 17. 张量与模块契约

下表记录首个实现的预期配置。所有依赖 checkpoint 的维度都必须在编码前验证。

| 符号/模块 | 建议形状或配置 | 作用 |
|---|---:|---|
| 输入图像 $I$ | $896\times896\times3$ | 最终观测到的 RGB 图像 |
| 视觉 patch 网格 | $64\times64$ | 合并前语义 token |
| 语义特征 $X^{(l)}$ | $4096\times1280$，假设值 | Qwen 视觉特征 |
| 取证输入 | 建议 20 通道 | RGB + SRM + Bayar 残差 |
| 取证适配器宽度 | 512 | 底层取证 token |
| 交互深度 | 4 个位置 | 双向融合 |
| 合并后视觉 token | $1024\times3584$，假设值 | LLM 视觉条件 |
| 空间视觉图 | $32\times32\times3584$ | 潜变量目标来源 |
| 高分辨率特征 $F_{\mathrm{hi}}$ | $224\times224\times256$ | 密集解码 |
| 潜变量预算 $T$ | 4、8 或 16 | 连续递推 |
| ROI 目标网格 | $4\times4$ | 最多 16 个目标 token |
| 历史预测头 | $3584\to1024\to9$ | 全局 $H$ 预测 |
| 语义查询投影 | $3584\to256$ | 掩码解码 |
| 密集输出 | $4\times896\times896$ | $S,G,C,B$ 图 |

---

## 18. 示例：带局部语义变化的全局 I2I

考虑一幅真实照片：它被图生图模型全局再生成，同时其中的杯子被改成花瓶。

### 18.1 真值

$$
H^*=\texttt{i2i\_global\_local\_semantic}.
$$

$$
G^*(x)=1,
\qquad\forall x.
$$

按照当前简化的相机证据策略：

$$
C^*(x)=0,
\qquad\forall x.
$$

并且：

$$
S^*(x)=
\begin{cases}
1,&x\text{ 属于杯子/花瓶干预区域},\\
0,&\text{其他位置}.
\end{cases}
$$

### 18.2 潜变量目标

将全局 $G^*$ 用作 ROI 会得到缺乏信息的全图目标。因此，锚定 ROI 使用：

$$
M_{\mathrm{ROI}}=S^*\lor B_S^*.
$$

对应的融合视觉区域被压缩为 $4\times4$ 目标 token 网格。

### 18.3 预期预测

```text
G_hat：全局高响应
S_hat：定位到发生改变的物体
C_hat：在当前标签策略下全局低响应
H_hat：i2i_global_local_semantic
```

该示例将生成器重采样与语义干预之间的核心区别落实为可操作定义。

---

## 19. 基线

实验研究至少必须包含以下基线。

### 19.1 非 MLLM 视觉基线

```text
图像编码器
  -> 池化后的全局历史预测头
  -> 密集 S/G/C/B 解码器
```

目的：判断是否确实需要 MLLM。

### 19.2 Qwen 结构化预测头基线

```text
Qwen2.5-VL 视觉编码器 + LLM
  -> 直接的 [LAT_H] 等价读出
  -> S 解码器
  -> 无潜变量递推
```

目的：隔离潜变量递推的作用。

### 19.3 不含潜变量推理的取证适配器基线

```text
Qwen 语义通路 + 取证适配器 + 交互
  -> 直接的全局预测头与密集预测头
```

目的：隔离底层取证适配带来的收益。

### 19.4 可学习查询基线

使用与潜变量预算数量相同的可学习查询 token，但只进行一次前向传播，不使用自回归隐藏状态反馈。

目的：区分递归潜变量计算与额外 token 容量。

### 19.5 并行潜变量槽位基线

并行生成 $T$ 个潜变量槽位，而不是自回归生成。

目的：检验序列递推是否必要。

### 19.6 文本思维链基线

在结构化预测前生成简短的文本分析。

目的：检验显式文本推理能否改善指标，但不将生成文本视为取证证据。

---

## 20. 必需的消融与干预

### 20.1 取证通路

- 移除取证适配器；
- 纯 RGB 取证适配器；
- RGB + SRM；
- RGB + Bayar；
- RGB + SRM + Bayar；
- 冻结残差卷积核与训练残差卷积核；
- 移除双向交互；
- 改变交互深度和方向。

### 20.2 潜变量机制

- 无潜变量状态；
- 可学习查询 token；
- 并行潜变量槽位；
- 自回归潜变量状态；
- 带锚定的自回归潜变量状态；
- 先锚定、后松弛；
- 在整个训练过程中保留锚定；
- 用随机向量替换潜变量状态；
- 用可学习空向量替换潜变量状态；
- 推理时将一个或多个潜变量步骤置零；
- 在技术上有意义时打乱潜变量步骤顺序；
- 在 $t<T$ 时截断轨迹。

### 20.3 目标表示

- 投影器后的融合视觉目标；
- 冻结的语义视觉目标；
- 仅取证的投影视觉目标；
- 相互分离的语义与取证目标片段；
- ROIAlign；
- 掩码加权池化；
- 自适应全图池化；
- 感知连通分量的池化；
- 恒等对齐、线性对齐与 MLP 对齐。

### 20.4 潜变量预算

$$
T\in\{4,8,16\}.
$$

报告准确率、定位性能、显存占用、吞吐量和稳定性。

### 20.5 训练调度

- 仅阶段 1；
- 阶段 1 + 直接联合训练；
- 阶段 1 + 阶段 2；
- 阶段 1 + 不带锚定的阶段 3；
- 完整的阶段 1 + 阶段 2 + 阶段 3；
- 冻结视觉目标与联合移动目标；
- 分离梯度目标与不分离梯度目标，并报告坍塌诊断。

### 20.6 输出任务依赖性

- 仅 $H$；
- $H+S$；
- $H+G+C+B$；
- 完整的 $H+S+G+C+B$；
- 移除短答案 NTP；
- 移除 $C/G$ 一致性项。

---

## 21. 评估协议

### 21.1 全局形成历史指标

报告：

- macro-F1；
- 平衡准确率；
- 各类别的精确率、召回率和 F1；
- 混淆矩阵；
- 在兼容历史合理存在时的 top-2 准确率；
- 负对数似然；
- 期望校准误差；
- 逐类别可靠性图。

### 21.2 密集定位指标

对于每个适用的图，报告：

- 像素 IoU；
- Dice / 像素 F1；
- 区域级 F1；
- $B$ 的边界 F1；
- 不同掩码阈值下的平均精确率；
- 小、中、大区域分组结果。

必须使用观测掩码排除未定义标签。

### 21.3 核心解耦评估

核心评估应包含 $S$ 与 $G$ 支撑集不同的情形：

| 历史 | 预期 $G$ | 预期 $S$ |
|---|---|---|
| 真实图像 | 无 | 未定义或无 |
| T2I | 全图 | 未定义 |
| 不含局部语义目标的全局 I2I | 全图 | 未定义或无 |
| 全局 I2I + 局部语义干预 | 全图 | 局部 |
| 局部修复 | 局部 | 局部，可能更小或有所不同 |
| 真实背景 + AI 插入 | 插入区域 | 插入的语义区域 |

除分别报告 IoU 外，还应报告解耦分数，例如：

$$
D_{SG}=1-\operatorname{IoU}(\hat S,\hat G)
$$

该分数在真值支撑集不同的样本上计算，并同时报告相对于真值对 $(S^*,G^*)$ 的误差。差异大本身并不充分，两个掩码还必须分别正确。

### 21.4 留出迁移

模型应在下列条件上评估：

- 未见过的生成器或编辑器家族；
- 未见过的模型版本；
- 相关情况下未见过的相机/设备来源；
- 未见过的内容分布；
- 未见过的后处理参数；
- 未见过的合成模板；
- 复合 OOD 条件。

定义：

$$
\operatorname{transfer\_gap}=
\operatorname{metric}_{\mathrm{matched}}-
\operatorname{metric}_{\mathrm{heldout}}.
$$

### 21.5 潜变量使用判据

仅当潜变量推理在以下至少一项上带来有统计支持的改善时，才应认为它有效：

- 留出 macro-F1；
- 密集定位；
- $S/G$ 解耦；
- 校准；
- 选择性风险；
- 迁移差距；

同时，潜变量干预测试必须表明预测在实质上依赖潜变量状态。

仅有域内收益、而没有干预证据，不足以声称存在潜变量推理。

### 21.6 统计报告

推荐做法：

- 主要模型至少使用三个训练随机种子；
- 报告均值与标准差；
- 在根谱系层面计算 bootstrap 置信区间；
- 在相同留出样本上进行配对检验；
- 报告效应量，而不只报告显著性数值。

当多个派生图像共享同一来源时，应以根谱系而不是派生图像作为重采样单位。

---

## 22. 优化与实现说明

### 22.1 参数高效微调

默认使用 LoRA 适配语言模型。候选插入位置包括：

- 注意力的 query/key/value/output 投影；
- 选定的 MLP 投影；
- 可选择仅插入语言模型最后若干块。

具体 rank 和目标模块应通过考虑显存限制的 pilot 实验选择。

### 22.2 梯度隔离

实现必须验证：

- 锚定目标已分离梯度；
- $\mathcal L_{\mathrm{ground}}$ 的梯度不会泄漏到目标分支；
- 特殊潜变量位置不接收词表交叉熵；
- 未定义掩码标签对损失的贡献为零；
- 冻结的 Qwen 参数保持不变。

### 22.3 混合精度

残差预处理与归一化可能对数值精度敏感。建议检查：

- 在 FP32 下执行固定残差滤波，或验证 BF16 的等价性；
- 避免向量归一化中的 FP16 下溢；
- 使用 $\epsilon$ 截断范数分母；
- 分支级单独监控 NaN/Inf 比例。

### 22.4 显存考虑

主要开销来自：

- $896\times896$ 的 Qwen 视觉处理；
- 四个交互模块；
- LLM 上下文中的 1024 个视觉 token；
- 自回归潜变量递推；
- 高分辨率密集解码。

可采用的降本方式：

- 从 $T=8$ 开始；
- 使用梯度检查点；
- 在独立的阶段 2 实验中缓存冻结视觉特征；
- 在取证适配器中使用局部注意力；
- 减少语义掩码解码器深度；
- 必要时交替训练密集模块与潜变量模块。

### 22.5 确定性控制 Token

`<lvr_start>`、`<lvr_end>`、`[LAT_H]` 和 `[SEG_S]` 应由流水线插入到已知位置。模型无需学习生成控制流。

---

## 23. 已知科学风险

### 23.1 表示空间不匹配

视觉输入嵌入与 LLM 最终隐藏状态可以具有相同维度，却不共享同一种几何结构。如果不测试对齐投影，可能会使锚定目标变得不必要地困难，甚至产生误导。

### 23.2 锚定坍塌或简单复制

较低的重建损失可能只意味着简单的视觉复制，而不是有用的推理。因此，必须进行松弛、使用任务损失并开展干预实验。

### 23.3 标签定义泄漏

如果不同形成类别系统性地采用不同 codec、分辨率、生成器、prompt 或来源域，模型便可通过捷径完成任务。

### 23.4 取证滤波器归因

性能提升可能来自 SRM/Bayar 预处理，而不是建议的潜变量机制。因此，必须进行析因消融。

### 23.5 相机证据的歧义

除非数据生成策略精确定义何时认为相机证据得到保留，否则 $C$ 不是直接的因果区域标签。后续也许更适合将其视为辅助标签，或改用来源类型监督。

### 23.6 粗粒度类别表达能力不足

单个 $H$ 类别无法表达任意事件序列，例如局部 AI 编辑后再经历截图、打印、再捕获和平台重新编码。评估 MVP 时，不应假定它恢复了完整链条。

### 23.7 语义掩码的可观测性

对于 T2I 或无约束全局再生成，可能不存在有意义的相对来源语义干预掩码。此类样本应令 $m_S=0$，而不能虚构一个全零掩码。

### 23.8 真实图像目标的歧义

对真实图像使用全图池化目标，可能使潜变量状态学习通用图像内容，而不是学习不存在溯源转换这一事实。应考虑替代的真实图像目标，包括对比式的真实证据与编辑证据对齐。

### 23.9 序列误差累积

较长的潜变量轨迹可能累积表示误差、增加计算量，却不提供额外有效信息。因此，潜变量预算消融是核心实验。

---

## 24. 扩展回完整溯源链预测

当前架构可以扩展，而不必丢弃已学习的视觉模块和潜变量模块。

### 24.1 原子级全局事件预测头

新增：

- `initial_digital_event` 分类器；
- `last_acquisition_event` 分类器；
- 多标签链事件存在性预测头；
- 成对事件顺序预测头；
- 语义变化程度预测头；
- 置信度与拒答预测头。

### 24.2 来源划分

引入来源划分解码器：

$$
A\in\{1,\ldots,K\}^{H\times W},
$$

或使用对排列不敏感的来源掩码：

$$
\hat A_k\in[0,1]^{H\times W},
\qquad k=1,\ldots,K_{\max}.
$$

每个来源槽位都可以获得来源类型预测 $T_k$，例如相机派生、AI 生成、导出的数字资产或未知。

### 24.3 区域关系

图像块对关系或来源对关系 $R_{ij}$ 可以表示：

- 来源相同；
- 派生自某来源；
- 与某来源合成；
- 时间上先于/后于；
- 关系未知。

### 24.4 分层预测

未来的层级结构可以采用：

```text
粗粒度形成类别 H
  -> 原子事件是否存在
  -> 事件顺序
  -> 来源划分与来源类型
  -> 经过校准的局部溯源图
```

在这一设计中，$H$ 成为粗粒度摘要或辅助任务，而不是最终溯源输出。

---

## 25. 最小可行实验顺序

为避免在验证基本前提之前就实现整个系统，推荐按以下顺序推进：

### 实验 A：标签与直接预测头合理性检查

- 规范化的 $896\times896$ 数据；
- 非 MLLM 视觉基线；
- 直接预测 $H,S,G,C,B$；
- 验证类别定义与掩码质量。

### 实验 B：取证适配器

- 添加纯 RGB 适配器；
- 添加 SRM/Bayar 变体；
- 测量留出迁移；
- 验证密集输出是否可学习。

### 实验 C：交互

- 比较无交互、单向交互和双向交互；
- 检查零门控的训练动态；
- 验证语义能力未发生灾难性退化。

### 实验 D：直接 Qwen 结构化模型

- 使用融合视觉 token 和结构化预测头；
- 不使用潜变量递推；
- 建立最强的非潜变量 MLLM 基线。

### 实验 E：潜变量锚定

- 从 $T=8$ 开始；
- 比较恒等对齐、线性对齐和 MLP 对齐；
- 诊断重建稳定性与目标坍塌。

### 实验 F：潜变量松弛

- 对锚定项进行退火；
- 检验留出 $H$ 和 $S/G$ 指标是否改善；
- 进行随机、空向量和截断潜变量干预。

### 实验 G：扩展规模与能力

- 评估 $T=16$；
- 使用感知连通分量的目标；
- 增加原子级溯源预测头；
- 增加来源划分和经过校准的拒答。

---

## 26. MVP 验收标准

只有满足以下条件，才应认为首个 FA-Qwen-LR 实现在科学上完整：

1. 九个历史类别均具有确定且互斥的标注规则；
2. $S,G,C,B$ 均具有可操作的标签定义和观测掩码；
3. 元数据、文件名、manifest 或采集工作流信息均不会泄漏给检测器；
4. 报告直接视觉、直接 Qwen、取证适配器、查询 token 和潜变量基线；
5. 将 SRM/Bayar 特征的贡献与潜变量推理隔离开来；
6. 潜变量目标已分离梯度，并报告目标坍塌诊断；
7. 评估恒等对齐与可学习对齐；
8. 干预实验表明潜变量递推会实质性影响预测；
9. 性能提升体现在留出生成器或编辑工作流，而不只体现在域内数据；
10. 在 $S$ 与 $G$ 支撑集不同的样本上分别评估二者；
11. 未定义的语义掩码被掩蔽，而不是作为负标签；
12. 除非加入原子级溯源预测头，否则方法主张始终限定于形成历史分析。

---

## 27. 简明方法陈述

> FA-Qwen-LR 使用冻结的语义视觉编码器和可训练的取证适配器处理规范化 RGB 图像。零初始化的双向交互将采集、生成器和边界证据注入 Qwen 视觉 token，同时向取证通路提供语义上下文。取证特征金字塔直接预测生成器重采样图、相机证据图和边界图。交互融合视觉 token 为 Qwen 语言模型提供条件；该语言模型执行固定次数的连续自回归潜变量步骤，而不是生成冗长的文本思维链。在潜变量锚定训练期间，带有因果标注的区域从融合视觉图中选择一组固定且分离梯度的视觉目标 token，并通过归一化特征对齐，将潜变量状态锚定到相关的视觉—取证证据。在潜变量松弛期间，对齐约束被退火或移除，使形成历史分类和语义干预定位能够重塑潜变量轨迹。首个版本完全通过监督目标训练，既不需要 GRPO，也不需要外部教师模型。

---

## 28. 来源文档与设计状态

本规范整合并修订了以下项目文档：

1. [`AIGC_provenance_chain_final_formulation.md`](../../../archive/documentation/reference_snapshot/provenance_foundation/AIGC_provenance_chain_final_formulation.md)  
   定义完整溯源链任务、事件分类体系、密集标签和不确定性要求。

2. [`AIGC_provenance_chain_training_set_construction_protocol.md`](../../../archive/documentation/reference_snapshot/provenance_foundation/AIGC_provenance_chain_training_set_construction_protocol.md)  
   定义受控链构造、因果掩码、划分隔离、留出迁移和数据集审计要求。

3. [`AIGC_provenance_chain_computational_models.md`](../../../archive/documentation/reference_snapshot/provenance_foundation/AIGC_provenance_chain_computational_models.md)  
   定义原始的 MLLM 核心潜变量溯源模型、结构化输出、潜变量使用要求和必需基线。

下列内容是**当前建议的扩展**，并非早期文档已经确立的承诺：

- 九类形成历史分类体系；
- 显式的 $S/G/C/B$ 输出分解；
- Qwen2.5-VL 特定的 $896\times896$ 张量设计；
- SRM/Bayar 取证适配器；
- 四个带门控的交互位置；
- 基于 ROIAlign 的 $4\times4$ 潜变量目标；
- 归一化 MSE 锚定；
- 确定性潜变量控制 token；
- 取证预训练、锚定与松弛的三阶段训练调度。

这些选择必须通过实验验证；如果数据或消融结果不支持，应进行修订。

---

## 29. 项目规范中记录的文献基础

原始计算模型文档将下列方法家族列为设计灵感来源：

1. Shibo Hao 等，*Training Large Language Models to Reason in a Continuous Latent Space*。
2. Bangzheng Li 等，*Latent Visual Reasoning*。
3. Zeyuan Yang 等，*Machine Mental Imagery: Empower Multimodal Reasoning with Latent Visual Tokens*。
4. Yiming Qin 等，*Chain-of-Visual-Thought: Teaching VLMs to See and Think Better with Continuous Visual Tokens*。
5. Jizheng Ma 等，*Multimodal Reasoning via Latent Refocusing*。
6. Yanting Miao 等，*Fill the GAP: A Granular Alignment Paradigm for Visual Reasoning in Multimodal Large Language Models*。
7. Dongyao Zhu 等，*Leveraging Latent Visual Reasoning in Silence*。

本文档不独立复核这些论文的实证主张。它们在此仅用于标识连续隐藏状态反馈、视觉—潜变量锚定、特征对齐、潜变量重聚焦和潜变量使用干预等概念的来源。

---

## 附录 A：建议的配置骨架

```yaml
model:
  backbone: qwen2_5_vl_7b_candidate
  input_resolution: [896, 896]
  freeze_qwen_vision: true
  freeze_qwen_projector: true
  freeze_qwen_llm_base: true

forensic_adapter:
  rgb_channels: 3
  srm_channels: 9
  bayar_channels: 8
  hidden_dim: 512
  depth: 6
  attention_heads: 8
  mlp_ratio: 4
  patch_size: 14
  interaction_layers: [7, 15, 23, 31]
  zero_init_forensic_to_semantic_gates: true

latent_reasoning:
  candidate_steps: [4, 8, 16]
  default_initial_steps: 8
  deterministic_control_tokens: true
  target_grid: [4, 4]
  target_source: interaction_fused_post_projector_tokens
  target_detach: true
  grounding_loss: normalized_mse
  alignment_head: ablate_identity_linear_mlp

outputs:
  history_classes: 9
  semantic_intervention_map: true
  generator_resampled_map: true
  camera_evidence_map: true
  boundary_map: true

training:
  stages:
    - forensic_evidence_pretraining
    - latent_grounding_sft
    - latent_relaxation_joint_finetuning
  reinforcement_learning_required: false
```

---

## 附录 B：前向传播伪代码

```python
# 概念性伪代码，并非可直接使用的实现。

def forward(image, labels=None, stage="joint"):
    # 1. 语义与取证视觉编码
    semantic_tokens, semantic_intermediates = qwen_vision(image)
    forensic_input = build_forensic_input(image)  # RGB + 残差通道
    forensic_tokens, forensic_pyramid = forensic_adapter(forensic_input)

    # 2. 带门控的双向交互
    fused_semantic, fused_forensic = interact(
        semantic_intermediates,
        forensic_tokens,
    )

    # 3. 视觉 token 与密集取证输出
    visual_tokens = qwen_projector(spatial_merge(fused_semantic))
    visual_map = reshape_to_32x32(visual_tokens)
    f_hi = build_high_resolution_features(fused_forensic, forensic_pyramid)

    g_hat = generator_decoder(f_hi)
    c_hat = camera_evidence_decoder(f_hi)
    b_hat = boundary_decoder(f_hi)

    # 4. 连续潜变量递推
    context = compose_context(visual_tokens, instruction, LVR_START)
    latent_states = []
    for _ in range(num_latent_steps):
        h_t = qwen_llm_last_hidden(context)
        latent_states.append(h_t)
        context = append_embedding(context, h_t)

    # 5. 结构化读出
    z_h = qwen_llm_readout(context, LAT_H)
    z_s = qwen_llm_readout(context, SEG_S)

    history_logits = history_head(z_h)
    s_hat = semantic_mask_decoder(query_projection(z_s), f_hi)

    outputs = {
        "history_logits": history_logits,
        "semantic_map": s_hat,
        "generator_map": g_hat,
        "camera_evidence_map": c_hat,
        "boundary_map": b_hat,
        "latent_states": latent_states,
    }

    # 6. 仅训练阶段使用的潜变量目标
    if labels is not None and stage == "grounding":
        roi = construct_training_roi(labels)
        target_tokens = stop_gradient(
            roi_align_or_global_pool(visual_map, roi, output_size=(4, 4))
        )
        outputs["grounding_targets"] = flatten_spatial(target_tokens)

    return outputs
```

---

## 附录 C：决策日志

| 决策 | 当前选择 | 状态 |
|---|---|---|
| GRPO | v1 不需要 | MVP 已固定 |
| 外部教师 | 不需要 | MVP 已固定 |
| 输入分辨率 | $896\times896$ | 建议值，依赖 checkpoint |
| 潜变量目标 | 投影器后的融合视觉 token | 建议方案 |
| 目标压缩器 | $4\times4$ ROIAlign / 全局池化 | 建议方案 |
| 目标梯度 | 分离 | 强烈建议 |
| 锚定损失 | 归一化 MSE | 默认候选 |
| 潜变量步数 | 从 8 开始，比较 4/8/16 | 实验项 |
| 潜变量投影 | 不假设为恒等映射，需消融 | 开放问题 |
| 控制 token | 由流水线确定性插入 | 推荐 |
| 相机图含义 | 相机证据，而不是祖先关系 | 需要更新 schema |
| 完整溯源事件 | 延后扩展 | 明确的范围限制 |
| 来源划分 | 延后，但架构兼容 | 计划扩展 |
