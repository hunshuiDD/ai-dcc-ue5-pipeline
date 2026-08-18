# 中文用户手册

语言 / Language: [English](user_manual.md) | **[中文](user_manual.zh-CN.md)**

本手册对应仓库当前的离线首版。它说明如何运行规则、查看报告、准备 Blender/UE5 宿主验收以及处理修复计划；不会把未执行的宿主操作描述成已完成。

## 1. 使用前准备

- 离线检查需要 Python 3.10 或更高版本；首版核心逻辑使用标准库，不要求额外 Python 依赖。
- 真实导出需要目标 Blender 版本和可用的 FBX 导出器。
- 真实导入和资产属性扫描需要目标 UE5 Editor 的 Python 环境。
- `ue5/Content/EditorUtilities/` 中的 `.uasset` 当前是文本占位说明，需要在目标 UE5 Editor 中重新创建后才能作为 Editor Utility 资源使用。

## 2. 离线快速开始

在仓库根目录执行：

```text
python -B -m unittest discover -s tests -v
```

测试会覆盖：

- metadata/report 契约和边界校验；
- desktop/mobile 平台规则；
- Blender metadata bundle 和规则入口；
- UE5 导入文件对发现、报告和 CSV 桥接；
- 修复计划不会静默写入；
- AI 解释不依赖 Blender/UE5，也不修改资产；
- Python 源码 AST 检查。

另外，已有的跨 DCC 子模块可在其目录下运行：

```text
python -B -m dcc_export_tool.tests.test_offline
```

## 3. 查看示例和生成报告解释

仓库提供两组最小样例：

- `examples/valid_asset/`：规则层通过的合法输入和报告；
- `examples/invalid_asset/`：包含超预算和纹理问题的输入和报告。

直接生成面向美术的中文解释：

```text
python -B -m ai_tools.explain_report examples/invalid_asset/validation_report.json
```

也可以从标准输入读取 JSON：

```text
type examples\invalid_asset\validation_report.json | python -B -m ai_tools.explain_report
```

解释结果只整理 report 已有的 `severity`、`rule_id`、当前值、期望值和处理级别。它不会自行增加“已导入”“已编译”“视觉正确”之类的结论。

## 4. Blender 工作流

### 4.1 安装和启用

1. 在仓库根目录执行 `python -B tools/package_blender_addon.py`。
2. 在 Blender 的 `Edit > Preferences > Add-ons > Install...` 中选择
   `dist/Art_Pipeline_Toolkit_Blender.zip`。
3. 启用 `Art Pipeline Toolkit - DCC Export and Validation` 并保存偏好设置。
   不要把 `DccTool/dcc_export_tool/` 再安装为第二个 Blender 插件；ZIP 已经内置
   `shared` 和报告桥接运行时。
4. 打开 3D View 右侧栏的 `Pipeline` 标签，填写资源名、输出根目录、可选规则配置和导出格式。
5. 3ds Max/Maya 如需独立使用，仍按 `DccTool/dcc_export_tool/README.md` 的说明加载对应适配器。

当前插件的宿主 API 采用延迟导入。能在 Python 中导入包，只说明模块边界没有强依赖 `bpy`，不代表 Blender UI 已经完成验收。

### 4.2 预检和 metadata

1. 打开真实 `.blend`，确认选择对象、集合、材质槽和 UV 与预期一致。
2. 点击 `Validate`：只运行命名、变换、mesh/material/skeletal 等初步检查，并更新面板摘要；不会写入 metadata、JSON 或 CSV 文档。
3. 点击 `Preview Fixes`：查看 `fix_asset.py` 生成的修复计划。它只展示 `from/to` 和操作类型，不会直接修改 Blender 资产；复杂问题必须人工确认。
4. 先处理 `error`，再逐项判断 `warning` 是否符合项目规范。
5. 需要详细交接材料时点击 `Export Documents`：在 `<asset_name>` 输出文件夹中，按对象原名写入 `<object_name>.metadata.json`、`<object_name>.validation_report.json` 和 `<object_name>.validation_report.csv`。即使存在 `error`，也可以导出报告供人工审阅。
6. 只需要物体文件时点击 `Export Objects Only`：它沿用当前对象范围和选中的 FBX/OBJ/glTF/USD 格式，只调用 Blender exporter，不写入 metadata、JSON report 或 CSV。
7. 需要导出真实资产和文档时点击 `Export`：存在 `error` 会阻断真实导出；通过后才调用 Blender exporter，并按文档开关写入文件。
8. 确认真实 FBX 路径使用对象原名，且与 metadata 中的 `export_file` 一致。
9. 重新打开或导入 FBX，确认对象没有丢失、材质槽可追溯、坐标和变换符合预期。

