# User manual

Language / 语言: **[English](user_manual.md)** | [中文](user_manual.zh-CN.md)

## Offline smoke test

From the repository root, run:

```text
python -B -m unittest discover -s tests -v
```

The bundled example files can be used to inspect a passing and a failing report:

- `examples/valid_asset/asset_metadata.json`
- `examples/invalid_asset/asset_metadata.json`

## Blender workflow

1. From the repository root, run `python -B tools/package_blender_addon.py`.
2. In Blender, open `Edit > Preferences > Add-ons > Install...` and select
   `dist/Art_Pipeline_Toolkit_Blender.zip`.
3. Enable `Art Pipeline Toolkit - DCC Export and Validation`, then save Blender
   preferences. Do not install `DccTool/dcc_export_tool/` as another Blender
   add-on. The ZIP already contains the `shared` and bridge runtime dependencies.
4. Open a real scene and confirm the selected objects before running validation.
5. Open the 3D View sidebar's `Pipeline` tab. Set the asset name, output root,
   optional rule config and export formats.
   `Object Scope` controls selected objects versus the entire scene, and
   `Include Children` controls recursive child collection.
6. Run `Validate`. This performs the preliminary naming, transform,
   mesh/material and skeletal checks and updates the on-panel summary only. It
   does not create metadata, JSON or CSV files.
   The `Result` list keeps all issues in a fixed six-row scrollable view; use the
   mouse wheel or its scrollbar to inspect the remaining entries.
7. Run `Preview Fixes` to display the existing `fix_asset.py` plan for
   unapplied transforms. This is a read-only preview; it does not change
   Blender data and complex fixes still require human approval.
8. Run `Export Documents` when a detailed handoff is needed. It writes
   `<object>.metadata.json`, `<object>.validation_report.json`, and
   `<object>.validation_report.csv` under the `<asset name>` output directory. It can
   export a report even when validation contains errors, so the result can be
   reviewed and approved manually.
9. Run `Export Objects Only` when only the selected format files are needed. It
   uses the same object scope and format settings, but never writes metadata,
   validation JSON or CSV documents.
10. Run `Export` when the actual Blender asset export and selected document
   outputs are intended. If an error
   remains, export is blocked. Otherwise the real
   Blender exporter runs and the asset directory receives
   `<object>.metadata.json`, `<object>.validation_report.json`, and
   `<object>.validation_report.csv`.
11. Open the FBX in the receiving environment and compare the actual asset with the
   report.

The bridge does not create an FBX during offline tests and does not silently
repair Blender data. Real FBX content, material slots, skeleton binding and
visual results remain host-side or human acceptance items.

### Export controls

- `Document Output` independently enables metadata JSON, validation JSON and CSV.
- `Export Objects Only` uses the selected formats and object scope while skipping all document outputs.
- `FBX Options` controls selected-only export, unit scale, leaf bones, mesh modifiers,
  custom properties and animation baking.
- `OBJ Options` controls selected-only export, materials, UVs, normals and triangulation.
- `glTF Options` controls binary GLB versus separate glTF, materials, skins, morphs and animations.
- `USD Options` controls selected-only export, materials, UV maps, normals and animation.

These settings are mapped to the corresponding Blender exporter. Optional parameters
not available in the installed Blender version are skipped; the resulting asset still
requires host-side and UE5 manual acceptance.

`Asset Name` is used only for the output folder. Files and Blender objects keep their
original object names. For a multi-object combined export, the first object name plus
`_and_<count>_objects` is used as the deterministic file stem.

### Blender Add-on Preferences rule editor

Open `Edit > Preferences > Add-ons`, expand `Art Pipeline Toolkit`, and use the
rule editor to quickly change:

- validation category switches for naming, transform, mesh, material and skeletal checks;
- naming prefixes, scale tolerance and static/skeletal/material budgets;
- the repair guidance text and preview `fix_level` shown by `Preview Fixes`.

The default **Armature Prefix** is empty, so Blender does not require `RIG_`
for armature names. Existing users who previously saved `RIG_` can clear that
field or select **Reset Rule Preferences**.

Click `Reset Rule Preferences` to restore the built-in values. These settings are
stored in Blender user preferences and are used when the scene-level `Rule Config`
field is empty. A scene-level external JSON remains the higher-priority override.
Changing a preference affects the next `Validate`, `Preview Fixes`, `Export Documents`
or `Export` operation; it does not modify Blender asset data or automatically save
Blender user preferences.

