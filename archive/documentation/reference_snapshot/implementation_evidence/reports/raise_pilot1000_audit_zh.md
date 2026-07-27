# RAISE 语义对齐 Pilot 1000 巡检报告

> 历史拆分稿：生成与 artifact 结论仍有效，但第 4 节为 CLIP V1 历史测量。当前统一结论见 [RAISE Pilot 1000 Qwen3-VL 合并报告](raise_pilot1000_qwen3vl_consolidated_report_zh.md)。

日期：2026-07-19

状态：生成与自动巡检完成；人工视觉 QA 为抽样结果

## 1. Pilot 设计

- 真实参考：8,153 张可解码 RAISE TIFF。
- 生成规模：1,000 张。
- 语义覆盖：64/64 个 RAISE CLIP clusters，每个非空 cluster 至少 1 张，其余按 RAISE cluster mass 分配。
- 模型平衡：5 个 production generators 各 200 张。
- 计算资源：只使用 GPU 3、6、7；按队列复用，不使用其他 GPU。
- RAW/NEF、相机硬件和重新拍摄：均未使用。

## 2. 生成结果

```text
total: 1,000 / 1,000 completed
failed: 0
FLUX.1-dev: 200
Qwen-Image-2512: 200
SD3.5 Large: 200
SD3.5 Medium: 200
Z-Image: 200
```

服务器路径：

```text
/data4/xzp/provenance_chain_ai_root/datasets/raise_aligned_photo_pilot1000_v1_20260719
/data4/xzp/provenance_chain_ai_root/runs/raise_aligned_photo_pilot1000_v1_20260719/tasks.jsonl
/data4/xzp/provenance_chain_ai_root/runs/raise_aligned_photo_pilot1000_v1_20260719/tasks.sqlite3
```

## 3. Artifact 巡检

- sidecars checked：1,000。
- missing image：0。
- hash/file errors：0。
- duplicate file groups：0。
- duplicate pixel groups：0。
- QA status：1,000 条为 `review`，表示尚未写入人工 pass/fail，不表示文件错误。

验证报告：

```text
/data4/xzp/provenance_chain_ai_root/semantic_alignment/raise_only_v1/pilot1000_v1_20260719/artifact_verification.json
```

## 4. Image-side 语义对齐

最终图像已重新提取 `openai/clip-vit-large-patch14` image embeddings；以下结果不是 prompt proxy：

```text
candidate images: 1,000
RAISE reference images: 8,153
normalized JS divergence: 0.131069
total variation distance: 0.329698
target mass covered: 0.976450
strict post-hoc quota overlap: 668 / 1,000
```

解释：

1. `target mass covered=97.65%` 表明生成图覆盖了绝大多数 RAISE 语义质量。
2. `JS=0.131` 明显好于旧 prompt catalog 的 `0.525`，说明 RAISE-derived captions 有效。
3. `TV=0.330` 和 668 张 strict overlap 表明成图 cluster 数量仍发生明显漂移；task-side 的精确配额不能直接当成 image-side 精确配额。
4. 这 332 张不是坏图，也不应直接删除。它们表示如果不做重加权或补采，无法从当前 1,000 张中抽出一个同样为 1,000 张且 cluster 配额精确匹配 RAISE 的子集。

报告路径：

```text
/data4/xzp/provenance_chain_ai_root/semantic_alignment/raise_only_v1/pilot1000_v1_20260719/image_alignment_report
```

## 5. 人工视觉抽样

下图均为生成管线导出的 preview JPG，仅用于快速视觉巡检，不替代原始 PNG 的全分辨率 QA。样本按模型分层选取，并同时保留较好结果和失败/风险结果，避免只展示成功案例。

抽样中观察到：

- 风景、建筑和城市水景通常能正确实现目标内容，保持 photographic rendering。
- 多数样本没有插画、海报、文字或 watermark shortcut。
- 风景和建筑普遍偏居中、对称、干净，存在旅游摄影/stock-photo aesthetic shortcut。
- SD3.5 Medium 的彩窗投影样本颜色偏夸张。
- SD3.5 Large 的多人手部样本出现明显结构错误。
- SD3.5 Medium 的多人近景出现脸部和头发融合风险。

### 5.1 代表性结果与失败模式