重要：`write_export_bundle()` 只生成 metadata，不会伪造 FBX。`export_selected_fbx()` 只有在真实 Blender Python 环境中调用时才会导出 FBX。

### 4.3 Blender 偏好设置规则编辑器

打开 `Edit > Preferences > Add-ons`，展开 `Art Pipeline Toolkit`，即可在插件偏好设置中快速调整：

- 命名、变换、网格、材质和骨骼验证类别的开关；
- 命名前缀、缩放容差、静态网格/骨骼网格/材质预算；
- `Preview Fixes` 显示的修复意见和 `fix_level`。

点击 `Reset Rule Preferences` 可以恢复插件内置默认值。偏好设置保存在 Blender 用户偏好中；
当 3D View 的 `Rule Config` 为空时，下一次 `Validate`、`Preview Fixes`、`Export Documents`
或 `Export` 会使用这些设置。若场景面板指定了外部 JSON，则外部 JSON 优先，不会被偏好设置覆盖。
这些设置只改变规则和修复计划预览，不会直接修改 Blender 资产，也不会自动保存 Blender 用户偏好。

默认的 **Armature Prefix** 为空，因此 Blender 不要求骨架对象使用 `RIG_` 前缀。已保存过
旧 `RIG_` 偏好设置的用户，可以清空该字段，或点击 **Reset Rule Preferences** 恢复新默认值。

结果栏固定显示六行，但会保留全部问题；可以使用鼠标滚轮或右侧滚动条查看后续内容。

### 4.4 细分导出设置

- `Object Scope`：选择当前选中对象或整个场景；`Include Children` 控制是否递归包含子对象。
- `Document Output`：分别控制 metadata JSON、validation JSON 和 CSV 是否写出；至少选择一项才能执行 `Export Documents`。
- `Export Objects Only`：只导出当前选中的 FBX/OBJ/glTF/USD 物体文件，跳过所有文档写入。
- `FBX Options`：控制选中对象、单位缩放、叶骨骼、网格修改器、自定义属性和动画烘焙。
- `OBJ Options`：控制选中对象、材质、UV、法线和三角化。
- `glTF Options`：控制 GLB/分离 glTF、材质、骨骼、Morph Target 和动画。
- `USD Options`：控制选中对象、材质、UV、法线和动画。

界面设置会传递给对应 Blender exporter。`Asset Name` 只作为输出文件夹名；文件、metadata/report/CSV 和 Blender 对象不使用它重命名。单对象使用原对象名，多对象合并导出使用第一个对象名加数量后缀。不同 Blender 版本没有的可选参数会被跳过，最终 FBX/glTF/USD 内容仍需在目标 Blender 和 UE5 中人工检查。

## 5. UE5 工作流

### 5.1 导入前发现

`ue5/Python/import_assets.py` 的 `discover_export_pairs(input_dir)` 会递归查找 Blender 导出包中的 FBX：

- FBX 位于 `<asset_root>/fbx/` 时，在 `<asset_root>/` 查找同名
  `<file_stem>.metadata.json`，与 Blender 的输出路径保持一致；
- 缺少 metadata 时返回 `metadata.missing` error，而不是静默跳过；
- 这一步只做文件发现，不会导入资产。

### 5.2 导入和复检

#### Editor Utility Widget 初始化

在 UE5 中启用 `Python Editor Script Plugin` 和 `Editor Scripting Utilities`，然后在
`Edit > Project Settings > Plugins > Python > Additional Paths` 中加入仓库根目录：

```text
<你的本地仓库根目录>
```

重启 Editor 后，在 Widget 的 `Event Construct` 上添加 `Execute Python Script` 节点，
为节点建立 `StatusText`、`SummaryText`、`ResultsText` 三个 String 输出，并执行：

```python
from ue5.Python.editor_bridge import initialize

result = initialize()
StatusText = result["status"]
SummaryText = result["summary"]
ResultsText = result["result_text"]
```

