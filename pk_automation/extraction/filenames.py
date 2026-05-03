"""Output path stem resolution from raw data columns (Windows-safe names)."""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

import pandas as pd

from pk_automation.extraction.logging_utils import LogFn, log_line

_DEFAULT_GUI_OUTPUT_STEMS = frozenset({"pk_data_extracted", ""})


def first_nonempty_line_from_path_field(text: str) -> str:
    """Use only the first non-empty line when the GUI/return value contains multiple paths."""
    s = str(text or "").replace("\r\n", "\n")
    for ln in s.split("\n"):
        t = ln.strip()
        if t:
            return t
    return ""


def normalize_output_stem_for_repeat(
    stem: str,
    analyte_peak_uniques: Optional[Sequence[str]] = None,
) -> str:
    """
    Recover stable user stem after a prior run wrote per-analyte filenames or ``_report``/``_winnonlin``.

    Avoid stripping ``*_report`` from single-token stems like ``my_report`` (requires ``_`` in the part
    left after removing our mode suffixes).
    """
    s = str(stem or "").strip()
    if not s:
        return ""
    changed = True
    while changed:
        changed = False
        for suf in ("_report", "_winnonlin"):
            if s.endswith(suf):
                base = s[: -len(suf)]
                if "_" in base:
                    s = base
                    changed = True
                break
    if analyte_peak_uniques:
        scored: List[Tuple[int, str]] = []
        for a in analyte_peak_uniques:
            a_safe = sanitize_windows_filename_stem(str(a)) or ""
            if a_safe and s.endswith("_" + a_safe):
                scored.append((len(a_safe), a_safe))
        if scored:
            _, a_safe = max(scored, key=lambda t: t[0])
            s = s[: -(len(a_safe) + 1)]
    return s


def insert_suffix_before_extension(path_str: str, suffix: str) -> str:
    """
    Insert ``suffix`` immediately before the last file extension.

    Examples: ``study1.xlsx`` + ``_report`` → ``study1_report.xlsx``;
    paths with parents preserve the parent directory.
    """
    p = Path(path_str)
    if not p.name:
        raise ValueError("path must contain a file name")
    if p.suffix:
        new_name = f"{p.stem}{suffix}{p.suffix}"
    else:
        new_name = f"{p.name}{suffix}"
    return str(p.with_name(new_name))


def sanitize_windows_filename_stem(stem: str) -> str:
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", str(stem))
    s = re.sub(r"\s+", " ", s).strip(" .")
    if len(s) > 200:
        s = s[:200].rstrip(" .")
    return s


def resolve_output_stem_from_analyte_peak_name(
    peak_names: pd.Series,
    logs: List[str],
    logger: LogFn,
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

    safe = sanitize_windows_filename_stem(chosen)
    if safe != chosen:
        log_line(logs, f"信息：输出文件名已清理为「{safe}」。", logger)

    return safe if safe else None


def build_analyte_export_jobs(
    df: pd.DataFrame,
    analyte_peak_col: Optional[str],
    user_path_stem: str,
    logs: List[str],
    logger: LogFn,
) -> List[Tuple[pd.DataFrame, str]]:
    """
    Split unknown-sample dataframe by Analyte Peak Name when multiple analytes exist.

    Returns (dataframe_slice, filename_stem) where filename_stem has **no** ``_report`` /
    ``_winnonlin`` suffix yet (caller appends those + ``.xlsx``).

    - Single analyte + user chose default GUI stem → stem is sanitized analyte name.
    - Single analyte + user stem → ``user_path_stem`` (sanitized).
    - Multiple analytes → ``{user_stem}_{sanitized_analyte}`` per slice.
    """
    raw_u = user_path_stem.strip()
    safe_user = sanitize_windows_filename_stem(user_path_stem)
    if not safe_user:
        safe_user = "output" if raw_u else ""

    if not analyte_peak_col or analyte_peak_col not in df.columns:
        return [(df.copy(), safe_user or "output")]

    ap = df[analyte_peak_col].astype(str).str.strip()
    nonempty = ap.ne("") & ~ap.str.lower().eq("nan")
    if not nonempty.any():
        return [(df.copy(), safe_user or "output")]

    uniques = sorted(ap.loc[nonempty].unique(), key=lambda x: str(x).lower())
    if len(uniques) == 1:
        a = uniques[0]
        df_a = df.loc[ap.eq(a)].copy()
        use_analyte_as_stem = raw_u == "" or raw_u.lower() in _DEFAULT_GUI_OUTPUT_STEMS
        stem_part = (
            (sanitize_windows_filename_stem(str(a)) or safe_user or "output")
            if use_analyte_as_stem
            else (safe_user or "output")
        )
        return [(df_a, stem_part)]

    jobs: List[Tuple[pd.DataFrame, str]] = []
    for a in uniques:
        df_a = df.loc[ap.eq(a)].copy()
        if df_a.empty:
            continue
        a_safe = sanitize_windows_filename_stem(str(a)) or "analyte"
        if not raw_u:
            stem_part = a_safe
        else:
            base = safe_user or "output"
            stem_part = f"{base}_{a_safe}"
        jobs.append((df_a, stem_part))

    if not jobs:
        return [(df.copy(), safe_user or "output")]

    if len(jobs) > 1:
        log_line(
            logs,
            f"INFO: 检出 {len(jobs)} 个分析物，将分别输出文件（文件名前缀见各段日志）。",
            logger,
        )
    return jobs
