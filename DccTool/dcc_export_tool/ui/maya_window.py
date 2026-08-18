# -*- coding: utf-8 -*-
"""Maya 端 UI：PySide2 窗口（导出与检查）。

Maya 2022+ 内置 PySide2，本模块仅在 Maya 中由 maya_startup / 工具架调用。
所有业务逻辑全部委托 core.pipeline，与 Max/Blender 端行为一致。
"""

from __future__ import annotations

from PySide2 import QtWidgets, QtCore  # type: ignore

from ..core import load_config, pipeline
from ..adapters import create_adapter
from ..adapters.base import FORMAT_FBX, FORMAT_OBJ, FORMAT_USD


def _maya_main_window():
    """获取 Maya 主窗口 QWidget，作为对话框父窗口。"""
    try:
        # Maya 2022+ 标准方式
        from shiboken2 import wrapInstance  # type: ignore
        import maya.OpenMayaUI as omui  # type: ignore
        ptr = omui.MQtUtil.mainWindow()
        if ptr:
            return wrapInstance(int(ptr), QtWidgets.QWidget)
    except Exception:
        pass
    return None


class MayaExportWindow(QtWidgets.QDialog):

    def __init__(self, parent=None):
        super(MayaExportWindow, self).__init__(parent or _maya_main_window())
        self.setWindowTitle("DCC 导出辅助工具")
        self.setMinimumWidth(460)
        # 保持窗口在最前但不强制模态
        self.setWindowFlags(self.windowFlags() | QtCore.Qt.Window)
        self._build_ui()

    def _build_ui(self):
        layout = QtWidgets.QVBoxLayout(self)

        form = QtWidgets.QFormLayout()
        self.asset_edit = QtWidgets.QLineEdit("Character")
        form.addRow("资源名", self.asset_edit)

        # 输出根目录 + 浏览
        out_row = QtWidgets.QHBoxLayout()
        self.out_edit = QtWidgets.QLineEdit("")
        out_btn = QtWidgets.QPushButton("浏览…")
        out_btn.clicked.connect(self._pick_output)
        out_row.addWidget(self.out_edit)
        out_row.addWidget(out_btn)
        form.addRow("输出根目录", out_row)

        # 工程配置文件 + 浏览
        cfg_row = QtWidgets.QHBoxLayout()
        self.cfg_edit = QtWidgets.QLineEdit("")
        cfg_btn = QtWidgets.QPushButton("浏览…")
        cfg_btn.clicked.connect(self._pick_config)
        cfg_row.addWidget(self.cfg_edit)
        cfg_row.addWidget(cfg_btn)
        form.addRow("工程配置(可选)", cfg_row)
        layout.addLayout(form)

        # 导出格式（复选框）
        fmt_box = QtWidgets.QGroupBox("导出格式")
        fmt_layout = QtWidgets.QHBoxLayout(fmt_box)
        self.cb_fbx = QtWidgets.QCheckBox("FBX"); self.cb_fbx.setChecked(True)
        self.cb_obj = QtWidgets.QCheckBox("OBJ")
        self.cb_usd = QtWidgets.QCheckBox("USD")
        for cb in (self.cb_fbx, self.cb_obj, self.cb_usd):
            fmt_layout.addWidget(cb)
        layout.addWidget(fmt_box)

        # 按钮
        btn_row = QtWidgets.QHBoxLayout()
        self.check_btn = QtWidgets.QPushButton("检查")
        self.export_btn = QtWidgets.QPushButton("一键导出")
        self.check_btn.clicked.connect(self._on_check)
        self.export_btn.clicked.connect(self._on_export)
        btn_row.addWidget(self.check_btn)
        btn_row.addWidget(self.export_btn)
        layout.addLayout(btn_row)

        # 结果区
        layout.addWidget(QtWidgets.QLabel("结果:"))
        self.result_view = QtWidgets.QPlainTextEdit()
        self.result_view.setReadOnly(True)
        self.result_view.setMinimumHeight(180)
        layout.addWidget(self.result_view)

        # 启动时根据宿主能力灰显不支持格式
        self._apply_capabilities()

    # ---- 交互 ----
    def _pick_output(self):
        d = QtWidgets.QFileDialog.getExistingDirectory(self, "选择输出根目录")
        if d:
            self.out_edit.setText(d)

    def _pick_config(self):
        f, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "选择工程配置", "", "JSON (*.json)")
        if f:
            self.cfg_edit.setText(f)

    def _apply_capabilities(self):
        try:
            caps = create_adapter().capabilities()
        except Exception:
            return
        self.cb_usd.setEnabled(FORMAT_USD in caps)
        if FORMAT_USD not in caps:
            self.cb_usd.setToolTip("未检测到 mayaUSDExport 插件（需加载后重启窗口）")

    def _build_config(self):
        cfg_path = self.cfg_edit.text().strip() or None
        config = load_config(cfg_path)
        out = self.out_edit.text().strip()
        if out:
            config.setdefault("output", {})["root"] = out
        return config

    def _selected_formats(self):
        fmts = []
        if self.cb_fbx.isChecked():
            fmts.append(FORMAT_FBX)
        if self.cb_obj.isChecked():
            fmts.append(FORMAT_OBJ)
        if self.cb_usd.isChecked():
            fmts.append(FORMAT_USD)
        return fmts

    def _render(self, report):
        lines = ["错误 {} / 警告 {}".format(
            len(report.errors), len(report.warnings))]
        for c in report.errors:
            lines.append("✖ [{}] {}".format(c.code, c.message))
        for c in report.warnings:
            lines.append("△ [{}] {}".format(c.code, c.message))
        for item in report.export_items:
            tag = "✔" if item.success else "✖"
            extra = "" if item.success else " ({})".format(item.error)
            lines.append("{} [{}] {}{}".format(
                tag, item.fmt.upper(), item.filepath, extra))
        self.result_view.setPlainText("\n".join(lines))

    def _on_check(self):
        adapter = create_adapter()
        config = self._build_config()
        report = pipeline.run_checks_only(
            adapter, config, self.asset_edit.text().strip())
        self._render(report)

    def _on_export(self):
        fmts = self._selected_formats()
        if not fmts:
            QtWidgets.QMessageBox.warning(self, "提示", "请至少勾选一种导出格式")
            return
        adapter = create_adapter()
        config = self._build_config()
        report = pipeline.run_export(
            adapter, config, self.asset_edit.text().strip(), fmts)
        self._render(report)
        if report.blocked:
            QtWidgets.QMessageBox.critical(
                self, "已阻断", "存在错误，导出被阻断（详见结果与日志）")
        elif report.success:
            QtWidgets.QMessageBox.information(self, "完成", "导出完成")
        else:
            QtWidgets.QMessageBox.warning(self, "部分失败", "导出部分失败，详见日志")


# 保持窗口引用，避免被 Qt 垃圾回收
_window_instance = None


def show_window():
    """显示 Maya 导出工具窗口（供工具架/菜单调用）。"""
    global _window_instance
    # 先关闭旧窗口（如存在）避免重复
    if _window_instance is not None:
        try:
            _window_instance.close()
            _window_instance.deleteLater()
        except Exception:
            pass
    _window_instance = MayaExportWindow()
    _window_instance.show()
    return _window_instance
