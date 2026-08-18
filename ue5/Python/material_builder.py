"""Build reviewable UE5 material plans without writing Unreal assets."""

from __future__ import annotations

from typing import Any, Iterable, Mapping


def build_material_plan(
    material_records: Iterable[Mapping[str, Any]],
    parent_path: str = "/Game/Materials/M_Master",
) -> list[dict[str, Any]]:
    """Return deterministic material-instance plans for human review.

    The plan describes intended parent and parameter values.  It does not
    import ``unreal`` or create a material instance.
    """

    plans: list[dict[str, Any]] = []
    for record in material_records:
        name = str(record.get("name", "Unnamed"))
        parameters = record.get("parameters", {})
        if not isinstance(parameters, Mapping):
            parameters = {}
        plans.append(
            {
                "asset": name,
                "parent": parent_path,
                "parameters": {str(key): value for key, value in sorted(parameters.items())},
                "action": "manual_review_then_create_instance",
            }
        )
    return plans


def apply_material_plan(plan: Iterable[Mapping[str, Any]], unreal_module: Any | None = None) -> None:
    """Keep material writes explicitly outside the offline framework."""

    del plan
    if unreal_module is None:
        raise RuntimeError("Applying material plans requires explicit UE5 host validation")
    raise NotImplementedError(
        "Material instance creation is intentionally left for the UE5 Editor phase"
    )
