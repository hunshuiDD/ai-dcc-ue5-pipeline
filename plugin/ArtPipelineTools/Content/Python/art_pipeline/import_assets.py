"""Discover DCC export pairs and expose a small UE5 import entry point."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Iterable, Mapping

from shared.contracts import read_json, validate_metadata


SCHEMA_VERSION = 1
_PACKAGE_PATH = re.compile(r"/Game(?:/[A-Za-z0-9_]+)*")
_ASSET_NAME = re.compile(r"[A-Za-z0-9_]+")
_MISSING = object()


def _blender_metadata_for(asset_path: Path) -> Path:
    """Return the metadata path produced beside Blender's format folders."""

    asset_root = (
        asset_path.parent.parent
        if asset_path.parent.name.casefold() == "fbx"
        else asset_path.parent
    )
    return asset_root / f"{asset_path.stem}.metadata.json"


def _issue(rule_id: str, message: str) -> dict[str, str]:
    return {"rule_id": rule_id, "severity": "error", "message": message}


def _is_within(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
    except ValueError:
        return False
    return True


def _metadata_issues(
    asset_path: Path,
    metadata_path: Path,
    *,
    allow_review_pending: bool,
) -> tuple[dict[str, Any] | None, list[dict[str, str]]]:
    if not asset_path.is_file() or asset_path.suffix.casefold() != ".fbx":
        return None, [_issue("asset.invalid", f"FBX file is missing or invalid: {asset_path}")]
    if not metadata_path.is_file():
        return None, [
            _issue(
                "metadata.missing",
                f"Missing Blender metadata for {asset_path.name}",
            )
        ]

    pair_root = metadata_path.parent.resolve()
    resolved_asset = asset_path.resolve()
    resolved_metadata = metadata_path.resolve()
    if not _is_within(resolved_asset, pair_root) or not _is_within(
        resolved_metadata,
        pair_root,
    ):
        return None, [
            _issue(
                "pair.path_outside_asset_root",
                f"FBX or metadata resolves outside the asset root for {asset_path.name}",
            )
        ]

    try:
        metadata = read_json(resolved_metadata)
    except (OSError, ValueError) as exc:
        return None, [
            _issue(
                "metadata.invalid_json",
                f"Cannot read metadata for {asset_path.name}: {type(exc).__name__}",
            )
        ]

    contract_errors = validate_metadata(metadata)
    if contract_errors:
        return None, [
            _issue(
                "metadata.invalid",
                f"Invalid metadata for {asset_path.name}: {'; '.join(contract_errors)}",
            )
        ]

    issues: list[dict[str, str]] = []
    if metadata.get("schema_version") != SCHEMA_VERSION:
        issues.append(
            _issue(
                "metadata.schema_unsupported",
                f"Expected metadata schema {SCHEMA_VERSION} for {asset_path.name}",
            )
        )

    asset_name = str(metadata.get("asset_name", ""))
    if asset_name.casefold() != asset_path.stem.casefold():
        issues.append(
            _issue(
                "metadata.asset_name_mismatch",
                f"Metadata asset_name does not match {asset_path.name}",
            )
        )

    export_file = str(metadata.get("export_file", ""))
    export_path = Path(export_file.replace("\\", "/"))
    if not export_path.is_absolute():
        export_path = pair_root / export_path
    if export_path.resolve() != resolved_asset:
        issues.append(
            _issue(
                "metadata.export_file_mismatch",
                f"Metadata export_file does not identify {asset_path.name}",
            )
        )

    validation = metadata.get("validation", {})
    if validation.get("passed") is not True:
        issues.append(
            _issue(
                "validation.failed",
                f"DCC validation did not pass for {asset_path.name}",
            )
        )
    validation_issues = validation.get("issues")
    if not isinstance(validation_issues, list):
        issues.append(
            _issue(
                "validation.invalid",
                f"DCC validation issues must be a list for {asset_path.name}",
            )
        )
    elif any(
        isinstance(item, Mapping)
        and str(item.get("severity", "")).casefold() == "error"
        for item in validation_issues
    ):
        issues.append(
            _issue(
                "validation.has_errors",
                f"DCC validation contains an error for {asset_path.name}",
            )
        )

    review_status = str(validation.get("status", "")).casefold()
    if review_status == "pending_human_visual_review" and not allow_review_pending:
        issues.append(
            _issue(
                "validation.review_pending",
                f"Human visual review is still pending for {asset_path.name}",
            )
        )
    if review_status in {"rejected", "failed"} or review_status.endswith(
        ("_rejected", "_failed")
    ):
        issues.append(
            _issue(
                "validation.status_blocked",
                f"Validation status {review_status!r} blocks {asset_path.name}",
            )
        )
    return metadata, issues


def discover_export_pairs(
    input_dir: str | Path,
    *,
    allow_review_pending: bool = False,
) -> list[dict[str, Any]]:
    """Find and validate FBX/metadata pairs without importing anything."""

    if not isinstance(allow_review_pending, bool):
        raise ValueError("allow_review_pending must be a boolean")
    root = Path(input_dir)
    if not root.is_dir():
        raise NotADirectoryError(str(root))

    pairs: list[dict[str, Any]] = []
    for asset_path in sorted(root.rglob("*")):
        if not asset_path.is_file() or asset_path.suffix.lower() != ".fbx":
            continue
        metadata_path = _blender_metadata_for(asset_path)
        _, issues = _metadata_issues(
            asset_path,
            metadata_path,
            allow_review_pending=allow_review_pending,
        )
        pairs.append(
            {
                "asset_file": str(asset_path),
                "metadata_file": str(metadata_path) if metadata_path.is_file() else None,
                "ready": not issues,
                "issues": issues,
            }
        )
    return pairs


def _resolve_unreal(unreal_module: Any | None) -> Any:
    if unreal_module is not None:
        return unreal_module
    try:
        import unreal  # type: ignore[import-not-found]
    except ModuleNotFoundError as exc:
        raise RuntimeError("UE5 import requires the Unreal Editor Python host") from exc
    return unreal


def _set_editor_property(target: Any, name: str, value: Any) -> None:
    setter = getattr(target, "set_editor_property", None)
    if callable(setter):
        setter(name, value)
        return
    setattr(target, name, value)


def _get_editor_property(target: Any, name: str) -> Any:
    getter = getattr(target, "get_editor_property", None)
    if callable(getter):
        return getter(name)
    return getattr(target, name, _MISSING)


def _validate_destination(destination_path: str, asset_names: Iterable[str]) -> str:
    destination_root = str(destination_path)
    if _PACKAGE_PATH.fullmatch(destination_root) is None:
        raise ValueError(f"Invalid Unreal destination package path: {destination_root}")
    for asset_name in asset_names:
        if _ASSET_NAME.fullmatch(asset_name) is None:
            raise ValueError(f"Invalid Unreal asset name: {asset_name}")
    return destination_root


def _build_fbx_settings(unreal: Any, asset_type: str) -> tuple[Any, Any]:
    factory_type = getattr(unreal, "FbxFactory", None)
    import_ui_type = getattr(unreal, "FbxImportUI", None)
    if not callable(factory_type) or not callable(import_ui_type):
        raise RuntimeError("FBX import requires FbxFactory/FbxImportUI")

    factory = factory_type()
    options = import_ui_type()
    _set_editor_property(options, "import_materials", False)
    _set_editor_property(options, "import_textures", False)

    if asset_type.casefold() == "environment_prop":
        import_type = getattr(
            getattr(unreal, "FBXImportType", None),
            "FBXIT_STATIC_MESH",
            None,
        )
        normal_method = getattr(
            getattr(unreal, "FBXNormalImportMethod", None),
            "FBXNIM_IMPORT_NORMALS_AND_TANGENTS",
            None,
        )
        if import_type is None or normal_method is None:
            raise RuntimeError("environment_prop import enums are unavailable")
        static_mesh_data = _get_editor_property(options, "static_mesh_import_data")
        if static_mesh_data is _MISSING or static_mesh_data is None:
            raise RuntimeError("FbxImportUI.static_mesh_import_data is unavailable")
        _set_editor_property(options, "automated_import_should_detect_type", False)
        _set_editor_property(options, "import_mesh", True)
        _set_editor_property(options, "import_as_skeletal", False)
        _set_editor_property(options, "import_animations", False)
        _set_editor_property(options, "mesh_type_to_import", import_type)
        _set_editor_property(
            static_mesh_data,
            "normal_import_method",
            normal_method,
        )
        _set_editor_property(static_mesh_data, "generate_lightmap_u_vs", False)
        _set_editor_property(static_mesh_data, "auto_generate_collision", False)

    # UE 5.8 FbxFactory has no import_ui Editor property; task.options carries it.
    return factory, options


def import_asset_tasks(
    pairs: Iterable[Mapping[str, Any]],
    destination_path: str = "/Game/Imported",
    unreal_module: Any | None = None,
    *,
    allow_review_pending: bool = False,
) -> list[Any]:
    """Validate a complete batch, then create and submit Unreal import tasks."""

    if not isinstance(allow_review_pending, bool):
        raise ValueError("allow_review_pending must be a boolean")
    unreal = _resolve_unreal(unreal_module)
    validated: list[tuple[Path, Mapping[str, Any]]] = []
    for pair in pairs:
        asset_value = pair.get("asset_file")
        if not asset_value:
            raise ValueError("Import pair is missing asset_file")
        asset_path = Path(str(asset_value))
        metadata_path = _blender_metadata_for(asset_path)
        metadata, issues = _metadata_issues(
            asset_path,
            metadata_path,
            allow_review_pending=allow_review_pending,
        )
        if issues or metadata is None:
            details = "; ".join(issue["message"] for issue in issues)
            raise ValueError(f"Import pair is blocked: {details}")
        validated.append((asset_path, metadata))

    if not validated:
        return []

    asset_names = [str(metadata["asset_name"]) for _, metadata in validated]
    destination_root = _validate_destination(destination_path, asset_names)
    names: set[str] = set()
    for destination_name in asset_names:
        key = destination_name.casefold()
        if key in names:
            raise ValueError(f"Duplicate import target in batch: {destination_name}")
        names.add(key)

    editor_asset_library = getattr(unreal, "EditorAssetLibrary", None)
    does_asset_exist = getattr(editor_asset_library, "does_asset_exist", None)
    if not callable(does_asset_exist):
        raise RuntimeError("UE5 import requires EditorAssetLibrary.does_asset_exist")
    for destination_name in asset_names:
        target_path = f"{destination_root}/{destination_name}"
        exists = does_asset_exist(target_path)
        if not isinstance(exists, bool):
            raise RuntimeError("UE did not confirm whether the target exists")
        if exists:
            raise FileExistsError(f"Import target already exists: {target_path}")

    task_type = getattr(unreal, "AssetImportTask", None)
    helpers = getattr(unreal, "AssetToolsHelpers", None)
    get_asset_tools = getattr(helpers, "get_asset_tools", None)
    if not callable(task_type) or not callable(get_asset_tools):
        raise RuntimeError("UE5 asset import task APIs are unavailable")
    asset_tools = get_asset_tools()
    submit_tasks = getattr(asset_tools, "import_asset_tasks", None)
    if not callable(submit_tasks):
        raise RuntimeError("UE5 AssetTools.import_asset_tasks is unavailable")

    settings = [
        _build_fbx_settings(unreal, str(metadata.get("asset_type", "")))
        for _, metadata in validated
    ]
    tasks: list[Any] = []
    for (asset_path, metadata), (factory, options) in zip(validated, settings):
        task = task_type()
        _set_editor_property(task, "filename", str(asset_path.resolve()))
        _set_editor_property(task, "destination_path", destination_root)
        _set_editor_property(task, "destination_name", str(metadata["asset_name"]))
        _set_editor_property(task, "replace_existing", False)
        _set_editor_property(task, "automated", True)
        _set_editor_property(task, "save", True)
        _set_editor_property(task, "factory", factory)
        _set_editor_property(task, "options", options)
        tasks.append(task)

    submit_tasks(tasks)
    return tasks
