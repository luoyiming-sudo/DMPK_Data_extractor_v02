"""Application configuration manager for PK Automator."""

from __future__ import annotations

import copy
import json
import os
from pathlib import Path
from typing import Any, Dict, Optional

from PyQt5.QtCore import QObject, pyqtSignal


DEFAULT_CONFIG: Dict[str, Any] = {
    "tool_name": "PK Data Extractor",
    "version": "1.0.0",
    "update_date": "2026-04-13",
    "author": "张三",
    "email": "zhangsan@example.com",
    "wechat": "zhangsan_pk",
    "footer_text": "问题反馈 / 需求建议 -> zhangsan@example.com",
    "output_comment": "本报告由PK Data Extractor v1.0.0生成，如有疑问请联系 zhangsan@example.com",
    "animal_id_mapping": {},
    "naming": {
        "separator": "_",
        "field_order": ["compound", "route", "time", "animal", "tissue"],
        "time_suffix": "h",
        "tissue_default": "plasma",
    },
    "pk_params_display": {
        "IV": {
            "params": [
                "AUC0-last (h·(ng/mL))",
                "AUC0-inf (h·(ng/mL))",
                "Vss (mL/kg)",
                "CL (mL/hr/kg)",
                "MRT0-last (h)",
                "MRT0-inf (h)",
                "t1/2 (h)",
            ]
        },
        "PO": {
            "params": [
                "Cmax (ng/mL)",
                "Tmax (h)",
                "AUC0-last (h·(ng/mL))",
                "AUC0-inf (h·(ng/mL))",
                "MRT0-last (h)",
                "MRT0-inf (h)",
                "t1/2 (h)",
            ]
        },
    },
    "bql_handling": "keep_text",
    "params_sheet_name": "Final Parameters",
    "default_output_format": "wide",
}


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
    config_updated = pyqtSignal()

    def __init__(self, app_name: str = "PKAutomator", config_path: Optional[str] = None) -> None:
        super().__init__()
        self._config_path = Path(config_path) if config_path else get_user_config_path(app_name)
        self._config: Dict[str, Any] = {}
        self.load_config()

    @property
    def config_path(self) -> Path:
        return self._config_path

    def load_config(self) -> Dict[str, Any]:
        if not self._config_path.exists():
            self._config = copy.deepcopy(DEFAULT_CONFIG)
            self.save_config(self._config, emit_signal=False)
            return self.get_config()
        try:
            data = json.loads(self._config_path.read_text(encoding="utf-8-sig"))
            if not isinstance(data, dict):
                raise ValueError("config root must be object")
            self._config = _deep_merge(data, DEFAULT_CONFIG)
        except Exception:
            self._config = copy.deepcopy(DEFAULT_CONFIG)
            self.save_config(self._config, emit_signal=False)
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

