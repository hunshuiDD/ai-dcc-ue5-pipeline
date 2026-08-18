# -*- coding: utf-8 -*-
"""命名规则校验。

提供纯函数，对给定名称按配置规则返回违规项（不直接产出 CheckResult，
由 checks.py 决定级别并包装），便于独立单测。
"""

from __future__ import annotations

import re
from typing import Dict, List, Tuple


def find_illegal_chars(name: str, illegal_chars: str) -> List[str]:
    """返回名称中出现的非法字符列表（去重保序）。"""
    found = []
    for ch in name:
        if ch in illegal_chars and ch not in found:
            found.append(ch)
    return found


def match_regex(name: str, pattern: str) -> bool:
    """名称是否匹配给定正则；pattern 为空视为通过。"""
    if not pattern:
        return True
    return re.match(pattern, name) is not None


def has_expected_prefix(name: str, prefix: str) -> bool:
    """名称是否以期望前缀开头；prefix 为空视为通过。"""
    if not prefix:
        return True
    return name.startswith(prefix)


def find_duplicates(names: List[str]) -> List[str]:
    """返回重复出现的名称列表（每个重复名只返回一次）。"""
    seen: Dict[str, int] = {}
    for n in names:
        seen[n] = seen.get(n, 0) + 1
    return [n for n, c in seen.items() if c > 1]
