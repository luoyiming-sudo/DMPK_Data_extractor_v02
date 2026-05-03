"""Labeled file path row with a large drop target and optional browse button."""

from __future__ import annotations

from typing import Callable, Iterable, Tuple

from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
)

_STYLE_FRAME_NORMAL = (
    "QFrame#fileDropZone { border: 1px solid #c0c0c0; border-radius: 8px; background-color: #fafafa; }"
)
_STYLE_FRAME_HIGHLIGHT = (
    "QFrame#fileDropZone { border: 2px solid #3399ff; border-radius: 8px; background-color: #e6f2ff; }"
)
_STYLE_LINE = (
    "QLineEdit { border: 1px solid #d0d0d0; border-radius: 4px; padding: 8px 10px; "
    "background-color: #ffffff; font-size: 11pt; }"
)


def _normalize_extensions(exts: Iterable[str]) -> Tuple[str, ...]:
    out: list[str] = []
    for e in exts:
        e = str(e).lower().strip()
        if not e.startswith("."):
            e = "." + e
        out.append(e)
    return tuple(out)


class ZonePathLineEdit(QLineEdit):
    """Line edit that accepts drops and toggles parent frame highlight."""

    def __init__(self, parent_frame: "FileDropZone", extensions: Tuple[str, ...]) -> None:
        super().__init__(parent_frame)
        self._frame = parent_frame
        self._extensions = _normalize_extensions(extensions)
        self.setAcceptDrops(True)
        self.setMinimumHeight(52)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.setStyleSheet(_STYLE_LINE)

    def _mime_ok(self, mime) -> bool:
        if not mime.hasUrls():
            return False
        urls = mime.urls()
        if not urls:
            return False
        f = urls[0].toLocalFile()
        low = f.lower()
        return any(low.endswith(ext) for ext in self._extensions)

    def dragEnterEvent(self, event) -> None:
        if self._mime_ok(event.mimeData()):
            self._frame.set_drop_highlight(True)
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event) -> None:
        if self._mime_ok(event.mimeData()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragLeaveEvent(self, event) -> None:
        geo = self._frame.geometry()
        top_left = self._frame.mapToGlobal(QPoint(0, 0))
        bottom_right = self._frame.mapToGlobal(QPoint(geo.width(), geo.height()))
        outer = QRect(top_left, bottom_right).normalized()
        if not outer.contains(QCursor.pos()):
            self._frame.set_drop_highlight(False)
        super().dragLeaveEvent(event)

    def dropEvent(self, event) -> None:
        self._frame.set_drop_highlight(False)
        urls = event.mimeData().urls()
        if urls:
            f = urls[0].toLocalFile()
            low = f.lower()
            if any(low.endswith(ext) for ext in self._extensions):
                self.setText(f)
                event.acceptProposedAction()
                return
        event.ignore()


class FileDropZone(QFrame):
    """
    Vertical block: title, path line (drop target), small browse button.
    Minimum total height 100px; expands horizontally with parent.
    """

    def __init__(
        self,
        title: str,
        placeholder: str,
        extensions: Iterable[str],
        on_browse: Callable[[], None],
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("fileDropZone")
        self.setMinimumHeight(100)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        self.setAcceptDrops(False)
        self._extensions = _normalize_extensions(extensions)
        self._drop_highlight = False
        self._apply_frame_style()

        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 10, 12, 10)
        outer.setSpacing(8)

        self._title = QLabel(title)
        tf = self._title.font()
        tf.setBold(True)
        self._title.setFont(tf)
        outer.addWidget(self._title)

        self.path_edit = ZonePathLineEdit(self, self._extensions)
        self.path_edit.setPlaceholderText(placeholder)
        outer.addWidget(self.path_edit)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        self._browse_btn = QPushButton("选择文件")
        self._browse_btn.setMaximumWidth(110)
        self._browse_btn.setCursor(Qt.PointingHandCursor)
        self._browse_btn.clicked.connect(on_browse)
        btn_row.addWidget(self._browse_btn)
        outer.addLayout(btn_row)

    def _apply_frame_style(self) -> None:
        self.setStyleSheet(
            _STYLE_FRAME_HIGHLIGHT if self._drop_highlight else _STYLE_FRAME_NORMAL
        )

    def set_drop_highlight(self, on: bool) -> None:
        if self._drop_highlight == on:
            return
        self._drop_highlight = on
        self._apply_frame_style()
