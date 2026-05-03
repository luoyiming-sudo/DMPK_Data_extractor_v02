"""Application configuration manager for PK Automator."""

from __future__ import annotations

import copy
import json
import os
from datetime import date
from pathlib import Path
from typing import Any, Dict, Optional

from PySide6.QtCore import QObject, Signal

from pk_automation.release_metadata import (
    AUTHOR_DISPLAY_NAME,
    CONTACT_EMAIL,
    FOOTER_PLAIN_TEXT,
    OUTPUT_FILE_FOOTER_LINE,
    WECHAT_ID,
)
from pk_automation.winnonlin_params import DEFAULT_IV_PARAM_STRINGS, DEFAULT_NON_IV_PARAM_STRINGS


DEFAULT_CONFIG: Dict[str, Any] = {
    "tool_name": "PK Data Extractor",
    "version": "1.0.0",
    "update_date": "2026-04-13",
    "author": AUTHOR_DISPLAY_NAME,
    "email": CONTACT_EMAIL,
    "wechat": WECHAT_ID,
    "footer_text": FOOTER_PLAIN_TEXT,
    "output_comment": OUTPUT_FILE_FOOTER_LINE,
    "animal_id_mapping": {},
    "naming": {
        "separator": "_",
        "field_order": ["compound", "route", "time", "tissue", "animal"],
        "time_suffix": "h",
        "tissue_default": "plasma",
        "dilution_repeat_patterns": [
            r"(?i)-d/\d+$",
            r"(?i)-dilute\d+$",
            r"(?i)-dilution\d+$",
        ],
        "repeat_suffix_patterns": [
            r"(?i)-R$",
            r"(?i)-rep$",
            r"(?i)-repeat$",
        ],
        "retest_conc_rtol": 1e-5,
        "retest_conc_atol": 0.0,
    },
    "pk_params_display": {
        "IV": {"params": list(DEFAULT_IV_PARAM_STRINGS)},
        "PO": {"params": list(DEFAULT_NON_IV_PARAM_STRINGS)},
    },
    "bql_handling": "keep_text",
    "params_sheet_name": "Final Parameters",
    "default_output_format": "wide",
    "suppress_unparseable_sample_dialog": False,
    "unparseable_dialog_snooze_until": None,
}


def is_unparseable_hint_suppressed(cfg: Dict[str, Any]) -> bool:
    """永久关闭或处于「本月不再提示」有效期内时返回 True。"""
    if cfg.get("suppress_unparseable_sample_dialog"):
        return True
    until = cfg.get("unparseable_dialog_snooze_until")
    if until is None or until == "":
        return False
    try:
        end = date.fromisoformat(str(until))
    except ValueError:
        return False
    return date.today() <= end


def _deep_merge(user_cfg: Dict[str, Any], default_cfg: Dict[str, Any]) -> Dict[str, Any]:
    out = copy.deepcopy(default_cfg)
    for key, value in user_cfg.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(value, out[key])
        else:
            out[key] = copy.deepcopy(value)
    return out


def get_user_config_path(app_name: str = "PKAutomator") -> Path:
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local")))
        return base / app_name / "config.json"
    return Path.home() / ".config" / app_name.lower() / "config.json"


class ConfigManager(QObject):
    config_updated = Signal()

    def __init__(self, app_name: str = "PKAutomator", config_path: Optional[str] = None) -> None:
        super().__init__()
        self._config_path = Path(config_path) if config_path else get_user_config_path(app_name)
        self._config: Dict[str, Any] = {}
        self.load_config()

    @property
    def config_path(self) -> Path:
        return self._config_path

    def load_config(self) -> Dict[str, Any]:
        """从磁盘加载配置；若无文件或损坏则仅使用内存默认，不自动创建/覆盖 config.json。"""
        if not self._config_path.exists():
            self._config = copy.deepcopy(DEFAULT_CONFIG)
            return self.get_config()
        try:
            data = json.loads(self._config_path.read_text(encoding="utf-8-sig"))
            if not isinstance(data, dict):
                raise ValueError("config root must be object")
            self._config = _deep_merge(data, DEFAULT_CONFIG)
        except Exception:
            self._config = copy.deepcopy(DEFAULT_CONFIG)
        return self.get_config()

    def save_config(self, config: Optional[Dict[str, Any]] = None, emit_signal: bool = True) -> None:
        cfg = copy.deepcopy(config if config is not None else self._config)
        self._config_path.parent.mkdir(parents=True, exist_ok=True)
        self._config_path.write_text(
            json.dumps(cfg, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        self._config = cfg
        if emit_signal:
            self.config_updated.emit()

    def reset_to_default(self) -> None:
        self.save_config(copy.deepcopy(DEFAULT_CONFIG))

    def get_config(self) -> Dict[str, Any]:
        return copy.deepcopy(self._config)

