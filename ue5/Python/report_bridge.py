"""JSON/CSV report bridge shared by UE5 scripts and external tools."""

from __future__ import annotations

import csv
import io
from pathlib import Path
from typing import Any, Mapping

from shared.contracts import read_json, validate_report, write_json


def load_report(path: str | Path) -> dict[str, Any]:
    payload = read_json(path)
    errors = validate_report(payload)
    if errors:
        raise ValueError("Invalid validation report: " + "; ".join(errors))
    return dict(payload)


def save_report(report: Mapping[str, Any], path: str | Path) -> Path:
    errors = validate_report(report)
    if errors:
        raise ValueError("Invalid validation report: " + "; ".join(errors))
    return write_json(dict(report), path)


def report_to_csv(report: Mapping[str, Any]) -> str:
    """Return a flat issue table for review tools and spreadsheets."""

    errors = validate_report(report)
    if errors:
        raise ValueError("Invalid validation report: " + "; ".join(errors))
    output = io.StringIO(newline="")
    writer = csv.DictWriter(
        output,
        fieldnames=("asset_name", "platform", "rule_id", "severity", "category", "message", "fix_level"),
    )
    writer.writeheader()
    for issue in report.get("issues", []):
        writer.writerow(
            {
                "asset_name": report.get("asset_name", ""),
                "platform": report.get("platform", ""),
                "rule_id": issue.get("rule_id", ""),
                "severity": issue.get("severity", ""),
                "category": issue.get("category", ""),
                "message": issue.get("message", ""),
                "fix_level": issue.get("fix_level", ""),
            }
        )
    return output.getvalue()


def save_report_csv(report: Mapping[str, Any], path: str | Path) -> Path:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(report_to_csv(report), encoding="utf-8", newline="")
    return output
