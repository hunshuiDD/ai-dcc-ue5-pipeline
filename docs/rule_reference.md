# Rule reference

The public Python validators emit 13 distinct rule IDs across Blender
pre-export validation and UE5 metadata validation. IDs shared by both stages
are counted once. See the [Blender rule engine](../blender_addon/art_pipeline_toolkit/core/rule_engine.py)
and [UE5 metadata validator](../ue5/Python/scan_assets.py).

## Metadata rules

| Rule | Stage | Severity | Meaning |
|---|---|---|---|
| `metadata.schema` | Both | error | Metadata fails contract validation. |
| `metadata.objects.empty` | UE5 metadata | warning | No object statistics were exported. |

## Naming and transform rules

| Rule | Stage | Severity | Meaning |
|---|---|---|---|
| `naming.empty` | Blender | error | The object name is empty or whitespace only. |
| `naming.whitespace` | Blender | warning | The object name contains whitespace. |
| `naming.prefix` | Blender | error | The object name lacks the configured prefix. |
| `transform.scale.unapplied` | Blender | warning | An object scale component differs from 1 beyond the configured tolerance. |

## Mesh rules

| Rule | Stage | Severity | Meaning |
|---|---|---|---|
| `mesh.triangles.exceeded` | Both | error | Triangle count is above the configured budget. |
| `mesh.material_slots.exceeded` | Both | warning | Material slot count exceeds the configured guideline. |
| `mesh.uv_layers.missing` | Blender | error | UV layer count is below the configured minimum. |
| `material.name.empty` | Blender | warning | A material slot has no name. |

## Skeletal rules

| Rule | Stage | Severity | Meaning |
|---|---|---|---|
| `skeletal.bones.exceeded` | Both | error | Total bone count is above the configured budget. |
| `skeletal.morph_targets.exceeded` | Both | warning | Morph target count exceeds the configured guideline. |

## Texture rules

| Rule | Stage | Severity | Meaning |
|---|---|---|---|
| `texture.size.exceeded` | UE5 metadata | warning | The largest texture dimension exceeds the configured guideline. |

## Fix levels

- `auto_safe`: a future safe automation candidate; this version only previews it.
- `assisted`: requires a generated plan and human approval.
- `manual`: requires an artist or TA to make the decision and change.
