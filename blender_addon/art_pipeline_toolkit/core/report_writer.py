"""Write Blender validation reports through the shared contract."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping

from shared.contracts import write_json
from ue5.Python.report_bridge import report_to_csv


def write_report(report: Mapping[str, Any], path: str | Path) -> Path:
    return write_json(dict(report), path)


def write_report_csv(report: Mapping[str, Any], path: str | Path) -> Path:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(report_to_csv(report), encoding="utf-8", newline="")
    return output