`Discover Exports` 使用 `discover_exports(ExportRoot)`；`Import Ready Assets` 使用
`import_ready_assets(ExportRoot, Destination)`；`Open Report` 使用
`open_reports(ExportRoot)`；`Generate Repair Plan` 使用
`generate_repair_plan(ExportRoot)`。每个按钮都把返回字典中的三个文本字段写入对应
Text Block。`ResultsText` 应位于 Scroll Box 内并启用自动换行；状态和结果使用不同控件。

当前发现器已经与 Blender 输出保持一致：FBX 位于 `<asset_root>/fbx/`，同名 metadata
位于 `<asset_root>/`。早期带不同 `RIG_` 文件名前缀的旧导出包需要重新导出；不应据此
再增加第二套当前命名规则。

1. 将仓库根目录、`shared/` 和 `ue5/Python/` 放入 UE5 Editor Python 可访问的路径。
2. 在目标 UE5 版本中加载 `import_assets.py`，确认 `unreal` 模块可用。
3. 先审阅发现结果，再对 `ready` 的文件调用 `import_asset_tasks()` 创建导入任务。
4. 在 Content Browser 中检查 Static Mesh/Skeletal Mesh 类型、导入选项、材质槽、骨骼、Morph Target 和纹理设置。
5. 对真实导入资产运行 `scan_imported_assets()`，保存 UE5 日志、资产路径和人工检查结果。
6. 重新用 metadata 和平台配置生成 report，确认资产名、平台和问题与 UE5 实际状态一致。

`import_asset_tasks()` 在没有 UE5 Editor Python 环境时会明确报错。离线环境中可以使用 `scan_assets.report_from_metadata_file()` 根据 metadata 生成确定性 report，但这不等于扫描了真实 UE5 资产。

### 5.3 JSON/CSV 报告

报告通过 `ue5/Python/report_bridge.py` 读写：

- `load_report(path)`：读取并校验 JSON；
- `save_report(report, path)`：校验后保存 JSON；
- `save_report_csv(report, path)`：把 issue 平铺成便于审核的 CSV。

JSON 是完整事实来源，CSV 是查看和交接格式。报告中的 `passed` 只表示没有确定性 `error`。
`editor_bridge.open_reports()` 会把报告摘要、每条 issue、current/expected 和 fix level
格式化为多行文本，供 Widget 的滚动 `ResultsText` 显示；它不会修改报告或 UE 资产。

## 6. 修复计划和人工批准

纹理、材质和其他复杂资产问题默认先输出计划，不直接写入：

```text
plan_texture_fixes(texture_records)
    → asset
    → changes.from / changes.to
    → reason
    → fix_level
```

处理步骤：

1. 逐项检查 `from` 和 `to` 是否符合纹理角色；
2. 特别确认 Normal、Roughness、Metallic、AO、Mask 等数据贴图不会被误设为 sRGB；
3. 人工决定是否接受；
4. 在 UE5 中手动应用或调用经过明确批准的宿主工具；
5. 保存资产后重新扫描，比较修复前后报告。

`apply_texture_fixes()` 当前会拒绝未批准的写入，并把真实 UE5 属性修改保留为人工宿主任务。骨骼绑定、材质视觉结果、动画、真实导入兼容性和性能问题同样不能只依赖 AI 建议。

## 7. 生成项目手册

`ai_tools/generate_manual.py` 提供 `build_manual(report, project_name)`。它从 report 生成确定性的 Markdown 手册，不连接网络、不加载宿主 API。可以在自己的 Python 脚本中调用：

```python
import json
from pathlib import Path

from ai_tools.generate_manual import build_manual

report_path = Path("examples/invalid_asset/validation_report.json")
report = json.loads(report_path.read_text(encoding="utf-8"))
manual = build_manual(report, "Pipeline Demo")
Path("local_reports/pipeline_demo_manual.md").parent.mkdir(parents=True, exist_ok=True)
Path("local_reports/pipeline_demo_manual.md").write_text(manual, encoding="utf-8")
```

这个生成器只会引用报告字段，并在手册中保留人工验收边界。

### 7.1 可选 DeepSeek-V4-Flash 报告解释

本地确定性解释器不需要 Key。需要模型生成解释时，在启动工具的终端或环境中设置
`DEEPSEEK_API_KEY`；不要把 Key 写进仓库、报告或 `.blend` 文件。Windows PowerShell 临时会话示例：

