# Part 3 `text_to_image` 收口计划

版本：v1.0-draft  
日期：2026-07-26  
编号依据：`formation_history_computational_method_zh.md` 九类形成历史  
当前状态：13 个 model rows 与 3,900 accepted roots 总量已冻结；语义 summaries、整数 quota、prompts、现有池抵扣和正式生成待完成

## 1. 目标与边界

Part 3 只包含无父图像的首张模型生成图：

```text
parent image = none
initial event = model_to_digital_ai_generation
H = text_to_image
G = 1 everywhere
C = 0 everywhere
S = undefined（除非另建语义意图辅助标签）
```

img2img、reference-image generation、inpainting、outpainting 和 AI edit 不属于 Part 3。

Canonical 编号为 Part 3。现有 `part3` plan/config 与该编号一致；`history_label=text_to_image` 和既有数据身份不变。

## 2. 已冻结 roster 与数量

每个 parent model-coverage row 的正式额度是 300 个 accepted independent root-generation units。

| Parent row | Access | Accepted quota | 当前采集角色 |
|---|---|---:|---|
| R3GAN | open/local | 300 | mandatory |
| FLUX1-dev | open/local | 300 | mandatory |
| Stable Diffusion 3 | open/local | 300 | mandatory；SD3.5 Medium 150 + Large 150 |
| Qwen-Image | open/local | 300 | mandatory |
| Z-Image | open/local | 300 | mandatory |
| Imagen 4 | closed/API | 300 | mandatory |
| gpt-image-2 | closed/API | 300 | mandatory |
| Midjourney-V6 | closed/Web | 300 | mandatory |
| Z-Image-Turbo | open/local | 300 | mandatory；future held-out hint |
| StyleGAN-XL | open/local | 300 | mandatory；future held-out GAN hint |
| ProGAN | open/local | 300 | mandatory；older GAN hint |
| SD-v1.4 | open/local | 300 | mandatory；older diffusion hint |
| DALL-E 3 | closed/API | 300 | mandatory；older closed-model hint |
| **合计** |  | **3,900** | **13/13 rows 均需采集** |

Firefly Image5 已通过 `FH-SC-001` 只从 Formation History 移除，不改变上位 Provenance Chain 覆盖表。

`production` / `held-out` 目前只是 future evaluation metadata，不是已执行 split。所有记录继续为 `accepted_full_pool_pending_split` 或 `pending_split`。

## 3. 已冻结的 generation family / seed / lineage 合同

### 3.1 正式计数单位

- 每 row 必须有 300 个独立 root-generation units。
- 每个 unit 最多贡献一张 accepted image。
- 每个 unit 有独立的 `root_generation_unit_id`、语义 stratum、请求合同和 lineage group。
- 可控 seed 模型使用独立 seed；无 seed API/Web 模型以独立 request/root event 作为 unit。

### 3.2 Retry 与 replacement

- 技术 retry 保留原 unit ID、prompt/conditioning 和语义 cell，只增加 `attempt_index`。
- 同一 unit 的第一个通过结果可计 quota；其他 replay/siblings quota credit=0。
- 语义失败不得反复生成后挑最好；需要替换时，只使用生成前已注册、同 model × semantic stratum 的 reserve unit。
- 所有 request、response、失败、被拒图和 replacement chain 都要保留。

### 3.3 明确替代旧 seed-sweep 口径

旧文档中的 `75 prompt groups × 4 seeds = 300` 或 `38 groups × 8 seeds = 304` 不再作为正式 quota 的构造方式。seed sweep、canonical replay 和同 prompt 多候选只允许作为 diagnostic/audit，不能把相关 siblings 当作独立 roots。

## 4. 语义 target、quota 与 prompts

### Stage 1：人工确认 64 个 machine summaries

输入为 Part 1 K=64 machine summaries 和 381 个 review anchors。64/64 人工审核完成前：

```text
generation_prompt_eligible = false
quota_or_generation_authorized = false
```

人工审核逐 stratum 产出：

- canonical semantic definition；
- positive/negative examples；
- multimodal、拆分、合并或 diagnostic-only 状态；
- promptable / non-promptable / GAN-structural-N/A；
- subject、scene、activity、composition 与 risk tags；
- rare-stratum minimum eligibility。

### Stage 2：冻结 accepted-core target distribution

默认 generation target 固定使用人工审核后 K64 上的经验 RAISE/FiveK 约 61%/39% 分布。训练 sampler 可另行采用 50%/50% equal-source，但该训练/诊断替代不改变 Part 3 accepted-core quota。K64 weights 在人工 merge/split 后重新归一化并 hash。

### Stage 3：计算每 row 的 300 个整数 quota

1. 冻结 semantic weights × 300；
2. 使用 largest-remainder 得到整数 quota；
3. 不设置逐 model-row 的 rare semantic minimum；取整为 0 的 stratum 允许不生成；
4. 不可覆盖的 cells 标 `structural_NA`，不得伪造 prompt；
5. N/A 额度按冻结规则重分配，并生成 support-matched Real diagnostic subset；
6. 极低权重类别保留在语义盘点和 diagnostic 清单，待后续扩容；
7. 每 row 最终精确为 300。

