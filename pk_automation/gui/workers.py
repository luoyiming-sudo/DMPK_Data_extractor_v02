"""Background worker calling ``pk_automation.extraction.extract_pk_data``."""

from __future__ import annotations

import traceback
from pathlib import Path
from typing import Any, Dict, Optional

from PySide6.QtCore import QThread, Signal


class ExtractWorker(QThread):
    log = Signal(str)
    done = Signal(str, int)
    fail = Signal(str)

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
            from pk_automation.extraction import extract_pk_data
            from pk_automation.extraction.filenames import first_nonempty_line_from_path_field

            outp = str(self.outp or "").strip()
            line0 = first_nonempty_line_from_path_field(outp)
            if line0:
                Path(line0).expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)

            final_out, unparseable_n = extract_pk_data(
                self.inp,
                self.outp,
                config=self.config,
                logger=lambda m: self.log.emit(m),
                params_by_route=self.params_by_route,
                output_format=self.output_format,
            )
            self.done.emit(final_out, int(unparseable_n))
        except Exception as exc:
            self.fail.emit(f"{exc}\n{traceback.format_exc()}")
