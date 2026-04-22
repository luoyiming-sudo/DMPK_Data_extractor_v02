from __future__ import annotations

import re
from collections import Counter
from pathlib import Path
from typing import List, Optional, Tuple, Union

import numpy as np
import pandas as pd

from .logging_utils import log_line


def _sanitize_windows_filename_stem(stem: str) -> str:



    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", str(stem))



    s = re.sub(r"\s+", " ", s).strip(" .")



    if len(s) > 200:



        s = s[:200].rstrip(" .")



    return s





def _resolve_output_stem_from_analyte_peak_name(



    peak_names: pd.Series, logs: List[str], logger



) -> Optional[str]:



    values: List[str] = []



    for raw in peak_names.dropna():



        s = str(raw).strip()



        if s:



            values.append(s)



    if not values:



        log_line(



            logs,



            "信息：Analyte Peak Name 列无有效取值，无法自动命名输出文件，仍使用已指定的输出路径。",



            logger,



        )



        return None



    cnt = Counter(values)



    top_freq = cnt.most_common(1)[0][1]



    candidates = sorted([k for k, v in cnt.items() if v == top_freq])



    chosen = candidates[0]



    uniq = sorted(set(values))



    if len(uniq) > 1:



        log_line(



            logs,



            f"信息：Analyte Peak Name 有多种：{uniq}；选用出现次数最多的「{chosen}」"



            f"（若并列则取字典序最小）。",



            logger,



        )



    safe = _sanitize_windows_filename_stem(chosen)



    if safe != chosen:



        log_line(logs, f"信息：输出文件名已清理为「{safe}」。", logger)



    return safe if safe else None
CHINESE_PATTERN = re.compile(r"[\u4e00-\u9fff]+")











def _normalize_lookup_name(name: str) -> str:



    s = CHINESE_PATTERN.sub("", str(name))



    s = re.sub(r"[^A-Za-z0-9]+", "", s)



    return s.lower()
def _find_column(columns: pd.Index, aliases: List[str]) -> Optional[str]:



    normalized = {_normalize_lookup_name(c): c for c in columns}



    for alias in aliases:



        key = _normalize_lookup_name(alias)



        if key in normalized:



            return normalized[key]



    return None













def _strip_parenthetical_suffixes(name: str) -> str:
    """
    Remove parenthetical segments from a header (e.g. units like ``(ng/mL)``, ``(uM)``).

    Applied repeatedly so multiple trailing segments can be stripped.
    """
    s = str(name).strip()
    while True:
        next_s = re.sub(r"\s*\([^)]*\)", "", s).strip()
        if next_s == s:
            break
        s = next_s
    return s


def _find_use_record_column(columns: pd.Index) -> Optional[str]:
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
    return _find_column(columns, aliases)


def _find_nominal_concentration_column(columns: pd.Index) -> Optional[str]:
    aliases = [
        "Nominal Concentration",
        "Nominal Conc",
        "Theoretical Concentration",
        "Target Concentration",
        "Expected Concentration",
        "Analyte Concentration",
    ]

    hit = _find_column(columns, aliases)

    if hit is not None:

        return hit

    target_keys = {

        _normalize_lookup_name(_strip_parenthetical_suffixes(a)) for a in aliases

    }

    for c in columns:

        k = _normalize_lookup_name(_strip_parenthetical_suffixes(str(c)))

        if k in target_keys:

            return str(c)

    return None


