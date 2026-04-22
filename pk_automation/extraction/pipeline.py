from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Union

import numpy as np
import pandas as pd

from pk_automation.release_metadata import OUTPUT_FILE_FOOTER_LINE

from .config_api import _resolve_params_by_route, load_config
from .logging_utils import log_line
from .output_excel import (
    _build_long_format_df,
    _iter_excel_blocks_by_tissue_and_route,
    _safe_sheet_name,
    _write_route_block,
)
from .raw_data import (
    _coerce_numeric,
    _compute_lloq_from_standards,
    _find_column,
    _find_dilution_factor_column,
    _find_nominal_concentration_column,
    _find_use_record_column,
    _resolve_concentration_column,
    _resolve_output_stem_from_analyte_peak_name,
    _select_raw_data_sheet,
    get_output_path_for_analyte,
)
from .sample_parsing import parse_sample_name

_AnalyteCb = Optional[Callable[[str, int, int], None]]


def _analyte_mask(series: pd.Series, label: str) -> pd.Series:
    return series.map(lambda x: str(x).strip() == str(label).strip())


def _unique_analytes(ser: pd.Series) -> List[str]:
    s = ser.dropna()
    if s.empty:
        return []
    seen: set[str] = set()
    out: List[str] = []
    for v in s:
        k = str(v).strip()
        if not k or k.lower() == "nan":
            continue
        if k in seen:
            continue
        seen.add(k)
        out.append(k)
    out.sort(key=lambda t: (t.lower(), t))
    return out


def _initial_output_path(
    op_user: Optional[str],
    analyte: str,
    default_dir: Path,
    multiple_analytes: bool,
) -> Path:
    """多分析物时插名；单分析物且用户已给具体文件路径时保持路径不变（可能再由 stem 重命名）。"""
    o = (op_user or "").strip()
    if not multiple_analytes:
        if not o:
            return get_output_path_for_analyte(None, analyte, default_dir=default_dir)
        p = Path(o)
        s = o
        if s.endswith(("/", "\\")) or (p.exists() and p.is_dir()):
            return get_output_path_for_analyte(o, analyte, default_dir=default_dir)
        return p
    return get_output_path_for_analyte(o or None, analyte, default_dir=default_dir)


def _default_output_without_analyte_column(
    op_user: Optional[str], input_path: Path
) -> Path:
    o = (op_user or "").strip()
    if o:
        return Path(o)
    return input_path.parent / f"{input_path.stem}_PK_extracted.xlsx"


