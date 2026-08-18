"""Discover DCC export pairs and expose a small UE5 import entry point."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Iterable, Mapping


def _blender_metadata_for(asset_path: Path) -> Path:
    """Return the metadata path produced beside Blender's format folders."""

    asset_root = (
        asset_path.parent.parent
        if asset_path.parent.name.casefold() == "fbx"
        else asset_path.parent
    )
    return asset_root / f"{asset_path.stem}.metadata.json"


def discover_export_pairs(input_dir: str | Path) -> list[dict[str, Any]]:
    """Find FBX files and Blender-rooted metadata without importing anything.

    Blender writes metadata at the asset root and FBX files below the ``fbx``
    directory. A missing metadata file is returned as a non-ready pair so a
    caller can report it to an artist instead of silently skipping the asset.
    """

    root = Path(input_dir)
    if not root.is_dir():
        raise NotADirectoryError(str(root))

    pairs: list[dict[str, Any]] = []
    for asset_path in sorted(root.rglob("*")):
        if not asset_path.is_file() or asset_path.suffix.lower() != ".fbx":
            continue
        metadata_path = _blender_metadata_for(asset_path)
        ready = metadata_path.is_file()
        pairs.append(
            {
                "asset_file": str(asset_path),
                "metadata_file": str(metadata_path) if ready else None,
                "ready": ready,
                "issues": []
                if ready
                else [
                    {
                        "rule_id": "metadata.missing",
                        "severity": "error",
                        "message": f"Missing Blender metadata for {asset_path.name}",
                    }
                ],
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


def import_asset_tasks(
    pairs: Iterable[Mapping[str, Any]],
    destination_path: str = "/Game/Imported",
    unreal_module: Any | None = None,
) -> list[Any]:
    """Create Unreal import tasks for ready pairs.

    The function is intentionally a thin host adapter.  Import settings and
    the resulting assets still need manual UE5 validation.
    """

    unreal = _resolve_unreal(unreal_module)
    tasks: list[Any] = []
    for pair in pairs:
        if not pair.get("ready"):
            continue
        asset_file = pair.get("asset_file")
        if not asset_file:
            continue
        task = unreal.AssetImportTask()
        task.filename = str(asset_file)
        task.destination_path = destination_path
        task.destination_name = Path(str(asset_file)).stem
        task.replace_existing = True
        task.automated = True
        task.save = True
        tasks.append(task)

    if tasks:
        asset_tools = unreal.AssetToolsHelpers.get_asset_tools()
        asset_tools.import_asset_tasks(tasks)
    return tasks
