# ai-dcc-ue5-pipeline

一个离线优先、由 AI 辅助的 DCC 到 UE5 美术资产流水线工具包。

语言 / Language: [English](README.md) | **[中文](README.zh-CN.md)**

```text
DCC 资产预检
  → 规范化导出
  → FBX + metadata sidecar
  → UE5 导入
  → 引擎侧复检
  → JSON / CSV 报告
  → AI 解释与交接手册
  → 复杂行为由人工验收
```

项目的事实来源是确定性的规则和结构化报告。AI 只解释已有证据，不直接修改资产。

此公开快照包含 Blender 插件、UE5 Editor Utility Widget 的 Python 工作流，以及 UE 5.8 C++ 编辑器插件源码（`plugin/ArtPipelineTools/`）。
两端 Python 验证器实现的确定性检查见[规则参考](docs/rule_reference.md)。

## 仓库结构

```text
ai-dcc-ue5-pipeline/
├─ blender_addon/art_pipeline_toolkit/  # Blender 规则、操作入口和 UI 桥接
├─ ue5/                                 # UE5 Python、配置和 Editor Utility 占位说明
├─ plugin/ArtPipelineTools/             # UE 5.8 C++ 编辑器插件：规则库、资源审查、导入检查、管线 Tab
├─ shared/                              # metadata/report 契约、Schema 和平台阈值
├─ ai_tools/                            # 报告解释和手册生成
├─ agent-operation-safety/               # Agent 工具层路径、命令、网络与审计护栏
├─ tests/                               # 无宿主依赖的离线测试
├─ examples/                            # valid/invalid 示例
├─ docs/                                # 中英文架构、手册和人工验收文档
├─ DccTool/dcc_export_tool/             # 宿主执行层和可复用的跨 DCC 兼容子模块
├─ README.md
├─ README.zh-CN.md
├─ CHANGELOG.md
└─ LICENSE
```

Blender 用户之后只安装并启用一个插件：`blender_addon/art_pipeline_toolkit/`。
它自己拥有合并后的 Blender 面板、`operators/validate_asset.py` 规则检查、
`operators/fix_asset.py` 修复计划预览、人工触发的 DeepSeek 解释、按原对象名导出的
FBX/OBJ/glTF/USD 以及 metadata/JSON/CSV 报告写入。`DccTool/dcc_export_tool/` 保留为内部跨 DCC
后端和 Max/Maya 适配器，不再声明第二个 Blender 插件入口。

在 `Edit > Preferences > Add-ons` 的插件偏好设置中，可以快速调整确定性验证类别、
命名前缀、预算阈值以及只读修复意见。3D View 中指定的外部 `Rule Config` 优先级更高。

## 快速开始

项目的离线部分需要 Python 3.10 或更高版本。在仓库根目录运行：

```text
python -B -m unittest discover -s tests -v
```

只重复运行安全框架测试：

```text
python -B -m unittest discover -s agent-operation-safety/test_cases -v
```

解释一份示例报告：

```text
python -B -m ai_tools.explain_report examples/invalid_asset/validation_report.json
```

使用可选的 DeepSeek-V4-Flash 报告解释（调用进程需要配置 `DEEPSEEK_API_KEY`，且每次执行会发起一次付费网络请求）：

```text
python -B -m ai_tools.deepseek_responses examples/invalid_asset/validation_report.json
```

默认调用 `https://api.deepseek.com/responses`，默认模型为 `deepseek-v4-flash`。如需使用
兼容 Responses API 的中转站，请在调用前把 `ART_PIPELINE_DEEPSEEK_BASE_URL` 设为其 HTTPS
API 根地址。

已有的跨 DCC 子模块可以单独检查：

```text
python -B -m dcc_export_tool.tests.test_offline
```

## 当前状态

### 已实现并完成离线验证

