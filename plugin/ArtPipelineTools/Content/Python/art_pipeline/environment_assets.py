"""Approved-only UE5 import and readback for one validated environment bundle."""

from __future__ import annotations

import copy
import json
import math
import re
from pathlib import Path
from typing import Any, Callable

from shared.environment_bundle import load_environment_bundle


_PACKAGE_SEGMENT_RE = re.compile(r"[A-Za-z0-9_]+")
_BASE_TEXTURE_NAME = "T_DaniyaRuinStone_BaseColor"
_MASK_TEXTURE_NAME = "T_DaniyaRuinStone_PatternMask"
_MASTER_NAME = "M_DaniyaRuinStone"
_INSTANCE_NAME = "MI_DaniyaRuinStone"


def _package_root(value: str) -> str:
    if not isinstance(value, str) or not value.startswith("/Game/"):
        raise ValueError("destination_root must be below /Game")
    stripped = value.rstrip("/")
    parts = stripped.split("/")[2:]
    if not parts or any(_PACKAGE_SEGMENT_RE.fullmatch(part) is None for part in parts):
        raise ValueError("destination_root contains an invalid Unreal package segment")
    return stripped


def _read_metadata(root: Path, relative: str) -> dict[str, Any]:
    value = json.loads(root.joinpath(*relative.split("/")).read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"Metadata must be an object: {relative}")
    return value


def build_environment_import_plan(
    manifest_path: str | Path,
    destination_root: str = "/Game/AIGCEnvDemo",
) -> dict[str, Any]:
    """Build a complete, host-free import plan from a validated manifest."""

    bundle = load_environment_bundle(manifest_path)
    manifest = Path(manifest_path).resolve(strict=True)
    bundle_root = manifest.parent
    destination = _package_root(destination_root)
    version_path = f"{destination}/{bundle['bundle_id']}/{bundle['version']}"
    destinations = {
        "meshes": f"{version_path}/Meshes",
        "textures": f"{version_path}/Textures",
        "materials": f"{version_path}/Materials",
    }

    meshes = []
    for record in bundle["meshes"]:
        metadata = _read_metadata(bundle_root, record["metadata_file"])
        geometry = metadata["objects"][0]
        meshes.append(
            {
                "name": record["name"],
                "source_file": str(bundle_root.joinpath(*record["file"].split("/"))),
                "metadata_file": str(
                    bundle_root.joinpath(*record["metadata_file"].split("/"))
                ),
                "asset_path": f"{destinations['meshes']}/{record['name']}",
                "expected": {
                    "triangles": geometry["triangles"],
                    "uv_channels": geometry["uv_layers"],
                    "dimensions_cm": [float(value) * 100.0 for value in geometry["dimensions"]],
                    "material_slots": 1,
                },
            }
        )

    textures = {
        "base_color": {
            "role": "base_color",
            "source_file": str(
                bundle_root.joinpath(*bundle["textures"]["base_color"]["file"].split("/"))
            ),
            "asset_name": _BASE_TEXTURE_NAME,
            "asset_path": f"{destinations['textures']}/{_BASE_TEXTURE_NAME}",
            "expected": {
                "width": 1024,
                "height": 1024,
                "srgb": True,
                "compression": "TC_DEFAULT",
                "address_x": "TA_WRAP",
                "address_y": "TA_WRAP",
            },
        },
        "pattern_mask": {
            "role": "pattern_mask",
            "source_file": str(
                bundle_root.joinpath(*bundle["textures"]["pattern_mask"]["file"].split("/"))
            ),
            "asset_name": _MASK_TEXTURE_NAME,
            "asset_path": f"{destinations['textures']}/{_MASK_TEXTURE_NAME}",
            "expected": {
                "width": 1024,
                "height": 1024,
                "srgb": False,
                "compression": "TC_MASKS",
                "address_x": "TA_CLAMP",
                "address_y": "TA_CLAMP",
            },
        },
    }
    material_values = bundle["material"]
    material = {
        "master_name": _MASTER_NAME,
        "master_path": f"{destinations['materials']}/{_MASTER_NAME}",
        "instance_name": _INSTANCE_NAME,
        "instance_path": f"{destinations['materials']}/{_INSTANCE_NAME}",
        "base_uv": material_values["base_uv"],
        "pattern_uv": material_values["pattern_uv"],
        "parameters": {
            "BaseColorTexture": textures["base_color"]["asset_path"],
            "PatternMaskTexture": textures["pattern_mask"]["asset_path"],
            "DecorationColor": copy.deepcopy(material_values["decoration_color"]),
            "Roughness": material_values["roughness"],
            "Metallic": material_values["metallic"],
        },
    }
    return {
        "schema_version": 1,
        "bundle_id": bundle["bundle_id"],
        "version": bundle["version"],
        "state": bundle["state"],
        "status": "planned",
        "manifest_path": str(manifest),
        "destination_root": destination,
        "version_path": version_path,
        "destinations": destinations,
        "meshes": meshes,
        "textures": textures,
        "material": material,
        "bindings": [
            {"mesh_path": mesh["asset_path"], "material_path": material["instance_path"]}
            for mesh in meshes
        ],
        "requires_human_approval": True,
        "approved": False,
        "visual_status": "pending",
        "published": False,
    }


