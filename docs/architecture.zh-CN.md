# 总体架构

语言 / Language: [English](ARCHITECTURE.md) | **[中文](architecture.zh-CN.md)**

## 0. 单一 Blender 插件

Blender 用户只安装并启用 `blender_addon/art_pipeline_toolkit/`。这个包是
Art Pipeline Toolkit 的唯一用户入口，提供规则检查、修复计划预览、文档导出和宿主导出：

面向最终用户时，在仓库根目录执行 `python -B tools/package_blender_addon.py`，
会生成 `dist/Art_Pipeline_Toolkit_Blender.zip`。ZIP 顶层只有一个
`art_pipeline_toolkit/` 插件目录，`_runtime/` 内置共享契约和报告桥接运行时，
因此不需要安装整个仓库，也不需要再安装第二个插件。

```text
Art Pipeline Toolkit 面板
        ↓
选择对象 → 统一规则预检 → error 阻断
        ↓
FBX / OBJ / glTF / USD 导出
        ↓
metadata.json + validation_report.json + validation_report.csv
```

`DccTool/dcc_export_tool/` 现在是内部跨 DCC 后端和 Max/Maya 适配器源代码，不再
声明 Blender 的 `bl_info` 或注册入口。这样 Blender 插件列表和用户操作路径中
只有一个工具；保留后端是为了让 Max/Maya 和已有离线测试继续复用成熟的适配器、
目录组织和日志代码。

单一插件负责：

- 读取 Blender 当前选择并提取低成本对象统计；
- 使用 `art_pipeline_toolkit/config/default_rules.json` 运行命名、变换、网格、
  材质和骨骼规则；
- `Validate` 只在面板显示初步检查结果，不创建文件；
- `Preview Fixes` 调用 `operators/fix_asset.py` 生成只读修复计划，不直接修改资产；
- 通过 `Export Documents` 显式写入可追踪的 metadata/report 产物；
- 通过 `Export Objects Only` 只调用选中格式的 Blender exporter，不写入文档；
- 通过 `Export` 在无 error 时调用 Blender 导出器；
- 对象范围、文档文件开关和 FBX/OBJ/glTF/USD 专属参数由面板设置后传入宿主 exporter；
- 将复杂修复、真实 FBX 内容、UE5 导入和视觉/性能判断交给人工验收。

## 0.1 Blender 偏好设置规则编辑

插件偏好设置中另有一个轻量规则编辑面板，用于调整验证类别开关、命名前缀、预算阈值以及
修复计划预览意见。它基于内置规则生成内存配置；3D View 中指定的外部 JSON 优先于偏好设置。
该面板只改变确定性规则输入和修复计划预览，不直接写入 Blender 资产。

## 1. 项目定位

本项目把 DCC 资产预检、导出、UE5 导入后的复检、报告生成和人工交接串成一条可追踪的流水线。第一版优先解决“规则可重复、证据可追溯、问题可交接”，而不是让 AI 直接替代技术美术判断。

```mermaid
flowchart TD
    DCC["Blender / 其他 DCC"] --> META["asset metadata sidecar"]
    META --> UEIMPORT["UE5 导入入口"]
    UEIMPORT --> SCAN["确定性规则扫描"]
    SCAN --> REPORT["validation_report.json / CSV"]
    REPORT --> AI["AI 解释与交接手册"]
    REPORT --> HUMAN["人工确认复杂问题"]
    HUMAN --> RESCAN["宿主中处理后重新扫描"]
    RESCAN --> REPORT
```

`passed = true` 只代表当前确定性规则没有 `error`，不代表 Blender/UE5 中的真实导入、材质编译、视觉结果或性能已经验收通过。

## 1.1 Agent 工具层安全边界

后续 Agent 如果要读取项目、写入结果、运行命令或访问网络，必须先通过
`agent-operation-safety/sandbox.py` 的 `SafetySandbox`。这是工具层拒绝，不是提示词中对模型
的行为要求：路径不在策略内、删除资产、未授权 Shell、非白名单域名、编译失败熔断和重复副作用
操作都会抛出带明确错误码的 `SafetyViolation`，并写入 JSONL 审计日志。