def _find_dilution_factor_column(columns: pd.Index) -> Optional[str]:
    direct = _find_column(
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
        key = _normalize_lookup_name(str(c))
        if "dilution" in key or key == "df":
            return str(c)
    return None


def _is_standard_sample_type(val) -> bool:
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


def _compute_lloq_from_standards(
    df: pd.DataFrame,
    sample_type_col: str,
    use_record_col: Optional[str],
    nominal_col: str,
) -> Tuple[Optional[float], List[str]]:
    msgs: List[str] = []
    mask_std = df[sample_type_col].map(_is_standard_sample_type)
    std_df = df.loc[mask_std]
    if std_df.empty:
        return None, ["错误：未找到标准品/校准品行，无法计算 LLOQ。"]
    if use_record_col is None:
        msgs.append(
            "警告：未找到 Use Record 列；所有标准品行均视为可参与 LLOQ 计算。"
        )
        eligible = std_df
    else:
        ur = std_df[use_record_col]
        use_num = pd.to_numeric(ur, errors="coerce")
        use_str = ur.astype(str).str.strip().str.lower()
        eligible_mask = (use_num == 1) | use_str.isin({"1", "1.0"})
        eligible = std_df.loc[eligible_mask]
        if eligible.empty:
            return None, ["错误：没有 Use Record=1 的标准品行，无法计算 LLOQ。"]
    nom = _coerce_numeric(eligible[nominal_col])
    nom = nom.replace([np.inf, -np.inf], np.nan)
    valid = nom.dropna()
    valid = valid[valid > 0]
    if valid.empty:
        return None, [
            "错误：符合条件的标准品中无有效的正名义浓度（非数字或≤0 的值已忽略）。"
        ]
    lloq = float(valid.min())
    msgs.append(
        f"信息：LLOQ 依据 {int(valid.shape[0])} 个有效标准点；名义浓度最小值为 {lloq}。"
    )
    return lloq, msgs


def _select_raw_data_sheet(xl: pd.ExcelFile) -> str:



    candidates = [s for s in xl.sheet_names if "rawdata" in _normalize_lookup_name(s)]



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











def _resolve_concentration_column(columns: pd.Index) -> str:



    calc_col = _find_column(columns, ["Calculated Concentration (ng/mL)", "Calculated Concentration"])



    if calc_col:



        return calc_col



    ana_col = _find_column(columns, ["Analyte Concentration (ng/mL)", "Analyte Concentration"])



    if ana_col:



        return ana_col



    raise ValueError("未找到浓度列（Calculated / Analyte Concentration 等）。")











def _coerce_numeric(series: pd.Series) -> pd.Series:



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
) -> tuple[Optional[float], List[str]]:
    """
    根据标准品/校准品计算 LLOQ（名义浓度在合格标准点中的最小值）。
    与内部 :func:`_compute_lloq_from_standards` 相同，供外部或测试复用。
    """
    return _compute_lloq_from_standards(
        df, sample_type_col, use_record_col, nominal_col
    )


def get_output_path_for_analyte(
    base: Optional[Union[str, Path]],
    analyte_name: str,
    *,
    default_dir: Path,
) -> Path:
    """
    按用户给定的「基础」路径与分析物名生成单分析物输出文件路径。

    - *base* 为 ``None`` 或空字符串：在 *default_dir* 下生成为 ``{安全分析物名}.xlsx``。
    - *base* 为已有目录，或以 ``/`` / ``\\`` 结尾：目录下 ``{安全分析物名}.xlsx``。
    - 否则 *base* 视为文件路径：在同级目录生成 ``{主文件名}_{安全分析物名}.xlsx``。
    """
    safe = _sanitize_windows_filename_stem(str(analyte_name).strip()) or "analyte"
    if base is None or not str(base).strip():
        return default_dir / f"{safe}.xlsx"
    raw = str(base).strip()
    p = Path(raw)
    if raw.endswith(("/", "\\")) or (p.exists() and p.is_dir()):
        directory = p if p.exists() and p.is_dir() else Path(raw.rstrip("/\\"))
        return directory / f"{safe}.xlsx"
    if p.suffix:
        return p.parent / f"{p.stem}_{safe}{p.suffix}"
    if p.exists() and p.is_dir():
        return p / f"{safe}.xlsx"
    return p.parent / f"{p.name}_{safe}.xlsx"