def _resolve_unreal(unreal_module: Any | None) -> Any:
    if unreal_module is not None:
        return unreal_module
    try:
        import unreal  # type: ignore[import-not-found]
    except ModuleNotFoundError as exc:
        raise RuntimeError("UE5 environment import requires the Unreal Editor Python host") from exc
    return unreal


def _editor_asset_library(unreal: Any) -> Any:
    library = getattr(unreal, "EditorAssetLibrary", None)
    if library is None:
        raise RuntimeError("EditorAssetLibrary is unavailable")
    return library


def _expected_asset_paths(plan: dict[str, Any]) -> list[str]:
    return (
        [mesh["asset_path"] for mesh in plan["meshes"]]
        + [texture["asset_path"] for texture in plan["textures"].values()]
        + [plan["material"]["master_path"], plan["material"]["instance_path"]]
    )


def _assert_empty_version(plan: dict[str, Any], unreal: Any) -> None:
    library = _editor_asset_library(unreal)
    does_asset_exist = getattr(library, "does_asset_exist", None)
    does_directory_exist = getattr(library, "does_directory_exist", None)
    list_assets = getattr(library, "list_assets", None)
    if not callable(does_asset_exist) or not callable(does_directory_exist) or not callable(list_assets):
        raise RuntimeError(
            "Cannot prove the version directory is empty; required EditorAssetLibrary APIs are missing"
        )
    conflicts = [path for path in _expected_asset_paths(plan) if does_asset_exist(path)]
    if does_directory_exist(plan["version_path"]):
        conflicts.extend(
            str(path)
            for path in list_assets(plan["version_path"], recursive=True, include_folder=False)
        )
    conflicts = sorted(set(conflicts))
    if conflicts:
        raise FileExistsError("Environment version directory is not empty: " + ", ".join(conflicts))


def _set_property(target: Any, name: str, value: Any) -> None:
    setter = getattr(target, "set_editor_property", None)
    if callable(setter):
        setter(name, value)
        return
    if hasattr(target, name):
        setattr(target, name, value)
        return
    raise RuntimeError(f"Required editor property is unavailable: {name}")


def _get_property(target: Any, name: str) -> Any:
    getter = getattr(target, "get_editor_property", None)
    if callable(getter):
        return getter(name)
    if hasattr(target, name):
        return getattr(target, name)
    raise RuntimeError(f"Required editor property is unavailable: {name}")


def _imported_paths(task: Any) -> list[str]:
    try:
        paths = _get_property(task, "imported_object_paths")
    except Exception:
        paths = None
    return [str(path) for path in (paths or [])]


def _append_unique(items: list[str], values: list[str]) -> None:
    for value in values:
        if value not in items:
            items.append(value)


def _load_asset(unreal: Any, path: str) -> Any:
    loader = getattr(_editor_asset_library(unreal), "load_asset", None)
    if not callable(loader):
        raise RuntimeError("EditorAssetLibrary.load_asset is unavailable")
    asset = loader(path)
    if asset is None:
        raise RuntimeError(f"UE5 could not load expected asset: {path}")
    return asset