## UE5 workflow

Enable `Python Editor Script Plugin` and `Editor Scripting Utilities`, then add
the local repository root (for example, `<your-local-repository-root>`) under
`Edit > Project Settings > Plugins > Python > Additional Paths`. Restart the
Editor and call the widget bridge from an Editor Utility Widget
`Execute Python Script` node:

```python
from ue5.Python.editor_bridge import initialize

result = initialize()
StatusText = result["status"]
SummaryText = result["summary"]
ResultsText = result["result_text"]
```

The widget buttons call `discover_exports()`, `import_ready_assets()`,
`scan_assets()`, `open_reports()` and `generate_repair_plan()`. Each function
returns plain status/summary/result text for separate Text Blocks. Put
`ResultsText` inside a Scroll Box; report loading and repair planning remain
read-only.

1. Copy the Python scripts into the UE5 Editor Python environment.
2. Configure platform thresholds in `ue5/Config/ue_rules.json`.
3. Discover FBX/metadata pairs before importing. Blender writes these as
   `<asset_root>/fbx/<file_stem>.fbx` and
   `<asset_root>/<file_stem>.metadata.json`; the UE5 discovery step follows
   this layout rather than requiring the metadata beside the FBX.
4. Import through the Editor and inspect the resulting asset properties.
5. Generate JSON/CSV reports and review warnings manually.

## AI workflow

```text
validation_report.json
  → ai_tools/explain_report.py
  → artist-facing Markdown explanation
```

AI output is a reading aid. It cannot prove that a Blender scene, FBX file, UE5 asset or visual result is correct.

### Optional DeepSeek-V4-Flash explanation

The local deterministic explanation remains available without a key. To request a
model-generated explanation, set `DEEPSEEK_API_KEY` in the terminal or environment
that starts the tool; do not place the key in this repository or a report file.
For a one-off Windows PowerShell session:

```powershell
$env:DEEPSEEK_API_KEY = "your_deepseek_key_here"
python -B -m ai_tools.deepseek_responses examples/invalid_asset/validation_report.json
```

The default model is `deepseek-v4-flash`; the default endpoint is
`https://api.deepseek.com/responses`. Set `ART_PIPELINE_DEEPSEEK_MODEL` before the
call only when a different compatible model is intentionally required. To use a
trusted, Responses-compatible relay instead of the official endpoint, set its
HTTPS API root before the call:

```powershell
$env:ART_PIPELINE_DEEPSEEK_BASE_URL = "https://relay.example.com"
```

The client appends `/responses` itself, rejects non-HTTPS addresses and addresses
with embedded credentials, and does not fall back to `/chat/completions`. Confirm
that the relay supports the Responses API and that its privacy, retention and
billing policies are acceptable before sending a report. `OPENAI_API_KEY`,
`ART_PIPELINE_OPENAI_MODEL`, and `ART_PIPELINE_OPENAI_BASE_URL` remain temporary
compatibility fallbacks for existing local setups. The client sends one allowlisted,
path-redacted report summary, returns text in memory and does not write a report
or asset. Each invocation can incur API usage charges.

For the UE5 Editor Utility Widget, set the environment variable before starting
the Editor, add an **AI Explain Report** button, and call:

```python
from ue5.Python.editor_bridge import ai_explain_report

result = ai_explain_report(ExportRoot)
StatusText = result["status"]
SummaryText = result["summary"]
ResultsText = result["result_text"]
```

This action runs only when `ExportRoot` contains exactly one valid report. With
zero or multiple reports it is blocked before any API call, so select or isolate
the intended export folder first.

### Blender AI explanation

The Blender **Art Pipeline Toolkit** section includes an **AI Explain** button.
It reruns the same in-memory deterministic validation used by **Validate**, sends
only the allowlisted and path-redacted report summary to DeepSeek, and displays
the explanation in the existing scrollable **Result** list. It does not create
metadata, JSON, CSV or object export files, and it does not change Blender data.

Set `DEEPSEEK_API_KEY` before starting Blender. Each click makes one paid network
request; do not use it until the selected object scope and rule configuration are
the ones you intend to explain.

## Manual acceptance

Use [MANUAL_ACCEPTANCE_OVERALL.md](MANUAL_ACCEPTANCE_OVERALL.md) for the host-side checklist and evidence requirements.
