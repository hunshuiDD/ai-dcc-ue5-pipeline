"""Safe repair previews for texture settings.

The first version deliberately stops at a plan.  Applying it to imported UE5
assets is a host operation that needs an artist/TA approval and a real editor
validation pass.
"""

from __future__ import annotations

from typing import Any, Iterable, Mapping


def plan_texture_fixes(texture_records: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Create deterministic, reviewable texture changes without writing assets."""

    plans: list[dict[str, Any]] = []
    for record in texture_records:
        name = str(record.get("name", "Unnamed"))
        role = str(record.get("role", "color")).lower()
        expected_srgb = role not in {"normal", "roughness", "metallic", "ao", "mask", "data"}
        expected_compression = "Normalmap" if role == "normal" else "Default"
        changes: dict[str, Any] = {}
        if record.get("srgb") is not expected_srgb:
            changes["srgb"] = {"from": record.get("srgb"), "to": expected_srgb}
        if record.get("compression") != expected_compression:
            changes["compression"] = {
                "from": record.get("compression"),
                "to": expected_compression,
            }
        if changes:
            plans.append(
                {
                    "asset": name,
                    "changes": changes,
                    "reason": f"Apply the {role} texture preset after human review.",
                    "fix_level": "assisted",
                }
            )
    return plans


def apply_texture_fixes(
    texture_records: Iterable[Mapping[str, Any]],
    fix_plan: Iterable[Mapping[str, Any]],
    unreal_module: Any | None = None,
    approved: bool = False,
) -> None:
    """Refuse silent writes; real application remains a manual UE5 task."""

    del texture_records, fix_plan
    if not approved:
        raise PermissionError("Texture fixes require explicit human approval in UE5")
    if unreal_module is None:
        raise RuntimeError("Applying texture fixes requires the Unreal Editor Python host")
    raise NotImplementedError(
        "UE5 texture property writes are intentionally left for host-side manual validation"
    )