def _enum(unreal: Any, type_name: str, member_name: str) -> Any:
    enum_type = getattr(unreal, type_name, None)
    value = getattr(enum_type, member_name, None)
    if value is None:
        raise RuntimeError(f"Required Unreal enum is unavailable: {type_name}.{member_name}")
    return value


def _import_textures(
    plan: dict[str, Any], unreal: Any, created_paths: list[str]
) -> dict[str, Any]:
    task_type = getattr(unreal, "AssetImportTask", None)
    factory_type = getattr(unreal, "TextureFactory", None)
    helpers = getattr(unreal, "AssetToolsHelpers", None)
    get_tools = getattr(helpers, "get_asset_tools", None)
    if not callable(task_type) or not callable(factory_type) or not callable(get_tools):
        raise RuntimeError("UE5 texture import APIs are unavailable")
    submit = getattr(get_tools(), "import_asset_tasks", None)
    if not callable(submit):
        raise RuntimeError("AssetTools.import_asset_tasks is unavailable")

    tasks = []
    for record in plan["textures"].values():
        task = task_type()
        _set_property(task, "filename", record["source_file"])
        _set_property(task, "destination_path", plan["destinations"]["textures"])
        _set_property(task, "destination_name", record["asset_name"])
        _set_property(task, "replace_existing", False)
        _set_property(task, "automated", True)
        _set_property(task, "save", False)
        _set_property(task, "factory", factory_type())
        tasks.append(task)
    submit(tasks)
    for task in tasks:
        _append_unique(created_paths, _imported_paths(task))

    assets: dict[str, Any] = {}
    for role, record in plan["textures"].items():
        texture = _load_asset(unreal, record["asset_path"])
        _append_unique(created_paths, [record["asset_path"]])
        expected = record["expected"]
        _set_property(texture, "srgb", expected["srgb"])
        _set_property(
            texture,
            "compression_settings",
            _enum(unreal, "TextureCompressionSettings", expected["compression"]),
        )
        _set_property(texture, "address_x", _enum(unreal, "TextureAddress", expected["address_x"]))
        _set_property(texture, "address_y", _enum(unreal, "TextureAddress", expected["address_y"]))
        assets[role] = texture
    return assets


def _asset_tools(unreal: Any) -> Any:
    helpers = getattr(unreal, "AssetToolsHelpers", None)
    getter = getattr(helpers, "get_asset_tools", None)
    if not callable(getter):
        raise RuntimeError("AssetToolsHelpers.get_asset_tools is unavailable")
    tools = getter()
    if not callable(getattr(tools, "create_asset", None)):
        raise RuntimeError("AssetTools.create_asset is unavailable")
    return tools


def _create_asset(
    unreal: Any,
    name: str,
    destination: str,
    class_name: str,
    factory_name: str,
) -> Any:
    asset_class = getattr(unreal, class_name, None)
    factory_type = getattr(unreal, factory_name, None)
    if asset_class is None or not callable(factory_type):
        raise RuntimeError(f"UE5 asset type is unavailable: {class_name}/{factory_name}")
    asset = _asset_tools(unreal).create_asset(name, destination, asset_class, factory_type())
    if asset is None:
        raise RuntimeError(f"UE5 failed to create asset: {destination}/{name}")
    return asset


def _expression(unreal: Any, library: Any, material: Any, class_name: str, x: int, y: int) -> Any:
    expression_class = getattr(unreal, class_name, None)
    create = getattr(library, "create_material_expression", None)
    if expression_class is None or not callable(create):
        raise RuntimeError(f"Material expression API is unavailable: {class_name}")
    expression = create(material, expression_class, x, y)
    if expression is None:
        raise RuntimeError(f"UE5 failed to create material expression: {class_name}")
    return expression


def _connect_expression(library: Any, source: Any, output: str, target: Any, input_name: str) -> None:
    connect = getattr(library, "connect_material_expressions", None)
    if not callable(connect) or connect(source, output, target, input_name) is not True:
        raise RuntimeError(f"Failed material connection: {output} -> {input_name}")


def _connect_property(library: Any, source: Any, output: str, property_value: Any) -> None:
    connect = getattr(library, "connect_material_property", None)
    if not callable(connect) or connect(source, output, property_value) is not True:
        raise RuntimeError(f"Failed material property connection: {output}")


