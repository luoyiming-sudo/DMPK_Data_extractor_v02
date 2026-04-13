import argparse
import re
from pathlib import Path
from typing import List, Optional

import numpy as np
import pandas as pd


ROUTE_PATTERN = re.compile(r"-(IV|PO)-")
TIME_PATTERN = re.compile(r"(?<!\d)(\d+(?:\.\d+)?)h(?:r)?(?![a-zA-Z])", re.IGNORECASE)
ANIMAL_PATTERN = re.compile(r"-(R|M|D)(\d+)(?=$|[-_/])", re.IGNORECASE)
CHINESE_PATTERN = re.compile(r"[\u4e00-\u9fff]+")


def parse_sample_name(name):
    """
    通用样品名解析，返回 (route, time_h, animal_id)。
    route: IV/PO/None
    time_h: float/np.nan
    animal_id: str/None
    """
    if name is None:
        return (None, np.nan, None)

    name = str(name).strip()
    if not name:
        return (None, np.nan, None)

    # 排除制剂样品（通常不含采样时间点）
    if "formulation" in name.lower():
        return (None, np.nan, None)

    # 1) Route: 支持 IV / PO / PO1，PO1 归一为 PO
    route = None
    route_match = re.search(r"(?i)(?:^|[-_\s])(IV|PO\d*)(?:$|[-_\s])", name)
    if route_match:
        raw_route = route_match.group(1).upper()
        if raw_route.startswith("PO"):
            route = "PO"
        elif raw_route == "IV":
            route = "IV"
    if route is None:
        return (None, np.nan, None)

    # 2) Time: 数字 + 可选空格 + h/hr（大小写不敏感）
    time_match = re.search(r"(\d+(?:\.\d+)?)\s*h(?:r)?", name, re.IGNORECASE)
    if not time_match:
        return (None, np.nan, None)
    time_h = float(time_match.group(1))

    # 3) AnimalID: 先 R/M/D，再 Rat#数字，最后末尾裸数字兜底
    animal_id = None

    rmd_match = re.search(r"(?i)(?:^|[-_\s])(R|M|D)\s*#?\s*(\d+)(?:$|[-_\s])", name)
    if rmd_match:
        animal_id = f"{rmd_match.group(1).upper()}{rmd_match.group(2)}"

    if animal_id is None:
        rat_match = re.search(r"(?i)(?:^|[-_\s])Rat\s*#?\s*(\d+)(?:$|[-_\s])", name)
        if rat_match:
            animal_id = f"Rat{rat_match.group(1)}"

    if animal_id is None:
        tail_match = re.search(r"-(\d+)$", name.strip())
        if tail_match:
            animal_id = f"Animal{tail_match.group(1)}"

    if animal_id is None:
        return (None, np.nan, None)

    return (route, time_h, animal_id)


def _normalize_lookup_name(name: str) -> str:
    """
    Normalize names for tolerant matching:
      - remove Chinese characters
      - remove non-alphanumeric characters
      - lowercase
    """
    s = CHINESE_PATTERN.sub("", str(name))
    s = re.sub(r"[^A-Za-z0-9]+", "", s)
    return s.lower()


def _find_column(columns: pd.Index, aliases: List[str]) -> Optional[str]:
    normalized_map = {_normalize_lookup_name(c): c for c in columns}
    for alias in aliases:
        key = _normalize_lookup_name(alias)
        if key in normalized_map:
            return normalized_map[key]
    return None


def _select_raw_data_sheet(xl: pd.ExcelFile) -> str:
    """
    Select the best sheet containing 'Raw Data'.
    If multiple candidates exist, pick the one with the largest number of rows.
    """
    candidates = []
    for s in xl.sheet_names:
        normalized = _normalize_lookup_name(s)
        if "rawdata" in normalized:
            candidates.append(s)
    if not candidates:
        raise ValueError("No worksheet containing 'Raw Data' was found.")

    if len(candidates) == 1:
        return candidates[0]

    best_sheet = candidates[0]
    best_rows = -1
    for sheet in candidates:
        try:
            row_count = len(pd.read_excel(xl, sheet_name=sheet))
            if row_count > best_rows:
                best_rows = row_count
                best_sheet = sheet
        except Exception:
            # Keep robust behavior even if one candidate sheet is malformed.
            continue
    return best_sheet