```powershell
$env:DEEPSEEK_API_KEY = "your_deepseek_key_here"
python -B -m ai_tools.deepseek_responses examples/invalid_asset/validation_report.json
```

默认模型是 `deepseek-v4-flash`，默认地址是 `https://api.deepseek.com/responses`。只有确实
需要切换兼容模型时，才在调用前设置 `ART_PIPELINE_DEEPSEEK_MODEL`。如需使用受信任、兼容
Responses API 的中转站，请在调用前设置其 HTTPS API 根地址：

```powershell
$env:ART_PIPELINE_DEEPSEEK_BASE_URL = "https://relay.example.com"
```

客户端会自行拼接 `/responses`，拒绝非 HTTPS 或 URL 中含账号信息的地址，也不会回退调用
`/chat/completions`。请先确认中转站支持 Responses API，并接受其隐私、留存和计费策略。旧的
`OPENAI_API_KEY`、`ART_PIPELINE_OPENAI_MODEL` 和 `ART_PIPELINE_OPENAI_BASE_URL` 仅保留作
兼容回退。客户端只将字段白名单、已脱敏本机路径的 report 摘要发送到服务端；返回文本只保留在
内存中，不会写入 report 或资产。每次调用都可能产生 API 费用。

需要在 UE5 Editor Utility Widget 中使用时，必须在启动 Editor **之前**设置环境变量。新增一个
**AI Explain Report** 按钮，并在 `Execute Python Script` 节点中执行：

```python
from ue5.Python.editor_bridge import ai_explain_report

result = ai_explain_report(ExportRoot)
StatusText = result["status"]
SummaryText = result["summary"]
ResultsText = result["result_text"]
```

该操作只在 `ExportRoot` 中恰好有一份合法 report 时才会调用 API；没有 report 或有多份 report
时会先阻断，不会产生网络请求。此时应先选择或单独放置要解释的导出目录。

### 7.2 Blender AI 解释

Blender 的 **Art Pipeline Toolkit** 区新增 **AI Explain** 按钮。它会重新执行与
**Validate** 相同的内存确定性检查，只把字段白名单和已脱敏路径后的 report 摘要发送给
DeepSeek，并把解释显示在现有可滚动的 **Result** 列表中。该操作不会创建 metadata、JSON、CSV
或物体导出文件，也不会修改 Blender 数据。

请在启动 Blender 前设置 `DEEPSEEK_API_KEY`。每次点击都会发起一次付费网络请求；应先确认对象
范围和规则配置就是希望解释的内容，再点击按钮。

## 8. 常见问题判断

| 现象 | 应先检查什么 | 是否可以仅凭离线结果关闭问题 |
|---|---|---|
| `metadata.schema` | 必填字段、类型和对象统计 | 可以确认输入契约问题；不能证明真实 DCC 场景正确 |
| `metadata.missing` | FBX 与同名 `.metadata.json` 是否成对 | 可以确认文件对缺失；补齐后仍需人工打开 FBX |
| `mesh.triangles.exceeded` | 当前对象三角形和目标平台阈值 | 可以确认规则结果；减面质量需要人工判断 |
| `texture.size.exceeded` | 纹理尺寸、用途和平台配置 | 可以确认尺寸问题；最终画质和压缩结果需要宿主验收 |
| 材质/骨骼/动画异常 | UE5 实际资产属性、编译日志和视口结果 | 不可以，仅能生成待确认建议 |

## 9. 最终人工验收清单

- [ ] 记录 Blender/UE5 版本、插件和 exporter 状态；
- [ ] 保存一份合法 report 和一份阻断 report；
- [ ] 确认真实 FBX 存在、可打开、对象和材质槽未丢失；
- [ ] 确认 UE5 导入选项、资产路径、材质槽、骨骼和纹理设置；
- [ ] 审阅并批准所有 repair/material plan；
- [ ] 保存修复前后报告、日志和必要截图；
- [ ] 对视觉质量、材质编译、骨骼/动画和性能做人工结论；
- [ ] 最终记录区分“已实现”“离线已验证”“宿主已验证”和“待人工处理”。

详细清单见 [总体框架人工验收清单](MANUAL_ACCEPTANCE_OVERALL.md)。

相关文档：[中文架构文档](architecture.zh-CN.md) / [English architecture](ARCHITECTURE.md) · [规则参考](rule_reference.md) · [AI 边界](AI_BOUNDARY.md)
