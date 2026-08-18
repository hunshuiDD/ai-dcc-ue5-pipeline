"""Read-only AI explanation bridge for an in-memory validation report."""

from collections.abc import Callable, Mapping
from typing import Any


def explain_validation_report(
    report: Mapping[str, Any],
    *,
    explainer: Callable[[Mapping[str, Any]], str] | None = None,
) -> str:
    """Return one AI explanation without writing Blender data or report files."""

    if explainer is None:
        from ai_tools.deepseek_responses import explain_with_deepseek

        explainer = explain_with_deepseek
    return str(explainer(report))
