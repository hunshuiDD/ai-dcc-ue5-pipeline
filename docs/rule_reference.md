# Rule reference

## Metadata rules

| Rule | Severity | Meaning |
|---|---|---|
| `metadata.schema` | error | Metadata is missing required fields or has invalid types. |
| `metadata.objects.empty` | warning | No object statistics were exported. |

## Mesh rules

| Rule | Severity | Meaning |
|---|---|---|
| `mesh.triangles.exceeded` | error | Triangle count is above the selected platform budget. |
| `mesh.material_slots.exceeded` | warning | Material slot count exceeds the platform guideline. |

## Skeletal rules

| Rule | Severity | Meaning |
|---|---|---|
| `skeletal.bones.exceeded` | error | Bone count is above the platform budget. |
| `skeletal.morph_targets.exceeded` | warning | Morph target count exceeds the platform guideline. |

## Texture rules

| Rule | Severity | Meaning |
|---|---|---|
| `texture.size.exceeded` | warning | Texture dimensions exceed the selected platform guideline. |

## Fix levels

- `auto_safe`: a future safe automation candidate; this version only previews it.
- `assisted`: requires a generated plan and human approval.
- `manual`: requires an artist or TA to make the decision and change.
