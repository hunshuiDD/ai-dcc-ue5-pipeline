"""Small, offline-safe bridge for the UE5 Editor Utility Widget."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterable

from .import_assets import discover_export_pairs, import_asset_tasks
from .report_bridge import load_report
from .scan_assets import scan_imported_assets


REPORT_SUFFIX = ".validation_report.json"


def _result(
    ok: bool,
    status: str,
    summary: str,
    result_text: str,
    **values: Any,
) -> dict[str, Any]:
    return {
        "ok": ok,
        "status": status,
        "summary": summary,
        "result_text": result_text,
        **values,
    }


def _failure(exc: Exception) -> dict[str, Any]:
    message = f"{type(exc).__name__}: {exc}"
    return _result(False, "Failed", message, message)


def _report_path(metadata_file: str) -> Path:
    metadata_path = Path(metadata_file)
    suffix = ".metadata.json"
    stem = (
        metadata_path.name[: -len(suffix)]
        if metadata_path.name.endswith(suffix)
        else metadata_path.stem
    )
    return metadata_path.with_name(f"{stem}{REPORT_SUFFIX}")


def _display_value(value: Any) -> str:
    if isinstance(value, (dict, list, tuple)):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


def _format_report(report: dict[str, Any], report_path: Path) -> str:
    summary = report.get("summary", {})
    lines = [
        f"Report: {report_path}",
        f"Asset: {report.get('asset_name', 'Unknown')}",
        f"Platform: {report.get('platform', 'unknown')}",
        f"Source: {report.get('source', 'unknown')}",
        (
            "Errors {error} / Warnings {warning} / Info {info} / Total {total}"
        ).format(
            error=summary.get("error", 0),
            warning=summary.get("warning", 0),
            info=summary.get("info", 0),
            total=summary.get("total", 0),
        ),
    ]
    if report.get("source") == "image.basic_rules":
        from shared.image_checks import digest, read_local
        metadata = report.get("metadata", {})
        lines.append("Human review: pending; basic checks do not approve visual quality or publication.")
        lines.append("Snapshot only: rerun image checks after any input change.")
        if metadata.get("review_page") == "review.html":
            try:
                page = read_local(report_path.parent, "review.html", 64 * 1024 * 1024)
                if digest(page) != metadata.get("review_page_sha256"):
                    raise ValueError("Preview page changed after report generation")
                lines.append(f"Preview HTML: {report_path.parent / 'review.html'}")
            except (OSError, ValueError, RuntimeError) as exc:
                lines.append(f"Preview unavailable: {exc}")
    for issue in report.get("issues", []):
        lines.append(
            f"[{str(issue.get('severity', 'info')).upper()}] "
            f"{issue.get('rule_id', 'unknown')}: {issue.get('message', '')}"
        )
        if "current_value" in issue or "expected_value" in issue:
            lines.append(
                "  Current: "
                f"{_display_value(issue.get('current_value'))} -> Expected: "
                f"{_display_value(issue.get('expected_value'))}"
            )
        lines.append(f"  Fix Level: {issue.get('fix_level', 'manual')}")
    return "\n".join(lines)


def initialize() -> dict[str, Any]:
    """Return the values used by the widget's initial status fields."""

    return _result(True, "Ready", "Python bridge loaded", "Ready")


def discover_exports(export_root: str | Path) -> dict[str, Any]:
    """Discover Blender FBX/metadata pairs and format them for ResultsText."""

    try:
        pairs = discover_export_pairs(export_root)
    except (OSError, ValueError) as exc:
        return _failure(exc)

    items: list[dict[str, Any]] = []
    lines: list[str] = []
    for pair in pairs:
        item = dict(pair)
        metadata_file = item.get("metadata_file")
        report_path = _report_path(str(metadata_file)) if metadata_file else None
        item["report_file"] = (
            str(report_path) if report_path is not None and report_path.is_file() else None
        )
        items.append(item)

        state = "READY" if item.get("ready") else "BLOCKED"
        lines.append(f"[{state}] {Path(str(item['asset_file'])).name}")
        lines.append(f"  FBX: {item['asset_file']}")
        if metadata_file:
            lines.append(f"  Metadata: {metadata_file}")
            lines.append(f"  Report: {item['report_file'] or 'Not found'}")
        for issue in item.get("issues", []):
            lines.append(
                f"  {issue.get('rule_id', 'error')}: {issue.get('message', '')}"
            )

    ready_count = sum(1 for item in items if item.get("ready"))
    blocked_count = len(items) - ready_count
    status = "Empty" if not items else ("Blocked" if blocked_count else "Ready")
    summary = f"Found {ready_count} Ready / {blocked_count} Blocked"
    return _result(
        True,
        status,
        summary,
        "\n".join(lines) if lines else "No FBX exports found.",
        items=items,
        ready_count=ready_count,
        blocked_count=blocked_count,
    )


