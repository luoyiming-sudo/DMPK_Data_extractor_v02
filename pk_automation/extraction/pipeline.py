"""End-to-end PK concentration extraction from Raw Data Excel to wide/long outputs."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

import numpy as np
import pandas as pd

from pk_automation.release_metadata import OUTPUT_FILE_FOOTER_LINE
from pk_automation.extraction.bql_format import build_long_format_df
from pk_automation.extraction.config_load import load_config, resolve_params_by_route
from pk_automation.extraction.excel_columns import (
    compute_lloq_from_standards,
    coerce_numeric,
    find_column,
    find_dilution_factor_column,
    find_nominal_concentration_column,
    find_use_record_column,
    resolve_concentration_column,
    select_raw_data_sheet,
)
from pk_automation.extraction.dedup_remarks import attach_retest_equal_conc_remarks
from pk_automation.extraction.filenames import (
    build_analyte_export_jobs,
    first_nonempty_line_from_path_field,
    normalize_output_stem_for_repeat,
    sanitize_windows_filename_stem,
)
from pk_automation.extraction.logging_utils import LogFn, log_line
from pk_automation.extraction.route_output import safe_sheet_name, write_route_block
from pk_automation.extraction.sample_names import parse_sample_name
from pk_automation.extraction.winnonlin import append_winnonlin_rows_to_table, parse_winnonlin_params

_SUFFIX_REPORT = "_report"
_SUFFIX_WINNONLIN = "_winnonlin"


def _write_pk_outputs_for_df(
    df: pd.DataFrame,
    *,
    wide_path: Optional[Path],
    long_path: Optional[Path],
    fmt: str,
    sample_name_col: str,
    record_modified_col: Optional[str],
    dilution_col: Optional[str],
    sample_type_col: Optional[str],
    config: Dict[str, Any],
    route_param_files: Dict[str, str],
    logs: List[str],
    logger: LogFn,
    skip_bql: bool,
    lloq_preset: Optional[float],
) -> Tuple[List[str], int]:
    """Concentration/BQL/parse/dedup then write wide and/or long Excel for one analyte slice.

    Returns written paths and count of rows dropped later for missing Route/Time/AnimalID
    (sample names that could not be parsed completely).
    """
    written: List[str] = []
    conc_col = resolve_concentration_column(df.columns)
    log_line(logs, f"Using concentration column: {conc_col}", logger)
    log_line(
        logs,
        "INFO: 最终浓度与 BQL 判定均基于仪器导出的 Calculated Concentration（不再除以稀释因子）；"
        "稀释因子仅写入记录/日志，不参与计算。",
        logger,
    )

    conc_text = df[conc_col].astype(str).str.strip()
    no_peak_mask = conc_text.str.contains(r"\bno\s*peak\b", case=False, regex=True, na=False)
    conc_num = coerce_numeric(df[conc_col])
    df = df.copy()
    df["_calc_conc_num"] = pd.to_numeric(conc_num, errors="coerce")

    if dilution_col is None:
        log_line(logs, "INFO: 未找到 Dilution Factor 列；稀释因子不作记录。", logger)
        dilution = pd.Series(np.nan, index=df.index, dtype=float)
    else:
        dilution = pd.to_numeric(df[dilution_col].astype(str).str.strip(), errors="coerce")
        invalid_dil = dilution.isna() | (dilution <= 0) | np.isinf(dilution)
        if invalid_dil.any():
            for idx in df.index[invalid_dil.to_numpy()]:
                sn = df.at[idx, sample_name_col] if sample_name_col in df.columns else idx
                log_line(
                    logs,
                    f"WARNING: 样品 '{sn}' 稀释因子无效（行 {idx}）；仍记录为缺失，不影响浓度。",
                    logger,
                )

    df["DilutionFactor"] = dilution

    df["FinalConc"] = conc_num.astype(object)
    no_peak_n = int(no_peak_mask.sum())
    df.loc[no_peak_mask, "FinalConc"] = "BQL"
    if no_peak_n:
        log_line(logs, f"INFO: {no_peak_n} 行仪器为 No Peak，宽表/长表均输出为 BQL。", logger)

    if sample_type_col:
        is_unknown = df[sample_type_col].astype(str).str.strip().str.lower() == "unknown"
    else:
        is_unknown = pd.Series(True, index=df.index)

    if (not skip_bql) and (lloq_preset is not None):
        bql_mask = (
            is_unknown
            & (~no_peak_mask)
            & conc_num.notna()
            & np.isfinite(conc_num.to_numpy(dtype=float, copy=False))
            & (conc_num < lloq_preset)
        )
        df.loc[bql_mask, "FinalConc"] = "BQL"
        bql_count = int(bql_mask.sum())
        log_line(logs, f"Rows marked BQL (Calculated < LLOQ): {bql_count}.", logger)
    elif skip_bql:
        log_line(logs, "BQL determination skipped (see errors above).", logger)

    parsed = df[sample_name_col].apply(lambda x: parse_sample_name(x, config=config))
    parsed_df = pd.DataFrame(parsed.tolist(), index=df.index)
    for col, mapped in [
        ("route", "Route"),
        ("time", "Time_h"),
        ("animal", "AnimalID"),
        ("tissue", "Tissue"),
        ("compound", "Compound"),
        ("source", "ParseSource"),
        ("repeat_tier", "RepeatTier"),
    ]:
        df[mapped] = parsed_df[col] if col in parsed_df.columns else np.nan
    df["RepeatTier"] = pd.to_numeric(df["RepeatTier"], errors="coerce").fillna(0).astype(int)
    unparse_mask = df["Route"].isna() | df["Time_h"].isna() | df["AnimalID"].isna()
    bad = int(unparse_mask.sum())
    fallback_hits = (df["ParseSource"].astype(str) == "legacy").sum()
    log_line(logs, f"Rows with unparseable names: {bad}.", logger)
    if bad:
        log_line(logs, "以下样品名未能解析出 Route / Time_h / AnimalID（完整列表，已排除的行不会进入输出表）：", logger)
        fail_view = df.loc[unparse_mask, [sample_name_col, "Route", "Time_h", "AnimalID"]]
        for idx, row in fail_view.iterrows():
            sn = row[sample_name_col]
            r, t, a = row["Route"], row["Time_h"], row["AnimalID"]
            missing: List[str] = []
            if pd.isna(r):
                missing.append("Route")
            if pd.isna(t):
                missing.append("Time_h")
            if pd.isna(a):
                missing.append("AnimalID")
            log_line(
                logs,
                f"  · 样品名「{sn}」（Excel 行索引 {idx}，缺失: {', '.join(missing)}）",
                logger,
            )
    if fallback_hits:
        log_line(logs, f"信息：样品名解析命中旧版fallback {int(fallback_hits)} 行。", logger)

    df = df.dropna(subset=["Route", "Time_h", "AnimalID"]).copy()
    df["Route"] = df["Route"].astype(str).str.upper().str.strip()
    df["Tissue"] = (
        df["Tissue"].astype(str).str.strip().replace({"": np.nan}).fillna(str((config or {}).get("naming", {}).get("tissue_default", "plasma")))
    )

    df["_row"] = df.index.to_numpy()

    if record_modified_col:
        df["_rm"] = pd.to_datetime(df[record_modified_col], errors="coerce")
    else:
        df["_rm"] = pd.Series(pd.NaT, index=df.index, dtype="datetime64[ns]")

    naming_cfg = (config or {}).get("naming", {}) or {}
    rtol = float(naming_cfg.get("retest_conc_rtol", 1e-5))
    atol = float(naming_cfg.get("retest_conc_atol", 0.0))
    df["_retest_remark"] = ""
    attach_retest_equal_conc_remarks(df, sample_name_col, rtol=rtol, atol=atol)

    dedup_keys = ["Tissue", "Route", "Time_h", "AnimalID"]
    sort_keys = [*dedup_keys, "RepeatTier", "_row"]
    df_sorted = df.sort_values(sort_keys, na_position="first", kind="mergesort")
    for _, g in df_sorted.groupby(dedup_keys, sort=False):
        if len(g) < 2:
            continue
        g_ord = g.sort_values(["RepeatTier", "_row"], na_position="first", kind="mergesort")
        kept_name = str(g_ord.iloc[-1][sample_name_col])
        for i in range(len(g_ord) - 1):
            x = str(g_ord.iloc[i][sample_name_col])
            log_line(logs, f"样品 {x} 被复测样品 {kept_name} 覆盖", logger)
    df = df_sorted.groupby(dedup_keys, as_index=False).tail(1).copy()
    log_line(logs, f"Rows kept after deduplication: {len(df)}.", logger)

    used_sheets: set[str] = set()
    if fmt in {"wide", "both"}:
        if wide_path is None:
            raise ValueError("wide_path required for wide/both output")
        pair_keys = sorted(
            {(str(t), str(r)) for t, r in zip(df["Tissue"], df["Route"])},
            key=lambda tr: (tr[1].lower(), tr[0].lower()),
        )
        with pd.ExcelWriter(wide_path, engine="openpyxl") as writer:
            for tissue, route in pair_keys:
                sub = df[(df["Tissue"] == tissue) & (df["Route"] == route)].copy()
                if sub.empty:
                    continue
                log_line(
                    logs,
                    f"工作表仅含途径「{route}」、组织「{tissue}」：{len(sub)} 行。",
                    logger,
                )
                sheet_name = safe_sheet_name(f"{route}_{tissue}", used_sheets)
                wn_path = route_param_files.get(str(route).upper())
                write_route_block(
                    writer=writer,
                    sheet_name=sheet_name,
                    start_row=0,
                    route=str(route),
                    route_df=sub,
                    params_path=wn_path,
                    logs=logs,
                    logger=logger,
                    config=config or {},
                )
            note_rows = df[df["_retest_remark"].astype(str).str.strip().ne("")]
            if not note_rows.empty:
                remark_df = note_rows[
                    ["Tissue", "Route", "Time_h", "AnimalID", sample_name_col, "_retest_remark"]
                ].rename(
                    columns={
                        sample_name_col: "Sample Name",
                        "_retest_remark": "Remark",
                    }
                )
                remark_df.to_excel(
                    writer,
                    sheet_name=safe_sheet_name("复测备注", used_sheets),
                    index=False,
                )
            pd.DataFrame([{"备注": OUTPUT_FILE_FOOTER_LINE}]).to_excel(
                writer,
                sheet_name=safe_sheet_name("备注", used_sheets),
                index=False,
            )
        written.append(str(wide_path))

    if fmt in {"long", "both"}:
        if long_path is None:
            raise ValueError("long_path required for long/both output")
        long_df = build_long_format_df(
            df=df,
            bql_mode=str((config or {}).get("bql_handling", "keep_text")).lower(),
            lloq_value=lloq_preset,
        )
        used_long_sheets: Set[str] = set()
        routes_long = sorted(
            {str(r).strip() for r in long_df["Route"].dropna().unique() if str(r).strip()},
            key=lambda x: (x.lower(), x),
        )
        with pd.ExcelWriter(long_path, engine="openpyxl") as long_writer:
            if not routes_long:
                long_df.to_excel(
                    long_writer,
                    sheet_name=safe_sheet_name("Long_Data", used_long_sheets),
                    index=False,
                )
            else:
                for route in routes_long:
                    sub = long_df[long_df["Route"].astype(str).str.strip() == route]
                    sheet_nm = safe_sheet_name(route, used_long_sheets)
                    sub.to_excel(long_writer, sheet_name=sheet_nm, index=False)
        log_line(
            logs,
            f"长表已保存: {long_path}（{len(routes_long) or 1} 个工作表，按给药途径分表）",
            logger,
        )
        written.append(str(long_path))

    return written, bad


def _extract_winnonlin_params_only_workbook(
    *,
    output_excel_path: str,
    config: Dict[str, Any],
    route_param_files: Dict[str, str],
    fmt: str,
    logger: LogFn,
) -> Tuple[str, List[str], Path]:
    """
    Build a *report-style* workbook (one sheet per route) from WinNonlin Final Parameters only.

    Returns ``(path_for_gui_statusbar, logs, log_path)``.
    """
    logs: List[str] = []
    log_line(logs, "模式：仅 WinNonlin 参数提取（无 Raw Data、无浓度表、无样品名解析）。", logger)

    if fmt == "long":
        log_line(
            logs,
            "INFO: 未选择 Raw Data 时无法生成长表；已改为输出与「For Report」一致的参数汇总表（宽表样式）。",
            logger,
        )

    keys_sorted = sorted(route_param_files.keys(), key=lambda x: str(x).upper())
    first_param_path = Path(route_param_files[keys_sorted[0]]).expanduser()

    first_out_line = first_nonempty_line_from_path_field(str(output_excel_path or ""))
    raw_output_stem = ""
    if first_out_line:
        outp = Path(first_out_line).expanduser()
        base_parent = outp.parent
        raw_output_stem = outp.stem
    else:
        base_parent = first_param_path.parent
        raw_output_stem = "WinNonlin_Params_Report"

    base_parent.mkdir(parents=True, exist_ok=True)

    user_stem = normalize_output_stem_for_repeat(raw_output_stem, None)
    if not user_stem.strip():
        user_stem = sanitize_windows_filename_stem(raw_output_stem) or "WinNonlin_Params_Report"

    wide_path = base_parent / f"{user_stem}{_SUFFIX_REPORT}.xlsx"
    used_sheets: Set[str] = set()

    with pd.ExcelWriter(wide_path, engine="openpyxl") as writer:
        for route in keys_sorted:
            pth = route_param_files[route]
            p_resolved = Path(str(pth).strip()).expanduser()
            log_line(logs, f"读取 WinNonlin 参数：途径 {route} → {p_resolved}", logger)
            by_animal = parse_winnonlin_params(
                str(p_resolved),
                str(route),
                [],
                logs,
                logger,
                config=config,
                params_only=True,
            )
            animal_cols = sorted(by_animal.keys())
            time_col = "Time (h)"
            stat_cols = ["Mean", "SD", "CV%"]
            note = "（仅 WinNonlin 参数汇总，无浓度数据）"
            stub = pd.DataFrame(
                [{time_col: note, **{c: "" for c in stat_cols}, **{ac: "" for ac in animal_cols}}]
            )
            table = append_winnonlin_rows_to_table(
                stub,
                str(route),
                str(p_resolved),
                logs,
                logger,
                config=config,
                preparsed_by_animal=by_animal,
            )
            sheet_name = safe_sheet_name(f"Params_{route}", used_sheets)
            pd.DataFrame([{"Route": f"Route: {route}"}]).to_excel(
                writer, sheet_name=sheet_name, index=False, header=False, startrow=0
            )
            table.to_excel(writer, sheet_name=sheet_name, index=False, startrow=1)

        pd.DataFrame([{"备注": OUTPUT_FILE_FOOTER_LINE}]).to_excel(
            writer,
            sheet_name=safe_sheet_name("备注", used_sheets),
            index=False,
        )

    log_line(logs, f"仅参数提取完成。输出: {wide_path}", logger)
    display_path = str(base_parent / f"{user_stem}.xlsx")
    log_path = base_parent / f"{user_stem}_params_only.log.txt"
    return display_path, logs, log_path


def extract_pk_data(
    input_excel_path: str,
    output_excel_path: str,
    config: Optional[Dict[str, Any]] = None,
    logger: LogFn = None,
    params_by_route: Optional[Dict[str, str]] = None,
    output_format: Optional[str] = None,
    winnonlin_iv_path: Optional[str] = None,
    winnonlin_po_path: Optional[str] = None,
    config_path: Optional[str] = None,
    animal_mapping_file: Optional[str] = None,
) -> Tuple[str, int]:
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

    fmt = str(output_format or config.get("default_output_format", "wide")).lower()
    if fmt not in {"wide", "long", "both"}:
        fmt = "wide"

    logs: List[str] = []
    route_param_files = resolve_params_by_route(params_by_route, winnonlin_iv_path, winnonlin_po_path)
    inp_line = first_nonempty_line_from_path_field(str(input_excel_path or ""))

    if not inp_line:
        if route_param_files:
            display_path, logs, log_path = _extract_winnonlin_params_only_workbook(
                output_excel_path=str(output_excel_path or ""),
                config=config or {},
                route_param_files=dict(route_param_files),
                fmt=fmt,
                logger=logger,
            )
            log_line(logs, f"Log saved to: {log_path}", logger)
            log_text = "\n".join(logs)
            if log_text:
                log_text = log_text + "\n" + OUTPUT_FILE_FOOTER_LINE
            else:
                log_text = OUTPUT_FILE_FOOTER_LINE
            log_path.write_text(log_text, encoding="utf-8")
            return display_path, 0
        raise ValueError(
            "请选择 Raw Data 输入文件，或在列表中至少添加一个 WinNonlin 参数文件以使用「仅参数提取」模式。"
        )

    input_path = Path(inp_line).expanduser()
    if not input_path.exists():
        raise FileNotFoundError(f"Input not found: {input_path}")

    first_out_line = first_nonempty_line_from_path_field(str(output_excel_path or ""))
    raw_output_stem = ""
    if first_out_line:
        outp = Path(first_out_line).expanduser()
        base_parent = outp.parent
        raw_output_stem = outp.stem
    else:
        base_parent = input_path.parent
    base_parent.mkdir(parents=True, exist_ok=True)
    log_path = base_parent / f"{input_path.stem}.log.txt"

    log_line(logs, f"Input file: {input_path}", logger)

    if fmt != "long":
        for r_key, pth in sorted(route_param_files.items()):
            log_line(logs, f"WinNonlin {r_key} params file: {Path(pth)}", logger)

    xl = pd.ExcelFile(input_path)
    raw_sheet = select_raw_data_sheet(xl)
    log_line(logs, f"Selected raw sheet: '{raw_sheet}'.", logger)

    df = pd.read_excel(xl, sheet_name=raw_sheet)
    log_line(logs, f"Raw rows loaded: {len(df)}.", logger)

    sample_name_col = find_column(df.columns, ["Sample Name"])
    analyte_peak_col = find_column(df.columns, ["Analyte Peak Name"])
    sample_type_col = find_column(df.columns, ["Sample Type"])
    use_record_col = find_use_record_column(df.columns)
    record_modified_col = find_column(df.columns, ["Record Modified"])
    dilution_col = find_dilution_factor_column(df.columns)
    nominal_col = find_nominal_concentration_column(df.columns)

    if not sample_name_col:
        raise ValueError("Sample Name column not found.")

    log_line(logs, f"Resolved Use Record column: {use_record_col or '(not found)'}", logger)
    log_line(logs, f"Resolved Nominal Concentration column: {nominal_col or '(not found)'}", logger)
    log_line(logs, f"Resolved Dilution Factor column: {dilution_col or '(not found)'}", logger)
    log_line(logs, f"Resolved Analyte Peak Name column: {analyte_peak_col or '(not found)'}", logger)

    skip_bql = False
    lloq_preset: Optional[float] = None

    if nominal_col is None:
        skip_bql = True
        log_line(
            logs,
            "ERROR: Nominal Concentration column not found. Cannot compute LLOQ; BQL determination skipped. Manual review required.",
            logger,
        )
    elif sample_type_col is None:
        skip_bql = True
        log_line(
            logs,
            "ERROR: Sample Type column not found. Cannot identify standards for LLOQ; BQL determination skipped. Manual review required.",
            logger,
        )
    else:
        lloq_preset, lloq_msgs = compute_lloq_from_standards(df, sample_type_col, use_record_col, nominal_col)
        for m in lloq_msgs:
            log_line(logs, m, logger)
        if lloq_preset is None:
            skip_bql = True
            log_line(logs, "ERROR: LLOQ_Preset could not be computed. BQL determination skipped. Manual review required.", logger)
        else:
            log_line(logs, f"LLOQ_Preset: {lloq_preset}", logger)

    if sample_type_col:
        before = len(df)
        df = df[df[sample_type_col].astype(str).str.strip().str.lower() == "unknown"].copy()
        log_line(logs, f"Unknown rows after sample type filter: {before} -> {len(df)}.", logger)

    if use_record_col:
        before = len(df)
        use_raw = df[use_record_col]
        use_num = pd.to_numeric(use_raw, errors="coerce")
        use_str = use_raw.astype(str).str.strip().str.lower()
        drop_mask = (use_num == 0) | use_str.isin({"0", "0.0"})
        df = df[~drop_mask].copy()
        log_line(logs, f"Use Record filter (drop only 0): {before} -> {len(df)}.", logger)

    if not analyte_peak_col:
        log_line(
            logs,
            "信息：未找到 Analyte Peak Name 列，无法按分析物拆分；使用单一输出前缀。",
            logger,
        )

    analyte_uniq: Optional[List[str]] = None
    if analyte_peak_col and analyte_peak_col in df.columns:
        ap_ser = df[analyte_peak_col].astype(str).str.strip()
        nonempty_ap = ap_ser.ne("") & ~ap_ser.str.lower().eq("nan")
        if nonempty_ap.any():
            analyte_uniq = sorted(ap_ser.loc[nonempty_ap].unique(), key=lambda x: str(x).lower())

    if first_out_line:
        user_stem = normalize_output_stem_for_repeat(raw_output_stem, analyte_uniq)
        if not user_stem.strip():
            user_stem = sanitize_windows_filename_stem(raw_output_stem) or "output"
    else:
        user_stem = ""

    jobs = build_analyte_export_jobs(df, analyte_peak_col, user_stem, logs, logger)

    log_line(
        logs,
        f"输出格式：{fmt}（wide=宽表报告 → *{_SUFFIX_REPORT}.xlsx；"
        f"long=WinNonlin 长表 → *{_SUFFIX_WINNONLIN}.xlsx；both=两者各一）",
        logger,
    )

    route_param_files_wide: Dict[str, str] = dict(route_param_files)
    if fmt == "long":
        route_param_files_wide = {}
        log_line(
            logs,
            "INFO: 仅长表模式：不生成宽表，且不追加 WinNonlin Final Parameters。",
            logger,
        )

    written_paths: List[str] = []
    unparseable_total = 0
    for idx, (df_slice, stem_part) in enumerate(jobs):
        if df_slice.empty:
            log_line(logs, f"SKIP: 分析物导出任务 {idx + 1} 无数据（stem={stem_part}）。", logger)
            continue
        log_line(logs, f"--- 导出片段 {idx + 1}/{len(jobs)}：{stem_part}（{len(df_slice)} 行）---", logger)
        wide_p: Optional[Path] = None
        long_p: Optional[Path] = None
        if fmt in {"wide", "both"}:
            wide_p = base_parent / f"{stem_part}{_SUFFIX_REPORT}.xlsx"
        if fmt in {"long", "both"}:
            long_p = base_parent / f"{stem_part}{_SUFFIX_WINNONLIN}.xlsx"
        chunk_paths, n_bad = _write_pk_outputs_for_df(
            df_slice,
            wide_path=wide_p,
            long_path=long_p,
            fmt=fmt,
            sample_name_col=sample_name_col,
            record_modified_col=record_modified_col,
            dilution_col=dilution_col,
            sample_type_col=sample_type_col,
            config=config or {},
            route_param_files=route_param_files_wide,
            logs=logs,
            logger=logger,
            skip_bql=skip_bql,
            lloq_preset=lloq_preset,
        )
        written_paths.extend(chunk_paths)
        unparseable_total += n_bad

    if not written_paths:
        raise ValueError("No output files written (all analyte slices empty after filters).")

    if len(written_paths) == 1:
        log_line(logs, f"提取完成。输出: {written_paths[0]}", logger)
    else:
        log_line(
            logs,
            "提取完成。输出文件（"
            + str(len(written_paths))
            + " 个）：\n"
            + "\n".join(written_paths),
            logger,
        )
    log_line(logs, f"Log saved to: {log_path}", logger)

    log_text = "\n".join(logs)
    if log_text:
        log_text = log_text + "\n" + OUTPUT_FILE_FOOTER_LINE
    else:
        log_text = OUTPUT_FILE_FOOTER_LINE
    log_path.write_text(log_text, encoding="utf-8")

    if first_out_line:
        return str(base_parent / f"{user_stem}.xlsx"), unparseable_total
    return written_paths[0], unparseable_total
