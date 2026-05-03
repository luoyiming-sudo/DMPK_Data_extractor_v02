"""Read Phoenix WinNonlin Final Parameters workbooks and merge into route tables."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

import numpy as np
import pandas as pd

from pk_automation.extraction.excel_columns import find_column, normalize_lookup_name
from pk_automation.extraction.logging_utils import LogFn, log_line
from pk_automation.winnonlin_params import display_to_specs


def _winnonlin_clean_param_token(raw: str) -> str:
    t = str(raw).replace("\ufeff", "").replace("\u00a0", " ")
    return t.strip().lower()


def winnonlin_canonical_for_file_param(
    raw_param: str,
    norm_to_canonical: Dict[str, str],
) -> Optional[str]:
    key = _winnonlin_clean_param_token(raw_param)
    return norm_to_canonical.get(key)


def winnonlin_build_norm_to_canonical(needed_keys: List[str]) -> Dict[str, str]:
    return {_winnonlin_clean_param_token(k): k for k in needed_keys}


def extract_trailing_index_token(name: str) -> Optional[int]:
    s = str(name).strip()
    m = re.search(r"(\d+)\s*$", s)
    if m:
        return int(m.group(1))
    return None


def map_winnonlin_sort_to_concentration_columns(
    sorts: List[str],
    animal_columns: List[str],
    route: str,
    config: Dict[str, Any],
    logs: List[str],
    logger: LogFn,
) -> Tuple[Dict[str, str], Dict[str, str]]:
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
                    log_line(logs, f"警告：animal_id_mapping 中 {route_key} 的正则表达式无效：{exc}", logger)
                    break
                if m:
                    try:
                        col_guess = m.expand(repl)
                    except Exception as exc:
                        log_line(logs, f"警告：animal_id_mapping 对 sort「{sort}」的替换失败：{exc}", logger)
                        continue
                    if col_guess in animal_columns:
                        sort_to_col[sort] = col_guess
                        log_line(
                            logs,
                            f"信息：WinNonlin sort「{sort}」已映射到浓度表列「{col_guess}」（配置文件正则）。",
                            logger,
                        )
                    else:
                        log_line(
                            logs,
                            f"警告：WinNonlin sort「{sort}」映射为「{col_guess}」，但该列不在浓度表列 {animal_columns} 中。",
                            logger,
                        )

    col_index = {c: extract_trailing_index_token(c) for c in animal_columns}
    sort_index = {s: extract_trailing_index_token(s) for s in sorts}
    nums = set(n for n in col_index.values() if n is not None) & set(n for n in sort_index.values() if n is not None)
    used_cols = set(sort_to_col.values())
    for n in sorted(nums):
        cols = [c for c, idx in col_index.items() if idx == n and c not in used_cols]
        ss = [s for s, idx in sort_index.items() if idx == n and s not in sort_to_col]
        if not ss:
            continue
        if len(cols) == 1 and len(ss) == 1:
            sort_to_col[ss[0]] = cols[0]
            used_cols.add(cols[0])
            log_line(
                logs,
                f"信息：WinNonlin sort「{ss[0]}」已映射到浓度表列「{cols[0]}」" f"（按末尾数字 {n} 对齐）。",
                logger,
            )
        elif len(cols) != 1 or len(ss) != 1:
            log_line(
                logs,
                f"警告：动物编号数字 {n} 无法唯一对齐：可用浓度列={cols}，" f"未映射的 WinNonlin sort={ss}；跳过该数字的自动映射。",
                logger,
            )

    for s in sorts:
        if s in sort_to_col:
            continue
        if s in animal_columns:
            sort_to_col[s] = s
            log_line(logs, f"信息：WinNonlin sort「{s}」与浓度表列名完全一致，已映射。", logger)

    for s in sorts:
        if s not in sort_to_col:
            log_line(
                logs,
                f"警告：无法将 WinNonlin sort「{s}」映射到任何浓度列（当前列：{animal_columns}）；" f"该 sort 的参数将被忽略。",
                logger,
            )

    col_to_sort: Dict[str, str] = {}
    for srt, col in sort_to_col.items():
        if col in col_to_sort and col_to_sort[col] != srt:
            log_line(
                logs,
                f"警告：多个 WinNonlin sort 映射到同一浓度列「{col}」（「{col_to_sort[col]}」与「{srt}」）；" f"采用「{srt}」。",
                logger,
            )
        col_to_sort[col] = srt
    return sort_to_col, col_to_sort


def find_final_parameters_sheet_name(xl: pd.ExcelFile, target_name: str) -> Optional[str]:
    target = normalize_lookup_name(target_name)
    for name in xl.sheet_names:
        if normalize_lookup_name(name) == target:
            return name
    return None


def read_excel_winnonlin(path: Path) -> pd.ExcelFile:
    suf = path.suffix.lower()
    if suf == ".xls":
        try:
            return pd.ExcelFile(path, engine="xlrd")
        except ImportError as exc:
            raise ImportError("读取 WinNonlin 的 .xls 需要安装 xlrd 包（请执行：pip install xlrd）。") from exc
    return pd.ExcelFile(path)


def parse_winnonlin_params(
    file_path: str,
    route: str,
    animal_columns: List[str],
    logs: List[str],
    logger: LogFn,
    config: Optional[Dict[str, Any]] = None,
    *,
    params_only: bool = False,
) -> Dict[str, Dict[str, Tuple[Union[float, int, str], str]]]:
    cfg = dict(config or {})
    route_u = route.upper().strip()
    specs = display_to_specs(route_u, cfg)
    needed_keys_list = [wn for _, wn, _ in specs]
    needed_keys = set(needed_keys_list)
    norm_to_canonical = winnonlin_build_norm_to_canonical(needed_keys_list) if needed_keys_list else {}

    p = Path(file_path)
    if not p.exists():
        log_line(logs, f"警告：未找到 WinNonlin（{route}）参数文件：{p}", logger)
        return {}

    try:
        xl = read_excel_winnonlin(p)
    except Exception as exc:
        log_line(logs, f"警告：无法打开 WinNonlin（{route}）文件（{p}）：{exc}", logger)
        return {}

    params_sheet_name = str(cfg.get("params_sheet_name", "Final Parameters"))
    sheet = find_final_parameters_sheet_name(xl, params_sheet_name)
    if sheet is None:
        log_line(logs, f"警告：WinNonlin（{route}）文件中未找到「{params_sheet_name}」工作表：{p}", logger)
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

    sort_col = find_column(raw.columns, ["sort", "Sort", "SORT"])
    param_col = find_column(raw.columns, ["Parameter", "Parameters"])
    units_col = find_column(raw.columns, ["Units", "Unit"])
    est_col = find_column(raw.columns, ["Estimate", "Estimates"])

    if not sort_col or not param_col or not est_col:
        log_line(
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

    uniq_raw_params = sorted({str(x).strip() for x in work["_param"].dropna()}, key=lambda s: s.lower())[:20]
    info_params = f"信息：WinNonlin（{route}）文件中 Parameter 取值（按字母排序，前 20 个）：{uniq_raw_params}"
    if work["_param"].nunique() > 20:
        info_params += f" …（共 {work['_param'].nunique()} 种不同取值）"
    log_line(logs, info_params, logger)

    if needed_keys_list:
        work["_canon"] = work["_param"].map(lambda x: winnonlin_canonical_for_file_param(str(x), norm_to_canonical))
        work = work.dropna(subset=["_canon"])
    else:
        work["_canon"] = work["_param"].astype(str).str.strip()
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
        default_u = next((d for b, k, d in specs if k == canon), "")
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
    if params_only:
        eff_animal_cols = list(sorts_seen)
        sort_to_col = {s: s for s in eff_animal_cols}
        col_to_sort = {s: s for s in eff_animal_cols}
    else:
        eff_animal_cols = list(animal_columns)
        sort_to_col, col_to_sort = map_winnonlin_sort_to_concentration_columns(
            sorts_seen,
            animal_columns,
            route,
            cfg,
            logs,
            logger,
        )

    by_column: Dict[str, Dict[str, Tuple[Union[float, int, str], str]]] = {c: {} for c in eff_animal_cols}

    present_keys_by_sort = {s: set(d.keys()) for s, d in by_sort_canon.items()}

    for sort, pdata in by_sort_canon.items():
        col = sort_to_col.get(sort)
        if col is None:
            continue
        for wn_key, pack in pdata.items():
            by_column[col][wn_key] = pack

    for col in eff_animal_cols:
        src_sort = col_to_sort.get(col)
        iter_specs = specs if specs else [(k, k, "") for k in sorted(needed_keys or by_sort_canon.get(src_sort, {}).keys())]
        for _, wn_key, default_u in iter_specs:
            if wn_key in by_column[col]:
                continue
            by_column[col][wn_key] = ("NC", default_u)
            if src_sort is not None and wn_key not in present_keys_by_sort.get(src_sort, set()):
                avail = sorted(
                    {str(x).strip() for x in file_params_by_sort.get(src_sort, []) if str(x).strip()},
                    key=str.lower,
                )
                col_hint = "动物/sort 列" if params_only else f"浓度列「{col}」"
                log_line(
                    logs,
                    f"调试：WinNonlin sort「{src_sort}」（{col_hint}）中未找到参数「{wn_key}」；" f"该 sort 在文件中出现的参数名：{avail}",
                    logger,
                )

    nonempty = [c for c in eff_animal_cols if any((v != "NC") for v, _ in by_column[c].values())]
    if by_sort_canon:
        kind = "动物/sort 列" if params_only else "浓度列"
        log_line(
            logs,
            f"信息：WinNonlin（{route}）已读取工作表「{sheet}」（{p}）；"
            f"文件中的 sort：{sorts_seen}；有匹配到数值的{kind}：{nonempty}。",
            logger,
        )
    else:
        log_line(
            logs,
            f"警告：WinNonlin（{route}）工作表「{sheet}」（{p}）中无行匹配所需参数名" f"（已忽略大小写与首尾空格）。",
            logger,
        )

    return by_column


def resolve_winnonlin_row_unit(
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


def append_winnonlin_rows_to_table(
    table: pd.DataFrame,
    route: str,
    winnonlin_path: Optional[str],
    logs: List[str],
    logger: LogFn,
    config: Optional[Dict[str, Any]] = None,
    *,
    preparsed_by_animal: Optional[Dict[str, Dict[str, Tuple[Any, str]]]] = None,
) -> pd.DataFrame:
    time_col = "Time (h)"
    stat_cols = ["Mean", "SD", "CV%"]
    if preparsed_by_animal is None:
        if winnonlin_path is None or not str(winnonlin_path).strip():
            return table
        path = Path(str(winnonlin_path).strip())
        if not path.exists():
            log_line(logs, f"警告：未找到 WinNonlin（{route}）参数文件：{path}", logger)
            return table
    if time_col not in table.columns:
        log_line(logs, f"警告：无法向 {route} 工作表追加 WinNonlin 参数：缺少列「{time_col}」。", logger)
        return table

    animal_cols = [c for c in table.columns if c not in (time_col, *stat_cols)]

    if preparsed_by_animal is not None:
        by_animal = preparsed_by_animal
    else:
        path = Path(str(winnonlin_path).strip())
        by_animal = parse_winnonlin_params(str(path), route, animal_cols, logs, logger, config=config)

    if not by_animal:
        return table

    cfg = dict(config or {})
    specs = display_to_specs(route, cfg)

    missing_animals = [ac for ac in animal_cols if ac not in by_animal]
    if missing_animals:
        log_line(logs, f"警告：WinNonlin（{route}）内部映射缺少浓度列：{missing_animals}。", logger)

    extra = [a for a in by_animal if a not in animal_cols]
    if extra:
        log_line(logs, f"信息：WinNonlin（{route}）忽略未出现在浓度表中的多余映射键：{sorted(extra)}", logger)

    if not specs:
        all_keys = sorted({k for row in by_animal.values() for k in row.keys()})
        specs = [(k, k, "") for k in all_keys]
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
        log_line(
            logs,
            f"信息：WinNonlin（{route}）参数「{wn_key}」：" f"有值单元格={ok_counts[wn_key]}，NC/缺失={nc_counts[wn_key]}（按动物列计）。",
            logger,
        )

    append_rows: List[Dict[str, Any]] = []
    empty_stat = ""

    for base_name, wn_key, default_unit in specs:
        row_unit = resolve_winnonlin_row_unit(animal_cols, by_animal, wn_key, default_unit)
        ru = str(row_unit).strip()
        full_label = f"{base_name} ({ru})" if ru else str(base_name)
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