def import_ready_assets(
    export_root: str | Path,
    destination_path: str = "/Game/ArtPipeline_Test",
    unreal_module: Any | None = None,
) -> dict[str, Any]:
    """Rediscover, import, and verify the expected static mesh for each task."""

    discovered = discover_exports(export_root)
    if not discovered["ok"]:
        return discovered
    ready_pairs = [item for item in discovered["items"] if item.get("ready")]
    if not ready_pairs:
        return _result(
            True,
            "Blocked",
            "No ready assets",
            discovered["result_text"],
            imported_count=0,
            imported_paths=[],
            submitted_count=0,
            failed_count=0,
            unverified_count=0,
        )

    try:
        host_unreal = unreal_module
        if host_unreal is None:
            import unreal as host_unreal  # type: ignore[import-not-found]
        tasks = import_asset_tasks(ready_pairs, destination_path, host_unreal)
    except Exception as exc:  # UE host exceptions must reach the widget status.
        message = f"{type(exc).__name__}: {exc}"
        return _result(
            False,
            "Failed",
            message,
            message,
            imported_count=0,
            imported_paths=[],
            submitted_count=0,
            failed_count=0,
            unverified_count=0,
        )

    imported_paths: list[str] = []
    imported_count = 0
    item_results = []
    failed_count = 0
    unverified_count = 0
    editor_asset_library = getattr(host_unreal, "EditorAssetLibrary", None)
    load_asset = getattr(editor_asset_library, "load_asset", None)
    for task in tasks:
        expected_type_name = "StaticMesh"
        for pair in ready_pairs:
            if Path(str(pair["asset_file"])).resolve() == Path(str(getattr(task, "filename", ""))).resolve():
                metadata = json.loads(Path(pair["metadata_file"]).read_text(encoding="utf-8"))
                if metadata.get("asset_type") == "skeletal_mesh":
                    expected_type_name = "SkeletalMesh"
                break
        expected_type = getattr(host_unreal, expected_type_name, None)
        item_result = {"name": getattr(task, "destination_name", ""), "status": "Unverified"}
        item_results.append(item_result)
        paths = getattr(task, "imported_object_paths", None)
        if paths is None and hasattr(task, "get_editor_property"):
            try:
                paths = task.get_editor_property("imported_object_paths")
            except Exception:
                paths = None
        returned_paths = [str(path) for path in (paths or ())]
        item_result["returned_paths"] = returned_paths
        if not returned_paths:
            unverified_count += 1
            continue

        expected_path = (
            f"{str(getattr(task, 'destination_path', '')).rstrip('/')}"
            f"/{getattr(task, 'destination_name', '')}"
        )
        matching_path = next(
            (
                path
                for path in returned_paths
                if path.split(".", 1)[0].casefold() == expected_path.casefold()
            ),
            None,
        )
        if matching_path is None:
            failed_count += 1
            item_result["status"] = "Failed"
            continue
        if not callable(load_asset) or not isinstance(expected_type, type):
            unverified_count += 1
            continue
        try:
            imported_asset = load_asset(matching_path)
        except Exception:
            unverified_count += 1
            continue
        if isinstance(imported_asset, expected_type):
            imported_count += 1
            imported_paths.append(matching_path)
            item_result["status"] = "Verified"
        else:
            failed_count += 1
            item_result["status"] = "Failed"

    submitted_count = len(tasks)
    if submitted_count == 0 or unverified_count == submitted_count:
        status = "Unverified"
    elif imported_count == submitted_count:
        status = "Completed"
    elif imported_count:
        status = "Partial"
    elif failed_count:
        status = "Failed"
    else:
        status = "Unverified"

    lines = [
        f"Verified {imported_count} / {submitted_count} submitted asset task(s) "
        f"to {destination_path}."
    ]
    lines.extend(imported_paths or ["UE did not return imported object paths; check Output Log."])
    return _result(
        status == "Completed",
        status,
        (
            f"Imported {imported_count} / {submitted_count}; "
            f"failed {failed_count}; unverified {unverified_count}"
        ),
        "\n".join(lines),
        imported_count=imported_count,
        items=item_results,
        imported_paths=imported_paths,
        submitted_count=submitted_count,
        failed_count=failed_count,
        unverified_count=unverified_count,
    )

