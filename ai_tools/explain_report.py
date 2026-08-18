"""Turn a structured validation report into deterministic Chinese Markdown.

This module is intentionally an explanation boundary.  It does not import
Blender or Unreal, call a model provider, or write an asset.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Mapping
from dataclasses import asdict, is_dataclass
from pathlib import Path
from typing import Any


_PROMPT_PATH = Path(__file__).resolve().parent / "prompts" / "issue_explanation.txt"
_SEVERITY_ORDER = {"error": 0, "warning": 1, "info": 2}


def _to_plain(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {str(key): _to_plain(item) for key, item in value.items()}
    if is_dataclass(value) and not isinstance(value, type):
        return _to_plain(asdict(value))
    if isinstance(value, (list, tuple)):
        return [_to_plain(item) for item in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def _report_data(report: Any) -> dict[str, Any]:
    if isinstance(report, Mapping):
        data = report
    elif callable(getattr(report, "to_dict", None)):
        data = report.to_dict()
    elif hasattr(report, "__dict__"):
        data = vars(report)
    else:
        raise TypeError("report must be a mapping or report-like object")
    plain = _to_plain(data)
    if not isinstance(plain, dict):
        raise TypeError("report must convert to an object")
    return plain


def _text(value: Any, fallback: str = "未填写") -> str:
    if value is None:
        return fallback
    result = str(value).replace("\r", " ").replace("\n", " ").strip()
    return result or fallback


def _code(value: Any) -> str:
    return _text(value, "未标记").replace("`", "'")


def _issues(data: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Read the overall report contract and the existing DCC report shape."""

    values = data.get("issues")
    if isinstance(values, list):
        issues = [dict(item) for item in values if isinstance(item, Mapping)]
    else:
        issues = []
        legacy = data.get("check_results", [])
        if isinstance(legacy, list):
            for item in legacy:
                if not isinstance(item, Mapping):
                    continue
                level = _text(item.get("level"), "info").lower()
                issues.append(
                    {
                        "rule_id": item.get("code", "legacy.check"),
                        "severity": level if level in _SEVERITY_ORDER else "info",
                        "category": "dcc",
                        "message": item.get("message", "未提供问题说明"),
                        "current_value": item.get("current_value"),
                        "expected_value": item.get("expected_value"),
                        "fix_level": "manual",
                    }
                )
    return sorted(
        issues,
        key=lambda item: (
            _SEVERITY_ORDER.get(_text(item.get("severity"), "info").lower(), 3),
            _code(item.get("rule_id")),
            _text(item.get("category")),
            _text(item.get("message")),
        ),
    )


def _exports(data: Mapping[str, Any]) -> list[dict[str, Any]]:
    values = data.get("exports", data.get("export_items", []))
    if not isinstance(values, list):
        return []
    return sorted(
        [dict(item) for item in values if isinstance(item, Mapping)],
        key=lambda item: (_text(item.get("format", item.get("fmt"))), _text(item.get("filepath"))),
    )


def _status(data: Mapping[str, Any]) -> str:
    if "passed" in data:
        return "通过确定性规则" if bool(data.get("passed")) else "存在确定性规则问题"
    if bool(data.get("success", False)):
        return "导出成功"
    if bool(data.get("blocked", False)):
        return "已阻断"
    return "未完成"


def _load_prompt() -> str:
    return _PROMPT_PATH.read_text(encoding="utf-8")


def build_explanation_prompt(report: Any) -> str:
    """Build a future local-model prompt without executing an AI call."""

    data = _report_data(report)
    report_json = json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2)
    return _load_prompt().replace("{{REPORT_JSON}}", report_json)


def explain_report(report: Any) -> str:
    """Generate an artist-facing explanation from report fields only."""

    data = _report_data(report)
    issues = _issues(data)
    errors = [item for item in issues if _text(item.get("severity"), "info").lower() == "error"]
    warnings = [item for item in issues if _text(item.get("severity"), "info").lower() == "warning"]
    lines = [
        "# Validation Report 解释",
        "",
        "> 本文由确定性规则整理生成；AI 辅助层只解释报告，不修改资产、场景或导出设置。",
        "",
        "## 总体结论",
        "",
        f"- 状态：**{_status(data)}**",
        f"- 资产：`{_code(data.get('asset_name'))}`",
        f"- 来源：`{_code(data.get('source', data.get('host', '未提供')))}`",
        f"- 平台：`{_code(data.get('platform', data.get('host_version', '未提供')))}`",
        f"- 确定性问题：{len(errors)} 个 error，{len(warnings)} 个 warning，共 {len(issues)} 个问题",
        "",
        "## 问题明细",
        "",
    ]
    if not issues:
        lines.append("- 未发现确定性规则问题；这不等于 Blender/UE5 宿主人工验收已经完成。")
    else:
        labels = {"error": "错误", "warning": "警告", "info": "提示"}
        for item in issues:
            severity = _text(item.get("severity"), "info").lower()
            detail = f"- **{labels.get(severity, severity)}** `{_code(item.get('rule_id'))}`：{_text(item.get('message'))}"
            category = item.get("category")
            if category:
                detail += f"（类别：{_text(category)}）"
            current = item.get("current_value")
            expected = item.get("expected_value")
            if current is not None or expected is not None:
                detail += f"；当前值：`{_code(current)}`，期望值：`{_code(expected)}`"
            detail += f"；处理级别：`{_code(item.get('fix_level', 'manual'))}`"
            lines.append(detail)

    lines.extend(["", "## 建议动作", ""])
    if errors:
        lines.append("- 先处理 error 并重新生成 report；存在 error 时不要把资产标记为最终可交付。")
    elif warnings:
        lines.append("- 逐项人工确认 warning 是否符合项目约定，再决定是否接受。")
    else:
        lines.append("- 规则层未发现问题；继续完成目标 DCC 与 UE5 中的人工验收。")
    lines.append("- 复杂的骨骼绑定、材质视觉结果、真实导入内容和性能结论必须由人工验证。")

    exports = _exports(data)
    if exports:
        lines.extend(["", "## 导出记录", ""])
        for item in exports:
            status = "成功" if bool(item.get("success")) else "失败"
            path = item.get("filepath", item.get("path", "未提供"))
            lines.append(f"- `{_code(item.get('format', item.get('fmt', 'unknown'))).upper()}`：{status} — {_text(path)}")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="解释结构化 validation report")
    parser.add_argument("report", nargs="?", help="JSON 报告路径；省略时从标准输入读取")
    args = parser.parse_args(argv)
    source = Path(args.report).read_text(encoding="utf-8") if args.report else sys.stdin.read()
    print(explain_report(json.loads(source)), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
