"""Concentration extraction tab."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Optional

from PyQt5.QtWidgets import (
    QFileDialog,
    QMessageBox,
    QPushButton,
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

        self._zone_wn_iv = FileDropZone(
            "WinNonlin IV 参数表（可选）",
            "拖入含 Final Parameters 的 IV 参数表",
            (".xlsx", ".xls"),
            self._pick_winnonlin_iv,
            parent=self,
        )
        self.winnonlin_iv_edit = self._zone_wn_iv.path_edit
        layout.addWidget(self._zone_wn_iv)

        self._zone_wn_po = FileDropZone(
            "WinNonlin PO 参数表（可选）",
            "拖入含 Final Parameters 的 PO 参数表",
            (".xlsx", ".xls"),
            self._pick_winnonlin_po,
            parent=self,
        )
        self.winnonlin_po_edit = self._zone_wn_po.path_edit
        layout.addWidget(self._zone_wn_po)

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

    def _pick_winnonlin_iv(self) -> None:
        p, _ = QFileDialog.getOpenFileName(
            self,
            "WinNonlin IV 参数文件",
            "",
            "Excel (*.xlsx *.xls);;所有文件 (*.*)",
        )
        if p:
            self.winnonlin_iv_edit.setText(p)

    def _pick_winnonlin_po(self) -> None:
        p, _ = QFileDialog.getOpenFileName(
            self,
            "WinNonlin PO 参数文件",
            "",
            "Excel (*.xlsx *.xls);;所有文件 (*.*)",
        )
        if p:
            self.winnonlin_po_edit.setText(p)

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
        iv_wn = self.winnonlin_iv_edit.text().strip() or None
        po_wn = self.winnonlin_po_edit.text().strip() or None
        self._worker = ExtractWorker(inp, outp, self.config, iv_wn, po_wn)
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
