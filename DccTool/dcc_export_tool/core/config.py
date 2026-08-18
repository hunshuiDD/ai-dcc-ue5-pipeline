# -*- coding: utf-8 -*-
"""配置加载与合并。

默认配置随包提供（config/default_config.json）；
用户可通过工程级配置文件覆盖任意字段（深合并）。
"""

from __future__ import annotations

import copy
import json
import os
from typing import Any, Dict, Optional


# 默认配置文件路径（包内 config 目录）
_DEFAULT_CONFIG_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "config",
    "default_config.json",
)


def _deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    """深合并两个字典：override 覆盖 base，嵌套 dict 递归合并。"""
    result = copy.deepcopy(base)
    for key, value in override.items():
        if key in result and isinstance(result[key], dict) and isinstance(value, dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


def load_default_config() -> Dict[str, Any]:
    """加载随包默认配置。"""
    with open(_DEFAULT_CONFIG_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def load_config(user_config_path: Optional[str] = None) -> Dict[str, Any]:
    """加载配置：默认配置 +（可选）用户配置深合并。

    user_config_path 不存在时静默忽略，仅用默认配置。
    """
    config = load_default_config()
    if user_config_path and os.path.isfile(user_config_path):
        with open(user_config_path, "r", encoding="utf-8") as f:
            user_config = json.load(f)
        config = _deep_merge(config, user_config)
    return config
