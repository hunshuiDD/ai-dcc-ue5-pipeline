"""Read-only pipeline viewer and one-shot, session-bound UE import approval.

No MCP invocation. Host imports happen only for explicit plan/apply operations.
The existing run_tool_import entry point owns the actual import and receipts.
"""
from __future__ import annotations

from collections import deque
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import uuid

_PLANS = {}
_PREFIX = "ART_PIPELINE_JSON:"


def _configured_root(request, key):
    value = request.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Configure {key} in Editor Preferences > Plugins > Art Pipeline")
    path = Path(value)
    if not path.is_absolute():
        raise ValueError(f"{key} must be an absolute configured path")
    return path.resolve(strict=True)


def _inside(root, value, *, exists=True):
    root = Path(root).resolve(strict=True)
    path = Path(value)
    path = (path if path.is_absolute() else root / path).resolve(strict=exists)
    if not path.is_relative_to(root):
        raise ValueError("Path escapes its configured root")
    return path


def _json(path):
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict):
        raise ValueError("Expected a JSON object")
    return value


def _digest(path):
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def _selection(request):
    root = _configured_root(request, "outputs_root")
    asset = _inside(root, request["asset"])
    manifest = _inside(asset, "manifest.json")
    pair = _inside(asset, request["pair"])
    if not pair.is_dir():
        raise ValueError("Pair must be a directory inside the selected asset")
    return root, asset, manifest, pair


def _read_optional(root, name, errors):
    try:
        path = _inside(root, name, exists=False)
        return _json(path) if path.exists() else {}
    except (OSError, ValueError) as exc:
        error = {"file": name, "error": str(exc)}
        # Preserve malformed JSON for inspection, after the same containment check.
        try:
            error["raw"] = _inside(root, name).read_text(encoding="utf-8-sig")
        except (OSError, ValueError):
            pass
        errors.append(error)
        return {}


def _mapping(value, name, errors):
    if isinstance(value, dict):
        return value
    errors.append({"file": name, "error": "Expected a JSON object"})
    return {}


def _sequence(value, name, errors):
    if isinstance(value, list):
        return value
    errors.append({"file": name, "error": "Expected a JSON array"})
    return []


