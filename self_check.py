#!/usr/bin/env python3
"""PK 数据提取器打包前自检：核心解析、配置、BQL、长表列名、输出路径后缀、依赖版本。"""

from __future__ import annotations

import copy
import sys
import traceback
from pathlib import Path
from typing import Any, Callable, List, Tuple

# 项目根目录加入 path（与打包前在仓库根目录运行一致）
_ROOT = Path(__file__).resolve().parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))


def _fail(msg: str) -> None:
    raise AssertionError(msg)


def _run(name: str, fn: Callable[[], None], failures: List[Tuple[str, str]]) -> None:
    try:
        fn()
        print(f"  [通过] {name}")
    except Exception as exc:  # noqa: BLE001 — 自检需捕获所有异常并汇总
        tb = traceback.format_exc()
        failures.append((name, f"{exc}\n{tb}"))
        print(f"  [失败] {name}")
        print(tb)


def test_sample_name_parsing() -> None:
    from pk_automation.extraction.sample_names import parse_sample_name
    from pk_automation.config_manager import DEFAULT_CONFIG

    naming = copy.deepcopy(DEFAULT_CONFIG["naming"])
    cfg: dict[str, Any] = {"naming": naming}

    # 标准五段：化合物_途径_时间_组织_动物
    s1 = "Drug_IV_24h_plasma_Rat1"
    r1 = parse_sample_name(s1, cfg)
    if r1.get("source") != "config":
        _fail(f"标准格式应走 config 解析: {s1!r} -> {r1}")
    if r1.get("route") != "IV" or r1.get("time") != 24.0:
        _fail(f"标准格式 route/time 错误: {r1}")
    if r1.get("animal") != "Rat1" or r1.get("tissue") != "plasma":
        _fail(f"标准格式 animal/tissue 错误: {r1}")
    print(f"    标准格式 {s1!r} -> route={r1.get('route')}, time={r1.get('time')}, "
          f"tissue={r1.get('tissue')}, animal={r1.get('animal')}")

    # 稀释/复测后缀（动物段）
    s2 = "Drug_PO_24h_plasma_Rat3-d/2"
    r2 = parse_sample_name(s2, cfg)
    if r2.get("animal") != "Rat3":
        _fail(f"稀释后缀应剥离为 Rat3: {s2!r} -> {r2}")
    if r2.get("repeat_tier", 0) < 1:
        _fail(f"稀释复测应提高 repeat_tier: {r2}")
    print(f"    稀释后缀 {s2!r} -> animal={r2.get('animal')}, repeat_tier={r2.get('repeat_tier')}")

    # 稀释写在整串末尾（任一段）：compound_route_time_animal_tissue
    naming_tail = copy.deepcopy(naming)
    naming_tail["field_order"] = ["compound", "route", "time", "animal", "tissue"]
    s2b = "Drug_PO_24h_Rat3_plasma-d/2"
    r2b = parse_sample_name(s2b, {**cfg, "naming": naming_tail})
    if r2b.get("tissue") != "plasma" or r2b.get("animal") != "Rat3":
        _fail(f"整串末尾稀释应剥离: {s2b!r} -> {r2b}")
    print(f"    末尾稀释 {s2b!r} -> tissue={r2b.get('tissue')}, animal={r2b.get('animal')}")

    # 时间点字段内含空格：24 h
    s3 = "Drug_PO_24 h_plasma_M1"
    r3 = parse_sample_name(s3, cfg)
    if abs(float(r3.get("time", -1)) - 24.0) > 1e-9:
        _fail(f"时间点含空格应解析为 24h: {s3!r} -> {r3}")
    print(f"    时间含空格 {s3!r} -> time={r3.get('time')}, animal={r3.get('animal')}")


def test_default_config_pk_params() -> None:
    from pk_automation.config_manager import DEFAULT_CONFIG
    from pk_automation.winnonlin_params import DEFAULT_IV_PARAM_STRINGS, DEFAULT_NON_IV_PARAM_STRINGS

    cfg = copy.deepcopy(DEFAULT_CONFIG)
    pk = cfg.get("pk_params_display")
    if not isinstance(pk, dict):
        _fail("DEFAULT_CONFIG['pk_params_display'] 应为 dict")
    if "IV" not in pk or "PO" not in pk:
        _fail("pk_params_display 应包含 IV 与 PO")
    iv_params = pk["IV"].get("params", [])
    po_params = pk["PO"].get("params", [])
    if iv_params != list(DEFAULT_IV_PARAM_STRINGS):
        _fail(f"IV 默认参数列表与 winnonlin_params 不一致: {iv_params[:3]}...")
    if po_params != list(DEFAULT_NON_IV_PARAM_STRINGS):
        _fail(f"PO 默认参数列表与 winnonlin_params 不一致: {po_params[:3]}...")
    print(f"    IV 参数数={len(iv_params)}, PO 参数数={len(po_params)}; 与内置默认一致。")


