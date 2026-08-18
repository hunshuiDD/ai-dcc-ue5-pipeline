"""Bridge the legacy DCC exporter into the shared metadata/report contract.

The legacy exporter remains responsible for host-native selection and actual
file export.  This module only translates its objects and check results into
the repository-wide contract, so it can be used from Blender or in offline
tests without importing ``bpy``.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from blender_addon.pipeline_export import (
    build_export_metadata,
    object_file_stem,
    write_export_bundle,
)
from shared.contracts import make_issue, make_report, summarize_issues, write_json

from ..core.config_loader import default_rules_path, load_rules
from ..core.report_writer import write_report, write_report_csv
from ..core.rule_engine import run_rules


_CURRENT_CATEGORIES = frozenset({"mesh", "material", "skeletal", "metadata"})


def _object_value(obj: Any, name: str, default: Any = None) -> Any:
    if isinstance(obj, Mapping):
        value = obj.get(name, default)
    else:
        value = getattr(obj, name, default)
    return default if value is None else value


def _source_file(adapter: Any) -> str:
    value = adapter.get_scene_file_path()
    return "" if value is None else str(value)


def _artifact_asset_name(asset_name: Any) -> str:
    """Match the legacy organizer's safe file-name behavior at the bridge boundary."""

    candidate = str(asset_name).strip()
    if not candidate or candidate in {".", ".."}:
        return "asset"
    return "".join("_" if char in '<>:"/\\|?*' else char for char in candidate) or "asset"


def _asset_type(objects: Iterable[Any]) -> str:
    """Infer the smallest useful shared asset type from adapter objects."""

    for obj in objects:
        obj_type = str(_object_value(obj, "obj_type", _object_value(obj, "type", ""))).lower()
        name = str(_object_value(obj, "name", ""))
        if obj_type in {"armature", "skeleton", "skeletal_mesh"} or name.startswith("SK_"):
            return "skeletal_mesh"
    return "static_mesh"


def _current_rules(legacy_config: Mapping[str, Any]) -> dict[str, Any]:
    """Load shared rules and carry over compatible legacy user settings."""

    rules = load_rules(default_rules_path())
    legacy_naming = legacy_config.get("naming", {})
    if isinstance(legacy_naming, Mapping):
        prefixes = rules.setdefault("naming", {}).setdefault("required_prefixes", {})
        prefix_map = {
            "mesh_prefix": "static_mesh",
            "skinned_mesh_prefix": "skeletal_mesh",
            "armature_prefix": "armature",
        }
        for legacy_key, current_key in prefix_map.items():
            value = legacy_naming.get(legacy_key)
            if isinstance(value, str):
                prefixes[current_key] = value

    legacy_skeleton = legacy_config.get("skeleton", {})
    if isinstance(legacy_skeleton, Mapping):
        tolerance = legacy_skeleton.get("scale_tolerance")
        if isinstance(tolerance, (int, float)):
            rules.setdefault("transform", {})["scale_tolerance"] = float(tolerance)
    return rules


def _build_metadata(
    adapter: Any,
    objects: Iterable[Any],
    asset_name: str,
    export_file: str = "",
) -> dict[str, Any]:
    object_list = list(objects)
    return build_export_metadata(
        asset_name=_artifact_asset_name(asset_name),
        source_file=_source_file(adapter),
        export_file=export_file,
        objects=object_list,
        validation={"passed": True, "issues": []},
        asset_type=_asset_type(object_list),
    )


def _as_check_result(issue: Mapping[str, Any]):
    from DccTool.dcc_export_tool.core.models import CheckResult

    severity = str(issue.get("severity", "info"))
    if severity not in {"error", "warning", "info"}:
        severity = "info"
    return CheckResult(
        level=severity,
        code=str(issue.get("rule_id", "integration.rule")),
        message=str(issue.get("message", "Shared rule reported an issue")),
    )


def preflight_issues(
    adapter: Any,
    objects: Iterable[Any],
    asset_name: str,
    legacy_config: Mapping[str, Any],
) -> list[Any]:
    """Run the shared budget checks before the legacy exporter can write files."""

    metadata = _build_metadata(adapter, objects, asset_name)
    report = run_rules(metadata, _current_rules(legacy_config))
    return [
        _as_check_result(issue)
        for issue in report.get("issues", [])
        if issue.get("category") in _CURRENT_CATEGORIES
    ]


