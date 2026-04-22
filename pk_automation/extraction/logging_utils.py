from __future__ import annotations

from typing import Callable, List, Optional

def log_line(
    logs: list[str], msg: str, logger: Optional[Callable[[str], None]] = None
) -> None:
    # Append to run log; echo to console or logger if set.
    logs.append(msg)
    if logger:
        logger(msg)
    else:
        print(msg)
