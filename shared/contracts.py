"""Stable JSON contracts shared by DCC, UE5 and AI layers.

The module intentionally uses only the standard library.  Host-specific
modules must convert their data into these plain dictionaries before crossing
the layer boundary.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence


SCHEMA_VERSION = 1
SEVERITIES = ("error", "warning", "info")
FIX_LEVELS = ("auto_safe", "assisted", "manual")


def utc_now_iso() -> str:
    """Return a UTC timestamp with an explicit timezone."""

    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _copy_mapping(value: Mapping[str, Any]) -> dict[str, Any]:
    return {str(key): item for key, item in value.items()}


def make_issue(
    rule_id: str,
    severity: str,
    category: str,
    message: str,
    current_value: Any = None,
    expected_value: Any = None,
    fix_level: str = "manual",
    source: str = "",
) -> dict[str, Any]:
    """Build one normalized, machine-readable validation issue."""

    if severity not in SEVERITIES:
        raise ValueError(f"Unsupported severity: {severity}")
    if fix_level not in FIX_LEVELS:
        raise ValueError(f"Unsupported fix level: {fix_level}")
    if not rule_id or not category or not message:
        raise ValueError("rule_id, category and message are required")

    issue = {
        "rule_id": str(rule_id),
        "severity": severity,
        "category": str(category),
        "message": str(message),
        "current_value": current_value,
        "expected_value": expected_value,
        "fix_level": fix_level,
    }
    if source:
        issue["source"] = str(source)
    return issue


def summarize_issues(issues: Sequence[Mapping[str, Any]]) -> dict[str, int]:
    """Count issues by severity without changing the input sequence."""

    summary = {"error": 0, "warning": 0, "info": 0, "total": 0}
    for issue in issues:
        severity = issue.get("severity")
        if severity not in SEVERITIES:
            raise ValueError(f"Unsupported severity in issue: {severity}")
        summary[severity] += 1
        summary["total"] += 1
    return summary


def make_metadata(
    asset_name: str,
    asset_type: str,
    source_file: str,
    export_file: str,
    objects: Iterable[Mapping[str, Any]],
    validation: Mapping[str, Any],
    export_time: str | None = None,
) -> dict[str, Any]:
    """Build the DCC-to-engine metadata payload."""

    payload = {
        "schema_version": SCHEMA_VERSION,
        "asset_name": str(asset_name),
        "asset_type": str(asset_type),
        "source_file": str(source_file),
        "export_file": str(export_file),
        "export_time": export_time or utc_now_iso(),
        "objects": [_copy_mapping(obj) for obj in objects],
        "validation": _copy_mapping(validation),
    }
    errors = validate_metadata(payload)
    if errors:
        raise ValueError("Invalid metadata: " + "; ".join(errors))
    return payload


def make_report(
    asset_name: str,
    source: str,
    platform: str,
    issues: Iterable[Mapping[str, Any]],
    metadata: Mapping[str, Any] | None = None,
    generated_at: str | None = None,
) -> dict[str, Any]:
    """Build a validation report from deterministic rule results."""

    normalized_issues = [_copy_mapping(issue) for issue in issues]
    summary = summarize_issues(normalized_issues)
    payload: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "asset_name": str(asset_name),
        "source": str(source),
        "platform": str(platform),
        "generated_at": generated_at or utc_now_iso(),
        "passed": summary["error"] == 0,
        "summary": summary,
        "issues": normalized_issues,
        "metadata": _copy_mapping(metadata) if metadata is not None else {},
    }
    errors = validate_report(payload)
    if errors:
        raise ValueError("Invalid report: " + "; ".join(errors))
    return payload


def validate_metadata(payload: Any) -> list[str]:
    """Return contract violations for a metadata payload.

    This is deliberately a small runtime boundary check.  The JSON Schema in
    ``shared/schemas`` remains the external/documentation contract.
    """

    errors: list[str] = []
    if not isinstance(payload, Mapping):
        return ["payload must be an object"]

    required = (
        "schema_version",
        "asset_name",
        "asset_type",
        "source_file",
        "export_file",
        "objects",
        "validation",
    )
    for key in required:
        if key not in payload:
            errors.append(f"missing {key}")

    if "schema_version" in payload and not _is_int(payload["schema_version"]):
        errors.append("schema_version must be an integer")
    for key in ("asset_name", "asset_type", "source_file", "export_file"):
        if key in payload and not isinstance(payload[key], str):
            errors.append(f"{key} must be a string")
    if "objects" in payload:
        objects = payload["objects"]
        if not isinstance(objects, list):
            errors.append("objects must be an array")
        else:
            for index, obj in enumerate(objects):
                if not isinstance(obj, Mapping):
                    errors.append(f"objects[{index}] must be an object")
                    continue
                for key in ("name", "type", "triangles", "material_slots"):
                    if key not in obj:
                        errors.append(f"objects[{index}] missing {key}")
                for key in ("name", "type"):
                    if key in obj and not isinstance(obj[key], str):
                        errors.append(f"objects[{index}].{key} must be a string")
                for key in ("triangles", "material_slots"):
                    if key in obj and (not _is_int(obj[key]) or obj[key] < 0):
                        errors.append(f"objects[{index}].{key} must be a non-negative integer")
    if "validation" in payload and not isinstance(payload["validation"], Mapping):
        errors.append("validation must be an object")
    return errors


def validate_report(payload: Any) -> list[str]:
    """Return contract violations for a validation report payload."""

    errors: list[str] = []
    if not isinstance(payload, Mapping):
        return ["payload must be an object"]

    required = (
        "schema_version",
        "asset_name",
        "source",
        "platform",
        "passed",
        "summary",
        "issues",
    )
    for key in required:
        if key not in payload:
            errors.append(f"missing {key}")
    if "schema_version" in payload and not _is_int(payload["schema_version"]):
        errors.append("schema_version must be an integer")
    for key in ("asset_name", "source", "platform"):
        if key in payload and not isinstance(payload[key], str):
            errors.append(f"{key} must be a string")
    if "passed" in payload and not isinstance(payload["passed"], bool):
        errors.append("passed must be a boolean")
    if "summary" in payload:
        summary = payload["summary"]
        if not isinstance(summary, Mapping):
            errors.append("summary must be an object")
        else:
            for key in ("error", "warning", "info", "total"):
                if key not in summary:
                    errors.append(f"summary missing {key}")
                elif not _is_int(summary[key]) or summary[key] < 0:
                    errors.append(f"summary.{key} must be a non-negative integer")
    if "issues" in payload:
        issues = payload["issues"]
        if not isinstance(issues, list):
            errors.append("issues must be an array")
        else:
            for index, issue in enumerate(issues):
                if not isinstance(issue, Mapping):
                    errors.append(f"issues[{index}] must be an object")
                    continue
                for key in ("rule_id", "severity", "category", "message", "fix_level"):
                    if key not in issue:
                        errors.append(f"issues[{index}] missing {key}")
                for key in ("rule_id", "severity", "category", "message", "fix_level"):
                    if key in issue and not isinstance(issue[key], str):
                        errors.append(f"issues[{index}].{key} must be a string")
                if issue.get("severity") not in SEVERITIES:
                    errors.append(f"issues[{index}].severity is unsupported")
                if issue.get("fix_level") not in FIX_LEVELS:
                    errors.append(f"issues[{index}].fix_level is unsupported")
    if "metadata" in payload and not isinstance(payload["metadata"], Mapping):
        errors.append("metadata must be an object")
    return errors


def read_json(path: str | Path) -> Any:
    """Read UTF-8 JSON without adding a dependency."""

    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_json(payload: Any, path: str | Path) -> Path:
    """Write formatted UTF-8 JSON and return the resolved output path."""

    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return output
