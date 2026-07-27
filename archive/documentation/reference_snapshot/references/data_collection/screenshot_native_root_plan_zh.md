# Digital Screenshot Capture Root Concrete Plan v1

计划版本：2026-07-02  
适用项目：AIGC Detection / Provenance chain  
状态：root 类型冻结版；定义 `digital_to_digital_screenshot_capture` 作为 controlled root 和 verified_partial realism root 的采集、注册、QA 和 split 规则。

## 0. 这份计划的作用

本文件只定义一类 root：

```text
digital_to_digital_screenshot_capture
```

它对应的是：一个原本不是图像文件的数字界面、数字页面、应用窗口或系统显示内容，第一次通过操作系统、浏览器、手机或应用截图机制变成图像文件。

本文件把 screenshot root 分成两条线：

| track | label_status | 是否进入 public controlled train core | 典型来源 |
|---|---|---:|---|
| controlled screenshot root | `controlled_complete` | 是 | 自制网页、自制文档、自控 app/mock、项目自有微信/QQ账号与自制内容 |
| open/common-site screenshot root | `verified_partial` | 否 | 常用网站、真实公开页面、第三方 app 页面截图 |

`verified_partial` 截图可以用于 realism evaluation / challenge evaluation，但不能混入 `500k` public controlled train core。

你前面说的 `uncertain`，在本 protocol 里不另建新标签，统一落到 `verified_partial`。原因是这类样本通常能确认“截图这一步确实发生了”，但不能确认页面背后更早的完整来源链，也不一定总能公开再分发。

本文件不处理：

1. 真实相机拍摄 root。
2. AI-first root。
3. `digital_to_digital_file_export` root。
4. 已有图像文件的二次截图 child。
5. platform 回传图像。
6. screen / print / scanner recapture。

## 1. 顶层定义冻结

`digital_to_digital_screenshot_capture` root 的定义固定为：

> 由可控数字界面直接截图得到的第一代图像文件；截图前不存在同一视觉内容的上游图像文件父样本。

顶层标签固定为：

```json
{
  "initial_digital_event": "digital_to_digital_screenshot_capture",
  "last_acquisition_event": "digital_to_digital_screenshot_capture",
  "chain_events": [],
  "label_status": "controlled_complete"
}
```

这里 `initial_digital_event` 和 `last_acquisition_event` 都是 `digital_to_digital_screenshot_capture`，因为这个 root 的第一次数字成像动作就是截图。

如果截图内容来自常用网站或第三方 app 页面，且我们只能验证“截图动作”和“采集路径”，不能完全控制或重放页面内容，则标签改为：

```json
{
  "initial_digital_event": "digital_to_digital_screenshot_capture",
  "last_acquisition_event": "digital_to_digital_screenshot_capture",
  "chain_events": [],
  "label_status": "verified_partial"
}
```

这里的 `verified_partial` 具体表示：

1. 已验证事实：
   - 截图 acquisition 确实发生
   - 截图路径、设备、时间、文件 hash 可记录
   - 当前 detector-facing 图像文件可审计
2. 未验证或只部分验证事实：
   - 页面更早的生成历史
   - 页面中素材的完整上游 provenance
   - 页面内容是否允许图像文件级公开再发布

## 2. 什么算 Screenshot Root

下列情况计入本 root 类型：

1. 自制网页在真实浏览器或系统窗口中显示，然后用 OS native screenshot 截图。
2. 自制 app / dashboard / form / chat mockup 在屏幕上显示，然后截图。
3. 自制文档、表格、幻灯片在 viewer 中打开后截图，而不是走 export/render。
4. 手机系统界面、设置页、相册外壳、浏览器页面、可控 app 页面截图。
5. 浏览器 viewport 或全屏窗口截图，只要截图机制是被记录的截图 acquisition，而不是 renderer export。
6. 微信 / QQ 中由项目自有账号、测试群、测试联系人和自制内容构成的页面截图。
7. 常用网站或第三方 app 页面截图，但这类只能进入 `verified_partial`，除非页面内容与发布权利完全可控。

实操口径：

1. 开放网页、新闻页、公共 app 页面、商品页、论坛页、地图页、视频播放器壳层截图，都可以采。
2. 这类样本默认不写成 `controlled_complete`，即使截图动作本身完全可控。
3. 如需对外发布，必须额外核查 rights；rights 不清晰时只发布 manifest/hash/内部评测记录。

