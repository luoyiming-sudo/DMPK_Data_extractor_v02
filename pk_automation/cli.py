"""Command-line entry for PK extraction (batch mode and --gui)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Dict, Optional

from pk_automation.extraction import extract_pk_data


def run_gui() -> None:
    from pk_automation.gui.main_window import run_application

    run_application()


def main() -> None:
    parser = argparse.ArgumentParser(description="PK data extractor")
    parser.add_argument("input_excel_path", nargs="?", help="Input Excel path")
    parser.add_argument("output_excel_path", nargs="?", help="Output Excel path")
    parser.add_argument("--gui", action="store_true", help="Launch GUI")
    parser.add_argument("--iv-params", dest="iv_params", help="WinNonlin IV Final Parameters Excel (.xls/.xlsx)")
    parser.add_argument("--po-params", dest="po_params", help="WinNonlin PO Final Parameters Excel (.xls/.xlsx)")
    parser.add_argument(
        "--params-by-route",
        dest="params_by_route",
        help="JSON object or json file path mapping route to WinNonlin params file",
    )
    parser.add_argument(
        "--output-format",
        dest="output_format",
        choices=["wide", "long", "both"],
        help="Output format mode",
    )
    parser.add_argument("--config", dest="config_path", help="Path to config.json (default: beside script or exe)")
    parser.add_argument(
        "--animal-mapping",
        dest="animal_mapping_file",
        help="JSON file merged into config animal_id_mapping (IV/PO regex rules)",
    )

    args = parser.parse_args()

    if args.gui or (not args.input_excel_path and not args.output_excel_path):
        run_gui()
        return

    if not args.input_excel_path or not args.output_excel_path:
        parser.error("CLI mode requires input and output paths.")

    route_params_input: Optional[Dict[str, str]] = None
    if args.params_by_route:
        raw = str(args.params_by_route).strip()
        candidate = Path(raw)
        if candidate.exists():
            payload = json.loads(candidate.read_text(encoding="utf-8-sig"))
        else:
            payload = json.loads(raw)
        if not isinstance(payload, dict):
            parser.error("--params-by-route must be a JSON object or json file path")
        route_params_input = {str(k).upper(): str(v) for k, v in payload.items() if str(k).strip() and str(v).strip()}

    extract_pk_data(
        args.input_excel_path,
        args.output_excel_path,
        params_by_route=route_params_input,
        output_format=args.output_format,
        winnonlin_iv_path=args.iv_params,
        winnonlin_po_path=args.po_params,
        config_path=args.config_path,
        animal_mapping_file=args.animal_mapping_file,
    )


if __name__ == "__main__":
    main()