def _legacy_issues(export_report: Any) -> list[dict[str, Any]]:
    issues: list[dict[str, Any]] = []
    for check in export_report.check_results:
        severity = check.level if check.level in {"error", "warning", "info"} else "info"
        code = str(check.code or "dcc.check")
        category = code.split(".", 1)[0] or "dcc"
        issues.append(
            make_issue(
                rule_id=code,
                severity=severity,
                category=category,
                message=str(check.message),
                current_value=check.object_name,
                fix_level="manual",
                source="dcc_export_tool",
            )
        )
    return issues


def _export_issues(export_report: Any) -> list[dict[str, Any]]:
    issues: list[dict[str, Any]] = []
    for item in export_report.export_items:
        if item.success:
            continue
        issues.append(
            make_issue(
                rule_id="export.failed",
                severity="error",
                category="export",
                message=f"{item.fmt.upper()} export failed: {item.error or 'unknown error'}",
                current_value=item.error,
                expected_value="successful host export",
                fix_level="manual",
                source="dcc_export_tool",
            )
        )
    return issues


def _primary_export_file(
    export_report: Any,
    legacy_config: Mapping[str, Any],
    object_name: str = "",
) -> str:
    from DccTool.dcc_export_tool.core import organizer

    for preferred_format in ("fbx", "gltf", "obj", "usd"):
        for item in export_report.export_items:
            if item.fmt == preferred_format:
                return str(item.filepath)
    return organizer.resolve_filepath(
        dict(legacy_config),
        export_report.asset_name,
        "fbx",
        date=getattr(export_report, "_date_str", ""),
        user=export_report.user,
        object_name=object_name,
    )


def _shared_current_issues(
    metadata: Mapping[str, Any],
    legacy_config: Mapping[str, Any],
    existing_codes: set[str],
) -> list[dict[str, Any]]:
    report = run_rules(metadata, _current_rules(legacy_config))
    return [
        dict(issue)
        for issue in report.get("issues", [])
        if issue.get("category") in _CURRENT_CATEGORIES
        and str(issue.get("rule_id")) not in existing_codes
    ]


def write_shared_artifacts(
    adapter: Any,
    objects: Iterable[Any],
    export_report: Any,
    legacy_config: Mapping[str, Any],
) -> dict[str, Any]:
    """Write metadata, JSON report and CSV report beside the primary export."""

    object_list = list(objects)
    file_stem = object_file_stem(object_list)
    primary_export = _primary_export_file(export_report, legacy_config, file_stem)
    output_dir = Path(primary_export).parent
    artifact_name = _artifact_asset_name(export_report.asset_name)
    metadata_path = output_dir / f"{file_stem}.metadata.json"
    report_path = output_dir / f"{file_stem}.validation_report.json"
    csv_path = output_dir / f"{file_stem}.validation_report.csv"

    bundle = write_export_bundle(
        output_dir=output_dir,
        asset_name=artifact_name,
        source_file=_source_file(adapter),
        export_file=primary_export,
        objects=object_list,
        validation={"passed": not bool(export_report.errors), "issues": []},
        asset_type=_asset_type(object_list),
        file_stem=file_stem,
    )
    metadata = dict(bundle["metadata"])

    issues = _legacy_issues(export_report)
    existing_codes = {str(issue["rule_id"]) for issue in issues}
    issues.extend(_shared_current_issues(metadata, legacy_config, existing_codes))
    issues.extend(_export_issues(export_report))
    summary = summarize_issues(issues)

    metadata["validation"] = {
        "passed": summary["error"] == 0,
        "summary": summary,
        "report_file": str(report_path),
        "csv_file": str(csv_path),
    }
    shared_report = make_report(
        asset_name=artifact_name,
        source="blender.dcc_export_tool",
        platform="desktop",
        issues=issues,
        metadata=metadata,
    )
    shared_report["exports"] = [item.to_dict() for item in export_report.export_items]
    shared_report["legacy_report"] = {
        "blocked": bool(export_report.blocked),
        "success": bool(export_report.success),
    }

    write_json(metadata, metadata_path)
    write_report(shared_report, report_path)
    write_report_csv(shared_report, csv_path)

    export_report.metadata_path = str(metadata_path)
    export_report.validation_report_path = str(report_path)
    export_report.validation_report_csv_path = str(csv_path)
    return {
        "metadata": metadata,
        "report": shared_report,
        "metadata_path": str(metadata_path),
        "validation_report_path": str(report_path),
        "validation_report_csv_path": str(csv_path),
    }
