"""Build a clean host-plugin zip without caches or compiled bytecode."""

from __future__ import annotations

from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile


PROJECT_ROOT = Path(__file__).resolve().parents[1]
PACKAGE_ROOT = PROJECT_ROOT / "dcc_export_tool"
OUTPUT_PATH = PROJECT_ROOT / "dcc_export_tool_framework.zip"


def main() -> None:
    if not PACKAGE_ROOT.is_dir():
        raise SystemExit(f"Missing package directory: {PACKAGE_ROOT}")

    with ZipFile(OUTPUT_PATH, "w", compression=ZIP_DEFLATED) as archive:
        for path in sorted(PACKAGE_ROOT.rglob("*")):
            if not path.is_file() or "__pycache__" in path.parts or path.suffix == ".pyc":
                continue
            relative = path.relative_to(PROJECT_ROOT).as_posix()
            archive.write(path, relative)

    print(f"Created {OUTPUT_PATH} ({OUTPUT_PATH.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