def _linear_color(unreal: Any, values: list[float]) -> Any:
    color_type = getattr(unreal, "LinearColor", None)
    if not callable(color_type):
        raise RuntimeError("LinearColor is unavailable")
    return color_type(float(values[0]), float(values[1]), float(values[2]), 1.0)


def _create_materials(
    plan: dict[str, Any], unreal: Any, textures: dict[str, Any], created_paths: list[str]
) -> tuple[Any, Any]:
    destination = plan["destinations"]["materials"]
    master = _create_asset(unreal, _MASTER_NAME, destination, "Material", "MaterialFactoryNew")
    _append_unique(created_paths, [plan["material"]["master_path"]])
    library = getattr(unreal, "MaterialEditingLibrary", None)
    if library is None:
        raise RuntimeError("MaterialEditingLibrary is unavailable")

    base_uv = _expression(unreal, library, master, "MaterialExpressionTextureCoordinate", -900, -250)
    base_sample = _expression(
        unreal, library, master, "MaterialExpressionTextureSampleParameter2D", -650, -250
    )
    mask_uv = _expression(unreal, library, master, "MaterialExpressionTextureCoordinate", -900, 100)
    mask_sample = _expression(
        unreal, library, master, "MaterialExpressionTextureSampleParameter2D", -650, 100
    )
    decoration = _expression(unreal, library, master, "MaterialExpressionVectorParameter", -400, 0)
    lerp = _expression(unreal, library, master, "MaterialExpressionLinearInterpolate", -150, -150)
    roughness = _expression(unreal, library, master, "MaterialExpressionScalarParameter", -150, 150)
    metallic = _expression(unreal, library, master, "MaterialExpressionScalarParameter", -150, 300)

    _set_property(base_uv, "coordinate_index", plan["material"]["base_uv"])
    _set_property(mask_uv, "coordinate_index", plan["material"]["pattern_uv"])
    _set_property(base_sample, "parameter_name", "BaseColorTexture")
    _set_property(base_sample, "texture", textures["base_color"])
    _set_property(mask_sample, "parameter_name", "PatternMaskTexture")
    _set_property(mask_sample, "texture", textures["pattern_mask"])
    _set_property(base_sample, "sampler_type", _enum(unreal, "MaterialSamplerType", "SAMPLERTYPE_COLOR"))
    _set_property(mask_sample, "sampler_type", _enum(unreal, "MaterialSamplerType", "SAMPLERTYPE_MASKS"))
    _set_property(master, "blend_mode", _enum(unreal, "BlendMode", "BLEND_OPAQUE"))
    _set_property(decoration, "parameter_name", "DecorationColor")
    _set_property(
        decoration,
        "default_value",
        _linear_color(unreal, plan["material"]["parameters"]["DecorationColor"]),
    )
    _set_property(roughness, "parameter_name", "Roughness")
    _set_property(roughness, "default_value", plan["material"]["parameters"]["Roughness"])
    _set_property(metallic, "parameter_name", "Metallic")
    _set_property(metallic, "default_value", plan["material"]["parameters"]["Metallic"])

    _connect_expression(library, base_uv, "", base_sample, "Coordinates")
    _connect_expression(library, mask_uv, "", mask_sample, "Coordinates")
    _connect_expression(library, base_sample, "RGB", lerp, "A")
    _connect_expression(library, decoration, "", lerp, "B")
    _connect_expression(library, mask_sample, "R", lerp, "Alpha")
    properties = getattr(unreal, "MaterialProperty", None)
    if properties is None:
        raise RuntimeError("MaterialProperty is unavailable")
    _connect_property(library, lerp, "", getattr(properties, "MP_BASE_COLOR", None))
    _connect_property(library, roughness, "", getattr(properties, "MP_ROUGHNESS", None))
    _connect_property(library, metallic, "", getattr(properties, "MP_METALLIC", None))
    recompile = getattr(library, "recompile_material", None)
    if not callable(recompile):
        raise RuntimeError("MaterialEditingLibrary.recompile_material is unavailable")
    recompile(master)

    instance = _create_asset(
        unreal,
        _INSTANCE_NAME,
        destination,
        "MaterialInstanceConstant",
        "MaterialInstanceConstantFactoryNew",
    )
    _append_unique(created_paths, [plan["material"]["instance_path"]])
    set_parent = getattr(library, "set_material_instance_parent", None)
    set_texture = getattr(library, "set_material_instance_texture_parameter_value", None)
    set_vector = getattr(library, "set_material_instance_vector_parameter_value", None)
    set_scalar = getattr(library, "set_material_instance_scalar_parameter_value", None)
    if not all(callable(value) for value in (set_parent, set_texture, set_vector, set_scalar)):
        raise RuntimeError("Required material instance APIs are unavailable")
    set_parent(instance, master)
    if set_texture(instance, "BaseColorTexture", textures["base_color"]) is not True:
        raise RuntimeError("Failed to set BaseColorTexture")
    if set_texture(instance, "PatternMaskTexture", textures["pattern_mask"]) is not True:
        raise RuntimeError("Failed to set PatternMaskTexture")
    if (
        set_vector(
            instance,
            "DecorationColor",
            _linear_color(unreal, plan["material"]["parameters"]["DecorationColor"]),
        )
        is not True
    ):
        raise RuntimeError("Failed to set DecorationColor")
    for name in ("Roughness", "Metallic"):
        if set_scalar(instance, name, plan["material"]["parameters"][name]) is not True:
            raise RuntimeError(f"Failed to set {name}")
    return master, instance