def test_bql_modes() -> None:
    from pk_automation.extraction.bql_format import apply_bql_policy

    lloq = 10.0
    if apply_bql_policy(1.0, True, lloq, "keep_text") != "BQL":
        _fail("keep_text + BQL 应输出 BQL 文本")
    if apply_bql_policy(1.0, True, lloq, "half_lloq") != 5.0:
        _fail("half_lloq 应为 LLOQ/2")
    if apply_bql_policy(1.0, True, lloq, "zero") != 0.0:
        _fail("zero 应为 0.0")
    if apply_bql_policy(3.0, False, lloq, "zero") != 3.0:
        _fail("非 BQL 应保留原浓度")
    print("    keep_text -> BQL; half_lloq -> 5.0; zero -> 0.0; 非BQL -> 原值")


def test_long_format_columns() -> None:
    import pandas as pd
    from pk_automation.extraction.bql_format import build_long_format_df

    df = pd.DataFrame(
        {
            "AnimalID": ["A1", "A2"],
            "Time_h": [1.0, 2.0],
            "FinalConc": [1.23, "BQL"],
            "Route": ["IV", "IV"],
            "Tissue": ["plasma", "plasma"],
            "DilutionFactor": [1.0, 1.0],
            "_retest_remark": ["", ""],
        }
    )
    long_df = build_long_format_df(df, bql_mode="keep_text", lloq_value=0.5)
    required = {"Animal ID", "Time", "Concentration", "Route", "Tissue", "BQL Flag"}
    cols = set(long_df.columns)
    missing = required - cols
    if missing:
        _fail(f"长表缺少列: {missing}; 实际列={cols}")
    print(f"    长表列: {list(long_df.columns)}")


def test_output_suffix() -> None:
    from pk_automation.extraction.filenames import insert_suffix_before_extension

    r = insert_suffix_before_extension("study1.xlsx", "_report")
    if r != "study1_report.xlsx":
        _fail(f"_report 后缀期望 study1_report.xlsx，得到 {r!r}")
    w = insert_suffix_before_extension("result.xlsx", "_winnonlin")
    if w != "result_winnonlin.xlsx":
        _fail(f"_winnonlin 后缀期望 result_winnonlin.xlsx，得到 {w!r}")
    p = insert_suffix_before_extension(str(Path("C:/out/dir/study.xlsx")), "_report")
    if not p.replace("\\", "/").endswith("dir/study_report.xlsx"):
        _fail(f"带目录路径后缀错误: {p!r}")
    print(f"    _report: {r!r}; _winnonlin: {w!r}; 含父路径: ...{Path(p).name!r}")


def test_output_path_multiline_and_stem_normalize() -> None:
    from pathlib import Path

    from pk_automation.extraction.filenames import (
        first_nonempty_line_from_path_field,
        normalize_output_stem_for_repeat,
    )

    a = r"D:\LYM\test\PK_Data_Extracted_MMAE-1_report.xlsx"
    b = r"D:\LYM\test\PK_Data_Extracted_HC10-062-3_report.xlsx"
    multi = a + "\n" + b
    if first_nonempty_line_from_path_field(multi) != a:
        _fail(f"多行路径应取首行: {multi!r}")
    if Path(multi).stem == Path(a).stem:
        _fail("含换行的整串不应与首行路径解析为相同 stem（需用首行逻辑）")
    raw_stem = Path(a).stem
    if raw_stem != "PK_Data_Extracted_MMAE-1_report":
        _fail(f"单路径 stem 预期含 _report: {raw_stem!r}")
    u = ["MMAE-1", "HC10-062-3"]
    norm = normalize_output_stem_for_repeat(raw_stem, u)
    if norm != "PK_Data_Extracted":
        _fail(f"规范化后应回到基础 stem（去掉 _report 与尾部分析物）: {norm!r}")
    if normalize_output_stem_for_repeat("my_report", None) != "my_report":
        _fail("单段 *report 不应误剥（避免 my_report→my）")
    print("    多行→首行；上一-run 的 *_analyte_report 可恢复为 PK_Data_Extracted")


def test_dependencies() -> None:
    import importlib

    mods = ["PySide6", "pandas", "openpyxl", "numpy"]
    for m in mods:
        mod = importlib.import_module(m)
        ver = getattr(mod, "__version__", None)
        print(f"    {m}: {ver}")


def main() -> int:
    print("PK Data Extractor — 自检开始\n")
    failures: List[Tuple[str, str]] = []

    print("1. 模拟样品名解析")
    _run("样品名解析", test_sample_name_parsing, failures)

    print("\n2. 模拟配置加载（DEFAULT_CONFIG / pk_params_display）")
    _run("默认配置 IV/PO", test_default_config_pk_params, failures)

    print("\n3. 模拟 BQL 处理（keep_text / half_lloq / zero）")
    _run("BQL 策略", test_bql_modes, failures)

    print("\n4. 模拟长格式输出列名")
    _run("长表列名", test_long_format_columns, failures)

    print("\n5. 报告输出路径后缀（insert_suffix_before_extension）")
    _run("路径后缀", test_output_suffix, failures)

    print("\n6. 多分析物再次提取：输出框多行路径与 stem 规范化")
    _run("多行输出路径与 stem", test_output_path_multiline_and_stem_normalize, failures)

    print("\n7. 依赖库版本与导入")
    _run("依赖导入", test_dependencies, failures)

    print()
    if failures:
        print("======== 结果: 失败 ========")
        for title, detail in failures:
            print(f"\n--- {title} ---\n{detail}")
        return 1
    print("======== 结果: 全部通过 ========")
    return 0


if __name__ == "__main__":
    sys.exit(main())
