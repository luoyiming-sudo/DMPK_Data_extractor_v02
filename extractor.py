import argparse



import json



from collections import Counter



import re



import sys



import traceback



from pathlib import Path



from typing import Any, Dict, List, Optional, Tuple, Union



from pk_automation.release_metadata import OUTPUT_FILE_FOOTER_LINE







import numpy as np



import pandas as pd











def parse_sample_name(name):



    """



    Return (route, time_h, animal_id)



    """



    if name is None:



        return (None, np.nan, None)



    s = str(name).strip()



    if not s:



        return (None, np.nan, None)







    if "formulation" in s.lower():



        return (None, np.nan, None)







    route = None



    m_route = re.search(r"(?i)(?:^|[-_\s])(IV|PO\d*)(?:$|[-_\s])", s)



    if m_route:



        route_raw = m_route.group(1).upper()



        route = "PO" if route_raw.startswith("PO") else ("IV" if route_raw == "IV" else None)



    if route is None:



        return (None, np.nan, None)







    m_time = re.search(r"(?i)(\d+(?:\.\d+)?)\s*h(?:r)?", s)



    if not m_time:



        return (None, np.nan, None)



    time_h = float(m_time.group(1))







    animal_id = None



    m_rmd = re.search(r"(?i)(?:^|[-_\s])(R|M|D)\s*#?\s*(\d+)(?:$|[-_\s])", s)



    if m_rmd:



        animal_id = f"{m_rmd.group(1).upper()}{m_rmd.group(2)}"



    if animal_id is None:



        m_rat = re.search(r"(?i)(?:^|[-_\s])Rat\s*#?\s*(\d+)(?:$|[-_\s])", s)



        if m_rat:



            animal_id = f"Rat{m_rat.group(1)}"



    if animal_id is None:



        m_tail = re.search(r"-(\d+)$", s)



        if m_tail:



            animal_id = f"Animal{m_tail.group(1)}"



    if animal_id is None:



        return (None, np.nan, None)







    return (route, time_h, animal_id)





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



        _log(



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



        _log(



            logs,



            f"信息：Analyte Peak Name 有多种：{uniq}；选用出现次数最多的「{chosen}」"



            f"（若并列则取字典序最小）。",



            logger,



        )



    safe = _sanitize_windows_filename_stem(chosen)



    if safe != chosen:



        _log(logs, f"信息：输出文件名已清理为「{safe}」。", logger)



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











def _log(logs: List[str], msg: str, logger=None) -> None:



    logs.append(msg)



    if logger:



        logger(msg)



    else:



        print(msg)











def _build_route_table(route_df: pd.DataFrame) -> pd.DataFrame:



    pivot = route_df.pivot_table(index="Time_h", columns="AnimalID", values="FinalConc", aggfunc="first").sort_index()



    num = pivot.apply(pd.to_numeric, errors="coerce")



    pivot["Mean"] = num.mean(axis=1, skipna=True)



    pivot["SD"] = num.std(axis=1, skipna=True, ddof=1)



    pivot["CV%"] = np.where(pivot["Mean"] > 0, pivot["SD"] / pivot["Mean"] * 100.0, np.nan)



    out = pivot.reset_index().rename(columns={"Time_h": "Time (h)"})



    out["Time (h)"] = out["Time (h)"].round(3)



    return out





# WinNonlin "Final Parameters" -> (output base name, exact Parameter name, default Units if missing)
WINNONLIN_IV_PARAM_SPECS: List[Tuple[str, str, str]] = [
    ("AUC0-last", "AUClast", "hr*ng/mL"),
    ("AUC0-inf", "AUCINF_obs", "hr*ng/mL"),
    ("Vss", "Vss_obs", "mL/kg"),
    ("CL", "Cl_obs", "mL/hr/kg"),
    ("MRT0-last", "MRTlast", "h"),
    ("MRT0-inf", "MRTINF_obs", "h"),
    ("t1/2", "HL_Lambda_z", "h"),
]

WINNONLIN_PO_PARAM_SPECS: List[Tuple[str, str, str]] = [
    ("Cmax", "Cmax", "ng/mL"),
    ("Tmax", "Tmax", "h"),
    ("AUC0-last", "AUClast", "hr*ng/mL"),
    ("AUC0-inf", "AUCINF_obs", "hr*ng/mL"),
    ("MRT0-last", "MRTlast", "h"),
    ("MRT0-inf", "MRTINF_obs", "h"),
    ("t1/2", "HL_Lambda_z", "h"),
]


def _winnonlin_clean_param_token(raw: str) -> str:
    t = str(raw).replace("\ufeff", "").replace("\u00a0", " ")
    return t.strip().lower()


def _winnonlin_canonical_for_file_param(
    raw_param: str,
    norm_to_canonical: Dict[str, str],
) -> Optional[str]:
    key = _winnonlin_clean_param_token(raw_param)
    return norm_to_canonical.get(key)


def _winnonlin_build_norm_to_canonical(needed_keys: List[str]) -> Dict[str, str]:
    return {_winnonlin_clean_param_token(k): k for k in needed_keys}


def _extract_trailing_index_token(name: str) -> Optional[int]:
    s = str(name).strip()
    m = re.search(r"(\d+)\s*$", s)
    if m:
        return int(m.group(1))
    return None


def _map_winnonlin_sort_to_concentration_columns(
    sorts: List[str],
    animal_columns: List[str],
    route: str,
    config: Dict[str, Any],
    logs: List[str],
    logger,
) -> Tuple[Dict[str, str], Dict[str, str]]:
    """
    Returns:
        sort_to_col: WinNonlin sort -> concentration table column name
        col_to_sort: concentration column -> WinNonlin sort (for logging)
    """
    sort_to_col: Dict[str, str] = {}
    mapping_cfg = config.get("animal_id_mapping") or {}
    route_key = route.upper().strip()
    route_rule = mapping_cfg.get(route_key) if isinstance(mapping_cfg, dict) else None

    if isinstance(route_rule, dict):
        pat = route_rule.get("pattern")
        repl = route_rule.get("replacement")
        if isinstance(pat, str) and isinstance(repl, str) and pat.strip():
            for sort in sorts:
                try:
                    m = re.fullmatch(pat.strip(), sort)
                except re.error as exc:
                    _log(
                        logs,
                        f"警告：animal_id_mapping 中 {route_key} 的正则表达式无效：{exc}",
                        logger,
                    )
                    break
                if m:
                    try:
                        col_guess = m.expand(repl)
                    except Exception as exc:
                        _log(
                            logs,
                            f"警告：animal_id_mapping 对 sort「{sort}」的替换失败：{exc}",
                            logger,
                        )
                        continue
                    if col_guess in animal_columns:
                        sort_to_col[sort] = col_guess
                        _log(
                            logs,
                            f"信息：WinNonlin sort「{sort}」已映射到浓度表列「{col_guess}」（配置文件正则）。",
                            logger,
                        )
                    else:
                        _log(
                            logs,
                            f"警告：WinNonlin sort「{sort}」映射为「{col_guess}」，但该列不在浓度表列 {animal_columns} 中。",
                            logger,
                        )

    col_index = {c: _extract_trailing_index_token(c) for c in animal_columns}
    sort_index = {s: _extract_trailing_index_token(s) for s in sorts}
    nums = (
        set(n for n in col_index.values() if n is not None)
        & set(n for n in sort_index.values() if n is not None)
    )
    used_cols = set(sort_to_col.values())
    for n in sorted(nums):
        cols = [c for c, idx in col_index.items() if idx == n and c not in used_cols]
        ss = [s for s, idx in sort_index.items() if idx == n and s not in sort_to_col]
        if not ss:
            continue
        if len(cols) == 1 and len(ss) == 1:
            sort_to_col[ss[0]] = cols[0]
            used_cols.add(cols[0])
            _log(
                logs,
                f"信息：WinNonlin sort「{ss[0]}」已映射到浓度表列「{cols[0]}」"
                f"（按末尾数字 {n} 对齐）。",
                logger,
            )
        elif len(cols) != 1 or len(ss) != 1:
            _log(
                logs,
                f"警告：动物编号数字 {n} 无法唯一对齐：可用浓度列={cols}，"
                f"未映射的 WinNonlin sort={ss}；跳过该数字的自动映射。",
                logger,
            )

    for s in sorts:
        if s in sort_to_col:
            continue
        if s in animal_columns:
            sort_to_col[s] = s
            _log(
                logs,
                f"信息：WinNonlin sort「{s}」与浓度表列名完全一致，已映射。",
                logger,
            )

    for s in sorts:
        if s not in sort_to_col:
            _log(
                logs,
                f"警告：无法将 WinNonlin sort「{s}」映射到任何浓度列（当前列：{animal_columns}）；"
                f"该 sort 的参数将被忽略。",
                logger,
            )

    col_to_sort: Dict[str, str] = {}
    for srt, col in sort_to_col.items():
        if col in col_to_sort and col_to_sort[col] != srt:
            _log(
                logs,
                f"警告：多个 WinNonlin sort 映射到同一浓度列「{col}」（「{col_to_sort[col]}」与「{srt}」）；"
                f"采用「{srt}」。",
                logger,
            )
        col_to_sort[col] = srt
    return sort_to_col, col_to_sort


def _find_final_parameters_sheet_name(xl: pd.ExcelFile) -> Optional[str]:
    target = _normalize_lookup_name("Final Parameters")
    for name in xl.sheet_names:
        if _normalize_lookup_name(name) == target:
            return name
    return None


def _read_excel_winnonlin(path: Path) -> pd.ExcelFile:
    suf = path.suffix.lower()
    if suf == ".xls":
        try:
            return pd.ExcelFile(path, engine="xlrd")
        except ImportError as exc:
            raise ImportError(
                "读取 WinNonlin 的 .xls 需要安装 xlrd 包（请执行：pip install xlrd）。"
            ) from exc
    return pd.ExcelFile(path)


def parse_winnonlin_params(
    file_path: str,
    route: str,
    animal_columns: List[str],
    logs: List[str],
    logger,
    config: Optional[Dict[str, Any]] = None,
) -> Dict[str, Dict[str, Tuple[Union[float, int, str], str]]]:
    """
    Parse WinNonlin Final Parameters sheet.

    Returns:
        by_column: concentration table column name -> canonical WinNonlin parameter name ->
            (value or \"NC\", unit string). All diagnostics go through ``_log``.
    """
    cfg = dict(config or {})
    route_u = route.upper().strip()
    specs = WINNONLIN_IV_PARAM_SPECS if route_u == "IV" else WINNONLIN_PO_PARAM_SPECS
    needed_keys_list = [wn for _, wn, _ in specs]
    needed_keys = set(needed_keys_list)
    norm_to_canonical = _winnonlin_build_norm_to_canonical(needed_keys_list)

    p = Path(file_path)
    if not p.exists():
        _log(logs, f"警告：未找到 WinNonlin（{route}）参数文件：{p}", logger)
        return {}

    try:
        xl = _read_excel_winnonlin(p)
    except Exception as exc:
        _log(logs, f"警告：无法打开 WinNonlin（{route}）文件（{p}）：{exc}", logger)
        return {}

    sheet = _find_final_parameters_sheet_name(xl)
    if sheet is None:
        _log(logs, f"警告：WinNonlin（{route}）文件中未找到「Final Parameters」工作表：{p}", logger)
        try:
            xl.close()
        except Exception:
            pass
        return {}

    try:
        raw = xl.parse(sheet_name=sheet)
    finally:
        try:
            xl.close()
        except Exception:
            pass

    sort_col = _find_column(raw.columns, ["sort", "Sort", "SORT"])
    param_col = _find_column(raw.columns, ["Parameter", "Parameters"])
    units_col = _find_column(raw.columns, ["Units", "Unit"])
    est_col = _find_column(raw.columns, ["Estimate", "Estimates"])

    if not sort_col or not param_col or not est_col:
        _log(
            logs,
            f"警告：WinNonlin 工作表「{sheet}」缺少必需列（需要 sort、Parameter、Estimate）。文件：{p}",
            logger,
        )
        return {}

    work = raw[[sort_col, param_col, est_col] + ([units_col] if units_col else [])].copy()
    work.columns = ["_sort", "_param", "_est"] + (["_units"] if units_col else [])
    work["_sort"] = work["_sort"].astype(str).str.strip()
    work["_param"] = work["_param"].astype(str)
    if units_col:
        work["_units"] = work["_units"].astype(str).str.strip().replace({"nan": ""})
    else:
        work["_units"] = ""

    work = work[work["_sort"].astype(str).str.len() > 0]

    uniq_raw_params = sorted(
        {str(x).strip() for x in work["_param"].dropna()},
        key=lambda s: s.lower(),
    )[:20]
    more_n = work["_param"].nunique() - len(
        {str(x).strip() for x in work["_param"].dropna()}
    )
    info_params = (
        f"信息：WinNonlin（{route}）文件中 Parameter 取值（按字母排序，前 20 个）："
        f"{uniq_raw_params}"
    )
    if work["_param"].nunique() > 20:
        info_params += f" …（共 {work['_param'].nunique()} 种不同取值）"
    _log(logs, info_params, logger)

    work["_canon"] = work["_param"].map(
        lambda x: _winnonlin_canonical_for_file_param(str(x), norm_to_canonical)
    )
    work = work.dropna(subset=["_canon"])
    work = work.drop_duplicates(subset=["_sort", "_canon"], keep="first")

    file_params_by_sort: Dict[str, List[str]] = {}
    for _, row in raw.dropna(subset=[sort_col]).iterrows():
        s = str(row[sort_col]).strip()
        if not s:
            continue
        pr = str(row[param_col]).strip() if param_col in raw.columns and pd.notna(row[param_col]) else ""
        file_params_by_sort.setdefault(s, []).append(pr)

    by_sort_canon: Dict[str, Dict[str, Tuple[Union[float, int, str], str]]] = {}

    for _, row in work.iterrows():
        sort = str(row["_sort"]).strip()
        canon = str(row["_canon"])
        default_u = next(d for b, k, d in specs if k == canon)
        u_raw = row["_units"] if units_col else ""
        unit_out = default_u
        if isinstance(u_raw, str) and u_raw.strip():
            unit_out = u_raw.strip()
        est = row["_est"]
        val: Union[float, int, str]
        if pd.isna(est) or est == "":
            val = "NC"
        else:
            val = est

        if sort not in by_sort_canon:
            by_sort_canon[sort] = {}
        if canon not in by_sort_canon[sort]:
            by_sort_canon[sort][canon] = (val, unit_out)

    sorts_seen = sorted(by_sort_canon.keys())
    sort_to_col, col_to_sort = _map_winnonlin_sort_to_concentration_columns(
        sorts_seen,
        animal_columns,
        route,
        cfg,
        logs,
        logger,
    )

    by_column: Dict[str, Dict[str, Tuple[Union[float, int, str], str]]] = {
        c: {} for c in animal_columns
    }

    present_keys_by_sort = {s: set(d.keys()) for s, d in by_sort_canon.items()}

    for sort, pdata in by_sort_canon.items():
        col = sort_to_col.get(sort)
        if col is None:
            continue
        for wn_key, pack in pdata.items():
            by_column[col][wn_key] = pack

    for col in animal_columns:
        src_sort = col_to_sort.get(col)
        for _, wn_key, default_u in specs:
            if wn_key in by_column[col]:
                continue
            by_column[col][wn_key] = ("NC", default_u)
            if src_sort is not None and wn_key not in present_keys_by_sort.get(src_sort, set()):
                avail = sorted(
                    {str(x).strip() for x in file_params_by_sort.get(src_sort, []) if str(x).strip()},
                    key=str.lower,
                )
                _log(
                    logs,
                    f"调试：WinNonlin sort「{src_sort}」（浓度列「{col}」）中未找到参数「{wn_key}」；"
                    f"该 sort 在文件中出现的参数名：{avail}",
                    logger,
                )

    nonempty = [c for c in animal_columns if any((v != "NC") for v, _ in by_column[c].values())]
    if by_sort_canon:
        _log(
            logs,
            f"信息：WinNonlin（{route}）已读取工作表「{sheet}」（{p}）；"
            f"文件中的 sort：{sorts_seen}；有匹配到数值的浓度列：{nonempty}。",
            logger,
        )
    else:
        _log(
            logs,
            f"警告：WinNonlin（{route}）工作表「{sheet}」（{p}）中无行匹配所需参数名"
            f"（已忽略大小写与首尾空格）。",
            logger,
        )

    return by_column


def _resolve_winnonlin_row_unit(
    animal_cols: List[str],
    by_animal: Dict[str, Dict[str, Tuple[Any, str]]],
    wn_key: str,
    default_unit: str,
) -> str:
    for ac in animal_cols:
        cell = by_animal.get(ac, {}).get(wn_key)
        if cell is None:
            continue
        _, u = cell
        if u is not None and str(u).strip():
            return str(u).strip()
    return default_unit


def _append_winnonlin_rows_to_table(
    table: pd.DataFrame,
    route: str,
    winnonlin_path: Optional[str],
    logs: List[str],
    logger,
    config: Optional[Dict[str, Any]] = None,
) -> pd.DataFrame:
    time_col = "Time (h)"
    stat_cols = ["Mean", "SD", "CV%"]
    if winnonlin_path is None or not str(winnonlin_path).strip():
        return table
    path = Path(str(winnonlin_path).strip())
    if not path.exists():
        _log(logs, f"警告：未找到 WinNonlin（{route}）参数文件：{path}", logger)
        return table
    if time_col not in table.columns:
        _log(
            logs,
            f"警告：无法向 {route} 工作表追加 WinNonlin 参数：缺少列「{time_col}」。",
            logger,
        )
        return table

    animal_cols = [c for c in table.columns if c not in (time_col, *stat_cols)]

    by_animal = parse_winnonlin_params(
        str(path), route, animal_cols, logs, logger, config=config
    )

    if not by_animal:
        return table

    specs = WINNONLIN_IV_PARAM_SPECS if route.upper() == "IV" else WINNONLIN_PO_PARAM_SPECS

    missing_animals = [ac for ac in animal_cols if ac not in by_animal]
    if missing_animals:
        _log(
            logs,
            f"警告：WinNonlin（{route}）内部映射缺少浓度列：{missing_animals}。",
            logger,
        )

    extra = [a for a in by_animal if a not in animal_cols]
    if extra:
        _log(
            logs,
            f"信息：WinNonlin（{route}）忽略未出现在浓度表中的多余映射键：{sorted(extra)}",
            logger,
        )

    nc_counts: Dict[str, int] = {wn: 0 for _, wn, _ in specs}
    ok_counts: Dict[str, int] = {wn: 0 for _, wn, _ in specs}
    for ac in animal_cols:
        for _, wn_key, _ in specs:
            v, _ = by_animal.get(ac, {}).get(wn_key, ("NC", ""))
            if v == "NC":
                nc_counts[wn_key] += 1
            else:
                ok_counts[wn_key] += 1
    for _, wn_key, _ in specs:
        _log(
            logs,
            f"信息：WinNonlin（{route}）参数「{wn_key}」："
            f"有值单元格={ok_counts[wn_key]}，NC/缺失={nc_counts[wn_key]}（按动物列计）。",
            logger,
        )

    append_rows: List[Dict[str, Any]] = []
    empty_stat = ""

    for base_name, wn_key, default_unit in specs:
        row_unit = _resolve_winnonlin_row_unit(animal_cols, by_animal, wn_key, default_unit)
        full_label = f"{base_name} ({row_unit})"
        row: Dict[str, Any] = {time_col: full_label}
        for sc in stat_cols:
            if sc in table.columns:
                row[sc] = empty_stat
        for ac in animal_cols:
            v, _ = by_animal.get(ac, {}).get(wn_key, ("NC", default_unit))
            row[ac] = "NC" if v == "NC" else v
        append_rows.append(row)

    extra_df = pd.DataFrame(append_rows)
    out = pd.concat([table, extra_df], ignore_index=True, sort=False)
    for c in table.columns:
        if c not in out.columns:
            out[c] = np.nan
    out = out[table.columns.tolist()]
    return out











def load_config(config_path: Optional[str] = None) -> Dict[str, Any]:



    if config_path:



        cfg_path = Path(config_path)



    else:



        base_dir = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).parent



        cfg_path = base_dir / "config.json"



    defaults: Dict[str, Any] = {



        "tool_name": "PK Data Extractor",



        "version": "1.0.0",



        "update_date": "2026-04-13",



        "author": "张三",



        "email": "zhangsan@example.com",



        "wechat": "zhangsan_pk",



        "footer_text": "问题反馈 / 需求建议 -> zhangsan@example.com",



        "output_comment": "本报告由PK Data Extractor v1.0.0生成，如有疑问请联系 zhangsan@example.com",



        "animal_id_mapping": {},



    }



    if not cfg_path.exists():



        cfg_path.write_text(json.dumps(defaults, ensure_ascii=False, indent=2), encoding="utf-8")



        return defaults



    data = json.loads(cfg_path.read_text(encoding="utf-8-sig"))



    merged = dict(defaults)



    merged.update(data)



    return merged