默认策略允许项目内只读检查，普通 Agent 没有写入目录，审计目录只由安全层内部写入，删除、Shell 和网络默认关闭；因此不改变
现有 Blender/UE5 只读规则入口。它不是操作系统级沙箱，任何没有经过 `SafetySandbox` 的宿主或
外部 Agent 调用仍需单独包裹和人工验收。详细错误码、策略文件和重复测试见
[`agent-operation-safety/SKILL.md`](../agent-operation-safety/SKILL.md)。

## 1.2 文档与模块边界

本文件与 `ARCHITECTURE.md` 是唯一架构文档对；`user_manual.md`、
`user_manual.zh-CN.md` 是唯一用户手册对，`MANUAL_ACCEPTANCE_OVERALL.md` 是当前
总体验收入口。未被引用且与当前架构重复的旧架构副本已移除。

`DccTool/dcc_export_tool/`、Max/Maya 适配器、UE5 Python 入口、材质计划入口和离线样例
仍然保留：它们分别属于内部跨 DCC 后端、后续宿主适配、主链路入口和验证证据，不代表
Blender 用户需要安装第二个插件。

## 2. 分层职责

| 层 | 主要目录 | 责任 | 明确边界 |
|---|---|---|---|
| DCC 适配 | `blender_addon/art_pipeline_toolkit/`、`DccTool/dcc_export_tool/` | Blender 单插件入口；Max/Maya 适配器和可复用后端 | 真实 DCC UI、FBX 内容和导出器行为需要宿主验收 |
| Shared 契约 | `shared/` | 维护 metadata/report 字段、边界校验、JSON 读写和平台阈值 | 不依赖 `bpy` 或 `unreal` |
| UE5 入口 | `ue5/Python/`、`ue5/Config/` | `editor_bridge.py` 封装面板调用。用户主动导入就绪的 FBX/metadata 对，并可查看报告和修复计划 | 真实资产属性、导入结果和写入行为需要 UE5 人工确认 |
| AI 辅助 | `ai_tools/` | 把已有 report 整理成中文解释、手册和后续动作；可选调用 DeepSeek-V4-Flash 生成只读文本 | 只发送字段白名单摘要；不调用宿主写接口、不修改资产、不伪造运行时证据 |
| 验证与示例 | `tests/`、`examples/` | 提供无宿主回归测试和 valid/invalid 样例 | 离线通过不等于宿主验收通过 |

宿主 API 采用延迟导入：只有在实际调用 Blender/UE5 宿主入口时才加载 `bpy` 或 `unreal`。因此纯 Python 契约和规则可以在没有安装 Blender/UE5 的环境中测试。

## 3. 数据流和文件契约

### 3.1 DCC metadata

`asset_metadata.json` 是跨层传递的资产摘要，核心字段包括：

- `schema_version`：契约版本；
- `asset_name`、`asset_type`：资产身份；
- `source_file`、`export_file`：来源与计划导出路径；
- `objects`：对象名称、类型、三角形、材质槽、UV，以及可选骨骼/形态键统计；
- `textures`：可选纹理尺寸和角色信息；
- `validation`：DCC 预检摘要。

单一 Blender 插件只使用 `Asset Name` 命名输出文件夹；metadata、validation report
和 CSV 使用 Blender 对象原名作为文件基名。单对象示例为
`<asset_name>/<object_name>.metadata.json`、`<object_name>.validation_report.json`
和 `<object_name>.validation_report.csv`。离线验证只写结构化产物；只有在 Blender
宿主中明确执行 Export 时，才会产生真实 FBX/OBJ/glTF/USD 文件。

### 3.2 UE5 validation report

`build_import_report()` 基于导出的 metadata 执行确定性校验。宿主侧的
`scan_imported_assets()` 返回资产加载状态，并将结果标记为需要人工检查。

`validation_report.json` 由 `shared.contracts` 构造并由 `shared.schemas` 描述，主要包含：