def _normalize_col_name(name: str) -> str:
    return re.sub(r"\s+", " ", str(name).strip()).lower()


def _resolve_concentration_column(columns: pd.Index) -> str:
    calc_col = _find_column(columns, ["Calculated Concentration (ng/mL)"])
    if calc_col:
        return calc_col

    analyte_col = _find_column(columns, ["Analyte Concentration (ng/mL)"])
    if analyte_col:
        return analyte_col

    raise ValueError(
        "Missing concentration column. Need one of: "
        "'Calculated Concentration (ng/mL)' or 'Analyte Concentration (ng/mL)'."
    )


def _coerce_numeric(series: pd.Series) -> pd.Series:
    if series.dtype == object:
        cleaned = (
            series.astype(str)
            .str.strip()
            .replace(
                {
                    "BQL": np.nan,
                    "BLQ": np.nan,
                    "N/A": np.nan,
                    "NA": np.nan,
                    "": np.nan,
                    "None": np.nan,
                    "nan": np.nan,
                }
            )
        )
        return pd.to_numeric(cleaned, errors="coerce")
    return pd.to_numeric(series, errors="coerce")


def _use_record_keep_mask(series: pd.Series) -> pd.Series:
    """
    Keep rules for Use Record:
      - drop only explicit 0
      - keep 1 and empty (NaN/blank)
    """
    if series is None:
        return pd.Series([], dtype=bool)

    as_str = series.astype(str).str.strip().str.lower()
    numeric = pd.to_numeric(series, errors="coerce")
    blank_like = series.isna() | as_str.isin({"", "nan", "none", "na", "n/a"})
    explicit_zero = (numeric == 0) | as_str.isin({"0", "0.0"})
    return (~explicit_zero) | blank_like


def _prepare_dataframe(df: pd.DataFrame, logs: List[str]) -> pd.DataFrame:
    sample_name_col = _find_column(df.columns, ["Sample Name"])
    if not sample_name_col:
        raise ValueError("Missing required column: 'Sample Name' (supports bilingual headers).")

    sample_type_col = _find_column(df.columns, ["Sample Type"])
    use_record_col = _find_column(df.columns, ["Use Record"])

    if sample_type_col:
        before = len(df)
        df = df[df[sample_type_col].astype(str).str.strip().str.lower() == "unknown"].copy()
        logs.append(f"Filtered Sample Type==Unknown: {before} -> {len(df)} rows.")
    else:
        logs.append("Column 'Sample Type' not found; all rows retained.")

    if use_record_col:
        before = len(df)
        keep_mask = _use_record_keep_mask(df[use_record_col])
        dropped = (~keep_mask).sum()
        df = df[keep_mask].copy()
        logs.append(
            f"Filtered Use Record (drop only explicit 0): {before} -> {len(df)} rows "
            f"(dropped {dropped})."
        )
    else:
        logs.append("Column 'Use Record' not found; all Unknown rows retained.")

    conc_col = _resolve_concentration_column(df.columns)
    if _normalize_col_name(conc_col) == _normalize_col_name("Calculated Concentration (ng/mL)"):
        logs.append(f"Using concentration column: '{conc_col}' (recognized as Calculated).")
    else:
        logs.append(
            "WARNING: 'Calculated Concentration (ng/mL)' not found. "
            "Falling back to 'Analyte Concentration (ng/mL)'."
        )

    conc_text = df[conc_col].astype(str).str.strip()
    no_peak_mask = conc_text.str.contains(r"\bno\s*peak\b", case=False, regex=True, na=False)
    df["_ConcRaw"] = _coerce_numeric(df[conc_col])

    # Trust reported concentration values. No extra dilution multiplication.
    # Keep "No peak" as literal text in final output.
    # Keep mixed values (numeric + "No peak"), so use object dtype.
    df["FinalConc"] = df["_ConcRaw"].astype(object)
    df.loc[no_peak_mask, "FinalConc"] = "No Peak"

    invalid_conc = df["FinalConc"].isna().sum()
    if invalid_conc > 0:
        logs.append(f"Rows with invalid concentration converted to NaN: {invalid_conc}.")
    if no_peak_mask.any():
        logs.append(f"Rows with 'No peak' concentration kept as text: {int(no_peak_mask.sum())}.")

    parsed = df[sample_name_col].apply(parse_sample_name)
    df[["Route", "Time_h", "AnimalID"]] = pd.DataFrame(parsed.tolist(), index=df.index)

    parse_invalid = (
        df["Route"].isna() | df["Time_h"].isna() | df["AnimalID"].isna()
    ).sum()
    if parse_invalid > 0:
        logs.append(f"Rows with unparseable Sample Name fields: {parse_invalid}.")

    diluted_flag_count = df[sample_name_col].astype(str).str.contains(r"-d/|/\d+", regex=True).sum()
    if diluted_flag_count > 0:
        logs.append(
            f"Detected dilution mark in Sample Name for {diluted_flag_count} rows. "
            "By current rule, concentration is trusted as final reported value."
        )

    return df


