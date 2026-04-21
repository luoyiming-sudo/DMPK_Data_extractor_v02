"""Background worker calling ``extractor.extract_pk_data``."""

from __future__ import annotations

import traceback
from typing import Any, Dict, Optional

from PyQt5.QtCore import QThread, pyqtSignal


class ExtractWorker(QThread):
    log = pyqtSignal(str)
    done = pyqtSignal(str)
    fail = pyqtSignal(str)

    def __init__(
        self,
        inp: str,
        outp: str,
        config: Dict[str, Any],
        winnonlin_iv_path: Optional[str] = None,
        winnonlin_po_path: Optional[str] = None,
    ) -> None:
        super().__init__()
        self.inp = inp
        self.outp = outp
        self.config = config
        self.winnonlin_iv_path = winnonlin_iv_path
        self.winnonlin_po_path = winnonlin_po_path

    def run(self) -> None:
        try:
            import extractor

            final_out = extractor.extract_pk_data(
                self.inp,
                self.outp,
                config=self.config,
                logger=lambda m: self.log.emit(m),
                winnonlin_iv_path=self.winnonlin_iv_path,
                winnonlin_po_path=self.winnonlin_po_path,
            )
            self.done.emit(final_out)
        except Exception as exc:
            self.fail.emit(f"{exc}\n{traceback.format_exc()}")