def _asset_path(asset: Any) -> str | None:
    get_path = getattr(asset, "get_path_name", None)
    if callable(get_path):
        return str(get_path()).split(".", 1)[0]
    value = getattr(asset, "asset_path", None)
    return str(value).split(".", 1)[0] if value else None


def _same_asset(actual: Any, expected: Any, expected_path: str) -> bool:
    if actual is expected:
        return True
    return _asset_path(actual) == expected_path


def _bind_meshes(
    plan: dict[str, Any], unreal: Any, instance: Any, created_paths: list[str]
) -> list[Any]:
    meshes = []
    for record in plan["meshes"]:
        mesh = _load_asset(unreal, record["asset_path"])
        _append_unique(created_paths, [record["asset_path"]])
        slots = _get_property(mesh, "static_materials")
        if len(slots) != 1:
            raise RuntimeError(f"Expected one material slot: {record['asset_path']}")
        setter = getattr(mesh, "set_material", None)
        getter = getattr(mesh, "get_material", None)
        if not callable(setter) or not callable(getter):
            raise RuntimeError(f"Static mesh material APIs are unavailable: {record['asset_path']}")
        setter(0, instance)
        if not _same_asset(getter(0), instance, plan["material"]["instance_path"]):
            raise RuntimeError(f"Material binding readback failed: {record['asset_path']}")
        meshes.append(mesh)
    return meshes


def _save_assets(unreal: Any, assets: list[Any]) -> None:
    save = getattr(_editor_asset_library(unreal), "save_loaded_asset", None)
    if not callable(save):
        raise RuntimeError("EditorAssetLibrary.save_loaded_asset is unavailable")
    for asset in assets:
        if save(asset, only_if_is_dirty=False) is not True:
            raise OSError(f"Failed to save created asset: {_asset_path(asset) or '<unknown>'}")


