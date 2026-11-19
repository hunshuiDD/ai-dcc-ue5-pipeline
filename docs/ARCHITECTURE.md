# Architecture

Language / 语言: **[English](ARCHITECTURE.md)** | [中文](architecture.zh-CN.md)

## Pipeline

```text
Blender asset
  └─ blender_addon/art_pipeline_toolkit
       ├─ rules / core / operators / ui
       └─ asset_metadata.json
             ↓
ue5/Python/import_assets.py
             ↓
ue5/Python/scan_assets.py + ue5/Config/ue_rules.json
             ↓
validation_report.json / CSV
       ├─ ai_tools/explain_report.py
       └─ ai_tools/generate_manual.py
       └─ ai_tools/deepseek_responses.py (optional, read-only)
```

## Boundary decisions

- `shared/` owns the metadata and validation report contracts.
- DCC and UE5 host APIs are imported lazily and are not required by offline tests.
- Rules are deterministic and produce evidence; AI only explains existing evidence.
- The optional DeepSeek-V4-Flash client sends only an allowlisted report summary after a user-triggered call; it returns text in memory and cannot write assets or reports.
- Texture and material changes are represented as plans first. Applying them requires human approval in UE5.
- The UE5 Python workflow imports ready FBX/metadata pairs through an explicit
  widget action. `build_import_report()` validates metadata. The host call
  `scan_imported_assets()` reports asset load status and flags manual review.
- The `.uasset` files under `ue5/Content/EditorUtilities/` are placeholders until created by the target UE5 Editor.

## Agent operation safety boundary

Any future Agent operation that reads or writes project data, runs a command or
uses the network must pass through `agent-operation-safety/sandbox.py`. This is a
tool-layer refusal boundary, not a prompt-level instruction: paths, deletion,
Shell, non-whitelisted domains, compile-failure circuit breaking and duplicate
side-effect operations produce a stable `SafetyViolation` code and a JSONL audit
event.

The default policy permits project-local read-only checks, gives ordinary Agent
calls no write roots, and reserves the audit directory for the safety logger;
deletion, Shell and network are disabled. Existing
Blender/UE5 read-only rule entry points remain unchanged. This is not an
operating-system sandbox; any host or external Agent that bypasses
`SafetySandbox` still needs a separate integration guard and human acceptance.
See [`agent-operation-safety/SKILL.md`](../agent-operation-safety/SKILL.md) for
the policy files and repeatable cases.

## Canonical scope

This file and `architecture.zh-CN.md` are the only architecture document pair.
The user-manual pair and `MANUAL_ACCEPTANCE_OVERALL.md` are the corresponding
operational entry points. The former standalone architecture copy was removed
because it was unreferenced and duplicated this document.

The cross-DCC `DccTool/dcc_export_tool/` backend, Max/Maya adapters, UE5 Python
entry points, material plan entry point and offline fixtures remain intentionally.
`ue5/Python/editor_bridge.py` is the small Editor Utility Widget boundary that
formats discovery, import, scan, report and read-only repair-plan results for
separate status, summary and scrollable result fields.
They are internal or later-host layers, not extra Blender installation paths.

## Single Blender add-on boundary

Blender users install and enable only `blender_addon/art_pipeline_toolkit/`. It owns
the combined panel, deterministic validation, FBX/OBJ/glTF/USD export and shared
metadata/report artifacts.

The panel exposes the Toolkit modules directly: `Validate` uses the shared rule
entry point, `Preview Fixes` calls `operators/fix_asset.py` for a read-only plan,
and `Export Documents` writes the detailed handoff artifacts. `Export` is the
separate host-export action.

The panel also maps object scope, document file switches and per-format FBX/OBJ/glTF/USD
options into the host exporter. These are host settings, not new shared metadata fields.

The add-on Preferences panel provides a small deterministic rule editor. It maps
validation category switches, naming prefixes, budgets and repair-preview guidance
to an in-memory rule configuration. Scene-level external JSON remains the higher
priority input. The preference editor never writes Blender assets.

For end users, `tools/package_blender_addon.py` produces
`dist/Art_Pipeline_Toolkit_Blender.zip`. The ZIP has only one top-level add-on
directory, `art_pipeline_toolkit/`; its `_runtime/` directory carries the shared
contracts and report bridge required by the panel. This keeps installation to one
Blender ZIP without asking users to install the repository or a second add-on.

`DccTool/dcc_export_tool/` is retained as an internal cross-DCC backend and as the
Max/Maya adapter source. It no longer declares Blender `bl_info` or a registration
entry point, so Blender users do not see or install a second add-on.

The single-add-on call sequence is:

```text
Art Pipeline Toolkit panel
  -> read selected Blender objects
  -> run shared naming/transform/mesh/material/skeletal rules
  -> show preliminary result in the panel
  -> [Export Documents] write metadata + JSON/CSV reports
  -> [Export Objects Only] run selected host exporters without documents
  -> [Export] block on errors, then run the selected host exporter
```

`Validate` does not create files. Detailed documents are an explicit user action
so a quick inspection does not leave output artifacts behind.

The add-on does not silently repair host assets. Complex asset fixes, real file
content, UE5 import state and visual/performance results remain human acceptance items.

## Verification levels

1. **Offline verified** — Python contracts, rules, report generation and text output.
2. **Host verified** — Blender/UE5 APIs, real FBX content, import settings and asset properties.
3. **Human accepted** — visual quality, material compilation, skeleton correctness and performance.

Only the first level is covered by the repository's default tests.
