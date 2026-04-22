from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from .winnonlin_params import _append_winnonlin_rows_to_table


def _build_route_table(route_df: pd.DataFrame) -> pd.DataFrame:
    need = [c for c in ("Time_h", "AnimalID", "FinalConc") if c in route_df.columns]
    if not need or len(need) < 3:
        return pd.DataFrame()
    work = route_df[need].dropna(subset=["Time_h", "AnimalID"]).copy()
    work = work.sort_values("Time_h", kind="mergesort").drop_duplicates(
        subset=["Time_h", "AnimalID"],
        keep="last",
    )
    if work.empty:
        return pd.DataFrame()
    try:
        pivot = work.pivot(index="Time_h", columns="AnimalID", values="FinalConc")
    except ValueError:
        pivot = work.pivot_table(
            index="Time_h", columns="AnimalID", values="FinalConc", aggfunc="first"
        )
    pivot = pivot.sort_index()



    num = pivot.apply(pd.to_numeric, errors="coerce")



    pivot["Mean"] = num.mean(axis=1, skipna=True)



    pivot["SD"] = num.std(axis=1, skipna=True, ddof=1)



    pivot["CV%"] = np.where(pivot["Mean"] > 0, pivot["SD"] / pivot["Mean"] * 100.0, np.nan)



    out = pivot.reset_index().rename(columns={"Time_h": "Time (h)"})



    out["Time (h)"] = out["Time (h)"].round(3)



    return out


def _safe_sheet_name(name: str, used: set[str]) -> str:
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


def _iter_excel_blocks_by_tissue_and_route(
    df: pd.DataFrame,
) -> List[Tuple[str, str, pd.DataFrame]]:
    """
    One sheet per route when a single distinct tissue; else one per (tissue, route).
    Yields (sheet_name_base, route_for_wn, subset_df).
    """
    out: List[Tuple[str, str, pd.DataFrame]] = []
    if df.empty or "Tissue" not in df.columns or "Route" not in df.columns:
        return out
    n_tiss = int(df["Tissue"].astype(str).str.strip().str.lower().nunique())
    if n_tiss <= 1:
        for route in sorted(df["Route"].dropna().unique(), key=lambda x: str(x).lower()):
            sub = df[df["Route"] == route].copy()
            if not sub.empty:
                r = str(route).strip()
                out.append((r.upper() if r else "ROUTE", r, sub))
    else:
        pairs = df[["Tissue", "Route"]].drop_duplicates().values.tolist()
        pairs.sort(key=lambda p: (str(p[0]).lower(), str(p[1]).lower()))
        for tissue, route in pairs:
            t_label = re.sub(r"\s+", "_", str(tissue).strip().lower() or "tissue")
            r = str(route).strip() or "ROUTE"
            r_up = r.upper()
            sub = df[(df["Tissue"] == tissue) & (df["Route"] == route)].copy()
            if not sub.empty:
                out.append((f"{t_label}_{r_up}", str(route), sub))
    return out


def _write_route_block(
    writer: pd.ExcelWriter,
    sheet_name: str,
    start_row: int,
    route: str,
    route_df: pd.DataFrame,
    params_path: Optional[str],
    logs: List[str],
    logger,
    config: Dict[str, Any],
) -> int:
    pd.DataFrame([{"Route": f"Route: {route}"}]).to_excel(
        writer, sheet_name=sheet_name, index=False, header=False, startrow=start_row
    )
    table = _build_route_table(route_df)
    table = _append_winnonlin_rows_to_table(
        table=table,
        route=route,
        winnonlin_path=params_path,
        logs=logs,
        logger=logger,
        config=config,
    )
    table.to_excel(writer, sheet_name=sheet_name, index=False, startrow=start_row + 1)
    return start_row + len(table) + 4


def _apply_bql_policy(conc_value: Any, is_bql: bool, lloq_value: Optional[float], mode: str) -> Any:
    if not is_bql:
        return conc_value
    if mode == "half_lloq" and lloq_value is not None:
        return float(lloq_value) / 2.0
    if mode == "zero":
        return 0.0
    return "<LLOQ"


def _build_long_format_df(df: pd.DataFrame, bql_mode: str, lloq_value: Optional[float]) -> pd.DataFrame:
    out = df.copy()
    out["BQL Flag"] = out["FinalConc"].astype(str).str.upper().eq("BQL")
    out["Concentration"] = [
        _apply_bql_policy(v, bool(flag), lloq_value, bql_mode)
        for v, flag in zip(out["FinalConc"], out["BQL Flag"])
    ]
    long_df = pd.DataFrame(
        {
            "Animal ID": out["AnimalID"],
            "Time": out["Time_h"],
            "Concentration": out["Concentration"],
            "Route": out["Route"],
            "Tissue": out["Tissue"],
            "BQL Flag": out["BQL Flag"],
        }
    )
    return long_df.sort_values(["Tissue", "Route", "Time", "Animal ID"], kind="mergesort").reset_index(drop=True)
