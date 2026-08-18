# 总体框架人工验收清单

离线测试通过后，仍需要在目标宿主中逐项确认。每项记录宿主版本、场景/资产路径、操作者和结果截图或日志。

## A. Blender 导出

- [x] 打开真实 `.blend`，确认待导出的对象、集合、材质槽和 UV 与选择一致。
- [x] 点击 `Validate`，确认只显示初步检查摘要，不创建 metadata/report/CSV 文件。
- [x] 点击 `Preview Fixes`，确认面板显示 `fix_asset.py` 的只读计划，不修改 Blender 对象。
- [x] 点击 `Export Documents`，确认在 `Asset Name` 文件夹内按对象原名生成 `.metadata.json`、`validation_report.json` 和 `.csv`，并与 Blender UI 可见数据一致。
- [x] 点击 `Export Objects Only`，确认只生成当前勾选格式的物体文件，不生成 metadata、validation report 或 CSV。
- [x] 导出 FBX，确认 `export_file` 与实际文件路径一致。
- [x] 用文件浏览器或导入器实际打开 FBX，确认不是空文件、导出对象未丢失、材质槽数量可追溯。
- [x] 人工判断 warning 是否可接受；存在 error 时不得把导出标记为最终通过。
- [x] 设置 `DEEPSEEK_API_KEY` 后点击一次 `AI Explain`，确认它只显示当前选择的解释，未生成 metadata/report/CSV 或导出文件，且未改动 Blender 对象。

## B. UE5 导入

- [x] 启用 Python Editor Script Plugin 与 Editor Scripting Utilities，并把仓库根目录加入 UE Python Additional Paths。
- [x] 运行真实 Editor Utility Widget，确认初始化状态从 `Initializing` 变为 `Ready`，失败信息进入状态/结果区和 Output Log。
- [x] `Discover Exports` 的 Ready/Blocked 数量与 Blender 输出目录一致，结果区可以滚动查看完整路径和 `metadata.missing`。
- [x] `Open Report` 在面板中显示 summary、issues、current/expected 和 fix level，不修改磁盘报告或 UE 资产。
- [x] 在目标 UE5 版本加载 `ue5/Python/import_assets.py`，确认 Unreal Python 模块可用。
- [x] 发现 FBX 与 metadata pair，确认缺 sidecar 的文件被列为 error 而不是静默跳过。
- [x] 执行导入任务，检查 Static Mesh / Skeletal Mesh、材质槽、骨骼、Morph、纹理设置是否符合项目规则。
- [x] 记录 UE5 实际导入日志、资产路径和 Import Options；不要只依据脚本返回值。
- [x] 对真实导入资产运行扫描，确认 JSON report 中的资产名、平台和问题与 Content Browser/Asset Audit 一致。

## C. 修复计划

- [ ] 先审阅 `fix_assets.plan_texture_fixes()` 输出的每项 from/to。
- [ ] 人工确认颜色贴图、Normal、Roughness、Mask 等角色，避免把数据贴图错误设置为 sRGB。
- [ ] 在 UE5 中手工应用或由明确批准的工具应用修复。
- [ ] 保存资产后重新扫描，确认修复前后报告变化有证据。

## D. 报告与 AI

- [x] JSON report 可被 `report_bridge.load_report()` 读取，CSV 行数与 issue 数量一致。
- [x] AI 解释只引用 report 已有字段；它不能增加“已导入”“已编译”“已验证”等未经证实的结论。
- [x] 若启用 DeepSeek，确认仅在用户点击后发起一次请求，且发送内容不含 metadata、导出记录、本机路径或 Key。
- [ ] 若启用中转站，确认其地址为 HTTPS API 根地址且服务明确支持 `/responses`；确认其隐私、留存和计费条款可接受。
- [x] 设置 `ART_PIPELINE_DEEPSEEK_BASE_URL` 后只触发一次解释，确认结果仅显示在 Results 区，report 和资产文件未被改写。
- [x] 记录所用模型、调用日期、输入 report 和输出文本；确认 API 费用和网络行为由操作者接受。
- [ ] 复杂问题（骨骼绑定、材质视觉结果、动画、性能、真实文件兼容性）由 TA/美术人工签字。
- [ ] 交付记录区分：`已实现`、`离线已验证`、`宿主已验证`、`待人工处理`。

## E. Agent 工具层安全

- [ ] Agent 文件读取、写入、删除、命令和网络入口均经过 `agent-operation-safety/sandbox.py`，没有旁路调用原生 API。
- [ ] 重复运行 `agent-operation-safety/test_cases/`，确认七类拒绝场景返回稳定错误码，且每次尝试都有 JSONL 审计事件。
- [ ] 在实际 Agent/CI 接入中确认项目外路径、删除资产、Shell 和非白名单域名无法越过工具层；这项检查不能只依赖模型提示词。
- [ ] 确认连续编译失败达到 3 次后第 4 次被熔断，并确认正常只读资产检查可重复执行。

## 已完成的宿主验收声明

2026-08-09，项目维护者已人工确认上述 Blender 导出与 AI 解释流程、UE5 Editor Utility Widget
导入/扫描/报告流程，以及报告与 DeepSeek 只读解释流程。对外可以宣称这些**指定工具流程已经在目标宿主中完成验证**；这不是对任意资产或任意 UE/Blender 版本的无条件保证。

## 仍需按资产单独验收

材质编译、骨骼绑定、动画、视觉结果、运行性能、真实资产修复结果和操作系统级隔离仍取决于具体资产与运行环境。没有相应证据时，不得在简历或项目说明中把这些能力描述为已闭环。
