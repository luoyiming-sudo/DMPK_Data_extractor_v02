"""Shared log list + optional callback / print for extraction pipeline."""

from __future__ import annotations

from typing import Any, Callable, List, Optional

LogFn = Optional[Callable[[str], Any]]


def log_line(logs: List[str], msg: str, logger: LogFn = None) -> None:
    logs.append(msg)
    if logger:
        logger(msg)
    else:
        print(msg)
