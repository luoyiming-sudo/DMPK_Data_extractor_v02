"""Per-route wide tables (time × animal) written into tissue sheets."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Set

import numpy as np
import pandas as pd

from pk_automation.extraction.logging_utils import LogFn
from pk_automation.extraction.winnonlin import append_winnonlin_rows_to_table


def build_route_table(route_df: pd.DataFrame) -> pd.DataFrame:
    pivot = route_df.pivot_table(index="Time_h", columns="AnimalID", values="FinalConc", aggfunc="first").sort_index()
    num = pivot.apply(pd.to_numeric, errors="coerce")
    pivot["Mean"] = num.mean(axis=1, skipna=True)
    pivot["SD"] = num.std(axis=1, skipna=True, ddof=1)
    pivot["CV%"] = np.where(pivot["Mean"] > 0, pivot["SD"] / pivot["Mean"] * 100.0, np.nan)
    out = pivot.reset_index().rename(columns={"Time_h": "Time (h)"})
    out["Time (h)"] = out["Time (h)"].round(3)
    return out


def safe_sheet_name(name: str, used: Set[str]) -> str:
    cleaned = re.sub(r"[:\\/*?\[\]]", "_", str(name).strip() or "Sheet")
    cleaned = cleaned[:31] or "Sheet"
    base = cleaned
    idx = 1
    while cleaned in used:
        suffix = f"_{idx}"
        trimmed = base[: max(1, 31 - len(suffix))]
        cleaned = f"{trimmed}{suffix}"
        idx += 1
    used.add(cleaned)
    return cleaned


def write_route_block(
    writer: pd.ExcelWriter,
    sheet_name: str,
    start_row: int,
    route: str,
    route_df: pd.DataFrame,
    params_path: Optional[str],
    logs: List[str],
    logger: LogFn,
    config: Dict[str, Any],
) -> int:
    pd.DataFrame([{"Route": f"Route: {route}"}]).to_excel(
        writer, sheet_name=sheet_name, index=False, header=False, startrow=start_row
    )
    table = build_route_table(route_df)
    table = append_winnonlin_rows_to_table(
        table=table,
        route=route,
        winnonlin_path=params_path,
        logs=logs,
        logger=logger,
        config=config,
    )
    table.to_excel(writer, sheet_name=sheet_name, index=False, startrow=start_row + 1)
    return start_row + len(table) + 4