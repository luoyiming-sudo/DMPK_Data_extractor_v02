from __future__ import annotations

import re
from typing import Any, Dict, List, Optional


def _repeat_tier_from_sample_name(name: str) -> int:
    """2 = dilution re-test, 1 = repeat, 0 = original (from original string)."""
    s = str(name).strip()
    if not s:
        return 0
    if re.search(r"(?i)-dilute\d+|-d[/\\-]\d+", s):
        return 2
    if re.search(r"(?i)(?:-repeat(?:\d+)?|-R\d*)\s*$", s) or re.search(r"(?i)-repeat", s):
        return 1
    return 0


def _strip_sample_name_suffixes(s: str, naming: Optional[Dict[str, Any]] = None) -> str:
    naming = naming or {}
    custom = naming.get("strip_suffix_regexes")
    if isinstance(custom, list) and custom:
        out = s
        for pat in custom:
            if isinstance(pat, str) and pat.strip():
                out = re.sub(pat.strip(), "", out, flags=re.IGNORECASE)
        return out.strip()
    out = s
    out = re.sub(r"(?i)-dilute\d+", "", out)
    out = re.sub(r"(?i)-d[/\\-]\d+", "", out)
    out = re.sub(r"(?i)-repeat(?:\d+)?\s*$", "", out)
    out = re.sub(r"(?i)-R\d*\s*$", "", out)
    return out.strip()


def _parse_sample_name_legacy(name: Any) -> Dict[str, Any]:
    if name is None:
        return {}
    s = str(name).strip()
    if not s or "formulation" in s.lower():
        return {}

    route = None
    m_route = re.search(
        r"(?i)(?:^|[-_\s])(IV|ID|IM|IP|SC|EX|PO\d*)(?:$|[-_\s])", s
    )
    if m_route:
        route_raw = m_route.group(1).upper()
        if route_raw.startswith("PO"):
            route = "PO"
        else:
            route = route_raw if route_raw in {"IV", "ID", "IM", "IP", "SC", "EX"} else None
    if route is None:
        return {}

    m_time = re.search(r"(?i)(\d+(?:\.\d+)?)\s*h(?:r)?", s)
    if not m_time:
        return {}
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
        return {}
    return {
        "compound": "",
        "route": route.upper().strip(),
        "time": time_h,
        "animal": animal_id,
        "tissue": "plasma",
        "source": "legacy",
    }


def parse_sample_name(name: Any, config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    if name is None:
        return {}
    s_orig = str(name).strip()
    if not s_orig or "formulation" in s_orig.lower():
        return {}
    repeat_tier = _repeat_tier_from_sample_name(s_orig)
    naming = (config or {}).get("naming", {})
    s = _strip_sample_name_suffixes(s_orig, naming)
    if not s:
        return {}

    def _with_tier(d: Dict[str, Any]) -> Dict[str, Any]:
        d["repeat_tier"] = repeat_tier
        return d

    sep = str(naming.get("separator", "_"))
    order = naming.get("field_order", ["compound", "route", "time", "tissue", "animal"])
    time_suffix = str(naming.get("time_suffix", "h"))
    default_tissue = str(naming.get("tissue_default", "plasma")).strip() or "plasma"

    if not isinstance(order, list) or not order:
        out = _parse_sample_name_legacy(s)
        return _with_tier(out) if out else {}

    parts = [p.strip() for p in s.split(sep)] if sep else [s]
    if len(parts) == len(order):
        parsed = dict(zip(order, parts))
        route_raw = str(parsed.get("route", "")).strip()
        time_raw = str(parsed.get("time", "")).strip()
        animal_raw = str(parsed.get("animal", "")).strip()
        if route_raw and time_raw and animal_raw:
            if time_suffix and time_raw.lower().endswith(time_suffix.lower()):
                time_raw = time_raw[: -len(time_suffix)]
            try:
                time_val = float(str(time_raw).strip())
            except ValueError:
                out = _parse_sample_name_legacy(s)
                return _with_tier(out) if out else {}
            tissue = str(parsed.get("tissue", "")).strip() or default_tissue
            return _with_tier(
                {
                    "compound": str(parsed.get("compound", "")).strip(),
                    "route": route_raw.upper(),
                    "time": time_val,
                    "animal": animal_raw,
                    "tissue": tissue,
                    "source": "config",
                }
            )
    out = _parse_sample_name_legacy(s)
    return _with_tier(out) if out else {}





