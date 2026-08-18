"""Generate a small project handoff manual from a validation report."""

from __future__ import annotations

from typing import Any

from .explain_report import _code, _exports, _issues, _report_data, _text


def build_manual(report: Any, project_name: str) -> str:
    """Create a deterministic Markdown manual without host or network access."""

    data = _report_data(report)
    issues = _issues(data)
    exports = _exports(data)
    errors = sum(_text(item.get("severity"), "info").lower() == "error" for item in issues)
    warnings = sum(_text(item.get("severity"), "info").lower() == "warning" for item in issues)
    name = _text(project_name, "未命名项目")
    lines = [
        f"# {name} 项目手册",
        "",
        "> 本手册由结构化 validation report 生成；它不替代 DCC 或 UE5 中的最终人工验收。",
        "",
        "## 1. 项目概况",
        "",
        f"- 资产：`{_code(data.get('asset_name'))}`",
        f"- 来源：`{_code(data.get('source', data.get('host', '未提供')))}`",
        f"- 平台：`{_code(data.get('platform', data.get('host_version', '未提供')))}`",
        f"- 确定性检查：{len(issues)} 个问题，其中 {errors} 个 error、{warnings} 个 warning",
        "",
        "## 2. 检查规则",
        "",
    ]
    if issues:
        for item in issues:
            lines.append(
                f"- `{_code(item.get('rule_id'))}`：{_text(item.get('message'))}；"
                f"处理级别 `{_code(item.get('fix_level', 'manual'))}`"
            )
    else:
        lines.append("- 当前报告没有确定性问题记录。")

    lines.extend(["", "## 3. 导出记录", ""])
    if exports:
        for item in exports:
            status = "成功" if bool(item.get("success")) else "失败"
            path = item.get("filepath", item.get("path", "未提供"))
            lines.append(f"- `{_code(item.get('format', item.get('fmt', 'unknown'))).upper()}`：{status} — {_text(path)}")
    else:
        lines.append("- 当前 report 没有导出记录；不能据此证明真实 FBX 已生成。")

    lines.extend(
        [
            "",
            "## 4. 人工验收清单",
            "",
            "- 在目标 Blender/Maya/3ds Max 中确认对象、材质、纹理、骨骼和变换。",
            "- 确认 FBX 与 metadata sidecar 同名且真实文件内容可打开。",
            "- 在目标 UE5 版本中确认导入选项、资产路径、材质槽、骨骼和纹理设置。",
            "- 对所有 warning 做人工接受或修复决定；存在 error 时重新扫描。",
            "- 记录宿主版本、运行日志、截图和最终签字人。",
            "",
            "## 5. AI 边界",
            "",
            "- AI 只读取结构化报告，生成解释、手册或待确认建议。",
            "- AI 不修改资产、不调用 DCC/UE5 写接口、不把静态报告当成运行时证据。",
            "- 真实导入、编译、视觉和性能结果必须以人工宿主验证为准。",
            "",
        ]
    )
    return "\n".join(lines)
