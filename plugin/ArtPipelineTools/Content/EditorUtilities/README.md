# UE5 Editor Utility widgets

This directory is intentionally empty of `.uasset` files.

It previously held two 214-byte text files named `EUW_ArtPipeline.uasset` and
`EUW_AssetReport.uasset`. They were never loadable UE assets — they only marked
the intended paths. They were removed on 2026-09-19 because a real widget now
exists and a fake `.uasset` inside a plugin's `Content/` is something the Editor
tries to load.

The working widget lives in the target project, not in this plugin:
`UEProject_5.8/Content/Editor/Tool/EUW_ArtPipeline.uasset`. It drives the
`ExecutePythonScript` nodes against `art_pipeline.editor_bridge`, which exposes
`initialize`, `discover_exports`, `import_ready_assets`, `scan_assets`,
`open_reports`, `ai_explain_report`, `generate_repair_plan` and `check_images`.

Because the widget is project content, it does not travel with this plugin. Note
also that `editor_bridge` imports `shared` from the repository checkout, so the
repository root must be on `sys.path` for the widget to work — see the
`repo_root_registered_for_shared` field in a pipeline receipt.
