"""The single Blender add-on entry point for the DCC-to-UE5 pipeline."""

from __future__ import annotations

import sys
from pathlib import Path


def _runtime_root() -> Path | None:
    candidate = Path(__file__).resolve().parent / "_runtime"
    return candidate if candidate.is_dir() else None


def _repository_root() -> Path | None:
    package_path = Path(__file__).resolve()
    for candidate in (package_path.parent, *package_path.parents):
        if (candidate / "shared").is_dir():
            return candidate
    return None


_RUNTIME_ROOT = _runtime_root()
if _RUNTIME_ROOT is not None and str(_RUNTIME_ROOT) not in sys.path:
    sys.path.insert(0, str(_RUNTIME_ROOT))

_REPOSITORY_ROOT = _repository_root()
if _REPOSITORY_ROOT is not None and str(_REPOSITORY_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPOSITORY_ROOT))

bl_info = {
    "name": "Art Pipeline Toolkit - DCC Export and Validation",
    "author": "DCCTool_AI contributors",
    "version": (0, 3, 0),
    "blender": (3, 0, 0),
    "location": "View3D > Sidebar > Pipeline",
    "description": "Single Blender add-on for DCC export, validation and shared reports.",
    "category": "Pipeline",
}


def register() -> None:
    from .ui.main_panel import register as register_ui

    register_ui()


def unregister() -> None:
    from .ui.main_panel import unregister as unregister_ui

    unregister_ui()
