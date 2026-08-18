# -*- coding: utf-8 -*-
"""core 层数据结构：检查结果、导出项、导出报告。

这些结构均为宿主无关的纯 Python 对象，便于离线单测与日志序列化。
"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Optional


# 检查结果级别
LEVEL_ERROR = "error"      # 阻断导出
LEVEL_WARNING = "warning"  # 仅提示
LEVEL_OFF = "off"          # 关闭该检查


@dataclass
class CheckResult:
    """单条检查结果。"""
    level: str                 # error / warning
    code: str                  # 机器可读的检查项编码，如 'naming.prefix'
    message: str               # 人类可读说明（中文）
    object_name: Optional[str] = None  # 关联对象名（如有）

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ExportItem:
    """单个格式的导出结果记录。"""
    fmt: str                   # 格式：fbx/obj/gltf/usd
    filepath: str              # 输出文件路径
    success: bool              # 是否导出成功
    error: Optional[str] = None  # 失败原因

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ExportReport:
    """一次完整导出流程的汇总报告，同时用于日志输出。"""
    host: str = ""
    host_version: str = ""
    user: str = ""
    scene_file: Optional[str] = None
    asset_name: str = ""
    timestamp: str = ""                       # 由 pipeline 写入（ISO 格式）
    exported_object_names: List[str] = field(default_factory=list)
    check_results: List[CheckResult] = field(default_factory=list)
    export_items: List[ExportItem] = field(default_factory=list)
    blocked: bool = False                      # 是否因 error 被阻断
    success: bool = False                      # 整体是否成功
    metadata_path: Optional[str] = None
    validation_report_path: Optional[str] = None
    validation_report_csv_path: Optional[str] = None

    # ---- 便捷属性 ----
    @property
    def errors(self) -> List[CheckResult]:
        return [c for c in self.check_results if c.level == LEVEL_ERROR]

    @property
    def warnings(self) -> List[CheckResult]:
        return [c for c in self.check_results if c.level == LEVEL_WARNING]

    def to_dict(self) -> Dict[str, Any]:
        """转为可 JSON 序列化的字典。"""
        return {
            "host": self.host,
            "host_version": self.host_version,
            "user": self.user,
            "scene_file": self.scene_file,
            "asset_name": self.asset_name,
            "timestamp": self.timestamp,
            "exported_object_names": list(self.exported_object_names),
            "check_results": [c.to_dict() for c in self.check_results],
            "export_items": [e.to_dict() for e in self.export_items],
            "blocked": self.blocked,
            "success": self.success,
            "metadata_path": self.metadata_path,
            "validation_report_path": self.validation_report_path,
            "validation_report_csv_path": self.validation_report_csv_path,
        }