<table>
  <tr>
    <td width="50%"><img src="../assets/raise_pilot1000/flux_bridge_good.jpg" alt="FLUX 木质廊桥样本" width="100%"><br><b>FLUX，较好样本</b><br><code>air_pend_flux_00600004</code><br>建筑语义清楚、摄影质感成立；构图过于居中和对称。</td>
    <td width="50%"><img src="../assets/raise_pilot1000/flux_chalet_stock_risk.jpg" alt="FLUX 雪山木屋样本" width="100%"><br><b>FLUX，审美捷径风险</b><br><code>air_pend_flux_00600080</code><br>内容匹配，但光线、洁净度和构图明显接近旅游宣传或图库摄影。</td>
  </tr>
  <tr>
    <td width="50%"><img src="../assets/raise_pilot1000/qwen_venice_good.jpg" alt="Qwen 威尼斯水景样本" width="100%"><br><b>Qwen-Image，较好样本</b><br><code>air_pend_qwen_00601352</code><br>城市水景、建筑和透视关系自然，具有较可信的相机拍摄外观。</td>
    <td width="50%"><img src="../assets/raise_pilot1000/qwen_group_staged_risk.jpg" alt="Qwen 室内多人样本" width="100%"><br><b>Qwen-Image，摆拍风险</b><br><code>air_pend_qwen_02019182</code><br>多人语义基本成立，但姿态、视线和布光偏统一，呈现明显的 staged-photo 倾向。</td>
  </tr>
  <tr>
    <td width="50%"><img src="../assets/raise_pilot1000/sd35l_snow_mountain_good.jpg" alt="SD3.5 Large 雪山样本" width="100%"><br><b>SD3.5 Large，较好样本</b><br><code>air_pend_sd35l_00604828</code><br>雪山、林地和大气层次完整，未出现明显文字或插画捷径。</td>
    <td width="50%"><img src="../assets/raise_pilot1000/sd35l_hands_failure.jpg" alt="SD3.5 Large 多人手部失败样本" width="100%"><br><b>SD3.5 Large，明显失败</b><br><code>air_pend_sd35l_02049786</code><br>俯拍多人手部出现手指数量、关节连接和肢体归属错误。</td>
  </tr>
  <tr>
    <td width="50%"><img src="../assets/raise_pilot1000/sd35m_amphitheater_good.jpg" alt="SD3.5 Medium 露天剧场样本" width="100%"><br><b>SD3.5 Medium，较好样本</b><br><code>air_pend_sd35m_00604142</code><br>场景类别、空间层次和自然光照基本可信。</td>
    <td width="50%"><img src="../assets/raise_pilot1000/sd35m_group_fusion_failure.jpg" alt="SD3.5 Medium 多人融合失败样本" width="100%"><br><b>SD3.5 Medium，明显失败</b><br><code>air_pend_sd35m_02044666</code><br>多人近景中脸部、头发和相邻人物边界发生融合。</td>
  </tr>
  <tr>
    <td width="50%"><img src="../assets/raise_pilot1000/zimage_church_good.jpg" alt="Z-Image 教堂室内样本" width="100%"><br><b>Z-Image，较好样本</b><br><code>air_pend_zimg_00602192</code><br>室内建筑结构、彩窗与光照协调，摄影外观较稳定。</td>
    <td width="50%"><img src="../assets/raise_pilot1000/zimage_text_failure.jpg" alt="Z-Image 纸面文字失败样本" width="100%"><br><b>Z-Image，明显失败</b><br><code>air_pend_zimg_02029149</code><br>纸面场景中出现大量不可读伪文字，应由 text shortcut/legibility QA 拒绝。</td>
  </tr>
</table>

因此，语义对齐通过不等于摄影自然度通过。后续 QA 至少要分开记录：

```text
semantic_match
photographic_naturalness
anatomy_integrity
text_or_watermark_shortcut
over_stylized_or_stock_aesthetic
```

## 6. 当前决定

1. 保留全部 1,000 张作为 pilot 原始输出，不因 aggregate cluster drift 直接删除单图。
2. 训练前根据 image-side cluster 计算 sample weights，降低过量 cluster 的采样概率。
3. 如果需要 unweighted balanced subset，再针对欠量 cluster 做小规模定向补采，而不是重新生成全部 1,000 张。
4. 在扩大规模前，先完成人工 QA schema 和一轮分层抽检，重点检查人物、手部、文字、室内混光及过度美学化。