def apply_environment_import(
    manifest_path: str | Path,
    destination_root: str = "/Game/AIGCEnvDemo",
    *,
    approved: bool = False,
    unreal_module: Any | None = None,
) -> dict[str, Any]:
    """Return a plan by default; write only after explicit approval."""

    if not isinstance(approved, bool):
        raise ValueError("approved must be a boolean")
    plan = build_environment_import_plan(manifest_path, destination_root)
    if not approved:
        return plan

    # Re-read and rehash immediately before resolving or calling a host API.
    load_environment_bundle(manifest_path)
    result = copy.deepcopy(plan)
    result.update({"approved": True, "status": "failed", "applied": False, "created_paths": [], "errors": []})
    created_paths: list[str] = result["created_paths"]
    writes_started = False
    try:
        unreal = _resolve_unreal(unreal_module)
        _assert_empty_version(plan, unreal)

        from .import_assets import import_asset_tasks

        pairs = [
            {
                "asset_file": record["source_file"],
                "metadata_file": record["metadata_file"],
                "ready": True,
                "issues": [],
            }
            for record in plan["meshes"]
        ]
        _preflight_environment_host(unreal)
        writes_started = True
        tasks = import_asset_tasks(
            pairs,
            plan["destinations"]["meshes"],
            unreal,
            allow_review_pending=True,
        )
        for task in tasks:
            _append_unique(created_paths, _imported_paths(task))
        if len(tasks) != len(plan["meshes"]):
            raise RuntimeError(
                f"Mesh import submitted {len(tasks)} of {len(plan['meshes'])} expected tasks"
            )
        imported_meshes = [_load_asset(unreal, item["asset_path"]) for item in plan["meshes"]]
        _append_unique(created_paths, [item["asset_path"] for item in plan["meshes"]])

        textures = _import_textures(plan, unreal, created_paths)
        master, instance = _create_materials(plan, unreal, textures, created_paths)
        bound_meshes = _bind_meshes(plan, unreal, instance, created_paths)
        _save_assets(
            unreal,
            list(textures.values()) + [master, instance] + list({id(m): m for m in imported_meshes + bound_meshes}.values()),
        )
        scan = scan_environment_assets(plan, unreal)
        result["scan"] = scan
        result["applied"] = True
        result["status"] = "completed" if scan["status"] == "verified" else scan["status"]
    except Exception as exc:
        result["errors"].append({"type": type(exc).__name__, "message": str(exc)})
        if writes_started:
            # A host call can create assets then throw before returning its task list.
            # These are observed leftovers, never automatic deletion/rollback targets.
            try:
                result["observed_paths_after_failure"] = list(
                    _editor_asset_library(unreal).list_assets(
                        plan["version_path"], recursive=True, include_folder=False))
            except Exception as readback_error:
                result["residual_inventory_error"] = str(readback_error)
    return result


def _preflight_environment_host(unreal: Any) -> None:
    """Check known host capabilities before the first asset write."""
    for name in ("TextureFactory", "Material", "MaterialInstanceConstant",
                 "MaterialFactoryNew", "MaterialInstanceConstantFactoryNew", "LinearColor",
                 "MaterialExpressionTextureCoordinate", "MaterialExpressionTextureSampleParameter2D",
                 "MaterialExpressionVectorParameter", "MaterialExpressionLinearInterpolate",
                 "MaterialExpressionScalarParameter"):
        if not callable(getattr(unreal, name, None)):
            raise RuntimeError(f"Required UE type unavailable: {name}")
    library = getattr(unreal, "MaterialEditingLibrary", None)
    for name in ("create_material_expression", "connect_material_expressions", "connect_material_property",
                 "recompile_material", "set_material_instance_parent",
                 "set_material_instance_texture_parameter_value", "set_material_instance_scalar_parameter_value",
                 "set_material_instance_vector_parameter_value"):
        if not callable(getattr(library, name, None)):
            raise RuntimeError(f"Required material API unavailable: {name}")
    if not callable(getattr(_editor_asset_library(unreal), "save_loaded_asset", None)):
        raise RuntimeError("Asset saving API unavailable")
    for enum_type, values in {
        "TextureAddress": ("TA_WRAP", "TA_CLAMP"),
        "TextureCompressionSettings": ("TC_DEFAULT", "TC_MASKS"),
        "MaterialSamplerType": ("SAMPLERTYPE_COLOR", "SAMPLERTYPE_MASKS"),
        "BlendMode": ("BLEND_OPAQUE",),
        "MaterialProperty": ("MP_BASE_COLOR", "MP_ROUGHNESS", "MP_METALLIC"),
    }.items():
        for value in values:
            _enum(unreal, enum_type, value)
    _asset_tools(unreal)


def _enum_name(value: Any) -> str:
    name = getattr(value, "name", None)
    if name:
        return str(name)
    return str(value).rsplit(".", 1)[-1]


def _vector3(value: Any) -> list[float]:
    if isinstance(value, (list, tuple)) and len(value) >= 3:
        return [float(value[0]), float(value[1]), float(value[2])]
    return [float(getattr(value, axis)) for axis in ("x", "y", "z")]


