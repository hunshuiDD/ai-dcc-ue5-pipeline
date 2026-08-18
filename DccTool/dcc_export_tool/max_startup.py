# -*- coding: utf-8 -*-
"""3ds Max 启动/运行入口。

在 3ds Max 中通过「脚本 > 运行脚本」选择本文件，或在 MAXScript 监听器中执行：
    python.ExecuteFile @"<路径>\\dcc_export_tool\\max_startup.py"
即可弹出导出工具对话框。

本文件负责把包的父目录加入 sys.path，再以包方式导入 ui，保证相对导入可用。
"""

import os
import sys


def _ensure_package_on_path():
    """把 dcc_export_tool 的父目录加入 sys.path，使其可作为包导入。"""
    pkg_dir = os.path.dirname(os.path.abspath(__file__))      # .../dcc_export_tool
    parent = os.path.dirname(pkg_dir)                          # 父目录
    if parent not in sys.path:
        sys.path.insert(0, parent)


def main():
    _ensure_package_on_path()
    # 以包方式导入，确保 ui/max_dialog 的相对导入（..core / ..adapters）正常
    from dcc_export_tool.ui import max_dialog
    max_dialog.show_dialog()


if __name__ == "__main__":
    main()
