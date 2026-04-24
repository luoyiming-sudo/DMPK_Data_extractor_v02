"""Discover and normalize columns in mass-spec Raw Data Excel exports."""

from __future__ import annotations

import re
from typing import List, Optional, Tuple

import numpy as np
import pandas as pd

CHINESE_PATTERN = re.compile(r"[\u4e00-\u9fff]+")


def normalize_lookup_name(name: str) -> str:
    s = CHINESE_PATTERN.sub("", str(name))
    s = re.sub(r"[^A-Za-z0-9]+", "", s)
    return s.lower()


def find_column(columns: pd.Index, aliases: List[str]) -> Optional[str]:
    normalized = {normalize_lookup_name(c): c for c in columns}
    for alias in aliases:
        key = normalize_lookup_name(alias)
        if key in normalized:
            return normalized[key]
    return None


def strip_parenthetical_suffixes(name: str) -> str:
    """Remove parenthetical segments from a header (e.g. units like ``(ng/mL)``)."""
    s = str(name).strip()
    while True:
        next_s = re.sub(r"\s*\([^)]*\)", "", s).strip()
        if next_s == s:
            break
        s = next_s
    return s


def find_use_record_column(columns: pd.Index) -> Optional[str]:
    aliases = [
        "Use Record",
        "Use In Calibration",
        "Cal.Use",
        "Include",
        "Use",
        "In Cal Curve",
        "Calibration Flag",
        "Status",
        "Included",
    ]
    return find_column(columns, aliases)


def find_nominal_concentration_column(columns: pd.Index) -> Optional[str]:
    aliases = [
        "Nominal Concentration",
        "Nominal Conc",
        "Theoretical Concentration",
        "Target Concentration",
        "Expected Concentration",
        "Analyte Concentration",
    ]
    hit = find_column(columns, aliases)
    if hit is not None:
        return hit
    target_keys = {normalize_lookup_name(strip_parenthetical_suffixes(a)) for a in aliases}
    for c in columns:
        k = normalize_lookup_name(strip_parenthetical_suffixes(str(c)))
        if k in target_keys:
            return str(c)
    return None


def find_dilution_factor_column(columns: pd.Index) -> Optional[str]:
    direct = find_column(
        columns,
        [
            "Dilution Factor",
            "Dilution",
            "DF",
            "DilutionFactor",
            "Sample Dilution Factor",
        ],
    )
    if direct:
        return direct
    for c in columns:
        key = normalize_lookup_name(str(c))
        if "dilution" in key or key == "df":
            return str(c)
    return None


def is_standard_sample_type(val) -> bool:
    if val is None:
        return False
    try:
        if pd.isna(val):
            return False
    except (ValueError, TypeError):
        return False
    s = str(val).strip().lower()
    if not s or s == "nan":
        return False
    key = re.sub(r"[^a-z0-9]+", "", s)
    keys = {
        "standard",
        "standardcurve",
        "std",
        "calibrator",
        "calibrationstandard",
        "calstd",
        "stds",
    }
    if key in keys:
        return True
    if "standard" in s and "unknown" not in s:
        return True
    return False


def coerce_numeric(series: pd.Series) -> pd.Series:
    cleaned = (
        series.astype(str)
        .str.strip()
        .replace({"BQL": np.nan, "BLQ": np.nan, "N/A": np.nan, "NA": np.nan, "": np.nan, "None": np.nan, "nan": np.nan})
    )
    return pd.to_numeric(cleaned, errors="coerce")


def compute_lloq_from_standards(
    df: pd.DataFrame,
    sample_type_col: str,
    use_record_col: Optional[str],
    nominal_col: str,
) -> Tuple[Optional[float], List[str]]:
    msgs: List[str] = []
    mask_std = df[sample_type_col].map(is_standard_sample_type)
    std_df = df.loc[mask_std]
    if std_df.empty:
        return None, ["错误：未找到标准品/校准品行，无法计算 LLOQ。"]
    if use_record_col is None:
        msgs.append("警告：未找到 Use Record 列；所有标准品行均视为可参与 LLOQ 计算。")
        eligible = std_df
    else:
        ur = std_df[use_record_col]
        use_num = pd.to_numeric(ur, errors="coerce")
        use_str = ur.astype(str).str.strip().str.lower()
        eligible_mask = (use_num == 1) | use_str.isin({"1", "1.0"})
        eligible = std_df.loc[eligible_mask]
        if eligible.empty:
            return None, ["错误：没有 Use Record=1 的标准品行，无法计算 LLOQ。"]
    nom = coerce_numeric(eligible[nominal_col])
    nom = nom.replace([np.inf, -np.inf], np.nan)
    valid = nom.dropna()
    valid = valid[valid > 0]
    if valid.empty:
        return None, ["错误：符合条件的标准品中无有效的正名义浓度（非数字或≤0 的值已忽略）。"]
    lloq = float(valid.min())
    msgs.append(f"信息：LLOQ 依据 {int(valid.shape[0])} 个有效标准点；名义浓度最小值为 {lloq}。")
    return lloq, msgs


def select_raw_data_sheet(xl: pd.ExcelFile) -> str:
    candidates = [s for s in xl.sheet_names if "rawdata" in normalize_lookup_name(s)]
    if not candidates:
        raise ValueError("未找到工作表名称中包含「Raw Data」的页。")
    if len(candidates) == 1:
        return candidates[0]
    best = candidates[0]
    best_rows = -1
    for sheet in candidates:
        try:
            n = len(pd.read_excel(xl, sheet_name=sheet))
            if n > best_rows:
                best_rows = n
                best = sheet
        except Exception:
            continue
    return best


def resolve_concentration_column(columns: pd.Index) -> str:
    calc_col = find_column(columns, ["Calculated Concentration (ng/mL)", "Calculated Concentration"])
    if calc_col:
        return calc_col
    ana_col = find_column(columns, ["Analyte Concentration (ng/mL)", "Analyte Concentration"])
    if ana_col:
        return ana_col
    raise ValueError("未找到浓度列（Calculated / Analyte Concentration 等）。")