### 2.1 detector-facing 画面边界规则

screenshot root 的 detector-facing 资产默认采用 **content-only** 口径，而不是把整块设备/浏览器/桌面 chrome 一起交给模型。

这里明确区分两类界面元素：

1. **语义内容 UI**
   - 页面自身导航栏
   - app 自身消息列表、输入框、卡片、按钮、页签
   - 文档 viewer 内部内容区和 viewer 自身属于任务语义的工具区
2. **非语义 UI chrome**
   - 浏览器标签栏、地址栏、书签栏、浏览器窗口边框
   - 桌面标题栏、关闭/最小化按钮、Dock、任务栏、桌面壁纸边缘
   - 手机状态栏中的时间、电量、信号、运营商、通知图标
   - 手机底部 home indicator / navigation bar / gesture bar
   - 临时通知 banner、系统悬浮提示

规则固定为：

1. detector-facing screenshot root 默认必须去掉 **非语义 UI chrome**。
2. 页面或 app 自身的内容型 UI 可以保留，因为它属于被截图对象本身。
3. 浏览器 tabs / address bar、手机状态栏、桌面 taskbar 这类全局外壳，视为 screenshot shortcut 风险，不应进入 detector-facing root。
4. 若某个截图路径只能稳定产出带有不可避免全局 chrome 的文件，而无法在保存 detector-facing 文件前完成 content-only capture，则该路径不进入 `controlled_complete` production 主路径。
5. 这类无法避免 chrome 的路径可以保留为：
   - audit-only
   - feasibility-only
   - 或 `verified_partial` realism 观察样本
   但不应主导 controlled screenshot root。

## 3. 什么不算 Screenshot Root

下列情况不计入本 root 类型：

1. 已有 camera photo、AI-generated image 或 export image 再截图。
   - 这些是 child：父 root 不变，新增截图 acquisition。
2. Playwright / Chromium 直接把 HTML 渲染导出为 JPEG/PNG。
   - 如果没有真实截图 acquisition，应计入 `digital_to_digital_file_export`。
3. AI 平台界面截图当作 AI root。
   - 顶层应是 `model_to_digital_ai_generation`，截图只能作为 child 或 audit 证据。
4. 平台下载、聊天接收、网盘下载后的文件。
   - 这些属于 platform/audit 工作流，不是截图 root。
5. 屏幕翻拍。
   - 这属于 `digital_to_physical_screen_display -> physical_to_digital_camera_recapture`。

## 4. Controlled Root 总量与后置 Split

按照全局后置 split 规则，Screenshot roots 先只冻结总量，不在本文件内提前按 OS / device / screenshot path 划分 train / validation / controlled_test。

| 项目 | digital_to_digital_screenshot_capture roots | 说明 |
|---|---:|---|
| root 总量 | 6900 | 只统计 root，不统计任何派生图 |
| 8:1:1 train target | 5520 | root 集齐后统一后置分配 |
| 8:1:1 validation target | 690 | root 集齐后统一后置分配 |
| 8:1:1 controlled_test target | 690 | root 集齐后统一后置分配 |

这个数量故意小于 camera、AI-generated 和 born-digital export。Screenshot root 的作用是覆盖直接数字截图来源，不是替代 platform、recapture 或文件 export 分支。

## 5. Controlled Screenshot Root 来源类别

进入 public controlled root pool 的 screenshot roots 至少覆盖以下来源类别：

| source family | root 总量 | 说明 |
|---|---:|---|
| `browser_self_authored_page_screenshot` | 1380 | 自制 HTML 页面在浏览器中显示后截图 |
| `desktop_app_window_screenshot` | 805 | 自制或可控桌面窗口、dashboard、表单、设置页 |
| `document_viewer_screenshot` | 805 | 文档、PDF、表格、幻灯片在 viewer 中截图 |
| `mobile_ui_screenshot` | 1035 | 手机浏览器、设置页、相册外壳、可控 app/mock 页面截图 |
| `wechat_qq_controlled_screenshot` | 1610 | 微信/QQ 桌面客户端自带截图工具；测试账号、测试群、测试联系人、自制聊天/文件/页面内容截图 |
| `communication_mock_screenshot` | 575 | 自制聊天、通知、社交帖 mockup 截图，不依赖真实平台 |
| `map_chart_terminal_screenshot` | 690 | 自制图表、地图 mock、终端/代码/日志界面截图 |
| 合计 | 6900 | controlled screenshot roots |

