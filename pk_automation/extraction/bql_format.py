"""BQL handling and long-format output for WinNonlin-style workflows."""

from __future__ import annotations

from typing import Any, Optional

import pandas as pd


def apply_bql_policy(conc_value: Any, is_bql: bool, lloq_value: Optional[float], mode: str) -> Any:
    if not is_bql:
        return conc_value
    if mode == "half_lloq" and lloq_value is not None:
        return float(lloq_value) / 2.0
    if mode == "zero":
        return 0.0
    return "BQL"


def build_long_format_df(df: pd.DataFrame, bql_mode: str, lloq_value: Optional[float]) -> pd.DataFrame:
    out = df.copy()
    out["BQL Flag"] = out["FinalConc"].astype(str).str.upper().eq("BQL")
    out["Concentration"] = [
        apply_bql_policy(v, bool(flag), lloq_value, bql_mode)
        for v, flag in zip(out["FinalConc"], out["BQL Flag"])
    ]
    cols: Dict[str, Any] = {
        "Animal ID": out["AnimalID"],
        "Time": out["Time_h"],
        "Concentration": out["Concentration"],
        "Route": out["Route"],
        "Tissue": out["Tissue"],
        "BQL Flag": out["BQL Flag"],
    }
    if "DilutionFactor" in out.columns:
        cols["Dilution Factor (import)"] = out["DilutionFactor"]
    if "_retest_remark" in out.columns:
        cols["Remark"] = out["_retest_remark"].fillna("").astype(str)
    long_df = pd.DataFrame(cols)
    return long_df.sort_values(["Tissue", "Route", "Time", "Animal ID"], kind="mergesort").reset_index(drop=True)