def snapshot(request):
    """Only read files, including malformed input. Never recompute MCP gates."""
    _PLANS.pop(request.get("session"), None)
    root = _configured_root(request, "outputs_root")
    repo = _configured_root(request, "repo_root")
    assets, errors = [], []
    for child in sorted(root.iterdir()):
        try:
            asset = _inside(root, child)
            if asset.is_dir() and (asset / "manifest.json").exists():
                assets.append({"name": child.name, "path": str(asset)})
        except (OSError, ValueError) as exc:
            errors.append({"file": child.name, "error": str(exc)})
    result = {"assets": assets, "errors": errors, "stages": [], "runs": [], "pairs": []}
    if not request.get("asset"):
        return result
    asset = _inside(root, request["asset"])
    manifest = _read_optional(asset, "manifest.json", errors)
    state = _read_optional(asset, "pipeline_state.json", errors)
    spec = {}
    asset_type = manifest.get("asset_type")
    if isinstance(asset_type, str) and re.fullmatch(r"[A-Za-z0-9_]+", asset_type):
        spec = _read_optional(repo / "specs", asset_type + ".json", errors)
    stage_defs = _mapping(spec.get("stages", {}), "spec.stages", errors)
    gates = _mapping(state.get("gates", {}), "state.gates", errors)
    signoffs = _mapping(manifest.get("signoffs", {}), "manifest.signoffs", errors)
    rounds = _mapping(state.get("rounds", {}), "state.rounds", errors)
    stage_auth = _mapping(manifest.get("stages", {}), "manifest.stages", errors)
    checks = _mapping(state.get("checks", {}), "state.checks", errors)
    versions = _sequence(state.get("versions", []), "state.versions", errors)
    for fbx in sorted(asset.rglob("*")):
        if fbx.suffix.lower() == ".fbx":
            try:
                _inside(asset, fbx)
                pair = str(_inside(asset, fbx.parent))
                if pair not in result["pairs"]:
                    result["pairs"].append(pair)
            except (OSError, ValueError) as exc:
                errors.append({"file": str(fbx), "error": str(exc)})
    receipts = []
    try:
        ue_root = _inside(asset, "ue", exists=False)
        receipt_files = sorted(ue_root.glob("*/tool_import_run*.json"))
    except (OSError, ValueError) as exc:
        errors.append({"file": "ue", "error": str(exc)})
        receipt_files = []
    for item in receipt_files:
        # Validation reports share the prefix but are not receipts.
        if item.name not in ("tool_import_run.json", "tool_import_run.apply.json"):
            continue
        record = _read_optional(asset, str(item.relative_to(asset)), errors)
        receipts.append({"path": str(item), "record": record})
    for i in range(11):
        stage = f"S{i}"
        definition = _mapping(stage_defs.get(stage, {}), "spec.stages." + stage, errors)
        gate = _mapping(gates.get(stage, {}), "state.gates." + stage, errors)
        auth = _mapping(stage_auth.get(stage, {}), "manifest.stages." + stage, errors)
        auto = gate.get("status")
        blockers = gate.get("errors")
        if i in (0, 1):
            parts = manifest.get("parts")
            auto = None
            if isinstance(parts, list) and parts:
                missing = []
                for part in parts:
                    try:
                        if not _inside(asset, part["file"]).is_file():
                            missing.append(str(part["file"]))
                    except (KeyError, TypeError, OSError, ValueError):
                        missing.append(str(part))
                auto, blockers = "fail" if missing else "pass", missing
        if i == 9:
            passed = any(r["record"].get("schema") == "tool_import_run.v1" and
                         r["record"].get("applied") is True and
                         r["record"].get("imported") is True and
                         r["record"].get("tool_chain_import_pass") is True and
                         _checks_pass(r["record"]) for r in receipts)
            auto = "pass" if passed else "not_run"
            blockers = [] if passed else ["仅 dry-run / 失败 / 无回执"]
        result["stages"].append({
            "stage": stage, "name": definition.get("name"), "auto": auto,
            "human_gate": definition.get("human_gate"),
            "signoff": signoffs.get(stage),
            "rounds": rounds.get(stage),
            "max_rounds": auth.get("max_rounds"),
            "blockers": blockers,
        })
    try:
        runs_path = _inside(asset, "runs.jsonl", exists=False)
        if runs_path.exists():
            with runs_path.open(encoding="utf-8-sig") as handle:
                lines = deque(handle, maxlen=200)
            for line in lines:
                try:
                    entry = json.loads(line)
                    if not isinstance(entry, dict):
                        raise ValueError("Expected run object")
                    result["runs"].append(entry)
                except ValueError as exc:
                    result["runs"].append({"error": str(exc), "raw": line.rstrip()})
    except (OSError, ValueError) as exc:
        errors.append({"file": "runs.jsonl", "error": str(exc)})
    last_written = None
    try:
        state_path = _inside(asset, "pipeline_state.json")
        last_written = datetime.fromtimestamp(state_path.stat().st_mtime, timezone.utc).isoformat()
    except (OSError, ValueError):
        pass
    result.update({"manifest": manifest, "state": state, "spec": spec, "receipts": receipts,
                   "checks": checks,
                   "latest_version": (versions or [None])[-1],
                   "last_written": last_written,
                   "notice": "以 MCP stage_status 为准；这里只显示最后写入的结果"})
    return result