def _process_one_extraction(
    df: pd.DataFrame,
    *,
    output_path: Path,
    logs: List[str],
    logger: Any,
    config: Optional[Dict[str, Any]],
    sample_name_col: str,
    analyte_peak_col: Optional[str],
    sample_type_col: Optional[str],
    use_record_col: Optional[str],
    record_modified_col: Optional[str],
    dilution_col: Optional[str],
    nominal_col: Optional[str],
    route_param_files: Dict[str, str],
    output_format: Optional[str],
    apply_analyte_stem_renaming: bool,
) -> Path:
    """单次完整提取，返回主宽表 .xlsx 路径；不写入 .log 文件。"""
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
        lloq_preset, lloq_msgs = _compute_lloq_from_standards(
            df, sample_type_col, use_record_col, nominal_col
        )
        for m in lloq_msgs:
            log_line(logs, m, logger)
        if lloq_preset is None:
            skip_bql = True
            log_line(
                logs,
                "ERROR: LLOQ_Preset could not be computed. BQL determination skipped. Manual review required.",
                logger,
            )
        else:
            log_line(logs, f"LLOQ_Preset: {lloq_preset}", logger)
    if sample_type_col:
        before = len(df)
        df = df[df[sample_type_col].astype(str).str.strip().str.lower() == "unknown"].copy()
        log_line(
            logs,
            f"Unknown rows after sample type filter: {before} -> {len(df)}.",
            logger,
        )
    if use_record_col:
        before = len(df)
        use_raw = df[use_record_col]
        use_num = pd.to_numeric(use_raw, errors="coerce")
        use_str = use_raw.astype(str).str.strip().str.lower()
        drop_mask = (use_num == 0) | use_str.isin({"0", "0.0"})
        df = df[~drop_mask].copy()
        log_line(
            logs,
            f"Use Record filter (drop only 0): {before} -> {len(df)}.",
            logger,
        )
    if apply_analyte_stem_renaming and analyte_peak_col:
        stem = _resolve_output_stem_from_analyte_peak_name(
            df[analyte_peak_col], logs, logger
        )
        if stem:
            new_out = output_path.parent / f"{stem}.xlsx"
            if new_out.resolve() != output_path.resolve():
                log_line(
                    logs,
                    f"INFO: Output file set to '{new_out.name}' (from Analyte Peak Name).",
                    logger,
                )
            output_path = new_out
    elif apply_analyte_stem_renaming and not analyte_peak_col:
        log_line(
            logs,
            "信息：未找到 Analyte Peak Name 列，无法自动命名输出文件，仍使用已指定的输出路径。",
            logger,
        )
    conc_col = _resolve_concentration_column(df.columns)
    log_line(logs, f"Using concentration column: {conc_col}", logger)
    conc_text = df[conc_col].astype(str).str.strip()
    no_peak_mask = conc_text.str.contains(
        r"\bno\s*peak\b", case=False, regex=True, na=False
    )
    conc_num = _coerce_numeric(df[conc_col])
    if dilution_col is None:
        log_line(
            logs,
            "INFO: Dilution Factor column not found; using 1.0 for all samples.",
            logger,
        )
        dilution = pd.Series(1.0, index=df.index)
    else:
        dilution = pd.to_numeric(
            df[dilution_col].astype(str).str.strip(), errors="coerce"
        )
    invalid_dil = dilution.isna() | (dilution <= 0) | np.isinf(dilution)
    if invalid_dil.any():
        for idx in df.index[invalid_dil.to_numpy()]:
            sn = (
                df.at[idx, sample_name_col] if sample_name_col in df.columns else idx
            )
            log_line(
                logs,
                f"WARNING: Invalid dilution factor for sample '{sn}' (row index {idx}); using 1.0. Manual review recommended.",
                logger,
            )
        dilution = dilution.copy()
        dilution.loc[invalid_dil] = 1.0
    log_line(
        logs,
        "信息：最终浓度为 Calculated Concentration 原值，未再除以稀释因子；"
        "BQL 判断基于该原值。稀释因子仅作校验与日志记录。",
        logger,
    )
    df["FinalConc"] = conc_num.astype(object)
    if sample_type_col:
        is_unknown = (
            df[sample_type_col].astype(str).str.strip().str.lower() == "unknown"
        )
    else:
        is_unknown = pd.Series(True, index=df.index)
    bql_count = 0
    if (not skip_bql) and (lloq_preset is not None):
        no_peak_bql_mask = no_peak_mask & is_unknown
        df.loc[no_peak_bql_mask, "FinalConc"] = "BQL"
        no_peak_still = no_peak_mask & ~no_peak_bql_mask
        df.loc[no_peak_still, "FinalConc"] = "No Peak"
    else:
        no_peak_bql_mask = pd.Series(False, index=df.index)
        df.loc[no_peak_mask, "FinalConc"] = "No Peak"
    n_np = int(no_peak_mask.sum())
    n_np_bql = int(no_peak_bql_mask.sum())
    log_line(
        logs,
        f"'No Peak' in calculated concentration: {n_np} row(s); BQL: {n_np_bql}, text 'No Peak': {n_np - n_np_bql}.",
        logger,
    )
    if (not skip_bql) and (lloq_preset is not None):
        bql_mask = (
            is_unknown
            & (~no_peak_mask)
            & conc_num.notna()
            & np.isfinite(conc_num.to_numpy(dtype=float, copy=False))
            & (conc_num < lloq_preset)
        )
        df.loc[bql_mask, "FinalConc"] = "BQL"
        bql_count = int(bql_mask.sum() + no_peak_bql_mask.sum())
        log_line(
            logs,
            f"Rows marked BQL (numeric < LLOQ + No Peak unknown): {bql_count}.",
            logger,
        )
    elif skip_bql:
        log_line(logs, "BQL determination skipped (see errors above).", logger)
    df["_orig_sample_name"] = df[sample_name_col].astype(str)
    parsed = df[sample_name_col].apply(
        lambda x: parse_sample_name(x, config=config)
    )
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
    bad = (df["Route"].isna() | df["Time_h"].isna() | df["AnimalID"].isna()).sum()
    fallback_hits = (df["ParseSource"].astype(str) == "legacy").sum()
    log_line(logs, f"Rows with unparseable names: {int(bad)}.", logger)
    if fallback_hits:
        log_line(
            logs,
            f"信息：样品名解析命中旧版fallback {int(fallback_hits)} 行。",
            logger,
        )
    df = df.dropna(subset=["Route", "Time_h", "AnimalID"]).copy()
    df["Route"] = df["Route"].astype(str).str.upper().str.strip()
    df["Tissue"] = (
        df["Tissue"]
        .astype(str)
        .str.strip()
        .replace({"": np.nan})
        .fillna(
            str((config or {}).get("naming", {}).get("tissue_default", "plasma"))
        )
    )
    if "RepeatTier" not in df.columns:
        df["RepeatTier"] = 0
    else:
        df["RepeatTier"] = (
            pd.to_numeric(df["RepeatTier"], errors="coerce")
            .fillna(0)
            .astype(int)
        )
    df["_row"] = np.arange(len(df))
    if record_modified_col:
        df["_rm"] = pd.to_datetime(df[record_modified_col], errors="coerce")
        df = df.sort_values(
            ["Tissue", "Route", "Time_h", "AnimalID", "RepeatTier", "_rm", "_row"],
            kind="mergesort",
        )
    else:
        df = df.sort_values(
            ["Tissue", "Route", "Time_h", "AnimalID", "RepeatTier", "_row"],
            kind="mergesort",
        )
    for (_t, _r, _time, _a), g in df.groupby(
        ["Tissue", "Route", "Time_h", "AnimalID"],
        sort=False,
    ):
        if len(g) <= 1:
            continue
        win = g.iloc[-1]
        wn = str(win.get("_orig_sample_name", win.get(sample_name_col, "")))
        for __, row in g.iloc[:-1].iterrows():
            ln = str(
                row.get("_orig_sample_name", row.get(sample_name_col, ""))
            )
            log_line(logs, f"样品 {ln} 被复测样品 {wn} 覆盖", logger)
    df = (
        df.groupby(["Tissue", "Route", "Time_h", "AnimalID"], as_index=False)
        .tail(1)
        .copy()
    )
    log_line(logs, f"Rows kept after deduplication: {len(df)}.", logger)
    used_sheets: set[str] = set()
    excel_blocks = _iter_excel_blocks_by_tissue_and_route(df)
    with pd.ExcelWriter(output_path, engine="openpyxl") as writer:
        for sheet_base, route, sub in excel_blocks:
            if sub.empty:
                continue
            sheet_name = _safe_sheet_name(sheet_base, used_sheets)
            wn_path = route_param_files.get(str(route).upper().strip())
            t_show = (
                str(sub["Tissue"].iloc[0])
                if "Tissue" in sub.columns and len(sub)
                else "?"
            )
            log_line(
                logs,
                f"工作表 '{sheet_name}'：途径={route!r}，组织(示例)={t_show!r}，行数={len(sub)}。",
                logger,
            )
            _write_route_block(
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
        pd.DataFrame([{"备注": OUTPUT_FILE_FOOTER_LINE}]).to_excel(
            writer,
            sheet_name=_safe_sheet_name("备注", used_sheets),
            index=False,
        )
    fmt = str(
        output_format or (config or {}).get("default_output_format", "wide")
    ).lower()
    if fmt in {"long", "both"}:
        long_df = _build_long_format_df(
            df=df,
            bql_mode=str(
                (config or {}).get("bql_handling", "keep_text")
            ).lower(),
            lloq_value=lloq_preset,
        )
        long_output_path = output_path.with_name(
            f"{output_path.stem}_long.xlsx"
        )
        with pd.ExcelWriter(long_output_path, engine="openpyxl") as long_writer:
            long_df.to_excel(
                long_writer, sheet_name="All_Data_Long", index=False
            )
        log_line(
            logs,
            f"Long format output saved to: {long_output_path}",
            logger,
        )
    log_line(
        logs,
        f"Extraction completed. Output saved to: {output_path}",
        logger,
    )
    return output_path


def _finalize_combined_log(logs: List[str]) -> str:
    log_text = "\n".join(logs)
    if log_text:
        return log_text + "\n" + OUTPUT_FILE_FOOTER_LINE
    return OUTPUT_FILE_FOOTER_LINE


def extract_pk_data(
    input_excel_path: str,
    output_excel_path: Optional[str] = None,
    config: Optional[Dict[str, Any]] = None,
    logger=None,
    params_by_route: Optional[Dict[str, str]] = None,
    output_format: Optional[str] = None,
    winnonlin_iv_path: Optional[str] = None,
    winnonlin_po_path: Optional[str] = None,
    config_path: Optional[str] = None,
    animal_mapping_file: Optional[str] = None,
    on_analyte_start: _AnalyteCb = None,
) -> Union[str, List[str]]:
    if config is None:
        cfg: Dict[str, Any] = load_config(config_path)
    else:
        cfg = dict(config)
    if animal_mapping_file:
        am_path = Path(animal_mapping_file)
        am_data = json.loads(am_path.read_text(encoding="utf-8-sig"))
        if not isinstance(am_data, dict):
            raise ValueError(
                "animal_mapping_file must contain a JSON object at the root."
            )
        cfg = dict(cfg)
        cfg["animal_id_mapping"] = {**(cfg.get("animal_id_mapping") or {}), **am_data}
    config = cfg

    logs: List[str] = []
    input_path = Path(input_excel_path)
    op_user = (output_excel_path or "").strip() or None
    if not input_path.exists():
        raise FileNotFoundError(f"Input not found: {input_path}")

    log_line(logs, f"Input file: {input_path}", logger)
    default_dir = input_path.parent
    xl = pd.ExcelFile(input_path)
    raw_sheet = _select_raw_data_sheet(xl)
    log_line(logs, f"Selected raw sheet: '{raw_sheet}'.", logger)
    df = pd.read_excel(xl, sheet_name=raw_sheet)
    log_line(logs, f"Raw rows loaded: {len(df)}.", logger)

    sample_name_col = _find_column(df.columns, ["Sample Name"])
    analyte_peak_col = _find_column(df.columns, ["Analyte Peak Name"])
    sample_type_col = _find_column(df.columns, ["Sample Type"])
    use_record_col = _find_use_record_column(df.columns)
    record_modified_col = _find_column(df.columns, ["Record Modified"])
    dilution_col = _find_dilution_factor_column(df.columns)
    nominal_col = _find_nominal_concentration_column(df.columns)
    if not sample_name_col:
        raise ValueError("Sample Name column not found.")
    log_line(
        logs,
        f"Resolved Use Record column: {use_record_col or '(not found)'}",
        logger,
    )
    log_line(
        logs,
        f"Resolved Nominal Concentration column: {nominal_col or '(not found)'}",
        logger,
    )
    log_line(
        logs,
        f"Resolved Dilution Factor column: {dilution_col or '(not found)'}",
        logger,
    )
    log_line(
        logs,
        f"Resolved Analyte Peak Name column: {analyte_peak_col or '(not found)'}",
        logger,
    )
    if not analyte_peak_col:
        out0 = _default_output_without_analyte_column(op_user, input_path)
        route_param_files = _resolve_params_by_route(
            params_by_route, winnonlin_iv_path, winnonlin_po_path
        )
        for r_key, pth in sorted(route_param_files.items()):
            log_line(
                logs,
                f"WinNonlin {r_key} params file: {Path(pth)}",
                logger,
            )
        final = _process_one_extraction(
            df,
            output_path=out0,
            logs=logs,
            logger=logger,
            config=config,
            sample_name_col=sample_name_col,
            analyte_peak_col=analyte_peak_col,
            sample_type_col=sample_type_col,
            use_record_col=use_record_col,
            record_modified_col=record_modified_col,
            dilution_col=dilution_col,
            nominal_col=nominal_col,
            route_param_files=route_param_files,
            output_format=output_format,
            apply_analyte_stem_renaming=True,
        )
        log_path = final.with_suffix(".log.txt")
        log_line(logs, f"Log saved to: {log_path}", logger)
        log_path.write_text(_finalize_combined_log(logs), encoding="utf-8")
        return str(final)
    analytes = _unique_analytes(df[analyte_peak_col])
    if not analytes:
        raise ValueError("未在 Analyte Peak Name 列找到任何非空分析物名称。")
    log_line(logs, f"信息：将处理分析物（已排序、去重）: {analytes}", logger)
    n_a = len(analytes)
    if n_a > 1:
        log_line(
            logs,
            "信息：存在多个分析物，将按分析物分别生成独立工作簿；为简化，已跳过 "
            "WinNonlin 终末参数追加。若需为某分析物追加参数，请对单分析物表单独运行。",
            logger,
        )
        route_param_files: Dict[str, str] = {}
    else:
        route_param_files = _resolve_params_by_route(
            params_by_route, winnonlin_iv_path, winnonlin_po_path
        )
        for r_key, pth in sorted(route_param_files.items()):
            log_line(
                logs,
                f"WinNonlin {r_key} params file: {Path(pth)}",
                logger,
            )
    n_skip = int(df[analyte_peak_col].isna().sum())
    if n_skip and n_a > 1:
        log_line(
            logs,
            f"信息：{n_skip} 行 Analyte Peak Name 为空，多分析物模式下已排除。",
            logger,
        )
    all_out: List[Path] = []
    for idx, a_name in enumerate(analytes, start=1):
        if on_analyte_start is not None:
            on_analyte_start(a_name, idx, n_a)
        log_line(
            logs,
            f"正在处理分析物: {a_name}（{idx}/{n_a}）",
            logger,
        )
        dfa = df.loc[_analyte_mask(df[analyte_peak_col], a_name)].copy()
        if dfa.empty:
            log_line(
                logs,
                f"警告：分析物「{a_name}」在筛选后无行，已跳过。",
                logger,
            )
            continue
        start_out = _initial_output_path(
            op_user, a_name, default_dir, n_a > 1
        )
        final_p = _process_one_extraction(
            dfa,
            output_path=start_out,
            logs=logs,
            logger=logger,
            config=config,
            sample_name_col=sample_name_col,
            analyte_peak_col=analyte_peak_col,
            sample_type_col=sample_type_col,
            use_record_col=use_record_col,
            record_modified_col=record_modified_col,
            dilution_col=dilution_col,
            nominal_col=nominal_col,
            route_param_files=route_param_files,
            output_format=output_format,
            apply_analyte_stem_renaming=(n_a == 1),
        )
        all_out.append(final_p)
    if not all_out:
        raise ValueError("所有分析物均无有效行，无输出。")
    if n_a == 1:
        log_path = all_out[0].with_suffix(".log.txt")
    else:
        log_path = input_path.parent / f"{input_path.stem}_pk_extraction.log.txt"
    log_line(logs, f"Log saved to: {log_path}", logger)
    log_path.write_text(_finalize_combined_log(logs), encoding="utf-8")
    if n_a == 1:
        return str(all_out[0])
    return [str(p) for p in all_out]
