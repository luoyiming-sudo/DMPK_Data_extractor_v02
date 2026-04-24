"""De-duplication helpers: retest concentration match remarks (manual review)."""

from __future__ import annotations

from typing import Any, Dict

import numpy as np
import pandas as pd


def attach_retest_equal_conc_remarks(
    df: pd.DataFrame,
    sample_name_col: str,
    rtol: float,
    atol: float,
) -> None:
    """
    For duplicate (Tissue, Route, Time_h, AnimalID) rows, if a lower-priority row has the same
    numeric Calculated Concentration as the row that will be kept, set a non-empty remark on
    the kept row (software does not decide jump-point validity).
    """
    if "_calc_conc_num" not in df.columns:
        return

    gcols = ["Tissue", "Route", "Time_h", "AnimalID"]
    # 与 pipeline 去重一致：RepeatTier 高优先，同 tier 取 _row（原始行序）最大
    sort_cols = ["RepeatTier", "_row"]

    for _, g in df.groupby(gcols, sort=False):
        if len(g) < 2:
            continue
        g_sorted = g.sort_values(sort_cols, na_position="first", kind="mergesort")
        kept_idx = g_sorted.index[-1]
        kept = g_sorted.iloc[-1]
        k_num = kept["_calc_conc_num"]
        snippets = []
        for _, row in g_sorted.iloc[:-1].iterrows():
            r_num = row["_calc_conc_num"]
            if pd.notna(k_num) and pd.notna(r_num) and np.isfinite(k_num) and np.isfinite(r_num):
                if np.isclose(float(k_num), float(r_num), rtol=rtol, atol=atol):
                    snippets.append(f"对照样品「{row[sample_name_col]}」（浓度 {float(k_num):.6g}）")
        if snippets:
            df.at[kept_idx, "_retest_remark"] = (
                "跳点/复测提示：初测与复测 Calculated Concentration 一致，请人工确认是否跳点。"
                + " " + "；".join(snippets)
            )