- `schema_version`、`asset_name`、`source`、`platform`；
- `passed` 和 `summary`；
- `issues[]`：`rule_id`、`severity`、`category`、`message`、当前值、期望值和 `fix_level`；
- `metadata`：用于追溯输入的摘要。

`report_bridge.py` 在验证 report 后提供 JSON 保存和 CSV 平铺。CSV 适合交给表格或审核工具查看，但 JSON 才是完整契约。

### 3.3 平台规则

`shared/configs/desktop.json` 和 `shared/configs/mobile.json` 保存平台预算，例如三角形、材质槽、骨骼、Morph Target 和纹理尺寸。规则代码读取配置，不把平台阈值散落在 DCC、UE5 和 AI 层中。

## 4. 规则、修复和 AI 的边界

```text
确定性规则发现问题
        ↓
validation_report.json / CSV
        ↓
生成 repair/material plan
        ↓
人工审阅 from/to、影响范围和资产语义
        ↓
在 Blender/UE5 中执行并保存
        ↓
重新扫描，比较修复前后报告
```

当前实现默认只生成计划：

- `auto_safe`：仍先作为可审阅计划输出，不静默写入；
- `assisted`：需要宿主和人工批准；
- `manual`：只提供解释和建议，由美术或 TA 决定。

AI 的输入是已有的结构化报告。它可以排序问题、解释当前值与期望值、生成手册和人工动作；它不能判断真实材质视觉结果、骨骼绑定、FBX 完整性、导入成功或性能表现。

## 5. 验证等级

| 等级 | 可以证明什么 | 当前默认证据 |
|---|---|---|
| 离线已验证 | 契约校验、规则计算、报告生成、JSON/CSV 桥接和 AI 文本输出 | `tests/`、AST 检查、示例输入 |
| 宿主已验证 | Blender/UE5 API、真实文件、导入选项和资产属性 | 目标宿主中的日志、报告、截图或重导入结果 |
| 人工已接受 | 视觉质量、材质编译、骨骼/动画正确性、性能和最终交付 | TA/美术按验收清单确认 |

仓库默认测试只覆盖第一等级。没有宿主证据时，不应把代码完成写成 Blender/UE5 已验证。

## 6. 目录与扩展顺序

```text
blender_addon/art_pipeline_toolkit/  # 唯一 Blender 插件入口、规则、导出和 UI
ue5/Python/                          # 导入、扫描、修复计划、材质计划、报告桥接
shared/                              # 契约、Schema、平台配置
ai_tools/                            # 解释器、手册生成器和 prompt
tests/                               # 无宿主离线回归测试
examples/                            # 合法与非法样例
docs/                                # 架构、手册、规则和人工验收
```

建议按以下顺序扩展：

1. 在 Blender 真实场景中只安装 `art_pipeline_toolkit`，验证对象统计、导出文件和 sidecar 是否一一对应；
2. 在 UE5 Editor 中接入真实资产属性读取，替换当前文本占位的 Editor Utility 资源；
3. 把人工验收通过的规则补回 `shared/`、样例和离线测试；
4. 再评估 PySide、UE5 C++ Editor Plugin、Maya 适配和受审批控制的 Agent。

## 7. 当前限制

- `ue5/Content/EditorUtilities/*.uasset` 是明确标注的文本占位，不是可以直接加载的 UE5 二进制资产；
- 离线测试不模拟 `bpy`、`unreal`、FBX 二进制、材质编译、视觉结果或运行时性能；
- 修复函数默认拒绝静默写入，真实资产修改必须由人工批准并在宿主环境执行；
- 离线解释和手册按报告字段生成确定性文本。可选的 DeepSeek-V4-Flash 解释由用户主动触发，需要网络，只发送字段白名单内的报告摘要并返回只读文本。

相关文档：[中文用户手册](user_manual.zh-CN.md) / [English user manual](user_manual.md) · [总体人工验收清单](MANUAL_ACCEPTANCE_OVERALL.md)
