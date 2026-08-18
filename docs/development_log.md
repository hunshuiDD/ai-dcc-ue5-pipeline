# Development log

## 2026-08-01 — Repository scaffold

- Consolidated the DCC-to-UE5 overall framework into a publishable repository layout.
- Added a shared metadata/report contract, schemas and desktop/mobile thresholds.
- Added Blender package entry points for rules, operators, core helpers and UI registration.
- Added UE5 import, scan, fix-plan, material-plan and report bridge entry points.
- Added deterministic AI explanation and manual generation.
- Added valid/invalid examples and offline tests.
- Marked Editor Utility Widget assets as placeholders because valid `.uasset` files must be created in the target UE5 Editor.

## Evidence policy

The development log distinguishes code implementation from host-side acceptance. No Blender/UE5 runtime claim is made without a corresponding manual validation record.

## 2026-08-02 — Scope audit and documentation trim

- Kept the deterministic DCC → metadata → UE5 report → AI explanation chain unchanged.
- Declared the paired architecture and user-manual files as the canonical public documentation.
- Removed the unreferenced duplicate architecture document and the stale host checklist that still
  instructed users to install the old Blender add-on entry.
- Kept the cross-DCC backend, Max/Maya adapters, UE5 Python entry points, material-plan entry point,
  test fixtures and UE5 placeholder assets because each remains part of the current or planned boundary.

## 2026-08-09 — User-confirmed Blender, UE5 and AI acceptance

- Confirmed the Blender validation/export workflow and the read-only `AI Explain` action in the target Blender host.
- Confirmed the UE5 Editor Utility Widget discovery, import, report display, scan and read-only repair-plan workflow in the target UE5 host.
- Confirmed the opt-in DeepSeek explanation route displays text only and does not write reports or assets.
- Kept material compilation, visual quality, runtime performance and real asset repair outcomes as asset-specific acceptance work.