def _deduplicate(df: pd.DataFrame, logs: List[str]) -> pd.DataFrame:
    """
    Resolve duplicates by route/time/animal.
    Priority:
      1) If a 'Record Modified' or similar timestamp exists, keep latest
      2) Else keep row with higher FinalConc
      3) If equal/NaN, keep last row by original order
    """
    key_cols = ["Route", "Time_h", "AnimalID"]
    before = len(df)
    df = df.dropna(subset=key_cols).copy()
    df = df[df["FinalConc"].notna()].copy()

    record_modified_col = _find_column(df.columns, ["Record Modified"])
    if record_modified_col:
        df["_RecordModified"] = pd.to_datetime(df[record_modified_col], errors="coerce")
        df["_RowOrder"] = np.arange(len(df))
        df = df.sort_values(
            by=key_cols + ["_RecordModified", "_RowOrder"],
            ascending=[True, True, True, True, True],
            na_position="first",
            kind="mergesort",
        )
        deduped = df.groupby(key_cols, as_index=False).tail(1).copy()
        logs.append("Deduplicated using latest 'Record Modified' record.")
    else:
        df["_RowOrder"] = np.arange(len(df))
        df = df.sort_values(
            by=key_cols + ["_RowOrder"],
            ascending=[True, True, True, True],
            kind="mergesort",
        )
        deduped = df.groupby(key_cols, as_index=False).tail(1).copy()
        logs.append("Deduplicated by last Excel row (fallback rule).")

    after = len(deduped)
    logs.append(f"Rows after cleaning/deduplication: {before} -> {after}.")
    return deduped


def _build_route_table(route_df: pd.DataFrame) -> pd.DataFrame:
    pivot = route_df.pivot_table(
        index="Time_h",
        columns="AnimalID",
        values="FinalConc",
        aggfunc="first",
    )
    pivot = pivot.sort_index()

    numeric_cols = pivot.columns.tolist()
    numeric_matrix = pivot[numeric_cols].apply(pd.to_numeric, errors="coerce")
    pivot["Mean"] = numeric_matrix.mean(axis=1, skipna=True)
    pivot["SD"] = numeric_matrix.std(axis=1, skipna=True, ddof=1)
    pivot["CV%"] = np.where(pivot["Mean"] > 0, pivot["SD"] / pivot["Mean"] * 100, np.nan)

    pivot = pivot.reset_index().rename(columns={"Time_h": "Time (h)"})
    pivot["Time (h)"] = pivot["Time (h)"].round(3)
    return pivot


