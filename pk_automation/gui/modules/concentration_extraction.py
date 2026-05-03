"""Concentration extraction tab."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QDragEnterEvent, QDragMoveEvent, QDropEvent
from PySide6.QtWidgets import (
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from pk_automation.config_manager import ConfigManager, is_unparseable_hint_suppressed
from pk_automation.gui.base_module_widget import BaseModuleWidget
from pk_automation.gui.widgets.file_drop_zone import FileDropZone
from pk_automation.gui.widgets.unparseable_hint_dialogs import UnparseableSampleHintDialog
from pk_automation.gui.workers import ExtractWorker

_BTN_REPORT_STYLE = """
QPushButton {
    background-color: #2196F3;
    color: white;
    font-weight: bold;
    padding: 8px 14px;
    border-radius: 4px;
    border: none;
}
QPushButton:hover:enabled { background-color: #1976D2; }
QPushButton:disabled { background-color: #90CAF9; color: #E3F2FD; }
"""
_BTN_WINNONLIN_STYLE = """
QPushButton {
    background-color: #4CAF50;
    color: white;
    font-weight: bold;
    padding: 8px 14px;
    border-radius: 4px;
    border: none;
}
QPushButton:hover:enabled { background-color: #43A047; }
QPushButton:disabled { background-color: #A5D6A7; color: #E8F5E9; }
"""


def guess_route_from_filename(path: str) -> Optional[str]:
    """Infer IV/PO/SC/ID/IP from file stem (e.g. study_IV_params.xlsx, foo_PO.xls)."""
    stem = Path(path).stem
    patterns = [
        re.compile(r"[_.\-\s](IV|PO|SC|ID|IP)(?=[_.\-\s]|$)", re.I),
        re.compile(r"^(IV|PO|SC|ID|IP)(?=[_.\-\s]|$)", re.I),
        re.compile(r"(?<=[_.\-\s])(IV|PO|SC|ID|IP)$", re.I),
        re.compile(r"^(IV|PO|SC|ID|IP)$", re.I),
    ]
    for pat in patterns:
        m = pat.search(stem)
        if m:
            return m.group(1).upper()
    m = re.search(r"(?<![A-Za-z0-9])(IV|PO|SC|ID|IP)(?![A-Za-z0-9])", stem, re.I)
    if m:
        return m.group(1).upper()
    return None


class WinnonlinParamsDropTable(QTableWidget):
    """WinNonlin file list with drag-and-drop of .xlsx / .xls."""

    def __init__(self, host: "ConcentrationExtractionWidget") -> None:
        super().__init__(0, 3, host)
        self._host = host
        self.setAcceptDrops(True)
        self.setHorizontalHeaderLabels(["途径", "参数文件路径", "操作"])
        self.horizontalHeader().setStretchLastSection(True)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            event.setDropAction(Qt.CopyAction)
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event: QDragMoveEvent) -> None:
        if event.mimeData().hasUrls():
            event.setDropAction(Qt.CopyAction)
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:
        paths: List[str] = []
        for u in event.mimeData().urls():
            p = u.toLocalFile()
            if p and p.lower().endswith((".xlsx", ".xls")):
                paths.append(p)
        if paths:
            self._host.import_winnonlin_parameter_paths(paths)
        event.acceptProposedAction()


_UNPARSEABLE_SUPPORT_DIALOG_SHOWN_THIS_SESSION = False


class ConcentrationExtractionWidget(BaseModuleWidget):
    """浓度提取页；解析失败时可引导打开专业版说明或配置。"""

    open_preferences_requested = Signal(bool)

    def __init__(self, config: Dict[str, Any], config_manager: ConfigManager, parent=None) -> None:
        super().__init__(config, parent)
        self._config_manager = config_manager
        self._worker: Optional[ExtractWorker] = None
        self._task_running = False

        layout = QVBoxLayout(self)

        self._zone_input = FileDropZone(
            "输入文件（质谱 Raw Data Excel，可选）",
            "拖入或选择 .xlsx / .xls；仅整理 WinNonlin 参数时可留空",
            (".xlsx", ".xls"),
            self._pick_input,
            parent=self,
        )
        self.input_edit = self._zone_input.path_edit
        layout.addWidget(self._zone_input)

        self._zone_output = FileDropZone(
            "输出文件（提取结果保存路径）",
            "拖入或选择输出 .xlsx 路径",
            (".xlsx", ".xls"),
            self._pick_output,
            parent=self,
        )
        self.output_edit = self._zone_output.path_edit
        layout.addWidget(self._zone_output)

        self._params_group = QGroupBox(
            "WinNonlin 参数文件（有 Raw Data 时用于「For Report」追加参数；"
            "仅参数模式：不选 Raw Data、只添加此处文件即可整理参数表）"
        )
        params_layout = QVBoxLayout(self._params_group)
        self.params_table = WinnonlinParamsDropTable(self)
        params_layout.addWidget(self.params_table)

        btn_row = QHBoxLayout()
        add_files_btn = QPushButton("添加参数文件")
        add_files_btn.clicked.connect(self._add_winnonlin_param_files)
        clear_btn = QPushButton("清空全部")
        clear_btn.clicked.connect(self._clear_winnonlin_params)
        btn_row.addWidget(add_files_btn)
        btn_row.addWidget(clear_btn)
        btn_row.addStretch(1)
        params_layout.addLayout(btn_row)
        layout.addWidget(self._params_group)

        extract_row = QHBoxLayout()
        extract_row.setSpacing(12)
        self.btn_extract_report = QPushButton("提取（For Report）")
        self.btn_extract_report.setToolTip(
            "生成宽表：时间点 × 动物，含 Mean / SD / CV%。\n"
            "若已添加 WinNonlin 参数文件，会将 PK 参数追加到各途径浓度表下方，便于写入报告。\n"
            "未选择 Raw Data、仅添加参数文件时：自动进入「仅参数」模式，输出与报告中参数区块相同版式的汇总表。"
        )
        self.btn_extract_report.setStyleSheet(_BTN_REPORT_STYLE)
        self.btn_extract_report.clicked.connect(lambda: self._start_extract("wide"))

        self.btn_extract_winnonlin = QPushButton("提取（For WinNonlin）")
        self.btn_extract_winnonlin.setToolTip(
            "生成长表：每行一个浓度观测，含动物、时间、途径、组织等，\n"
            "按给药途径分工作表写入同一 Excel；可直接作为 Phoenix WinNonlin 等软件的输入。\n"
            "此模式不读取 WinNonlin 参数文件，也不生成宽表。\n"
            "若未选择 Raw Data，请点击「提取（For Report）」进入仅参数模式。"
        )
        self.btn_extract_winnonlin.setStyleSheet(_BTN_WINNONLIN_STYLE)
        self.btn_extract_winnonlin.clicked.connect(lambda: self._start_extract("long"))

        extract_row.addWidget(self.btn_extract_report, 1)
        extract_row.addWidget(self.btn_extract_winnonlin, 1)
        layout.addLayout(extract_row)

        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        layout.addWidget(self.log_text, stretch=1)

    def _set_extract_buttons_enabled(self, enabled: bool) -> None:
        self.btn_extract_report.setEnabled(enabled)
        self.btn_extract_winnonlin.setEnabled(enabled)

    @staticmethod
    def _norm_path(p: str) -> str:
        try:
            return str(Path(p).resolve())
        except OSError:
            return str(Path(p))

    def _prompt_route_choice(self, basename: str) -> Optional[str]:
        presets = ["IV", "PO", "SC", "ID", "IP"]
        choice, ok = QInputDialog.getItem(
            self,
            "选择给药途径",
            f"无法从文件名识别途径（{basename}）。请选择或输入：",
            presets,
            0,
            True,
        )
        if not ok:
            return None
        s = str(choice).strip().upper()
        return s or None

    def _add_or_replace_param_row(self, route: str, path: str) -> str:
        """Returns 'added', 'replaced', or 'skipped'."""
        route = route.strip().upper()
        np = self._norm_path(path)
        for row in range(self.params_table.rowCount()):
            r_item = self.params_table.item(row, 0)
            p_item = self.params_table.item(row, 1)
            if not r_item or not p_item:
                continue
            if r_item.text().strip().upper() == route and self._norm_path(p_item.text()) == np:
                return "skipped"
        for row in range(self.params_table.rowCount()):
            r_item = self.params_table.item(row, 0)
            if r_item and r_item.text().strip().upper() == route:
                self.params_table.setItem(row, 1, QTableWidgetItem(np))
                return "replaced"
        row = self.params_table.rowCount()
        self.params_table.insertRow(row)
        self.params_table.setItem(row, 0, QTableWidgetItem(route))
        self.params_table.setItem(row, 1, QTableWidgetItem(np))
        del_btn = QPushButton("删除")
        del_btn.clicked.connect(self._remove_route_row_from_sender)
        self.params_table.setCellWidget(row, 2, del_btn)
        return "added"

    def import_winnonlin_parameter_paths(self, paths: List[str]) -> None:
        stats = {"added": 0, "replaced": 0, "skipped": 0}
        for raw in paths:
            p = raw.strip()
            if not p.lower().endswith((".xlsx", ".xls")):
                continue
            route = guess_route_from_filename(p)
            if not route:
                route = self._prompt_route_choice(Path(p).name)
                if not route:
                    continue
            status = self._add_or_replace_param_row(route, p)
            stats[status] += 1
        if any(stats.values()):
            self._append_log(
                "WinNonlin 参数文件："
                f"新增 {stats['added']}，替换 {stats['replaced']}，跳过重复 {stats['skipped']}。"
            )

    def _add_winnonlin_param_files(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "选择 WinNonlin 参数文件（可多选）",
            "",
            "Excel (*.xlsx *.xls);;所有文件 (*.*)",
        )
        if paths:
            self.import_winnonlin_parameter_paths(list(paths))

    def _clear_winnonlin_params(self) -> None:
        self.params_table.setRowCount(0)
        self._append_log("已清空全部 WinNonlin 参数文件。")

    def get_tab_title(self) -> str:
        return "浓度提取"

    def get_log_text(self) -> str:
        return self.log_text.toPlainText()

    def is_task_running(self) -> bool:
        return self._task_running

    def request_close(self) -> bool:
        if not self._task_running:
            return True
        ret = QMessageBox.question(
            self,
            "确认关闭",
            "当前有提取任务正在运行，确定要关闭吗？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if ret != QMessageBox.StandardButton.Yes:
            return False
        self._force_stop_worker()
        return True

    def shutdown(self) -> None:
        self._force_stop_worker()

    def _force_stop_worker(self) -> None:
        if self._worker is None:
            return
        if self._worker.isRunning():
            self._worker.requestInterruption()
            self._worker.terminate()
            self._worker.wait(5000)
        self._worker = None
        self._task_running = False
        self._set_extract_buttons_enabled(True)

    def _append_log(self, msg: str) -> None:
        self.log_text.append(msg)
        self.log_signal.emit(msg)

    def _pick_input(self) -> None:
        p, _ = QFileDialog.getOpenFileName(
            self,
            "选择输入文件",
            "",
            "Excel 文件 (*.xlsx *.xls);;所有文件 (*.*)",
        )
        if p:
            self.input_edit.setText(p)
            if not self.output_edit.text().strip():
                self.output_edit.setText(str(Path(p).with_name("PK_Data_Extracted.xlsx")))

    def _pick_output(self) -> None:
        p, _ = QFileDialog.getSaveFileName(
            self,
            "选择输出文件",
            self.output_edit.text().strip() or "PK_Data_Extracted.xlsx",
            "Excel 文件 (*.xlsx);;所有文件 (*.*)",
        )
        if p:
            if not p.lower().endswith(".xlsx"):
                p += ".xlsx"
            self.output_edit.setText(p)

    def _remove_route_row_from_sender(self) -> None:
        sender = self.sender()
        if sender is None:
            return
        for row in range(self.params_table.rowCount()):
            if self.params_table.cellWidget(row, 2) is sender:
                self.params_table.removeRow(row)
                return

    def _start_extract(self, output_format: str) -> None:
        if self._task_running:
            QMessageBox.warning(self, "提示", "任务正在进行中，请等待完成后再开始。")
            return
        inp = self.input_edit.text().strip()
        outp = self.output_edit.text().strip()

        params_by_route: Dict[str, str] = {}
        for row in range(self.params_table.rowCount()):
            route_item = self.params_table.item(row, 0)
            path_item = self.params_table.item(row, 1)
            route = route_item.text().strip().upper() if route_item else ""
            fpath = path_item.text().strip() if path_item else ""
            if route and fpath:
                params_by_route[route] = fpath

        params_only = (not inp) and bool(params_by_route)
        if not inp and not params_only:
            QMessageBox.warning(
                self,
                "提示",
                "请选择 Raw Data 输入文件，或在 WinNonlin 参数列表中至少添加一个参数文件"
                "（无 Raw Data 时将自动进入「仅参数提取」模式）。",
            )
            return

        if not outp:
            if params_only:
                first_p = Path(sorted(params_by_route.values())[0])
                outp = str(first_p.with_name("WinNonlin_Params_Report.xlsx"))
            else:
                outp = str(Path(inp).with_name("PK_Data_Extracted.xlsx"))
            self.output_edit.setText(outp)

        if params_only:
            mode_label = "仅 WinNonlin 参数汇总（无 Raw Data）"
        else:
            mode_label = "宽表（For Report）" if output_format == "wide" else "长表（For WinNonlin）"
        self._set_extract_buttons_enabled(False)
        self._task_running = True
        self.log_text.clear()
        self._append_log(f"======== 开始提取 | 输出格式: {output_format}（{mode_label}） ========")

        self._worker = ExtractWorker(
            inp=inp,
            outp=outp,
            config=self.config,
            params_by_route=params_by_route,
            output_format=output_format,
        )
        self._worker.log.connect(self._append_log)
        self._worker.done.connect(self._on_done)
        self._worker.fail.connect(self._on_fail)
        self._worker.finished.connect(self._on_worker_finished)
        self._worker.start()

    def _maybe_show_unparseable_friendly_hint(
        self,
        *,
        unparseable_count: int = 0,
        extract_failed: bool = False,
    ) -> None:
        global _UNPARSEABLE_SUPPORT_DIALOG_SHOWN_THIS_SESSION
        if not extract_failed and unparseable_count <= 0:
            return
        if is_unparseable_hint_suppressed(self.config) or _UNPARSEABLE_SUPPORT_DIALOG_SHOWN_THIS_SESSION:
            return
        _UNPARSEABLE_SUPPORT_DIALOG_SHOWN_THIS_SESSION = True
        dlg = UnparseableSampleHintDialog(
            self,
            self._config_manager,
            unparseable_count=unparseable_count,
            extract_failed=extract_failed,
        )
        dlg.open_settings_requested.connect(lambda: self.open_preferences_requested.emit(True))
        dlg.exec()
        self.config = self._config_manager.get_config()

    def _on_done(self, outp: str, unparseable_count: int = 0) -> None:
        self.output_edit.setText(outp)
        self._append_log(f"\n完成：{outp}")
        self._maybe_show_unparseable_friendly_hint(unparseable_count=unparseable_count, extract_failed=False)
        QMessageBox.information(self, "完成", f"提取完成。\n输出：{outp}")
        self.finished.emit(outp)

    def _on_fail(self, err: str) -> None:
        self._append_log(f"\n失败：\n{err}")
        self._maybe_show_unparseable_friendly_hint(extract_failed=True)
        QMessageBox.critical(self, "错误", "生成失败，请查看日志。")

    def _on_worker_finished(self) -> None:
        self._task_running = False
        self._set_extract_buttons_enabled(True)
        self._worker = None