最终 split 后置生成时，必须按 source family、source instance、设备路径、账号/测试群、OS/software version 做分层抽样，避免 root lineage 泄漏。

## 6. Verified-Partial 常用网站截图池

常用网站截图可以做，但单独放入 `verified_partial` realism/evaluation pool，不计入上面的 `6900` controlled screenshot roots，也不进入 `8:1:1` public controlled split。

建议先冻结为一个小规模 realism pool：

| verified_partial 来源 | 数量 | 说明 |
|---|---:|---|
| search / portal / encyclopedia pages | 300 | 搜索页、门户页、百科页等公开页面 |
| news / article pages | 300 | 新闻、博客、文章页；注意版权与发布限制 |
| e-commerce / product pages | 300 | 商品列表、商品详情、评价区等 |
| social / forum public pages | 300 | 公开帖子、评论、话题页；不采集私信和账号隐私 |
| map / weather / finance / utility pages | 200 | 地图、天气、行情、工具类页面 |
| video / media platform public pages | 200 | 视频详情页、播放页外壳；不采集受限内容 |
| 合计 | 1600 | `verified_partial`，不进入 public controlled train core |

这些样本的 verified 字段只包括：

```text
initial_digital_event = digital_to_digital_screenshot_capture
last_acquisition_event = digital_to_digital_screenshot_capture
screenshot device / OS / browser / app path
capture timestamp
source URL or app page reference when legally recordable
output hash
decoded pixel hash
```

这些样本不能断言页面背后所有内容的完整 provenance，也不能默认可公开再发布。若版权或平台条款不允许发布图像文件，则只发布 manifest、hash、采集 recipe 或内部评估使用。

## 7. 截图路径冻结

每个截图 root 必须记录截图 acquisition path：

| path family | 例子 | 记录字段 |
|---|---|---|
| `macos_native_screenshot` | macOS screenshot / selected window / full screen | OS version、display scale、capture mode、output format |
| `windows_native_screenshot` | Windows Snipping Tool / Print Screen | OS version、display scale、capture mode、output format |
| `ios_native_screenshot` | iPhone hardware button screenshot | device model、iOS version、display scale、orientation |
| `android_harmony_native_screenshot` | Samsung / Huawei / Xiaomi native screenshot | device model、OS version、display scale、orientation |
| `wechat_desktop_builtin_screenshot` | WeChat desktop client built-in screenshot tool | app version、OS version、capture mode、window mode |
| `qq_desktop_builtin_screenshot` | QQ desktop client built-in screenshot tool | app version、OS version、capture mode、window mode |
| `browser_viewport_capture` | browser screenshot extension or controlled browser capture | browser/version、viewport、DPR、capture method |

Playwright 只有在被明确记录为 screenshot acquisition path 时才可进入本 root；如果它只是无头渲染导出 HTML，则应回到 `digital_to_digital_file_export`。

### 7.1 UI chrome 去 shortcut 规则

所有 screenshot root path 统一遵守：

1. 浏览器类截图：
   - detector-facing 资产默认只保留网页 viewport / content pane
   - 不保留 tab strip、address bar、bookmark bar、browser frame
2. 桌面窗口类截图：
   - detector-facing 资产默认不保留 title bar、window controls、Dock、taskbar
   - 若任务语义只关心窗口内部内容，则只保留 content pane
3. 手机类截图：
   - detector-facing 资产默认不保留 status bar、battery/time/carrier icons、home indicator、navigation bar
   - app 自身页面内容可以保留
4. viewer / dashboard / chat mock 类截图：
   - 保留任务语义相关的 app 内部界面
   - 去掉设备或系统级外壳
5. 若某条路径能直接做 region capture、viewport capture 或 save-before-export content crop，则优先使用这种路径。
6. 若某条路径只能给出 full-screen/full-window 且稳定带有全局 chrome，则不作为 controlled screenshot root 的主 production 路径。

### 7.2 截图 root 格式口径

截图 root 以截图工具的原生输出为准：