def extract_pk_data(input_excel_path: str, output_excel_path: str) -> None:
    """
    Extract PK raw mass-spec data and build standard drug-time tables.
    """
    input_path = Path(input_excel_path)
    output_path = Path(output_excel_path)
    log_path = output_path.with_suffix(".log.txt")
    logs: List[str] = []
    
    def log(message: str) -> None:
        print(message)
        logs.append(message)

    if not input_path.exists():
        raise FileNotFoundError(f"Input file not found: {input_path}")

    log(f"Input file: {input_path}")

    xl = pd.ExcelFile(input_path)
    raw_sheet = _select_raw_data_sheet(xl)
    log(f"Selected raw sheet: '{raw_sheet}'.")

    df_raw = pd.read_excel(xl, sheet_name=raw_sheet)
    log(f"Raw rows loaded: {len(df_raw)}.")

    df = _prepare_dataframe(df_raw, logs)
    unknown_count = len(df)
    log(f"Unknown rows after filtering: {unknown_count}.")
    df = _deduplicate(df, logs)
    log(f"Rows kept after deduplication: {len(df)}.")

    with pd.ExcelWriter(output_path, engine="openpyxl") as writer:
        for route in ["IV", "PO"]:
            subset = df[df["Route"] == route].copy()
            log(f"Route '{route}' valid rows: {len(subset)}.")
            if subset.empty:
                log(f"No rows for route '{route}', writing placeholder sheet.")
                empty_df = pd.DataFrame(
                    [{"Message": f"No valid {route} data found in source file."}]
                )
                empty_df.to_excel(writer, sheet_name=route, index=False)
                continue

            table = _build_route_table(subset)
            table.to_excel(writer, sheet_name=route, index=False)
            log(
                f"Route '{route}' pivot shape: {table.shape[0]} time points x "
                f"{table.shape[1] - 1} columns (including stats)."
            )

    log_path.write_text("\n".join(logs), encoding="utf-8")
    print(f"Extraction completed. Output saved to: {output_path}")
    print(f"Log saved to: {log_path}")


class _QtImports:
    QApplication = None
    QFileDialog = None
    QHBoxLayout = None
    QLabel = None
    QLineEdit = None
    QMainWindow = None
    QMessageBox = None
    QPushButton = None
    QVBoxLayout = None
    QWidget = None
    Qt = None


def _load_pyqt():
    """
    Lazy-load PyQt so CLI mode still works without GUI dependencies.
    """
    try:
        from PyQt5.QtCore import Qt
        from PyQt5.QtWidgets import (
            QApplication,
            QFileDialog,
            QHBoxLayout,
            QLabel,
            QLineEdit,
            QMainWindow,
            QMessageBox,
            QPushButton,
            QVBoxLayout,
            QWidget,
        )
    except ImportError as exc:
        raise ImportError(
            "PyQt5 is required for GUI mode. Install with: pip install PyQt5"
        ) from exc

    qt = _QtImports()
    qt.QApplication = QApplication
    qt.QFileDialog = QFileDialog
    qt.QHBoxLayout = QHBoxLayout
    qt.QLabel = QLabel
    qt.QLineEdit = QLineEdit
    qt.QMainWindow = QMainWindow
    qt.QMessageBox = QMessageBox
    qt.QPushButton = QPushButton
    qt.QVBoxLayout = QVBoxLayout
    qt.QWidget = QWidget
    qt.Qt = Qt
    return qt


