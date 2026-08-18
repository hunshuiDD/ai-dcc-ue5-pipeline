"""The single Blender panel for export, validation and shared reports."""

from typing import Any

from ..core.config_loader import default_rules_path, load_rules
from ..core.preferences import RULE_PREFERENCE_DEFAULTS, build_preference_rules
from ..operators.explain_asset import explain_validation_report
from ..operators.fix_asset import plan_asset_fixes


_REGISTERED_CLASSES: tuple[type[Any], ...] = ()
_ADDON_ID = __package__.split(".")[-2]


def _set_summary(settings: Any, summary: str) -> None:
    settings.last_summary = summary
    settings.result_lines.clear()
    for line in summary.splitlines():
        item = settings.result_lines.add()
        item.text = line


def _formats(settings: Any) -> tuple[str, ...]:
    selected: list[str] = []
    for name, fmt in (
        ("fmt_fbx", "fbx"),
        ("fmt_obj", "obj"),
        ("fmt_gltf", "gltf"),
        ("fmt_usd", "usd"),
    ):
        if getattr(settings, name):
            selected.append(fmt)
    return tuple(selected)


def _rules_file(bpy: Any, settings: Any) -> str | None:
    if not settings.user_config:
        return None
    return bpy.path.abspath(settings.user_config)


def _addon_preferences(bpy: Any) -> Any | None:
    addon = bpy.context.preferences.addons.get(_ADDON_ID)
    return addon.preferences if addon else None


def _rule_inputs(bpy: Any, settings: Any) -> tuple[str | None, dict[str, Any] | None]:
    rules_file = _rules_file(bpy, settings)
    if rules_file:
        return rules_file, None
    preferences = _addon_preferences(bpy)
    if preferences is None or not preferences.use_preferences_rules:
        return None, None
    return None, build_preference_rules(
        load_rules(default_rules_path()), preferences
    )


def _repair_preferences(bpy: Any) -> tuple[str, str]:
    preferences = _addon_preferences(bpy)
    if preferences is None:
        return (
            str(RULE_PREFERENCE_DEFAULTS["repair_guidance"]),
            str(RULE_PREFERENCE_DEFAULTS["repair_fix_level"]),
        )
    return str(preferences.repair_guidance), str(preferences.repair_fix_level)


def _operation_objects(context: Any, settings: Any) -> list[Any]:
    objects = (
        list(context.scene.objects)
        if settings.object_scope == "SCENE"
        else list(context.selected_objects)
    )
    if not settings.include_children:
        return objects

    result: list[Any] = []
    pending = list(objects)
    seen: set[int] = set()
    while pending:
        obj = pending.pop(0)
        marker = id(obj)
        if marker in seen:
            continue
        seen.add(marker)
        result.append(obj)
        pending.extend(getattr(obj, "children", ()))
    return result


def _document_options(settings: Any) -> dict[str, bool]:
    return {
        "metadata": bool(settings.document_metadata),
        "report": bool(settings.document_report),
        "csv": bool(settings.document_csv),
    }


def _export_options(settings: Any) -> dict[str, dict[str, Any]]:
    return {
        "fbx": {
            "selected_only": bool(settings.fbx_selected_only),
            "apply_unit_scale": bool(settings.fbx_apply_unit_scale),
            "add_leaf_bones": bool(settings.fbx_add_leaf_bones),
            "use_mesh_modifiers": bool(settings.fbx_mesh_modifiers),
            "use_custom_props": bool(settings.fbx_custom_properties),
            "bake_animation": bool(settings.fbx_bake_animation),
        },
        "obj": {
            "selected_only": bool(settings.obj_selected_only),
            "export_materials": bool(settings.obj_materials),
            "export_uv": bool(settings.obj_uv),
            "export_normals": bool(settings.obj_normals),
            "triangulate": bool(settings.obj_triangulate),
        },
        "gltf": {
            "selected_only": bool(settings.gltf_selected_only),
            "binary": bool(settings.gltf_binary),
            "export_materials": bool(settings.gltf_materials),
            "export_skins": bool(settings.gltf_skins),
            "export_morph": bool(settings.gltf_morph),
            "export_animations": bool(settings.gltf_animations),
        },
        "usd": {
            "selected_only": bool(settings.usd_selected_only),
            "export_materials": bool(settings.usd_materials),
            "export_uvmaps": bool(settings.usd_uvmaps),
            "export_normals": bool(settings.usd_normals),
            "export_animation": bool(settings.usd_animation),
        },
    }


