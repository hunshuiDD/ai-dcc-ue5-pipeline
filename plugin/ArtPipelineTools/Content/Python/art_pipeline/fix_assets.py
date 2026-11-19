"""Safe repair previews for texture settings.

The first version deliberately stops at a plan.  Applying it to imported UE5
assets is a host operation that needs an artist/TA approval and a real editor
validation pass.

Why a preview layer at all: the user of this tool is an artist, and the failure
mode that actually costs them a day is a batch edit that silently changes the
wrong assets with no way back.  So every repair suggestion ships with the two
things needed to trust it -- how much it touches, and how to undo it -- before
any write path exists.  See Tech-Spec.md 1.5 for the contract.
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


def summarize_fix_scope(fix_plan: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Report how much a plan would touch, before anyone approves it.

    Both counts are reported on purpose: "only 3 assets" hides "30 property
    writes", and the artist needs to see the second number to judge the risk.
    """

    assets: list[str] = []
    change_count = 0
    by_fix_level: dict[str, int] = {}
    by_property: dict[str, int] = {}
    for entry in fix_plan:
        asset = str(entry.get("asset", "Unnamed"))
        if asset not in assets:
            assets.append(asset)
        fix_level = str(entry.get("fix_level", "manual"))
        by_fix_level[fix_level] = by_fix_level.get(fix_level, 0) + 1
        changes = entry.get("changes", {})
        if isinstance(changes, Mapping):
            for prop in changes:
                change_count += 1
                key = str(prop)
                by_property[key] = by_property.get(key, 0) + 1
    return {
        "asset_count": len(assets),
        "change_count": change_count,
        "by_fix_level": by_fix_level,
        "by_property": by_property,
        "assets": assets,
    }


def build_rollback_plan(fix_plan: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Build the strict inverse of a fix plan, so a write can always be undone.

    Inverting twice must return the original plan; that identity is the only
    hard evidence that a rollback is trustworthy, and it is covered by tests.
    """

    rollback: list[dict[str, Any]] = []
    for entry in fix_plan:
        changes = entry.get("changes", {})
        if not isinstance(changes, Mapping):
            continue
        inverted = {
            str(prop): {"from": change.get("to"), "to": change.get("from")}
            for prop, change in changes.items()
            if isinstance(change, Mapping)
        }
        if not inverted:
            continue
        rollback.append(
            {
                "asset": str(entry.get("asset", "Unnamed")),
                "changes": inverted,
                "reason": "Restore the values captured before the approved fix.",
                "fix_level": str(entry.get("fix_level", "manual")),
            }
        )
    return rollback


def preview_texture_fixes(
    texture_records: Iterable[Mapping[str, Any]],
) -> dict[str, Any]:
    """Default entry point: plan, scope and rollback in one read-only bundle.

    Deliberately takes no host module and no approval flag -- there is no
    argument combination that turns this call into a write.
    """

    plans = plan_texture_fixes(texture_records)
    return {
        "dry_run": True,
        "requires_human_approval": True,
        "plans": plans,
        "scope": summarize_fix_scope(plans),
        "rollback": build_rollback_plan(plans),
    }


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
