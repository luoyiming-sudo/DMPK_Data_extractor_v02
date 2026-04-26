"""Parse mass-spec sample names from config-driven or legacy patterns."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

# Tier for de-duplication: higher wins (dilution repeat > plain repeat > original).
TIER_ORIGINAL = 0
TIER_REPEAT = 1
TIER_DILUTION_REPEAT = 2


def _compile_patterns(raw_list: Any) -> List[re.Pattern]:
    if not isinstance(raw_list, list):
        return []
    out: List[re.Pattern] = []
    for item in raw_list:
        try:
            out.append(re.compile(str(item)))
        except re.error:
            continue
    return out


def _dilution_patterns(naming: Dict[str, Any]) -> List[re.Pattern]:
    return _compile_patterns(
        naming.get(
            "dilution_repeat_patterns",
            [
                r"(?i)-d/\d+$",
                r"(?i)-dilute\d+$",
                r"(?i)-dilution\d+$",
            ],
        )
    )


def strip_trailing_dilution_from_sample_name(s: str, naming: Dict[str, Any]) -> Tuple[str, int]:
    """Remove dilution repeat suffixes from the end of the full sample name (any field_order).

    Returns (stripped_name, repeat tier bump: TIER_DILUTION_REPEAT or TIER_ORIGINAL).
    """
    s = str(s).strip()
    if not s:
        return s, TIER_ORIGINAL
    tier = TIER_ORIGINAL
    dil_pats = _dilution_patterns(naming)
    while True:
        progressed = False
        for pat in dil_pats:
            m = pat.search(s)
            if m:
                s = s[: m.start()].rstrip("-_").strip()
                tier = max(tier, TIER_DILUTION_REPEAT)
                progressed = True
                break
        if not progressed:
            break
    return s, tier


def clean_animal_suffixes(animal_raw: str, naming: Dict[str, Any]) -> Tuple[str, int]:
    """
    Strip dilution / repeat markers from the animal token; return (clean_id, repeat_tier).

    Tier: TIER_DILUTION_REPEAT > TIER_REPEAT > TIER_ORIGINAL
    """
    s = str(animal_raw).strip()
    if not s:
        return s, TIER_ORIGINAL

    tier = TIER_ORIGINAL
    dil_pats = _dilution_patterns(naming)
    rep_pats = _compile_patterns(
        naming.get(
            "repeat_suffix_patterns",
            [
                r"(?i)-R$",
                r"(?i)-rep$",
                r"(?i)-repeat$",
            ],
        )
    )

    while True:
        progressed = False
        for pat in dil_pats:
            m = pat.search(s)
            if m:
                s = s[: m.start()].rstrip("-_").strip()
                tier = max(tier, TIER_DILUTION_REPEAT)
                progressed = True
                break
        if progressed:
            continue
        for pat in rep_pats:
            m = pat.search(s)
            if m:
                s = s[: m.start()].rstrip("-_").strip()
                tier = max(tier, TIER_REPEAT)
                progressed = True
                break
        if not progressed:
            break
    return s, tier


def _parse_sample_name_legacy(name: Any, naming: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    if name is None:
        return {}
    s = str(name).strip()
    if not s or "formulation" in s.lower():
        return {}

    route = None
    m_route = re.search(r"(?i)(?:^|[-_\s])(IV|PO\d*|ID)(?:$|[-_\s])", s)
    if m_route:
        route_raw = m_route.group(1).upper()
        if route_raw.startswith("PO"):
            route = "PO"
        elif route_raw == "IV":
            route = "IV"
        elif route_raw == "ID":
            route = "ID"
        else:
            route = None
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

    nm = naming or {}
    animal_clean, tier = clean_animal_suffixes(animal_id, nm)
    return {
        "compound": "",
        "route": route.upper().strip(),
        "time": time_h,
        "animal": animal_clean,
        "tissue": "plasma",
        "source": "legacy",
        "repeat_tier": tier,
    }


def _merge_repeat_tier(result: Dict[str, Any], extra_tier: int) -> Dict[str, Any]:
    if not result or extra_tier <= TIER_ORIGINAL:
        return result
    prev = int(result.get("repeat_tier", TIER_ORIGINAL))
    if extra_tier > prev:
        result = dict(result)
        result["repeat_tier"] = extra_tier
    return result


def parse_sample_name(name: Any, config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    if name is None:
        return {}
    s = str(name).strip()
    if not s:
        return {}

    naming = (config or {}).get("naming", {}) if isinstance((config or {}).get("naming"), dict) else {}
    s, tier_full = strip_trailing_dilution_from_sample_name(s, naming)
    sep = str(naming.get("separator", "_"))
    order = naming.get("field_order", ["compound", "route", "time", "tissue", "animal"])
    time_suffix = str(naming.get("time_suffix", "h"))
    default_tissue = str(naming.get("tissue_default", "plasma")).strip() or "plasma"

    if not isinstance(order, list) or not order:
        return _merge_repeat_tier(_parse_sample_name_legacy(s, naming), tier_full)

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
                return _merge_repeat_tier(_parse_sample_name_legacy(s, naming), tier_full)
            animal_clean, tier = clean_animal_suffixes(animal_raw, naming)
            tier = max(tier, tier_full)
            tissue = str(parsed.get("tissue", "")).strip() or default_tissue
            return {
                "compound": str(parsed.get("compound", "")).strip(),
                "route": route_raw.upper(),
                "time": time_val,
                "animal": animal_clean,
                "tissue": tissue,
                "source": "config",
                "repeat_tier": tier,
            }
    return _merge_repeat_tier(_parse_sample_name_legacy(s, naming), tier_full)