def _tool(repo):
    path = _inside(repo, "tools/run_tool_import.py")
    spec = importlib.util.spec_from_file_location("_art_panel_import_tool", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _pair_files(pair, asset):
    # Same metadata naming convention as import_assets; actual validation is in the tool.
    files = [p for p in pair.rglob("*") if p.suffix.lower() == ".fbx" and p.is_file()]
    if len(files) != 1:
        raise ValueError("Select a pair directory containing exactly one FBX")
    fbx = _inside(asset, files[0])
    metadata_root = fbx.parent.parent if fbx.parent.name.casefold() == "fbx" else fbx.parent
    metadata = _inside(asset, metadata_root / (fbx.stem + ".metadata.json"))
    return fbx, metadata


def _destination_empty(destination, object_path=None):
    import unreal  # Host dependency, deliberately delayed.
    library = unreal.EditorAssetLibrary
    if library.does_directory_exist(destination) is not False:
        raise ValueError("Destination already exists or cannot be verified empty")
    if object_path and library.does_asset_exist(object_path) is not False:
        raise ValueError("Destination asset already exists or cannot be verified empty")


def _run_tool(repo, argv):
    tool = _tool(repo)
    # main's return code is false for a successful dry-run by design; inspect receipt instead.
    tool.main(argv)


def _checks_pass(record):
    checks = record.get("checks")
    return (record.get("errors") == [] and isinstance(checks, list) and bool(checks)
            and all(isinstance(c, dict) and c.get("result") == "pass" for c in checks))


def plan(request):
    session = request["session"]
    _PLANS.pop(session, None)
    _, asset, manifest_path, pair = _selection(request)
    manifest = _json(manifest_path)
    ue = manifest["ue"]
    base = ue["content_path"]
    if not isinstance(base, str) or not re.fullmatch(r"/Game(?:/[A-Za-z0-9_]+)+", base):
        raise ValueError("Invalid manifest UE content_path")
    if not isinstance(ue.get("project"), str) or not ue["project"]:
        raise ValueError("Missing manifest UE project")
    if not isinstance(ue.get("engine_version"), str) or not ue["engine_version"]:
        raise ValueError("Missing manifest engine version")
    repo = _configured_root(request, "repo_root")
    config = _inside(repo, "shared/configs/desktop.json")
    fbx, metadata = _pair_files(pair, asset)
    stem = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    run_id, index = stem, 1
    while _inside(asset, "ue/" + run_id, exists=False).exists():
        index += 1
        run_id = f"{stem}_{index}"
    run_dir = _inside(asset, "ue/" + run_id, exists=False)
    output = run_dir / "tool_import_run.json"
    apply_output = run_dir / "tool_import_run.apply.json"
    destination = base + "/" + run_id
    _destination_empty(destination)
    files = [manifest_path, fbx, metadata, config, _inside(repo, "tools/run_tool_import.py")]
    hashes = {str(p): _digest(p) for p in files}
    argv = ["--pair-dir", str(pair), "--destination", destination,
            "--output", str(output), "--session-only", "--expect-project", ue["project"],
            "--expect-engine-version", ue["engine_version"], "--repo-root", str(repo),
            "--platform-config", str(config), "--expect-fbx-sha256", hashes[str(fbx)]]
    # Atomically reserve a new run directory; never adopt an old run or follow a symlink.
    run_dir.parent.mkdir(parents=True, exist_ok=True)
    _inside(asset, run_dir.parent)
    run_dir.mkdir(exist_ok=False)
    _run_tool(repo, argv)
    receipt = _json(_inside(asset, output))
    if any(_digest(Path(p)) != digest for p, digest in hashes.items()):
        raise ValueError("Inputs changed while generating the plan")
    if receipt.get("source_fbx_sha256") != hashes[str(fbx)]:
        raise ValueError("Receipt FBX digest does not match the plan")
    hashes[str(output)] = _digest(output)
    token = uuid.uuid4().hex
    approved = (_checks_pass(receipt) and receipt.get("schema") == "tool_import_run.v1"
                and receipt.get("applied") is False and receipt.get("imported") is False
                and receipt.get("destination") == destination
                and receipt.get("pair_dir") == str(pair)
                and isinstance(receipt.get("planned_object_path"), str)
                and receipt["planned_object_path"].startswith(destination + "/"))
    entry = {"token": token, "asset": str(asset), "pair": str(pair), "repo": str(repo),
             "outputs_root": str(Path(request["outputs_root"]).resolve()),
             "hashes": hashes, "argv": argv, "receipt": receipt,
             "apply_output": str(apply_output), "destination": destination}
    report = {}
    if receipt.get("validation_report"):
        report_path = _inside(run_dir, receipt["validation_report"])
        report = _json(report_path)
        hashes[str(report_path)] = _digest(report_path)
    if approved:
        _PLANS[session] = entry
    return {"token": token if approved else None, "can_apply": approved,
            "destination": destination, "apply_output": str(apply_output),
            "fbx_sha256": hashes[str(fbx)], "receipt": receipt, "validation_report": report}


def apply(request):
    # Consume even a failed approval: retries require a fresh plan and modal confirmation.
    entry = _PLANS.pop(request["session"], None)
    if not entry or entry["token"] != request.get("token"):
        raise ValueError("No current, unused approved plan")
    root, asset, _, pair = _selection(request)
    repo = _configured_root(request, "repo_root")
    if (str(asset), str(pair), str(root), str(repo)) != (
            entry["asset"], entry["pair"], entry["outputs_root"], entry["repo"]):
        raise ValueError("Selection changed; generate a new plan")
    for name, expected in entry["hashes"].items():
        path = Path(name)
        _inside(asset if path.is_relative_to(asset) else repo, path)
        if _digest(path) != expected:
            raise ValueError("Plan is stale; inputs or receipt changed")
    output = _inside(asset, entry["apply_output"], exists=False)
    if output.exists() or output.with_name(output.stem + "_validation_report.json").exists():
        raise FileExistsError("Apply receipt/report already exists")
    _destination_empty(entry["destination"], entry["receipt"].get("planned_object_path"))
    argv = entry["argv"][:]
    argv[argv.index("--output") + 1] = str(output)
    _run_tool(repo, argv + ["--apply"])
    return {"receipt": _json(_inside(asset, output))}


def dispatch(request_json):
    """JSON-only bridge called by Slate. No command line or shell interpolation."""
    try:
        request = json.loads(request_json)
        action = request.get("action")
        if action == "invalidate":
            _PLANS.pop(request["session"], None)
            data = {}
        elif action in ("snapshot", "plan", "apply"):
            data = {"snapshot": snapshot, "plan": plan, "apply": apply}[action](request)
        else:
            raise ValueError("Unknown panel action")
        result = {"ok": True, "data": data}
    except Exception as exc:
        result = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    print(_PREFIX + json.dumps(result, ensure_ascii=True, separators=(",", ":")))
    return result
