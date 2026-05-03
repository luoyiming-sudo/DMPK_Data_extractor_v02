"""QLineEdit that accepts dropped Excel paths."""

from __future__ import annotations

from PySide6.QtWidgets import QLineEdit


class DropLineEdit(QLineEdit):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setAcceptDrops(True)

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event) -> None:
        urls = event.mimeData().urls()
        if urls:
            f = urls[0].toLocalFile()
            if f.lower().endswith((".xlsx", ".xls")):
                self.setText(f)