### Stage 4：生成 prompts 与 units

- 每个 quota cell 先建立独立 content specifications，再转换为 model-specific prompt；
- 避免 13 rows 共享逐字相同模板或固定 prompt 前缀；
- prompt 不携带 split、dataset 或 label token；
- API/Web 模型保存实际 request、response 和返回 model slug；
- 最终 detector split 冻结后，才分配正式 prompt ownership，并冻结 3,900 primary units 与同-cell reserve units 的 manifests/hashes。

输出：

```text
part3_semantic_target_v1.json
part3_integer_quota_by_model_v1.json
part3_prompt_registry_v1.jsonl
part3_primary_generation_units_v1.jsonl
part3_reserve_generation_units_v1.jsonl
part3_generation_contract_v1.json
```

## 5. 现有 1,500 张 RAISE-guided pool

现有池覆盖 FLUX1-dev、Qwen-Image、Z-Image、SD3.5 Medium、SD3.5 Large。它是 development pool，不是 3,900 formal pool 的既成完成量。

当前正式 quota credit 仍为 0，必须完成：

```text
rights/version validation
  -> completed-output ledger reconciliation
  -> independent root-generation unit reconstruction
  -> file/hash/duplicate QA
  -> accepted output re-embedding
  -> frozen semantic quota cell matching
  -> formal credit ledger
```

两个计数口径需要显式对账：

- 之前基于完成输出：907 observed request groups，pre-QA 最大 credit 843；
- 当前本地 task-plan 重数：906 task-plan groups（179 + 180 + 181 + 183 + 183）。

906 与 907 不能静默覆盖。必须从 actual completed-output ledger 区分“计划任务组”和“真实完成请求组”。843 只是 pre-QA ceiling，不是最终 accepted 数。

SD3 parent row 最多接受 Medium 150 + Large 150；多余通过样本进入 development/replacement buffer，不增加 3,900 配额。

## 6. Formal execution

### Stage 0：核验 machine contract 编号

`data/configs/text_to_image_model_coverage_v1.json` 的 `part3` plan ID 与 canonical 编号一致。正式执行前只需显式写入 `research_part_number=3` 并运行 JSON 与 quota validation；不得改变 13 rows、3,900 quota 或历史数据身份。

### Stage 1：registry、rights 与 runtime pilot

- 13/13 rows 冻结 model/version/revision、hosting mode、runner/API/Web capture 与 rights snapshot；
- 每 row 运行 quota 外 pilot，冻结请求 recipe、retry limit 与 failure taxonomy；
- GAN rows 验证 latent/seed 独立性与 nearest-neighbor 审计能力。

### Stage 2：正式生成

- 最终 detector split、prompt ownership 和 primary/reserve manifests 已冻结；
- 只从冻结 primary manifest 执行；
- 每 unit 首个通过结果进入 candidate pool；
- 失败按原 unit retry 或同-cell preregistered reserve replacement；
- 禁止 best-of，保留全部 attempts。

### Stage 3：QA 与语义回验

- 文件/sidecar/response/hash/preview 完整；
- decoded-pixel duplicate 与目标冲突为 0；
- 人物、手、文字、结构、watermark 分字段 QA；
- accepted outputs 重新 embedding，按实际成图回验语义分布；
- semantic-only、low-complexity、frequency、memorization probes 只作诊断。

### Stage 4：formal credit 与 pending split

- 每 row 恰好 300 accepted independent roots；
- 输出 formal credit ledger 和 deficits ledger；
- parent roles 只保留 future hints；
- 全部样本继续 `pending_split`，直到跨 Part 联合 split 冻结。

## 7. 硬验收条件

- 13/13 rows 的 registry/version/rights 可审计；
- 每 row 300 independent roots，总计 3,900；
- SD3 Medium/Large 正式 credit 精确为 150/150；
- 每 unit quota credit ≤ 1，seed siblings/replays credit=0；
- 64 个 summaries 已人工批准，target/quota/prompt 全部有版本和 hash；
- accepted-output 语义回验完成；
- 906/907 差异从 completed ledger 闭环；
- 文件、manifest、duplicate、lineage 硬错误为 0；
- 所有记录保持 `pending_split`。

## 8. 本 Part 已确认决策

### P3-C1：语义 target distribution

**已确认：使用人工审核后 K64 上约 61% RAISE / 39% FiveK 的经验分布。** 50%/50% 只可作为有版本的训练 sampler/diagnostic alternative，不重定义 generation target。

### P3-C2：rare semantic minimum

**已确认：不设置逐 model-row 的 rare semantic minimum。** 所有 quota 按冻结语义权重通过 largest-remainder 分配；取整为 0 的 stratum 允许不生成。极低权重类别保留在语义盘点和 diagnostic 清单，待后续扩容。GAN 或模型结构不支持的 cell 标 `structural_NA`。

其余核心口径已经冻结：13 rows、每 row 300、总计 3,900、SD3 150/150、独立 root-generation units、无 best-of、全部 pending split。
