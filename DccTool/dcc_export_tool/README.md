# DCC Export Backend（3ds Max + Maya 适配器；Blender 使用统一插件入口）

这是仓库内部可复用的跨 DCC 导出后端，在 **3ds Max（2024–2026）** 和 **Maya（2022+）**
中提供独立适配器。Blender 用户使用上层的
`blender_addon/art_pipeline_toolkit/` 单一插件，不安装本目录为第二个 Blender 插件。

核心能力：

1. **一键导出**角色资源：FBX / OBJ / glTF·GLB / USD；
2. **导出前检查**：骨骼、命名、贴图路径；
3. **自动整理**输出目录（按资源名 / 格式分目录）；
4. **自动生成**导出日志（人类可读 `.log` + 机器可读 `.json`）。

检查策略：**错误(error)阻断导出、警告(warning)仅提示**，每项规则级别可在配置中调整。

---

## 设计：一套核心，三宿主复用

```
dcc_export_tool/
├── core/            # 宿主无关核心（不依赖 bpy / pymxs / maya.cmds）
│   ├── config.py        加载 / 合并配置
│   ├── models.py        CheckResult / ExportItem / ExportReport
│   ├── naming.py        命名规则纯函数
│   ├── checks.py        骨骼 / 命名 / 贴图检查编排
│   ├── organizer.py     输出目录与文件名计算
│   ├── logger.py        日志生成（.log + .json）
│   └── pipeline.py      流程编排：收集→检查→导出→整理→日志
├── adapters/        # 宿主适配层（核心只依赖抽象接口 base.DCCAdapter）
│   ├── base.py          抽象接口 + 格式常量
│   ├── factory.py       宿主探测（import bpy / pymxs / maya.cmds）
│   ├── blender_adapter.py
│   ├── max_adapter.py
│   └── maya_adapter.py
├── ui/              # 各宿主原生界面
│   ├── blender_panel.py  兼容保留；不再作为 Blender 插件入口
│   ├── max_dialog.py     PySide 对话框
│   └── maya_window.py    PySide2 窗口
├── config/default_config.json
├── tests/test_offline.py   离线单测（纯 Python）
├── __init__.py      包标记与兼容导入入口（不是 Blender 插件入口）
├── max_startup.py   3ds Max 运行入口
└── maya_startup.py  Maya 运行入口 + 工具架按钮注册
```

核心层只面向 `adapters/base.py` 的 `DCCAdapter` 抽象编程，因此检查 / 整理 / 日志 / 流程逻辑三宿主完全复用，宿主差异只落在适配器与 UI。

---

## 在 ai-dcc-ue5-pipeline 中的边界

Blender 的公开用户入口是
`blender_addon/art_pipeline_toolkit/`。它自己拥有 Blender 面板、统一预检、多格式
导出和 metadata/report 写入。本目录只保留跨 DCC 核心、Max/Maya 适配器以及历史
兼容实现；`__init__.py` 不再声明 `bl_info` 或 register/unregister，因此不会在
Blender 插件列表中形成第二个工具。

3ds Max 和 Maya 仍可只加载本模块独立使用。它们的宿主日志和旧流程可以继续复用，
但不应被描述为 Blender 单插件的入口。

## 安装与使用

### Blender（4.x）

不要安装本目录为 Blender 插件。先在仓库根目录执行：

```text
python -B tools/package_blender_addon.py
```

然后在 Blender 的 `Edit > Preferences > Add-ons > Install...` 中选择
`dist/Art_Pipeline_Toolkit_Blender.zip`，启用 `Art Pipeline Toolkit - DCC Export and Validation`，
从 `Pipeline` 面板完成检查和导出。ZIP 已经包含 `shared` 和报告桥接运行时，用户不需要
再安装 `DccTool` 或手动配置仓库路径。

### 3ds Max（2024–2026）

1. 把 `dcc_export_tool` 放到任意目录；
2. **脚本 > 运行脚本**，选择 `dcc_export_tool/max_startup.py`；
   或在 MAXScript 监听器执行：
   ```
   python.ExecuteFile @"D:\path\to\dcc_export_tool\max_startup.py"
   ```