- 统一的 metadata/report 契约、JSON Schema 和 desktop/mobile 规则配置；
- 单一 Blender 插件中的初步 `Validate`、独立 `Export Documents` 文档导出、只导出物体的 `Export Objects Only` 和真实资产 `Export`；
- Blender metadata bundle、规则、校验、导出桥接和可生成自包含安装 ZIP 的打包脚本；
- UE5 Python 导入文件对发现、基于导出 metadata 的确定性校验、JSON/CSV 报告和修复计划；
- 确定性报告解释和手册生成，以及可选的、只读 DeepSeek-V4-Flash Responses API 报告解释；
- valid/invalid 示例与离线回归测试。
- 独立的 Agent 工具层安全框架。默认允许白名单内的项目读取，拒绝普通 Agent 写入、删除、Shell 和网络操作，由安全层内部写入审计日志。框架也提供编译失败熔断和重复操作拒绝。

### 已由维护者人工确认的 Blender 与 UE5 Python 工作流（2026-08-09）

- 已在目标 Blender 中完成验证：预检、文档导出、只导出物体、FBX 导出和只读 `AI Explain`；
- 已在目标 UE5 中完成验证：Editor Utility Widget 的发现、导入、报告显示、资产扫描和只读修复计划；
- 已确认 report 读取与可选 DeepSeek 解释不会改写报告或资产。

### UE 5.8 C++ 编辑器插件（`plugin/ArtPipelineTools/`）

- 把整个目录复制到 `<工程>/Plugins/` 后编译编辑器目标，目标版本 UE 5.8.3。`Demo/validate_host.ps1 -EngineRoot <引擎> -Project <.uproject>` 可核对安装副本、编译或运行插件自动化测试。
- 规则库与资源审查已由维护者在目标编辑器内人工验证。
- 导入检查（导入前后钩子；违规的新导入资产经弹窗确认后可删除）与管线 Tab 已编译、自动化测试通过，尚未在编辑器内人工验收；受控导入只覆盖静态网格。
- 插件从工程 `Plugins` 目录加载的证据仍需在目标工程里补录。

### 仍需针对具体资产验收

- 材质编译、骨骼正确性、视觉结果和运行时性能；
- 任何修复计划在真实资产上的应用结果。

### 当前范围与精简决策

- `docs/ARCHITECTURE.md` / `docs/architecture.zh-CN.md` 是唯一架构文档对；
- `docs/user_manual.md` / `docs/user_manual.zh-CN.md` 是唯一用户手册对；
- `docs/MANUAL_ACCEPTANCE_OVERALL.md` 是当前宿主人工验收入口；
- `DccTool/dcc_export_tool/` 保留为 Max/Maya 和兼容测试使用的跨 DCC 后端，但不是第二个
  Blender 插件；
- UE5 Editor Utility `.uasset` 仍是明确标注的文本占位，等待 UE5 Editor 生成真实资产。

### Blender 单文件安装

在仓库根目录执行：

```text
python -B tools/package_blender_addon.py
```

脚本会生成 `dist/Art_Pipeline_Toolkit_Blender.zip`。在 Blender 中打开
`Edit > Preferences > Add-ons > Install...`，选择这个 ZIP，启用
`Art Pipeline Toolkit - DCC Export and Validation` 并保存偏好设置。ZIP 顶层只有
一个 `art_pipeline_toolkit/` 插件目录，同时内置 `shared` 和报告桥接运行时；用户不需要
再安装 `DccTool`、复制 `shared/` 或配置仓库路径。不要把
`DccTool/dcc_export_tool/` 再安装为第二个 Blender 插件。

开发者仍可以直接使用完整仓库调试源码；3ds Max/Maya 继续从后端目录加载各自的
startup 适配器。

## 文档切换

- [中文架构文档](docs/architecture.zh-CN.md) / [English architecture](docs/ARCHITECTURE.md)
- [中文用户手册](docs/user_manual.zh-CN.md) / [English user manual](docs/user_manual.md)
- [总体人工验收清单](docs/MANUAL_ACCEPTANCE_OVERALL.md)
- [AI 边界](docs/AI_BOUNDARY.md)
- [Agent 工具安全边界](agent-operation-safety/SKILL.md)
