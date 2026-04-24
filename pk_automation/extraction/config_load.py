"""Load merged config for headless extraction (file path or ConfigManager default)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Optional

from pk_automation.config_manager import DEFAULT_CONFIG, ConfigManager


def load_config(config_path: Optional[str] = None) -> Dict[str, Any]:
    if config_path:
        cfg_path = Path(config_path)
        if not cfg_path.exists():
            cfg_path.parent.mkdir(parents=True, exist_ok=True)
            cfg_path.write_text(json.dumps(DEFAULT_CONFIG, ensure_ascii=False, indent=2), encoding="utf-8")
            return dict(DEFAULT_CONFIG)
        data = json.loads(cfg_path.read_text(encoding="utf-8-sig"))
        if not isinstance(data, dict):
            return dict(DEFAULT_CONFIG)
        merged = dict(DEFAULT_CONFIG)
        merged.update(data)
        return merged
    mgr = ConfigManager()
    return mgr.get_config()


def resolve_params_by_route(
    params_by_route: Optional[Dict[str, str]],
    winnonlin_iv_path: Optional[str],
    winnonlin_po_path: Optional[str],
) -> Dict[str, str]:
    out: Dict[str, str] = {}
    if isinstance(params_by_route, dict):
        for k, v in params_by_route.items():
            if str(k).strip() and str(v).strip():
                out[str(k).strip().upper()] = str(v).strip()
    if winnonlin_iv_path and str(winnonlin_iv_path).strip():
        out["IV"] = str(winnonlin_iv_path).strip()
    if winnonlin_po_path and str(winnonlin_po_path).strip():
        out["PO"] = str(winnonlin_po_path).strip()
    return out
