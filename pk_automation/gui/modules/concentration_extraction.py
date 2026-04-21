"""Concentration extraction tab."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Optional

from PyQt5.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QGroupBox,
    QInputDialog,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
)

from pk_automation.gui.base_module_widget import BaseModuleWidget
from pk_automation.gui.widgets.file_drop_zone import FileDropZone
from pk_automation.gui.workers import ExtractWorker


class ConcentrationExtractionWidget(BaseModuleWidget):
    def __init__(self, config: Dict[str, Any], parent=None) -> None:
        super().__init__(config, parent)
        self._worker: Optional[ExtractWorker] = None
        self._task_running = False

        layout = QVBoxLayout(self)

        self._zone_input = FileDropZone(
            "输入文件（质谱 Raw Data Excel）",
            "拖入或选择 .xlsx / .xls 输入文件",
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

        self._params_group = QGroupBox("WinNonlin 参数文件")
        params_layout = QVBoxLayout(self._params_group)
        self.params_table = QTableWidget(0, 3, self)
        self.params_table.setHorizontalHeaderLabels(["途径", "参数文件路径", "操作"])
        self.params_table.horizontalHeader().setStretchLastSection(True)
        params_layout.addWidget(self.params_table)
        add_route_btn = QPushButton("添加途径参数")
        add_route_btn.clicked.connect(self._add_route_param)
        params_layout.addWidget(add_route_btn)
        layout.addWidget(self._params_group)

        self.output_long_check = QCheckBox("输出长格式（适用于WinNonlin）")
        layout.addWidget(self.output_long_check)

        self.start_btn = QPushButton("开始提取")
        self.start_btn.clicked.connect(self._start_extract)
        layout.addWidget(self.start_btn)

        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        layout.addWidget(self.log_text, stretch=1)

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
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if ret != QMessageBox.Yes:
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
        self.start_btn.setEnabled(True)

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

    def _choose_winnonlin_file(self) -> Optional[str]:
        p, _ = QFileDialog.getOpenFileName(
            self,
            "WinNonlin 参数文件",
            "",
            "Excel (*.xlsx *.xls);;所有文件 (*.*)",
        )
        return p or None

    def _add_route_param(self) -> None:
        route, ok = QInputDialog.getText(self, "输入途径", "请输入给药途径（如 IV/PO/SC/ID）:")
        if not ok:
            return
        route = route.strip().upper()
        if not route:
            return
        selected = self._choose_winnonlin_file()
        if not selected:
            return
        row = self.params_table.rowCount()
        self.params_table.insertRow(row)
        self.params_table.setItem(row, 0, QTableWidgetItem(route))
        self.params_table.setItem(row, 1, QTableWidgetItem(selected))
        del_btn = QPushButton("删除")
        del_btn.clicked.connect(self._remove_route_row_from_sender)
        self.params_table.setCellWidget(row, 2, del_btn)

    def _remove_route_row_from_sender(self) -> None:
        sender = self.sender()
        if sender is None:
            return
        for row in range(self.params_table.rowCount()):
            if self.params_table.cellWidget(row, 2) is sender:
                self.params_table.removeRow(row)
                return

    def _start_extract(self) -> None:
        if self._task_running:
            QMessageBox.warning(self, "提示", "任务正在进行中，请等待完成后再开始。")
            return
        inp = self.input_edit.text().strip()
        outp = self.output_edit.text().strip()
        if not inp:
            QMessageBox.warning(self, "提示", "请先选择输入文件。")
            return
        if not outp:
            outp = str(Path(inp).with_name("PK_Data_Extracted.xlsx"))
            self.output_edit.setText(outp)
        self.start_btn.setEnabled(False)
        self._task_running = True
        self.log_text.clear()
        params_by_route: Dict[str, str] = {}
        for row in range(self.params_table.rowCount()):
            route_item = self.params_table.item(row, 0)
            path_item = self.params_table.item(row, 1)
            route = route_item.text().strip().upper() if route_item else ""
            fpath = path_item.text().strip() if path_item else ""
            if route and fpath:
                params_by_route[route] = fpath
        output_format = "long" if self.output_long_check.isChecked() else "wide"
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

    def _on_done(self, outp: str) -> None:
        self.output_edit.setText(outp)
        self._append_log(f"\n完成：{outp}")
        QMessageBox.information(self, "完成", f"提取完成。\n输出：{outp}")
        self.finished.emit(outp)

    def _on_fail(self, err: str) -> None:
        self._append_log(f"\n失败：\n{err}")
        QMessageBox.critical(self, "错误", "生成失败，请查看日志。")

    def _on_worker_finished(self) -> None:
        self._task_running = False
        self.start_btn.setEnabled(True)
        self._worker = None