def run_gui() -> None:
    qt = _load_pyqt()

    class DropLineEdit(qt.QLineEdit):
        def __init__(self):
            super().__init__()
            self.setAcceptDrops(True)

        def dragEnterEvent(self, event):  # type: ignore[override]
            if event.mimeData().hasUrls():
                event.acceptProposedAction()
            else:
                event.ignore()

        def dropEvent(self, event):  # type: ignore[override]
            urls = event.mimeData().urls()
            if not urls:
                return
            file_path = urls[0].toLocalFile()
            if file_path.lower().endswith((".xlsx", ".xls")):
                self.setText(file_path)
                event.acceptProposedAction()
            else:
                event.ignore()

    class PKExtractorWindow(qt.QMainWindow):
        def __init__(self):
            super().__init__()
            self.setWindowTitle("药代动力学质谱数据提取器")
            self.setMinimumWidth(700)

            central = qt.QWidget(self)
            self.setCentralWidget(central)
            root_layout = qt.QVBoxLayout(central)

            input_label = qt.QLabel("输入数据文件（支持点击选择或拖拽 Excel 文件）")
            root_layout.addWidget(input_label)

            input_row = qt.QHBoxLayout()
            self.input_edit = DropLineEdit()
            self.input_edit.setPlaceholderText("拖入 .xlsx/.xls 文件，或点击右侧按钮选择")
            input_row.addWidget(self.input_edit)

            input_btn = qt.QPushButton("选择输入文件")
            input_btn.clicked.connect(self.select_input_file)
            input_row.addWidget(input_btn)
            root_layout.addLayout(input_row)

            output_label = qt.QLabel("输出结果文件（Excel）")
            root_layout.addWidget(output_label)

            output_row = qt.QHBoxLayout()
            self.output_edit = qt.QLineEdit()
            self.output_edit.setPlaceholderText("例如：PK_Data_Extracted.xlsx")
            output_row.addWidget(self.output_edit)

            output_btn = qt.QPushButton("选择输出位置")
            output_btn.clicked.connect(self.select_output_file)
            output_row.addWidget(output_btn)
            root_layout.addLayout(output_row)

            self.generate_btn = qt.QPushButton("生成Excel结果")
            self.generate_btn.clicked.connect(self.generate_output)
            root_layout.addWidget(self.generate_btn)

        def select_input_file(self):
            path, _ = qt.QFileDialog.getOpenFileName(
                self,
                "选择输入数据文件",
                "",
                "Excel Files (*.xlsx *.xls)",
            )
            if path:
                self.input_edit.setText(path)
                default_output = str(Path(path).with_name("PK_Data_Extracted.xlsx"))
                if not self.output_edit.text().strip():
                    self.output_edit.setText(default_output)

        def select_output_file(self):
            path, _ = qt.QFileDialog.getSaveFileName(
                self,
                "选择输出文件",
                self.output_edit.text().strip() or "PK_Data_Extracted.xlsx",
                "Excel Files (*.xlsx)",
            )
            if path:
                if not path.lower().endswith(".xlsx"):
                    path = f"{path}.xlsx"
                self.output_edit.setText(path)

        def generate_output(self):
            input_path = self.input_edit.text().strip()
            output_path = self.output_edit.text().strip()

            if not input_path:
                qt.QMessageBox.warning(self, "提示", "请先选择或拖入输入数据文件。")
                return

            if not output_path:
                output_path = str(Path(input_path).with_name("PK_Data_Extracted.xlsx"))
                self.output_edit.setText(output_path)

            if not Path(input_path).exists():
                qt.QMessageBox.critical(self, "错误", "输入文件不存在，请重新选择。")
                return

            self.generate_btn.setEnabled(False)
            try:
                extract_pk_data(input_path, output_path)
                qt.QMessageBox.information(
                    self,
                    "完成",
                    f"提取完成。\n输出文件：{output_path}\n日志文件：{Path(output_path).with_suffix('.log.txt')}",
                )
            except Exception as exc:
                qt.QMessageBox.critical(self, "错误", f"生成失败：\n{exc}")
            finally:
                self.generate_btn.setEnabled(True)

    app = qt.QApplication([])
    window = PKExtractorWindow()
    window.show()
    app.exec_()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Extract PK mass-spec raw data into IV/PO drug-time tables."
    )
    parser.add_argument("input_excel_path", nargs="?", help="Input Excel path (.xlsx or .xls)")
    parser.add_argument("output_excel_path", nargs="?", help="Output Excel path (.xlsx)")
    parser.add_argument(
        "--gui",
        action="store_true",
        help="Launch graphical interface (PyQt5).",
    )
    args = parser.parse_args()

    if args.gui:
        run_gui()
        return

    if not args.input_excel_path or not args.output_excel_path:
        parser.error("CLI mode requires: input_excel_path output_excel_path, or use --gui.")

    extract_pk_data(args.input_excel_path, args.output_excel_path)


if __name__ == "__main__":
    main()