def extract_pk_data(
    input_excel_path: str,
    output_excel_path: str,
    config: Optional[Dict[str, Any]] = None,
    logger=None,
    winnonlin_iv_path: Optional[str] = None,
    winnonlin_po_path: Optional[str] = None,
    config_path: Optional[str] = None,
    animal_mapping_file: Optional[str] = None,
) -> str:



    if config is None:
        cfg: Dict[str, Any] = load_config(config_path)
    else:
        cfg = dict(config)
    if animal_mapping_file:
        am_path = Path(animal_mapping_file)
        am_data = json.loads(am_path.read_text(encoding="utf-8-sig"))
        if not isinstance(am_data, dict):
            raise ValueError("animal_mapping_file must contain a JSON object at the root.")
        cfg = dict(cfg)
        cfg["animal_id_mapping"] = {**(cfg.get("animal_id_mapping") or {}), **am_data}
    config = cfg



    logs: List[str] = []



    input_path = Path(input_excel_path)



    output_path = Path(output_excel_path)



    log_path = output_path.with_suffix(".log.txt")







    if not input_path.exists():



        raise FileNotFoundError(f"Input not found: {input_path}")







    _log(logs, f"Input file: {input_path}", logger)



    if winnonlin_iv_path:
        _log(logs, f"WinNonlin IV params file: {Path(winnonlin_iv_path)}", logger)
    if winnonlin_po_path:
        _log(logs, f"WinNonlin PO params file: {Path(winnonlin_po_path)}", logger)



    xl = pd.ExcelFile(input_path)



    raw_sheet = _select_raw_data_sheet(xl)



    _log(logs, f"Selected raw sheet: '{raw_sheet}'.", logger)







    df = pd.read_excel(xl, sheet_name=raw_sheet)



    _log(logs, f"Raw rows loaded: {len(df)}.", logger)







    sample_name_col = _find_column(df.columns, ["Sample Name"])



    analyte_peak_col = _find_column(df.columns, ["Analyte Peak Name"])



    sample_type_col = _find_column(df.columns, ["Sample Type"])



    use_record_col = _find_use_record_column(df.columns)



    record_modified_col = _find_column(df.columns, ["Record Modified"])



    dilution_col = _find_dilution_factor_column(df.columns)



    nominal_col = _find_nominal_concentration_column(df.columns)



    if not sample_name_col:



        raise ValueError("Sample Name column not found.")



    _log(logs, f"Resolved Use Record column: {use_record_col or '(not found)'}", logger)



    _log(logs, f"Resolved Nominal Concentration column: {nominal_col or '(not found)'}", logger)



    _log(logs, f"Resolved Dilution Factor column: {dilution_col or '(not found)'}", logger)



    _log(logs, f"Resolved Analyte Peak Name column: {analyte_peak_col or '(not found)'}", logger)



    skip_bql = False



    lloq_preset: Optional[float] = None



    if nominal_col is None:



        skip_bql = True



        _log(



            logs,



            "ERROR: Nominal Concentration column not found. Cannot compute LLOQ; BQL determination skipped. Manual review required.",



            logger,



        )



    elif sample_type_col is None:



        skip_bql = True



        _log(



            logs,



            "ERROR: Sample Type column not found. Cannot identify standards for LLOQ; BQL determination skipped. Manual review required.",



            logger,



        )



    else:



        lloq_preset, lloq_msgs = _compute_lloq_from_standards(df, sample_type_col, use_record_col, nominal_col)



        for m in lloq_msgs:



            _log(logs, m, logger)



        if lloq_preset is None:



            skip_bql = True



            _log(



                logs,



                "ERROR: LLOQ_Preset could not be computed. BQL determination skipped. Manual review required.",



                logger,



            )



        else:



            _log(logs, f"LLOQ_Preset: {lloq_preset}", logger)







    if sample_type_col:



        before = len(df)



        df = df[df[sample_type_col].astype(str).str.strip().str.lower() == "unknown"].copy()



        _log(logs, f"Unknown rows after sample type filter: {before} -> {len(df)}.", logger)







    if use_record_col:



        before = len(df)



        use_raw = df[use_record_col]



        use_num = pd.to_numeric(use_raw, errors="coerce")



        use_str = use_raw.astype(str).str.strip().str.lower()



        drop_mask = (use_num == 0) | use_str.isin({"0", "0.0"})



        df = df[~drop_mask].copy()



        _log(logs, f"Use Record filter (drop only 0): {before} -> {len(df)}.", logger)







    stem = (



        _resolve_output_stem_from_analyte_peak_name(df[analyte_peak_col], logs, logger)



        if analyte_peak_col



        else None



    )



    if stem is None and not analyte_peak_col:



        _log(



            logs,



            "信息：未找到 Analyte Peak Name 列，无法自动命名输出文件，仍使用已指定的输出路径。",



            logger,



        )



    if stem:



        new_out = output_path.parent / f"{stem}.xlsx"



        if new_out.resolve() != output_path.resolve():



            _log(



                logs,



                f"INFO: Output file set to '{new_out.name}' (from Analyte Peak Name).",



                logger,



            )



        output_path = new_out



        log_path = output_path.with_suffix(".log.txt")






    conc_col = _resolve_concentration_column(df.columns)



    _log(logs, f"Using concentration column: {conc_col}", logger)



    conc_text = df[conc_col].astype(str).str.strip()



    no_peak_mask = conc_text.str.contains(r"\bno\s*peak\b", case=False, regex=True, na=False)



    conc_num = _coerce_numeric(df[conc_col])



    if dilution_col is None:



        _log(logs, "INFO: Dilution Factor column not found; using 1.0 for all samples.", logger)



        dilution = pd.Series(1.0, index=df.index)



    else:



        dilution = pd.to_numeric(df[dilution_col].astype(str).str.strip(), errors="coerce")



    invalid_dil = dilution.isna() | (dilution <= 0) | np.isinf(dilution)



    if invalid_dil.any():



        for idx in df.index[invalid_dil.to_numpy()]:



            sn = df.at[idx, sample_name_col] if sample_name_col in df.columns else idx



            _log(



                logs,



                f"WARNING: Invalid dilution factor for sample '{sn}' (row index {idx}); using 1.0. Manual review recommended.",



                logger,



            )



        dilution = dilution.copy()



        dilution.loc[invalid_dil] = 1.0



    corrected_num = conc_num / dilution



    df["FinalConc"] = corrected_num.astype(object)



    df.loc[no_peak_mask, "FinalConc"] = "No Peak"



    _log(logs, f"'No Peak' rows kept as text: {int(no_peak_mask.sum())}.", logger)



    if sample_type_col:



        is_unknown = df[sample_type_col].astype(str).str.strip().str.lower() == "unknown"



    else:



        is_unknown = pd.Series(True, index=df.index)



    bql_count = 0



    if (not skip_bql) and (lloq_preset is not None):



        bql_mask = (



            is_unknown



            & (~no_peak_mask)



            & corrected_num.notna()



            & np.isfinite(corrected_num.to_numpy(dtype=float, copy=False))



            & (corrected_num < lloq_preset)



        )



        df.loc[bql_mask, "FinalConc"] = "BQL"



        bql_count = int(bql_mask.sum())



        _log(logs, f"Rows marked BQL: {bql_count}.", logger)



        hint = no_peak_mask & corrected_num.notna() & (corrected_num < lloq_preset)



        if hint.any():



            _log(



                logs,



                f"NOTE: {int(hint.sum())} 'No Peak' row(s) have corrected concentration below LLOQ; left as 'No Peak' (not relabeled to BQL).",



                logger,



            )



    elif skip_bql:



        _log(logs, "BQL determination skipped (see errors above).", logger)







    parsed = df[sample_name_col].apply(parse_sample_name)



    df[["Route", "Time_h", "AnimalID"]] = pd.DataFrame(parsed.tolist(), index=df.index)



    bad = (df["Route"].isna() | df["Time_h"].isna() | df["AnimalID"].isna()).sum()



    _log(logs, f"Rows with unparseable names: {int(bad)}.", logger)







    df = df.dropna(subset=["Route", "Time_h", "AnimalID"]).copy()



    df["_row"] = np.arange(len(df))



    if record_modified_col:



        df["_rm"] = pd.to_datetime(df[record_modified_col], errors="coerce")



        df = df.sort_values(["Route", "Time_h", "AnimalID", "_rm", "_row"], kind="mergesort")



    else:



        df = df.sort_values(["Route", "Time_h", "AnimalID", "_row"], kind="mergesort")



    df = df.groupby(["Route", "Time_h", "AnimalID"], as_index=False).tail(1).copy()



    _log(logs, f"Rows kept after deduplication: {len(df)}.", logger)







    with pd.ExcelWriter(output_path, engine="openpyxl") as writer:



        for route in ["IV", "PO"]:



            sub = df[df["Route"] == route].copy()



            _log(logs, f"Route '{route}' valid rows: {len(sub)}.", logger)



            if sub.empty:



                pd.DataFrame([{"Message": f"No valid {route} data found."}]).to_excel(writer, sheet_name=route, index=False)



            else:



                table = _build_route_table(sub)



                wn_path = winnonlin_iv_path if route == "IV" else winnonlin_po_path



                table = _append_winnonlin_rows_to_table(
                    table, route, wn_path, logs, logger, config=config
                )



                table.to_excel(writer, sheet_name=route, index=False)



                _log(logs, f"Route '{route}' pivot shape: {table.shape}.", logger)







        pd.DataFrame([{"备注": OUTPUT_FILE_FOOTER_LINE}]).to_excel(writer, sheet_name="备注", index=False)







    _log(logs, f"Extraction completed. Output saved to: {output_path}", logger)



    _log(logs, f"Log saved to: {log_path}", logger)



    log_text = "\n".join(logs)



    if log_text:



        log_text = log_text + "\n" + OUTPUT_FILE_FOOTER_LINE



    else:



        log_text = OUTPUT_FILE_FOOTER_LINE



    log_path.write_text(log_text, encoding="utf-8")



    return str(output_path)











