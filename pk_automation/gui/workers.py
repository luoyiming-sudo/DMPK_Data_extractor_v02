"""Background worker calling ``extractor.extract_pk_data``."""

from __future__ import annotations

import traceback
from typing import Any, Dict, Optional

from PyQt5.QtCore import QThread, pyqtSignal


class ExtractWorker(QThread):
    log = pyqtSignal(str)
    done = pyqtSignal(str)
    fail = pyqtSignal(str)
    analyte_progress = pyqtSignal(str, int, int)

    def __init__(
        self,
        inp: str,
        outp: str,
        config: Dict[str, Any],
        params_by_route: Optional[Dict[str, str]] = None,
        output_format: Optional[str] = None,
    ) -> None:
        super().__init__()
        self.inp = inp
        self.outp = outp
        self.config = config
        self.params_by_route = params_by_route or {}
        self.output_format = output_format

    def run(self) -> None:
        try:
            import extractor

            def _on_analyte(name: str, index: int, total: int) -> None:
                self.analyte_progress.emit(name, index, total)

            final_out = extractor.extract_pk_data(
                self.inp,
                self.outp,
                config=self.config,
                logger=lambda m: self.log.emit(m),
                params_by_route=self.params_by_route,
                output_format=self.output_format,
                on_analyte_start=_on_analyte,
            )
            if isinstance(final_out, list):
                self.done.emit("\n".join(final_out))
            else:
                self.done.emit(final_out)
        except Exception as exc:
            self.fail.emit(f"{exc}\n{traceback.format_exc()}")
