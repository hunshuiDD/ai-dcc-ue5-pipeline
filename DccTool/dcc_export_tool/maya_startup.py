# -*- coding: utf-8 -*-
"""Maya 启动入口：工具架按钮注册。

将本文件所在目录（dcc_export_tool 的父目录）加入 sys.path，然后通过
Maya 工具架按钮或脚本编辑器运行即可弹出导出工具窗口。

典型用法：
1. 在 Maya 脚本编辑器中执行 (Python)：
      exec(open(r"<路径>\\dcc_export_tool\\maya_startup.py").read())
2. 将该脚本拖入工具架即可创建一个按钮来启动工具。
3. 如需每次启动 Maya 自动加载，可在 userSetup.py 中：
      import maya.cmds as cmds
      exec(open(r"<路径>\\dcc_export_tool\\maya_startup.py").read())

生成工具架按钮：
  直接执行本脚本 —— 它会注册一个工具架按钮到当前工具架。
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
    """弹窗形式启动导出工具。"""
    _ensure_package_on_path()
    from dcc_export_tool.ui import maya_window
    maya_window.show_window()


def install_shelf_button(shelf_name="Custom"):
    """在 Maya 工具架上注册一个启动按钮。

    参数:
        shelf_name: 目标工具架名称，默认 "Custom"。如该工具架不存在则自动创建。
    """
    import maya.cmds as cmds
    import maya.mel as mel  # type: ignore

    _ensure_package_on_path()

    # 确认工具架存在
    all_shelves = cmds.layout("ShelfLayout", query=True, childArray=True) or []
    if shelf_name not in all_shelves:
        # 尝试用 Custom 或第一个可用工具架
        if "Custom" in all_shelves:
            shelf_name = "Custom"
        elif all_shelves:
            shelf_name = all_shelves[0]
        else:
            cmds.warning("未找到可用工具架，请手动创建后重试")
            return

    # 工具架按钮所执行的 Python 代码
    pkg_dir = os.path.dirname(os.path.abspath(__file__))
    parent = os.path.dirname(pkg_dir)
    # 写成完整的函数调用（避免 shell 转义问题）
    cmd = (
        "import sys; sys.path.insert(0, r'{}');".format(parent) +
        "from dcc_export_tool.ui import maya_window; maya_window.show_window()"
    )

    # 创建工具架按钮
    cmds.shelfButton(
        parent=shelf_name,
        annotation="DCC 导出辅助工具",
        label="DCC Export",
        image="out_uiExport.png",  # Maya 内置图标：导出
        imageOverlayLabel="DCC",
        command=cmd,
        sourceType="python",
    )
    print("[DCC Export] 工具架按钮已添加到 '{}' 工具架。".format(shelf_name))


if __name__ == "__main__":
    main()
    # 如需同时安装工具架按钮，取消下面注释：
    # install_shelf_button()