def run_gui() -> None:



    """Launch PyQt5 GUI (multi-tab main window)."""



    from pk_automation.gui.main_window import run_application



    run_application()








def main() -> None:



    parser = argparse.ArgumentParser(description="PK data extractor")



    parser.add_argument("input_excel_path", nargs="?", help="Input Excel path")



    parser.add_argument("output_excel_path", nargs="?", help="Output Excel path")



    parser.add_argument("--gui", action="store_true", help="Launch GUI")



    parser.add_argument("--iv-params", dest="iv_params", help="WinNonlin IV Final Parameters Excel (.xls/.xlsx)")



    parser.add_argument("--po-params", dest="po_params", help="WinNonlin PO Final Parameters Excel (.xls/.xlsx)")



    parser.add_argument("--config", dest="config_path", help="Path to config.json (default: beside script or exe)")



    parser.add_argument(
        "--animal-mapping",
        dest="animal_mapping_file",
        help="JSON file merged into config animal_id_mapping (IV/PO regex rules)",
    )



    args = parser.parse_args()







    if args.gui or (not args.input_excel_path and not args.output_excel_path):



        run_gui()



        return



    if not args.input_excel_path or not args.output_excel_path:



        parser.error("CLI mode requires input and output paths.")



    extract_pk_data(
        args.input_excel_path,
        args.output_excel_path,
        winnonlin_iv_path=args.iv_params,
        winnonlin_po_path=args.po_params,
        config_path=args.config_path,
        animal_mapping_file=args.animal_mapping_file,
    )











if __name__ == "__main__":



    main()



