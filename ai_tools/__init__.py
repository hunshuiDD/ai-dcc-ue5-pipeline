"""只读的报告解释层，支持确定性与可选 DeepSeek 文本生成。"""

__all__ = [
    "build_explanation_prompt",
    "explain_report",
    "build_manual",
    "explain_with_deepseek",
    "generate_manual_with_deepseek",
]


def __getattr__(name: str):
    """Keep package imports convenient without eager CLI module imports."""

    if name in {"build_explanation_prompt", "explain_report"}:
        from .explain_report import build_explanation_prompt, explain_report

        return {"build_explanation_prompt": build_explanation_prompt, "explain_report": explain_report}[name]
    if name == "build_manual":
        from .generate_manual import build_manual

        return build_manual
    if name in {"explain_with_deepseek", "generate_manual_with_deepseek"}:
        from .openai_responses import explain_with_deepseek, generate_manual_with_deepseek

        return {
            "explain_with_deepseek": explain_with_deepseek,
            "generate_manual_with_deepseek": generate_manual_with_deepseek,
        }[name]
    raise AttributeError(name)
