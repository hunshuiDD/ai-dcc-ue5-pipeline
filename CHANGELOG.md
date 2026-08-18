# Changelog

## Unreleased

### Changed

- Recorded user-confirmed Blender, UE5 Editor Utility Widget and read-only DeepSeek acceptance for the implemented core workflow; material, visual, performance and real repair outcomes remain asset-specific.
- Added a Blender `AI Explain` action that reuses the in-memory validation report,
  calls DeepSeek only after an explicit click, and writes no Blender data or
  report/export file. The one-file Blender package now bundles the read-only AI
  client and prompts.
- Switched the optional, read-only AI report client to the official
  DeepSeek-V4-Flash Responses API, with `DEEPSEEK_API_KEY` and
  `ART_PIPELINE_DEEPSEEK_*` environment variables as the primary configuration.
- Retained the former `OPENAI_*` environment variables only as compatibility
  fallbacks and reject insecure or credential-bearing relay URLs.
- Added an opt-in, read-only DeepSeek Responses API client for report explanations
  and handoff manuals, with allowlisted report fields, local-path redaction and
  a single-report UE5 Widget bridge entry.
- Blender no longer requires the `RIG_` prefix for armature names by default;
  the Armature Prefix preference remains available as an optional override.
- Added an offline-safe UE5 Editor Utility Widget Python bridge with panel-ready
  discovery, import, scan, report display and read-only repair-plan results.
- Added a Blender Add-on Preferences rule editor for validation category switches,
  naming prefixes, budgets and read-only repair guidance/fix levels.
- Consolidated public documentation around the paired architecture/user manuals and the overall host-acceptance checklist.
- Removed an unreferenced architecture duplicate and a stale validation checklist that conflicted with the single Blender add-on workflow.
- Kept the cross-DCC backend and future host entry points explicitly documented as retained internal scope.

## 0.1.0 — 2026-08-01

### Added

- Fine-grained Blender export controls for object scope, document file selection and
  FBX/OBJ/glTF/USD-specific exporter parameters.
- Added `Export Objects Only`, which exports the selected format files without
  writing metadata, validation JSON or CSV documents.
- Export naming now uses `Asset Name` only for the output folder; exported files and
  Blender objects retain their original object names.
- Exposed the original Art Pipeline Toolkit operator layer in the single Blender
  panel: shared validation, read-only fix-plan preview and host export are now
  visibly separated from the internal DccTool backend.
- Separate Blender validation and document export actions: `Validate` no longer
  writes metadata/report files, while `Export Documents` writes the detailed
  metadata, JSON and CSV handoff artifacts.
- One-file Blender distribution builder: `tools/package_blender_addon.py` creates
  `dist/Art_Pipeline_Toolkit_Blender.zip` with the add-on runtime dependencies bundled.
- Single Blender add-on boundary: `art_pipeline_toolkit` now owns the combined
  validation/export panel and `DccTool/dcc_export_tool` is no longer a second
  Blender registration entry.
- Offline coverage for the standalone combined add-on host-export orchestration.
- Initial DCC → metadata → UE5 report → AI explanation framework.
- Shared JSON contracts, schemas and platform configurations.
- Blender `art_pipeline_toolkit` package scaffold.
- UE5 Python import, scan, repair-plan, material-plan and report bridge entries.
- Deterministic AI report explanation and manual generation.
- Examples, offline tests and human acceptance documentation.
- Chinese architecture/user manuals and README language-switch links.
- Merged Blender workflow is owned by one Art Pipeline Toolkit panel and writes
  metadata plus JSON/CSV validation reports.

### Known limitations

- Editor Utility Widget `.uasset` files are placeholders.
- Real Blender/UE5 host behavior, FBX content, material compilation and performance remain manual validation items.
