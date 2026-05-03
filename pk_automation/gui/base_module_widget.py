"""Base class for tabbed feature modules."""

from __future__ import annotations

from typing import Any, Dict, Optional

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QWidget


class BaseModuleWidget(QWidget):
    """Functional tab: optional hooks for close / log export."""

    log_signal = Signal(str)
    finished = Signal(str)

    def __init__(self, config: Dict[str, Any], parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.config = config

    def get_tab_title(self) -> str:
        raise NotImplementedError

    def on_activate(self) -> None:
        pass

    def is_task_running(self) -> bool:
        return False

    def request_close(self) -> bool:
        return True

    def shutdown(self) -> None:
        pass

    def get_log_text(self) -> str:
        return ""
