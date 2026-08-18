"""Validation operator logic."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping

from shared.contracts import read_json

from ..core.config_loader import default_rules_path, load_rules
from ..core.rule_engine import run_rules


def validate_asset(
    metadata: Mapping[str, Any],
    config: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    return run_rules(metadata, config or load_rules(default_rules_path()))


def validate_asset_file(
    metadata_path: str | Path,
    config_path: str | Path | None = None,
) -> dict[str, Any]:
    config = load_rules(config_path or default_rules_path())
    return validate_asset(read_json(metadata_path), config)
