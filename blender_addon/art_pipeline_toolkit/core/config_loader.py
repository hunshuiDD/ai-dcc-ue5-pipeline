"""Load JSON rule configuration without Blender dependencies."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from shared.contracts import read_json


def load_rules(path: str | Path) -> dict[str, Any]:
    payload = read_json(path)
    if not isinstance(payload, dict):
        raise ValueError("Rule configuration must be a JSON object")
    return payload


def default_rules_path() -> Path:
    return Path(__file__).resolve().parents[1] / "config" / "default_rules.json"
