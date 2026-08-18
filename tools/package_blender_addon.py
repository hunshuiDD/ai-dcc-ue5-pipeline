"""Build the one-file Blender add-on distribution ZIP."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile


PROJECT_ROOT = Path(__file__).resolve().parents[1]
PLUGIN_SOURCE = PROJECT_ROOT / "blender_addon" / "art_pipeline_toolkit"
DEFAULT_OUTPUT = PROJECT_ROOT / "dist" / "Art_Pipeline_Toolkit_Blender.zip"
PACKAGE_ROOT = "art_pipeline_toolkit"
SKIP_DIRECTORIES = {"__pycache__", "integration"}


def _iter_files(root: Path) -> Iterable[Path]:
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        if any(directory in SKIP_DIRECTORIES for directory in path.parts):
            continue
        if path.suffix == ".pyc":
            continue
        yield path


def _write_file(archive: ZipFile, source: Path, archive_path: str) -> None:
    archive.write(source, archive_path.replace("\\", "/"))


def _write_plugin(archive: ZipFile) -> None:
    for source in _iter_files(PLUGIN_SOURCE):
        relative = source.relative_to(PLUGIN_SOURCE).as_posix()
        _write_file(archive, source, f"{PACKAGE_ROOT}/{relative}")


def _write_runtime(archive: ZipFile) -> None:
    runtime_root = f"{PACKAGE_ROOT}/_runtime"
    runtime_files = (
        (
            PROJECT_ROOT / "blender_addon" / "__init__.py",
            f"{runtime_root}/blender_addon/__init__.py",
        ),
        (
            PROJECT_ROOT / "blender_addon" / "pipeline_export.py",
            f"{runtime_root}/blender_addon/pipeline_export.py",
        ),
        (
            PROJECT_ROOT / "ue5" / "__init__.py",
            f"{runtime_root}/ue5/__init__.py",
        ),
        (
            PROJECT_ROOT / "ue5" / "Python" / "__init__.py",
            f"{runtime_root}/ue5/Python/__init__.py",
        ),
        (
            PROJECT_ROOT / "ue5" / "Python" / "report_bridge.py",
            f"{runtime_root}/ue5/Python/report_bridge.py",
        ),
    )
    for source, archive_path in runtime_files:
        if not source.is_file():
            raise FileNotFoundError(f"Missing Blender package dependency: {source}")
        _write_file(archive, source, archive_path)

    shared_root = PROJECT_ROOT / "shared"
    for source in _iter_files(shared_root):
        relative = source.relative_to(shared_root).as_posix()
        _write_file(archive, source, f"{runtime_root}/shared/{relative}")

    ai_tools_root = PROJECT_ROOT / "ai_tools"
    for source in _iter_files(ai_tools_root):
        relative = source.relative_to(ai_tools_root).as_posix()
        _write_file(archive, source, f"{runtime_root}/ai_tools/{relative}")


def build_package(output_path: str | Path = DEFAULT_OUTPUT) -> Path:
    """Create a self-contained legacy Blender add-on ZIP."""

    if not PLUGIN_SOURCE.is_dir():
        raise FileNotFoundError(f"Missing Blender add-on source: {PLUGIN_SOURCE}")

    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(output, "w", compression=ZIP_DEFLATED) as archive:
        _write_plugin(archive)
        _write_runtime(archive)

    with ZipFile(output) as archive:
        names = set(archive.namelist())
    if not any(name == f"{PACKAGE_ROOT}/__init__.py" for name in names):
        raise RuntimeError("The package does not contain the Blender add-on entry point")
    if any(name.startswith("DccTool/") for name in names):
        raise RuntimeError("The Blender package must not include the DccTool backend")
    return output


def main() -> None:
    output = build_package()
    print(f"Created {output} ({output.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
