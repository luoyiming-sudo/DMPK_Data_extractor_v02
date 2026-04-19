import argparse



import json



import re



import sys



import traceback



from pathlib import Path



from typing import Dict, List, Optional, Tuple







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











def _select_raw_data_sheet(xl: pd.ExcelFile) -> str:



    candidates = [s for s in xl.sheet_names if "rawdata" in _normalize_lookup_name(s)]



    if not candidates:



        raise ValueError("No sheet containing 'Raw Data' found.")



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



    raise ValueError("No concentration column found.")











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











def load_config(config_path: Optional[str] = None) -> Dict[str, str]:



    if config_path:



        cfg_path = Path(config_path)



    else:



        base_dir = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).parent



        cfg_path = base_dir / "config.json"



    defaults = {



        "tool_name": "PK Data Extractor",



        "version": "1.0.0",



        "update_date": "2026-04-13",



        "author": "张三",



        "email": "zhangsan@example.com",



        "wechat": "zhangsan_pk",



        "footer_text": "问题反馈 / 需求建议 -> zhangsan@example.com",



        "output_comment": "本报告由PK Data Extractor v1.0.0生成，如有疑问请联系 zhangsan@example.com",



    }



    if not cfg_path.exists():



        cfg_path.write_text(json.dumps(defaults, ensure_ascii=False, indent=2), encoding="utf-8")



        return defaults



    data = json.loads(cfg_path.read_text(encoding="utf-8-sig"))



    merged = dict(defaults)



    merged.update(data)



    return merged











def extract_pk_data(input_excel_path: str, output_excel_path: str, config: Optional[Dict[str, str]] = None, logger=None) -> None:



    config = config or load_config()



    logs: List[str] = []



    input_path = Path(input_excel_path)



    output_path = Path(output_excel_path)



    log_path = output_path.with_suffix(".log.txt")







    if not input_path.exists():



        raise FileNotFoundError(f"Input not found: {input_path}")







    _log(logs, f"Input file: {input_path}", logger)



    xl = pd.ExcelFile(input_path)



    raw_sheet = _select_raw_data_sheet(xl)



    _log(logs, f"Selected raw sheet: '{raw_sheet}'.", logger)







    df = pd.read_excel(xl, sheet_name=raw_sheet)



    _log(logs, f"Raw rows loaded: {len(df)}.", logger)







    sample_name_col = _find_column(df.columns, ["Sample Name"])



    sample_type_col = _find_column(df.columns, ["Sample Type"])



    use_record_col = _find_column(df.columns, ["Use Record"])



    record_modified_col = _find_column(df.columns, ["Record Modified"])



    if not sample_name_col:



        raise ValueError("Sample Name column not found.")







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







    conc_col = _resolve_concentration_column(df.columns)



    _log(logs, f"Using concentration column: {conc_col}", logger)



    conc_text = df[conc_col].astype(str).str.strip()



    no_peak_mask = conc_text.str.contains(r"\bno\s*peak\b", case=False, regex=True, na=False)



    conc_num = _coerce_numeric(df[conc_col])



    df["FinalConc"] = conc_num.astype(object)



    df.loc[no_peak_mask, "FinalConc"] = "No Peak"



    _log(logs, f"'No Peak' rows kept as text: {int(no_peak_mask.sum())}.", logger)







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



                table.to_excel(writer, sheet_name=route, index=False)



                _log(logs, f"Route '{route}' pivot shape: {table.shape}.", logger)







        comment = config.get("output_comment") or (



            f"本报告由{config.get('tool_name','PK Data Extractor')} v{config.get('version','1.0.0')}生成，如有疑问请联系 {config.get('email','')}"



        )



        pd.DataFrame([{"备注": comment}]).to_excel(writer, sheet_name="备注", index=False)







    log_path.write_text("\n".join(logs), encoding="utf-8")



    _log(logs, f"Extraction completed. Output saved to: {output_path}", logger)



    _log(logs, f"Log saved to: {log_path}", logger)