def _dimensions_cm(mesh: Any) -> list[float]:
    get_box = getattr(mesh, "get_bounding_box", None)
    if callable(get_box):
        box = get_box()
        get_size = getattr(box, "get_size", None)
        if callable(get_size):
            return _vector3(get_size())
        return [maximum - minimum for minimum, maximum in zip(_vector3(box.min), _vector3(box.max))]
    get_bounds = getattr(mesh, "get_bounds", None)
    if callable(get_bounds):
        return [value * 2.0 for value in _vector3(get_bounds().box_extent)]
    raise RuntimeError("Static mesh bounds API is unavailable")


def _triangle_count(mesh: Any) -> int:
    getter = getattr(mesh, "get_num_triangles", None)
    if not callable(getter):
        raise RuntimeError("Static mesh triangle readback API is unavailable")
    return int(getter(0))


def _uv_channels(unreal: Any, mesh: Any) -> int:
    get_subsystem = getattr(unreal, "get_editor_subsystem", None)
    subsystem_type = getattr(unreal, "StaticMeshEditorSubsystem", None)
    if callable(get_subsystem) and subsystem_type is not None:
        getter = getattr(get_subsystem(subsystem_type), "get_num_uv_channels", None)
        if callable(getter):
            return int(getter(mesh, 0))
    legacy = getattr(unreal, "EditorStaticMeshLibrary", None)
    getter = getattr(legacy, "get_num_uv_channels", None)
    if callable(getter):
        return int(getter(mesh, 0))
    raise RuntimeError("Static mesh UV readback API is unavailable")


def _texture_size(texture: Any) -> list[int]:
    x = getattr(texture, "blueprint_get_size_x", None)
    y = getattr(texture, "blueprint_get_size_y", None)
    if not callable(x) or not callable(y):
        raise RuntimeError("Texture dimension readback API is unavailable")
    return [int(x()), int(y())]


def _color_values(value: Any) -> list[float]:
    if isinstance(value, (list, tuple)) and len(value) >= 3:
        return [float(value[0]), float(value[1]), float(value[2])]
    return [float(getattr(value, channel)) for channel in ("r", "g", "b")]


def _check(name: str, expected: Any, reader: Callable[[], Any], compare: Callable[[Any, Any], bool] | None = None) -> dict[str, Any]:
    try:
        actual = reader()
        if actual is None:
            raise ValueError("Host returned no value")
        matches = compare(actual, expected) if compare is not None else actual == expected
        if isinstance(expected, bool) and not isinstance(actual, bool):
            matches = False
    except Exception as exc:
        return {"name": name, "status": "unverified", "expected": expected, "error": str(exc)}
    return {
        "name": name,
        "status": "verified" if matches else "failed",
        "expected": expected,
        "actual": actual,
    }


def _float_equal(actual: Any, expected: Any) -> bool:
    return math.isclose(float(actual), float(expected), rel_tol=0.0, abs_tol=1e-6)


def _vector_equal(actual: Any, expected: Any, tolerance: float = 1e-5) -> bool:
    if not isinstance(actual, (list, tuple)) or len(actual) != len(expected):
        return False
    return all(math.isclose(float(a), float(e), rel_tol=0.0, abs_tol=tolerance) for a, e in zip(actual, expected))