def register() -> None:
    """Register one combined Blender add-on entry point."""

    import bpy  # type: ignore[import-not-found]

    from ..host_export import (
        export_scene,
        export_validation_documents,
        format_summary,
        validate_scene,
    )

    class ARTPIPE_PG_result_line(bpy.types.PropertyGroup):
        text: bpy.props.StringProperty(name="Result Line", default="")

    class ARTPIPE_UL_result_lines(bpy.types.UIList):
        bl_idname = "ARTPIPE_UL_result_lines"

        def draw_item(
            self,
            context,
            layout,
            data,
            item,
            icon,
            active_data,
            active_propname,
            index,
        ):
            del context, data, icon, active_data, active_propname, index
            layout.label(text=item.text)

    class ARTPIPE_PG_settings(bpy.types.PropertyGroup):
        output_root: bpy.props.StringProperty(
            name="Output Root",
            subtype="DIR_PATH",
            default="//pipeline_exports",
        )
        asset_name: bpy.props.StringProperty(name="Asset Name", default="SM_Asset")
        fmt_fbx: bpy.props.BoolProperty(name="FBX", default=True)
        fmt_obj: bpy.props.BoolProperty(name="OBJ", default=False)
        fmt_gltf: bpy.props.BoolProperty(name="glTF/GLB", default=False)
        fmt_usd: bpy.props.BoolProperty(name="USD", default=False)
        user_config: bpy.props.StringProperty(
            name="Rule Config",
            subtype="FILE_PATH",
            default="",
        )
        object_scope: bpy.props.EnumProperty(
            name="Object Scope",
            items=(
                ("SELECTED", "Selected Objects", "Use the current Blender selection"),
                ("SCENE", "Entire Scene", "Use every object in the current scene"),
            ),
            default="SELECTED",
        )
        include_children: bpy.props.BoolProperty(
            name="Include Children",
            description="Include child objects under the chosen object scope",
            default=True,
        )
        document_metadata: bpy.props.BoolProperty(name="Metadata JSON", default=True)
        document_report: bpy.props.BoolProperty(name="Validation JSON", default=True)
        document_csv: bpy.props.BoolProperty(name="Validation CSV", default=True)
        fbx_selected_only: bpy.props.BoolProperty(name="Selected Only", default=True)
        fbx_apply_unit_scale: bpy.props.BoolProperty(name="Apply Unit Scale", default=True)
        fbx_add_leaf_bones: bpy.props.BoolProperty(name="Add Leaf Bones", default=False)
        fbx_mesh_modifiers: bpy.props.BoolProperty(name="Apply Mesh Modifiers", default=True)
        fbx_custom_properties: bpy.props.BoolProperty(name="Export Custom Properties", default=False)
        fbx_bake_animation: bpy.props.BoolProperty(name="Bake Animation", default=False)
        obj_selected_only: bpy.props.BoolProperty(name="Selected Only", default=True)
        obj_materials: bpy.props.BoolProperty(name="Export Materials", default=True)
        obj_uv: bpy.props.BoolProperty(name="Export UV", default=True)
        obj_normals: bpy.props.BoolProperty(name="Export Normals", default=True)
        obj_triangulate: bpy.props.BoolProperty(name="Triangulate Mesh", default=False)
        gltf_selected_only: bpy.props.BoolProperty(name="Selected Only", default=True)
        gltf_binary: bpy.props.BoolProperty(name="Binary GLB", default=True)
        gltf_materials: bpy.props.BoolProperty(name="Export Materials", default=True)
        gltf_skins: bpy.props.BoolProperty(name="Export Skins", default=True)
        gltf_morph: bpy.props.BoolProperty(name="Export Morph Targets", default=True)
        gltf_animations: bpy.props.BoolProperty(name="Export Animations", default=False)
        usd_selected_only: bpy.props.BoolProperty(name="Selected Only", default=True)
        usd_materials: bpy.props.BoolProperty(name="Export Materials", default=True)
        usd_uvmaps: bpy.props.BoolProperty(name="Export UV Maps", default=True)
        usd_normals: bpy.props.BoolProperty(name="Export Normals", default=True)
        usd_animation: bpy.props.BoolProperty(name="Export Animation", default=False)
        last_summary: bpy.props.StringProperty(name="Result", default="")
        result_lines: bpy.props.CollectionProperty(type=ARTPIPE_PG_result_line)
        result_index: bpy.props.IntProperty(default=0)

    class ARTPIPE_AddonPreferences(bpy.types.AddonPreferences):
        bl_idname = _ADDON_ID

        use_preferences_rules: bpy.props.BoolProperty(
            name="Use Preferences Rules",
            description="Use these values when the scene has no external Rule Config",
            default=RULE_PREFERENCE_DEFAULTS["use_preferences_rules"],
        )
        rule_naming_enabled: bpy.props.BoolProperty(
            name="Naming",
            default=RULE_PREFERENCE_DEFAULTS["rule_naming_enabled"],
        )
        rule_transform_enabled: bpy.props.BoolProperty(
            name="Transform",
            default=RULE_PREFERENCE_DEFAULTS["rule_transform_enabled"],
        )
        rule_mesh_enabled: bpy.props.BoolProperty(
            name="Mesh",
            default=RULE_PREFERENCE_DEFAULTS["rule_mesh_enabled"],
        )
        rule_material_enabled: bpy.props.BoolProperty(
            name="Material",
            default=RULE_PREFERENCE_DEFAULTS["rule_material_enabled"],
        )
        rule_skeletal_enabled: bpy.props.BoolProperty(
            name="Skeletal",
            default=RULE_PREFERENCE_DEFAULTS["rule_skeletal_enabled"],
        )
        prefix_static_mesh: bpy.props.StringProperty(
            name="Static Mesh Prefix",
            default=RULE_PREFERENCE_DEFAULTS["prefix_static_mesh"],
        )
        prefix_skeletal_mesh: bpy.props.StringProperty(
            name="Skeletal Mesh Prefix",
            default=RULE_PREFERENCE_DEFAULTS["prefix_skeletal_mesh"],
        )
        prefix_armature: bpy.props.StringProperty(
            name="Armature Prefix",
            default=RULE_PREFERENCE_DEFAULTS["prefix_armature"],
            description="Leave empty to allow armature names without a prefix",
        )
        prefix_material: bpy.props.StringProperty(
            name="Material Prefix",
            default=RULE_PREFERENCE_DEFAULTS["prefix_material"],
        )
        prefix_texture: bpy.props.StringProperty(
            name="Texture Prefix",
            default=RULE_PREFERENCE_DEFAULTS["prefix_texture"],
        )
        scale_tolerance: bpy.props.FloatProperty(
            name="Scale Tolerance",
            min=0.0,
            default=RULE_PREFERENCE_DEFAULTS["scale_tolerance"],
        )
        static_max_triangles: bpy.props.IntProperty(
            name="Static Max Triangles",
            min=0,
            default=RULE_PREFERENCE_DEFAULTS["static_max_triangles"],
        )
        static_max_material_slots: bpy.props.IntProperty(
            name="Static Max Material Slots",
            min=0,
            default=RULE_PREFERENCE_DEFAULTS["static_max_material_slots"],
        )
        static_min_uv_layers: bpy.props.IntProperty(
            name="Static Min UV Layers",
            min=0,
            default=RULE_PREFERENCE_DEFAULTS["static_min_uv_layers"],
        )
        skeletal_max_bones: bpy.props.IntProperty(
            name="Skeletal Max Bones",
            min=0,
            default=RULE_PREFERENCE_DEFAULTS["skeletal_max_bones"],
        )
        skeletal_max_morph_targets: bpy.props.IntProperty(
            name="Skeletal Max Morph Targets",
            min=0,
            default=RULE_PREFERENCE_DEFAULTS["skeletal_max_morph_targets"],
        )
        skeletal_max_material_slots: bpy.props.IntProperty(
            name="Skeletal Max Material Slots",
            min=0,
            default=RULE_PREFERENCE_DEFAULTS["skeletal_max_material_slots"],
        )
        skeletal_max_triangles: bpy.props.IntProperty(
            name="Skeletal Max Triangles",
            min=0,
            default=RULE_PREFERENCE_DEFAULTS["skeletal_max_triangles"],
        )
        skeletal_min_uv_layers: bpy.props.IntProperty(
            name="Skeletal Min UV Layers",
            min=0,
            default=RULE_PREFERENCE_DEFAULTS["skeletal_min_uv_layers"],
        )
        material_max_material_slots: bpy.props.IntProperty(
            name="Material Max Slots",
            min=0,
            default=RULE_PREFERENCE_DEFAULTS["material_max_material_slots"],
        )
        repair_guidance: bpy.props.StringProperty(
            name="Repair Guidance",
            default=RULE_PREFERENCE_DEFAULTS["repair_guidance"],
            description="Text added to Preview Fixes without changing assets",
        )
        repair_fix_level: bpy.props.EnumProperty(
            name="Repair Level",
            items=(
                ("manual", "Manual", "Only provide an explanation"),
                ("assisted", "Assisted", "Require host and human confirmation"),
                ("auto_safe", "Auto Safe", "Preview a safe automatic action"),
            ),
            default=RULE_PREFERENCE_DEFAULTS["repair_fix_level"],
        )

        def draw(self, context):
            del context
            layout = self.layout
            layout.label(text="Quickly adjust deterministic validation rules")
            layout.prop(self, "use_preferences_rules")
            layout.label(text="Scene Rule Config overrides these preferences when set")

            enabled_box = layout.box()
            enabled_box.label(text="Validation Categories")
            for name in (
                "rule_naming_enabled",
                "rule_transform_enabled",
                "rule_mesh_enabled",
                "rule_material_enabled",
                "rule_skeletal_enabled",
            ):
                enabled_box.prop(self, name)

            naming_box = layout.box()
            naming_box.label(text="Naming Prefixes")
            for name in (
                "prefix_static_mesh",
                "prefix_skeletal_mesh",
                "prefix_armature",
                "prefix_material",
                "prefix_texture",
            ):
                naming_box.prop(self, name)

            transform_box = layout.box()
            transform_box.label(text="Transform")
            transform_box.prop(self, "scale_tolerance")

            static_box = layout.box()
            static_box.label(text="Static Mesh Budget")
            for name in (
                "static_max_triangles",
                "static_max_material_slots",
                "static_min_uv_layers",
            ):
                static_box.prop(self, name)

            skeletal_box = layout.box()
            skeletal_box.label(text="Skeletal Mesh Budget")
            for name in (
                "skeletal_max_bones",
                "skeletal_max_morph_targets",
                "skeletal_max_material_slots",
                "skeletal_max_triangles",
                "skeletal_min_uv_layers",
            ):
                skeletal_box.prop(self, name)

            material_box = layout.box()
            material_box.label(text="Material Budget")
            material_box.prop(self, "material_max_material_slots")

            repair_box = layout.box()
            repair_box.label(text="Preview Fixes")
            repair_box.prop(self, "repair_fix_level")
            repair_box.prop(self, "repair_guidance")

            layout.operator("art_pipeline.reset_rule_preferences", icon="FILE_REFRESH")

    class ARTPIPE_OT_reset_preferences(bpy.types.Operator):
        bl_idname = "art_pipeline.reset_rule_preferences"
        bl_label = "Reset Rule Preferences"
        bl_description = "Restore the built-in deterministic rule defaults"

        def execute(self, context):
            addon = context.preferences.addons.get(_ADDON_ID)
            if addon is None:
                self.report({"ERROR"}, "Art Pipeline Toolkit preferences are unavailable")
                return {"CANCELLED"}
            preferences = addon.preferences
            for name, value in RULE_PREFERENCE_DEFAULTS.items():
                setattr(preferences, name, value)
            self.report({"INFO"}, "Rule preferences restored")
            return {"FINISHED"}

    class ARTPIPE_OT_validate(bpy.types.Operator):
        bl_idname = "art_pipeline.validate"
        bl_label = "Validate"
        bl_description = "Run the shared asset rules without exporting"

        def execute(self, context):
            settings = context.scene.art_pipeline_toolkit
            formats = _formats(settings)
            rules_file, rules_config = _rule_inputs(bpy, settings)
            result = validate_scene(
                objects=_operation_objects(context, settings),
                asset_name=settings.asset_name,
                source_file=bpy.data.filepath,
                output_root=bpy.path.abspath(settings.output_root),
                formats=formats or ("fbx",),
                rules_file=rules_file,
                rules_config=rules_config,
                export_options=_export_options(settings),
            )
            _set_summary(settings, format_summary(result, include_paths=False))
            if result["report"]["passed"]:
                self.report({"INFO"}, "Validation passed")
            else:
                self.report(
                    {"ERROR"},
                    f"Validation blocked: {result['report']['summary']['error']} error(s)",
                )
            return {"FINISHED"}

    class ARTPIPE_OT_plan_fixes(bpy.types.Operator):
        bl_idname = "art_pipeline.plan_fixes"
        bl_label = "Preview Fixes"
        bl_description = "Preview human-reviewed asset fixes without changing Blender data"

        def execute(self, context):
            settings = context.scene.art_pipeline_toolkit
            formats = _formats(settings)
            rules_file, rules_config = _rule_inputs(bpy, settings)
            result = validate_scene(
                objects=_operation_objects(context, settings),
                asset_name=settings.asset_name,
                source_file=bpy.data.filepath,
                output_root=bpy.path.abspath(settings.output_root),
                formats=formats or ("fbx",),
                rules_file=rules_file,
                rules_config=rules_config,
                export_options=_export_options(settings),
            )
            guidance, fix_level = _repair_preferences(bpy)
            plan = plan_asset_fixes(
                result["metadata"],
                repair_guidance=guidance,
                repair_fix_level=fix_level,
            )
            lines = [format_summary(result, include_paths=False)]
            lines.append(f"Fix plan items: {len(plan)}")
            for item in plan[:6]:
                lines.append(f"[PLAN] {item['asset']}: {item['action']}")
                if item.get("guidance"):
                    lines.append(f"[GUIDANCE] {item['guidance']}")
            _set_summary(settings, "\n".join(lines))
            self.report({"INFO"}, f"Fix plan preview: {len(plan)} item(s)")
            return {"FINISHED"}

    class ARTPIPE_OT_explain_ai(bpy.types.Operator):
        bl_idname = "art_pipeline.explain_ai"
        bl_label = "AI Explain"
        bl_description = (
            "Explain the current validation result with DeepSeek; sends one paid request"
        )

        def execute(self, context):
            settings = context.scene.art_pipeline_toolkit
            formats = _formats(settings)
            rules_file, rules_config = _rule_inputs(bpy, settings)
            objects = _operation_objects(context, settings)
            result = validate_scene(
                objects=objects,
                asset_name=settings.asset_name,
                source_file=bpy.data.filepath,
                output_root=bpy.path.abspath(settings.output_root),
                formats=formats or ("fbx",),
                rules_file=rules_file,
                rules_config=rules_config,
                export_options=_export_options(settings),
            )
            if not objects:
                _set_summary(settings, format_summary(result, include_paths=False))
                self.report({"ERROR"}, "Select at least one object before AI explanation")
                return {"CANCELLED"}
            try:
                explanation = explain_validation_report(result["report"])
            except Exception as exc:
                _set_summary(
                    settings,
                    "\n".join(
                        (
                            format_summary(result, include_paths=False),
                            f"[AI ERROR] {type(exc).__name__}: {exc}",
                        )
                    ),
                )
                self.report({"ERROR"}, "AI explanation failed; see the result panel")
                return {"CANCELLED"}

            _set_summary(
                settings,
                "\n".join(
                    (
                        format_summary(result, include_paths=False),
                        "[AI] DeepSeek-V4-Flash explanation",
                        explanation,
                    )
                ),
            )
            self.report({"INFO"}, "Generated one read-only AI explanation")
            return {"FINISHED"}

    class ARTPIPE_OT_export(bpy.types.Operator):
        bl_idname = "art_pipeline.export"
        bl_label = "Export"
        bl_description = "Validate and export the selected asset"

        def execute(self, context):
            settings = context.scene.art_pipeline_toolkit
            formats = _formats(settings)
            rules_file, rules_config = _rule_inputs(bpy, settings)
            if not formats:
                self.report({"ERROR"}, "Select at least one export format")
                return {"CANCELLED"}
            result = export_scene(
                objects=_operation_objects(context, settings),
                asset_name=settings.asset_name,
                source_file=bpy.data.filepath,
                output_root=bpy.path.abspath(settings.output_root),
                formats=formats,
                rules_file=rules_file,
                rules_config=rules_config,
                export_options=_export_options(settings),
                document_options=_document_options(settings),
            )
            _set_summary(settings, format_summary(result, include_paths=True))
            if not result["report"]["passed"]:
                self.report({"ERROR"}, "Validation or export failed; see the result panel")
                return {"CANCELLED"}
            self.report({"INFO"}, "Export completed")
            return {"FINISHED"}

    class ARTPIPE_OT_export_documents(bpy.types.Operator):
        bl_idname = "art_pipeline.export_documents"
        bl_label = "Export Documents"
        bl_description = "Write detailed metadata and validation report documents"

        def execute(self, context):
            settings = context.scene.art_pipeline_toolkit
            formats = _formats(settings)
            rules_file, rules_config = _rule_inputs(bpy, settings)
            document_options = _document_options(settings)
            if not any(document_options.values()):
                self.report({"ERROR"}, "Select at least one document output")
                return {"CANCELLED"}
            result = export_validation_documents(
                objects=_operation_objects(context, settings),
                asset_name=settings.asset_name,
                source_file=bpy.data.filepath,
                output_root=bpy.path.abspath(settings.output_root),
                formats=formats or ("fbx",),
                rules_file=rules_file,
                rules_config=rules_config,
                document_options=document_options,
                export_options=_export_options(settings),
            )
            _set_summary(settings, format_summary(result, include_paths=True))
            self.report({"INFO"}, "Validation documents exported")
            return {"FINISHED"}

    class ARTPIPE_OT_export_objects(bpy.types.Operator):
        bl_idname = "art_pipeline.export_objects"
        bl_label = "Export Objects Only"
        bl_description = "Export selected formats without writing documents"

        def execute(self, context):
            settings = context.scene.art_pipeline_toolkit
            formats = _formats(settings)
            rules_file, rules_config = _rule_inputs(bpy, settings)
            if not formats:
                self.report({"ERROR"}, "Select at least one export format")
                return {"CANCELLED"}
            result = export_scene(
                objects=_operation_objects(context, settings),
                asset_name=settings.asset_name,
                source_file=bpy.data.filepath,
                output_root=bpy.path.abspath(settings.output_root),
                formats=formats,
                rules_file=rules_file,
                rules_config=rules_config,
                export_options=_export_options(settings),
                document_options={"metadata": False, "report": False, "csv": False},
            )
            _set_summary(settings, format_summary(result, include_paths=True))
            if not result["report"]["passed"]:
                self.report({"ERROR"}, "Validation or export failed; see the result panel")
                return {"CANCELLED"}
            self.report({"INFO"}, "Objects exported without documents")
            return {"FINISHED"}

    class ARTPIPE_PT_panel(bpy.types.Panel):
        bl_label = "Art Pipeline Toolkit"
        bl_idname = "ARTPIPE_PT_panel"
        bl_space_type = "VIEW_3D"
        bl_region_type = "UI"
        bl_category = "Pipeline"

        def draw(self, context):
            layout = self.layout
            settings = context.scene.art_pipeline_toolkit

            layout.prop(settings, "asset_name")
            layout.prop(settings, "output_root")
            layout.prop(settings, "user_config")

            scope_box = layout.box()
            scope_box.label(text="Object Scope")
            scope_box.prop(settings, "object_scope")
            scope_box.prop(settings, "include_children")

            box = layout.box()
            box.label(text="Export Formats")
            row = box.row(align=True)
            row.prop(settings, "fmt_fbx", toggle=True)
            row.prop(settings, "fmt_obj", toggle=True)
            row = box.row(align=True)
            row.prop(settings, "fmt_gltf", toggle=True)
            row.prop(settings, "fmt_usd", toggle=True)

            documents_box = layout.box()
            documents_box.label(text="Document Output")
            documents_box.prop(settings, "document_metadata")
            documents_box.prop(settings, "document_report")
            documents_box.prop(settings, "document_csv")

            if settings.fmt_fbx:
                fbx_box = layout.box()
                fbx_box.label(text="FBX Options")
                fbx_box.prop(settings, "fbx_selected_only")
                fbx_box.prop(settings, "fbx_apply_unit_scale")
                fbx_box.prop(settings, "fbx_add_leaf_bones")
                fbx_box.prop(settings, "fbx_mesh_modifiers")
                fbx_box.prop(settings, "fbx_custom_properties")
                fbx_box.prop(settings, "fbx_bake_animation")

            if settings.fmt_obj:
                obj_box = layout.box()
                obj_box.label(text="OBJ Options")
                obj_box.prop(settings, "obj_selected_only")
                obj_box.prop(settings, "obj_materials")
                obj_box.prop(settings, "obj_uv")
                obj_box.prop(settings, "obj_normals")
                obj_box.prop(settings, "obj_triangulate")

            if settings.fmt_gltf:
                gltf_box = layout.box()
                gltf_box.label(text="glTF Options")
                gltf_box.prop(settings, "gltf_selected_only")
                gltf_box.prop(settings, "gltf_binary")
                gltf_box.prop(settings, "gltf_materials")
                gltf_box.prop(settings, "gltf_skins")
                gltf_box.prop(settings, "gltf_morph")
                gltf_box.prop(settings, "gltf_animations")

            if settings.fmt_usd:
                usd_box = layout.box()
                usd_box.label(text="USD Options")
                usd_box.prop(settings, "usd_selected_only")
                usd_box.prop(settings, "usd_materials")
                usd_box.prop(settings, "usd_uvmaps")
                usd_box.prop(settings, "usd_normals")
                usd_box.prop(settings, "usd_animation")

            toolkit_box = layout.box()
            toolkit_box.label(text="Art Pipeline Toolkit")
            row = toolkit_box.row(align=True)
            row.operator("art_pipeline.validate", icon="CHECKMARK")
            row.operator("art_pipeline.plan_fixes", text="Preview Fixes")
            toolkit_box.operator("art_pipeline.explain_ai", icon="INFO")
            toolkit_box.operator("art_pipeline.export_documents")

            export_box = layout.box()
            export_box.label(text="Host Export")
            export_box.operator("art_pipeline.export_objects")
            export_box.operator("art_pipeline.export", icon="EXPORT")

            if settings.last_summary:
                result_box = layout.box()
                result_box.label(text="Result")
                if len(settings.result_lines) > 0:
                    result_box.template_list(
                        "ARTPIPE_UL_result_lines",
                        "",
                        settings,
                        "result_lines",
                        settings,
                        "result_index",
                        rows=6,
                        maxrows=6,
                    )
                else:
                    for line in settings.last_summary.splitlines():
                        result_box.label(text=line)

    classes = (
        ARTPIPE_AddonPreferences,
        ARTPIPE_OT_reset_preferences,
        ARTPIPE_PG_result_line,
        ARTPIPE_UL_result_lines,
        ARTPIPE_PG_settings,
        ARTPIPE_OT_validate,
        ARTPIPE_OT_plan_fixes,
        ARTPIPE_OT_explain_ai,
        ARTPIPE_OT_export,
        ARTPIPE_OT_export_documents,
        ARTPIPE_OT_export_objects,
        ARTPIPE_PT_panel,
    )
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.Scene.art_pipeline_toolkit = bpy.props.PointerProperty(type=ARTPIPE_PG_settings)
    global _REGISTERED_CLASSES
    _REGISTERED_CLASSES = classes


def unregister() -> None:
    """Unregister the combined panel and its scene settings."""

    import bpy  # type: ignore[import-not-found]

    if hasattr(bpy.types.Scene, "art_pipeline_toolkit"):
        del bpy.types.Scene.art_pipeline_toolkit
    for cls in reversed(_REGISTERED_CLASSES):
        bpy.utils.unregister_class(cls)
