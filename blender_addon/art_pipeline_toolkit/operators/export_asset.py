"""Export operator bridge."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Iterable, Mapping

from ...pipeline_export import export_selected_fbx, object_file_stem, write_export_bundle
from ..host_export import safe_asset_name


def export_asset(
    objects: Iterable[Any],
    output_dir: str | Path,
    asset_name: str,
    source_file: str,
    export_file: str | None = None,
    validation: Mapping[str, Any] | None = None,
    perform_fbx_export: bool = False,
) -> dict[str, Any]:
    objects = list(objects)
    output = Path(output_dir) / safe_asset_name(asset_name)
    stem = object_file_stem(objects)
    fbx_path = Path(export_file) if export_file else output / f"{stem}.fbx"
    if perform_fbx_export:
        export_selected_fbx(objects, fbx_path)
    return write_export_bundle(
        output,
        asset_name,
        source_file,
        str(fbx_path),
        objects,
        validation=validation,
        file_stem=stem,
    )