1. 如果截图工具可直接保存 JPEG，production 优先保存 JPEG。
2. 如果系统或应用截图路径只能稳定输出 PNG，PNG 仍是 root，不强行转 JPEG 后冒充 root。
3. PNG screenshot root 后续转 JPEG 只能作为 child，记录 `digital_recompression` 或等价格式转换事件。

这里同样固定的是“首个可控 detector-facing 图像文件”。如果系统 native 截图天然产出 PNG，则 PNG 就是 root；事后统一转 JPEG 只是 child，不得反写 root 口径。

## 8. 每个 Root 必须记录的字段

```json
{
  "sample_id": "screenshot_root_000001",
  "split": "train",
  "source_family": "browser_webpage_screenshot",
  "source_instance_id": "ui_src_000001",
  "source_package_hash": "sha256:...",
  "screenshot_path_id": "macos_native_screenshot_v1",
  "capture_mode": "selected_region | viewport_content | pre_save_content_crop | full_window_audit_only",
  "ui_chrome_policy": "content_only_required",
  "nonsemantic_ui_chrome_present": false,
  "page_or_app_context": "self_authored | controlled_wechat_qq | common_site_verified_partial",
  "output_asset_hash": "sha256:...",
  "decoded_pixel_hash": "sha256:...",
  "initial_digital_event": "digital_to_digital_screenshot_capture",
  "last_acquisition_event": "digital_to_digital_screenshot_capture",
  "chain_events": [],
  "registry_refs": {
    "tool_ids": ["screenshot_tool_registry_id"],
    "device_ids": ["display_or_device_registry_id"],
    "rights_record_ids": ["rights_self_authored_001"]
  }
}
```

对于 `verified_partial` 常用网站截图，必须额外记录：

```json
{
  "source_url_or_app_ref": "https://example.com/page or app_page_ref",
  "captured_at_local": "YYYY-MM-DDTHH:MM:SS+08:00",
  "verified_fields": [
    "initial_digital_event",
    "last_acquisition_event",
    "screenshot_path_id",
    "output_asset_hash",
    "decoded_pixel_hash"
  ],
  "unknown_fields": [
    "upstream_content_provenance",
    "source_page_generation_history"
  ]
}
```

## 9. Split 隔离规则

1. 同一 `source_instance_id` 不得跨 split。
2. 同一 UI mock/template seed group 不得跨 split。
3. 同一 document/viewer source package 不得跨 split。
4. 同一 screenshot root 的后续 child 必须继承父 split。
5. 未在 train 中出现的 OS/device/browser 路径可以作为 `held_out_analysis_tag`，但不在本文件内直接决定 split。
6. 微信/QQ controlled 样本中，同一测试账号、测试群、测试联系人组合不得跨 split。
7. `verified_partial` 常用网站截图不进入 train/validation/controlled_test split，只进入 natural/open-web realism evaluation 或内部 challenge pool。

## 10. QA 规则

每个 screenshot root 必须通过：

| 检查项 | 验收条件 |
|---|---|
| source package 可复验 | 自制页面/文档/UI 源可重新生成或审计 |
| screenshot path 可解析 | registry 中有 OS/device/tool/version |
| output hash 可复算 | SHA-256 一致 |
| decoded pixel hash 可复算 | 一致 |
| detector-facing metadata 干净 | 无路径、用户名、真实账号、敏感窗口信息 |
| nonsemantic UI chrome 去除 | 无浏览器标签栏/地址栏、无桌面标题栏/任务栏、无手机状态栏/手势条，除非明确 audit-only |
| 画面无私密信息 | 不含真实聊天、真实邮件、真实账号、真实地理住址 |
| split 合法 | 无 source/template/device holdout 泄漏 |
| verified_partial 权利标记 | 对常用网站截图标明是否可公开发布图像文件 |

## 11. 与下游链路的衔接

Screenshot root 后续可以进入当前冻结的六类低依赖派生：

1. `digital_recompression`，当前数量表只冻结 JPEG q90/q75/q50。
2. `resize_or_crop`。
3. `manual_local_retouch`。
4. `local_ai_edit`。
5. `splicing_or_compositing`。
6. `global_ai_regeneration`。

如果已有 image root 被再次截图，则不能新建 screenshot root；必须作为 child 样本记录，父 root 和原始 `initial_digital_event` 不变。
