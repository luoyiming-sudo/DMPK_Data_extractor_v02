"""Tabbed main window for PK extraction."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QLabel,
    QMainWindow,
    QMessageBox,
    QStatusBar,
    QTabWidget,
)

from pk_automation.gui.base_module_widget import BaseModuleWidget
from pk_automation.config_manager import ConfigManager
from pk_automation.gui.widgets.config_dialog import ConfigDialog
from pk_automation.release_metadata import (
    ABOUT_DIALOG_TEXT,
    CONTACT_EMAIL,
    FOOTER_PLAIN_TEXT,
    OUTPUT_FILE_FOOTER_LINE,
    SHOW_PROMOTIONAL_CONTENT,
)
from pk_automation.gui.modules.concentration_extraction import ConcentrationExtractionWidget
from pk_automation.gui.widgets.unparseable_hint_dialogs import ProfessionalVersionInfoDialog


class MainWindow(QMainWindow):
    def __init__(self, config_manager: ConfigManager) -> None:
        super().__init__()
        self._config_manager = config_manager
        self._config = self._config_manager.get_config()
        self.setWindowTitle(f"{self._config.get('tool_name')} v{self._config.get('version')}")
        self.resize(860, 720)

        file_menu = self.menuBar().addMenu("文件")
        new_act = QAction("新建浓度提取", self)
        new_act.setShortcut("Ctrl+N")
        new_act.setStatusTip("新建一个浓度提取标签页（快捷键 Ctrl+N）")
        new_act.triggered.connect(self._add_concentration_tab)
        file_menu.addAction(new_act)
        save_log_act = QAction("保存日志", self)
        save_log_act.setShortcut("Ctrl+S")
        save_log_act.setStatusTip("将当前标签页中的日志保存为文本文件（快捷键 Ctrl+S）")
        save_log_act.triggered.connect(self._save_current_tab_log)
        file_menu.addAction(save_log_act)
        quit_act = QAction("退出", self)
        quit_act.setShortcut("Ctrl+Q")
        quit_act.setStatusTip("退出本程序")
        quit_act.triggered.connect(self.close)
        file_menu.addAction(quit_act)

        help_menu = self.menuBar().addMenu("帮助")
        if SHOW_PROMOTIONAL_CONTENT:
            pro_act = QAction("了解专业版", self)
            pro_act.setStatusTip("查看专业版功能对比、价格与联系方式")
            pro_act.triggered.connect(self._show_professional_version)
            help_menu.addAction(pro_act)
        about_act = QAction("关于", self)
        about_act.setStatusTip("查看本工具说明与版本信息")
        about_act.triggered.connect(self._show_about)
        help_menu.addAction(about_act)

        cfg_menu = self.menuBar().addMenu("配置")
        cfg_act = QAction("配置管理", self)
        cfg_act.setStatusTip("打开图形化配置管理")
        cfg_act.triggered.connect(lambda: self._open_config_dialog())
        cfg_menu.addAction(cfg_act)

        self._tabs = QTabWidget()
        self._tabs.setTabsClosable(True)
        self._tabs.setMovable(True)
        self._tabs.setDocumentMode(True)
        self._tabs.tabCloseRequested.connect(self._on_tab_close_requested)
        self._tabs.currentChanged.connect(self._on_current_changed)
        self.setCentralWidget(self._tabs)

        self._setup_status_bar()
        self._add_concentration_tab()

    def _setup_status_bar(self) -> None:
        sb = QStatusBar(self)
        self.setStatusBar(sb)
        if CONTACT_EMAIL.strip():
            lab = QLabel()
            full = f"问题反馈 / 需求建议 → [{CONTACT_EMAIL}]"
            lab.setText(
                f'<a href="mailto:{CONTACT_EMAIL}"><font color="#0066cc">{full}</font></a>'
            )
            lab.setOpenExternalLinks(True)
            lab.setTextFormat(Qt.RichText)
            lab.setStyleSheet("font-size: 11px;")
            lab.setToolTip(FOOTER_PLAIN_TEXT or full)
            sb.addPermanentWidget(lab, 1)

    def _add_concentration_tab(self) -> None:
        self._config = self._config_manager.get_config()
        w = ConcentrationExtractionWidget(self._config, self._config_manager, self)
        w.log_signal.connect(self._on_module_log)
        w.finished.connect(self._on_module_finished)
        w.open_preferences_requested.connect(self._open_config_dialog_from_hint)
        idx = self._tabs.addTab(w, w.get_tab_title())
        self._tabs.setCurrentIndex(idx)

    def _on_current_changed(self, index: int) -> None:
        if index < 0:
            return
        w = self._tabs.widget(index)
        if isinstance(w, BaseModuleWidget):
            w.on_activate()

    def _on_tab_close_requested(self, index: int) -> None:
        w = self._tabs.widget(index)
        if isinstance(w, BaseModuleWidget):
            if not w.request_close():
                return
            w.shutdown()
        self._tabs.removeTab(index)

    def _on_module_log(self, msg: str) -> None:
        if len(msg) < 200:
            self.statusBar().showMessage(msg, 3000)

    def _on_module_finished(self, outp: str) -> None:
        self.statusBar().showMessage(f"任务已完成：{outp}", 8000)

    def _save_current_tab_log(self) -> None:
        w = self._tabs.currentWidget()
        if not isinstance(w, BaseModuleWidget):
            QMessageBox.information(self, "保存日志", "当前标签没有可保存的日志。")
            return
        text = w.get_log_text()
        if not text.strip():
            QMessageBox.information(self, "保存日志", "日志为空。")
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            "保存日志",
            "",
            "日志文件 (*.txt);;所有文件 (*.*)",
        )
        if path:
            body = text.rstrip("\n")
            out = body + "\n" + OUTPUT_FILE_FOOTER_LINE if body else OUTPUT_FILE_FOOTER_LINE
            Path(path).write_text(out, encoding="utf-8")
            self.statusBar().showMessage(f"日志已保存：{path}", 5000)

    def _show_professional_version(self) -> None:
        if SHOW_PROMOTIONAL_CONTENT:
            ProfessionalVersionInfoDialog(self).exec()

    def _show_about(self) -> None:
        QMessageBox.information(self, "关于", ABOUT_DIALOG_TEXT)

    def _open_config_dialog_from_hint(self, open_misc_tab: bool) -> None:
        self._open_config_dialog(open_misc_tab=bool(open_misc_tab))

    def _open_config_dialog(self, *, open_misc_tab: bool = False) -> None:
        dlg = ConfigDialog(self._config_manager, self, open_misc_tab=open_misc_tab)
        if dlg.exec():
            self._config = self._config_manager.get_config()
            self.setWindowTitle(f"{self._config.get('tool_name')} v{self._config.get('version')}")
            self._refresh_concentration_tab_configs()

    def _refresh_concentration_tab_configs(self) -> None:
        cfg = self._config_manager.get_config()
        for i in range(self._tabs.count()):
            w = self._tabs.widget(i)
            if isinstance(w, ConcentrationExtractionWidget):
                w.config = cfg

    def closeEvent(self, event) -> None:
        for i in range(self._tabs.count() - 1, -1, -1):
            w = self._tabs.widget(i)
            if isinstance(w, BaseModuleWidget):
                if w.is_task_running():
                    ret = QMessageBox.question(
                        self,
                        "退出",
                        "当前有提取任务正在运行，确定要退出程序吗？\n（将终止所有后台线程）",
                        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                        QMessageBox.StandardButton.No,
                    )
                    if ret != QMessageBox.StandardButton.Yes:
                        event.ignore()
                        return
                w.shutdown()
        event.accept()


def run_application() -> None:
    app = QApplication(sys.argv)
    cfg_manager = ConfigManager()
    win = MainWindow(cfg_manager)
    win.show()
    app.exec()


def run_gui() -> None:
    run_application()
