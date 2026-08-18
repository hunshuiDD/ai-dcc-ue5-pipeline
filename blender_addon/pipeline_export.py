"""Build shared metadata from Blender objects without requiring ``bpy``.

The pure functions are usable in offline tests with small fake objects.  The
actual FBX operator is intentionally isolated behind a lazy Blender import so
that importing this module never claims that a host export was performed.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from shared.contracts import make_metadata, write_json


def _value(obj: Any, name: str, default: Any = None) -> Any:
    if isinstance(obj, Mapping):
        value = obj.get(name, default)
    else:
        value = getattr(obj, name, default)
    return default if value is None else value


def _length(value: Any, default: int = 0) -> int:
    if value is None:
        return default
    if isinstance(value, int):
        return max(0, value)
    try:
        return max(0, len(value))
    except TypeError:
        return default


def _triangle_count(obj: Any) -> int:
    explicit = _value(obj, "triangle_count", None)
    if explicit is not None:
        return max(0, int(explicit))
    data = _value(obj, "data", None)
    polygons = _value(data, "polygons", None)
    return _length(polygons)


def _uv_layer_count(obj: Any) -> int:
    explicit = _value(obj, "uv_layers", None)
    if explicit is not None:
        return _length(explicit)
    data = _value(obj, "data", None)
    return _length(_value(data, "uv_layers", None))


def _dimensions(obj: Any) -> list[float] | None:
    value = _value(obj, "dimensions", None)
    if value is None:
        return None
    try:
        result = [float(component) for component in value]
    except (TypeError, ValueError):
        return None
    return result if len(result) == 3 else None


def _material_names(obj: Any) -> list[str] | None:
    data = _value(obj, "data", None)
    materials = _value(obj, "materials", _value(data, "materials", None))
    if materials is None:
        return None
    names: list[str] = []
    for material in materials:
        if isinstance(material, str):
            names.append(material)
        else:
            names.append(str(_value(material, "name", "")))
    return names


def _derived_count(obj: Any, collection_name: str) -> int | None:
    data = _value(obj, "data", None)
    collection = _value(data, collection_name, None)
    if collection is None:
        return None
    return _length(collection)


def build_object_metadata(obj: Any) -> dict[str, Any]:
    """Extract stable, low-cost statistics from a DCC object-like value."""

    source = _value(obj, "native", obj)
    obj_type = str(_value(source, "type", _value(obj, "obj_type", "UNKNOWN")))
    if obj_type.lower() == "mesh":
        obj_type = "MESH"
    elif obj_type.lower() == "armature":
        obj_type = "ARMATURE"

    material_slots = _value(source, "material_slots", None)
    if material_slots is None:
        material_slots = _value(_value(source, "data", None), "materials", None)
    result: dict[str, Any] = {
        "name": str(_value(source, "name", _value(obj, "name", "Unnamed"))),
        "type": obj_type,
        "triangles": _triangle_count(source),
        "material_slots": _length(material_slots),
        "uv_layers": _uv_layer_count(source),
    }
    dimensions = _dimensions(source)
    if dimensions is not None:
        result["dimensions"] = dimensions

    scale = _value(source, "scale", None)
    if scale is not None:
        try:
            scale_values = [float(component) for component in scale]
        except (TypeError, ValueError):
            scale_values = []
        if len(scale_values) == 3:
            result["scale"] = scale_values

    materials = _material_names(source)
    if materials is not None:
        result["materials"] = materials

    for source_name, output_name in (
        ("bone_count", "bone_count"),
        ("morph_target_count", "morph_targets"),
    ):
        value = _value(source, source_name, None)
        if value is None:
            value = _value(obj, source_name, None)
        if value is not None:
            result[output_name] = max(0, int(value))

    if obj_type == "ARMATURE" and "bone_count" not in result:
        bone_count = _derived_count(source, "bones")
        if bone_count is not None:
            result["bone_count"] = bone_count
    if obj_type == "MESH" and "morph_targets" not in result:
        shape_keys = _value(_value(source, "data", None), "shape_keys", None)
        morph_targets = _length(_value(shape_keys, "key_blocks", None))
        if morph_targets:
            result["morph_targets"] = max(0, morph_targets - 1)
    return result


def _safe_asset_name(asset_name: str) -> str:
    candidate = str(asset_name).strip()
    if not candidate or candidate in {".", ".."}:
        raise ValueError("asset_name must not be empty")
    if Path(candidate).name != candidate or "/" in candidate or "\\" in candidate:
        raise ValueError("asset_name must be a file name, not a path")
    return candidate


def _safe_file_name(name: str, fallback: str = "export") -> str:
    candidate = str(name).strip()
    if not candidate or candidate in {".", ".."}:
        return fallback
    return "".join("_" if char in '<>:"/\\|?*' else char for char in candidate) or fallback


def object_file_stem(objects: Iterable[Any]) -> str:
    """Return a stable file stem from original object names, never the asset folder name."""

    names = []
    for obj in objects:
        name = obj.get("name", "") if isinstance(obj, Mapping) else getattr(obj, "name", "")
        if str(name).strip():
            names.append(_safe_file_name(str(name)))
    if not names:
        return "export"
    if len(names) == 1:
        return names[0]
    return f"{names[0]}_and_{len(names)}_objects"


def build_export_metadata(
    asset_name: str,
    source_file: str,
    export_file: str,
    objects: Iterable[Any],
    validation: Mapping[str, Any] | None = None,
    asset_type: str = "asset",
) -> dict[str, Any]:
    safe_name = _safe_asset_name(asset_name)
    object_metadata = [
        dict(value) if isinstance(value, Mapping) else build_object_metadata(value)
        for value in objects
    ]
    return make_metadata(
        asset_name=safe_name,
        asset_type=asset_type,
        source_file=source_file,
        export_file=export_file,
        objects=object_metadata,
        validation=validation or {"passed": True, "issues": []},
    )


def write_export_bundle(
    output_dir: str | Path,
    asset_name: str,
    source_file: str,
    export_file: str,
    objects: Iterable[Any],
    validation: Mapping[str, Any] | None = None,
    asset_type: str = "asset",
    file_stem: str | None = None,
) -> dict[str, Any]:
    """Write only the metadata sidecar for one planned export.

    This function does not create an FBX.  The caller must run the host export
    operator separately and pass the same ``export_file`` into this function.
    """

    object_list = list(objects)
    metadata = build_export_metadata(
        asset_name=asset_name,
        source_file=source_file,
        export_file=export_file,
        objects=object_list,
        validation=validation,
        asset_type=asset_type,
    )
    stem = _safe_file_name(file_stem or object_file_stem(object_list))
    output_path = Path(output_dir) / f"{stem}.metadata.json"
    write_json(metadata, output_path)
    return {"metadata": metadata, "metadata_path": str(output_path)}


def export_selected_fbx(objects: Iterable[Any], filepath: str | Path) -> str:
    """Export selected objects through Blender when called inside Blender.

    This is a host operation and is not covered by the offline tests.  It is
    intentionally explicit so a missing Blender host fails loudly instead of
    silently producing a false export result.
    """

    try:
        import bpy  # type: ignore[import-not-found]
    except ModuleNotFoundError as exc:
        raise RuntimeError("export_selected_fbx requires a Blender Python host") from exc

    output_path = Path(filepath)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.object.select_all(action="DESELECT")
    selected = list(objects)
    for obj in selected:
        if hasattr(obj, "select_set"):
            obj.select_set(True)
    if not selected:
        raise ValueError("At least one object is required for FBX export")
    result = bpy.ops.export_scene.fbx(
        filepath=str(output_path),
        use_selection=True,
        apply_unit_scale=True,
    )
    if "FINISHED" not in result:
        raise RuntimeError(f"Blender FBX export did not finish: {result}")
    return str(output_path)
