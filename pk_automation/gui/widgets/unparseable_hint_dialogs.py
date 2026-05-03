"""Dialogs for unparseable sample-name hint and professional edition information."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from pk_automation.config_manager import ConfigManager
from pk_automation.release_metadata import CONTACT_EMAIL, SHOW_PROMOTIONAL_CONTENT, WECHAT_ID


class ProfessionalVersionInfoDialog(QDialog):
    """「了解专业版」详情：功能对比、价格与联系方式。"""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("升级到专业版 — 让团队效率翻倍")
        self.resize(560, 640)

        root = QVBoxLayout(self)
        title = QLabel("升级到专业版 — 让团队效率翻倍")
        f = title.font()
        f.setPointSize(f.pointSize() + 2)
        f.setBold(True)
        title.setFont(f)
        root.addWidget(title)

        sub = QLabel("一次购买，永久使用 | 纯本地运行 | 数据不外传")
        sub.setWordWrap(True)
        sub.setStyleSheet("color: #555;")
        root.addWidget(sub)

        line = QFrame()
        line.setFrameShape(QFrame.HLine)
        line.setFrameShadow(QFrame.Sunken)
        root.addWidget(line)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body = QWidget()
        body_layout = QVBoxLayout(body)

        body_layout.addWidget(QLabel("功能对比"))

        table = QTableWidget(5, 3)
        table.setHorizontalHeaderLabels(["功能", "免费版", "专业版"])
        table.verticalHeader().setVisible(False)
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        rows = [
            ("批量处理文件", "单文件", "✅ 无限制"),
            ("组织分布数据", "❌", "✅ 支持"),
            ("自定义报告模板", "❌", "✅ 支持"),
            ("完整数据校验", "基础", "✅ 高级"),
            ("授权设备", "1台", "3台"),
        ]
        for r, (a, b, c) in enumerate(rows):
            table.setItem(r, 0, QTableWidgetItem(a))
            table.setItem(r, 1, QTableWidgetItem(b))
            table.setItem(r, 2, QTableWidgetItem(c))
        table.resizeRowsToContents()
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        table.setFocusPolicy(Qt.NoFocus)
        body_layout.addWidget(table)

        def add_block(text: str) -> None:
            lab = QLabel(text)
            lab.setWordWrap(True)
            lab.setTextFormat(Qt.RichText)
            lab.setTextInteractionFlags(Qt.TextSelectableByMouse)
            body_layout.addWidget(lab)

        add_block(
            "<b>即将推出（已购用户免费升级）</b><br>"
            "· 体外实验样品识别（预计Q3上线）<br>"
            "· 试验方案自动生成板图与进样序列（预计Q4上线）"
        )
        add_block(
            "<b>价格</b><br>"
            "专业版（团队）：998元/永久<br>"
            "· 最多3台电脑 · 含首年维护 · 纯本地运行<br><br>"
            "专业版（个人）：498元/永久<br>"
            "· 1台电脑 · 含首年维护<br><br>"
            "后续维护费：300元/年（可选，不续费软件照常用）"
        )
        add_block(
            "<b>企业定制需求？</b><br>"
            "审计追踪、电子签名、LIMS对接等 — 详询开发者"
        )
        add_block(
            "<b>联系与购买</b><br>"
            f"微信：{WECHAT_ID}（备注「PK专业版」）<br>"
            f"邮箱：{CONTACT_EMAIL}"
        )
        add_block("<b>种子用户优惠：</b>前10名购买团队版仅需698元")

        body_layout.addStretch(1)
        scroll.setWidget(body)
        root.addWidget(scroll, 1)

        btn_row = QHBoxLayout()
        contact_btn = QPushButton("联系开发者")
        contact_btn.clicked.connect(self._on_contact)
        later_btn = QPushButton("稍后再说")
        later_btn.clicked.connect(self.accept)
        btn_row.addWidget(contact_btn)
        btn_row.addStretch(1)
        btn_row.addWidget(later_btn)
        root.addLayout(btn_row)

    def _on_contact(self) -> None:
        from PySide6.QtWidgets import QMessageBox

        QMessageBox.information(
            self,
            "联系开发者",
            f"微信：{WECHAT_ID}（备注「PK专业版」）\n邮箱：{CONTACT_EMAIL}",
        )


class UnparseableSampleHintDialog(QDialog):
    """解析失败或提取失败时的友好提示：了解专业版 / 本月不再提示 / 打开设置。"""

    open_settings_requested = Signal()

    def __init__(
        self,
        parent: Optional[QWidget],
        config_manager: ConfigManager,
        *,
        unparseable_count: int = 0,
        extract_failed: bool = False,
    ) -> None:
        super().__init__(parent)
        self._config_manager = config_manager
        if extract_failed:
            self.setWindowTitle("提示")
            if SHOW_PROMOTIONAL_CONTENT:
                msg_text = (
                    "本次提取未能成功完成。具体原因请查看上方日志或同目录下的日志文件。\n\n"
                    "若与样品名格式、校验规则或批量处理能力有关，可了解专业版支持；"
                    "也可在「配置」中调整规则或永久关闭此类提示。"
                )
            else:
                msg_text = (
                    "本次提取未能成功完成。具体原因请查看上方日志或同目录下的日志文件。\n\n"
                    "若与样品名格式或校验规则有关，可在「配置」中调整规则或永久关闭此类提示。"
                )
        else:
            self.setWindowTitle("样品名解析提示")
            if SHOW_PROMOTIONAL_CONTENT:
                msg_text = (
                    f"检测到 {unparseable_count} 个样品名无法识别。\n\n"
                    "如需批量适配或定制解析规则，可了解专业版能力；也可在「配置」中永久关闭此类提示。"
                )
            else:
                msg_text = (
                    f"检测到 {unparseable_count} 个样品名无法识别。\n\n"
                    "可在「配置」中调整命名规则或永久关闭此类提示。"
                )

        layout = QVBoxLayout(self)
        msg = QLabel(msg_text)
        msg.setWordWrap(True)
        layout.addWidget(msg)

        btn_row = QHBoxLayout()
        learn_btn = None
        if SHOW_PROMOTIONAL_CONTENT:
            learn_btn = QPushButton("了解专业版")
            learn_btn.setStyleSheet(
                "QPushButton { background-color: #2196F3; color: white; font-weight: bold; "
                "padding: 8px 16px; border-radius: 4px; border: none; }"
                "QPushButton:hover { background-color: #1976D2; }"
            )
            learn_btn.setSizePolicy(QSizePolicy.Minimum, QSizePolicy.Fixed)
            learn_btn.clicked.connect(self._on_learn)

        snooze_btn = QPushButton("本月不再提示")
        snooze_btn.setStyleSheet(
            "QPushButton { background-color: #9E9E9E; color: white; padding: 8px 16px; "
            "border-radius: 4px; border: none; }"
            "QPushButton:hover { background-color: #757575; }"
        )
        snooze_btn.clicked.connect(self._on_snooze)

        settings_btn = QPushButton("设置")
        settings_btn.clicked.connect(self._on_settings)

        if learn_btn is not None:
            btn_row.addWidget(learn_btn)
        btn_row.addWidget(snooze_btn)
        btn_row.addWidget(settings_btn)
        layout.addLayout(btn_row)

        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        box.rejected.connect(self.reject)
        box.accepted.connect(self.accept)
        close_btn = box.button(QDialogButtonBox.StandardButton.Close)
        if close_btn:
            close_btn.setText("关闭")
        layout.addWidget(box)

    def _on_learn(self) -> None:
        if SHOW_PROMOTIONAL_CONTENT:
            ProfessionalVersionInfoDialog(self).exec()

    def _on_snooze(self) -> None:
        until = (date.today() + timedelta(days=30)).isoformat()
        cfg = self._config_manager.get_config()
        cfg["unparseable_dialog_snooze_until"] = until
        self._config_manager.save_config(cfg)
        self.accept()

    def _on_settings(self) -> None:
        self.open_settings_requested.emit()
        self.accept()
