"""Configuration dialog for PK extractor."""

from __future__ import annotations

from typing import Any, Dict, List

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from pk_automation.config_manager import DEFAULT_CONFIG, ConfigManager
from pk_automation.winnonlin_params import get_route_param_template


class ConfigDialog(QDialog):
    def __init__(
        self,
        config_manager: ConfigManager,
        parent=None,
        *,
        open_misc_tab: bool = False,
    ) -> None:
        super().__init__(parent)
        self._manager = config_manager
        self._cfg: Dict[str, Any] = self._manager.get_config()
        self.setWindowTitle("配置")
        self.resize(760, 520)
        self._build_ui()
        self._load_ui_from_config()
        if open_misc_tab:
            self._tabs.setCurrentIndex(2)

    def _build_ui(self) -> None:
        self._tabs = QTabWidget(self)
        self._tabs.addTab(self._build_naming_tab(), "样品名解析规则")
        self._tabs.addTab(self._build_params_tab(), "给药途径与PK参数")
        self._tabs.addTab(self._build_misc_tab(), "其他选项")

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel
            | QDialogButtonBox.StandardButton.RestoreDefaults
        )
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        buttons.button(QDialogButtonBox.StandardButton.RestoreDefaults).clicked.connect(self._restore_defaults)

        layout = QVBoxLayout(self)
        layout.addWidget(self._tabs)
        layout.addWidget(buttons)

    def _build_naming_tab(self) -> QWidget:
        tab = QWidget(self)
        form = QFormLayout(tab)
        self.sep_edit = QLineEdit()
        self.time_suffix_edit = QLineEdit()
        self.default_tissue_edit = QLineEdit()
        self.field_order_list = QListWidget()
        self.field_order_list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        up_btn = QPushButton("上移")
        down_btn = QPushButton("下移")
        up_btn.clicked.connect(lambda: self._move_list_item(self.field_order_list, -1))
        down_btn.clicked.connect(lambda: self._move_list_item(self.field_order_list, 1))
        btn_row = QHBoxLayout()
        btn_row.addWidget(up_btn)
        btn_row.addWidget(down_btn)
        field_wrap = QVBoxLayout()
        field_wrap.addWidget(self.field_order_list)
        field_wrap.addLayout(btn_row)
        field_host = QWidget()
        field_host.setLayout(field_wrap)
        form.addRow("分隔符:", self.sep_edit)
        form.addRow("时间点后缀:", self.time_suffix_edit)
        form.addRow("默认组织:", self.default_tissue_edit)
        form.addRow("字段顺序:", field_host)
        return tab

    def _build_params_tab(self) -> QWidget:
        tab = QWidget(self)
        layout = QHBoxLayout(tab)
        left = QVBoxLayout()
        right = QVBoxLayout()
        self.route_list = QListWidget()
        self.route_list.currentTextChanged.connect(self._on_route_changed)
        add_route_btn = QPushButton("添加途径")
        del_route_btn = QPushButton("删除途径")
        rename_route_btn = QPushButton("重命名")
        add_route_btn.clicked.connect(self._add_route)
        del_route_btn.clicked.connect(self._delete_route)
        rename_route_btn.clicked.connect(self._rename_route)
        left.addWidget(QLabel("途径"))
        left.addWidget(self.route_list)
        left.addWidget(add_route_btn)
        left.addWidget(del_route_btn)
        left.addWidget(rename_route_btn)

        self.param_list = QListWidget()
        add_param_btn = QPushButton("添加参数")
        del_param_btn = QPushButton("删除参数")
        up_param_btn = QPushButton("上移")
        down_param_btn = QPushButton("下移")
        reset_btn = QPushButton("重置为默认")
        add_param_btn.clicked.connect(self._add_param)
        del_param_btn.clicked.connect(self._delete_param)
        up_param_btn.clicked.connect(lambda: self._move_list_item(self.param_list, -1))
        down_param_btn.clicked.connect(lambda: self._move_list_item(self.param_list, 1))
        reset_btn.clicked.connect(self._reset_route_params)
        right.addWidget(QLabel("参数"))
        right.addWidget(self.param_list)
        right.addWidget(add_param_btn)
        right.addWidget(del_param_btn)
        right.addWidget(up_param_btn)
        right.addWidget(down_param_btn)
        right.addWidget(reset_btn)
        layout.addLayout(left, 1)
        layout.addLayout(right, 2)
        return tab

    def _build_misc_tab(self) -> QWidget:
        tab = QWidget(self)
        form = QFormLayout(tab)
        self.bql_combo = QComboBox()
        self.bql_combo.addItems(["keep_text", "half_lloq", "zero"])
        self.format_combo = QComboBox()
        self.format_combo.addItems(["wide", "long", "both"])
        self.params_sheet_edit = QLineEdit()
        self.suppress_unparseable_hint_cb = QCheckBox(
            "永久关闭「样品名无法识别」时的友好提示（日志中仍会记录无法解析的明细）"
        )
        form.addRow("BQL处理:", self.bql_combo)
        form.addRow("默认输出格式:", self.format_combo)
        form.addRow("参数工作表名:", self.params_sheet_edit)
        form.addRow("提示与通知:", self.suppress_unparseable_hint_cb)
        return tab

    def _load_ui_from_config(self) -> None:
        naming = self._cfg.get("naming", {})
        self.sep_edit.setText(str(naming.get("separator", "_")))
        self.time_suffix_edit.setText(str(naming.get("time_suffix", "h")))
        self.default_tissue_edit.setText(str(naming.get("tissue_default", "plasma")))
        self.field_order_list.clear()
        for item in naming.get("field_order", ["compound", "route", "time", "animal", "tissue"]):
            self.field_order_list.addItem(QListWidgetItem(str(item)))

        self.route_list.clear()
        route_cfg = self._cfg.get("pk_params_display", {})
        for route in sorted(route_cfg.keys()):
            self.route_list.addItem(route)
        if self.route_list.count():
            self.route_list.setCurrentRow(0)

        self.bql_combo.setCurrentText(str(self._cfg.get("bql_handling", "keep_text")))
        self.format_combo.setCurrentText(str(self._cfg.get("default_output_format", "wide")))
        self.params_sheet_edit.setText(str(self._cfg.get("params_sheet_name", "Final Parameters")))
        self.suppress_unparseable_hint_cb.setChecked(
            bool(self._cfg.get("suppress_unparseable_sample_dialog"))
        )

    def _on_route_changed(self, route: str) -> None:
        self.param_list.clear()
        if not route:
            return
        params = (
            self._cfg.get("pk_params_display", {})
            .get(route, {})
            .get("params", [])
        )
        for p in params:
            self.param_list.addItem(str(p))

    def _save_route_params_from_ui(self) -> None:
        route = self.route_list.currentItem().text() if self.route_list.currentItem() else ""
        if not route:
            return
        items: List[str] = [self.param_list.item(i).text() for i in range(self.param_list.count())]
        self._cfg.setdefault("pk_params_display", {}).setdefault(route, {})["params"] = items

    def _move_list_item(self, widget: QListWidget, delta: int) -> None:
        row = widget.currentRow()
        if row < 0:
            return
        nxt = row + delta
        if nxt < 0 or nxt >= widget.count():
            return
        item = widget.takeItem(row)
        widget.insertItem(nxt, item)
        widget.setCurrentRow(nxt)
        if widget is self.param_list:
            self._save_route_params_from_ui()

    def _add_route(self) -> None:
        val, ok = QInputDialog.getText(self, "添加途径", "途径名（如 IV/PO/SC）:")
        if not ok:
            return
        route = val.strip().upper()
        if not route:
            return
        if not any(self.route_list.item(i).text() == route for i in range(self.route_list.count())):
            self.route_list.addItem(route)
        tmpl = get_route_param_template(route)
        self._cfg.setdefault("pk_params_display", {}).setdefault(route, {})["params"] = list(tmpl)
        self.route_list.setCurrentRow(self.route_list.count() - 1)
        self._on_route_changed(route)

    def _delete_route(self) -> None:
        item = self.route_list.currentItem()
        if not item:
            return
        route = item.text()
        row = self.route_list.currentRow()
        self.route_list.takeItem(row)
        self._cfg.get("pk_params_display", {}).pop(route, None)
        self.param_list.clear()

    def _rename_route(self) -> None:
        item = self.route_list.currentItem()
        if not item:
            return
        old = item.text()
        val, ok = QInputDialog.getText(self, "重命名途径", "新的途径名:", text=old)
        if not ok:
            return
        new = val.strip().upper()
        if not new or new == old:
            return
        cfg = self._cfg.setdefault("pk_params_display", {})
        cfg[new] = cfg.pop(old, {"params": []})
        item.setText(new)

    def _add_param(self) -> None:
        if not self.route_list.currentItem():
            return
        val, ok = QInputDialog.getText(self, "添加参数", "参数名:")
        if not ok:
            return
        text = val.strip()
        if not text:
            return
        self.param_list.addItem(text)
        self._save_route_params_from_ui()

    def _delete_param(self) -> None:
        row = self.param_list.currentRow()
        if row < 0:
            return
        self.param_list.takeItem(row)
        self._save_route_params_from_ui()

    def _reset_route_params(self) -> None:
        if not self.route_list.currentItem():
            return
        route = self.route_list.currentItem().text()
        defaults = get_route_param_template(route)
        self._cfg.setdefault("pk_params_display", {}).setdefault(route, {})["params"] = list(defaults)
        self._on_route_changed(route)

    def _restore_defaults(self) -> None:
        self._cfg = dict(DEFAULT_CONFIG)
        self._load_ui_from_config()

    def _save(self) -> None:
        self._save_route_params_from_ui()
        self._cfg.setdefault("naming", {})
        self._cfg["naming"]["separator"] = self.sep_edit.text()
        self._cfg["naming"]["time_suffix"] = self.time_suffix_edit.text()
        self._cfg["naming"]["tissue_default"] = self.default_tissue_edit.text() or "plasma"
        self._cfg["naming"]["field_order"] = [
            self.field_order_list.item(i).text() for i in range(self.field_order_list.count())
        ]
        self._cfg["bql_handling"] = self.bql_combo.currentText()
        self._cfg["default_output_format"] = self.format_combo.currentText()
        self._cfg["params_sheet_name"] = self.params_sheet_edit.text().strip() or "Final Parameters"
        self._cfg["suppress_unparseable_sample_dialog"] = self.suppress_unparseable_hint_cb.isChecked()
        self._manager.save_config(self._cfg)
        self.accept()

