"""Blender host operations for the single Art Pipeline Toolkit add-on.

The module keeps bpy behind function boundaries. Metadata, validation and
artifact writing remain usable in offline tests; only the final export calls
need a real Blender host.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from shared.contracts import make_issue, summarize_issues, write_json

from .core.config_loader import default_rules_path, load_rules
from .core.report_writer import write_report, write_report_csv
from blender_addon.pipeline_export import build_export_metadata, object_file_stem
from .operators.validate_asset import validate_asset


FORMAT_EXTENSIONS = {
    "fbx": ".fbx",
    "obj": ".obj",
    "gltf": ".glb",
    "usd": ".usd",
}
DEFAULT_FORMATS = ("fbx",)
DOCUMENT_KEYS = ("metadata", "report", "csv")


def _format_options(export_options: Mapping[str, Any] | None, fmt: str) -> Mapping[str, Any]:
    if not isinstance(export_options, Mapping):
        return {}
    options = export_options.get(fmt, {})
    return options if isinstance(options, Mapping) else {}


def _document_keys(document_options: Mapping[str, Any] | None) -> tuple[str, ...]:
    if not isinstance(document_options, Mapping):
        return DOCUMENT_KEYS
    return tuple(name for name in DOCUMENT_KEYS if bool(document_options.get(name, False)))


def safe_asset_name(asset_name: str) -> str:
    """Return a file-system-safe asset name for generated artifacts."""

    candidate = str(asset_name).strip()
    if not candidate or candidate in {".", ".."}:
        return "asset"
    return "".join("_" if char in '<>:"/\\|?*' else char for char in candidate) or "asset"


def build_output_paths(
    output_root: str | Path,
    asset_name: str,
    formats: Iterable[str] = DEFAULT_FORMATS,
    export_options: Mapping[str, Any] | None = None,
    objects: Iterable[Any] | None = None,
) -> dict[str, Any]:
    """Return deterministic export and report paths without touching Blender."""

    safe_name = safe_asset_name(asset_name)
    selected_formats = tuple(
        dict.fromkeys(str(fmt).lower() for fmt in formats if str(fmt).lower() in FORMAT_EXTENSIONS)
    ) or DEFAULT_FORMATS
    asset_root = Path(output_root) / safe_name
    file_stem = object_file_stem(objects or ())
    export_paths = {}
    for fmt in selected_formats:
        extension = FORMAT_EXTENSIONS[fmt]
        if fmt == "gltf" and not bool(_format_options(export_options, fmt).get("binary", True)):
            extension = ".gltf"
        export_paths[fmt] = asset_root / fmt / f"{file_stem}{extension}"
    primary_format = "fbx" if "fbx" in export_paths else selected_formats[0]
    return {
        "asset_root": asset_root,
        "export_paths": export_paths,
        "primary_export": export_paths[primary_format],
        "metadata": asset_root / f"{file_stem}.metadata.json",
        "report": asset_root / f"{file_stem}.validation_report.json",
        "csv": asset_root / f"{file_stem}.validation_report.csv",
    }


def infer_asset_type(objects: Iterable[Any]) -> str:
    """Infer a static or skeletal asset type from Blender-like objects."""

    for obj in objects:
        if isinstance(obj, Mapping):
            obj_type = str(obj.get("type", obj.get("obj_type", ""))).lower()
            name = str(obj.get("name", ""))
        else:
            obj_type = str(getattr(obj, "type", "")).lower()
            name = str(getattr(obj, "name", ""))
        if obj_type == "armature" or name.startswith("SK_"):
            return "skeletal_mesh"
    return "static_mesh"


def _refresh_report(report: dict[str, Any], metadata: Mapping[str, Any]) -> dict[str, Any]:
    issues = [dict(issue) for issue in report.get("issues", [])]
    summary = summarize_issues(issues)
    report["issues"] = issues
    report["summary"] = summary
    report["passed"] = summary["error"] == 0
    report["metadata"] = dict(metadata)
    return report


def _validate(
    objects: list[Any],
    asset_name: str,
    source_file: str,
    export_file: str,
    rules_file: str | Path | None = None,
    rules_config: Mapping[str, Any] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    metadata = build_export_metadata(
        asset_name=safe_asset_name(asset_name),
        asset_type=infer_asset_type(objects),
        source_file=source_file,
        export_file=export_file,
        objects=objects,
        validation={"passed": True, "issues": []},
    )
    config = (
        dict(rules_config)
        if rules_config is not None
        else load_rules(rules_file or default_rules_path())
    )
    report = validate_asset(metadata, config)
    if not objects:
        report["issues"].append(
            make_issue(
                "selection.empty",
                "error",
                "selection",
                "No objects are selected for the pipeline operation.",
                fix_level="manual",
                source="art_pipeline_toolkit",
            )
        )
    return metadata, _refresh_report(report, metadata)


def _write_artifacts(
    metadata: dict[str, Any],
    report: dict[str, Any],
    paths: Mapping[str, Any],
) -> dict[str, str]:
    document_keys = _document_keys(paths.get("document_options"))
    metadata["validation"] = {
        "passed": report["passed"],
        "summary": dict(report["summary"]),
    }
    if "report" in document_keys:
        metadata["validation"]["report_file"] = str(paths["report"])
    if "csv" in document_keys:
        metadata["validation"]["csv_file"] = str(paths["csv"])
    report["metadata"] = dict(metadata)
    if not document_keys:
        return {}

    paths["asset_root"].mkdir(parents=True, exist_ok=True)
    written: dict[str, str] = {}
    if "metadata" in document_keys:
        write_json(metadata, paths["metadata"])
        written["metadata"] = str(paths["metadata"])
    if "report" in document_keys:
        write_report(report, paths["report"])
        written["report"] = str(paths["report"])
    if "csv" in document_keys:
        write_report_csv(report, paths["csv"])
        written["csv"] = str(paths["csv"])
    return written


def validate_scene(
    objects: Iterable[Any],
    asset_name: str,
    source_file: str,
    output_root: str | Path,
    formats: Iterable[str] = DEFAULT_FORMATS,
    rules_file: str | Path | None = None,
    export_options: Mapping[str, Any] | None = None,
    rules_config: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Validate selected objects without writing metadata or report files."""

    object_list = list(objects)
    paths = build_output_paths(
        output_root, asset_name, formats, export_options, objects=object_list
    )
    metadata, report = _validate(
        object_list,
        asset_name,
        source_file,
        str(paths["primary_export"]),
        rules_file,
        rules_config,
    )
    return {"metadata": metadata, "report": report, "paths": paths, "exports": []}


