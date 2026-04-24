"""
WinNonlin PK parameter lists: defaults per route (IV vs non-IV) and legacy name resolution.

``config_manager.DEFAULT_CONFIG`` imports the default string lists from here to avoid drift.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Tuple

DEFAULT_IV_PARAM_STRINGS: List[str] = [
    "AUClast",
    "AUCINF_obs",
    "Vss_obs",
    "Cl_obs",
    "MRTlast",
    "MRTINF_obs",
    "HL_Lambda_z",
]

DEFAULT_NON_IV_PARAM_STRINGS: List[str] = [
    "Cmax",
    "Tmax",
    "AUClast",
    "AUCINF_obs",
    "MRTlast",
    "MRTINF_obs",
    "HL_Lambda_z",
]

_LEGACY_DISPLAY_TO_WN_PARAM: Dict[str, str] = {
    "AUC0-last": "AUClast",
    "AUC0-inf": "AUCINF_obs",
    "AUC last": "AUClast",
    "AUC inf": "AUCINF_obs",
    "AUCINF": "AUCINF_obs",
    "AUCINF_obs": "AUCINF_obs",
    "Vss": "Vss_obs",
    "CL": "Cl_obs",
    "Cl": "Cl_obs",
    "MRT0-last": "MRTlast",
    "MRT0-inf": "MRTINF_obs",
    "MRTINF": "MRTINF_obs",
    "MRTINF_obs": "MRTINF_obs",
    "MRTlast": "MRTlast",
    "t1/2": "HL_Lambda_z",
    "T1/2": "HL_Lambda_z",
    "lambda_z": "HL_Lambda_z",
    "Lambda_z": "HL_Lambda_z",
    "Half-life": "HL_Lambda_z",
    "Half life": "HL_Lambda_z",
    "Cpeak": "Cmax",
    "C_max": "Cmax",
    "Cmax_obs": "Cmax",
    "Tpeak": "Tmax",
    "T_max": "Tmax",
    "Tmax_obs": "Tmax",
}


def resolve_winnonlin_parameter_token(label_or_token: str) -> str:
    """Map UI / legacy display text to the exact WinNonlin Final Parameters name."""
    raw = str(label_or_token).strip()
    if not raw:
        return raw
    for key, wn in _LEGACY_DISPLAY_TO_WN_PARAM.items():
        if key.lower() == raw.lower():
            return wn
    return raw


def get_route_param_template(route: str) -> List[str]:
    """Industry default param list for a route (IV template vs all other routes → PO-style)."""
    r = str(route).strip().upper()
    if r == "IV":
        return list(DEFAULT_IV_PARAM_STRINGS)
    return list(DEFAULT_NON_IV_PARAM_STRINGS)


def get_params_for_route(route: str, config: Dict[str, Any]) -> List[str]:
    """
    Resolved PK parameter strings for WinNonlin matching.

    - If ``config["pk_params_display"][route]`` exists and includes a ``params`` list, return it
      (may be empty if the user cleared the list).
    - Otherwise return the IV default template when ``route == "IV"``, else the non-IV (PO-style) template.
    """
    r = str(route).strip().upper()
    pk = config.get("pk_params_display")
    if isinstance(pk, dict) and r in pk:
        entry = pk[r]
        if isinstance(entry, dict) and "params" in entry:
            p = entry["params"]
            if isinstance(p, list):
                return [str(x).strip() for x in p if str(x).strip()]
            return []
    if r == "IV":
        return list(DEFAULT_IV_PARAM_STRINGS)
    return list(DEFAULT_NON_IV_PARAM_STRINGS)


def params_strings_to_specs(params: List[str]) -> List[Tuple[str, str, str]]:
    """Turn config strings into (row_label, winnonlin_parameter_token, default_unit)."""
    out: List[Tuple[str, str, str]] = []
    for p in params:
        text = str(p).strip()
        if not text:
            continue
        m = re.match(r"^(.*?)\s*\((.*)\)\s*$", text)
        if m:
            label = m.group(1).strip()
            unit = m.group(2).strip()
            wn_key = resolve_winnonlin_parameter_token(label)
            out.append((label, wn_key, unit))
        else:
            wn_key = resolve_winnonlin_parameter_token(text)
            out.append((text, wn_key, ""))
    return out


def display_to_specs(route: str, config: Dict[str, Any]) -> List[Tuple[str, str, str]]:
    """Full spec list for a route (user config or IV / non-IV defaults)."""
    return params_strings_to_specs(get_params_for_route(route, config))
