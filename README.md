# ai-dcc-ue5-pipeline

An offline-first, AI-assisted DCC-to-UE5 art pipeline toolkit.

Language / 语言: **[English](README.md)** | [中文](README.zh-CN.md)

```text
DCC asset validation
  → normalized export
  → FBX + asset_metadata.json
  → UE5 import
  → engine-side revalidation
  → JSON / CSV report
  → AI explanation and handoff manual
  → human acceptance for complex behavior
```

The deterministic rule layer is the source of truth. The AI layer explains an existing report and never modifies assets.

This public snapshot includes the Blender add-on, the UE5 Python workflow for
Editor Utility Widgets, and the source of the UE 5.8 C++ editor plugin
(`plugin/ArtPipelineTools/`). See the [rule reference](docs/rule_reference.md) for
the deterministic checks implemented in the two Python validators.

## Repository layout

```text
ai-dcc-ue5-pipeline/
├─ blender_addon/
│  └─ art_pipeline_toolkit/
│     ├─ operators/       # validate, fix-plan and export entry points
│     ├─ rules/           # naming, transform, mesh, material, skeletal rules
│     ├─ ui/              # delayed Blender UI registration
│     ├─ core/            # issues, rule engine, config and reports
│     └─ config/
├─ ue5/
│  ├─ Content/EditorUtilities/  # UE5-created .uasset files replace placeholders
│  ├─ Python/                   # import, scan, fix-plan, material and reports
│  └─ Config/
├─ plugin/
│  └─ ArtPipelineTools/          # UE 5.8 C++ editor plugin: rule library, asset audit, import check, pipeline tab
├─ shared/
│  ├─ schemas/
│  └─ configs/
├─ ai_tools/
├─ agent-operation-safety/       # Agent tool-layer path, command, network and audit guard
├─ tests/
├─ docs/
├─ examples/
├─ README.md
├─ CHANGELOG.md
└─ LICENSE
```

Blender users install and enable only `blender_addon/art_pipeline_toolkit/`. It
owns the single Blender panel, Toolkit validation, read-only fix-plan preview,
user-triggered DeepSeek explanation, FBX/OBJ/glTF/USD export and metadata/report
artifacts. The earlier
`DccTool/dcc_export_tool/` directory is
kept as an internal cross-DCC backend and the Max/Maya adapter source; it no longer
declares a second Blender add-on entry point.

Open the add-on's `Edit > Preferences > Add-ons` panel to adjust deterministic
validation categories, naming prefixes, budgets and read-only repair guidance.
The scene-level external `Rule Config` remains the higher-priority override.

## Quick start

Requires Python 3.10+ for the offline layer:

```text
python -B -m unittest discover -s tests -v
```

Run the repeatable safety cases separately:

```text
python -B -m unittest discover -s agent-operation-safety/test_cases -v
```

Explain a report:

```text
python -B -m ai_tools.explain_report examples/invalid_asset/validation_report.json
```

Use the optional DeepSeek-V4-Flash explanation (requires a `DEEPSEEK_API_KEY` in the calling
process and makes one paid network request):

```text
python -B -m ai_tools.deepseek_responses examples/invalid_asset/validation_report.json
```

The default endpoint is `https://api.deepseek.com/responses` and the default model
is `deepseek-v4-flash`. For a compatible relay, set
`ART_PIPELINE_DEEPSEEK_BASE_URL` to its HTTPS API root before the call.

The existing DCC submodule can be checked separately from `DccTool`:

```text
python -B -m dcc_export_tool.tests.test_offline
```

## Current status

### Implemented and offline verified

- Shared metadata/report contracts and JSON Schemas;
- one combined Blender add-on entry path where `Validate` is preliminary-only,
  `Export Documents` writes detailed reports, `Export Objects Only` writes only
  selected format files, and `Export` handles host export plus selected documents;
- desktop/mobile rule configurations;
- Blender-side metadata bundles and a build script for a self-contained Blender add-on ZIP;
- UE5 Python import discovery, deterministic validation of exported metadata,
  CSV reporting and repair/material plans;
- deterministic AI report explanation/manual generation and an optional read-only DeepSeek-V4-Flash Responses API explanation;
- valid/invalid examples and offline regression tests.
- a standalone Agent tool-layer guard that allows allowlisted project reads
  and denies ordinary Agent writes, deletion, shell commands and network access
  by default. It also provides audit logging, a compile-failure circuit breaker
  and duplicate-operation checks.

### User-confirmed Blender and UE5 Python workflow validation (2026-08-09)

- Blender validation, document export, objects-only export, FBX export and read-only
  `AI Explain` were exercised in the target Blender host;
- the UE5 Editor Utility Widget discovery, import, report display, asset scan and
  read-only repair-plan flow were exercised in the target UE5 host;
- report reading and the opt-in DeepSeek explanation flow were confirmed to remain
  read-only for reports and assets.

### UE 5.8 C++ editor plugin (`plugin/ArtPipelineTools/`)

- Copy the folder into `<Project>/Plugins/` and build the editor target; it targets UE 5.8.3.
  `Demo/validate_host.ps1 -EngineRoot <engine> -Project <.uproject>` checks the installed copy,
  builds, or runs the plugin automation tests.
- Rule library and asset audit were exercised by the maintainer in the target editor.
- The import check (pre/post-import hooks; a violating newly imported asset can be
  deleted after a confirmation prompt) and the pipeline tab compile and pass automation
  tests, but have not been manually accepted in the editor. Controlled import covers
  static meshes only.
- Evidence that the plugin loads from a project's `Plugins` folder still needs to be
  recorded in the target project.

### Still asset-specific

- material compilation, skeleton correctness, visual output and runtime performance;
- applying any asset repair plan.

### Scope and cleanup decisions

- `docs/ARCHITECTURE.md` / `docs/architecture.zh-CN.md` are the canonical architecture pair;
- `docs/user_manual.md` / `docs/user_manual.zh-CN.md` are the canonical user-manual pair;
- `docs/MANUAL_ACCEPTANCE_OVERALL.md` is the current host-acceptance checklist;
- the cross-DCC `DccTool/dcc_export_tool/` backend remains for Max/Maya and compatibility tests,
  but is not a second Blender add-on;
- UE5 Editor Utility `.uasset` files remain explicit text placeholders until UE5 creates real assets.

### Blender one-file installation

Build the distributable ZIP from the repository root:

```text
python -B tools/package_blender_addon.py
```

This creates `dist/Art_Pipeline_Toolkit_Blender.zip`. In Blender, open
`Edit > Preferences > Add-ons > Install...`, select that ZIP, enable
`Art Pipeline Toolkit - DCC Export and Validation`, and save preferences. The ZIP
contains one top-level `art_pipeline_toolkit/` add-on directory plus its bundled
runtime dependencies, so users do not need to install `DccTool`, copy `shared/`,
or configure the repository path. Do not install `DccTool/dcc_export_tool/` as a
second Blender add-on. Max and Maya continue to use their own startup adapters
from that backend directory.

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) / [中文架构文档](docs/architecture.zh-CN.md), [docs/user_manual.md](docs/user_manual.md) / [中文用户手册](docs/user_manual.zh-CN.md), [Agent Operation Safety](agent-operation-safety/SKILL.md), and [docs/MANUAL_ACCEPTANCE_OVERALL.md](docs/MANUAL_ACCEPTANCE_OVERALL.md).