def scan_environment_assets(plan: dict[str, Any], unreal_module: Any) -> dict[str, Any]:
    """Read back technical UE values without claiming visual or publication approval."""

    unreal = _resolve_unreal(unreal_module)
    checks: list[dict[str, Any]] = []
    mesh_results = []
    instance_path = plan["material"]["instance_path"]
    for record in plan["meshes"]:
        try:
            mesh = _load_asset(unreal, record["asset_path"])
        except Exception as exc:
            item_checks = [
                {
                    "name": "loaded",
                    "status": "failed",
                    "expected": True,
                    "actual": False,
                    "error": str(exc),
                }
            ]
        else:
            expected = record["expected"]
            item_checks = [
                _check("triangles", expected["triangles"], lambda mesh=mesh: _triangle_count(mesh)),
                _check("uv_channels", expected["uv_channels"], lambda mesh=mesh: _uv_channels(unreal, mesh)),
                _check(
                    "dimensions_cm",
                    expected["dimensions_cm"],
                    lambda mesh=mesh: _dimensions_cm(mesh),
                    lambda actual, expected: _vector_equal(actual, expected, 0.1),
                ),
                _check("material_slots", 1, lambda mesh=mesh: len(_get_property(mesh, "static_materials"))),
                _check(
                    "material_binding",
                    instance_path,
                    lambda mesh=mesh: _asset_path(mesh.get_material(0)),
                ),
            ]
        checks.extend(item_checks)
        mesh_results.append({"asset_path": record["asset_path"], "checks": item_checks})

    texture_results: dict[str, Any] = {}
    for role, record in plan["textures"].items():
        try:
            texture = _load_asset(unreal, record["asset_path"])
        except Exception as exc:
            item_checks = [
                {"name": "loaded", "status": "failed", "expected": True, "actual": False, "error": str(exc)}
            ]
        else:
            expected = record["expected"]
            item_checks = [
                _check(
                    "dimensions",
                    [expected["width"], expected["height"]],
                    lambda texture=texture: _texture_size(texture),
                ),
                _check("srgb", expected["srgb"], lambda texture=texture: _get_property(texture, "srgb")),
                _check(
                    "compression",
                    expected["compression"],
                    lambda texture=texture: _enum_name(_get_property(texture, "compression_settings")),
                ),
                _check(
                    "address_x",
                    expected["address_x"],
                    lambda texture=texture: _enum_name(_get_property(texture, "address_x")),
                ),
                _check(
                    "address_y",
                    expected["address_y"],
                    lambda texture=texture: _enum_name(_get_property(texture, "address_y")),
                ),
            ]
        checks.extend(item_checks)
        texture_results[role] = {"asset_path": record["asset_path"], "checks": item_checks}

    material_result: dict[str, Any] = {"asset_path": instance_path, "checks": []}
    try:
        instance = _load_asset(unreal, instance_path)
        master = _load_asset(unreal, plan["material"]["master_path"])
        library = getattr(unreal, "MaterialEditingLibrary", None)
        if library is None:
            raise RuntimeError("MaterialEditingLibrary is unavailable")
        params = plan["material"]["parameters"]
        material_checks = [
            _check(
                "parent",
                plan["material"]["master_path"],
                lambda: _asset_path(_get_property(instance, "parent")),
            ),
            _check(
                "BaseColorTexture",
                params["BaseColorTexture"],
                lambda: _asset_path(library.get_material_instance_texture_parameter_value(instance, "BaseColorTexture")),
            ),
            _check(
                "PatternMaskTexture",
                params["PatternMaskTexture"],
                lambda: _asset_path(library.get_material_instance_texture_parameter_value(instance, "PatternMaskTexture")),
            ),
            _check(
                "DecorationColor",
                params["DecorationColor"],
                lambda: _color_values(library.get_material_instance_vector_parameter_value(instance, "DecorationColor")),
                _vector_equal,
            ),
            _check(
                "Roughness",
                params["Roughness"],
                lambda: library.get_material_instance_scalar_parameter_value(instance, "Roughness"),
                _float_equal,
            ),
            _check(
                "Metallic",
                params["Metallic"],
                lambda: library.get_material_instance_scalar_parameter_value(instance, "Metallic"),
                _float_equal,
            ),
        ]
        del master
    except Exception as exc:
        material_checks = [
            {"name": "material_instance_readback", "status": "unverified", "expected": instance_path, "error": str(exc)}
        ]
    checks.extend(material_checks)
    material_result["checks"] = material_checks

    failed_count = sum(check["status"] == "failed" for check in checks)
    unverified_count = sum(check["status"] == "unverified" for check in checks)
    verified_count = sum(check["status"] == "verified" for check in checks)
    status = "failed" if failed_count else ("unverified" if unverified_count else "verified")
    return {
        "status": status,
        "technical_passed": status == "verified",
        "source": "ue.readback",
        "unverified_scope": ["UV coordinates and visual layout", "shader compilation and appearance",
                             "normal/tangent appearance", "collision/LOD/performance"],
        "verified_count": verified_count,
        "failed_count": failed_count,
        "unverified_count": unverified_count,
        "meshes": mesh_results,
        "textures": texture_results,
        "material_instance": material_result,
        "visual_status": "pending",
        "published": False,
    }