3. 在弹出的对话框中填写参数、选择格式，先 **检查** 再 **一键导出**。

> **glTF / USD 说明**：FBX / OBJ / glTF 为 3ds Max 2024–2026 内置导出器；**USD 需安装 Autodesk USD for 3ds Max 插件**。工具会探测插件能力，缺失时在 UI 灰显 USD 并给出提示，不会崩溃。

### Maya（2022+）

1. 把 `dcc_export_tool` 放到任意目录；
2. 在 Maya 脚本编辑器中执行（Python）：
   ```python
   exec(open(r"D:\path\to\dcc_export_tool\maya_startup.py").read())
   ```
3. 弹出窗口中填写参数、选择格式，先 **检查** 再 **一键导出**；
4. 如需工具架按钮：在脚本编辑器中执行：
   ```python
   from dcc_export_tool.maya_startup import install_shelf_button
   install_shelf_button()
   ```
   这会在当前工具架创建一个「DCC Export」按钮，后续点击即可启动。

> **导出格式说明**：FBX / OBJ 为 Maya 内置导出器；**USD 需加载 mayaUSDExport 插件**（Maya 2022+ 内置，Window > Settings/Preferences > Plug-in Manager）。工具会探测插件能力，缺失时在 UI 灰显 USD 并给出提示。

---

## 配置

默认配置见 `config/default_config.json`。可在 UI 指定「工程配置」JSON 覆盖任意字段（深合并），常用项：

- `naming`：前缀（`mesh_prefix` / `armature_prefix` / `bone_prefix`）、非法字符、正则、重名检测；
- `skeleton`：是否要求根骨骼、单根、冻结变换、缩放容差；
- `texture`：贴图缺失 / 是否在工程内 / 文件名含资源名；
- `levels`：每个检查项的级别 `error` / `warning` / `off`；
- `output`：`root` 输出根目录、`dir_template`（支持 `{asset_name}` `{format}` `{date}` `{user}`）、`log_subdir`、`filename_template`（默认使用 `{object_name}`，也支持 `{asset_name}` `{format}` `{date}` `{user}`）；
- `export_presets`：各格式导出参数（如 FBX 轴向、glTF 是否 GLB）。

输出结构示例：

```
<root>/
└── Hero/
    ├── fbx/SM_Hero_and_2_objects.fbx
    ├── obj/SM_Hero_and_2_objects.obj
    ├── gltf/SM_Hero_and_2_objects.glb
    ├── usd/SM_Hero_and_2_objects.usd
    └── _logs/export_20260611_153000.log (+ .json)
```

---

## 验证

### 离线单测（无需 DCC）

核心层不依赖宿主，可用内存 `MockAdapter` 直接验证：

```bash
python dcc_export_tool/tests/test_offline.py
```

覆盖：命名非法字符 / 贴图缺失 / 根骨骼缩放非 1 触发 **error 并阻断**；干净场景成功导出四种格式并生成日志、目录结构正确。

### 宿主内验证

- **Blender**：只安装 `art_pipeline_toolkit` → Pipeline 面板出现 → 选中带骨骼角色 → 故意制造命名/预算错误看是否阻断 → 修正后导出 → 检查 metadata/report 与真实文件；
- **3ds Max**：运行 `max_startup.py` → 同样流程；验证未装 USD 插件时 USD 被灰显且提示友好。

---

## 已知边界

- Max 端贴图扫描基于 `Bitmaptexture`，覆盖常见位图节点；OSL / 部分程序化贴图可能需按需扩展 `max_adapter.get_texture_paths`。
- `texture.non_power_of_two` 级别项已在配置预留，但读取图片尺寸需额外依赖，当前版本未启用该内容检查。
- 蒙皮 / 静态网格未在类型上细分，统一用 `mesh_prefix`；如需区分可在适配器 `_norm_type` 中细化。