def scan_assets(
    asset_paths: Iterable[str],
    unreal_module: Any | None = None,
) -> dict[str, Any]:
    """Run the current UE load boundary and format its results for the panel."""

    paths = [str(path) for path in asset_paths if str(path)]
    if not paths:
        return _result(True, "Blocked", "No imported asset paths", "Import assets first.")
    try:
        items = scan_imported_assets(paths, unreal_module)
    except Exception as exc:  # UE host exceptions must reach the widget status.
        return _failure(exc)

    loaded_count = sum(1 for item in items if item.get("loaded"))
    lines = [
        f"[{'LOADED' if item.get('loaded') else 'MISSING'}] {item.get('asset_path', '')}"
        for item in items
    ]
    lines.append("Manual validation is still required for materials, skeletons and visuals.")
    return _result(
        True,
        "Completed",
        f"Loaded {loaded_count} / {len(items)}",
        "\n".join(lines),
        items=items,
        loaded_count=loaded_count,
    )


def open_reports(export_root: str | Path) -> dict[str, Any]:
    """Load every report below Export Root and return full scrollable text."""

    root = Path(export_root)
    if not root.is_dir():
        return _failure(NotADirectoryError(str(root)))
    report_paths = sorted(root.rglob(f"*{REPORT_SUFFIX}"))
    if not report_paths:
        return _result(True, "Empty", "No reports found", "No validation reports found.")

    reports: list[dict[str, Any]] = []
    sections: list[str] = []
    invalid_count = 0
    for path in report_paths:
        try:
            report = load_report(path)
        except (OSError, ValueError) as exc:
            invalid_count += 1
            sections.append(f"[INVALID] {path}\n{type(exc).__name__}: {exc}")
            continue
        reports.append({"report_file": str(path), "report": report})
        sections.append(_format_report(report, path))

    status = "Completed" if invalid_count == 0 else "Completed with errors"
    summary = f"Loaded {len(reports)} report(s) / {invalid_count} invalid"
    return _result(
        invalid_count == 0,
        status,
        summary,
        "\n\n".join(sections),
        reports=reports,
        report_count=len(reports),
        invalid_count=invalid_count,
    )


def ai_explain_report(export_root: str | Path) -> dict[str, Any]:
    """Explain exactly one report with DeepSeek and return text for ResultsText."""

    opened = open_reports(export_root)
    reports = opened.get("reports", [])
    if len(reports) != 1:
        return _result(
            opened["ok"],
            "Blocked",
            "AI explanation requires exactly one valid report",
            opened["result_text"],
        )
    try:
        from ai_tools.deepseek_responses import explain_with_deepseek

        explanation = explain_with_deepseek(reports[0]["report"])
    except Exception as exc:
        return _failure(exc)
    return _result(
        True,
        "Completed",
        "Generated one read-only AI explanation",
        explanation,
        report_file=reports[0]["report_file"],
    )


def generate_repair_plan(export_root: str | Path) -> dict[str, Any]:
    """Create a read-only review plan from report issues; never write UE assets."""

    opened = open_reports(export_root)
    if opened.get("status") == "Empty" or not opened.get("reports"):
        return _result(opened["ok"], opened["status"], opened["summary"], opened["result_text"])

    plans: list[dict[str, Any]] = []
    lines: list[str] = []
    for item in opened["reports"]:
        report = item["report"]
        asset_name = str(report.get("asset_name", "Unknown"))
        for issue in report.get("issues", []):
            plan = {
                "asset": asset_name,
                "rule_id": issue.get("rule_id", "unknown"),
                "severity": issue.get("severity", "info"),
                "message": issue.get("message", ""),
                "current_value": issue.get("current_value"),
                "expected_value": issue.get("expected_value"),
                "fix_level": issue.get("fix_level", "manual"),
                "report_file": item["report_file"],
            }
            plans.append(plan)
            lines.append(
                f"[{str(plan['fix_level']).upper()}] {asset_name} / {plan['rule_id']}"
            )
            lines.append(f"  {plan['message']}")
            lines.append(
                f"  {_display_value(plan['current_value'])} -> "
                f"{_display_value(plan['expected_value'])}"
            )

    result_text = "\n".join(lines) if lines else "No repair plan items found."
    return _result(
        opened["ok"],
        "Completed",
        f"Generated {len(plans)} read-only plan item(s)",
        result_text,
        plans=plans,
        plan_count=len(plans),
    )


def check_images(manifest_path: str | Path, output_dir: str | Path | None = None,
                 *, sample_dir: str | Path | None = None) -> dict[str, Any]:
    """Generate local basic-image evidence and show it through the existing report UI."""
    try:
        from .image_review import prepare_image_review
        result = prepare_image_review(manifest_path, output_dir, sample_dir=sample_dir)
        report = result["report"]
        status = "Review pending" if report["passed"] else "Blocked"
        return _result(True, status,
                       f"Image errors {report['summary']['error']} / warnings {report['summary']['warning']}; human review pending",
                       _format_report(report, Path(result["report_file"])), **result)
    except (OSError, ValueError, RuntimeError) as exc:
        return _failure(exc)