def run_gui() -> None:



    from PyQt5.QtCore import QThread, pyqtSignal



    from PyQt5.QtGui import QDesktopServices



    from PyQt5.QtWidgets import (



        QApplication,



        QFileDialog,



        QHBoxLayout,



        QLabel,



        QLineEdit,



        QMainWindow,



        QMessageBox,



        QPushButton,



        QTextEdit,



        QVBoxLayout,



        QWidget,



        QAction,



        QStatusBar,



    )







    config = load_config()







    class Worker(QThread):



        log = pyqtSignal(str)



        done = pyqtSignal(str)



        fail = pyqtSignal(str)







        def __init__(self, inp: str, outp: str):



            super().__init__()



            self.inp = inp



            self.outp = outp







        def run(self):



            try:



                extract_pk_data(self.inp, self.outp, config=config, logger=lambda m: self.log.emit(m))



                self.done.emit(self.outp)



            except Exception as exc:



                self.fail.emit(f"{exc}\n{traceback.format_exc()}")







    class DropLineEdit(QLineEdit):



        def __init__(self):



            super().__init__()



            self.setAcceptDrops(True)







        def dragEnterEvent(self, event):



            if event.mimeData().hasUrls():



                event.acceptProposedAction()



            else:



                event.ignore()







        def dropEvent(self, event):



            urls = event.mimeData().urls()



            if urls:



                f = urls[0].toLocalFile()



                if f.lower().endswith((".xlsx", ".xls")):



                    self.setText(f)







    class Window(QMainWindow):



        def __init__(self):



            super().__init__()



            self.worker = None



            self.setWindowTitle(f"{config.get('tool_name')} v{config.get('version')}")



            self.resize(860, 560)







            file_menu = self.menuBar().addMenu("文件")



            help_menu = self.menuBar().addMenu("帮助")



            quit_act = QAction("退出", self)



            quit_act.triggered.connect(self.close)



            file_menu.addAction(quit_act)



            about_act = QAction("关于", self)



            about_act.triggered.connect(self.show_about)



            help_menu.addAction(about_act)







            root = QWidget(self)



            self.setCentralWidget(root)



            layout = QVBoxLayout(root)







            r1 = QHBoxLayout()



            self.input_edit = DropLineEdit()



            self.input_edit.setPlaceholderText("选择或拖入输入 Excel 文件")



            btn_in = QPushButton("选择输入文件")



            btn_in.clicked.connect(self.pick_input)



            r1.addWidget(self.input_edit)



            r1.addWidget(btn_in)



            layout.addLayout(r1)







            r2 = QHBoxLayout()



            self.output_edit = QLineEdit()



            self.output_edit.setPlaceholderText("选择输出 Excel 路径")



            btn_out = QPushButton("选择输出文件")



            btn_out.clicked.connect(self.pick_output)



            r2.addWidget(self.output_edit)



            r2.addWidget(btn_out)



            layout.addLayout(r2)







            self.start_btn = QPushButton("开始提取")



            self.start_btn.clicked.connect(self.start_extract)



            layout.addWidget(self.start_btn)







            self.log_text = QTextEdit()



            self.log_text.setReadOnly(True)



            layout.addWidget(self.log_text)







            self.status_email = config.get("email", "")



            sb = QStatusBar(self)



            self.setStatusBar(sb)



            footer = config.get("footer_text", f"问题反馈 / 需求建议 -> {self.status_email}")



            self.footer_label = QLabel(footer)



            self.footer_label.setText(f'<a href="mailto:{self.status_email}">{footer}</a>')



            self.footer_label.setOpenExternalLinks(True)



            sb.addPermanentWidget(self.footer_label, 1)







        def append_log(self, msg: str):



            self.log_text.append(msg)







        def show_about(self):



            QMessageBox.information(



                self,



                "关于",



                (



                    f"工具：{config.get('tool_name')}\n"



                    f"版本：{config.get('version')}\n"



                    f"更新日期：{config.get('update_date')}\n"



                    f"作者：{config.get('author')}\n"



                    f"邮箱：{config.get('email')}\n"



                    f"微信/企微：{config.get('wechat')}"



                ),



            )







        def pick_input(self):



            p, _ = QFileDialog.getOpenFileName(self, "选择输入文件", "", "Excel Files (*.xlsx *.xls)")



            if p:



                self.input_edit.setText(p)



                if not self.output_edit.text().strip():



                    self.output_edit.setText(str(Path(p).with_name("PK_Data_Extracted.xlsx")))







        def pick_output(self):



            p, _ = QFileDialog.getSaveFileName(self, "选择输出文件", self.output_edit.text().strip() or "PK_Data_Extracted.xlsx", "Excel Files (*.xlsx)")



            if p:



                if not p.lower().endswith(".xlsx"):



                    p += ".xlsx"



                self.output_edit.setText(p)







        def start_extract(self):



            inp = self.input_edit.text().strip()



            outp = self.output_edit.text().strip()



            if not inp:



                QMessageBox.warning(self, "提示", "请先选择输入文件。")



                return



            if not outp:



                outp = str(Path(inp).with_name("PK_Data_Extracted.xlsx"))



                self.output_edit.setText(outp)



            self.start_btn.setEnabled(False)



            self.log_text.clear()



            self.worker = Worker(inp, outp)



            self.worker.log.connect(self.append_log)



            self.worker.done.connect(self.on_done)



            self.worker.fail.connect(self.on_fail)



            self.worker.start()







        def on_done(self, outp: str):



            self.start_btn.setEnabled(True)



            self.append_log(f"\n完成：{outp}")



            QMessageBox.information(self, "完成", f"提取完成。\n输出：{outp}")







        def on_fail(self, err: str):



            self.start_btn.setEnabled(True)



            self.append_log(f"\n失败：\n{err}")



            QMessageBox.critical(self, "错误", "生成失败，请查看日志。")







    app = QApplication(sys.argv)



    w = Window()



    w.show()



    app.exec_()











def main() -> None:



    parser = argparse.ArgumentParser(description="PK data extractor")



    parser.add_argument("input_excel_path", nargs="?", help="Input Excel path")



    parser.add_argument("output_excel_path", nargs="?", help="Output Excel path")



    parser.add_argument("--gui", action="store_true", help="Launch GUI")



    args = parser.parse_args()







    if args.gui or (not args.input_excel_path and not args.output_excel_path):



        run_gui()



        return



    if not args.input_excel_path or not args.output_excel_path:



        parser.error("CLI mode requires input and output paths.")



    extract_pk_data(args.input_excel_path, args.output_excel_path)











if __name__ == "__main__":



    main()