def export_validation_documents(
    objects: Iterable[Any],
    asset_name: str,
    source_file: str,
    output_root: str | Path,
    formats: Iterable[str] = DEFAULT_FORMATS,
    rules_file: str | Path | None = None,
    document_options: Mapping[str, Any] | None = None,
    export_options: Mapping[str, Any] | None = None,
    rules_config: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Write detailed metadata and validation documents without host export."""

    result = validate_scene(
        objects=objects,
        asset_name=asset_name,
        source_file=source_file,
        output_root=output_root,
        formats=formats,
        rules_file=rules_file,
        rules_config=rules_config,
        export_options=export_options,
    )
    result["paths"]["document_options"] = document_options
    result["documents"] = _write_artifacts(
        result["metadata"], result["report"], result["paths"]
    )
    return result


def _select_objects(objects: list[Any]) -> None:
    import bpy  # type: ignore[import-not-found]

    bpy.ops.object.select_all(action="DESELECT")
    for obj in objects:
        obj.select_set(True)
    if objects:
        bpy.context.view_layer.objects.active = objects[0]


def _require_finished(result: Any, fmt: str) -> None:
    if "FINISHED" not in result:
        raise RuntimeError(f"Blender {fmt} export did not finish: {result}")


def _invoke_operator(operator: Any, filepath: Path, options: Mapping[str, Any]) -> Any:
    kwargs = {"filepath": str(filepath)}
    try:
        properties = operator.get_rna_type().properties
        kwargs.update({name: value for name, value in options.items() if properties.get(name)})
    except (AttributeError, RuntimeError, TypeError):
        kwargs.update(options)
    return operator(**kwargs)


def _export_one(
    objects: list[Any],
    fmt: str,
    filepath: Path,
    export_options: Mapping[str, Any] | None = None,
) -> None:
    import bpy  # type: ignore[import-not-found]

    filepath.parent.mkdir(parents=True, exist_ok=True)
    _select_objects(objects)
    options = _format_options(export_options, fmt)
    if fmt == "fbx":
        result = _invoke_operator(
            bpy.ops.export_scene.fbx,
            filepath,
            {
                "use_selection": bool(options.get("selected_only", True)),
                "add_leaf_bones": bool(options.get("add_leaf_bones", False)),
                "apply_unit_scale": bool(options.get("apply_unit_scale", True)),
                "use_mesh_modifiers": bool(options.get("use_mesh_modifiers", True)),
                "use_custom_props": bool(options.get("use_custom_props", False)),
                "bake_anim": bool(options.get("bake_animation", False)),
            },
        )
    elif fmt == "obj":
        if not hasattr(bpy.ops.wm, "obj_export"):
            raise RuntimeError("This Blender version has no OBJ exporter")
        result = _invoke_operator(
            bpy.ops.wm.obj_export,
            filepath,
            {
                "export_selected_objects": bool(options.get("selected_only", True)),
                "export_materials": bool(options.get("export_materials", True)),
                "export_uv": bool(options.get("export_uv", True)),
                "export_normals": bool(options.get("export_normals", True)),
                "export_triangulated_mesh": bool(options.get("triangulate", False)),
            },
        )
    elif fmt == "gltf":
        result = _invoke_operator(
            bpy.ops.export_scene.gltf,
            filepath,
            {
                "use_selection": bool(options.get("selected_only", True)),
                "export_format": "GLB" if bool(options.get("binary", True)) else "GLTF_SEPARATE",
                "export_materials": "EXPORT" if bool(options.get("export_materials", True)) else "NONE",
                "export_skins": bool(options.get("export_skins", True)),
                "export_morph": bool(options.get("export_morph", True)),
                "export_animations": bool(options.get("export_animations", False)),
            },
        )
    elif fmt == "usd":
        if not hasattr(bpy.ops.wm, "usd_export"):
            raise RuntimeError("This Blender version has no USD exporter")
        result = _invoke_operator(
            bpy.ops.wm.usd_export,
            filepath,
            {
                "selected_objects_only": bool(options.get("selected_only", True)),
                "export_materials": bool(options.get("export_materials", True)),
                "export_uvmaps": bool(options.get("export_uvmaps", True)),
                "export_normals": bool(options.get("export_normals", True)),
                "export_animation": bool(options.get("export_animation", False)),
            },
        )
    else:
        raise ValueError(f"Unsupported Blender export format: {fmt}")
    _require_finished(result, fmt)
    if not filepath.is_file():
        raise RuntimeError(f"Blender reported {fmt} success but no file was created")


def export_scene(
    objects: Iterable[Any],
    asset_name: str,
    source_file: str,
    output_root: str | Path,
    formats: Iterable[str] = DEFAULT_FORMATS,
    rules_file: str | Path | None = None,
    export_options: Mapping[str, Any] | None = None,
    document_options: Mapping[str, Any] | None = None,
    rules_config: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Validate, export selected objects, and write the final shared report."""

    object_list = list(objects)
    paths = build_output_paths(
        output_root, asset_name, formats, export_options, objects=object_list
    )
    paths["document_options"] = document_options
    metadata, report = _validate(
        object_list,
        asset_name,
        source_file,
        str(paths["primary_export"]),
        rules_file,
        rules_config,
    )
    exports: list[dict[str, Any]] = []
    if report["passed"]:
        for fmt, filepath in paths["export_paths"].items():
            try:
                _export_one(object_list, fmt, filepath, export_options)
                exports.append({"format": fmt, "filepath": str(filepath), "success": True})
            except Exception as exc:
                exports.append(
                    {
                        "format": fmt,
                        "filepath": str(filepath),
                        "success": False,
                        "error": repr(exc),
                    }
                )
                report["issues"].append(
                    make_issue(
                        "export.failed",
                        "error",
                        "export",
                        f"{fmt.upper()} export failed: {exc}",
                        current_value=str(exc),
                        expected_value="successful Blender export",
                        fix_level="manual",
                        source="art_pipeline_toolkit",
                    )
                )
        report = _refresh_report(report, metadata)
    report["exports"] = list(exports)
    documents = _write_artifacts(metadata, report, paths)
    return {
        "metadata": metadata,
        "report": report,
        "paths": paths,
        "exports": exports,
        "documents": documents,
    }


def format_summary(result: Mapping[str, Any], include_paths: bool = False) -> str:
    """Make a compact multiline result suitable for a Blender panel."""

    report = result["report"]
    lines = [
        f"Errors {report['summary']['error']} / Warnings {report['summary']['warning']}",
    ]
    if include_paths:
        if "documents" in result:
            for name, path in result.get("documents", {}).items():
                lines.append(f"{name}: {path}")
        else:
            lines.append(f"Report: {result['paths']['report']}")
    for issue in report.get("issues", []):
        lines.append(f"[{issue['severity']}] {issue['message']}")
    for export in result.get("exports", []):
        status = "OK" if export["success"] else f"FAILED: {export.get('error', '')}"
        lines.append(f"[{export['format'].upper()}] {status} -> {export['filepath']}")
    return "\n".join(lines)
